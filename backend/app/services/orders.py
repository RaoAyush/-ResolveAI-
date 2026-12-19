from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.db import db, one, rows
from app.services.auth import customer

router = APIRouter(prefix="/orders")


class Item(BaseModel):
    name: str
    quantity: int
    unit_price_minor: int


class Order(BaseModel):
    reference: str
    total_minor: int
    currency: str
    status: str
    placed_at: datetime
    delivered_at: datetime | None


class Detail(Order):
    items: list[Item]
    delivery_note: str | None


class Page(BaseModel):
    items: list[Order]
    next_cursor: str | None


scope = "select * from orders where tenant_id=:t and customer_id=:u "


@router.get("")
def orders(
    cursor: str = Query("", pattern="^(NC-[0-9]{4,12})?$"),
    limit: int = Query(20, ge=1, le=50),
    s=Depends(db),
    u=Depends(customer),
) -> Page:
    data = rows(
        s,
        scope + "and reference>:cursor order by reference limit :n",
        t=u.tenant_id,
        u=u.id,
        cursor=cursor,
        n=limit + 1,
    ).all()
    return Page(
        items=data[:limit],
        next_cursor=data[limit - 1].reference if len(data) > limit else None,
    )


@router.get("/{reference}")
def detail(reference: str, s=Depends(db), u=Depends(customer)) -> Detail:
    o = one(s, scope + "and reference=:ref", t=u.tenant_id, u=u.id, ref=reference)
    if not o:
        raise HTTPException(404, "Order unavailable.")
    return Detail(
        **o,
        items=rows(
            s,
            "select * from order_items where tenant_id=:t and order_id=:o",
            t=u.tenant_id,
            o=o.id,
        ).all(),
    )
