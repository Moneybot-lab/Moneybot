# Rollback after the December 11 shutdown

Retain the reviewed Phase A build with its matching configuration. Original main still constructs retiring-model requests and incompatible effort values. Reintroducing those defaults is unsuitable for a post-shutdown rollback.

| State | Global flag | Quick flag / model | Portfolio flag / model | Expected behavior |
| --- | --- | --- | --- | --- |
| Candidate | true | true / `gpt-6-luna` | true / `gpt-6.1-terra` | Low-effort bounded commentary |
| Conservative supported pair | true | true / `gpt-6.1-terra` | true / `gpt-6.1-terra` | Same Quick and Portfolio budgets and authority policy |
| Isolate Quick Ask and Clearview | true | false / `gpt-6-luna` | true / `gpt-6.1-terra` | Quick and Clearview retain locally supported decisions |
| Isolate Portfolio | true | true / `gpt-6-luna` | false / `gpt-6.1-terra` | Portfolio keeps eligible model or local rule and provenance |
| No inference | false | false / `gpt-6-luna` | false / `gpt-6.1-terra` | Neither lane sends an inference request |

All states use `AI_PROVIDER=openai`, an absent legacy `AI_MODEL`, and the timing values in the cutover plan. The flags are `AI_ENABLED`, `AI_QUICK_ASK_ENABLED` and `AI_PORTFOLIO_ENABLED`. Reapply the reviewed build and configuration as one release and restart processes to discard old cache entries. A missing secret, invalid lane override, unsupported provider or exhausted transport produces an unavailable explanation. Insufficient decision evidence produces a null recommendation. An independently supported HOLD remains a valid action.

The fixed-clock factory matrix covers December 10, 11 and 12 UTC, including invalid legacy configuration and supported explicit overrides. Service and Flask tests exercise both profiles, disabled inference, missing quotes, permanent errors, cooldown, recovery and nested/UI consistency. A separate synthetic trace captures each profile's incomplete first response and successful retry. [Offline results](phase_a_offline_validation_results.json) · [Profiles and request samples](phase_a_model_profiles.json)

Operational rollback still requires the owner to verify model access, environment-group effects, process bindings and deployment authorization. No production rollback was executed.
