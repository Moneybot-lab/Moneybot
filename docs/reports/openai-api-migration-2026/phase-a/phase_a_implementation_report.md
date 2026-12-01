# Phase A implementation and offline validation

| Status | Result |
| --- | --- |
| Implementation | IMPLEMENTED |
| Offline validation | FAIL |
| Migration readiness | ADDITIONAL_EVIDENCE_REQUIRED |

The candidate runs on `fix/openai-api-migration-phase-a` at `ad044a5f9367d05084f7e5cfc8e8f50fe746259a`. Audited main is `a4ea0941f78e57fe27e91e28327a9433eb6ef941`. The implementation proposal in audit PR #672 at `bf6002b7c1c15441bb42056d32a3c947569bd9d1` independently hashes to `0a6dde0fa17910739d1e9b55d5cf8428511b5c95940304a50949a73ca72aa901`. Its nine manifested artifacts match their original checksums. The manifest's own bytes are pinned by the audit commit. The audit PR remains open and separate.

| Finding | Disposition |
| --- | --- |
| A01 | Critical on both web services. Saved `gpt-5-mini` is owner-attested. Replacement defaults and invalid-configuration isolation are implemented. Production process binding and cutover are outstanding. |
| A02 | All three formerly incompatible requests now use low effort. Both approved profiles use strict Responses JSON with local validation. Budgets are 220/420 for Quick and 420/420 for Portfolio, including reasoning tokens. |
| A03 | Portfolio and Quick Ask derive their decision from eligible originating evidence and policy. Inference has commentary authority only. Unavailable prices or authority cannot fabricate HOLD, probability or confidence. |
| A04 | Closed commentary schema, local validation and action-bound rendering protect Quick Ask, Clearview, progressive Portfolio and the modal. Unknown or contradictory commentary is unavailable. |
| A05 | Contained at producers. Day 8 can use recommendation-derived features independently of forecast eligibility. Synthetic events confirm source and action preservation. Commentary-only updates emit no additional authoritative event. Research consumers remain byte-identical. |
| A06 | Per-workload profiles, bounded attempts and transfer time, rate/quota handling, appropriate terminal errors, local cooldown and finite diagnostics are implemented. Production spend and rate limits remain gates. |
| A07 | Quick cache keys include caller scope, entire supplied commentary context, model and effort. It stores only validated output with bounded TTL/capacity. Deployment restarts discard existing in-memory entries. Further caching changes are deferred. |

## Transport and API contracts

The application retains one raw HTTP integration with `POST /v1/responses`. It uses the existing pinned `curl_cffi` dependency for a total transfer deadline. Every retry uses the remaining budget and the original model. The default total is six seconds, including backoff. Connection establishment is capped at the smaller of two seconds and the remaining time. TLS certificates are verified, redirects are disabled and response size is capped at 128 KiB. The client requests identity encoding. Unexpected compressed output cannot become validated commentary. Aggregate diagnostics exclude prompts, raw response bodies, account identifiers and credentials.

The API can now return null advice, probability, confidence, score or current price when the corresponding evidence is absent. A nested Portfolio result includes explicit decision source and commentary status. Existing rule and quantitative decisions keep their source through provider failure. A base decision can be adjusted by the pre-existing suitability or consistency policy. Arbitrary generated prose was deliberately narrowed to reviewed, action-independent risks and checks. Standalone deterministic research and financial computations retain their existing contracts.

## Final verification

The final candidate passed **542 of 542** collected cases in **61.772 seconds**, with 0 failures, 0 errors and 0 skips across 23 modules. Pytest reported 1,248 warnings. The validation JSON contains the complete run history, earlier failed test IDs, pending checks, uncollected module/function inventory and reproduction commands. The saved 528-case run and earlier matched benchmarks are historical observations.

The native Unix-socket fixtures exercised a slow TLS handshake, slow body, truncation, certificate verification, proxy behavior, origin authorization, redirect refusal, size limits and resource cleanup. Linux seccomp blocked IPv4/IPv6 socket creation in Python and libc. Native libcurl failed its IPv4 and IPv6 loopback probes. Verified TLS and HTTP used local Unix sockets only. [Offline validation and transport evidence](phase_a_offline_validation_results.json)

| Portfolio lots | Baseline first snapshot p95, ms | Candidate first snapshot p95, ms | Candidate / baseline |
| ---: | ---: | ---: | ---: |
| 1 | 8.764 | 17.184 | 196.1% |
| 5 | 17.764 | 13.950 | 78.5% |
| 20 | 33.363 | 34.213 | 102.6% |
| 28 | 35.233 | 50.636 | 143.7% |

The 1- and 28-lot cohorts missed the latency gate. All first snapshots preceded the first provider attempt. A separate instrumented run found garbage collection in long samples on both revisions. The cause of the two original misses remains unresolved.

Each cohort ran 20 times per checkout. The proposal threshold is 110%. The four Portfolio cohorts produced 1,080 successful candidate explanations for 1,080 mocked attempts. The Quick/Clearview fan-outs produced 520 successes from 520 cold calls and 520 validated warm-cache hits. These are synthetic measurements. Live entitlement, quality, latency and billed consumption remain unknown. [Model profiles and mocked envelopes](phase_a_model_profiles.json)

All 616 original file hashes were independently checked against the audited Git tree. 596 remain identical and 20 have an approved implementation or test purpose. There are zero unauthorized changes. Phase A produced no real Alpha Atlas scores, recertification, historical data rewrites, production deployments or paid API calls. [Integrity verification](phase_a_alpha_atlas_integrity_verification.json) · [Exact changed paths](phase_a_change_manifest.json)

## Evidence and release

The application commit precedes the evidence-only commit. Resolve evidence commit IDs from the draft PR history, which avoids embedding a commit's own ID in its contents. The evidence manifest hashes the other ten artifacts. Review the [owner attestation](phase_a_owner_configuration_evidence.json), [authority and lineage](phase_a_authority_and_lineage_assessment.md), [cutover plan](phase_a_render_cutover_plan.md), [rollback](phase_a_rollback_verification.md) and [remaining gates](phase_a_remaining_gates.md).
