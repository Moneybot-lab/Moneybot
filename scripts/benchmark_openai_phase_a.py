"""Paired synthetic route measurements. Run once for each isolated checkout."""

import importlib.util
import inspect
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

repo, candidate, outfile = map(Path, sys.argv[1:])
repo = repo.resolve()
sys.path.insert(0, str(repo))
# The reusable synthetic fixture also imports MoneyBot. Bind the target
# package first and verify both critical modules before accepting timings.
from moneybot import api
from moneybot.services.ai_advisor import AIAdvisorService

spec = importlib.util.spec_from_file_location(
    "phase_benchmark", candidate / "scripts/benchmark_portfolio_watchlist.py"
)
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
assert Path(api.__file__).resolve() == repo / "moneybot/api.py"
assert (
    Path(inspect.getfile(b.AIAdvisorService)).resolve()
    == repo / "moneybot/services/ai_advisor.py"
)
assert b.api is api and b.AIAdvisorService is AIAdvisorService
results = []


def pct(xs, p):
    return sorted(xs)[int((len(xs) - 1) * p + 0.5)]


for size in (1, 5, 20, 28):
    rows = []
    for repeat in range(20):
        with (
            tempfile.TemporaryDirectory() as tmp,
            b.scenario(tmp, size, min(size, 10), "success", 0, 0.001) as s,
        ):
            calls = []

            def post(*args, **kwargs):
                props = kwargs["json"]["text"]["format"]["schema"]["properties"]
                body = (
                    b.synthetic_commentary(kwargs["json"])
                    if "enum" in props["advice_reason"]
                    else {
                        "advice": "HOLD",
                        "advice_reason": "HOLD: synthetic reason.",
                        "risk_notes": ["one", "two"],
                        "next_checks": ["one", "two"],
                    }
                )
                calls.append(1)
                time.sleep(0.001)
                return SimpleNamespace(
                    status_code=200,
                    raise_for_status=lambda: None,
                    json=lambda: {
                        "status": "completed",
                        "output_parsed": body,
                        "output_text": json.dumps(body),
                    },
                )

            with patch.object(b.transport, "post", post):
                start = time.perf_counter()
                res = s.client.get("/api/user-watchlist/stream", buffered=False)
                iterator = iter(res.response)
                snapshot = json.loads(next(iterator))
                ready = time.perf_counter() - start
                assert snapshot["type"] == "snapshot" and not calls
                valid = []
                for chunk in iterator:
                    event = json.loads(chunk)
                    if (
                        event["type"] == "advice"
                        and event["item"]["ai_portfolio"]["mode"] == "ai_enhanced"
                    ):
                        valid.append(time.perf_counter() - start)
                assert event["type"] == "complete" and len(valid) == size, (
                    event,
                    size,
                    valid,
                )
                res.close()
                rows.append((ready, valid[0], valid[-1], len(calls)))
    results.append(
        dict(
            lots=size,
            repetitions=20,
            **{
                f"{name}_{stat}_ms": round(1000 * pct([r[i] for r in rows], p), 3)
                for i, name in enumerate(
                    ("snapshot", "first_commentary", "last_commentary")
                )
                for stat, p in (("p50", 0.5), ("p95", 0.95))
            },
            attempts=sum(r[3] for r in rows),
            successes=size * 20,
        )
    )
    outfile.write_text(json.dumps(results, indent=2))


# The browser consumes Quick Ask once per symbol. Measure the provider path twice
# per symbol with the same caller and a bounded, identical client fan-out.
from concurrent.futures import ThreadPoolExecutor

for size in (1, 5, 20):
    cold = []
    warm = []
    attempts = 0
    for repeat in range(20):
        service = AIAdvisorService(enabled=True, api_key="synthetic-only")
        calls = []

        def post(*args, **kwargs):
            body = {
                "narrative": "MoneyBot’s selected action is BUY.",
                "risk_notes": [
                    "Momentum can reverse quickly.",
                    "Keep strict risk controls and position sizing.",
                ],
                "next_checks": ["Watch RSI and volume.", "Reassess after earnings."],
            }
            calls.append(1)
            time.sleep(0.001)
            return SimpleNamespace(
                status_code=200,
                raise_for_status=lambda: None,
                json=lambda: {"status": "completed", "output_text": json.dumps(body)},
            )

        def quick(i):
            return service.enhance_quick_decision(
                symbol=f"S{i:02}",
                quick_decision={
                    "recommendation": "BUY",
                    "rationale": "Synthetic fixture",
                    "cache_scope": "synthetic-user",
                },
                signal_data={"score": 7},
                quote_data={"price": 100 + i},
            )

        with (
            patch.object(b.transport, "post", post),
            ThreadPoolExecutor(max_workers=min(5, size)) as pool,
        ):
            for times in (cold, warm):
                start = time.perf_counter()
                assert all(
                    x["mode"] == "ai_enhanced" for x in pool.map(quick, range(size))
                )
                times.append(time.perf_counter() - start)
        assert len(calls) == size
        attempts += len(calls)
    results.append(
        dict(
            clearview_symbols=size,
            repetitions=20,
            concurrency=min(5, size),
            cold_view_p50_ms=round(1000 * pct(cold, 0.5), 3),
            cold_view_p95_ms=round(1000 * pct(cold, 0.95), 3),
            warm_view_p50_ms=round(1000 * pct(warm, 0.5), 3),
            warm_view_p95_ms=round(1000 * pct(warm, 0.95), 3),
            attempts=attempts,
            cold_successes=size * 20,
            validated_cache_hits=size * 20,
        )
    )
    outfile.write_text(json.dumps(results, indent=2))
