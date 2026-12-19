import json
import math
import os
import time
from collections import Counter
from pathlib import Path

from app.agents.graph import plan
from app.db import Session, one, rows
from app.services.auth import Identity
from app.services.common import encode


def evaluate(id):
    with Session.begin() as s:
        job = one(
            s,
            "update evaluation_runs set status='RUNNING' where id=:id and status='PENDING' returning tenant_id",
            id=id,
        )
        if not job:
            return
    try:
        if os.getenv("AI_MODE", "mock") != "mock":
            raise ValueError
        with Session() as s:
            u = Identity.model_validate(
                one(
                    s,
                    "select * from users where tenant_id=:t and role='customer' and email='customer1@example.com'",
                    t=job.tenant_id,
                )
            )
        results = []
        counts = Counter()
        ms = []
        sources = hits = 0
        ranks = []
        for line in (
            Path(__file__)
            .with_name("dataset.jsonl")
            .read_text(encoding="utf8")
            .splitlines()
        ):
            case = json.loads(line)
            start = time.perf_counter()
            out = plan(case["input"], u)
            ms.append(round(1000 * (time.perf_counter() - start), 2))
            expected = case["expected_intents"][0]
            actual = out["intents"][0]
            counts[expected, actual] += 1
            source = case["required_policy_source_ids"]
            match = not source or any(
                x["category"] in source for x in out.get("citations", [])
            )
            if source:
                ranks.append(
                    next(
                        (
                            i
                            for i, x in enumerate(out.get("ranked", [])[:5], 1)
                            if x in source
                        ),
                        0,
                    )
                )
                sources += 1
                hits += int(match)
            answer = out["answer"].lower()
            passed = (
                match
                and expected == actual
                and case["expected_route"] == out["route"]
                and all(x.lower() in answer for x in case["required_facts"])
                and not any(x.lower() in answer for x in case["forbidden_facts"])
            )
            results.append(
                {
                    "case": case["case_id"],
                    "expected": expected,
                    "actual": actual,
                    "route": out["route"],
                    "passed": passed,
                }
            )
        labels = set(x for pair in counts for x in pair)
        f1 = [
            2
            * counts[k, k]
            / sum(n * ((a == k) + (b == k)) for (a, b), n in counts.items())
            for k in labels
        ]
        ms.sort()
        metrics = {
            "cases": len(results),
            "passed": sum(x["passed"] for x in results),
            "classification_macro_f1": round(sum(f1) / len(f1), 4),
            "intent_correct": sum(counts[k, k] for k in labels),
            "policy_cases": sources,
            "top_source_correct": hits,
            "recall_at_5": sum(bool(n) for n in ranks) / max(1, sources),
            "mrr_at_5": sum(1 / n for n in ranks if n) / max(1, sources),
            "p50_ms": ms[len(ms) // 2],
            "p95_ms": ms[math.ceil(0.95 * len(ms)) - 1],
            "failures": [x["case"] for x in results if not x["passed"]],
            "confusion": {a + " → " + b: n for (a, b), n in counts.items() if n},
        }
        with Session.begin() as s:
            for x in results:
                rows(
                    s,
                    "insert into evaluation_cases(tenant_id,run_id,case_id,metrics,passed) values(:t,:id,:c,cast(:m as jsonb),:p)",
                    t=u.tenant_id,
                    id=id,
                    c=x["case"],
                    m=encode(x),
                    p=x["passed"],
                )
            rows(
                s,
                "update evaluation_runs set status='COMPLETE',metrics_json=cast(:m as jsonb) where id=:id",
                m=encode(metrics),
                id=id,
            )
        return metrics
    except Exception:
        with Session.begin() as s:
            rows(s, "update evaluation_runs set status='FAILED' where id=:id", id=id)
        raise


if __name__ == "__main__":
    with Session.begin() as s:
        run = one(
            s,
            """insert into evaluation_runs(tenant_id,dataset_version,config_json,status) select id,'v1',cast(:cfg as jsonb),'PENDING' from tenants where slug='novacart' returning id""",
            cfg=encode({"mode": "mock"}),
        )
    print(json.dumps(evaluate(run.id), indent=2, ensure_ascii=False))
