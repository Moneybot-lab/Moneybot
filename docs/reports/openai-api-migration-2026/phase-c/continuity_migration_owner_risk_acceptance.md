# Owner acceptance of residual Portfolio latency risk

**OWNER_ACCEPTED_FOR_CONTINUITY_REVIEW.** The owner selected continuity-only migration review for application `ad044a5f9367d05084f7e5cfc8e8f50fe746259a`. This release-specific exception permits the bounded, synthetic provider probe to proceed once its preflight is satisfied. It applies exclusively to the measured Portfolio first-snapshot latency. A material application change requires reassessment. Deployment requires a separate, named release decision. [Owner authorization](controlled_live_probe_authorization.md)

| Historical decision | Disposition |
|---|---|
| Phase A.2 performance acceptance | FAIL |
| Overall offline validation under the original criteria | FAIL |
| Root cause | ROOT_CAUSE_PARTIALLY_VERIFIED |

All 542 regression tests passed. The campaign retained all 24,000 measured requests. Every first snapshot preceded the first provider attempt and all 324,000 expected commentary events completed through mocks. All twelve observed p95 ratios met 1.10. Six individual one-sided 95% upper bounds exceeded the unchanged ceiling.

| Application and cache | Lots | Observed p95 ratio | Upper bound | Candidate p95 increase |
|---|---:|---:|---:|---:|
| Fresh cold | 1 | 1.04057 | 1.10905 | 0.361 ms |
| Persistent cold | 1 | 1.09744 | 1.22116 | 0.526 ms |
| Persistent cold | 5 | 1.03665 | 1.21221 | 0.458 ms |
| Persistent cold | 20 | 1.04742 | 1.13990 | 1.220 ms |
| Persistent warm | 1 | 1.03319 | 1.12171 | 0.142 ms |
| Persistent warm | 5 | 1.01515 | 1.11423 | 0.113 ms |

Fresh cold one-lot p99 rose from **13.763 to 116.070 ms**, an increase of **102.307 ms**. These are synthetic measurements. Production latency remains unmeasured. Phase A.1 and A.2 established no specific application defect or justified application change. The broad investigation is closed. The six bounds and the fresh tail remain open engineering work. [Phase A.2 measurements](../phase-a2/phase_a2_performance_assessment.md) · [Deferred follow-up](deferred_portfolio_performance_followup.md)

Functional correctness, financial accuracy, decision authority, research lineage, quantitative integrity, security, privacy, transport reliability, cost controls, live API compatibility and production release each retain their existing requirements. The exception binds to original proposal SHA-256 `0a6dde0fa17910739d1e9b55d5cf8428511b5c95940304a50949a73ca72aa901`, protocol commit `8d2522022e8009fdbea19763d4ec7a77a60aa803`, protocol SHA-256 `2dbcc0e27d9640bf62660dda6b82badc87a800f40017a658af132e6035a504b8` and evidence head `9d36742a9d10c13bf53de6e5e57604de551d44f4`. [Decision memorandum](../phase-a2/phase_a2_engineering_decision_memorandum.md)
