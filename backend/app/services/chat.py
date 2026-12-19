import os
import re
import time
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.agents.graph import plan
from app.db import db, one, rows
from app.services.auth import audit, current, customer, limit
from app.services.cases import SAFE, open_ticket, propose
from app.services.common import check, encode, log

router = APIRouter(prefix="/conversations")


class Thread(BaseModel):
    id: UUID
    title: str
    created_at: datetime


class Post(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_message_id: UUID
    text: str = Field(min_length=1, max_length=2000)


class Message(BaseModel):
    id: UUID
    sender_type: str
    text: str
    seq: int
    metadata: dict = {}


class Result(BaseModel):
    request_id: UUID
    message: Message
    route: str
    intents: list[str]
    status: str
    citations: list[dict] = []
    action: dict | None = None
    ticket: dict | None = None
    mode: str = "AI"


@router.post("", status_code=201)
def create(r: Request, s=Depends(db), u=Depends(customer)) -> Thread:
    t = one(
        s,
        "insert into conversations(tenant_id,customer_id) values(:t,:u) returning *",
        t=u.tenant_id,
        u=u.id,
    )
    audit(s, r, u, "CHAT_CREATED")
    s.commit()
    return Thread.model_validate(t)


@router.get("")
def threads(
    s=Depends(db), u=Depends(customer), before: UUID | None = None
) -> list[Thread]:
    return [
        Thread.model_validate(x)
        for x in rows(
            s,
            """select * from conversations where tenant_id=:t and customer_id=:u and (cast(:b as uuid) is null or (created_at,id)<(select created_at,id from conversations where id=:b and tenant_id=:t and customer_id=:u)) order by created_at desc,id desc limit 50""",
            t=u.tenant_id,
            u=u.id,
            b=before,
        )
    ]


def own(s, u, cid, lock=False):
    t = one(
        s,
        "select mode from conversations where id=:c and tenant_id=:t and customer_id=:u"
        + (" for update" if lock else ""),
        c=cid,
        t=u.tenant_id,
        u=u.id,
    )
    if not t:
        raise HTTPException(404, "Chat unavailable.")
    return t


@router.get("/{cid}/messages")
def history(
    cid: UUID,
    before: int = Query(2**63 - 1, gt=0, le=2**63 - 1),
    s=Depends(db),
    u=Depends(current),
) -> list[Message]:
    if u.role == "agent":
        check(
            one(
                s,
                "select id from tickets where conversation_id=:c and tenant_id=:t and assigned_agent_id=:u and status not in ('RESOLVED','CLOSED')",
                c=cid,
                t=u.tenant_id,
                u=u.id,
            ),
            "Unavailable.",
            404,
        )
    else:
        check(u.role == "customer", "Forbidden", 403)
        own(s, u, cid)
    return [
        Message.model_validate(x)
        for x in reversed(
            rows(
                s,
                "select * from messages where conversation_id=:c and tenant_id=:t and seq<:b order by seq desc limit 100",
                c=cid,
                t=u.tenant_id,
                b=before,
            ).all()
        )
    ]


def previous(s, params, p):
    x = one(
        s,
        "select text,receipt from messages where conversation_id=:c and tenant_id=:t and client_message_id=:k",
        **params,
    )
    if x:
        if x.text != p.text or not x.receipt:
            raise HTTPException(409, "Message identifier already used.")
        return Result.model_validate(x.receipt)


@router.post("/{cid}/human-request")
def human(cid: UUID, r: Request, s=Depends(db), u=Depends(customer)):
    own(s, u, cid, True)
    c = open_ticket(s, u, cid, "HUMAN_REQUEST")
    log(s, r, u, "HUMAN_REQUEST", "ticket", c.id)
    s.commit()
    return dict(c)


@router.post("/{cid}/messages")
def submit(
    cid: UUID, p: Post, r: Request, s=Depends(db), u=Depends(customer)
) -> Result:
    start = time.monotonic()
    a = {"c": cid, "t": u.tenant_id, "k": p.client_message_id}
    locked = own(s, u, cid).mode != "AI"
    if prior := previous(s, a, p):
        return prior
    limit(r, "turn:" + str(u.id))
    check(
        not re.search(r"(?:\d[ -]?){12,}|(?:password|otp)\s*[:=]\s*\S+", p.text, re.I),
        "Remove private credentials and card data.",
        422,
    )
    recent = rows(
        s,
        "select text,receipt from messages where tenant_id=:t and conversation_id=:c and sender_type='customer' order by seq desc limit 4",
        c=cid,
        t=u.tenant_id,
    ).all()
    question = p.text
    # Carry context only into explicit read-only follow-ups.
    if re.fullmatch(
        r"(?:what about (?:it|that)|its status|status|details|uska status)[ ?.]*",
        question,
        re.I,
    ):
        refs = set(re.findall(r"NC-\d{4,12}", " ".join(x.text.upper() for x in recent)))
        if len(refs) == 1:
            question = "Order " + question + " " + next(iter(refs))
    s.commit()
    state = plan(question, u) if not locked else {}
    if (
        state.get("route") == "clarify"
        and recent
        and (recent[0].receipt or {}).get("route") == "clarify"
    ):
        state.update(route="escalate", answer="I could not clarify your request.")
    locked = own(s, u, cid, True).mode != "AI" or locked
    if prior := previous(s, a, p):
        return prior
    msg = one(
        s,
        "insert into messages(tenant_id,conversation_id,sender_type,sender_id,text,client_message_id) values(:t,:c,'customer',:u,:body,:k) returning *",
        **a,
        u=u.id,
        body=p.text,
    )
    path = state.get("route", "human")
    intents = state.get("intents", [])
    answer = state.get("answer", "")
    citations = state.get("citations", [])
    action = ticket = None
    if locked:
        path = "human"
        citations = []
        reply = msg
    else:
        for cite in citations:
            if not one(
                s,
                "select id from document_versions where id=:id and tenant_id=:t and state='ACTIVE' for share",
                id=UUID(cite["version_id"]),
                t=u.tenant_id,
            ):
                citations = []
                answer = "The policy changed. I cannot verify this answer."
                path = "escalate"
        if state.get("missing"):
            path = "escalate"
        if path == "propose":
            op = state["operation"]
            try:
                with s.begin_nested():
                    if op not in SAFE:
                        ticket = open_ticket(s, u, cid, op)
                    action = propose(
                        s,
                        u,
                        cid,
                        p.client_message_id,
                        op,
                        state.get("reference"),
                        state.get("value"),
                        ticket,
                    )
                    log(s, r, u, action.status, "action", action.id)
                answer = "Review the exact change below. Nothing has changed yet."
            except HTTPException as exc:
                ticket = action = None
                path = "denied"
                answer = (
                    "Order unavailable for this account."
                    if exc.status_code == 404
                    else exc.detail
                )
        if path == "escalate":
            ticket = open_ticket(s, u, cid, intents[0])
        if ticket:
            log(s, r, u, "REVIEW_REQUESTED", "ticket", ticket.id)
            answer += f" Ticket {ticket.reference} is awaiting human review. No action has been executed."
        meta = {
            "citations": citations,
            "action_id": str(action.id) if action else None,
            "ticket_id": str(ticket.id) if ticket else None,
        }
        reply = one(
            s,
            "insert into messages(tenant_id,conversation_id,sender_type,text,metadata) values(:t,:c,'assistant',:body,cast(:m as jsonb)) returning *",
            t=u.tenant_id,
            c=cid,
            body=answer,
            m=encode(meta),
        )
        for cite in citations:
            rows(
                s,
                "insert into message_citations(tenant_id,message_id,chunk_id,source_snapshot) values(:t,:m,:chunk,cast(:v as jsonb))",
                t=u.tenant_id,
                m=reply.id,
                chunk=UUID(cite["chunk_id"]),
                v=encode(cite),
            )
    result = Result(
        request_id=r.state.rid,
        message=reply,
        route=path,
        intents=intents,
        status=action.status
        if action
        else "PENDING_REVIEW"
        if ticket
        else path.upper(),
        citations=citations,
        action=dict(action) if action else None,
        ticket=dict(ticket) if ticket else None,
        mode="HUMAN_LOCKED" if locked else "AI",
    )
    rows(
        s,
        "update messages set receipt=cast(:v as jsonb) where id=:id",
        id=msg.id,
        v=result.model_dump_json(),
    )
    rows(
        s,
        "update conversations set updated_at=now() where id=:c and tenant_id=:t",
        c=cid,
        t=u.tenant_id,
    )
    rows(
        s,
        "insert into ai_runs(tenant_id,conversation_id,request_id,node,provider,model,latency_ms,status) values(:t,:c,:rid,:path,:mode,:model,:ms,:st)",
        t=u.tenant_id,
        c=cid,
        rid=r.state.rid,
        path=path,
        mode=os.getenv("AI_MODE", "mock"),
        model="workflow",
        ms=int((time.monotonic() - start) * 1000),
        st="FAILED" if state.get("failed") else result.status,
    )
    audit(s, r, u, "CHAT_TURN")
    s.commit()
    return result
