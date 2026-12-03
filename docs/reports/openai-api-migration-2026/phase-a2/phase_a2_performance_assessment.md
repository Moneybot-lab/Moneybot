# Controlled Portfolio first-snapshot performance

**Revised acceptance FAIL. 6 of 12 required comparisons passed.** The ceiling is 1.10 for the observed candidate/baseline p95 and the one-sided upper bound in each comparison. Every functional assertion passed. All twelve observed ratios met the ceiling. Six individual upper bounds exceeded it.

| Condition | Lots | Baseline p50 / p95 / p99, ms | Candidate p50 / p95 / p99, ms | Difference at p95, ms | p95 ratio | Upper bound | Result |
|---|---:|---:|---:|---:|---:|---:|---|
| A | 1 | 7.050 / 8.894 / 13.763 | 7.160 / 9.255 / 116.070 | +0.361 | 1.04057 | 1.10905 | FAIL |
| A | 5 | 12.343 / 16.039 / 142.048 | 12.513 / 15.728 / 138.139 | -0.312 | 0.98057 | 1.08512 | PASS |
| A | 20 | 23.805 / 32.383 / 162.978 | 23.911 / 30.271 / 163.569 | -2.112 | 0.93477 | 1.01222 | PASS |
| A | 28 | 27.847 / 35.219 / 164.973 | 28.089 / 36.717 / 164.425 | +1.498 | 1.04255 | 1.09970 | PASS |
| B | 1 | 4.256 / 5.399 / 7.593 | 4.262 / 5.925 / 7.990 | +0.526 | 1.09744 | 1.22116 | FAIL |
| B | 5 | 9.595 / 12.500 / 15.112 | 9.648 / 12.958 / 18.533 | +0.458 | 1.03665 | 1.21221 | FAIL |
| B | 20 | 20.788 / 25.721 / 34.895 | 21.139 / 26.941 / 58.631 | +1.220 | 1.04742 | 1.13990 | FAIL |
| B | 28 | 25.291 / 30.060 / 33.521 | 25.174 / 30.461 / 41.173 | +0.401 | 1.01333 | 1.06681 | PASS |
| C | 1 | 3.408 / 4.284 / 6.098 | 3.416 / 4.427 / 6.865 | +0.142 | 1.03319 | 1.12171 | FAIL |
| C | 5 | 5.830 / 7.471 / 10.140 | 5.881 / 7.584 / 10.277 | +0.113 | 1.01515 | 1.11423 | FAIL |
| C | 20 | 13.710 / 16.464 / 21.988 | 13.839 / 17.102 / 20.584 | +0.638 | 1.03873 | 1.07419 | PASS |
| C | 28 | 17.862 / 22.165 / 28.314 | 17.963 / 22.109 / 25.545 | -0.056 | 0.99748 | 1.04410 | PASS |

A constructs a fresh app and cold cache for each request. B retains an app/engine within a block and resets the three market caches for every request. C retains an app/engine and its ordinary caches after one cold priming request. Each revision contributed 1,000 observations in each row. Full minima, maxima, p90s, block percentiles and first/last commentary distributions are in the acceptance results. All 10,000 bootstrap ratios per cell are retained. [Acceptance results](phase_a2_acceptance_results.json) · [Bootstrap results](phase_a2_bootstrap_results.json)

## Measurement coverage

All 24,000 measured streams completed, as did 160 separately recorded C priming requests. The driver recorded all 8,320 scenario setup durations. The 324,000 measured commentary events had 324,000 successful mocked provider attempts. The 160 primes added 2,160 mocked attempts and successful events. All first snapshots preceded inference. Per-request actions agreed across the initial row, update and nested commentary. Candidate events retained their rule source and emitted one independent record per lot. Each baseline lot retained its historical initial and enriched phases. All 8,320 final database checks matched the fixture, including the other account.

The campaign completed in its declared order with no discarded or replaced primary requests, technical interruption, or acceptance rerun. Startup time and real cache misses were retained separately. After the usage interruption, the 40 finished process streams matched their recorded digests. An independent weighted order-statistic implementation reproduced every one of the 120,000 bootstrap ratios. The regression and diagnostic runs had also finished and their results were retained. The prior A.1 dispositions remain in their original files. [Raw measured streams](phase_a2_raw_measurements.json) · [Startup and cache checks](phase_a2_startup_and_cache_evidence.json)

## Operating conditions and attribution

- A passed 3/4 cohorts. Failed lot counts were 1.
- B passed 1/4 cohorts. Failed lot counts were 1, 5, 20.
- C passed 2/4 cohorts. Failed lot counts were 1, 5.

During the 40 isolated processes the shared cgroup accumulated one additional throttled period and 33.828 ms of throttled time. These counters cover the cgroup and cannot attribute a particular primary observation to scheduling. All processes used CPU 0, the pinned sources and the same dependency inventory. Each request exercised real session teardown and rollback in the synthetic SQLite fixture. Fixture creation was timed separately. Collector and profiler callbacks were excluded from primary measurements.

The following focused diagnostics used two blocks of ten requests per revision in each failing cell. Each p95 row reports GC and thread CPU observed during that specific diagnostic snapshot interval. SQL counts include all pre-frame statements. The diagnostics have separate denominators and are excluded from acceptance.

| Cell | Revision | Diagnostic p95, ms | Thread CPU there, ms | GC there, ms | Voluntary / involuntary switches there | SQL calls / ms there | Snapshot bytes |
|---|---|---:|---:|---:|---:|---:|---:|
| A1 | base | 10.808 | 10.646 | 0.351 | 3 / 1 | 7 / 0.392 | 11163 |
| A1 | app | 9.764 | 9.622 | 0.283 | 3 / 0 | 7 / 0.408 | 11220 |
| B1 | base | 7.341 | 7.157 | 0.266 | 3 / 2 | 7 / 0.292 | 11163 |
| B1 | app | 6.727 | 6.555 | 0.256 | 3 / 0 | 7 / 0.261 | 11220 |
| B5 | base | 33.545 | 32.603 | 0.078 | 15 / 1 | 7 / 0.482 | 55363 |
| B5 | app | 11.641 | 10.803 | 0.238 | 15 / 1 | 7 / 0.278 | 55648 |
| B20 | base | 27.082 | 25.242 | 0.171 | 30 / 0 | 7 / 0.236 | 221159 |
| B20 | app | 27.018 | 25.487 | 2.039 | 30 / 0 | 7 / 0.486 | 221999 |
| C1 | base | 5.149 | 5.152 | 0.000 | 0 / 0 | 7 / 0.356 | 11163 |
| C1 | app | 3.846 | 3.848 | 0.000 | 0 / 0 | 7 / 0.135 | 11220 |
| C5 | base | 7.367 | 7.370 | 0.000 | 0 / 0 | 7 / 0.208 | 55363 |
| C5 | app | 6.953 | 6.955 | 0.000 | 0 / 0 | 7 / 0.179 | 55648 |

The Phase A.1 interventions established that fresh fixtures and collection timing can change tail observations. No primary sample in this campaign was individually profiled. First-frame JSON encoding/decoding, authentication, suitability and evidence checks remained inside the timer. All six candidate diagnostic p95s were below their matched baseline diagnostic p95s. Warm one- and five-lot diagnostic snapshots recorded zero GC at p95. Synthetic output sizes and inclusive route-stage counters support attribution only at the instrumented observations. They cannot isolate a causal serialization, database or scheduling penalty on the primary p95. [Focused diagnostics](phase_a2_focused_diagnostics.json) · [Prior GC controls](../phase-a1/phase_a1_root_cause_assessment.md)

## Offline safeguards

542 of 542 tests passed across the same 23 modules. Failures 0, errors 0, skips 0. Pytest emitted 1248 warnings. These comprised 1,243 UTC datetime deprecations and five predefined-screen argument deprecations. The count matched Phase A.1, which did not retain warning details by source. None originated in new Phase A.2 code. Both pinned application trees and every previously tracked file remain byte-identical to the expected versions. The driver, analysis helper and evidence are the only Phase A.2 additions. No app change, scoring, release, paid request, Render change or deployment occurred. [Regression and warnings](phase_a2_regression_results.json) · [Protected file hashes](phase_a2_integrity_verification.json)

**Disposition:** ROOT_CAUSE_PARTIALLY_VERIFIED. Overall offline validation is FAIL and readiness is ADDITIONAL_EVIDENCE_REQUIRED. The six upper-bound failures and the fresh one-lot p99 tail remain unresolved. [Engineering decision memorandum](phase_a2_engineering_decision_memorandum.md) · [Remaining gates](phase_a2_remaining_gates.md)
