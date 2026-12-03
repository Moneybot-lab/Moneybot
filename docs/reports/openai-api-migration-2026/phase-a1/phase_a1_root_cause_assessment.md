# Root-cause assessment

**ROOT_CAUSE_PARTIALLY_VERIFIED.** The measurements support **GARBAGE_COLLECTION_VARIABILITY** and a **BENCHMARK_FIXTURE_ARTIFACT** in the interpretation of fresh-scenario timings as warmed application latency. The original failed samples and residual small-cohort p95 differences remain **UNRESOLVED**. No specific **APPLICATION_PERFORMANCE_REGRESSION** was established.

## Controlled interventions

The two diagnostic blocks reversed revision and treatment order. The following are pooled first-snapshot p95s in milliseconds, 20 requests in each cell. The persistent cells retain both initial cold views and subsequent warmer views. A manual collection is a diagnostic intervention only.

| Revision | Lots | Fresh, ordinary GC | Fresh, full GC immediately before request | Persistent scenario, ordinary GC |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 1 | 9.50 | 9.03 | 7.13 |
| Candidate | 1 | 9.15 | 8.92 | 6.82 |
| Baseline | 28 | 44.17 | 28.69 | 75.33 |
| Candidate | 28 | 32.88 | 29.59 | 28.71 |

At 28 lots, ordinary fresh-scenario maximums reached 116.51 ms on baseline and 111.12 ms on candidate. Collector callbacks recorded up to 86.77 and 85.03 ms within individual snapshot intervals. Moving the full collection ahead of the request moved measurable work outside the interval: median pre-request collection cost was 59.29 ms on baseline and 59.44 ms on candidate. No generation-2 collections occurred inside the timed manual-collection cells. This intervention verifies that collection timing can change extreme observations under these fixtures. It does not identify the cause of either historical miss.

Per-scenario teardown removed the scoped SQLAlchemy session and disposed the in-memory SQLite engine. Across the lifecycle cells, the sampled state before construction, after closing the stream and after teardown showed four file descriptors, one Python thread and no lingering Flask application/request context. Weak references found **4 or 6** disposed engines still alive after fresh-scenario blocks, symmetrically on both revisions. Full collection cleared all of them. Prior Flask app instances were gone at final teardown. The evidence distinguishes unreachable object graphs awaiting collection from an open database connection or persistent file-descriptor leak.

A persistent process and scenario also changed per-request work. With ordinary GC the one-lot baseline/candidate warm medians were about 3.3 ms, compared with roughly 7 ms in the fresh scenarios. Warm requests can reuse market caches and previously initialized database/serialization machinery. Reuse and manual collection both change the workload or placement of work, and neither result is an original acceptance measurement. Persistent scenarios still had some large pauses. [Raw controls, lifecycle fields, stage counts and profiles](phase_a1_gc_and_timing_diagnostics.json)

## What remains unexplained

The candidate's supplemental 1-lot p95 request took 10.680 ms, including 10.532 ms of thread CPU and 0.215 ms in measured GC. Its 5-lot p95 request took 18.393 ms, including 17.618 ms of thread CPU and 0.361 ms in measured GC. Neither request recorded an involuntary switch. At 1 lot, **zero of 200** candidate snapshots recorded a generation-2 collection. Bulk attribution of these p95 misses to full GC would be unsupported.

The supplemental p95 wall-minus-thread-CPU values were about 0.19 ms at 1 lot and 1.7 ms at 28 lots on each revision. This quantity includes sleeps and I/O as well as scheduler waiting. The cgroup recorded no additional throttled periods or throttled microseconds during the supplemental run. These observations do not identify a candidate-specific scheduling regression or exclude host effects on other samples.

The original 20-sample p95 uses the second-slowest request. In the matched study, 6, 4, 6 and 5 of the ten block ratios exceeded 110% for 1, 5, 20 and 28 lots respectively. The pooled 20- and 28-lot ratios nevertheless stayed below 110%. That difference in stability is present in the unfiltered measurements. Individual distributions, rather than averages of block p95s, were used throughout.

Phase A introduced small measurable additions before the snapshot, including the authority checks and provenance fields required for safe decisions. Neither profiles nor intervention results tie them to the residual p95 gap with sufficient precision to justify removing or deferring them. The historical original runs lack per-request causal instrumentation. Application performance remediation would therefore be speculative. [Original comparison](phase_a1_original_gate_results.json) · [Supplemental results](phase_a1_matched_benchmark_raw_samples.json)
