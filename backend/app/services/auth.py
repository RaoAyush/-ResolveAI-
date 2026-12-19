import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.db import cache, db, one, rows

router = APIRouter(prefix="/auth")
origins = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
secret = os.environ["JWT_SECRET"]
if len(secret) < 32 or secret.startswith("replace-"):
    raise ValueError("Provide a random JWT_SECRET")
issuer = os.getenv("JWT_ISSUER", "resolveai")
ph = PasswordHasher()
dummy = ph.hash(secrets.token_hex())
cookie_path = "/api/v1/auth"


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_slug: str = Field(pattern="^[a-z0-9-]{1,50}$")
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class Identity(BaseModel):
    id: UUID
    tenant_id: UUID
    email: str
    role: str


class Tokens(BaseModel):
    access_token: str
    user: Identity
    ai_mode: str


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def audit(s, r, u, event):
    rows(
        s,
        "insert into audit_events(tenant_id,actor_id,actor_type,trace_id,entity_type,entity_id,event) values(:t,:u,:role,:rid,'user',:u,:event)",
        t=u.tenant_id,
        u=u.id,
        role=u.role,
        rid=r.state.rid,
        event=event,
    )


def limit(r, key):
    bucket = key + ":" + str(int(datetime.now().timestamp() / 60))
    count, _ = cache.pipeline().incr(bucket).expire(bucket, 65).execute()
    if count > (60 if key.startswith("turn:") else 15):
        raise HTTPException(429, "Wait a minute before trying again.")


def issue(s, r, response, u, family):
    raw = secrets.token_urlsafe(48)
    now = datetime.now(UTC)
    session = one(
        s,
        "insert into refresh_sessions(tenant_id,user_id,token_hash,expires_at,rotation_family,role) values(:t,:u,:h,:exp,:f,:role) returning id",
        t=u.tenant_id,
        u=u.id,
        h=digest(raw),
        exp=now + timedelta(days=int(os.getenv("REFRESH_TOKEN_DAYS", "7"))),
        f=family,
        role=u.role,
    )
    token = jwt.encode(
        {
            "sub": str(u.id),
            "sid": str(session.id),
            "iss": issuer,
            "aud": "resolveai-api",
            "exp": now
            + timedelta(minutes=int(os.getenv("ACCESS_TOKEN_MINUTES", "15"))),
        },
        secret,
        algorithm="HS256",
    )
    audit(s, r, u, "SESSION_ISSUED")
    s.commit()
    response.set_cookie(
        "refresh",
        raw,
        httponly=True,
        secure=os.getenv("APP_ENV") == "production",
        samesite="strict",
        path=cookie_path,
        max_age=int(os.getenv("REFRESH_TOKEN_DAYS", "7")) * 86400,
    )
    return Tokens(
        access_token=token,
        user=Identity.model_validate(u),
        ai_mode=os.getenv("AI_MODE", "mock"),
    )


@router.post("/register", status_code=201)
def register(c: Credentials, r: Request, response: Response, s=Depends(db)) -> Tokens:
    limit(r, "signup:" + r.client.host)
    u = one(
        s,
        """insert into users(tenant_id,email,password_hash,role) select id,:e,:p,'customer' from tenants where slug=:slug on conflict do nothing returning *""",
        e=c.email.lower(),
        p=ph.hash(c.password),
        slug=c.tenant_slug,
    )
    if not u:
        raise HTTPException(409, "Cannot register this account.")
    audit(s, r, u, "REGISTERED")
    return issue(s, r, response, u, uuid4())


@router.post("/login")
def login(c: Credentials, r: Request, response: Response, s=Depends(db)) -> Tokens:
    limit(r, "login:" + r.client.host)
    u = one(
        s,
        "select u.* from users u join tenants t on t.id=u.tenant_id where t.slug=:slug and u.email=:e and u.status='active'",
        slug=c.tenant_slug,
        e=c.email.lower(),
    )
    try:
        ph.verify(u.password_hash if u else dummy, c.password)
    except VerifyMismatchError:
        raise HTTPException(401, "Invalid credentials.")
    if not u:
        raise HTTPException(401, "Invalid credentials.")
    return issue(s, r, response, u, uuid4())


def rotate(r, s, logout=False):
    if r.headers.get("origin") not in origins:
        raise HTTPException(403, "Invalid origin.")
    entry = one(
        s,
        """select u.*,f.rotation_family,f.id as sid,f.revoked_at is null and f.expires_at>now() and f.role=u.role and u.status='active' as valid from refresh_sessions f join users u on u.id=f.user_id and u.tenant_id=f.tenant_id where token_hash=:h for update""",
        h=digest(r.cookies.get("refresh", "")),
    )
    if entry:
        if logout or not entry.valid:
            rows(
                s,
                "update refresh_sessions set revoked_at=now() where rotation_family=:f and revoked_at is null",
                f=entry.rotation_family,
            )
            audit(s, r, entry, "LOGOUT" if logout else "FAMILY_REVOKED")
            s.commit()
        else:
            rows(
                s,
                "update refresh_sessions set revoked_at=now() where id=:i",
                i=entry.sid,
            )
            return entry
    if not logout:
        raise HTTPException(401, "Sign in again.")


@router.post("/refresh")
def refresh(r: Request, response: Response, s=Depends(db)) -> Tokens:
    u = rotate(r, s)
    return issue(s, r, response, u, u.rotation_family)


@router.post("/logout")
def logout(r: Request, response: Response, s=Depends(db)) -> dict[str, bool]:
    rotate(r, s, True)
    response.delete_cookie("refresh", path=cookie_path)
    return {"signed_out": True}


bearer = HTTPBearer(auto_error=False)


@router.get("/me")
def current(
    auth: HTTPAuthorizationCredentials | None = Depends(bearer),
    s=Depends(db),
) -> Identity:
    try:
        data = jwt.decode(
            auth.credentials if auth else "",
            secret,
            algorithms=["HS256"],
            issuer=issuer,
            audience="resolveai-api",
            options={"require": ["sub", "sid", "exp"]},
        )
        u = one(
            s,
            """select u.* from users u join refresh_sessions f on u.id=f.user_id and f.tenant_id=u.tenant_id where u.id=:uid and f.id=:sid and u.status='active' and u.role=f.role and f.revoked_at is null and f.expires_at>now()""",
            uid=UUID(data["sub"]),
            sid=UUID(data["sid"]),
        )
        if u:
            return Identity.model_validate(u)
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError):
        pass
    raise HTTPException(401, "Sign in again.")


def customer(u=Depends(current)):
    if u.role != "customer":
        raise HTTPException(403, "Customer access required.")
    return u
