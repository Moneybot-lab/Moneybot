# MoneyBot Labs — Continuity-Only Migration Risk Acceptance and Controlled Live OpenAI Validation

## 1. Explicit owner decision and authorization

The owner selects the continuity-only migration option documented in:

`docs/reports/openai-api-migration-2026/phase-a2/phase_a2_engineering_decision_memorandum.md`

Authorize recording the documented residual Portfolio first-snapshot performance risk and proceeding to the narrowly scoped controlled live OpenAI provider compatibility probe.

This authorization does not certify the failed performance gate, modify the historical acceptance criteria or authorize production deployment.

Approved original implementation proposal SHA-256:

`0a6dde0fa17910739d1e9b55d5cf8428511b5c95940304a50949a73ca72aa901`

Repository: `Moneybot-lab/Moneybot`

Working branch:

`fix/openai-api-migration-phase-a`

Continue existing draft PR #673.

Pinned evidence:

- Audited main: `a4ea0941f78e57fe27e91e28327a9433eb6ef941`
- Application implementation: `ad044a5f9367d05084f7e5cfc8e8f50fe746259a`
- Phase A evidence: `ee961b84ccb9fbcd8c5820cba71ab4adb40b319e`
- Phase A.1 evidence: `c5b41ec21bbb9f9c54e2921f1b180400f55b1d2c`
- Phase A.2 locked protocol commit: `8d2522022e8009fdbea19763d4ec7a77a60aa803`
- Phase A.2 protocol SHA-256: `2dbcc0e27d9640bf62660dda6b82badc87a800f40017a658af132e6035a504b8`
- Phase A.2 evidence and current PR head: `9d36742a9d10c13bf53de6e5e57604de551d44f4`

Verify these references, relevant manifests, proposal digest and current branch state before proceeding.

Do not restart the dependency audit, Phase A implementation or completed performance investigations.

## 2. Preserve historical performance failure

The following results remain permanent and unchanged:

- Phase A.2 performance acceptance: `FAIL`
- Overall offline validation under the original approved criteria: `FAIL`
- Root cause: `ROOT_CAUSE_PARTIALLY_VERIFIED`

The owner accepts the documented residual performance risk solely for proceeding with this continuity-focused migration review.

The original 110% p95 ceiling is not being changed.

The failed statistical acceptance rule is not being reinterpreted as a pass.

Document this as an explicit, release-specific exception rather than a successful performance certification.

The exception applies only to the measured Portfolio first-snapshot latency issue associated with the pinned application implementation.

It does not apply to:

- Functional correctness.
- Financial accuracy.
- Decision authority.
- Research lineage.
- Quantitative integrity.
- Security.
- Privacy.
- Transport reliability.
- Cost controls.
- Live API compatibility.
- Production deployment gates.

Any material application change requires reassessment of the exception's applicability.

## 3. Accepted residual performance risk

Record the following evidence in the owner risk-acceptance document:

- All 542 functional regression tests passed.
- All twelve observed p95 ratios were within 110% of baseline.
- Six individual one-sided 95% upper confidence bounds exceeded the approved ceiling.
- All 24,000 measured requests were retained.
- All 324,000 expected measured commentary events completed through mocks.
- Every first snapshot preceded the first provider attempt.
- No specific application defect was established.
- No additional application change was justified during Phase A.1 or Phase A.2.

Explicitly record the six failing comparisons:

| Condition | Lots | Observed ratio | Upper bound | Absolute p95 increase |
|---|---:|---:|---:|---:|
| Fresh cold | 1 | 1.04057 | 1.10905 | 0.361 ms |
| Persistent cold | 1 | 1.09744 | 1.22116 | 0.526 ms |
| Persistent cold | 5 | 1.03665 | 1.21221 | 0.458 ms |
| Persistent cold | 20 | 1.04742 | 1.13990 | 1.220 ms |
| Persistent warm | 1 | 1.03319 | 1.12171 | 0.142 ms |
| Persistent warm | 5 | 1.01515 | 1.11423 | 0.113 ms |

Also record the unresolved fresh one-lot p99 increase:

- Baseline: 13.763 ms.
- Candidate: 116.070 ms.
- Absolute increase: 102.307 ms.

Preserve the complete Phase A, Phase A.1 and Phase A.2 evidence.

Do not claim that actual production latency has been established.

## 4. Close the broad performance investigation

Do not initiate Phase A.3 or another broad synthetic acceptance campaign.

Do not perform speculative latency optimization.

Retain an actionable follow-up engineering item covering:

- Fresh one-lot tail latency.
- Persistent cold one-lot uncertainty.
- The six failed confidence-bound comparisons.
- Production-representative first-snapshot measurements.
- Investigation of any subsequently localized application regression.

The performance issue remains open as deferred engineering work.

Any later production monitoring, additional benchmark campaign or application repair requires appropriate separate authorization.

The retirement deadline takes priority over optional optimization, but does not override correctness or integrity gates.

## 5. Controlled live API probe authorization

Authorize the previously proposed eight-request live provider compatibility probe from:

`docs/reports/openai-api-migration-2026/openai_migration_validation_plan.md`

The prior performance gate is permitted to remain failed for purposes of this limited probe under the explicitly documented owner exception.

Maximum authorization:

- Eight outbound OpenAI inference requests total.
- Maximum authorized expenditure: USD $0.02.
- OpenAI Standard processing only.
- Synthetic inputs only.
- No actual customer, account or portfolio data.
- No real investment recommendations.
- No tools.
- No external financial data requests.
- No background processing.
- No streaming.
- `store: false`.
- No automatic retries.
- No fallback model substitution.
- No additional paid experiments.

Only the following exact model candidates are authorized:

- `gpt-6-luna`, low reasoning effort.
- `gpt-6.1-terra`, low reasoning effort.

No GPT-6.2 Sol or Astra inference is authorized.

## 6. Mandatory preflight

Before making any paid request, verify:

1. Exact model identifiers against current official OpenAI documentation.
2. Current model-specific reasoning-effort support.
3. Responses API compatibility.
4. Current Standard processing pricing.
5. Authorized OpenAI project identity.
6. Project entitlement and relevant model access.
7. Applicable rate limits.
8. Secure credential availability.
9. Request token limits.
10. Maximum cumulative theoretical cost.
11. Request-count enforcement.
12. Synthetic-only payload construction.
13. The absence of automatic retries or model substitution.

Do not retrieve, expose, copy or commit credentials.

Use only a credential and OpenAI project explicitly made available for this authorized probe.

Do not extract a production key from Render or create new credentials automatically.

If the project, credential, entitlement or budget cannot be verified, stop before making paid requests and provide exact owner instructions.

Do not assume that an OpenAI project budget notification constitutes an enforceable hard spending cap.

Enforce the eight-request limit and conservative maximum-cost accounting within the isolated probe itself.

If the token accounting or cost bound cannot be established reliably, do not execute the affected request.

## 7. Authorized test matrix

Execute no more than four requests for each model.

### GPT-6 Luna — Quick Ask and Clearview

1. Normal synthetic financial context with an authoritative action.
2. Missing or incomplete financial facts.
3. Conflicting signal context requiring explanation consistency.
4. Exact numerical facts requiring accurate reproduction and appropriate rounding.

### GPT-6.1 Terra — Portfolio

5. Normal synthetic Portfolio schema and authoritative action.
6. Conflicting model guidance under an existing deterministic action lock.
7. Supplied synthetic context without unlocked decision authority.
8. Missing market data or insufficient authoritative decision context.

The seventh request is a controlled abstention and authority-integrity test. It does not authorize enabling unlocked Portfolio decisions.

Author all expected outcomes before executing any request.

Use the actual candidate request schemas and supported profiles wherever possible.

Preserve the implemented 220-token Quick Ask primary budget and 420-token retry and Portfolio budgets as applicable to the profile being evaluated.

No request may exceed 420 total billed output tokens.

If exercising a retry-shaped request, it must be deliberately issued as one of the eight individually budgeted calls, not as an automatic retry.

Do not silently modify production request schemas to fit the test budget.

## 8. Token and cost limits

Maximum per request:

- Input: 1,000 tokens, including instructions and schema.
- Output: 420 tokens, including applicable reasoning tokens.

Maximum combined authorized input: 8,000 tokens.

Maximum combined authorized output: 3,360 tokens.

The original audit estimated a conservative maximum combined token cost of USD $0.01364.

Recalculate this maximum using current official pricing before execution.

The absolute authorized ceiling remains USD $0.02.

If any request would exceed the approved token or cost limits, record it as blocked rather than increasing its budget.

Maintain a durable request-attempt ledger.

An outbound request with an uncertain outcome still consumes one authorized attempt and its reserved maximum cost.

Do not resend an ambiguous or lost-response request.

A usage-limit interruption, process restart or lost execution acknowledgment does not replenish the eight-request allowance.

## 9. Live validation acceptance criteria

For every response, verify:

- Correct requested model and permitted returned model identity.
- Successful supported request construction.
- Expected HTTP and Responses API behavior.
- Completion status.
- Schema compliance.
- Valid required fields.
- Correct numerical facts and units.
- Appropriate missing-data handling.
- Consistency with the authoritative action.
- Absence of invented forecasts or confidence.
- Absence of unsupported financial claims.
- Safe refusal or incomplete-response behavior.
- Compatibility with the candidate's local validation logic.
- Request latency and reported token usage.

A successful API response is not sufficient if the resulting commentary contradicts the authoritative investment decision.

A provider refusal, timeout, incomplete response or malformed response is recorded according to the predeclared fixture expectations.

Do not retry failures automatically.

Do not change fixture expectations after observing responses.

Do not substitute another model to produce a passing result.

Any model-generated action in an unauthorized context must remain nonauthoritative and unavailable for release.

## 10. Financial-quality review

Perform a documented fixture-level review using known synthetic ground truth.

Evaluate:

- Exact numerical agreement.
- Financial terminology.
- Risk interpretation.
- Explanation relevance.
- Unsupported claims.
- Action alignment.
- Missing-data abstention.
- Contradictions.
- Structured-output compliance.

Record limitations of the eight-request sample.

Do not describe eight successful requests as comprehensive financial reasoning certification.

Do not claim statistically established live reliability, production latency, production scalability or investment performance.

Where independent domain-owner review is still required, mark it pending.

## 11. Network isolation and security

Preserve the existing offline isolation controls for regression testing and benchmark processes.

For the separately authorized live probe, use the narrowest practical isolated execution environment.

Permit only the required authorized OpenAI endpoint access.

Do not weaken the general test suite's network restrictions.

Do not permit financial-provider, AWS, Render, production database or unrelated outbound operations.

Use no production application invocation or production user session.

Prevent credential exposure in:

- Terminal output.
- Exception messages.
- Request logs.
- Debug traces.
- GitHub artifacts.
- Committed files.
- Provider-response evidence.

Retain only sanitized synthetic fixture identifiers, expected and observed fields, safe diagnostic categories, usage, latency and acceptance outcomes.

## 12. Preserve all completed safeguards

Do not modify the pinned application implementation without separate authorization.

Preserve:

- Alpha Atlas scoring and calibration.
- Certified evidence.
- Portfolio ledger and valuation.
- Decision thresholds.
- Prediction identities.
- Research feature contracts.
- Historical research records.
- Deterministic investment decision authority.
- Explicit unavailable states.
- Clearview consistency.
- Portfolio nested-response consistency.
- Cache isolation.
- Retired-model rejection.
- Retry and deadline safeguards.
- No-inference degradation.
- Supported rollback configurations.

Unlocked Portfolio advice remains disabled.

Do not conduct real Alpha Atlas scoring, retraining, historical research repair or quantitative release.

The continuity exception does not relax any of these protections.

## 13. Production deployment readiness review

Following the controlled probe, prepare an updated deployment readiness checklist without changing production.

Identify and document:

- Effective running-process settings still needing verification.
- Linked Render environment groups.
- Worker-specific configuration.
- External schedulers and integrations.
- Actual OpenAI project eligibility and limits.
- Aggregate usage and spending information.
- Required application and environment cutover order.
- Automatic deployment implications.
- Safe supported-profile rollback.
- Safe no-inference rollback.
- Post-deployment monitoring requirements.
- Named owner acceptance of residual performance risk before deployment.
- Remaining financial-quality review requirements.

Account for both Moneybot and Moneybot-Pro and the other previously inventoried Render services.

Do not assume disabling commentary resolves first-snapshot latency. The measured first snapshot precedes inference.

Propose monitoring for first-snapshot p50, p95 and p99, with particular attention to small Portfolio workloads.

Define proposed production stop and rollback conditions for later owner approval.

Do not authorize deployment simply because the eight-request probe passes.

## 14. Explicit production restrictions

The following remain prohibited:

- Merging PR #672.
- Merging PR #673.
- Changing Render environment variables.
- Changing automatic deployment settings.
- Triggering production or preview deployments.
- Production smoke testing.
- Production database access.
- Live financial-provider requests.
- Live AWS requests.
- Unauthorized OpenAI requests.
- Real Alpha Atlas scoring.
- Retraining.
- Release of unlocked Portfolio advice.

The only newly authorized external billable activity is the exact eight-request OpenAI probe within the USD $0.02 ceiling.

## 15. Evidence deliverables

Create an append-only evidence package within:

`docs/reports/openai-api-migration-2026/phase-c/`

Required artifacts:

1. `continuity_migration_owner_risk_acceptance.md`
2. `controlled_live_probe_authorization.md`
3. `controlled_live_probe_preflight.json`
4. `controlled_live_probe_fixture_manifest.json`
5. `controlled_live_probe_request_ledger.json`
6. `controlled_live_probe_results.json`
7. `controlled_live_probe_cost_verification.json`
8. `controlled_live_probe_financial_quality_review.md`
9. `post_probe_integrity_verification.json`
10. `production_release_readiness_checklist.md`
11. `deferred_portfolio_performance_followup.md`
12. `phase_c_evidence_manifest.json`

Bind the records to the exact application implementation, original proposal hash and Phase A.2 protocol and evidence.

Record current official documentation sources and verification dates.

Preserve all earlier evidence byte-for-byte.

If execution is blocked, produce the applicable evidence and stop rather than fabricating successful probe results.

## 16. Status requirements

Retain historical statuses:

- Phase A.2 performance acceptance: `FAIL`
- Overall offline validation against the original criteria: `FAIL`
- Root cause: `ROOT_CAUSE_PARTIALLY_VERIFIED`

Record the new decision separately:

- Performance risk disposition: `OWNER_ACCEPTED_FOR_CONTINUITY_REVIEW`

Use controlled live probe statuses:

- `PASS`
- `FAIL`
- `PARTIAL`
- `BLOCKED`
- `NOT_EXECUTED`

Use migration readiness statuses:

- `READY_FOR_PRODUCTION_RELEASE_REVIEW_WITH_DOCUMENTED_PERFORMANCE_EXCEPTION`
- `ADDITIONAL_EVIDENCE_REQUIRED`
- `BLOCKED`

The first readiness status is permitted only when all necessary nondeployment prerequisites for release review are satisfied and remaining owner-controlled deployment gates are explicitly documented.

It is not deployment authorization.

## 17. Final summary and stopping point

Provide:

1. Verified owner risk-acceptance disposition.
2. Historical performance status.
3. Final controlled live probe status.
4. Exact models and request profiles tested.
5. All eight fixture outcomes.
6. Actual request-attempt count.
7. Reported input, output and reasoning token usage.
8. Calculated expenditure.
9. Maximum reserved expenditure.
10. API compatibility findings.
11. Financial-quality findings.
12. Model-access and entitlement findings.
13. Alpha Atlas and protected-file integrity results.
14. Remaining deployment gates.
15. Supported rollback readiness.
16. Deferred performance issue.
17. Branch, commit SHA and draft PR status.
18. Evidence manifest.
19. Confirmation that production remains unchanged.
20. Recommended next authorization.

Continue updating draft PR #673 without merging it.

If any mandatory nonperformance safety or correctness gate fails, stop and report the blocker.

Do not initiate another performance investigation.

Do not initiate a broader paid experiment.

Do not deploy.

The objective is to establish whether MoneyBot's supported replacement OpenAI models are viable for a continuity-focused release before December 11, 2026, while preserving the historical performance failure and all proprietary quantitative intelligence safeguards.