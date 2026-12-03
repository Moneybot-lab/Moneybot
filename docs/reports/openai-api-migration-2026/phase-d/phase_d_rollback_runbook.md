# Rollback and monitoring

Use the reviewed application build and the shared settings from the cutover table (openai, 6.0 s, 120 s cooldown, 300 s Quick cache, existing production secret reference, legacy AI_MODEL absent). Apply the following complete lane pairs per affected web service. Each row lists the global, Quick and Portfolio flags in that order. [Shared settings](phase_d_cutover_runbook.md)

| State | AI_ENABLED / AI_QUICK_ASK_ENABLED / AI_PORTFOLIO_ENABLED | AI_MODEL_QUICK_ASK | AI_MODEL_PORTFOLIO |
|---|---|---|---|
| Isolate Portfolio | true / true / false | gpt-6-luna | gpt-6.1-terra |
| Isolate Quick and Clearview | true / false / true | gpt-6-luna | gpt-6.1-terra |
| Full no-inference fallback | false / false / false | gpt-6-luna | gpt-6.1-terra |
| Conditional supported alternative | true / true / true | gpt-6.1-terra | gpt-6.1-terra |

Prefer full no-inference for a shared configuration, privacy, authority or cost fault. The Terra-for-both pair is offline-tested. Quick workload live quality on Terra, production access, throughput, budget and release-owner approval are prerequisites to selecting it. Exclude the retiring GPT-5 mini and builds with legacy defaults. Preserve the no-inference configuration as a separate supported recovery even if both production models lose access. [Offline rollback evidence](../phase-a/phase_a_rollback_verification.md)

1. On a stop condition, freeze expansion and notify the release and rollback owners. Record service, time, release ID, affected lane and sanitized error category. For a shared exposure contain both web services. Keep queued deploys and hooks fenced.
2. Apply the selected complete pair under the authorized rollback procedure and deploy/restart the reviewed compatible build. Confirm the live deployment on every instance, old processes drained and stale process caches gone. An in-flight call can still complete and incur cost. Preserve records and reconcile it. Keep prior running service capacity available where safe.
3. Repeat only the separately approved deterministic smoke. Verify top-level and nested actions/sources, suitability, explicit unavailable decisions, unchanged holdings/valuation and zero attempts on every disabled lane. Compare protected research provenance with its approved baseline. Check worker and cron status, health, costs and errors. Reconcile migrations with the DB owner. Application rollback never entails automatic database downgrade.
4. If deterministic operation or startup is unhealthy, invoke the named service/DB incident recovery plan. Keep inference disabled and the release on hold. Re-enable or restore auto-deploy only after explicit authorization and a fresh check of the release target.

## Observation and stop criteria

| Observe per service and lane | Operator decision |
|---|---|
| First snapshot p50/p95/p99 and N by 1, 5 and larger lot counts, fresh vs persistent process and cache state when available. Record first-frame and commentary separately. | Before release, set comparison baseline, window, minimum N and acceptable changes in ms. Hold progression on insufficient data. Stop expansion on sustained threshold breach or recurrence of the fresh one-lot tail. |
| Per-operation and per-view commentary latency, lot completions, expirations, busy admissions, unavailable outcomes, retries, timeout, refusal, incomplete, malformed/schema failures, cooldown hits and missing-price abstention. | Record event counts and eligible-request denominators. Compare against owner-set rates each stage. Isolate a lane on sustained degradation. |
| Requested/returned model and service tier, project, attempts, cached/uncached input, total output including reasoning, daily spend and rate limits. | Verify dimensions using approved aggregate diagnostics and provider usage. Stop immediately for unexpected model/tier, attempts on disabled lanes, budget violation or unbounded calls. |
| Authority, missing data, privacy and research lineage. Inspect authorized synthetic or redacted observations of final action, source, nested fields and trace identity. | Immediately contain affected services on a financial contradiction, fabricated recommendation, privacy leak, source/observation corruption or any release of unlocked advice. Escalate to the release owner. |

The pinned bounded sampler defaults to off (rate 0, max 2/minute, duration 900 s). Its allowlisted metrics cover sampled routes and usage. Establish authorized coverage for both lanes, denominators, latency and tier/model evidence before enablement. The application does not enforce a returned service tier and tolerates a missing model identifier. Dashboard limits and a sample cannot establish complete per-request observability. Set any instrumentation change or temporary sampling in a separate approved scope. The first snapshot is pre-inference. Disabling commentary does not cure the historical fresh one-lot tail. [Sampler](../../../../moneybot/services/request_timing.py) · [Deferred issue](../phase-c/deferred_portfolio_performance_followup.md)
