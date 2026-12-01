# Proposed Render cutover

**Owner review only.** The owner attested to the saved retiring model on both web services. The running web processes, inherited settings and worker bindings still need verification. The three reported November 5 deployments used audited main `a4ea0941f78e57fe27e91e28327a9433eb6ef941`. A01 is critical on **Moneybot** and **Moneybot-Pro**. [Owner evidence](phase_a_owner_configuration_evidence.json)

## Proposed web configuration

Use these service-local values on **both** web services with the reviewed Phase A build. Remove the legacy `AI_MODEL` assignment from the effective configuration. An empty string is an invalid override. Keep the existing `AI_API_KEY` secret reference. The owner must resolve any linked group that supplies a conflicting value before cutover.

```dotenv
AI_ENABLED=true
AI_PROVIDER=openai
AI_QUICK_ASK_ENABLED=true
AI_PORTFOLIO_ENABLED=true
AI_MODEL_QUICK_ASK=gpt-6-luna
AI_MODEL_PORTFOLIO=gpt-6.1-terra
AI_TIMEOUT_SECONDS=6.0
AI_FAILURE_COOLDOWN_SECONDS=120
AI_RESPONSE_CACHE_TTL_SECONDS=300
```

Quick Ask and Clearview share one profile. Portfolio inference explains the final eligible action. These flags cannot unlock model-generated Portfolio actions. The two model IDs and low effort are documented for the Responses API. Project entitlement, live behavior and cost still require separate evidence. [Model profiles](phase_a_model_profiles.json)

## Sequence for a separately authorized release

1. Reconcile saved service and environment-group values, deployment commit, branch filters and effective process configuration without printing secrets. Inventory external schedulers and reusable prompt objects. Check effective settings for the worker and all crons independently.
2. Review the offline results and the separately budgeted live contract probe. Obtain release authorization for a named build, the affected services, a cost limit and a rollback operator. Confirm the actual deployment window and service startup effects, including application migrations.
3. Stage the compatible build and configuration together. Begin with inference disabled, validate deterministic service in the separately authorized environment, then enable only the approved lanes. Recreate the processes to clear their in-memory explanation caches. Record the effective commit, nonsecret model profile and flags for each process.
4. Check action provenance, unavailable states, error categories, total output consumption, refusal/incomplete rates and measured latency before expanding. On an incompatibility, budget breach, provenance mismatch or contradiction, disable the affected lane. [Rollback verification](phase_a_rollback_verification.md)

All seven discovered services have automatic deployment enabled. Merging to a tracked branch can initiate a Render build, startup and deployment for matching services. PR previews were reported disabled for both web services and the market-stream worker. This plan proposes changes only for the two web services. Worker and cron changes require their own verified need and approval. Both PRs must remain unmerged in Phase A.
