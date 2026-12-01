# Decision authority and research lineage

A provider response can select reviewed neutral risk notes and checks for an action MoneyBot already chose. Arbitrary provider prose, model confidence, probability and trade direction cannot enter the served decision. Local validation checks the exact fields, action, action-bound text and allowed list contents before the API exposes an enhanced result. Provider failure leaves the originating action and reason available.

| Consumer | Decision and explanation behavior |
| --- | --- |
| Quick Ask | Eligible deterministic decision first, then the existing local signal rule with usable quote and supporting signal. The API binds commentary to the displayed personalized action, preserves the base action for provenance, and suppresses unusable or mismatched evidence. |
| Clearview | Checks the ticker, displayed recommendation and numerical score. Its buy threshold can produce HOLD OFF under a Quick Ask BUY. The badge then explains Clearview’s own threshold. Missing authority or score produces UNAVAILABLE. |
| Portfolio | Eligible deterministic action first, then the existing per-position rule with independent evidence. Existing consistency and suitability policy can adjust the action. The final action and policy reason are bound into the nested commentary result. No model action can compete with either source. |
| Progressive Portfolio and modal | The snapshot establishes the observation. Later commentary cannot change ledger fields. The stream rechecks lot and profile context, discards obsolete updates, and does no inference for missing authority. The modal displays the final action and neutral guidance. |
| Missing quote | Current price and performance derived from an absent quote are unavailable. Internal portfolio weight and ledger calculations retain the established bookkeeping basis. An entry cost cannot establish a current trade recommendation. |

## Downstream contracts

The Quick Ask and Portfolio logging call sites produce decision snapshots before any downstream transformation. The source comes from the eligible MoneyBot decision. Commentary mode is tracked separately. A missing decision emits no recommendation event. A progressive commentary update no longer generates a second recommendation record for the same snapshot.

`prediction_evidence.classify_event` distinguishes portfolio advice, rule-based recommendations and identified forecasts. `historical_evidence.project_prediction` requires an eligible forecast contract. Day 8 reads recommendations from the snapshot or event and can encode the BUY/HOLD/SELL fields even for a row that would be ineligible as a probabilistic forecast. Model-supplied actions therefore remain disabled at the producer. Separate quantitative authorization and research isolation would be necessary before enabling them.

Synthetic route events were projected through those existing readers and `day8_build_decision_training_dataset.build_rows` with mocked future returns. Opposing model outputs left the independently selected SELL action and its feature unchanged. A Quick Ask BUY preserved its rule attribution. Neither acquired a model version, probability or eligible forecast. Missing, stale, entry-based and mismatched quotes produced no authoritative event. Regression tests also exercised deterministic locks, subsequent policy adjustments, repeat lots and progressive ordering. [Offline validation](phase_a_offline_validation_results.json)

Protected research readers, feature contracts, certified data, historical decisions and validation datasets were read-only. These checks establish producer containment in the candidate. They do not determine which records historical training consumed. [Protected-file verification](phase_a_alpha_atlas_integrity_verification.json)
