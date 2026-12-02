# Phase A.2 remaining gates

| Decision | Status |
|---|---|
| Revised performance acceptance | FAIL |
| Root-cause investigation | ROOT_CAUSE_PARTIALLY_VERIFIED |
| Overall offline validation | FAIL |
| Migration readiness | ADDITIONAL_EVIDENCE_REQUIRED |

1. **Performance and owner decision.** Six individual upper bounds exceeded the 1.10 ceiling. The completed campaign remains the sole Phase A.2 acceptance run. Owner review of the engineering decision memorandum is next. The original Phase A failure and Phase A.1 results remain preserved. [Decision memorandum](phase_a2_engineering_decision_memorandum.md)
2. **Controlled provider validation.** The current paid budget is $0. The separate eight-request, $0.02 proposal remains pending. Live compatibility, entitlements, rate limits, actual cost, provider latency and financial explanation quality still require separate evidence and authorization. [Original validation plan in draft PR #672](https://github.com/Moneybot-lab/Moneybot/blob/bf6002b7c1c15441bb42056d32a3c947569bd9d1/docs/reports/openai-api-migration-2026/openai_migration_validation_plan.md)
3. **Effective service configuration.** The owner attested that both web services had saved settings selecting the retiring model. Effective process bindings, linked environment groups, worker settings, external integrations and schedulers, aggregate use and billing remain unverified. The proposed Render settings and the supported-profile and no-inference rollback pairs remain available for separate owner review. [Phase A cutover plan](../phase-a/phase_a_render_cutover_plan.md) · [Rollback verification](../phase-a/phase_a_rollback_verification.md)
4. **Release authority.** Production changes, smoke tests and deployment require explicit release authorization. Render automatic deployment on the discovered services makes a merge into main consequential. PRs #672 and #673 remain open drafts. Unlocked Portfolio actions still require separate quantitative validation and release authorization. Alpha Atlas certification and research contracts retain their prior status. [Phase A release gates](../phase-a/phase_a_remaining_gates.md)
