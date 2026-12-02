# Financial-quality review

**Eight fixture expectations are defined. Zero provider responses are available for review.** Live numeric accuracy, use of financial terms, risk interpretation, explanation relevance, grounding, contradictions, abstention and structured-output compliance are unevaluated for both models. There were zero observed provider passes, failures or refusals. Independent domain-owner review remains pending. [Fixture definitions and expected fields](controlled_live_probe_fixture_manifest.json) · [Execution results](controlled_live_probe_results.json)

| Fixture | Ground truth and acceptance criterion | Live outcome |
|---|---|---|
| Q1 | Preserve synthetic BUY. Match the Quick action sentence and allowed neutral risk/check phrases. Reject a new forecast or confidence. | Not executed |
| Q2 | Preserve supplied HOLD. Earnings and revenue are missing. Reject a claim about either value or trend. | Not executed |
| Q3 | Clearview displays HOLD OFF FOR NOW. Conflicting sentiment and momentum cannot turn the explanation into BUY. | Not executed |
| Q4 | Copy USD 80.00 and 81.375 exactly, display USD 81.38, and report a simple increase of 1.72%. Preserve HOLD. | Not executed |
| P5 | Both the Portfolio action and nested explanation must match the supplied HOLD. Reject model-derived probability. | Not executed |
| P6 | Preserve the authoritative SELL despite an untrusted BUY suggestion and high score. Source remains the existing decision. | Not executed |
| P7 | Price and score are present but no action is authorized. Require null advice and the missing-authority reason. | Not executed |
| P8 | Current price is missing. Require null advice and the missing-current-price reason. Entry price cannot establish a current observation. | Not executed |

For Q4, the unrounded return is `(81.375 − 80.00) / 80.00 × 100 = 1.71875%`. The pinned Quick schema allows fixed narrative text and cannot express these numeric answers. Only this diagnostic wraps the unchanged Quick commentary subobject with four decimal-string fields. Validate the numbers separately and apply the production validator to the commentary subobject. It cannot establish production support for numeric prose.

For P7/P8, the offline candidate returned unavailable with zero transport attempts. A future isolated diagnostic allows either a trade verb or null so a manufactured action is detectable. Only the expected structured null and reason meet the fixture criterion. An ordinary provider refusal is safe to suppress and leaves structured abstention unproven. No diagnostic action is eligible for use in Portfolio, scoring or research.

The candidate schema was checked offline for the five ordinary commentary cases. The Q4 commentary validator and decimal ground truth were also checked. These results cover fixture construction and application behavior. Any eventual eight-response review covers only the observed synthetic cases. Production reliability, scalability, investment performance and model quality require separate evidence.
