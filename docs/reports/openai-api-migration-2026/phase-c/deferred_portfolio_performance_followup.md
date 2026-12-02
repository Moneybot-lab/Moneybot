# Deferred Portfolio performance work

**Open, deferred to a separately authorized engineering or release review.** The owner accepted the measured latency risk for continuity review of the pinned implementation. No further benchmark campaign or application repair was initiated.

1. Start with fresh cold one-lot p99 (13.763 ms baseline, 116.070 ms candidate) and persistent cold one-lot p95 (5.399 to 5.925 ms, upper bound 1.22116). Preserve the two individual block outliers identified in Phase A.2.
2. Track all six failed bounds by application, cache state and lot count. When production-representative measurement is separately authorized, collect first-snapshot p50, p95 and p99 with denominators for each service and cohort. Distinguish fresh processes, cold persistent processes and warm caches where the runtime can identify them. Preserve the measurement boundary through first-frame decode and distinguish downstream provider latency.
3. Compare matched release windows and check whether a repeatable tail can be localized to application work, request lifecycle, database, cache, scheduling or GC. Preserve decision and valuation behavior. Require measured attribution and a separately authorized targeted repair before changing code. If the evidence remains inconclusive, keep the item open for owner disposition.

[Accepted comparisons](continuity_migration_owner_risk_acceptance.md) · [Historical diagnostics](../phase-a2/phase_a2_focused_diagnostics.json)
