"""Controlled, offline Phase A.2 stream benchmark. Run under the Phase A seccomp launcher."""

import argparse
import gc
import json
from pathlib import Path
import resource
import sys
import tempfile
import time
from unittest.mock import patch

import benchmark_openai_phase_a1 as a1

REVISIONS = {
    "base": "a4ea0941f78e57fe27e91e28327a9433eb6ef941",
    "app": "ad044a5f9367d05084f7e5cfc8e8f50fe746259a",
}
CONDITIONS = ("ABC", "BCA", "CAB", "ACB", "CBA", "BAC")
PROVIDERS = (
    "provider.quote.synthetic_massive",
    "provider.history.synthetic_massive",
    "provider.sector.synthetic_yfinance",
)


def schedule(block):
    conditions = CONDITIONS[(block - 1) % len(CONDITIONS)]
    for condition in conditions:
        offset = (block - 1 + "ABC".index(condition)) % 4
        for size in a1.SIZES[offset:] + a1.SIZES[:offset]:
            yield condition, size


def emit(file, kind, **values):
    file.write(json.dumps(dict(kind=kind, **values), separators=(",", ":")) + "\n")
    file.flush()


def caches(scene):
    return (
        scene.market.quote_cache,
        scene.market.history_cache,
        scene.market.sector_cache,
    )


def market_counts(scene):
    return [scene.m.stages.get(key, {}).get("calls", 0) for key in PROVIDERS]


def verify_logs(scene, offset, snapshot, side):
    initial = snapshot["enriched_items"]
    expected = {"initial"} if side == "app" else {"initial", "enriched"}
    seen = set()
    with scene.log_path.open("rb") as stream:
        stream.seek(offset)
        for line in stream:
            event = json.loads(line)
            payload = event["payload"]
            index = payload["portfolio_observation_index"]
            phase = payload["advice_phase"]
            assert 0 <= index < len(initial) and phase in expected
            assert (index, phase) not in seen
            seen.add((index, phase))
            row = initial[index]
            assert payload["portfolio_view_id"] == snapshot["view_id"]
            assert (
                event["symbol"] == row["symbol"] and payload["advice"] == row["advice"]
            )
            assert (
                event["decision_source"]
                == row.get("decision_source", "rule_based")
                == "rule_based"
            )
            assert event["event_category"] == "portfolio_advice" and not event.get(
                "forecast"
            )
        assert len(seen) == len(initial) * len(expected)
        return stream.tell(), len(seen)


def verify_stream(snapshot, updates, size, side):
    initial = snapshot["enriched_items"]
    assert len(snapshot["items"]) == len(initial) == len(updates) == size
    ids = set()
    for row, event in zip(initial, updates, strict=True):
        item = event["item"]
        idx = row["id"] - 1
        assert 0 <= idx < size and idx not in ids
        ids.add(idx)
        assert row["symbol"] == f"S{idx % min(size, 10):02}"
        assert (
            row["entry_price"] == 80 + idx
            and row["shares"] == row["original_shares"] == idx + 1
        )
        assert row["status"] == "OPEN" and not row["shares_sold"]
        assert item["id"] == row["id"] and event["view_id"] == snapshot["view_id"]
        assert item["enrichment_state"] == "completed"
        nested = item["ai_portfolio"]
        assert (
            nested["mode"] == "ai_enhanced"
            and nested["advice"] == item["advice"] == row["advice"]
        )
        assert (
            item["base_advice"] == row["base_advice"]
            and item["suitability"] == row["suitability"]
        )
        if side == "app":
            assert (
                item["decision_source"]
                == row["decision_source"]
                == nested["decision_source"]
                == "rule_based"
            )
            assert nested["commentary_status"] == "validated"


def verify_database(b, scene, size):
    from flask import has_app_context, has_request_context

    assert not has_request_context() and not has_app_context()
    with scene.app.app_context(), b.db.engine.connect() as conn:
        assert b.db.engine.url.database == ":memory:"
        counts = {}
        for table in b.db.metadata.sorted_tables:
            counts[table.name] = conn.exec_driver_sql(
                f'SELECT count(*) FROM "{table.name}"'
            ).scalar_one()
        expected = {"users": 2, "investor_profiles": 2, "watchlist_items": size + 1}
        assert {k: v for k, v in counts.items() if v} == expected
        lots = conn.exec_driver_sql(
            "SELECT id,user_id,symbol,buy_price,shares,original_shares FROM watchlist_items ORDER BY id"
        ).fetchall()
        expected_lots = [
            (i + 1, 1, f"S{i % min(size, 10):02}", 80 + i, i + 1, i + 1)
            for i in range(size)
        ]
        assert [tuple(lot) for lot in lots] == expected_lots + [
            (size + 1, 2, "S99", 50, 3, 3)
        ]
    return counts


def observe(b, scene, size, side, cold, offset, diagnostic):
    from flask import has_app_context, has_request_context

    unique = min(size, 10)
    stores = [len(cache._store) for cache in caches(scene)]
    assert stores == [0 if cold else unique] * 3
    scene.m.reset()
    calls = []
    with patch.object(b.transport, "post", a1.mock_post(b, calls)):
        if diagnostic:
            meter = a1.CollectionMeter()
            switches = resource.getrusage(resource.RUSAGE_THREAD)
            gc.callbacks.append(meter.record)
            cpu = time.thread_time_ns()
        start = time.perf_counter_ns()
        response = scene.client.get("/api/user-watchlist/stream", buffered=False)
        try:
            events = iter(response.response)
            snapshot = json.loads(next(events))
            first = time.perf_counter_ns()
            if diagnostic:
                cpu = time.thread_time_ns() - cpu
                gc.callbacks.remove(meter.record)
                end = resource.getrusage(resource.RUSAGE_THREAD)
                stages = {
                    k: [v["calls"], v["seconds"] * 1000]
                    for k, v in scene.m.stages.items()
                }
            assert (
                response.status_code == 200
                and snapshot["type"] == "snapshot"
                and not calls
            )
            updates = []
            times = []
            complete = False
            for chunk in events:
                event = json.loads(chunk)
                receipt = time.perf_counter_ns()
                assert not complete and event["view_id"] == snapshot["view_id"]
                if event["type"] == "complete":
                    complete = True
                else:
                    assert event["type"] == "advice"
                    updates.append(event)
                    times.append(receipt)
            assert complete and len(times) == len(calls) == size
        finally:
            response.close()
    assert not has_app_context() and not has_request_context()
    verify_stream(snapshot, updates, size, side)
    offset, logs = verify_logs(scene, offset, snapshot, side)
    hits, misses = scene.m.hits, scene.m.misses
    assert market_counts(scene) == [unique if cold else 0] * 3
    assert misses == (4 * unique if cold else 0) and hits == 3 * (
        size - unique if cold else size
    )
    assert [len(cache._store) for cache in caches(scene)] == [unique] * 3
    row = dict(
        snapshot_ns=first - start,
        first_commentary_ns=times[0] - start,
        last_commentary_ns=times[-1] - start,
        commentary=len(updates),
        attempts=len(calls),
        attempts_at_snapshot=0,
        cache_hits=hits,
        cache_misses=misses,
        provider_fills=market_counts(scene),
        log_records=logs,
        independent_lots=size,
    )
    if diagnostic:
        row.update(
            cpu_ns=cpu,
            gc=meter.pauses,
            voluntary=end.ru_nvcsw - switches.ru_nvcsw,
            involuntary=end.ru_nivcsw - switches.ru_nivcsw,
            stages=stages,
            snapshot_reencoded_bytes=len(
                json.dumps(snapshot, separators=(",", ":")).encode()
            ),
        )
    return row, offset


def cell(b, file, condition, size, side, mode, block):
    repeats = {"primary": 50, "check": 2, "diagnostic": 10}[mode]
    key = dict(condition=condition, lots=size, block=block, revision=side)
    for scenario_index in range(repeats if condition == "A" else 1):
        created = time.perf_counter_ns()
        with (
            tempfile.TemporaryDirectory() as tmp,
            b.scenario(tmp, size, min(size, 10), "success", 0, 0.001) as scene,
        ):
            emit(
                file,
                "setup",
                **key,
                scenario=scenario_index,
                setup_ns=time.perf_counter_ns() - created,
            )
            offset = 0
            indices = (
                [scenario_index + 1]
                if condition == "A"
                else range(0 if condition == "C" else 1, repeats + 1)
            )
            for index in indices:
                if condition == "B":
                    for cache in caches(scene):
                        cache._store.clear()
                row, offset = observe(
                    b,
                    scene,
                    size,
                    side,
                    condition != "C" or index == 0,
                    offset,
                    mode == "diagnostic",
                )
                emit(
                    file, "prime" if index == 0 else "sample", **key, index=index, **row
                )
            counts = verify_database(b, scene, size)
            emit(
                file,
                "scenario_verified",
                **key,
                scenario=scenario_index,
                table_counts=counts,
            )
    emit(file, "cell_complete", **key)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("primary", "check", "diagnostic"))
    p.add_argument("side", choices=tuple(REVISIONS))
    p.add_argument("block", type=int, choices=range(1, 21))
    p.add_argument("output", type=Path)
    p.add_argument("--cells", nargs="+", help="Diagnostic cells, e.g. A1 B20")
    args = p.parse_args()
    assert (args.cells is None) == (args.mode != "diagnostic")
    root = Path(__file__).resolve().parents[1]
    repo = root.parent / f"a1-{args.side}"
    b, _, meta = a1.setup(repo, root.parent / "a1-app")
    assert meta["commit"] == REVISIONS[args.side] and not a1.git(
        repo, "diff", "HEAD", "--name-only"
    )
    assert not sys.flags.optimize and gc.isenabled()
    # Bind all loaded MoneyBot sources, including dependencies of the fixture.
    paths = {}
    for name, mod in list(sys.modules.items()):
        if name == "moneybot" or name.startswith("moneybot."):
            path = Path(mod.__file__).resolve()
            paths[str(path.relative_to(repo))] = a1.digest(path)
    assert paths
    meta.update(
        imported=paths,
        thresholds=gc.get_threshold(),
        cpu_max=Path("/sys/fs/cgroup/cpu.max").read_text().strip(),
    )
    with args.output.open("x") as file:
        emit(
            file,
            "start",
            mode=args.mode,
            revision=args.side,
            block=args.block,
            meta=meta,
            cpu_stat=Path("/sys/fs/cgroup/cpu.stat").read_text(),
        )
        for condition, size in schedule(args.block):
            if not args.cells or f"{condition}{size}" in args.cells:
                cell(b, file, condition, size, args.side, args.mode, args.block)
        emit(file, "finish", cpu_stat=Path("/sys/fs/cgroup/cpu.stat").read_text())


if __name__ == "__main__":
    main()
