import hashlib
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.db import db, one, rows
from app.services.auth import current, customer
from app.services.common import agent, check, encode, found, log, rules

router = APIRouter()
SAFE = {"delivery_note", "contact_preference"}
RISK = {"refund", "cancel", "address", "return"}


def open_ticket(s, u, cid, category):
    high = category in {
        "payment",
        "security",
        "refund",
        "address",
        "ACCOUNT_SECURITY",
        "PAYMENT_ISSUE",
    }
    priority = (
        "URGENT"
        if category in ("security", "ACCOUNT_SECURITY")
        else "HIGH"
        if high
        else "NORMAL"
    )
    due = datetime.now(UTC) + timedelta(
        minutes={"URGENT": 15, "HIGH": 120, "NORMAL": 1440}[priority]
    )
    return one(
        s,
        """insert into tickets(tenant_id,customer_id,conversation_id,category,priority,due_at,summary) values(:t,:u,:c,:cat,:p,:due,:summary)
 on conflict(conversation_id) where status not in ('RESOLVED','CLOSED') do update set updated_at=now(),priority=case when tickets.due_at>excluded.due_at then excluded.priority else tickets.priority end,due_at=least(tickets.due_at,excluded.due_at) returning *""",
        t=u.tenant_id,
        u=u.id,
        c=cid,
        cat=category,
        p=priority,
        due=due,
        summary=f"{category} requested. Review the conversation and any attached proposal before deciding.",
    )


def digest(args):
    return hashlib.sha256(encode(args).encode()).hexdigest()


def facts(s, t, uid, op, ref, value, rule):
    check(op in SAFE | RISK, "Unsupported operation.")
    if op == "contact_preference":
        check(value in ["email", "sms", "none"], "Choose email, sms or none.")
        user = found(
            one(
                s,
                "select preferences from users where id=:u and tenant_id=:t for update",
                u=uid,
                t=t,
            )
        )
        return {"value": value, "previous": user.preferences}
    o = found(
        one(
            s,
            "select * from orders where tenant_id=:t and customer_id=:u and reference=:ref for update",
            t=t,
            u=uid,
            ref=ref,
        )
    )
    if op in ("refund", "return"):
        check(
            o.status == "DELIVERED"
            and o.delivered_at
            and 0
            <= (datetime.now(UTC).date() - o.delivered_at.astimezone(UTC).date()).days
            <= rule["return_days"],
            "Requires delivery within the return window.",
        )
        check(
            not one(
                s,
                "select id from actions where tenant_id=:t and args->>'reference'=:ref and status='EXECUTED' and operation=:op",
                t=t,
                ref=ref,
                op=op,
            ),
            "Already processed.",
        )
    else:
        check(o.status in ("PLACED", "PACKING"), "This order is no longer eligible.")
    if op == "cancel":
        check(rule["allow_cancellation"], "Cancellation disabled.")
    if op == "delivery_note":
        check(
            rule["allow_notes"]
            and value
            and len(value) <= 120
            and not re.search(
                r"[^\w .,!?-]|\d|road|street|address|lane|otp|password|change|redirect|instead|sector|apartment|house|flat|deliver to|पता",
                value,
                re.I,
            ),
            "Use a short delivery instruction without addresses or private information.",
        )
    if op == "address":
        check(
            value and 5 <= len(value) <= 160 and not re.search(r"[<>@]|\d{7,}", value),
            "Provide a synthetic address.",
        )
    data = {"reference": ref, "version": o.version, "status": o.status, "value": value}
    if op == "refund":
        data.update(amount_minor=o.total_minor, currency=o.currency, simulated=True)
    return data


def propose(s, u, cid, key, op, ref, value, ticket):
    rule = rules(s, u.tenant_id, True)
    args = facts(s, u.tenant_id, u.id, op, ref, value, rule.typed_rules_json)
    safe = op in SAFE
    check(safe or ticket is not None)
    return one(
        s,
        """insert into actions(tenant_id,customer_id,conversation_id,ticket_id,operation,args,payload_hash,status,rule_version,expires_at,idempotency_key) values(:t,:u,:c,:ticket,:op,cast(:args as jsonb),:h,:status,:v,:exp,:k) returning *""",
        t=u.tenant_id,
        u=u.id,
        c=cid,
        ticket=ticket.id if ticket else None,
        op=op,
        args=encode(args),
        h=digest(args),
        status="AWAITING_CUSTOMER_CONFIRMATION" if safe else "AWAITING_HUMAN_APPROVAL",
        v=rule.version_no,
        exp=datetime.now(UTC) + timedelta(minutes=10 if safe else 1440),
        k=key,
    )


def get_case(s, u, id, lock=False):
    check(u.role in ("customer", "agent"), "Forbidden", 403)
    case = found(
        one(
            s,
            "select * from tickets where tenant_id=:t and id=:id"
            + (" for update" if lock else ""),
            t=u.tenant_id,
            id=id,
        )
    )
    check(
        (u.role == "customer" and case.customer_id == u.id)
        or (u.role == "agent" and case.assigned_agent_id == u.id),
        "Ticket unavailable.",
        404,
    )
    return case


def get_action(s, u, id, lock=False):
    a = found(
        one(
            s,
            "select * from actions where id=:id and tenant_id=:t"
            + (" for update" if lock else ""),
            t=u.tenant_id,
            id=id,
        )
    )
    if u.role == "agent" and a.ticket_id:
        case = get_case(s, u, a.ticket_id, lock)
        check(
            case.customer_id != u.id
            and (not lock or case.status not in ("RESOLVED", "CLOSED")),
            "Review unavailable.",
        )
    else:
        check(u.role == "customer" and a.customer_id == u.id, "Unavailable.", 404)
    return a


@router.get("/actions/{id}")
def detail(id: UUID, s=Depends(db), u=Depends(current)):
    return dict(get_action(s, u, id))


class Decision(BaseModel, extra="forbid", str_strip_whitespace=True):
    reason: str = Field("", max_length=300)
    payload_hash: str | None = None


def decide(s, r, u, id, verb, d):
    a = get_action(s, u, id, True)
    safe = a.operation in SAFE
    check(
        (safe and u.role == "customer" and verb in ("confirm", "reject"))
        or (
            not safe and u.role == "agent" and verb in ("approve", "reject", "execute")
        ),
        "Forbidden",
        403,
    )
    if a.status == "EXECUTED" and verb in ("execute", "confirm"):
        return dict(a)
    if a.status == "REJECTED" and verb == "reject":
        return dict(a)
    expected = (
        "AWAITING_CUSTOMER_CONFIRMATION"
        if safe
        else "APPROVED"
        if verb == "execute"
        else "AWAITING_HUMAN_APPROVAL"
    )
    check(
        a.status == expected or (verb == "reject" and a.status == "APPROVED"),
        "Invalid transition.",
    )
    if not safe:
        check(bool(d.reason), "Reason required.", 422)
    if a.expires_at <= datetime.now(UTC):
        rows(s, "update actions set status='EXPIRED' where id=:i", i=id)
        log(s, r, u, "EXPIRED", "action", id)
        s.commit()
        raise HTTPException(409, "Expired. Request a new proposal.")
    status = {
        "reject": "REJECTED",
        "approve": "APPROVED",
        "execute": "EXECUTED",
        "confirm": "EXECUTED",
    }[verb]
    args = a.args
    receipt = None
    if verb != "reject":
        if safe:
            check(
                one(
                    s,
                    "select mode from conversations where tenant_id=:t and id=:c for share",
                    t=u.tenant_id,
                    c=a.conversation_id,
                ).mode
                == "AI",
                "This chat is under human review.",
            )
        check(
            d.payload_hash == a.payload_hash == digest(args),
            "Review the exact proposal again.",
        )
        rule = rules(s, u.tenant_id, True)
        check(
            a.rule_version == rule.version_no, "Rules changed. Request a new proposal."
        )
        check(
            args
            == facts(
                s,
                u.tenant_id,
                a.customer_id,
                a.operation,
                args.get("reference"),
                args.get("value"),
                rule.typed_rules_json,
            ),
            "Order changed. Request a new proposal.",
        )
    if status == "EXECUTED":
        if not safe:
            check(a.approved_by == u.id, "Only the approving agent can execute.", 403)
        if a.operation == "contact_preference":
            rows(
                s,
                "update users set preferences=cast(:p as jsonb),updated_at=now() where tenant_id=:t and id=:u",
                p=encode({**args["previous"], "contact": args["value"]}),
                t=u.tenant_id,
                u=u.id,
            )
        else:
            update = {
                "delivery_note": "delivery_note=:v",
                "cancel": "status='CANCELLED'",
                "address": "address=:v",
                "refund": "status=status",
                "return": "status=status",
            }[a.operation]
            o = one(
                s,
                "update orders set version=version+1,"
                + update
                + " where tenant_id=:t and customer_id=:u and reference=:ref returning *",
                v=args["value"],
                t=u.tenant_id,
                u=a.customer_id,
                ref=args["reference"],
            )
            rows(
                s,
                "insert into order_events(tenant_id,order_id,event_type,status,actor_id) values(:t,:o,:e,:status,:u)",
                t=u.tenant_id,
                o=o.id,
                e=a.operation,
                status=o.status,
                u=u.id,
            )
        receipt = {
            "id": str(id),
            "operation": a.operation,
            "simulated": True,
            "result": args,
        }
    out = one(
        s,
        """update actions set status=:st,reason=:why,receipt=cast(:receipt as jsonb),approved_by=case when :st='APPROVED' then :u else approved_by end,executed_by=case when :st='EXECUTED' then :u end,confirmed_by=case when :verb='confirm' then :u end where id=:i returning *""",
        st=status,
        why=d.reason,
        receipt=encode(receipt),
        u=u.id,
        verb=verb,
        i=id,
    )
    rows(
        s,
        "insert into approval_events(tenant_id,action_id,actor_id,transition,reason) values(:t,:i,:u,:st,:why)",
        t=u.tenant_id,
        i=id,
        u=u.id,
        st=status,
        why=d.reason,
    )
    log(s, r, u, status, "action", id)
    s.commit()
    return dict(out)


@router.post("/actions/{id}/{verb}")
def respond(
    id: UUID, verb: str, d: Decision, r: Request, s=Depends(db), u=Depends(customer)
):
    return decide(s, r, u, id, verb, d)


@router.post("/agent/actions/{id}/{verb}")
def review(
    id: UUID, verb: str, d: Decision, r: Request, s=Depends(db), u=Depends(agent)
):
    return decide(s, r, u, id, verb, d)


@router.get("/tickets")
def tickets(
    status: str = "",
    priority: str = "",
    category: str = "",
    assignment: str = "",
    sort: str = "oldest",
    since: datetime | None = None,
    s=Depends(db),
    u=Depends(current),
):
    check(u.role in ("agent", "customer"), "Forbidden", 403)
    order = {
        "oldest": "created_at",
        "priority": "case priority when 'URGENT' then 1 when 'HIGH' then 2 when 'NORMAL' then 3 else 4 end",
        "sla": "due_at",
    }.get(sort)
    check(order, "Invalid sort.", 422)
    return [
        dict(x)
        for x in rows(
            s,
            """select id,reference,category,priority,status,assigned_agent_id,due_at,created_at from tickets where tenant_id=:t and (:agent or customer_id=:u) and (:st='' or status=:st) and (:p='' or priority=:p) and (:cat='' or category=:cat) and (cast(:since as timestamptz) is null or created_at>=:since) and (:a='' or (:a='mine' and assigned_agent_id=:u) or (:a='unassigned' and assigned_agent_id is null)) order by """
            + order
            + ",id limit 100",
            t=u.tenant_id,
            agent=u.role == "agent",
            u=u.id,
            st=status,
            p=priority,
            cat=category,
            a=assignment,
            since=since,
        )
    ]


@router.get("/tickets/{id}")
def case_detail(id: UUID, s=Depends(db), u=Depends(current)):
    c = get_case(s, u, id)
    a = {"t": u.tenant_id, "id": id}
    return {
        **c,
        "mode": one(
            s,
            "select mode from conversations where tenant_id=:t and id=:c",
            t=u.tenant_id,
            c=c.conversation_id,
        ).mode,
        "actions": [
            dict(x)
            for x in rows(
                s,
                "select * from actions where tenant_id=:t and ticket_id=:id order by created_at",
                **a,
            )
        ],
        "messages": [
            dict(x)
            for x in rows(
                s,
                "select text,sender_type,metadata,seq from messages where tenant_id=:t and conversation_id=:c order by seq desc limit 100",
                t=u.tenant_id,
                c=c.conversation_id,
            )
        ][::-1],
        "feedback": bool(
            one(
                s,
                "select id from feedback where tenant_id=:t and ticket_id=:id and resolution=:res",
                **a,
                res=c.resolution,
            )
        ),
    }


@router.post("/agent/tickets/{id}/claim")
def claim(id: UUID, r: Request, s=Depends(db), u=Depends(agent)):
    c = one(
        s,
        "update tickets set assigned_agent_id=:u,status='ASSIGNED',version=version+1 where tenant_id=:t and id=:id and assigned_agent_id is null and status='OPEN' returning *",
        u=u.id,
        t=u.tenant_id,
        id=id,
    )
    check(c, "Case unavailable or already claimed.")
    log(s, r, u, "CLAIMED", "ticket", id)
    s.commit()
    return dict(c)


class Transition(BaseModel, extra="forbid"):
    status: str


class Lock(BaseModel, extra="forbid"):
    enabled: bool


def mode(s, c, enabled):
    rows(
        s,
        "update conversations set mode=:m where id=:c and tenant_id=:t",
        m="HUMAN_LOCKED" if enabled else "AI",
        c=c.conversation_id,
        t=c.tenant_id,
    )


@router.post("/agent/tickets/{id}/human-mode")
def takeover(id: UUID, d: Lock, r: Request, s=Depends(db), u=Depends(agent)):
    c = get_case(s, u, id, True)
    check(c.status not in ("RESOLVED", "CLOSED"))
    mode(s, c, d.enabled)
    log(s, r, u, "TAKEOVER" if d.enabled else "RELEASE", "ticket", id)
    s.commit()
    return {"locked": d.enabled}


@router.post("/agent/tickets/{id}/transition")
def transition(id: UUID, d: Transition, r: Request, s=Depends(db), u=Depends(agent)):
    c = get_case(s, u, id, True)
    allowed = {
        "ASSIGNED": ["IN_PROGRESS"],
        "IN_PROGRESS": ["WAITING_CUSTOMER", "WAITING_APPROVAL", "RESOLVED"],
        "WAITING_CUSTOMER": ["IN_PROGRESS"],
        "WAITING_APPROVAL": ["IN_PROGRESS"],
        "RESOLVED": ["CLOSED", "OPEN"],
        "CLOSED": ["OPEN"],
    }
    check(d.status in allowed.get(c.status, []), "Invalid transition.")
    if d.status == "RESOLVED":
        check(
            not one(
                s,
                "select id from actions where ticket_id=:i and status in ('APPROVED','AWAITING_HUMAN_APPROVAL') and expires_at>now()",
                i=id,
            ),
            "Decide pending requests first.",
        )
        mode(s, c, False)
    if d.status == "OPEN":
        check(
            not one(
                s,
                "select id from tickets where conversation_id=:c and status not in ('RESOLVED','CLOSED')",
                c=c.conversation_id,
            ),
            "Another case is open.",
        )
    rows(
        s,
        "update tickets set status=:st,assigned_agent_id=case when :st='OPEN' then null else assigned_agent_id end,resolution=resolution+case when :st='RESOLVED' then 1 else 0 end,version=version+1,updated_at=now() where id=:i",
        st=d.status,
        i=id,
    )
    log(s, r, u, d.status, "ticket", id)
    s.commit()
    return {"status": d.status}


class Reply(BaseModel, extra="forbid", str_strip_whitespace=True):
    text: str = Field(min_length=1, max_length=2000)
    client_message_id: UUID


@router.post("/tickets/{id}/messages")
def send(id: UUID, d: Reply, r: Request, s=Depends(db), u=Depends(current)):
    c = get_case(s, u, id, True)
    check(c.status not in ("RESOLVED", "CLOSED"), "Ticket closed.")
    out = one(
        s,
        """insert into messages(tenant_id,conversation_id,sender_type,sender_id,text,client_message_id) values(:t,:c,:role,:u,:body,:k) on conflict do nothing returning id""",
        t=u.tenant_id,
        c=c.conversation_id,
        role=u.role,
        u=u.id,
        body=d.text,
        k=d.client_message_id,
    )
    if not out:
        out = found(
            one(
                s,
                "select id from messages where tenant_id=:t and conversation_id=:c and sender_id=:u and client_message_id=:k and text=:body",
                t=u.tenant_id,
                c=c.conversation_id,
                u=u.id,
                k=d.client_message_id,
                body=d.text,
            )
        )
    else:
        log(s, r, u, "REPLY", "ticket", id)
    s.commit()
    return dict(out)


class Rating(BaseModel, extra="forbid"):
    rating: int = Field(ge=1, le=5)
    comment: str = Field("", max_length=500)


@router.post("/tickets/{id}/feedback")
def rate(id: UUID, d: Rating, r: Request, s=Depends(db), u=Depends(customer)):
    c = get_case(s, u, id, True)
    check(c.status in ("RESOLVED", "CLOSED"), "Not resolved.")
    check(
        one(
            s,
            "insert into feedback(tenant_id,ticket_id,customer_id,rating,comment,resolution) values(:t,:i,:u,:rating,:comment,:res) on conflict do nothing returning id",
            t=u.tenant_id,
            i=id,
            u=u.id,
            res=c.resolution,
            **d.model_dump(),
        ),
        "Already rated.",
    )
    log(s, r, u, "RATED", "ticket", id)
    s.commit()
    return {"saved": True}
