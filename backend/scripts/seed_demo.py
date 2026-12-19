import os

from argon2 import PasswordHasher

from app.db import Session, one, rows


def seed():
    password = os.environ["DEMO_PASSWORD"]
    if (
        os.getenv("APP_ENV", "development") not in ("development", "test")
        or len(password) < 12
    ):
        raise ValueError("Local only. Set DEMO_PASSWORD (12+ characters)")
    with Session.begin() as s:
        for slug, name, n in [("novacart", "NovaCart", 10), ("sandbox", "Sandbox", 1)]:
            t = one(
                s,
                "insert into tenants(slug,name) values(:slug,:name) on conflict do nothing returning id",
                slug=slug,
                name=name,
            )
            if not t:
                continue
            for role, count in [
                ("customer", n),
                ("agent", 3 if n == 10 else 1),
                ("admin", 1),
            ]:
                for i in range(count):
                    a = {"t": t.id}
                    u = one(
                        s,
                        "insert into users(tenant_id,email,password_hash,role) values(:t,:email,:p,:r) returning id",
                        **a,
                        email=f"{role}{i + 1}@example.com",
                        p=PasswordHasher().hash(password),
                        r=role,
                    )
                    if role != "customer":
                        continue
                    for j, item in enumerate(
                        ["Canvas backpack", "Desk lamp", "Travel mug", "Notebook"]
                    ):
                        k = i * 4 + j
                        status = [
                            "PACKING",
                            "SHIPPED",
                            "DELIVERED",
                            "PLACED",
                            "CANCELLED",
                        ][k % 5]
                        price = 29900 + 1000 * k
                        o = one(
                            s,
                            """insert into orders(tenant_id,customer_id,reference,status,total_minor,address,placed_at,delivered_at)
      values(:t,:u,:ref,:status,:price,'Demo Lane',now()-interval '5 days',case when :status='DELIVERED' then now()-interval '2 days' end) returning id""",
                            **a,
                            u=u.id,
                            ref=f"NC-{1001 + k}",
                            status=status,
                            price=price,
                        )
                        rows(
                            s,
                            "insert into order_items(tenant_id,order_id,sku,name,quantity,unit_price_minor) values(:t,:o,:sku,:item,1,:price)",
                            **a,
                            o=o.id,
                            sku=f"S{j}",
                            item=item,
                            price=price,
                        )
                        rows(
                            s,
                            "insert into order_events(tenant_id,order_id,event_type,status) values(:t,:o,'SEEDED',:status)",
                            **a,
                            o=o.id,
                            status=status,
                        )

            if slug == "novacart":
                from app.services.cases import open_ticket

                for email, category, question in [
                    (
                        "customer8@example.com",
                        "PAYMENT_ISSUE",
                        "I need help checking a failed payment.",
                    ),
                    (
                        "customer9@example.com",
                        "COMPLAINT",
                        "My package arrived damaged. Can someone help?",
                    ),
                ]:
                    who = one(
                        s,
                        "select id,tenant_id from users where tenant_id=:t and email=:e",
                        t=t.id,
                        e=email,
                    )
                    cid = one(
                        s,
                        "insert into conversations(tenant_id,customer_id,title) values(:t,:u,'Demo case') returning id",
                        t=t.id,
                        u=who.id,
                    ).id
                    rows(
                        s,
                        "insert into messages(tenant_id,conversation_id,sender_id,sender_type,text) values(:t,:c,:u,'customer',:q)",
                        t=t.id,
                        c=cid,
                        u=who.id,
                        q=question,
                    )
                    open_ticket(s, who, cid, category)
    from app.rag.knowledge import seed_knowledge

    seed_knowledge()


if __name__ == "__main__":
    seed()
