# Production release readiness

**ADDITIONAL_EVIDENCE_REQUIRED.** The continuity exception applies to review of one pinned application's pre-inference latency. The live compatibility probe is blocked before its first attempt. The release owner and financial reviewer have decisions outstanding. No production changes have been authorized.

## Project preflight and financial review

- [ ] The project owner identifies the nonproduction project by nonsecret project ID. Provide redacted evidence from its settings of both exact enabled models, effective project/organization RPM and TPM, available quota and global Standard billing route. Record the source and verification date.
- [ ] Make an existing, project-scoped credential available to the dedicated runner through secret injection. Supply its binding name only. Keep the value out of chat, shell history, the PR and artifacts. The saved keys on the two Render services are outside this probe's authorization.
- [ ] Pin each fixture's full body hash. Verify model-specific token counts including schema and instructions. Bind counts and the effective global Standard rates to a reviewed preflight record. Have the independent non-retrying sender verify its allowlist, TLS, deadline, disabled redirects and singleton durable ledger before its first dispatch. Reconcile every prior reservation, including any unknown outcome, before opening the ledger. Secure the canonical live ledger against reset or concurrent copies.
- [ ] Review usage, reported model and tier, latency, completion status and all eight fixture-specific quality decisions. Obtain independent domain-owner sign-off where financial quality is still outstanding. The synthetic probe cannot establish actual aggregate usage, bills, production latency or safe unlocked decisions. Confirm aggregate usage and spend from authorized account evidence separately. [Preflight](controlled_live_probe_preflight.json) · [Fixture review](controlled_live_probe_financial_quality_review.md)

## Service verification

| Render service | Owner-supplied inventory | Evidence or decision still needed |
|---|---|---|
| Moneybot | Active web. Saved `AI_ENABLED=true`, `AI_PROVIDER=openai`, `AI_MODEL=gpt-5-mini`; key present. | Verify effective running commit and process settings, linked group precedence, enabled lanes, current regional routing and caches. |
| Moneybot-Pro | Active web. Owner attests to the same saved values. | Verify independently for this process. The screenshot and owner confirmation concern saved settings. |
| moneybot-market-stream | Active worker. Reported on audited commit. | Verify worker-specific bindings, groups and any AI usage before deciding whether it needs a change. |
| Moneybot notifications | Active cron. | Verify effective bindings and external triggers. Preserve its schedule. |
| moneybot-warm-ping | Active cron. | Verify target service and integrations. Preserve its schedule. |
| moneybot-weekly-refresh | Suspended cron. | Verify relevant saved configuration without activating it. |
| moneybot-daily-ops | Suspended cron. | Verify relevant saved configuration without activating it. |

The owner reported both webs and the worker deployed on November 5 at the audited commit. Establish the current state of each target, external schedulers and integrations, deployment filters and effective environment-group values before proposing changes. Automatic deployment is enabled on all seven discovered services. A merge to a tracked branch can initiate builds and deployments. Both web services and the worker were reported to have PR previews disabled. No Render inspection or setting change occurred in Phase C. [Owner-attested evidence](../phase-a/phase_a_owner_configuration_evidence.json)

## Later cutover and rollback approval

- [ ] A named release owner accepts the residual latency risk for the **specific production release**, services and window. Assign a rollback operator. Reassess the exception if application code, workloads or material configuration change.
- [ ] Review the compatible application/environment pair and cutover sequence together. Start with the reviewed build and inference disabled, validate deterministic behavior under separate production authorization, then enable one approved lane at a time after verification. Quick Ask/Clearview use `gpt-6-luna` low and Portfolio uses `gpt-6.1-terra` low. Remove the retiring legacy override. Refresh processes to invalidate stale caches and verify live bindings independently on both web services. [Exact proposed configuration](../phase-a/phase_a_render_cutover_plan.md)
- [ ] Approve a supported rollback pair. One offline-tested alternative uses `gpt-6.1-terra` low for both lanes, subject to project access and budget. The offline-tested no-inference pair uses the reviewed build, absent legacy override, `AI_ENABLED=false`, `AI_QUICK_ASK_ENABLED=false` and `AI_PORTFOLIO_ENABLED=false`, while keeping supported profile IDs. Valid deterministic decisions keep their provenance and unavailable decisions stay unavailable. Disabling one lane can contain commentary failures. The first snapshot precedes inference, so disabling commentary does not establish a latency fix. [Rollback evidence](../phase-a/phase_a_rollback_verification.md)

## Proposed monitoring and stop conditions for later owner approval

Record first-frame p50, p95 and p99 by service, lot count (especially 1 and 5), process freshness and market-cache condition where observable. Compare comparable traffic windows with denominators, generation latency separately, timeout/refusal/incomplete categories, model/tier, token use, spend and known safety checks. Before deployment, name the comparison window, minimum volume and production first-frame p95/p99 limits for each required cohort. No production-representative baseline is available here.

Halt expansion on a sustained breach of an owner-approved latency limit or a reproducible one-lot tail increase. Keep monitoring the deterministic route and decide whether to roll back the approved build/configuration pair. For lost authority, invented advice, fabricated price/confidence, provenance drift, a privacy/credential issue, unexpected dispatch, changed model/tier or spend breach, stop the affected inference lane immediately under the separately approved rollback plan. Preserve evidence, verify operation in no-inference mode and seek owner review before resumption. No production monitoring, rollback, merge or deployment was executed. [Deferred performance follow-up](deferred_portfolio_performance_followup.md)
