import json
import os
import time
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as HTTPError

from app.db import Session, cache, one
from app.llm.resilience import trace
from app.rag import knowledge
from app.services import admin, auth, cases, chat, orders

app = FastAPI(title="ResolveAI", version="1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=auth.origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Authorization", "Content-Type"],
)


def error(r, status, msg):
    return JSONResponse(
        {"code": f"HTTP_{status}", "message": msg, "request_id": str(r.state.rid)},
        status_code=status,
    )


@app.exception_handler(HTTPError)
async def http_error(r, e):
    return error(r, e.status_code, e.detail)


@app.exception_handler(RequestValidationError)
async def invalid(r, e):
    return error(r, 422, "Check input fields, lengths and required values.")


@app.middleware("http")
async def log(r: Request, call_next):
    r.state.rid = uuid4()
    trace.set(str(r.state.rid))
    start = time.monotonic()
    try:
        if r.method in ("POST", "PATCH") and (
            not r.headers.get("content-length", "").isdigit()
            or int(r.headers["content-length"])
            > (10600000 if r.url.path.startswith("/api/v1/admin/documents") else 32768)
        ):
            out = error(r, 413, "Invalid body size.")
        elif (
            r.method in ("POST", "PATCH")
            and r.headers.get("origin")
            and r.headers["origin"] not in auth.origins
        ):
            out = error(r, 403, "Invalid origin.")
        else:
            out = await call_next(r)
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "request_id": str(r.state.rid)}))
        out = error(r, 503, "Service unavailable.")
    out.headers.update(
        {
            "X-Request-ID": str(r.state.rid),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
        }
    )
    print(
        json.dumps(
            {
                "request_id": str(r.state.rid),
                "mode": os.getenv("AI_MODE", "mock"),
                "status": out.status_code,
                "ms": int(1000 * (time.monotonic() - start)),
            }
        )
    )
    return out


@app.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "live"}


@app.get("/health/ready")
def ready() -> dict[str, str]:
    if os.getenv("AI_MODE", "mock") != "mock" and (
        os.getenv("AI_MODE") != "live"
        or not all(
            os.getenv(k)
            for k in (
                "GROQ_API_KEY",
                "GEMINI_API_KEY",
                "GROQ_CHAT_MODEL",
                "GEMINI_CHAT_MODEL",
                "GEMINI_EMBED_MODEL",
            )
        )
    ):
        raise HTTPException(503, "Live configuration unavailable.")
    with Session() as s:
        if not cache.ping() or not one(
            s,
            "select 1 from alembic_version where version_num='platform' and exists(select from pg_extension where extname='vector')",
        ):
            raise HTTPException(503, "Not ready.")
    return {"status": "ready"}


for router in [
    auth.router,
    orders.router,
    chat.router,
    knowledge.router,
    cases.router,
    admin.router,
]:
    app.include_router(router, prefix="/api/v1")
