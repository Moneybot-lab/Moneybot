# MoneyBot Labs — Phase A.2 Controlled Performance Acceptance and Offline Closure

## 1. Explicit authorization

Authorize the revised offline performance validation methodology proposed in the Phase A.1 remaining-gates report, subject to the requirements and acceptance criteria below.

Continue under the existing approved OpenAI migration implementation proposal SHA-256:

`0a6dde0fa17910739d1e9b55d5cf8428511b5c95940304a50949a73ca72aa901`

Repository: `Moneybot-lab/Moneybot`

Working branch: `fix/openai-api-migration-phase-a`

Existing draft PR: #673

Pinned references:

- Audited baseline: `a4ea0941f78e57fe27e91e28327a9433eb6ef941`
- Phase A application implementation: `ad044a5f9367d05084f7e5cfc8e8f50fe746259a`
- Phase A evidence: `ee961b84ccb9fbcd8c5820cba71ab4adb40b319e`
- Phase A.1 protocol: `f1211de6f2825ed3ca14fdea4c4a9faa5bf9fe1e`
- Phase A.1 benchmark driver: `809d8b5e10b2b50112b87c25df19ca8d0effa7b3`
- Phase A.1 final evidence and PR head: `c5b41ec21bbb9f9c54e2921f1b180400f55b1d2c`

Verify the current repository state, pinned references and original proposal digest before proceeding.

Continue the existing draft PR. Do not repeat the repository audit, completed compatibility implementation or Phase A.1 investigation unnecessarily.

## 2. Existing status

Retain the historical dispositions:

- Investigation: `ROOT_CAUSE_PARTIALLY_VERIFIED`
- Overall offline validation: `FAIL`
- Migration readiness: `ADDITIONAL_EVIDENCE_REQUIRED`

Phase A.1 established:

- All 542 regression tests passed.
- All four original-method reproduction cohorts passed.
- Supplemental 200-request comparisons failed the p95 ceiling at 1 and 5 lots.
- Garbage collection and fixture lifecycle contributed to some long observations.
- A specific application performance regression was not established.
- No additional application, fixture or GC-policy changes were justified.
- All protected quantitative components remained unchanged.

Do not retroactively change the original Phase A or Phase A.1 results.

## 3. Approved methodology revision

The owner explicitly approves replacing the prior small-sample performance acceptance methodology prospectively with the controlled, larger-sample methodology specified here.

This approval does not waive the performance requirement.

The existing 110% p95 ceiling remains unchanged.

Historical failures remain part of the permanent evidence record.

Read the proposed protocol in:

`docs/reports/openai-api-migration-2026/phase-a1/phase_a1_remaining_gates.md`

Also review the associated root-cause assessment, benchmark source, raw samples, integrity evidence and original validation plan.

Prepare and commit the finalized Phase A.2 protocol before collecting any acceptance measurements.

Do not adjust the protocol after observing acceptance results.

## 4. Required operating conditions

All three conditions below are required for performance acceptance.

### Condition A — Fresh application

- Fresh Flask application and SQLite scenario per measured request.
- Cold per-scenario market cache.
- Normal Python garbage collection.
- Preserve comparability with the original benchmark.

### Condition B — Persistent application, cold market cache

- Persistent Flask application and database engine within each matched block.
- Explicitly controlled cold market-cache state for each measured request.
- No application reconstruction merely to reset the market cache.
- Reset only the relevant state required to produce equivalent cold workloads.
- Preserve normal request-context, database-session and stream cleanup behavior.

### Condition C — Persistent application, warm market cache

- Persistent Flask application and database engine.
- One separately recorded initial cold request per persistent scenario.
- Measure the next 50 warm requests per block.
- Preserve normal market-cache semantics.
- Record all startup and cache-priming observations separately.

Define exact cold and warm cache semantics before measurement.

Verify cache state with observable assertions rather than relying on an assumed warm or cold state.

Ensure repeated requests do not introduce asymmetric database growth, duplicate synthetic research events, changed Portfolio holdings or other unintended workload drift.

Do not suppress legitimate application work merely to stabilize timing.

## 5. Required workload sizes

Retain all four Portfolio cohorts:

- 1 lot.
- 5 lots.
- 20 lots.
- 28 lots.

Preserve the previously approved synthetic holdings, symbol-count constraints, market inputs and provider response behavior.

Use identical fixtures and workload semantics on baseline and candidate.

Do not remove a failing cohort or combine cohort distributions.

## 6. Sample size and matched execution

For every operating condition, Portfolio cohort and revision:

- Execute 20 matched blocks.
- Collect 50 measured requests per block.
- Retain 1,000 measured observations per condition, cohort and revision.

Expected primary sample count:

`3 conditions × 4 cohorts × 2 revisions × 20 blocks × 50 requests = 24,000 measured requests`

Additional startup, priming and diagnostic observations are recorded separately.

Predeclare:

- Exact block order.
- Balanced baseline/candidate execution order.
- Balanced cohort order.
- Condition execution order.
- Host resource allocation.
- Process lifecycle.
- Dependency environment.
- Cache-reset behavior.
- Garbage-collection policy.
- Measurement and aggregation methods.
- Technical abort conditions.

Use the same host, CPU allocation and dependency versions for both revisions wherever practical.

Use normal GC for every primary acceptance measurement.

Do not run unrelated tests concurrently with the acceptance benchmark.

Verify target checkout identity and imported source paths before accepting any measurements.

## 7. Measurement boundary

Retain the original first-snapshot timing boundary:

From immediately before the Flask client request through decoding the first yielded JSON snapshot frame.

Do not move required application operations outside the measured interval.

For every measured request, assert:

- The first event is the expected snapshot.
- No OpenAI provider attempt occurred before the first snapshot.
- All expected commentary events complete successfully.
- No unexpected duplicate provider attempts occur.
- The stream reaches its expected completion state.
- The response preserves authoritative decisions and provenance.

Record first-commentary and last-commentary latency as supporting measurements.

## 8. Statistical acceptance rule

For each operating condition and Portfolio cohort:

1. Pool all 1,000 baseline observations.
2. Pool all 1,000 candidate observations.
3. Calculate p95 using the existing percentile rank rule:

`int((n - 1) * 0.95 + 0.5)`

4. Calculate:

`p95_ratio = candidate_p95 / baseline_p95`

5. Perform 10,000 paired block-bootstrap replicates.

For each replicate:

- Sample the 20 matched block identities with replacement.
- Retain both revisions for every selected block.
- Retain all 50 measured requests from each selected block.
- Recalculate pooled baseline and candidate p95.
- Recalculate the candidate-to-baseline ratio.

Use seed `673` and predeclare the exact bootstrap implementation and upper-bound percentile convention.

Calculate the 95th percentile of the bootstrap ratio distribution as the one-sided upper confidence bound.

A condition/cohort passes only when:

- Observed p95 ratio is at most `1.10`.
- One-sided 95% upper confidence bound is at most `1.10`.
- All functional and measurement-integrity assertions pass.

All 12 condition/cohort combinations must pass for the revised performance acceptance gate to close.

Report individual confidence bounds and do not characterize them as a simultaneous 95% confidence guarantee across all 12 comparisons.

Do not average block percentiles, discard outliers or substitute median performance for p95 acceptance.

## 9. Additional reporting

For every operating condition and cohort, report:

- Minimum.
- p50.
- p90.
- p95.
- p99.
- Maximum.
- Absolute candidate-minus-baseline p95 difference in milliseconds.
- Relative p95 ratio.
- Bootstrap upper confidence bound.
- Individual matched block results.
- Measured request count.
- Commentary completion count.
- Provider-attempt count.
- Startup and priming observations.

Include absolute latency differences to support engineering interpretation.

Absolute differences do not override the approved relative acceptance rule.

## 10. Diagnostic requirements

Keep expensive profiler, allocation-tracing and detailed GC instrumentation outside primary acceptance measurements where they could distort results.

Investigate any repeatable failing workload using focused, symmetric diagnostics.

Distinguish:

- Application work.
- Fixture-induced overhead.
- Request lifecycle.
- Garbage collection.
- Cache initialization.
- Database session behavior.
- Host scheduling.
- CPU throttling.
- Serialization.
- Unexplained residual latency.

Do not claim that GC explains residual failures without direct evidence.

No process-wide GC policy changes are authorized.

No speculative application optimization is authorized merely to obtain a passing result.

## 11. Bounded execution and repair decision

Execute one complete predeclared acceptance campaign against the pinned application implementation.

Do not repeat acceptance campaigns until a favorable result appears.

If a technical failure interrupts collection, preserve partial measurements and follow the predeclared abort and recovery rules.

If a repeatable application regression is established, identify the exact execution path, propose the smallest justified repair and provide measured evidence.

Stop for owner review before implementing a material application repair.

If performance remains outside the approved ceiling without an actionable root cause, report the failure and provide an evidence-supported engineering decision memorandum.

The memorandum must compare:

- Continuing targeted performance remediation.
- Revising the performance service-level objective through explicit owner approval.
- A separately authorized continuity-only migration with a documented residual performance risk.

Do not authorize or execute any of these alternatives automatically.

Do not enter another open-ended benchmark loop.

## 12. Preserve all Phase A safeguards

The following remain protected:

- Supported model and reasoning profiles.
- Retired-model rejection.
- Strict response validation.
- Retry and deadline controls.
- Native transport protections.
- Deterministic investment decision authority.
- Explicit unavailable decisions.
- Clearview explanation consistency.
- Portfolio nested-response consistency.
- Research-event provenance.
- Unlocked Portfolio advice gating.
- Cache isolation.
- No-inference degradation.
- Supported rollback configurations.

Keep the existing candidate model profiles unchanged:

- Quick Ask and Clearview: `gpt-6-luna`, low effort.
- Portfolio: `gpt-6.1-terra`, low effort.
- Supported Quick Ask alternative: `gpt-6.1-terra`.

The performance gate measures pre-inference behavior. Do not alter model selection to address it.

## 13. Regression and quantitative integrity

Rerun the complete previously passing 542-test suite across its 23 modules.

Execute any necessary new benchmark-validation tests.

Review the 1,248 warnings previously reported by pytest. Categorize them, identify any newly introduced or materially relevant warnings, and avoid unrelated warning-cleanup work.

Reverify:

- Network isolation.
- Deterministic decision authority.
- Research-lineage containment.
- Clearview consistency.
- Cache isolation.
- Native transport safeguards.
- No-inference operation.
- Supported rollback behavior.
- Protected-file hashes.
- Original audit and Phase A evidence immutability.
- Alpha Atlas integrity.

No changes are authorized to scoring, weighting, calibration, feature contracts, prediction identities, historical evidence, portfolio ledger logic or real-scoring gates.

## 14. Production and spending restrictions

Maintain all previous authorization boundaries.

The following remain prohibited:

- Paid OpenAI API requests.
- The separately proposed eight-request provider probe.
- Live financial data requests.
- Live AWS requests.
- Production database access.
- Render environment changes.
- Production or preview deployments.
- PR merges.
- Real Alpha Atlas scoring.
- Retraining.
- Release of unlocked Portfolio advice.

Authorized paid API budget: exactly $0.

Preserve the existing Linux network-isolation controls for all tests and benchmarks.

Both PR #672 and PR #673 must remain open drafts and unmerged.

## 15. Evidence deliverables

Create an append-only Phase A.2 evidence directory:

`docs/reports/openai-api-migration-2026/phase-a2/`

Required artifacts:

1. `phase_a2_owner_authorization.md`
2. `phase_a2_locked_benchmark_protocol.md`
3. `phase_a2_environment_manifest.json`
4. `phase_a2_raw_measurements.json`
5. `phase_a2_startup_and_cache_evidence.json`
6. `phase_a2_bootstrap_results.json`
7. `phase_a2_acceptance_results.json`
8. `phase_a2_performance_assessment.md`
9. `phase_a2_regression_results.json`
10. `phase_a2_integrity_verification.json`
11. `phase_a2_remaining_gates.md`
12. `phase_a2_evidence_manifest.json`

Include an engineering decision memorandum if mandatory performance acceptance remains unresolved.

Record:

- Approved protocol commit and SHA-256.
- Exact application source identities.
- Benchmark driver hashes.
- Raw sample counts.
- Complete execution commands.
- Matched block identities.
- Bootstrap seed and algorithm.
- All acceptance results.
- Technical failures and incomplete runs.
- Regression outcomes.
- Protected-file verification.
- Any deviations from the approved protocol.

Do not overwrite original Phase A or Phase A.1 evidence.

## 16. Acceptance and readiness statuses

Report revised performance acceptance using:

- `PASS`
- `FAIL`
- `BLOCKED`

Report root-cause status using:

- `ROOT_CAUSE_VERIFIED`
- `ROOT_CAUSE_PARTIALLY_VERIFIED`
- `ROOT_CAUSE_UNRESOLVED`

Report overall offline validation using:

- `PASS`
- `FAIL`
- `BLOCKED`

Report migration readiness using:

- `READY_FOR_CONTROLLED_LIVE_VALIDATION_REVIEW`
- `ADDITIONAL_EVIDENCE_REQUIRED`
- `BLOCKED`

A passing revised performance gate may close the historical performance blocker prospectively under this owner-approved methodology.

It does not prove that the original failed samples have been causally explained.

Do not report full root-cause verification unless supported by evidence.

Do not claim production migration, financial-model quality or live OpenAI compatibility has been established by offline measurements.

## 17. Final response

Provide:

1. Final revised performance acceptance status.
2. Overall offline validation status.
3. Migration readiness.
4. Exact protocol commit and digest.
5. All 12 condition/cohort results.
6. Baseline and candidate p50/p95/p99.
7. Absolute latency differences.
8. Observed p95 ratios.
9. Bootstrap upper confidence bounds.
10. Total retained measured and startup observations.
11. GC, fixture and execution-environment findings.
12. Remaining unexplained performance differences.
13. Regression test results and warning assessment.
14. Alpha Atlas and research-integrity results.
15. Any application or benchmark changes.
16. Final branch and PR head.
17. Evidence artifact references.
18. Confirmation of zero paid requests.
19. Confirmation of zero production changes.
20. Recommended next authorization.

If every mandatory offline gate passes, recommend the separately authorized eight-request live OpenAI compatibility probe capped at $0.02.

If any mandatory gate fails, provide the bounded engineering decision memorandum and stop.

Do not execute the live probe, merge a PR or initiate a deployment.

The objective is to make a statistically defensible, finite performance acceptance decision while preserving MoneyBot Labs' completed migration work and investment intelligence safeguards before the December 11, 2026, API shutdown.