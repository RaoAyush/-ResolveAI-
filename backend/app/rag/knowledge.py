import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Form, Request, UploadFile

from app.db import Session, db, one, rows
from app.llm.providers import Provider
from app.services.common import admin, check, encode, found, log, rules

router = APIRouter(prefix="/admin")


def config(m):
    return f"{m.mode}:{m.embedding if m.mode == 'live' else 'lexical-v2'}:{m.dim}"


def prepare(pages):
    m = Provider("gemini")
    chunks = []
    for page, text in enumerate(pages, 1):
        words = text.split()
        for start in range(0, len(words), 320):
            body = " ".join(words[start : start + 400])
            chunks.append(
                {
                    "page": page,
                    "body": body,
                    "section": text.strip().splitlines()[0][:80],
                }
            )
            if start + 400 >= len(words):
                break
    check(0 < len(chunks) <= 250, "No searchable text or document too large.", 422)
    for i in range(0, len(chunks), 16):
        batch = chunks[i : i + 16]
        for c, v in zip(
            batch, m.embed_documents([x["body"] for x in batch]), strict=True
        ):
            c["v"] = str(v)
    return config(m), chunks


def save(s, t, doc, key, digest, prepared, state="DRAFT"):
    cfg, chunks = prepared
    found(
        one(
            s,
            "select id from documents where id=:d and tenant_id=:t for update",
            d=doc,
            t=t,
        )
    )
    check(
        not one(
            s,
            "select id from document_versions where document_id=:d and checksum=:h",
            d=doc,
            h=digest,
        ),
        "This version already exists.",
    )
    v = one(
        s,
        """insert into document_versions(tenant_id,document_id,version_no,file_key,checksum,embedding_config,state,effective_at) select :t,:d,coalesce(max(version_no),0)+1,:k,:h,:cfg,:state,now() from document_versions where document_id=:d returning *""",
        t=t,
        d=doc,
        k=key,
        h=digest,
        cfg=cfg,
        state=state,
    )
    rows(
        s,
        "insert into ingestion_jobs(tenant_id,version_id,status,error_code) values(:t,:v,:status,:err)",
        t=t,
        v=v.id,
        status="READY" if chunks else "FAILED",
        err=None if chunks else "EMBEDDING_FAILED",
    )
    for n, c in enumerate(chunks):
        rows(
            s,
            "insert into document_chunks(tenant_id,version_id,page,section,content,ordinal,embedding) values(:t,:id,:page,:section,:body,:n,cast(:v as vector))",
            t=t,
            id=v.id,
            n=n,
            **c,
        )
    return v


def seed_knowledge():
    with Session.begin() as s:
        for t in rows(
            s, "select id,slug from tenants where slug in ('novacart','sandbox')"
        ):
            if one(s, "select id from policy_rulesets where tenant_id=:t", t=t.id):
                continue
            rows(
                s,
                """insert into policy_rulesets(tenant_id,version_no,typed_rules_json,state) values(:t,1,cast(:data as jsonb),'ACTIVE')""",
                t=t.id,
                data=encode(
                    {"return_days": 14, "allow_notes": True, "allow_cancellation": True}
                ),
            )
            if os.getenv("AI_MODE", "mock") != "mock":
                continue
            for p in sorted(
                (Path(__file__).resolve().parents[2] / "sample_data/policies").glob(
                    "*.md"
                )
            ):
                body = p.read_text(encoding="utf8")
                doc = one(
                    s,
                    "insert into documents(tenant_id,title,category) values(:t,:title,:c) returning id",
                    t=t.id,
                    title=body.splitlines()[0][2:],
                    c=p.stem,
                )
                for state in (
                    ["RETIRED", "ACTIVE", "DRAFT"]
                    if p.stem == "returns"
                    else ["ACTIVE"]
                ):
                    content = (
                        body
                        if state == "ACTIVE"
                        else state + " historical test copy. " + body
                    )
                    save(
                        s,
                        t.id,
                        doc.id,
                        p.name,
                        hashlib.sha256(content.encode()).hexdigest(),
                        prepare([content]),
                        state,
                    )


@router.get("/documents")
def documents(u=Depends(admin), s=Depends(db)):
    return [
        dict(x)
        for x in rows(
            s,
            """select d.title,d.category,v.*,j.id job_id,j.status,j.error_code from documents d join document_versions v on d.id=v.document_id join ingestion_jobs j on j.version_id=v.id where d.tenant_id=:t and v.tenant_id=:t order by v.created_at desc,v.version_no desc""",
            t=u.tenant_id,
        )
    ]


@router.get("/documents/{doc}")
def preview(doc: UUID, u=Depends(admin), s=Depends(db)):
    return [
        dict(x)
        for x in rows(
            s,
            "select c.page,c.content,c.section,v.version_no from document_chunks c join document_versions v on v.id=c.version_id where v.document_id=:d and c.tenant_id=:t and v.tenant_id=:t order by version_no desc,ordinal limit 250",
            d=doc,
            t=u.tenant_id,
        )
    ]


@router.get("/jobs/{job}")
def job(job: UUID, u=Depends(admin), s=Depends(db)):
    return dict(
        found(
            one(
                s,
                "select * from ingestion_jobs where id=:id and tenant_id=:t",
                id=job,
                t=u.tenant_id,
            )
        )
    )


@router.post("/documents")
@router.post("/documents/{doc}/versions")
def upload(
    r: Request,
    file: UploadFile,
    title: str = Form(min_length=1, max_length=120),
    category: str = Form("general", max_length=50),
    doc: UUID | None = None,
    u=Depends(admin),
    s=Depends(db),
):
    name = file.filename or ""
    ext = name.split(".")[-1].lower()
    mime = {
        "pdf": ["application/pdf"],
        "docx": [
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ],
        "txt": ["text/plain"],
        "md": ["text/markdown", "text/plain", "application/octet-stream"],
    }
    check(
        ext in mime
        and file.content_type in mime[ext]
        and not re.search(r"[/\\]|\.\.", name),
        "Invalid filename or format.",
        422,
    )
    data = file.file.read(10485761)
    check(
        0 < len(data) <= int(os.getenv("MAX_UPLOAD_MB", "10")) * 1048576,
        "Empty or oversized document.",
        413,
    )
    if doc:
        found(
            one(
                s,
                "select id from documents where id=:id and tenant_id=:t",
                id=doc,
                t=u.tenant_id,
            )
        )
    s.commit()
    try:
        pages = json.loads(
            subprocess.run(
                [sys.executable, "-m", "app.rag.parse", ext],
                input=data,
                capture_output=True,
                timeout=16,
                check=True,
            ).stdout
        )
    except Exception:
        check(False, "Cannot parse this document.", 422)
    check(
        len(pages) <= int(os.getenv("MAX_DOCUMENT_PAGES", "100")),
        "Page limit exceeded.",
        422,
    )
    try:
        prepared = prepare(pages)
    except (ValueError, RuntimeError, ConnectionError):
        prepared = ("failed", [])
    except Exception as e:
        if getattr(e, "status_code", None) == 422:
            raise
        prepared = ("failed", [])
    directory = Path(os.getenv("UPLOAD_DIR", "private_uploads"))
    directory.mkdir(parents=True, exist_ok=True)
    key = uuid4().hex + "." + ext
    if not doc:
        doc = one(
            s,
            "insert into documents(tenant_id,title,category,created_by) values(:t,:title,:cat,:u) returning id",
            t=u.tenant_id,
            title=title,
            cat=category,
            u=u.id,
        ).id
    v = save(s, u.tenant_id, doc, key, hashlib.sha256(data).hexdigest(), prepared)
    log(s, r, u, "INGEST", "version", v.id)
    (directory / key).write_bytes(data)
    s.commit()
    return dict(v)


@router.post("/versions/{id}/{operation}")
def change(id: UUID, operation: str, r: Request, u=Depends(admin), s=Depends(db)):
    t = u.tenant_id
    a = {"id": id, "t": t}
    v = found(
        one(s, "select * from document_versions where id=:id and tenant_id=:t", **a)
    )
    check(operation in ["publish", "retire", "reindex"], "Invalid operation", 422)
    if operation == "reindex":
        data = rows(
            s,
            "select id,content from document_chunks where version_id=:id and tenant_id=:t order by ordinal",
            **a,
        ).all()
        check(data, "Upload a readable version first.")
        s.commit()
        m = Provider("gemini")
        vs = []
        for i in range(0, len(data), 16):
            vs += m.embed_documents([x.content for x in data[i : i + 16]])
        one(
            s,
            "select id from document_versions where id=:id and tenant_id=:t for update",
            **a,
        )
        for x, vec in zip(data, vs, strict=True):
            rows(
                s,
                "update document_chunks set embedding=cast(:vec as vector) where id=:c and tenant_id=:t",
                t=t,
                c=x.id,
                vec=str(vec),
            )
        rows(
            s,
            "update document_versions set embedding_config=:cfg where id=:id and tenant_id=:t",
            cfg=config(m),
            **a,
        )
    else:
        one(
            s,
            "select id from documents where id=:d and tenant_id=:t for update",
            d=v.document_id,
            t=t,
        )
        v = found(
            one(
                s,
                "select * from document_versions where id=:id and tenant_id=:t for update",
                **a,
            )
        )
        if operation == "publish":
            check(
                v.state == "DRAFT" and v.embedding_config == config(Provider("gemini")),
                "Requires a ready, compatible draft.",
            )
            chunks = rows(
                s,
                "select content from document_chunks where version_id=:id and tenant_id=:t",
                **a,
            ).all()
            check(chunks, "No content.")
            days = rules(s, t, True).typed_rules_json["return_days"]
            for x in chunks:
                if "return" in x.content.lower():
                    check(
                        all(
                            int(d) == days
                            for d in re.findall(
                                r"(\d+)\s*(?:calendar )?days?", x.content, re.I
                            )
                        ),
                        "Return window conflicts with the active rules.",
                    )
            rows(
                s,
                "update document_versions set state='RETIRED' where tenant_id=:t and document_id=:d and state='ACTIVE'",
                t=t,
                d=v.document_id,
            )
        else:
            check(v.state == "ACTIVE", "Only active versions can be retired.")
        rows(
            s,
            "update document_versions set state=:state,effective_at=now() where id=:id and tenant_id=:t",
            state="ACTIVE" if operation == "publish" else "RETIRED",
            **a,
        )
    log(s, r, u, operation, "version", id)
    s.commit()
    return {"ok": True}
