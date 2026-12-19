import json

from fastapi import Depends, HTTPException

from app.db import one, rows
from app.services.auth import current


def check(ok, msg="Unavailable.", code=409):
    if not ok:
        raise HTTPException(code, msg)


def found(x):
    check(x is not None, "Record unavailable.", 404)
    return x


def admin(u=Depends(current)):
    check(u.role == "admin", "Admin access required.", 403)
    return u


def agent(u=Depends(current)):
    check(u.role == "agent", "Agent access required.", 403)
    return u


def log(s, r, u, event, kind, id):
    rows(
        s,
        "insert into audit_events(tenant_id,actor_id,actor_type,trace_id,entity_type,entity_id,event) values(:t,:u,:role,:rid,:k,:i,:e)",
        t=u.tenant_id,
        u=u.id,
        role=u.role,
        rid=r.state.rid,
        k=kind,
        i=id,
        e=event,
    )


def encode(data):
    return json.dumps(data, default=str, sort_keys=True)


def rules(s, t, lock=False):
    return found(
        one(
            s,
            "select * from policy_rulesets where tenant_id=:t and state='ACTIVE'"
            + (" for share" if lock else ""),
            t=t,
        )
    )
