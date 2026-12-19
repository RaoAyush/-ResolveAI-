"""Rebuild all active vectors for a named tenant with one atomic switch."""

import argparse
from uuid import uuid4

from app.db import Session, one, rows
from app.rag.knowledge import Provider, config


def rebuild(slug):
    m = Provider("gemini")
    with Session() as s:
        tenant = one(s, "select id from tenants where slug=:slug", slug=slug)
        if not tenant:
            raise ValueError("Unknown tenant")
        t = tenant.id
        sql = "select id from document_versions where tenant_id=:t and state='ACTIVE' order by id"
        versions = list(rows(s, sql, t=t))
        data = rows(
            s,
            "select c.id,c.content from document_chunks c join document_versions v on v.id=c.version_id where c.tenant_id=:t and v.tenant_id=:t and v.state='ACTIVE' order by c.id",
            t=t,
        ).all()
    if not data:
        raise ValueError("No published documents to reindex")
    vectors = []
    for i in range(0, len(data), 16):
        vectors.extend(m.embed_documents([x.content for x in data[i : i + 16]]))
    with Session.begin() as s:
        rows(s, "lock table document_versions in share row exclusive mode")
        if versions != list(rows(s, sql, t=t)):
            raise ValueError("Active versions changed. Retry.")
        for x, v in zip(data, vectors, strict=True):
            rows(
                s,
                "update document_chunks set embedding=cast(:v as vector) where tenant_id=:t and id=:i",
                v=str(v),
                t=t,
                i=x.id,
            )
        rows(
            s,
            "update document_versions set embedding_config=:cfg where tenant_id=:t and state='ACTIVE'",
            cfg=config(m),
            t=t,
        )
        rows(
            s,
            "insert into audit_events(tenant_id,actor_type,event,trace_id,entity_type,entity_id) values(:t,'operator','REINDEX_ALL',:trace,'tenant',:t)",
            t=t,
            trace=uuid4(),
        )
    return len(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tenant")
    print("Chunks reindexed", rebuild(parser.parse_args().tenant))
