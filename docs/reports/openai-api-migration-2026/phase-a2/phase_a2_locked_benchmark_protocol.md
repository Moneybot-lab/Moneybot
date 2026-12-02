# Phase A.2 controlled Portfolio performance protocol

The owner authorizes one prospective campaign. The earlier Phase A failure and Phase A.1 partially verified investigation, failed offline disposition and additional-evidence requirement remain historical. All twelve cells must pass. The baseline is a4ea0941f78e57fe27e91e28327a9433eb6ef941 and the candidate application is ad044a5f9367d05084f7e5cfc8e8f50fe746259a. Historical head c5b41ec21bbb9f9c54e2921f1b180400f55b1d2c contains the reviewed evidence. Proposal SHA-256 is 0a6dde0fa17910739d1e9b55d5cf8428511b5c95940304a50949a73ca72aa901. The owner text is preserved verbatim alongside this protocol.

## Design and order

Run singly on the same Linux Cloud host, CPU 0, one Python process and one serial stream at a time. Use the existing phase-venv (CPython 3.12.14), identical dependencies, OPENBLAS_NUM_THREADS=1, no competing tests, default enabled cyclic GC and unchanged thresholds. Inherit the existing seccomp offline launcher with isolated runtime, only Unix sockets and dummy credentials. Record dependencies, host, admission probes, per-process source paths, cgroup CPU counters and clock. The benchmark makes no live market, AWS, scoring or paid requests. Use the same committed scenario on both checkouts, in-memory SQLite, min(lots,10) symbols, frozen fixture market time, zero synthetic market delay and one millisecond successful commentary delay. Preserve real eligibility, authentication, serialization, logging, stream consumption and cleanup.

For blocks 1 through 20 in ascending order, use base then app in odd blocks and app then base in even blocks. Start a new process on each revision/block. Both revisions use identical order within a block. Cycle condition permutations ABC, BCA, CAB, ACB, CBA, BAC using zero-based block number modulo six. For each condition rotate [1,5,20,28] to the left by (block - 1 + condition index) modulo four, using A=0, B=1, C=2. Each cohort takes each position five times per condition, and each revision leads ten blocks. The three condition positions balance to within one block. No analyst-directed reorder.

- **A, fresh and cold.** Construct an independent application, engine, holdings, user and market service for each of 50 measured requests per cell. No priming.
- **B, persistent and cold.** Construct one application, engine and authenticated client per block/cohort. Before each of 50 requests clear only the quote, 30-day history and sector cache entry stores. Leave all other state to the application.
- **C, persistent and warm.** Construct one application and engine per block/cohort. Record one cold route request as the prime. Retain the next 50 requests. Do not disable TTLs or refresh entries manually. Record every setup duration, measured cold start in A/B, and separately timed C prime.

Before each request assert empty or populated stores as appropriate. A cold route must produce one fill for each of three providers per unique symbol, four cache misses per unique symbol (the quote checks twice), and three hits per repeated lot. A warm route must have zero misses and zero provider fills and three hits per lot. After either route, each store must hold exactly one entry per unique symbol. Check actual reads and fills from the inherited fixture. Cache expiry, unexpected misses, attempts or incomplete streams are failures. Reset only the observation counters before each request.

## Timers and invariants

Use perf_counter_ns immediately before the unbuffered Flask client GET through decoding the first JSON frame. Keep every latency including outliers. Measure first/last commentary at decode. No extra route, database priming, manual GC, CPU sampling, profiler or GC callback inside the primary timer. Keep the inherited fixture's identical lightweight stage wrappers. Decision, log, cache and holdings assertions run after stream delivery or outside the snapshot window. Preserve one scenario setup observation per construction. Count exactly one C prime and 50 measured requests per persistent scenario, and 1,000 measured requests per revision/condition/cohort.

Assert status 200, snapshot first, no mock OpenAI attempt at snapshot, all expected lots and holdings, stable account isolation, one validated successful update per lot, no duplicate attempts, one matching terminal frame, unchanged action and suitability in update, and matching nested advice. Check source in the actual log on both revisions and in the candidate response's source fields. Use the baseline's existing response contract. Identify each observation by view and lot index. Check the exact newly appended portion of the synthetic log after each request. Require one initial event per independent lot. Preserve the known historical enriched record per lot on baseline and reject any extra copy or phase. Candidate must have no second event. Require Portfolio event category, matching action/source and no forecast. After stream close verify context cleanup. At each scenario end check all SQL table counts, quantities, prices, symbols and ownership including the second synthetic account. Do not truncate logs, suppress normal record writes, change holdings or alter decision behavior.

## Decision rule

For each revision and cell record min, p50, p90, p95, p99 and max from sorted pooled observations using zero-based int((n-1)*p+0.5). Report the absolute difference in ms and candidate/baseline p95 ratio. Produce each block's distributions. Use full precision integer ns before ratios. For each cell initialize Python random.Random(673), draw 20 indices with randrange(20) per replicate, in sequence for 10,000 replicates. Preserve each selected 50-request block on both revisions including repeated draws. Use NumPy partition on pooled 1,000 values for each revision (index 949). Sort the 10,000 ratios and select zero-based index 9499. This is an individual one-sided 95% upper bound. All 12 observed ratios and their respective upper bounds must each be <=1.10, with every functional/integrity check satisfied. No simultaneous confidence claim, rounding before decisions, outlier removal, repeated campaigns or substitution of priming or diagnostic observations.

## Reproducible commands and interruption rules

Run these commands from the Phase A checkout. Adjacent a1-base and a1-app are clean detached pinned checkouts. a2-runs is an external evidence staging directory. Verify the launcher and locked sources before launch.

```bash
set -eu
for block in {1..20}; do
  if (( block % 2 )); then sides="base app"; else sides="app base"; fi
  for side in $sides; do
    file="../a2-runs/primary-$block-$side"
    taskset -c 0 ../phase-venv/bin/python scripts/run_openai_phase_a_offline.py scripts/benchmark_openai_phase_a2.py primary "$side" "$block" "$file.jsonl" > "$file.log" 2>&1
  done
done
```

Files open exclusively and every setup, successful request, validated database and cell completion is flushed. Preserve partial files, logs, commands, and all completed samples if interrupted. At a fully completed process boundary resume only the next unstarted revision/block in order, after host, sources, isolation and dependencies verify identically. An interrupted partially measured process, failed identity/isolation, invalid fixture, nonrecoverable host change, or breached semantic invariant stops the primary campaign for review. Record denominators and any failure. Never rerun a measured cell or replace a slow observation. Untimed semantic inspection and short driver checks are separate from primary. No additional acceptance campaign.

For any failing cell perform two separately labeled focused diagnostic blocks with reversed revision order, ten requests per revision/cell/block, matching cache conditions and normal GC. Collect thread CPU, context switches, GC callbacks, request-stage timings including database work, serialized size and cgroup counters outside primary. Interpret historical profiler and GC controls as context only. Diagnose correlations separately from established causes. No application repair, threshold change or live probe may follow automatically. Run the 542 historical regression cases after the campaign in a disposable checkout through the same isolation launcher, with pytest warning reporting enabled.

| Locked source | SHA-256 |
|---|---|
| scripts/benchmark_openai_phase_a2.py | 34c345b45601674f8bdf0195b5ca381c170894eac756aed808c51b8707755c1d |
| scripts/analyze_openai_phase_a2.py | edf35d50837aff24e776adec660d450970aa07693cbce7172db39dc6547db874 |
| scripts/benchmark_openai_phase_a1.py | bcfe1e38a84a987a0909cc213cb06848b7db1abf4d24de81a952ab7b449a52dc |
| scripts/benchmark_portfolio_watchlist.py | 22bf47628fdbf34c2213e53f202ab56e4f6f1c357784272a267829298e5e7cef |
| scripts/run_openai_phase_a_offline.py | cb6278818d83a4521efae87b2d70fdb53fdf2fc80fbfb5d7df4d446262650850 |

Full sorted pip freeze SHA-256 is 724b43801cafb3cfbfca82a4fa1d77860f44d71ca56596ba2480b74eeee6f4dd. The protocol commit binds this document and both new scripts before acceptance collection. The evidence manifest will record that commit and the document's digest.
