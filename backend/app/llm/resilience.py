import json
import os
import random
import time
from contextvars import ContextVar
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from threading import Lock
from uuid import uuid4

trace = ContextVar("trace", default=None)
lock = Lock()
circuits = {}


def retry_delay(exc, attempt):
    headers = getattr(getattr(exc, "response", None), "headers", {}) or {}
    value = headers.get("retry-after") or headers.get("Retry-After")
    if value is not None:
        try:
            return max(0, float(value))
        except ValueError:
            try:
                return max(
                    0,
                    (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds(),
                )
            except Exception:
                return 60
    return random.uniform(0.15, 0.35) * 2**attempt


def call(provider, model, fn):
    key = (provider, model)
    start = time.monotonic()
    rid = trace.get() or str(uuid4())
    timeout = int(os.getenv("AI_TIMEOUT_SECONDS", "25"))
    with lock:
        failures, until = circuits.get(key, (0, 0))
        if start < until:
            raise RuntimeError("Provider temporarily unavailable")
    attempts = 1 + min(3, max(0, int(os.getenv("AI_MAX_RETRIES", "2"))))
    for i in range(attempts):
        if os.getenv("AI_MODE") == "live":
            from app.db import cache

            bucket = f"ai:{int(time.time() / 3600)}"
            n, _ = cache.pipeline().incr(bucket).expire(bucket, 3700).execute()
            if n > int(os.getenv("AI_HOURLY_CALL_LIMIT", "100")):
                raise RuntimeError("Hourly budget reached")
        info = {"provider": provider, "model": model, "trace": rid, "attempt": i + 1}
        try:
            result = fn()
            with lock:
                circuits.pop(key, None)
            info.update(status="OK", tokens=getattr(result, "tokens", None))
            return result
        except Exception as exc:
            code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
            info["status"] = str(code) if isinstance(code, int) else type(exc).__name__
            delay = retry_delay(exc, i)
            if code not in (429, 500, 502, 503, 504) and not isinstance(
                exc, TimeoutError
            ):
                raise
            if i + 1 == attempts or time.monotonic() - start + delay >= timeout:
                with lock:
                    failures = circuits.get(key, (0, 0))[0] + 1
                    circuits[key] = (
                        failures,
                        time.monotonic() + max(delay, 30 if failures >= 3 else 0),
                    )
                raise
            time.sleep(delay)
        finally:
            info["elapsed_ms"] = int(1000 * (time.monotonic() - start))
            print(json.dumps(info))
