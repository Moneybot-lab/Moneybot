# Phase A.1 Portfolio performance investigation

**The original gate reproduction passed all four cohorts. Overall offline validation remains FAIL.** The longer matched study exceeded the unchanged 110% p95 threshold at 1 and 5 lots. The historical failure is preserved. The investigation partially verified the causes of timing variation and established no specific application regression that warrants a production repair.

| Investigation | Offline validation | Migration readiness |
| --- | --- | --- |
| ROOT_CAUSE_PARTIALLY_VERIFIED | FAIL | ADDITIONAL_EVIDENCE_REQUIRED |

The starting PR head matched the pinned evidence commit `ee961b84ccb9fbcd8c5820cba71ab4adb40b319e`; no intervening changes required reconciliation. The protocol was committed at `f1211de6f2825ed3ca14fdea4c4a9faa5bf9fe1e` before collection. The benchmark driver is `809d8b5e10b2b50112b87c25df19ca8d0effa7b3`. All runs used the audited baseline `a4ea0941f78e57fe27e91e28327a9433eb6ef941` and unmodified Phase A application `ad044a5f9367d05084f7e5cfc8e8f50fe746259a`. Both API and AI advisor imports had their paths and Git bytes checked in each process. The existing isolation launcher denied external sockets in Python and native code. [Predetermined protocol](phase_a1_benchmark_protocol.md)

## Original 20-repetition gate

Times are **p50 / p95 in milliseconds** from immediately before the client request through JSON decoding of the first snapshot. All rows and GC-associated delays were retained. The original program also measured first and last commentary. The batch-write observer saved the durations already calculated by that program. There was one original pair in Phase A.1. No repair changed the application or fixture, so the predeclared rule makes this pair the final original-method comparison.

| Lots | Historical baseline | Historical candidate | A.1 baseline | A.1 candidate | A.1 p95 ratio |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 7.511 / 8.764 | 6.715 / 17.184 | 6.905 / 8.837 | 6.682 / 9.075 | 102.69% |
| 5 | 12.570 / 17.764 | 12.141 / 13.950 | 12.193 / 15.983 | 12.096 / 13.789 | 86.28% |
| 20 | 24.795 / 33.363 | 25.251 / 34.213 | 23.045 / 24.322 | 24.534 / 26.238 | 107.88% |
| 28 | 28.080 / 35.233 | 27.986 / 50.636 | 28.140 / 31.626 | 28.708 / 33.000 | 104.34% |

The previously reported Phase A 1- and 28-lot p95 failures remain recorded at 196.1% and 143.7%. The new pair does not establish the cause of those misses. Time spent in GC or descheduled was not recorded on either original-method pair. [Original gate, historical values and raw reproduction](phase_a1_original_gate_results.json)

## Balanced supplemental comparison

Each revision supplied 20 requests per cohort in each of ten blocks. The two revisions alternated execution order, the cohort order rotated, and the fixture was constructed anew for every request. The table pools all 200 observations per cohort and revision. **1,600** supplemental Portfolio requests completed. The final column shows how often an individual block exceeded 110%, including blocks from cohorts whose pooled ratios passed.

| Lots | Baseline p50 / p95, ms | Candidate p50 / p95, ms | Pooled p95 ratio | Blocks above 110% |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 6.942 / 9.315 | 7.271 / 10.680 | 114.66% | 6/10 |
| 5 | 12.340 / 14.720 | 12.413 / 18.393 | 124.95% | 4/10 |
| 20 | 22.715 / 27.851 | 23.215 / 27.678 | 99.38% | 6/10 |
| 28 | 27.106 / 32.533 | 27.233 / 33.229 | 102.14% | 5/10 |

Across the four original cohorts, each revision made 1,080 successful mocked Portfolio attempts. Across the supplemental cohorts, each made 10,800. Every first snapshot preceded all provider attempts. Every expected lot completed once. The original Quick Ask/Clearview workload verified 520 cold calls and 520 warm hits on each revision across the 1/5/20-symbol cohorts. All model settings, token budgets, cancellation behavior and caller-scope protections remain as in Phase A. [All requests, percentiles, block results and environment](phase_a1_matched_benchmark_raw_samples.json)

## Application and fixture findings

The original first-frame route still authenticates the request, opens the progressive generator, loads lots and profile state, prepares quote/history/sector inputs, checks the view revision, evaluates suitability, records independent observations and serializes the snapshot. The code changes before first paint validate the observed quote and available authority, select the independent position rule when appropriate, annotate source/unavailability and check the Portfolio enable flag. Initial live quote metadata is reused for the authority check. Commentary validation and the HTTP transfer occur after first paint. Workload-profile construction happens during fixture setup.

Separate profiles on the two extreme cohorts found seven SQL statements and two revision checks before first paint on both revisions. Each had one row build, quote/history/sector lookup, deterministic call, quick alignment, suitability evaluation and decision-log call per lot. The candidate added one evidence check and one position-rule call per eligible fixture lot. JSON serialization and deserialization call counts were comparable. Synthetic first-frame size changed from 11,163 to 11,220 bytes at 1 lot and from 309,610 to 310,666 bytes at 28 lots using identical re-encoding. Whole-stream allocation tracing measured peaks of 786,145 versus 790,659 bytes and 3,164,436 versus 3,172,813 bytes respectively. Profiling is descriptive at one request per cell and perturbs timing.

No application change, synthetic workload simplification, fixture repair, GC-policy change or model change was applied. The new driver and evidence are the only Phase A.1 branch additions. The focused controls and profiler did not identify avoidable duplicate work responsible for the unresolved small-cohort p95. [Root-cause assessment](phase_a1_root_cause_assessment.md)

## Regression and integrity

The same **542 tests across 23 modules passed** in 61.416 seconds by JUnit, with zero failures, errors or skips. Pytest reported 1,248 warnings. Existing native transport/timeout, disabled-inference, action-provenance, Clearview, progressive stream, synthetic research-lineage and retirement-safe rollback checks all passed. The benchmark driver added targeted assertions on the matched source and on complete, correctly ordered mock responses. No new runtime behavior required an additional pytest case.

All 631 files at the prior Phase A evidence commit match their exact bytes. All 616 baseline entries were reconciled to the existing integrity record. There are zero additional changes to protected logic, ledgers, research contracts, artifacts or release gates. Paid requests, real scoring, deployments and production changes all remained zero. [Regression results](phase_a1_regression_results.json) · [Hash verification](phase_a1_integrity_verification.json)
