# Billing reconciliation

**Calculated usage reconciles. Account invoice reconciliation is pending.** I summed per-attempt usage and multiplied by the recorded Global Standard prices. Zero cached input tokens were reported. Reasoning is a subset of output and is counted once. Eight free non-generation counts and one earlier model-list request are tracked separately from the eight inference attempts. [Results](../phase-c/superseding_one_time_probe/completed_probe_results.json) · [Pricing evidence](../phase-c/controlled_live_probe_cost_verification.json)

| Model | Requests | Input | Output (reasoning) | USD per million input / output | Calculated USD | Maximum reserved USD |
|---|---:|---:|---:|---|---:|---:|
| gpt-6-luna | 4 | 989 | 408 (135) | 0.10 / 0.50 | 0.0003029 | 0.00084 |
| gpt-6.1-terra | 4 | 671 | 290 (105) | 1.00 / 5.00 | 0.0021210 | 0.01240 |
| Total | 8 | 1,660 | 698 (240) | | 0.0024239 | 0.01324 |

Each reservation used 1,000 uncached input and either 220 Luna or 420 Terra output tokens. The superseding $0.02 campaign closed with zero remaining attempts. The owner attested to initial validation-project spend of $0, at least $0.02 usable capacity and a $1 project limit. These are configuration and capacity evidence. No account-level usage export or settled invoice accompanied the results. The retired campaign retains unknown actual spend and $0.02 potential exposure. The combined authorized ceiling was $0.04.

## Billing owner handoff

1. In the organization Usage and Costs views, select MoneyBot-Migration-Validation (`proj_2mBzfjE75oKFmtS1rGBF3YiE`), UTC, and the full December 2 campaign day, including the completion record around 20:29 UTC. Capture filter, time range, data-through timestamp and export precision. Review the retired campaign period separately.
2. Group by project, model and service tier where available. Record requests, uncached/cached input, billed output and any reasoning breakdown, adjustments and other consumers. Compare model subtotals above. Identify the free count requests separately if exposed. Keep account identities, prompts and credentials out of the evidence.
3. Export fractional-dollar costs or a detailed usage line. $0.0024239 can display as $0.00 at cent precision. Recheck after the dashboard has posted the entire window and reconcile to the settled billing period, distinguishing credits, taxes and rounding. Record any unmatched activity, owner and disposition. A zero display cannot settle historical attempts.
