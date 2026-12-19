from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.llm.providers import Classification, Provider


def test_embeddings(monkeypatch):
    monkeypatch.setenv("AI_MODE", "mock")
    m = Provider("gemini")
    assert m.embed_queries(["x"]) == m.embed_documents(["x"])
    with pytest.raises(ValueError):
        Provider("groq").embed_documents(["x"])
    m.mode = "live"
    m.embedding = "fixture"
    m.client = SimpleNamespace(
        models=SimpleNamespace(
            embed_content=lambda **kw: SimpleNamespace(
                embeddings=[SimpleNamespace(values=[1, 2])]
            )
        )
    )
    with pytest.raises(ValueError, match="EMBEDDING_DIM"):
        m.embed_queries(["x"])


def test_repair(monkeypatch):
    monkeypatch.setenv("AI_MODE", "mock")
    g = Provider("groq")
    assert (
        g.generate_structured(
            ["Mera NC-1001 order kaha hai"], Classification, "classify"
        ).language
        == "hinglish"
    )
    calls = []

    def broken(*args):
        calls.append(1)
        return SimpleNamespace(text="{}")

    g.mode = "live"
    g.generate_text = broken
    with pytest.raises(ValidationError):
        g.generate_structured(["hello"], Classification, "classify")
    assert len(calls) == 2


def test_retries(monkeypatch):
    from app.llm.resilience import call

    monkeypatch.setenv("AI_MODE", "mock")
    monkeypatch.setenv("AI_MAX_RETRIES", "2")
    monkeypatch.setattr("time.sleep", lambda _: None)
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            e = Exception()
            e.status_code = 429
            raise e
        return "ok"

    assert call("groq", "fixture", flaky) == "ok" and len(calls) == 3
