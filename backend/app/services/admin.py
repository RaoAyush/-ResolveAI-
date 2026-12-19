import os
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.db import db, one, rows
from app.services.common import admin, check, encode, found, log
from app.worker import app

router = APIRouter(prefix="/admin")


@router.get("/metrics")
def metrics(s=Depends(db), u=Depends(admin)):
    return dict(
        one(
            s,
            """select count(*) turns,round(100.0*count(*) filter(where node='escalate')/nullif(count(*),0),1) escalation_pct,
 (select round(100.0*count(*) filter(where status in ('CLOSED','RESOLVED'))/nullif(count(*),0),1) from tickets where tenant_id=:t) resolution_pct,count(*) filter(where node='escalate') escalations,round(avg(latency_ms)) mean_ms,count(*) filter(where status='FAILED') errors,
 (select count(*) from tickets where tenant_id=:t and status not in ('CLOSED','RESOLVED')) open_cases,
 (select count(*) from actions where tenant_id=:t and status='EXECUTED') executed,
 (select round(avg(rating),2) from feedback where tenant_id=:t) csat,
 (select count(*) from feedback where tenant_id=:t) ratings from ai_runs where tenant_id=:t""",
            t=u.tenant_id,
        )
    )


@router.get("/audit")
def audit(s=Depends(db), u=Depends(admin)):
    return [
        dict(x)
        for x in rows(
            s,
            "select occurred_at,actor_type,actor_id,event,entity_type,entity_id,trace_id from audit_events where tenant_id=:t order by occurred_at desc limit 200",
            t=u.tenant_id,
        )
    ]


@router.get("/users")
def users(s=Depends(db), u=Depends(admin)):
    return [
        dict(x)
        for x in rows(
            s,
            "select id,email,role,status from users where tenant_id=:t order by email limit 200",
            t=u.tenant_id,
        )
    ]


class Role(BaseModel, extra="forbid"):
    role: Literal["admin", "agent", "customer"]


@router.patch("/users/{id}/role")
def change(id: UUID, d: Role, r: Request, s=Depends(db), u=Depends(admin)):
    one(s, "select id from tenants where id=:t for update", t=u.tenant_id)
    target = found(
        one(
            s,
            "select role from users where tenant_id=:t and id=:id for update",
            t=u.tenant_id,
            id=id,
        )
    )
    check(target.role != d.role, "Role unchanged.")
    if target.role == "admin":
        check(
            one(
                s,
                "select id from users where tenant_id=:t and id!=:id and role='admin' and status='active'",
                t=u.tenant_id,
                id=id,
            ),
            "Cannot remove last admin.",
        )
    check(
        not one(
            s,
            "select id from tickets where tenant_id=:t and assigned_agent_id=:id and status not in ('CLOSED','RESOLVED')",
            t=u.tenant_id,
            id=id,
        ),
        "Resolve assigned tickets first.",
    )
    rows(
        s, "update users set role=:role,updated_at=now() where id=:i", i=id, role=d.role
    )
    rows(s, "update refresh_sessions set revoked_at=now() where user_id=:i", i=id)
    log(s, r, u, "ROLE_" + d.role, "user", id)
    s.commit()
    return d


class Rules(BaseModel, extra="forbid", strict=True):
    return_days: int = Field(ge=1, le=60)
    allow_notes: bool
    allow_cancellation: bool


@router.get("/rulesets")
def list_rules(s=Depends(db), u=Depends(admin)):
    return [
        dict(x)
        for x in rows(
            s,
            "select * from policy_rulesets where tenant_id=:t order by version_no desc",
            t=u.tenant_id,
        )
    ]


@router.post("/rulesets")
def draft(d: Rules, r: Request, s=Depends(db), u=Depends(admin)):
    one(s, "select id from tenants where id=:t for update", t=u.tenant_id)
    v = one(
        s,
        "insert into policy_rulesets(tenant_id,version_no,typed_rules_json,state) select :t,coalesce(max(version_no),0)+1,cast(:rules as jsonb),'DRAFT' from policy_rulesets where tenant_id=:t returning *",
        rules=encode(d.model_dump()),
        t=u.tenant_id,
    )
    log(s, r, u, "DRAFT", "rules", v.id)
    s.commit()
    return dict(v)


@router.post("/rulesets/{id}/publish")
def publish(id: UUID, r: Request, s=Depends(db), u=Depends(admin)):
    import re

    one(s, "select id from tenants where id=:t for update", t=u.tenant_id)
    v = found(
        one(
            s,
            "select * from policy_rulesets where tenant_id=:t and id=:i and state='DRAFT' for update",
            t=u.tenant_id,
            i=id,
        )
    )
    for x in rows(
        s,
        "select content from document_chunks c join document_versions v on v.id=c.version_id where v.tenant_id=:t and v.state='ACTIVE' and c.content ilike '%return%'",
        t=u.tenant_id,
    ):
        check(
            all(
                int(d) == v.typed_rules_json["return_days"]
                for d in re.findall(r"(\d+)\s*(?:calendar )?days?", x.content, re.I)
            ),
            "Retire conflicting return policies first.",
        )
    rows(
        s,
        "update policy_rulesets set state='RETIRED' where tenant_id=:t and state='ACTIVE'",
        t=u.tenant_id,
    )
    rows(
        s,
        "update policy_rulesets set state='ACTIVE',published_by=:u where id=:i",
        u=u.id,
        i=id,
    )
    log(s, r, u, "PUBLISH", "rules", id)
    s.commit()
    return {"ok": True}


@router.get("/evaluation/runs")
def runs(s=Depends(db), u=Depends(admin)):
    return [
        dict(x)
        for x in rows(
            s,
            "select * from evaluation_runs where tenant_id=:t order by created_at desc limit 20",
            t=u.tenant_id,
        )
    ]


@router.get("/evaluation/runs/{id}")
def run(id: UUID, s=Depends(db), u=Depends(admin)):
    return dict(
        found(
            one(
                s,
                "select * from evaluation_runs where id=:i and tenant_id=:t",
                i=id,
                t=u.tenant_id,
            )
        )
    )


@router.post("/evaluation/runs")
def schedule(r: Request, s=Depends(db), u=Depends(admin)):
    check(
        os.getenv("AI_MODE", "mock") == "mock", "Use mock mode for offline evaluation."
    )
    v = one(
        s,
        "insert into evaluation_runs(tenant_id,dataset_version,config_json,status) values(:t,'v1',cast(:cfg as jsonb),'PENDING') returning id",
        t=u.tenant_id,
        cfg=encode({"mode": "mock"}),
    )
    log(s, r, u, "EVALUATE", "evaluation", v.id)
    s.commit()
    if os.getenv("APP_ENV") == "test":
        from app.evaluation.runner import evaluate

        evaluate(v.id)
    else:
        app.send_task("evaluate", args=[str(v.id)])
    return dict(v)
