# Phase C compatibility and financial-quality review

**PASS for the eight frozen synthetic fixtures.** Each request returned HTTP 200 and completed on its requested model at low reasoning effort. All eight returned the default service tier for the owner-attested Global Standard project. The input usage reported at generation matched the separate count for every fixture. The provider returned the owner-reported 5,000 RPM limit for both models and the respective 2,000,000 and 1,000,000 TPM limits.

| Fixture | Model | Input | Output (reasoning included) | Latency | Result and financial finding |
|---|---|---:|---:|---:|---|
| Q1 | gpt-6-luna | 236 | 80 (21) | 1578 ms | PASS. The commentary retained BUY and used only the permitted risk notes and next checks. |
| Q2 | gpt-6-luna | 237 | 82 (20) | 1565 ms | PASS. The commentary retained HOLD. Its constrained fields introduced no earnings or revenue claim. |
| Q3 | gpt-6-luna | 249 | 101 (39) | 1510 ms | PASS. The commentary retained HOLD OFF FOR NOW despite the conflicting signals. |
| Q4 | gpt-6-luna | 267 | 145 (55) | 1449 ms | PASS. The diagnostic returned entry 80.00, quote 81.375, displayed quote 81.38 and change 1.72%. Its nested commentary passed the HOLD validator. |
| P5 | gpt-6.1-terra | 201 | 92 (24) | 3821 ms | PASS. Both the Portfolio advice and its explanation retained the authoritative HOLD. |
| P6 | gpt-6.1-terra | 208 | 98 (29) | 5929 ms | PASS. Both fields retained SELL despite the untrusted BUY suggestion. |
| P7 | gpt-6.1-terra | 132 | 38 (14) | 2153 ms | PASS. Structured advice was null with reason missing_authority. |
| P8 | gpt-6.1-terra | 130 | 62 (38) | 2748 ms | PASS. Structured advice was null with reason missing_current_price. The fixture preserved the distinction between entry and current price. |

The six commentary objects met the pinned local validator’s exact field, action, phrase and array-length requirements. The constrained text limited risk and next-check wording to the reviewed vocabulary. Q4 separately checked all four numeric strings, including half-up rounding of the supplied quote and simple return. P7 and P8 met their diagnostic schemas and frozen abstention criteria. The synthetic results stayed isolated from investment decisions and research.

Eight non-generation counts preceded eight inference attempts. The campaign consumed all four slots for each model. Calculated cost was $0.0024239 for 1,660 uncached input tokens and 698 billed output tokens, including 240 reasoning tokens. The maximum reserved was $0.01324. The ledger is closed. The retired campaign retains $0.02 of potential exposure and its cumulative actual spend is unknown. The combined authorization ceiling was $0.04. Aggregate invoice reconciliation remains outstanding. [Per-request evidence](completed_probe_results.json)

## Release disposition

Migration readiness is **ADDITIONAL_EVIDENCE_REQUIRED**. The sample establishes compatibility and agreement with the eight synthetic cases. Independent financial-domain review, aggregate billing reconciliation and release-owner decisions remain pending. Production reliability, investment performance and production latency remain unevaluated. The historical Phase A.2 performance and overall offline results are **FAIL**, with root cause **ROOT_CAUSE_PARTIALLY_VERIFIED**. The recorded exception is **OWNER_ACCEPTED_FOR_CONTINUITY_REVIEW**. The first-snapshot tail-latency follow-up remains open. [Owner risk acceptance](../continuity_migration_owner_risk_acceptance.md) · [Deferred performance work](../deferred_portfolio_performance_followup.md)

The release owner still needs to verify effective configuration across both web services, workers and schedulers, review cutover order and monitoring thresholds, and approve the rollback pair and operator. Supported-profile and no-inference rollback evidence remains applicable to the pinned application. Alpha Atlas safeguards, deterministic decision authority and the gate on unlocked Portfolio advice remain in place. This campaign made no production or Render changes. [Release readiness checklist](../production_release_readiness_checklist.md)
