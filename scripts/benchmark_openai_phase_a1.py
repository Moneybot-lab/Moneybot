"""Offline Phase A.1 observations. See phase_a1_benchmark_protocol.md for the design."""

import argparse
import gc
import hashlib
import importlib.metadata
import importlib.util
import inspect
import json
import os
from pathlib import Path
import platform
import resource
import runpy
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch
import weakref

ORIGINAL = "b70e9fffdd9131a839c27c5cc8279916a08cae048ba18b1bd008debdac647176"
FIXTURE = "22bf47628fdbf34c2213e53f202ab56e4f6f1c357784272a267829298e5e7cef"
SIZES = (1, 5, 20, 28)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def setup(repo, fixtures):
    sys.path.insert(0, str(repo))
    from moneybot import api
    from moneybot.services.ai_advisor import AIAdvisorService

    files = {}
    for module, rel in [
        (api, "moneybot/api.py"),
        (AIAdvisorService, "moneybot/services/ai_advisor.py"),
    ]:
        path = Path(inspect.getfile(module)).resolve()
        assert path == repo / rel
        assert git(repo, "show", f"HEAD:{rel}") == path.read_bytes()
        files[rel] = digest(path)
    original = fixtures / "scripts/benchmark_openai_phase_a.py"
    fixture = fixtures / "scripts/benchmark_portfolio_watchlist.py"
    assert digest(original) == ORIGINAL and digest(fixture) == FIXTURE
    spec = importlib.util.spec_from_file_location("phase_benchmark", fixture)
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    assert b.api is api and b.AIAdvisorService is AIAdvisorService
    meta = {
        "checkout": str(repo),
        "commit": git(repo, "rev-parse", "HEAD").decode().strip(),
        "imported_source_sha256": files,
        "original_source_sha256": ORIGINAL,
        "scenario_sha256": FIXTURE,
        "affinity": sorted(os.sched_getaffinity(0)),
        "python": sys.version.split()[0],
        "kernel": platform.release(),
        "gc_enabled": gc.isenabled(),
        "gc_thresholds": gc.get_threshold(),
        "clock": time.get_clock_info("perf_counter").implementation,
        "thread_clock": time.get_clock_info("thread_time").implementation,
        "fixture": "Temporary Flask app, in-memory SQLite, cold synthetic market data, 0/1 ms market/inference delays",
    }
    assert meta["affinity"] == [0] and meta["gc_enabled"]
    return b, original, meta


def original_gate(repo, fixtures, original, outdir):
    # Observe only the original script's seven cohort writes after all samples
    # for each size are complete. The request and its timers stay byte-identical.
    raw = []
    collected = outdir.with_suffix(".aggregate")
    write = Path.write_text

    def capture(path, value, *args, **kwargs):
        if path == collected:
            caller = sys._getframe(1)
            assert Path(caller.f_code.co_filename).resolve() == original
            scope = caller.f_locals
            if "lots" in scope["results"][-1]:
                raw.extend(
                    dict(
                        lots=scope["size"],
                        repeat=i + 1,
                        snapshot_ms=1000 * r[0],
                        first_ms=1000 * r[1],
                        last_ms=1000 * r[2],
                        attempts=r[3],
                        successes=scope["size"],
                        attempts_at_snapshot=0,
                    )
                    for i, r in enumerate(scope["rows"])
                )
            else:
                raw.extend(
                    dict(
                        symbols=scope["size"],
                        repeat=i + 1,
                        cold_ms=c * 1000,
                        warm_ms=w * 1000,
                    )
                    for i, (c, w) in enumerate(zip(scope["cold"], scope["warm"]))
                )
        return write(path, value, *args, **kwargs)

    with (
        patch.object(Path, "write_text", capture),
        patch.object(
            sys, "argv", [str(original), str(repo), str(fixtures), str(collected)]
        ),
    ):
        runpy.run_path(str(original), run_name="__main__")
    assert len(raw) == 140
    return {"rows": raw, "original_aggregates": json.loads(collected.read_text())}


class CollectionMeter:
    """CPython GC callback with no object graph traversals in the timed window."""

    def __init__(self):
        self.started = 0
        self.pauses = []

    def record(self, phase, info):
        if phase == "start":
            self.started = time.perf_counter_ns()
        else:
            self.pauses.append(
                (
                    info["generation"],
                    (time.perf_counter_ns() - self.started) / 1e6,
                    info["collected"],
                    info["uncollectable"],
                )
            )


def mock_post(b, calls):
    def post(*args, **kwargs):
        payload = kwargs["json"]
        fields = payload["text"]["format"]["schema"]["properties"]
        if "enum" in fields["advice_reason"]:
            body = b.synthetic_commentary(payload)
        else:
            body = {
                "advice": "HOLD",
                "advice_reason": "HOLD: synthetic reason.",
                "risk_notes": ["one", "two"],
                "next_checks": ["one", "two"],
            }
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

    return post


def state():
    from flask import has_app_context, has_request_context

    return {
        "fds": len(os.listdir("/proc/self/fd")),
        "threads": threading.active_count(),
        "request_context": has_request_context(),
        "app_context": has_app_context(),
        "allocated_blocks": sys.getallocatedblocks(),
    }


def sample(b, scene, size, diagnostic=False, profile=None):
    calls = []
    meter = CollectionMeter()
    before = gc.get_count()
    before_blocks = sys.getallocatedblocks()
    switches = resource.getrusage(resource.RUSAGE_THREAD)
    if diagnostic:
        scene.m.reset()
    with patch.object(b.transport, "post", mock_post(b, calls)):
        gc.callbacks.append(meter.record)
        if profile is not None:
            profile.enable()
        try:
            cpu_start = time.thread_time_ns()
            start = time.perf_counter_ns()
            response = scene.client.get("/api/user-watchlist/stream", buffered=False)
            iterator = iter(response.response)
            snapshot = json.loads(next(iterator))
            first = time.perf_counter_ns()
            cpu_end = time.thread_time_ns()
        finally:
            if profile is not None:
                profile.disable()
            gc.callbacks.remove(meter.record)
        try:
            assert (
                snapshot["type"] == "snapshot"
                and len(snapshot["enriched_items"]) == size
                and not calls
            )
            after_switches = resource.getrusage(resource.RUSAGE_THREAD)
            counters = gc.get_count()
            blocks_delta = sys.getallocatedblocks() - before_blocks
            if diagnostic:
                stages = {
                    k: [v["calls"], round(1000 * v["seconds"], 4)]
                    for k, v in scene.m.stages.items()
                }
                snapshot_bytes = len(
                    json.dumps(snapshot, separators=(",", ":")).encode()
                )
            receipts = []
            ids = []
            for chunk in iterator:
                event = json.loads(chunk)
                if (
                    event["type"] == "advice"
                    and event["item"]["ai_portfolio"]["mode"] == "ai_enhanced"
                ):
                    receipts.append(time.perf_counter_ns())
                    ids.append(event["item"]["id"])
            expected = {row["id"] for row in snapshot["enriched_items"]}
            assert (
                event["type"] == "complete"
                and set(ids) == expected
                and len(ids) == len(calls) == size
            )
        finally:
            response.close()
    row = {
        "snapshot_ms": (first - start) / 1e6,
        "cpu_ms": (cpu_end - cpu_start) / 1e6,
        "first_ms": (receipts[0] - start) / 1e6,
        "last_ms": (receipts[-1] - start) / 1e6,
        "gc": meter.pauses,
        "gc_count_before": before,
        "gc_count_after": counters,
        "blocks_delta": blocks_delta,
        "voluntary_switches": after_switches.ru_nvcsw - switches.ru_nvcsw,
        "involuntary_switches": after_switches.ru_nivcsw - switches.ru_nivcsw,
        "attempts_at_snapshot": 0,
        "attempts": len(calls),
        "successes": len(receipts),
    }
    if diagnostic:
        row.update(stages=stages, snapshot_reencoded_bytes=snapshot_bytes)
    return row


def profile_row(b, scene, size):
    import cProfile
    import pstats
    import tracemalloc

    tracer = cProfile.Profile()
    tracemalloc.start()
    initial, _ = tracemalloc.get_traced_memory()
    row = sample(b, scene, size, diagnostic=True, profile=tracer)
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    prof = pstats.Stats(tracer)
    names = {
        "build_row",
        "_decision_quote_available",
        "_observed_decision_price",
        "_initial_live_quote_metadata",
        "_portfolio_signal_from_quote",
        "portfolio_rule",
        "_decision_context_for_user",
        "_personalize_action",
        "_quick_decision",
        "_portfolio_revision",
        "dumps",
        "loads",
        "iterencode",
        "raw_decode",
        "enhance_portfolio_position",
        "_request",
        "_schema",
    }
    functions = []
    for (path, line, name), (
        primitive,
        total,
        own,
        cumulative,
        _,
    ) in prof.stats.items():
        if name in names or (name == "__init__" and path.endswith("ai_advisor.py")):
            functions.append(
                {
                    "file": Path(path).name,
                    "name": name,
                    "line": line,
                    "calls": total,
                    "own_ms": own * 1000,
                    "inclusive_ms": cumulative * 1000,
                }
            )
    row.update(
        profile=functions,
        full_stream_traced_delta_bytes=current - initial,
        full_stream_traced_peak_bytes=peak - initial,
    )
    return row


def study(mode, block, b):
    rows = []
    probes = []
    if mode == "matched":
        offset = (block - 1) % len(SIZES)
        sizes = SIZES[offset:] + SIZES[:offset]
    else:
        sizes = (1, 28) if block == 1 else (28, 1)
    diagnostic = mode != "matched"
    for size in sizes:
        lifetimes = (
            1 if mode in ("persistent", "profile") else 20 if mode == "matched" else 10
        )
        repeats = 10 if mode == "persistent" else 1
        for iteration in range(lifetimes):
            if diagnostic:
                pre = state()
                constructed = time.perf_counter_ns()
            with (
                tempfile.TemporaryDirectory() as directory,
                b.scenario(
                    directory, size, min(size, 10), "success", 0, 0.001
                ) as scene,
            ):
                if diagnostic:
                    constructed_ms = (time.perf_counter_ns() - constructed) / 1e6
                    with scene.app.app_context():
                        engine = b.db.engine
                        probes.append((weakref.ref(scene.app), weakref.ref(engine)))
                        del engine
                for index in range(repeats):
                    if diagnostic:
                        prior_alive = sum(ref() is not None for ref, _ in probes[:-1])
                        collected = None
                        collect_ms = None
                        if mode == "collect":
                            t = time.perf_counter_ns()
                            collected = gc.collect(2)
                            collect_ms = (time.perf_counter_ns() - t) / 1e6
                        prior_after = sum(ref() is not None for ref, _ in probes[:-1])
                    row = (
                        profile_row(b, scene, size)
                        if mode == "profile"
                        else sample(b, scene, size, diagnostic)
                    )
                    row.update(lots=size, repeat=iteration * repeats + index + 1)
                    if diagnostic:
                        row.update(
                            construction_ms=constructed_ms,
                            prior_apps_before=prior_alive,
                            prior_apps_after=prior_after,
                            manual_gc_objects=collected,
                            manual_gc_ms=collect_ms,
                            before_construction=pre,
                            after_close=state(),
                        )
                    rows.append(row)
                if diagnostic:
                    teardown = time.perf_counter_ns()
            if diagnostic:
                row["teardown_ms"] = (time.perf_counter_ns() - teardown) / 1e6
                row["after_teardown"] = state()
        # Do not keep the last Flask app alive past this cohort.
        del scene
    result = {"rows": rows}
    if diagnostic:
        result["before_final_collection"] = {
            "apps": sum(a() is not None for a, _ in probes),
            "engines": sum(e() is not None for _, e in probes),
            **state(),
        }
        result["final_collection_count"] = gc.collect(2)
        result["after_final_collection"] = {
            "apps": sum(a() is not None for a, _ in probes),
            "engines": sum(e() is not None for _, e in probes),
            **state(),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=("original", "matched", "fresh", "collect", "persistent", "profile"),
    )
    parser.add_argument("repo", type=Path)
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--block", type=int, default=1)
    args = parser.parse_args()
    repo, fixtures = args.repo.resolve(), args.fixtures.resolve()
    output = args.output.resolve()
    if output.exists():
        parser.error("output exists; retain it and use a distinct run identifier")
    b, original, meta = setup(repo, fixtures)
    start = time.monotonic()
    if args.mode == "original":
        result = original_gate(repo, fixtures, original, output)
    else:
        result = study(args.mode, args.block, b)
    result.update(
        metadata=meta,
        mode=args.mode,
        block=args.block,
        elapsed_seconds=time.monotonic() - start,
    )
    output.write_text(json.dumps(result, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
