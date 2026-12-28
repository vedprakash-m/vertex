# Vertex — Technical Specification

**Version:** 1.0  
**Status:** Technical implementation contracts; deployment qualification and operational evidence are maintained separately in private records.
**Companion docs:** [vertex-prd.md](vertex-prd.md) (requirements), [vertex-ux-spec.md](vertex-ux-spec.md) (visual design), private operational planning (remaining work; the July backlog is archived at `.archive/specs/bklg.md`), `.archive/specs/transform.md` (V2 transformation history, archived)
**Scope split:** This document owns concrete schemas, module/file inventories, command signatures, and implementation contracts. Product intent and acceptance criteria remain in [vertex-prd.md](vertex-prd.md).  
**Current product scope:** any Microsoft TPM program within the declared supported archetypes/exclusions. Future expansion to broader TPM/EM audiences, global tenants, and non-ADO ecosystems is roadmap, not part of the current technical contract.

## Changelog

- Last updated: 2026-12-27 - Specify per-query failure isolation, contradiction refresh admission and fetch timing (§11.3), the ADO request usage record (§3.5) and the Teams assignee label (§8.1).
- Last updated: 2026-12-24 - Specify unfinished gather markers and draft guards (§11.3).
- Last updated: 2026-12-24 - Specify checked fact listing and draft citation review, with hash-bound published bytes and marker stripping (§11.0).
- Last updated: 2026-12-24 - Separate visible-narrative claim persistence from the original release-gate extraction (§9.6).
- Last updated: 2026-12-24 - Specify WorkIQ call shares, discovery admission and turn order, limit reasons and discard accounting (§13.1.1).
- Last updated: 2026-12-24 - Specify direct read-only WorkIQ mail and calendar fetch, paging validation and sensitivity discard (§13.1.1).
- Last updated: 2026-12-24 - Specify the unavailable vitality side step, failed-run step and category, and optional manifest hash fields (§11.3).
- Last updated: 2026-12-24 - Specify bounded WorkIQ structured-cursor traversal and rejection of oversized checkpointed pages (§13.1.1).
- Last updated: 2026-12-24 - Specify declared-window change figures, declared row order, stale-result warnings and local cancellation for declared Kusto evidence (§3.6).
- Last updated: 2026-12-24 - Batch gather fact writes atomically; parallel Kusto deadlines use worker start and finish (§3.6, §9.16).
- Last updated: 2026-12-24 - Specify action owner inference, migration log shapes and the incremental projection scale test (§11.5).
- Last updated: 2026-12-24 - Specify exchange receipt repair, missing-request drop, malformed-request status, the provisional since date and private-state path guards (§11.0).
- Last updated: 2026-12-24 - Specify the WorkIQ gather stage deadline, step receipts and counts, calendar time zones and identity, and single-argument query text (§13.1.1).
- Last updated: 2026-12-24 - Add next-step and milestone sentence fields to the view models (§2.11).
- Last updated: 2026-12-24 - Make prose carry-forward opt-in and `--reseed` a non-destructive preview.
- Last updated: 2026-12-23 - Document deterministic fault replay, rolling confirmed-cycle measurement, advisory orphan mapping, default-off AI model/shadow observation, ADO watermark/dependency hardening, bounded M365 identities, knowledge/feedback safeguards, read-only risk/lifecycle behavior, W4 health explanation and partial surface comparison, W5 offline outbox safeguards and opt-in Kusto evidence declarations.
- Last updated: 2026-12-23 - Specify the opt-in exchange receipt, guarded publication and offline refresh command seam.
- Last updated: 2026-12-23 - Bound checkpoint path listings and private archive parent validation to each applicable operation (§9.21).
- Last updated: 2026-12-23 - Document force-record limitations, unknown decision actors and explicit runtime migration rollback behavior (§9.16, §10.2, §11.1, §11.2).
- Last updated: 2026-12-23 - Add verified ZIP64 checkpoint publication and ordered archive restore alongside folder checkpoints (§9.21).
- Last updated: 2026-12-22 - Add ordered full-plus-incremental recovery checkpoints, hash-bound parent chains, SQLite online capture and replacement-root restore (§9.21).
- Last updated: 2026-12-22 - Specify the Article save/read/send contract, title-banner GUIDs, exact SharePoint rewrites, email-safe canvas checks and issue-send recording without an EML. Live qualification remains separate.
- Last updated: 2026-12-12 - Backfill the v35 refix newsletter command and read contracts: one derived lifecycle, hash-summary read plans, Owner-confirmed reply approvals, one release path, no automatic discard and no legacy migration. Cite ADR-0026; D1-D6 and Q live evidence remains `TODO-VERIFY`.
- Last updated: 2026-12-12 - Backfill v35 newsletter intent/observation receipts, pin epochs, containment, authoring preview, owner-email records, analytics and retention; cite ADR-0025 and retain a marked NE CLI follow-up.
- Last updated: 2026-12-10 - Backfill the editorial-newsletter kernel from ADR-0022 to ADR-0024: magazine models, stores, gates, SharePoint rendering, readback receipts, operator bundles, release archive, CLI routes and disjoint write ownership.
- Last updated: 2026-12-08 — Complete RELO-W1.2 context overflow and telemetry: preserve merged provenance on deduplicated spans, safely compress repeated required text, split overflowing batches by stable item ID, emit the `context_required_overflow` terminal reason when required evidence still cannot fit, and persist compiler measurements. Tier-decision sink failures now append durable degraded-health records, raise run alerts and disqualify surviving same-window efficiency ratios (§12.1b, §12.2a).
- Last updated: 2026-11-30 — Backfilled durable contracts from the retired RELO and launch specifications (ADR-0021): §1.5 planes; §2.12 run-evidence, verdict, actuation and governed-learning models; §3.4b, §5.4—§5.7 source truth; §4.7—§4.11, §6.8—§6.15 program truth, knowledge and feedback; §9.17.1 effectively-once actuation; §9.18—§9.21; §10.8 program-home ownership; §11.7 scheduled runtime; §12.1c structured feature runner; §15.4; §16.6 measurement; §17.4 deletion ratchets. Unimplemented items are tagged with their open ledger card.
- Last updated: 2026-11-29 — §10: repository-backed homes for operating programs (owner decision) and the canonical fact-database root contract after removing 27 bare `programs_root.parent` fact `db_root` call sites; §3.4a: saved-query `WorkItemLinks` scope qualification and the versioned relation inventory (backfilled from the archived operational-compatibility spec).
- Last updated: 2026-11-21 — Persist fallback-chain feature/run/deployment scope with conservative cost holds and expose a read-only cross-restart recovery snapshot. Released-result caches now retain durable cache-key, feature and principal revocations, refuse post-verification row replacement, and preserve existing explicit one-row eviction semantics (§12.1a, §12.5).
- Last updated: 2026-11-21 — RELO-W2/W3 hardens provider/subresource checkpoints, hydrated-evidence anti-entropy, exact capture authority, incremental projection parity, shared completeness, WorkIQ unknown-time/continuation diagnostics, Kusto typed results, SharePoint restart/ACL/deletion containment, and scheduled gather authorization. Live qualification remains separate.

- Last updated: 2026-11-21 — Close the locally implementable RELO W2/W3 evidence path: durable ADO evidence/checkpoint recovery and anti-entropy, shared truth-labelled completeness, snapshot-bound selector and projection invalidation, bounded WorkIQ continuation/nullable chronology, typed Kusto admission with fail-closed cooperative cancellation, SharePoint restart/ACL/deletion provenance, and fail-closed offline/scheduled readiness. Live provider, owner and scheduled-principal qualification remain separate (§1.4, §3.6, §11.3, §13.1.1, §13.6).
- Last updated: 2026-11-21 - RELO-W4 production convergence: confirmed verdict authority and consumer parity; inactive risk merge/archive lineage; deterministic sprint planning from attributable story points/capacity/history; one action-marker parser with grounded residuals; enforced audience communication policy; shared claim grounding and hard release gate; domain lifecycle and bitemporal relevance; eight-class maintained-context review plus verified reply closure binding; and local authority/fingerprint exception and vertical-evaluation protocols. Operator, blind, live and human qualification remain external (§9.16, §11.3, §16.5).
- Last updated: 2026-11-21 — RELO-W5 local governed-actuation completion: atomic semantic/marker reservations; exact authorized payload/principal/evidence admission; confirmed marker reconciliation requiring `AuthorizedEffect`/provider evidence; durable state receipts and `succeeded`/`audited` restart; an 11-scenario deterministic record/replay matrix; semantic retry dedupe; and named compensation operations. The live dispatcher remains create-task-only, with Teams/email and other ADO mutations fail-closed pending provider qualification (§11.3, §13.4).
- Last updated: 2026-11-21 — Add RELO-W6 typed evidence enrollment in `src/core/relo_w6.py`: strict W6.1-W6.12 templates/validators, kappa and matched-cycle edges, separated routing/cache economics, blind-UAT identity checklists, dependency-gated retirement/canonical mapping, maturity/feedback/continuity evidence, frozen-profile scale/restore admission, learning dispositions and terminal-state predicates. Add checksum-bound maturity transition evidence, a read-only tier-shadow reducer, and live UAT manifest preparation. Mechanically complete packets require owner review and never qualify production (§17.2, RELO-W6).
- Last updated: 2026-11-19 — Complete knowledge candidate classes, review-gated lifecycle, renewal, digest binding and verified resolution history in the existing candidate store (§9.17).
- Last updated: 2026-11-19 — Retire the callerless RELO-W4.4 sprint planner and the W4.9/W4.10 generic lifecycle/relevance helpers. Attribution remains owned by registered ledger outcome schemas, bitemporal validity/expiry remains owned by `ProgramReality.knowledge_context()`, and sprint telemetry remains observation-only; no cross-domain owner policy or planning caller is inferred (§11.3).
- Last updated: 2026-11-19 — Bound REV WorkIQ acquisition to explicit date windows and retain validator rejection counts through typed `Incomplete` outcomes. REV fixture-backed SharePoint admission now shares the existing enumerator/hydrator ports; qualified WorkIQ and SharePoint candidates carry typed source refs. Evidence already admitted for hydration remains vaulted but cannot promote without a qualified source time. Nullable `Enrichment` source times no longer fall back to retrieval clocks in affected consumers, and REV cycle checkpoints retain completeness stop reasons and counts (§13.6). Live/provider qualification remains separate.
- Last updated: 2026-11-18 — Traced fallback chains require a known `ai_feature` and explicit per-deployment prices, and reserve the complete retry/fallback worst case against both run and feature ceilings before dispatch; missing bounds refuse, uncertain attempts remain held, and only the undrawn remainder is released (§12.5).
- Last updated: 2026-11-18 — Released-runner cache reuse now includes `selection_identity_v1`, requires a structurally verified selection and paired release callbacks, and applies the existing seven-day AI-result TTL. Unverified, expired, malformed-time or future-dated rows are evicted or bypassed; an unbound runner cache recomputes instead of claiming a release (§9.17.1, §12.1a).
- Last updated: 2026-11-17 — Disclose the current-segment-only action journal limitation in cockpit exceptions (§16.5).
- Last updated: 2026-11-16 — Skip unrelated root startup effects for the read-only cockpit exception queue (§16.5).
- Last updated: 2026-11-14 — Refuse invalid active reservation amounts during amount-only tracked-match settlement; ownership, reconciliation and scan performance remain unqualified (§12.5).
- Last updated: 2026-11-14 — Refuse ambiguous or changed amount-only cost-reservation matches before settlement; ownership and reconciliation remain unqualified (§12.5).
- Last updated: 2026-11-14 — Reuse the Agg canvas across declarative chart layout and saving (§8.3).
- Last updated: 2026-11-14 — Omit caught rendering exception text from built-in chart warnings while retaining table fallback and required-chart gates (§8.3).
- Last updated: 2026-11-14 — Refuse non-finite chart-cache rows on write and load; existing report success and stale eviction behavior remain unchanged (§8.3).
- Last updated: 2026-11-14 — Allow covered test collection more time and reject partial counts from unsuccessful pytest runs (§17.2).
- Last updated: 2026-11-13 — Plot usable Decimal chart values at float precision and refuse lossy Decimal chart-cache writes; exact Decimal caching remains open (§8.3).
- Last updated: 2026-11-13 — Contain concurrent context-gap duplicates, selected failed-gather retries, stale unhashed proposals and draft program-context drift; full replay and capture qualification remain open (§9.16, §11.3, §13.1.1).
- Last updated: 2026-11-12 — Honor explicitly supplied compiler token estimators and injection detectors without truth-testing them; compiler qualification remains open (§12.1b).
- Last updated: 2026-11-12 — Keep query IDs and caught exception text out of the KPI gather warning; empty KPI and Kusto-recorder errors retain failed query-state classification (§11.3).
- Last updated: 2026-11-12 — Reject non-finite extracted confidence before clamping; caller-specific failure behavior and historical evidence remain unchanged (§13.1.1).
- Last updated: 2026-11-12 — Separate ambiguous REV/AI file-cache keys while preserving verified ordinary legacy hits; authorization and W1.5 qualification remain open (§12.2a).
- Last updated: 2026-11-12 — Reject uncomputable or non-finite optional-evidence salience scores; weight policy and compiler qualification remain open (§12.1b).
- Last updated: 2026-11-12 — Check compiled prompt/hash agreement before released-cache lookup or dispatch; authentication and cache qualification remain open (§12.1a).
- Last updated: 2026-11-12 — Reject invalid consumed compiler salience inputs and rank from validated optional-span snapshots; W1.2 remains partial (§12.1b).
- Last updated: 2026-11-12 — Refresh stored cache identity metadata with the payload on successful existing-key writes; authorization and W1.5 qualification remain open (§12.1a).
- Last updated: 2026-11-12 — Contain excessive JSON nesting at gather pointer, committed-candidate and pinned-manifest verification boundaries; retry and qualification remain open (§11.3).
- Last updated: 2026-11-12 — Report filesystem failures during invalid-origin and malformed-JSON cache eviction as content-free state errors; W1.5 remains partial (§12.1a).
- Last updated: 2026-11-12 — Preserve gather-run IDs for newly persisted fact-snapshot revisions; no-op lineage and replay remain open (§9.16).
- Last updated: 2026-11-12 — Insert manifest-backed SQLite signal batches atomically; later gather failures and safe replay remain open (§11.3).
- Last updated: 2026-11-12 — Refuse manifest-backed SQLite signal-ID collisions rather than replacing existing rows; partial writes and safe replay remain open (§5.2, §11.3).
- Last updated: 2026-11-12 — Acquire the gather lease before recovery and attempt cleanup across post-acquisition exits; atomic fencing and safe replay remain open (§11.3).
- Last updated: 2026-11-12 — Add opt-in SQLite committed-signal read parity; consumer enforcement and safe replay remain open (§11.3).
- Last updated: 2026-11-12 — Normalize manifest-backed signals before deduplication and canonical ID assignment; committed-aware retry and fact lineage remain open (§5.2).
- Last updated: 2026-11-12 — Defer successful ADO UIL verification in manifest-backed gather until promotion returns; replay and atomic checkpointing remain open (§11.3).
- Last updated: 2026-11-12 — Scope gather's provider-instance registry access and channel-state reporting to the configured instance or default; retry durability and historical repair remain open (§9.12).
- Last updated: 2026-11-12 — Reject malformed ADO revision-page evidence before reporting pagination completeness; independent source qualification remains open (§3).
- Last updated: 2026-11-12 — Follow ADO comment body or header continuation tokens and reject malformed page evidence; independent source and effect qualification remain open (§3, §13.2).
- Last updated: 2026-11-12 — Withhold an ADO revision or comment history with an invalid timestamp while preserving independently complete data; independent checkpoints and source qualification remain open (§3).
- Last updated: 2026-11-12 — Conditionally evict the observed released-cache row on an explicit semantic rejection; the current invocation remains blocked and W1.5 remains partial (§12.1a).
- Last updated: 2026-11-12 — Revalidate decoded released-cache payloads before runner writes and replay; the original retained-row behavior is superseded by the conditional eviction above (§12.1a).
- Last updated: 2026-11-12 — Refuse literal `None` in direct shared-cache writes before serialization, release recording or storage; non-`None` values that decode to `None` and cache qualification remain open (§12.1a).
- Last updated: 2026-11-12 — Bind CLI tier-decision sinks to an admitted invocation scope and withhold scoped startup effects when that scope cannot be safely established (§12.2a, §13.1).
- Last updated: 2026-11-11 — Keep router cache-hit counts diagnostic and return unavailable frontier-call counts without qualified evidence (§12.2a).
- Last updated: 2026-11-11 — Keep fresh cockpit frontier avoidance unavailable without qualified eligibility, call and window evidence; label the active-file cache ratio as unqualified (§12.2a).
- Last updated: 2026-11-11 — Refuse corrupt or unchecked tier-decision reads without repair and make affected cockpit ratios unavailable; durable measurement completeness remains unqualified (§12.2a).
- Last updated: 2026-11-11 — Count ordinary tier-decision sink failures at router and runner delivery boundaries; direct sink calls can raise and measurement completeness remains unqualified (§12.1a, §12.2a).
- Last updated: 2026-11-11 — Extend fresh outcome-type containment to uncached runner paths and native-batch items; operational qualification remains open (§12.1a).
- Last updated: 2026-11-11 — Initially refuse wrong-type fresh values before runner-owned cache writes; the later extension is described below (§12.1a).
- Last updated: 2026-11-11 — Refuse wrong-type decoded values on runner cache reads and writes; this does not establish the original fresh value's type or qualify the cache (§12.1a).
- Last updated: 2026-11-11 — Reject invalid compiler screening verdicts before compiler-owned work; upstream verdict authentication and qualification remain open (§12.1b).
- Last updated: 2026-11-11 — Reject malformed WIQL response evidence and contain capped link results; query rewriting and provider qualification remain open (§3).
- Last updated: 2026-11-11 — Persist typed ADO history-authentication failures for first-error diagnosis; historical and other failure classifications remain open (§3).
- Last updated: 2026-11-11 — Treat a stored cache feature mismatch as an identity miss before decoding; the later existing-key write correction is described above (§12.1a).
- Last updated: 2026-11-11 — Share wrapper-local feature accounting when the built-in AI client is explicitly supplied as well as selected by default; durable shared budgets remain open (§12.2).
- Last updated: 2026-11-11 — Bind the default compiler estimator to its selected tokenizer backend and partition new identities accordingly; historical manifests and broader qualification remain open (§12.1b).
- Last updated: 2026-11-11 — Validate and snapshot compiler source quotas before screening; omitted quotas and broader compiler qualification remain open (§12.1b).
- Last updated: 2026-11-11 — Refuse damaged or foreign-program active blind-comparison journals without repair and report fixed pilot-summary errors; historical completeness remains unqualified (§12.1a).
- Last updated: 2026-11-11 — Refuse runner-owned cache writes whose configured decoder returns the miss sentinel; direct writes, authorization and qualification remain open (§12.1a).
- Last updated: 2026-11-11 — Refuse invalid bounded call-ceiling limits and retained counts, and prevent integer-storage overflow; scope compatibility and qualification remain open (§12.1a).
- Last updated: 2026-11-11 — Bound expected failures in the default compiler-tokenizer path while retaining specified absence and unknown-model fallbacks; provenance and qualification remain open (§12.1b).
- Last updated: 2026-11-11 — Bind the test-only dependency runner's sanitized cache payload and supplied cache identity to its originating release; generic enforcement and authorization remain open (§9.17.1, §12.1a).
- Last updated: 2026-11-11 — Refuse a decoded `None` in either shared runner cache instead of treating a present entry as a miss; generic release binding and authorization remain open (§12.1a).
- Last updated: 2026-11-11 — Use the stricter configured or retained run ceiling for guarded admission and actual-spend overrun reporting; cross-client budget propagation remains open (§12.2, §12.5).
- Last updated: 2026-11-11 — Release the exact reservation after selected postcommit projection-refresh failures at the proven pre-dispatch boundary; cleanup outcomes and reconciliation remain unqualified (§12.2, §12.5).
- Last updated: 2026-11-11 — Keep untrusted references, schema paths and exception text out of selected dependency-refusal audit reasons; historical and other diagnostics remain open (§9.17.1).
- Last updated: 2026-11-11 — Record only reached lifecycle stages for the test-only dependency runner and propagate lifecycle-audit write failures; broad cache and audit qualification remain open (§9.17.1).
- Last updated: 2026-11-11 — Partition the legacy dependency-proposal cache by its configured fallback deployment chain; actual provider identity and broader cache qualification remain open (§12.1a).
- Last updated: 2026-11-11 — Refuse a resolved provider-tokenizer encoding failure instead of silently substituting a heuristic; default-estimator fallback and broader qualification remain open (§12.1a).
- Last updated: 2026-11-11 — Partition default-estimator model identity and compiler manifest keys; durable fallback provenance and complete released-cache identity remain open (§12.1a).
- Last updated: 2026-11-11 — Verify released-cache payload/hash consistency before deserialization; generic release-audit and authorization checks remain open (§12.1a).
- Last updated: 2026-11-11 — Recheck the compatibility `CostGuard.record()` ceiling in the spend-write transaction; standalone WorkIQ admission remains separate and non-atomic (§12.2).
- Last updated: 2026-11-11 — Bind returned cost-reservation handles to the resolved ledger path for settlement and proven non-dispatch release; ledger replacement and reconciliation remain unqualified (§12.2).
- Last updated: 2026-11-11 — Release the returned cost reservation at selected proven local non-dispatch boundaries, preserving uncertain attempts and recording a transactional release marker (§12.2).
- Last updated: 2026-11-11 — Bound selected AI cost/preflight failures at deployment, runner, report, synthesis and proposal callers; report-wide stopping and budget-gate policy remain separate decisions (§12.1a, §12.2).
- Last updated: 2026-11-11 — Guarded router retries obtain individual reservations and rate admission; uncertain attempts retain their estimates and emit best-effort, per-attempt diagnostics (§12.2).
- Last updated: 2026-11-11 — Existing opt-in AI traces carry the returned cost-reservation ID when available; the ID is ledger-scoped and does not establish billing or reconciliation (§12.2).
- Last updated: 2026-11-10 — Retained cost runs are ordered by normalized UTC instant, with unrepresentable UTC timestamps reported as invalid state (§12.5).
- Last updated: 2026-11-10 — Invalid retained cost timestamps no longer appear in their state errors, and AI-client reservation/settlement wrappers suppress original exception chains in ordinary tracebacks (§12.2).
- Last updated: 2026-11-10 — Cost reservations preflight the existing compatibility projection before inserting a new reservation; later refresh and crash failures still require reconciliation (§12.5).
- Last updated: 2026-11-10 — Per-thread enrichment reports and counts only WorkIQ-admitted evidence, including safe duplicates; rejected-only extractions preserve lane state and previews apply the same admission without stage-owned writes (§13.1.1).
- Last updated: 2026-11-10 — The affected WorkIQ extraction diagnostics omit exception and cluster-key text; invalid textual confidence retains its exception type with a fixed message and suppressed standard traceback context (§13.1.1).
- Last updated: 2026-11-10 — The opt-in 50-item gather baseline is a required serial CI step using runner temporary storage (§17.2). Its 30-second assertion is unchanged; broader performance qualification remains separate.
- Last updated: 2026-11-08 — RELO-W4.12c refuses to open WAL-mode actuation journals or any journal with SQLite sidecars under the strict no-write policy; their reliability counts remain null with a warning. Rollback-journal reads retain exact selected-domain counts.
- Last updated: 2026-11-08 — RELO-W3.3i separates native message IDs from supported thread fallbacks and keeps no-native WorkIQ previews out of gather signals, prefetch persistence, provenance, action/evidence extraction, AI feedback context, and source-family corroboration. Legacy provisional cache/read paths are rejected without rewriting retained state.
- Last updated: 2026-11-04 — Full shim loading now distinguishes absent optional milestone input from malformed/unavailable input without losing unrelated facts; assessment freshness and output expose safe degradation. Incremental ledger projections now route every supported entity family into affected-row folding, compare full canonical output with rebuilds, and advance projector versions to rebuild stale caches.
- Last updated: 2026-07-08 — Incorporated `specs/fix-data-flow.md` (v1.0→v1.13, archived to `.archive/specs/fix-data-flow.md`) into §13.6. Added §13.6.8 documenting the newsletter read-path closure across all 13 tracks (A–M): the bridge-default-on flip with a durable failure backlog and doctor warning (Track A, ADR-0011); `risk_stage.py`/dependency SoR migration onto `ProgramReality` plus the first-ever trust-badge Jinja markup (Track B); the extracted `sor_gated_family_load()` helper and its migration-protocol doc (Track B.5); the assumption migration, and the direct finding that action/decision/commitment have no current main-newsletter read path while workstream's content is narrative-driven (Track C); the incremental-projection write hook under WAL-mode concurrency (Track D, ADR-0010); render-pipeline call-site consolidation across 7 sites (Track E); regression tests for the six first-contact bugs (Track F); the structured `<!-- spec-posture -->` block and `scripts/verify_spec_citations.py` (Track G); `--pipeline-v2` removal (Track H); the AI-narrative `FactAssessment` audit and its token-budgeted implementation via `src/commands/reality_context.py` (Track J, PR-11a/PR-11b — both closed, ahead of the spec's own "next priority after Track C" schedule); the substrate health monitor and multi-database cleanup runbook (Track K); the fact-deserialization safety-net doctor check (Track L); and confirmation that the bridge privacy gate is already family-agnostic (Track M). Full suite: 6922 passed, 901 skipped, 0 failed.
- Last updated: 2026-07-07 — Clarified that corpus certification, extractor promotion, source provisioning, and authority-ladder evidence are separate deployment gates (§13.6.5).
- Last updated: 2026-07-07 — Added §13.6.7's activation acceptance contract, bridge and citation hardening, `is_clean_cycle()`, cycle classes, composite privacy checks, entity-resolution wiring, cross-source conflict detection, and `scripts/verify_activation.py`. Operational activation results are not part of this public specification.
- Last updated: 2026-06-29 — Added the ProgramReality read-path overlays (§13.6 REV-23) and extractor quality-floor tooling (§13.6 REV-24), including the status-table "Done" guard and faithful event types. Corpus certification, extractor promotion, and source provisioning remain independently evaluated deployment gates.

- Last updated: 2026-06-27 — Consolidated the family flip gate, NCFL apply engine, entity resolution, synthetic authority checks, load/soak tooling, and deliverable/incident Phase 2 scaffolding without v1 authority. `src/core/consolidated_gate_approval.py` / `scripts/audit_consolidated_decision_gates.py --require-accepted` check the applicable private approval record; this specification does not assert deployment approval. NCFL apply uses canonical `save_*` functions, and Teams availability reflects the applicable source policy.

- Last updated: 2026-06-25 — REV Waves 1–7 coding complete. §13.6 updated: (W1) normalizer data-loss fix (`min_chunk_len` boundary guard, `next.start ≤ prev.end` invariant); (W2) acceptance via review-state transition + shadow isolation (all 8 projectors filter `review_state==ACCEPTED`, 11 contract tests) + `domain_event_id`/`candidate_id` lineage fields on `ProgramFactInput`/`ProgramFactRevision` + idempotent `append_fact` via `domain_event_id` unique index + `event_type_registry.py` unified registry (`LedgerEventSpec`, `EventDisposition`, 16 entries) + selective family replay `--family` on `vertex ledger replay` + `GapMatchCriteria` / `check_contradiction` / `is_stale` / `evaluate_stale_gaps` in `gap_lifecycle.py`; (W3) `RealityCompletenessVector` 3-area dataclass in `src/core/reality_completeness.py` + `RevHealthReport.completeness_vector` wired into `vertex doctor --rev-health`; (W5-3) `PseudonymTable` + `build_pseudonym_table_from_display_names` + `pseudonymize_text` in `privacy.py`; `normalize(known_display_names=...)` and `NormalizationResult.pseudonym_table: dict[str, str] | None` in `normalizer.py`; `_extract_display_names(msg)` + `email.utils.getaddresses` wiring in `eml_hydrator.py`; (W6-1) ICS + local-file enumerators wired into `vertex rev run` via `--ics-inbox`; (W7-1) `src/core/ledger/candidate_sqlite_store.py` WAL-mode SQLite — `candidate_id` is the PRIMARY KEY (unique); `dedupe_key` has a non-unique index (dedupe enforced upstream, not at DB level); `candidate_decisions` is append-only (full history, no UPSERT); auto-migration from JSONL+rotated files; JSONL retained as audit-only; (W7-2) `_incremental_fold` in `program_views.py` — delete affected entity rows, re-fold with all visible events, full-rebuild triggers (delta>50, correction event, `program.*`/`schedule.*`/`workstream.*` prefix). 1455 contract tests. Working spec archived to `.archive/specs/still-gaps.md`.

- Last updated: 2026-06-24 — Incorporated `specs/program-context-intelligence.md` (REV v1.6, archived to `.archive/specs/`) into the canonical M365 integration contract. §13.6 REV — Program-Context Intelligence Pipeline added: full module inventory for `src/core/rev/` (14 modules), `src/ai/rev/` (3 modules), `src/m365/rev/` (8 modules), and `src/core/ledger/` additions (`rev_evidence.py`, `verification_assertions.py`, `gap_lifecycle.py`); Zone A port contracts (`CandidateEnumerator`, `ContentHydrator`, `ChangeFeed`, `EvidenceVerifier`); multi-budget governor schema; durable run-state machine; `VerificationAssertion` ledger; evidence metadata schema; capability profile config; implementation status (REV-00..16) with operator-gated items documented.

- Last updated: 2026-06-22 — Incorporated `specs/move-output-newsletter.md` (archived to `.archive/specs/`) into the canonical workspace layout contract. §10.2: `_resolve_output_dir(program_dir, edition_id)` is the single edition-output path resolver — hard-fails on split-brain (both `output/` and `publications/` exist simultaneously), falls back to legacy `output/` during the transition window while the canonical `publications/` directory is absent on disk. `get_program_output_root(program_id)` added for root-scoped callers (no edition suffix). `ResolvedEditionPaths.publications_dir` replaces `output_dir` as the canonical field; `output_dir` is a deprecated property alias (removed in Phase 5). `VertexMigrationError` added to `src/core/exceptions.py`. New storage doctor check PO-01 (`src/commands/doctor_checks/storage_checks.py`): 6-state workspace layout check (OK, WARN-mismatch, ERROR-split-brain, ERROR-unknown-label, INFO-partial, INFO-fresh). Migration runbook: `python scripts/migrate_edition_output.py --all --verify` (dry-run + SHA-256 manifest + per-program markers; rollback via `--rollback`); Phase 5 cleanup (remove legacy fallback + deprecated alias) triggers when PO-01 is clean for 2 consecutive `vertex doctor` runs.

- Last updated: 2026-06-22 — Incorporated `specs/nudge-gaps.md` into the canonical nudge contract and archived the working spec. The binding nudge surface now includes schema 2.1 `full_hygiene` ownership, ProgramReality-backed deadline/action-due resolution, audience-policy enforcement at draft-generation time, lifecycle-v2 cooldown anchored to `--mark-sent` / `--sent-at`, state schema 1.2, publication-index schema 1.1 with content hash + audience manifest, and `event.nudge.*` fact writes via `append_nudge_event()`.

- Last updated: 2026-06-21 — Consolidated the WorkIQ retrieval qualification and FQ-01 implementation into §13.1. The canonical contract now covers typed program/lane policy, deterministic structured prompts, uncached union repetitions, strict bounded validation, semantic identity fallback, privacy-safe capture, rollback, and release gates. The working specification was archived locally under `.archive/specs/fix-workiq.md`.

- Last updated: 2026-06-22 — Incorporated `specs/move-nudge.md` (v1.4, archived to `.archive/specs/`) into the canonical nudge contract. §2.8/§2.8b/§10.5/§10.6: nudge workspace relocated from `programs/<id>/output/<id>_nudge/` to `programs/<id>/nudge/`; generated EMLs go to `nudge/drafts/{run_id}.eml`; `nudge_state.json` / `nudge_audit.jsonl` / `title_cache.json` at `nudge/` root; `published_eml/` sub-directory stores human-attested sent EMLs with `index.json` manifest (schema 1.0). `NudgePaths` + `get_nudge_paths()` in `src/core/edition_resolver.py` is the single path construction point. New CLI flags: `--mark-sent <draft-ref>` copies a draft to `published_eml/`, `--list-drafts` lists available drafts; `--dry-run` is mutually exclusive with both. NQ-10 doctor check warns when legacy `output/<id>_nudge/` paths still exist. Path helper `get_legacy_nudge_output()` provides a single transition-window fallback source (Phase 4 removes both). Draft pruning: 20 most-recent files retained per `NUDGE_DRAFT_RETAIN`.

- Last updated: 2026-06-21 — Incorporated `specs/fix-nudge.md` (v2.3, archived to `.archive/specs/`) into the canonical nudge contract. §2.8/§2.8b: replaced the stale hardcoded three-section A/B/C (EXAMPLE TAG1 / POST RAMP) description with the data-driven N-section engine (`NudgeConfig`/`NudgeSectionSpec`/`NudgeSectionCriteria` in `src/core/nudge_models.py`; loader in `src/core/nudge_config.py`; query layer in `src/core/nudge_query.py`; state in `src/core/nudge_state_store.py`). Documented tri-state `bool|None` comment signals (`None` = not evaluated, never a failure), `X-Unsent: 1` draft (never sent), per-item cooldown from `hygiene.cooldown_days` (minimum across sections), `nudge_audit.jsonl` append-only audit, state schema 1.1, exit codes 0/2/3, `vertex doctor --nudge` (NQ-1..NQ-9), and `vertex fleet` nudge summary. §14.4: nudge artifacts relocated to `src/core/nudge_models.py`. Legacy `--stale-a/b/c` flags remain as hidden deprecated options (`--stale-override` is canonical).
- Last updated: 2026-06-19 — Consolidated the WorkIQ/M365 newsletter-enrichment spec into the core technical contract. `report_ai.py` / `blurb_generator.py` now document the complete approved-evidence bundle used at synthesis time: review-gated `WorkstreamEvidence`, ADO comments, Kusto metrics, IcM, lookback intelligence, freshness-by-source, ADO telemetry summaries, reference-doc updates, and approved prior-issue feedback thread context. `vertex enrich` remains the Zone C WorkIQ ingress, with provenance/quality recording and approval-gated evidence admission enforced before AI synthesis. The working spec `specs/newsletter-workiq.md` is archived locally under `.archive/specs/`.

- Last updated: 2026-06-19 — Evidence extraction pipeline (ME-01 through ME-05, commit 3a853bb + program_id bug fix): `WorkIQ` provenance recording wired into `gather.py` (ME-01); `gather_pipeline/evidence_extraction_stage.py` created (ME-02) with `run_evidence_extraction_stage()` + `persist_evidence()`; `enrich.py` registered as `vertex enrich` command (ME-03); `edit_learner.py` extended with `append_evidence_correction()`/`load_evidence_corrections()` (ME-04); `evidence_quality.py` created in Zone A Stores with `record_evidence_quality()`/`load_evidence_quality()` (ME-05). Doctor checks updated: `check_eta_slippage` and `check_false_done_lanes` accept `evidence_override` param; `check_evidence_quality_drift` added. `context_checks.py` now loads evidence store and passes it to checks. 32 new tests (5 files). §1.2: `evidence_quality.py` added to Zone A Stores; `enrich.py` + `gather_pipeline/evidence_extraction_stage.py` added to Orchestrator commands. §1.4 Data Flow updated. §11.3 Gather step 10 added. §11.5 `enrich` command row added.

 §1.2: evidence pipeline modules added to Zone A (`evidence_models.py`, `evidence_provenance.py`), Zone B (`content_extractor.py`, `decision_brief_advisor.py`, `tiered_router.py`, `setup_assistant.py`, and 9 other missing Zone B modules), Zone C (`local_kb_reader.py` + 13 other missing Zone C modules). §10.1: `EDITIONS_ROOT` marked as legacy fallback constant. §10.2: edition resolver updated to describe programs-tree glob lookup (`programs/*/editions/<id>.yaml`) with backwards-compat root-level fallback. BL-09/10/11 doctor checks for empty workstream registry and missing `name` fields implemented in `src/commands/doctor_checks/context_checks.py`. Companion docs updated to remove stale `gaps.md` and `backlog.md` references (both archived).

- Last updated: 2026-07-13 — ADF-W5.3 (specs/arch-data-fix.md, local-only): evaluated `local_tier.py`'s Tier-1 economy-lane gate (§8.8.2 of that spec: requires a signed model artifact, model card, holdout evaluation, Wilson lower-bound ≥0.95, abstention, and a kill switch before any feature may route through it). Zero production callers existed (`LocalTierMatcher` was never wired into any feature's `local_fn`) and none of the gate's evidence requirements were ever produced — the spec's own explicit fallback ("If no feature clears the gate, delete `local_tier.py` and remove economy-lane claims") applied cleanly, confirmed by the user (2026-07-13) after the auto-mode safety classifier correctly blocked an initial autonomous attempt. Deleted `src/ai/local_tier.py`; removed it from the Zone B module list below. The generic `local_fn` extensibility seam in `tiered_router.py::route_through_tiers` is unaffected and remains available to a future Tier-1 implementation that does clear the gate.

- Last updated: 2026-06-16 — Documented confirm and gather behavior: §11.2 Confirm: `--force`/`--ack-forecast` flag descriptions added (force overrides all forceable QGs; ack-forecast pre-acknowledges ETA warnings for non-interactive confirm); §11.3 Gather step 7: FR-SG-38 population auto-approval added (`compute_auto_approval_policies`, `min_sample=10`, `ceiling_rate=0.8`, `floor_rate=0.2` in `persistence_stage.py`); §11.5 `hints` row: path fix noted (commit 9adee32 — `bundle.program.id` not `edition_name` for proposal store path).

- Last updated: 2026-06-12 (rev 2) — Incorporated full data-model spec (archived to `.archive/specs/data-model.md`). §1.2: Added `entity_ns.py`, `redaction.py`, projection engine (`src/core/projections/`), protection tiers (`src/core/protection/`), and knowledge plane (`src/core/knowledge/`) rows. §9.17: Extended with entity namespace bridge, compliance redaction, protection/projection/knowledge modules, Zone B AI extractors, Zone C M365 connectors, QG-DM enforcement summary, and INV-DM invariant references. `docs/ledger-backfill-runbook.md` added as the operator runbook.

- Last updated: 2026-11-29 — Confirm-generated `workstream.association` facts retain the draft's exact verified committed `gather_run_id`. An equivalent existing unstamped revision can be superseded only by a verified committed run; an unverified lineage refuses before the JSONL or fact-store append.

- Last updated: 2026-06-12 — Added the shipped Program Event Ledger inventory to §1.2 and a new §9.17 Program Event Ledger section covering the append-only event log, SQLite event index, candidate queue, projection store, evidence vault, and verify-status sidecar under `programs/<id>/ledger/`. This closes the long-standing tech-spec drift where the repo had landed `src/core/ledger/` and `vertex ledger` operator surfaces but `vertex-tech-spec.md` still stopped at §9.16 Program Fact Store.

- Last updated: 2026-06-10 — Spec consolidation: re-debt.md and remains.md archived to `.archive/specs/`; operational readiness backlog consolidated into `.archive/specs/bklg.md` (local-only); `specs/` folder now contains only canonical committed specs. All former `remains.md` forward-references now point to archived material. §9.17 implementation status updated: all re-debt Phases 0–8 code-complete including Phase 5 (CP-3 PASSED 2026-06-10) and Phase 7 (CP-7 reviewed 2026-06-10; actuation policy all-false by default); claim_actuation.py (WI-7.1b) and projection migration to ProgramReality.load() (WI-1.2) committed.

- Last updated: 2026-06-15 — WI-8.1 update: §1.1 Zone A count 228→241 (13 new reality substrate modules); Zone B count 28→30 (tiered_router + local_tier); §1.2 new "Reality substrate" category (program_reality.py, truth_levels.py, truth_model.py, entity_registry.py, signal_normalizer.py, entity_alias_emitter.py, fact_schema_registry.py, commitment_store.py, source_trust.py, fact_sor_state.py, privacy_filter.py, signal_promotion.py, null_projection.py); reality-substrate contract coverage added for the ProgramReality facade, 5 truth levels, source authority family map, entity registry, trust ledger, actuation model, and external consumer surface. **Implementation status: Phases 0–4, 6–7.3/7.4 complete; Phase 5 pending CP-3; Phase 7.1/7.2 pending CP-7 + A-14.**
- Last updated: 2026-06-09 — Phase 4/5/6 debt-remediation wave closed (debt.md rev 277–351): persisted-state grounding hardened across all 28 file-backed stores; JSONL append-only rotation live for all 7 high-risk writers (`rotate_jsonl_if_oversize` with 10 MB per-stem cap); AI safety pipeline enforcement is now mandatory — `process_generated_text` is the required wrapper on every `src/ai/` generation path (contract test prevents inline re-implementation); `frontier_eligible` in `ai_policy.yaml` is a real operator kill switch enforced in `deployment_fallback.py::resolve_ai_deployments_for_feature` before any client is constructed; `AI_PROPOSAL_TTL_DAYS = 14` constant in `ai_proposal_store.py` governs proposal GC. New CLI commands: `vertex doctor --source-waivers` (schema validation + expiry), `vertex rollback --drill/--archetype/--notes` (sandbox simulation + `s7a_rollback_drill` proof), `vertex facts dual-read-log/pin-snapshot/detect-drift`. New Zone A items: `ProgramEvent` dataclass (`fact_type`, `natural_key`, `metadata`) + `append_program_event` helper as the canonical seam for event-style facts; `event.issue.skip` first migration; `workstream.association` and `baseline.trust_event` fact types dual-write to the Fact Store; `ProviderRegistry` extended with `register_connector`/`resolve_connector`/`connector_types()` (D-23 registry unification); `SourceWaiverSchema`/`SourceWaiverFieldSpec` dataclasses + `validate_waiver_against_schema` in `source_waiver_store.py`. `_impl` DI-adapter pattern documented; `use_trace_context` migration complete for all 7 AI client construction sites. Working docs archived to `.archive/specs/`; remaining work is recorded in `.archive/specs/bklg.md`.

- Last updated: 2026-06-03 — Final `discover.md` consolidation + archive: §13.4 "Safe auto-resolution" now documents the centralized Zone A `discovery_resolution.passes_auto_resolution_gate` predicate (HARD 0.85 / SOFT 0.75 thresholds plus per-source-type corroboration in the 0.75–0.85 band); module inventory adds `discovery_resolution.py` and `source_intent_audit.py`; end-to-end discovery coverage lands in `tests/unit/test_autonomous_discovery.py` (discover → accept/seed → registration → hydrate → signal yield). `discover.md` moved to `.archive/specs/discover.md`.
- Last updated: 2026-06-02 — P1 scope decision applied: this spec now aligns to any Microsoft TPM program within the declared supported archetypes/exclusions; broader global TPM/EM and non-ADO ecosystem expansion remains roadmap rather than current runtime contract.
- Last updated: 2026-06-02 — P7 spec-drift closure: §1.3a, §1.4, and §3 updated to reflect ADO UIL as default-on while Kusto/Teams/IcM remain env-gated; §8.3 and §10.1 corrected to match the existing `chart_renderer_registry.py` auto-discovery model instead of implying a second registry/config merge path; §9.16 migration status refined to shadow-write foundation landed / SoR flip pending; §10.6 corrected to remove the deleted `section_catalog.py` authority claim.
- Last updated: 2026-06-01 — §1.2: added "Signal fidelity & fact layer" Zone A category (`chronicle.py`, `checkpoint_store.py`, `maturity_engine.py`, `conversion_fidelity.py`, `measurement_spine.py`, `entity_resolution.py`, `cold_start_accelerator.py`, `review_packs.py`, `source_health.py`, `signal_ranking.py`) and "External connectors" category (`connector_config.py`, `connector_polling.py`, `external_connector.py`, `external_dependency.py`, `connectors/`); §11.5: `facts`, `connectors`, `rollback` commands. Reflects the implemented (coding-agent) portion of signals.md (FR-SG-03/05/06/08..53 + checkpoint/connector/fact-export). Remaining `[OPERATOR]`/`[HUMAN GATE]` work is consolidated into `.archive/specs/bklg.md`; source specs and the working backlog are archived to `.archive/specs/`. The §9.16 Program Fact Store reconciliation (below) remains the binding storage+API contract.
- Last updated: 2026-06-16 — §1.1: Zone A module count updated (180→181); §1.2: `program_fact_store.py` added to Stores; §9.11: updated to note 15 total tables (13 RealityStore + 2 Program Fact Store); §9.16 Program Fact Store added (bitemporal `program_fact_revisions` + `program_fact_snapshot_pins` tables, public API, F1→F4 migration roadmap). Reconciles `vertex-tech-spec.md` to signals.md §7.4 storage+API contract per HUMAN GATE (e), clearing the FR-SG-54..73 P2 gate.
- Last updated: 2026-05-30 — §1.1: Zone A module count updated (175→180); §1.2: chart pipeline modules added (Rendering: `chart_cache_store.py`, `chart_renderer_registry.py`, `theme_context.py`, `charts/`; Configuration: `kusto_query_loader.py` chart fields); §8.3: chart pipeline subsection added; §10.1: chart config fields; §14.1: `evaluate_chart_gates()` added; QG-20/21/22 added to gate table. Reflects charts.md implementation (archived to `.archive/specs/`).
- Last updated: 2026-05-29 — §1.1: Zone A module count updated (159→175); command module count updated (106→111); §1.2: hint engine & governance modules added; §1.3a: QG-23/24/25 noted; §11.5: `hints` and `decisions governance` commands; §14.1: QG-23/24/25 added. Reflects hands-off.md implementation (archived to `.archive/specs/`).
- Last updated: 2026-05-27 — §1.2: 5 new context-maturity Zone A modules; §2: ProgramContext/ContextSnapshot data models; §9.13–9.15: ContextSnapshotStore, Plane1Changelog, ContextGapStore; §11.2 Confirm: context snapshot + maturity regression; §11.3 Gather: plane1 changelog; §11.5: doctor --context/--fix-hints, fleet context health columns. Reflects program-context-maturity.md (archived to `.archive/specs/`).
- Last updated: 2026-05-27 — §1.3a: UIL phases 0–5 confirmed complete (Phase 4a parity PASSED, Phase 5 old-path removal done); §1.4: UIL ADO gather path noted in data flow; §3: UIL note refined.
- Last updated: 2026-05-26 — Added UIL (Unified Integration Layer): §1.2 module inventory updated with 16 new Zone A modules, §1.3a implementation snapshot updated, §9.12 ChannelRegistryStore added, §11.5 integration commands added, §17.1 test count updated. UIL phases 0–3 and 4a (partial) are now code-complete.
- Last updated: 2026-05-23 — Refreshed module inventory, full-suite evidence, and implementation posture after consolidating the active backlogs into `.archive/specs/bklg.md`.

## Table of Contents

1. [Architecture](#1-architecture)
2. [Data Models](#2-data-models)
3. [ADO Client](#3-ado-client)
4. [Core Engines](#4-core-engines)
5. [Signal Journal & Trajectory Store](#5-signal-journal--trajectory-store)
6. [Analysis Engines](#6-analysis-engines)
7. [Vitality System](#7-vitality-system)
8. [Rendering System](#8-rendering-system)
9. [Storage Layer](#9-storage-layer)
10. [Configuration System](#10-configuration-system)
11. [Command Implementations](#11-command-implementations)
12. [AI Layer](#12-ai-layer)
13. [M365 Integration Layer](#13-m365-integration-layer)
14. [Quality Gates](#14-quality-gates)
15. [Error Handling & Resilience](#15-error-handling--resilience)
16. [Observability](#16-observability)
17. [Testing Strategy](#17-testing-strategy)
18. [Dependencies & Build](#18-dependencies--build)

---

## §1 Architecture

### 1.1 Three-Zone Hybrid

| Zone | Location | Purpose | AI/M365 Imports | External I/O |
|------|----------|---------|-----------------|-------------|
| **A — Deterministic Core** | `src/core/` (569 modules) | Models, engines, stores, renderers, validators | Forbidden | ADO/Kusto data acquisition only |
| **B — AI Layer** | `src/ai/` (65 modules + prompt assets) | Content generation, review, safety pipeline, M365 topic routing | Native | Via Zone A stores |
| **C — M365 Integration** | `src/m365/` (52 modules) | ADO writer, Agency bridge, Graph mail, discovery adapters, enricher | Forbidden | Native |
| **Orchestrator** | `src/commands/` (286 command modules) | CLI commands wiring all zones | Allowed | Allowed |

*Module counts are probe-derived (`scripts/derive_spec_counts.py`), re-derived 2026-12-24 — re-run the script rather than hand-editing these numbers.*

**Sacred invariant:** `src/core/` must not import from `src/ai/` or `src/m365/`. Enforced by `tests/contracts/test_import_boundaries.py` — AST-level scan of every `*.py` under `src/core/`. Any `import` or `from ... import` referencing `src.ai` or `src.m365` is a test failure.

**Note on Zone A I/O:** `ado_client.py` and `kusto_client.py` reside in Zone A and make HTTP calls for data acquisition via `requests` and `azure-kusto-data`. The zone boundary forbids AI and M365 imports — not all external I/O. ADO/Kusto calls are deterministic data acquisition, not probabilistic AI or M365 integration.

**Entry point:** `cli.py` → Typer app registered as `vertex` in `pyproject.toml [project.scripts]`.

### 1.2 Module Inventory

**Zone A (`src/core/`):**

| Category | Modules |
|----------|---------|
| Domain models | `models.py`, `models_v2.py`, `view_models.py`, `exceptions.py`, `evidence_models.py` (`WorkstreamEvidence`, `EtaRecord`, `SourceRef`, `EvidenceSourceType`, `parse_workiq_latest_date`, `extract_ado_ids`, `extract_icm_ids`, `build_placeholder_evidence`), `evidence_provenance.py` (`EvidenceProvenanceRecord`, `record_provenance`) |
| Data acquisition | `ado_client.py`, `ado_usage.py` (request usage record, §3.5), `query_builder.py`, `kusto_client.py`, `kusto_rendering.py` |
| Configuration | `config_loader.py`, `config_loader_v2.py`, `edition_resolver.py`, `knowledge_store.py`, `backfill_loader.py`, `kusto_query_loader.py` |
| Contract loaders | `chapter_contract_loader.py`, `slice_contract_loader.py`, `template_contract_loader.py` |
| Core engines | `delta_engine.py`, `evidence_engine.py`, `evidence_assembler.py`, `freshness_engine.py`, `scorecard_engine.py`, `forecast_engine.py`, `date_inference.py`, `business_days.py`, `contradiction_engine.py`, `readiness_engine.py`, `semantic_index.py` |
| Analysis engines | `trajectory.py`, `trajectory_analyzer.py`, `signal_dedup.py`, `anticipation_detector.py`, `altitude_guard.py`, `cascade_detector.py`, `coverage_gap.py`, `velocity_metrics.py`, `scorecard_trends.py`, `raid_graph.py`, `ask_lifecycle.py`, `dependency_scout.py`, `intervention_ranker.py` |
| Vitality | `vitality_scorer.py`, `vitality_reporting.py`, `leakage_detector.py`, `ado_semantics.py` |
| Editorial | `ban_list_validator.py`, `verbosity_enforcer.py`, `hygiene_engine.py`, `voice_validator.py`, `acme_voice.py` (shim), `quality_gates.py`, `quality_matrix_engine.py`, `remediation_engine.py` |
| Stores | `journal.py`, `snapshot_store.py`, `archive_store.py`, `narrative_store.py`, `overrides_store.py`, `review_status_store.py`, `summary_store.py`, `notification_state_store.py`, `claim_tracker.py`, `manifest_writer.py`, `continuation_contract.py`, `sqlite_stores.py`, `store_factory.py`, `file_stores.py`, `section_proposal_store.py`, `analytics_store.py`, `incident_journal_store.py`, `claim_extraction_calibration_store.py`, `brief_intervention_store.py`, `catchup_state_store.py`, `program_fact_store.py`, `evidence_quality.py` (`EvidenceQualityRecord`, `record_evidence_quality()`, `load_evidence_quality()` — ME-05 per-lane confidence drift tracking, writes to `journal/evidence_quality.jsonl`) |
| Program event ledger | `ledger/__init__.py`, `ledger/ulid.py`, `ledger/source_refs.py`, `ledger/event_types.py`, `ledger/event_log.py`, `ledger/event_index.py`, `ledger/program_views.py`, `ledger/candidate_store.py`, `ledger/discovery_run_recorder.py`, `ledger/discovery_candidate_builders.py`, `ledger/evidence_vault.py`, `ledger/fact_bridge.py`, `ledger/verify_status.py`, `ledger/entity_ns.py`, `ledger/redaction.py` |
| Projection engine | `projections/program_projection.py`, `projections/program_views.py`, `projections/snapshot_manager.py` |
| Protection tiers | `protection/supersession.py`, `protection/field_lock_store.py` |
| Knowledge plane | `src/core/knowledge/predicate_registry.py` (closed claim-predicate vocabulary); claim store integrated with `src/core/knowledge_claim_store.py` |
| Rendering | `html_renderer.py`, `deck_renderer.py`, `reviewer_renderer.py`, `teams_renderer.py`, `eml_writer.py`, `jinja_filters.py`, `chart_cache_store.py`, `chart_renderer_registry.py`, `theme_context.py`, `charts/` (package: `declarative.py`, `deployment_velocity.py`, `chart_config_schema.py`) |
| Editorial newsletter | `magazine/` (`models.py`, `store.py`, `paths.py`, `traversal.py`, `digest.py`, `packets.py`, `replies.py`, `gates.py`, `lint.py`, `primitives.py`, `renderer.py`, `normalize.py`, `receipts.py`, `status.py`, `feedback.py`, `bundle.py`, `metrics.py`, `archive.py`) |
| Attribution | `attribution_engine.py`, `lineage.py` |
| Workflow | `triage.py`, `publish_diff.py`, `owner_pack.py`, `catchup_runner.py`, `catchup_scan.py`, `signal_review.py`, `action_mapper.py` |
| Feedback | `feedback/_advisory_yaml.py`, `feedback/catchup_classifier.py`, `feedback/salience_modeler.py`, `feedback/calibration_router.py`, `feedback/edit_weight_updater.py`, `feedback/signal_approval_learner.py`, `feedback/anomaly_kinds.py` |
| Knowledge | `kb_updates.py`, `kb_changelog.py` |
| ADO write-back | `ado_proposal.py`, `ado_reconcile.py`, `ado_status.py` |
| Agent protocols | `agents/_base.py` |
| M365 Discovery | `m365_router_interface.py`, `keyword_topic_router.py`, `m365_registry_store.py`, `m365_signal_corpus.py`, `m365_discovery_support.py`, `discovery_intent.py`, `source_candidate_store.py`, `discovery_resolution.py`, `source_intent_audit.py` |
| Integration (UIL) | `integration_types.py`, `integration_protocol.py`, `channel_registry_store.py`, `channel_wiring.py`, `ado_discovery.py`, `ado_hydration.py`, `ado_signal_extractor.py`, `kusto_discovery.py`, `kusto_hydration.py`, `kusto_signal_extractor.py` |
| Context maturity | `program_context.py`, `context_snapshot_store.py`, `plane1_changelog.py`, `context_gap_store.py`, `staleness_check.py` |
| Hint engine & governance | `ado_narrative_hint_engine.py`, `exec_summary_diff_engine.py`, `ado_pr_client.py`, `engms_signal_extractor.py` |
| Signal fidelity & fact layer | `program_fact_store.py` (also Stores), `chronicle.py`, `checkpoint_store.py`, `source_health.py`, `signal_ranking.py`, `maturity_engine.py`, `conversion_fidelity.py`, `measurement_spine.py`, `entity_resolution.py`, `review_packs.py`, `cold_start_accelerator.py` |
| **Reality substrate** | `program_reality.py` (ProgramReality G-1 facade — WI-1.1; `load()`, domain accessors, `attention()`, `pending_actuations()`, `to_dict()`, `diff()`), `truth_levels.py` (TruthLevel enum — WI-0.7), `truth_model.py` (TruthContext, `derive_truth_level()` 5-rule ladder, `SourceAuthorityPolicy` loader, `MATERIALITY_PREDICATES`, `get_authority_family()` — WI-3.0), `entity_registry.py` (EntityRegistry with exact/casefold/fuzzy tier, rapidfuzz WRatio, per-scope thresholds — WI-2.0/2.1), `signal_normalizer.py` (`normalize_signal()`, idempotence, `backfill_entity_refs()` — WI-2.2), `entity_alias_emitter.py` (`emit_entity_alias_facts()`, idempotent natural-key dedup — WI-2.3), `fact_schema_registry.py` (`validate_fact_payload()`, 13 registered types — WI-1.5), `commitment_store.py` (CommitmentEntry, SlipRecord, direction, slip_history — WI-2.7), `source_trust.py` (trust ledger, Laplace score update, bootstrap grants, circuit breaker, O-16 bucket classification — WI-3.1), `fact_sor_state.py` (FactSorState — legacy/shadow/primary SoR flip, per-family resolution, clean-cycle gate evaluation), `privacy_filter.py` (`load_privacy_policy()`, `is_fact_visible()` — classification ceiling), `signal_promotion.py` (signal review state promotion — WI-3.2a), `null_projection.py` (NullProjection — O-15 proof; new app builds against facade without Zone A change — WI-7.4) |
| External connectors | `connector_config.py`, `connector_polling.py`, `external_connector.py`, `external_dependency.py`, `connectors/` (package: `github_issues.py`, `sharepoint_lists.py`), `provider_registry.py` (`ProviderRegistry` — D-23: the legacy `CONNECTOR_REGISTRY` dict is unified here; `register_connector`/`resolve_connector`/`connector_types()` are the authoritative connector-registry paths) |
| Infrastructure | `observability.py`, `retry.py`, `circuit_breaker.py` |

**Zone B (`src/ai/`):** `_pipeline.py`, `client.py`, `llm_trace.py`, `cost_guard.py`, `context_budget.py`, `blurb_generator.py`, `exec_summary_drafter.py`, `summary_generator.py`, `anticipation_engine.py`, `draft_reviewer.py`, `edit_learner.py` (`append_evidence_correction()`, `load_evidence_corrections()` — ME-04 human-correction capture for evidence feedback loop), `intent_router.py`, `onboard_assistant.py`, `setup_assistant.py`, `backfill_extractor.py`, `claim_extractor.py`, `m365_topic_router.py`, `content_extractor.py` (`ContentExtractionAgent`, `ExtractionContext` — Phase 1-4 evidence pipeline), `decision_brief_advisor.py` (LLM-as-judge per decision item), `tiered_router.py` (Tier 0→1→2 centralized router), `deployment_fallback.py`, `provider.py`, `request_router.py`, `prompt_registry.py`, `synthesizer.py`, `ai_mode.py`, `ai_stage.py`, `action_extractor.py`, `grounding.py`, `injection_detector.py`

AI drafting contract note: approved `WorkstreamEvidenceBundle` inputs now include M365 evidence summaries, ADO comments, Kusto metrics, IcM signals, lookback intelligence, freshness timestamps, approved ADO telemetry summaries, approved reference-doc updates, and approved prior-issue feedback threads. `blurb_generator.py` preserves cited source refs for rendered section footnotes; `exec_summary_drafter.py` consumes the same governed context at exec altitude.

**Zone C (`src/m365/`):** `agency_bridge.py`, `ado_writer.py`, `enricher.py`, `backfill_m365.py`, `graph_mail_client.py`, `graph_calendar_client.py`, `graph_send_client.py`, `teams_reader.py`, `teams_discovery.py`, `teams_hydration.py`, `transcript_reader.py`, `local_kb_reader.py` (`read_local_kb_enrichments` — KB enrichment for evidence pipeline), `icm_client.py`, `icm_discovery.py`, `icm_hydration.py`, `adaptive_card_renderer.py`, `workiq_ask_support.py`, `workiq_calendar_discovery.py`, `workiq_mail_discovery.py`, `email_discovery.py`, `email_hydration.py`, `registry_id_discovery.py`, `series_id_resolver.py`, `discovery_diagnostics.py`, `autonomous_registry_discovery.py`, `teams_webhook_client.py`. Zone A retains typed extractors/projections such as `teams_signal_extractor.py` and `icm_signal_extractor.py`.

### 1.3 Key Structural Properties

1. **Disjoint single write paths:** Only `snapshot_store.write_confirmed()` writes confirmed status snapshots, called only from `commands/confirm.py`. Only `magazine/archive.py` writes editorial-newsletter releases and tombstones, through `confirm_release()` and `withdraw_release()`. No helper calls both public mutation APIs.
2. **Author-in-the-loop:** The status-edition pipeline runs multiple times per issue cycle (`report --dry-run` → edit → re-run → confirm). The pipeline is read-only; only status `confirm` writes to the status archive. Magazine confirmation uses the separate `magazine/archive.py` writer.
3. **Multi-output from single snapshot:** One confirmed snapshot → HTML email, Teams Markdown, reviewer HTML, deck Markdown, EML, freshness report.
4. **Journal immutability:** Signal journal files are append-only. Review decisions live in a separate `reviews.jsonl` sidecar.
5. **No new source of truth:** every runtime artifact added for AI economy, source coverage, actuation or measurement is an append-only evidence or decision record, a deterministic projection over an existing source of truth, a versioned manifest or receipt, or a bounded cache that can be discarded and rebuilt. No component may become a parallel editable program database.
6. **Extend before build:** before a new module or persistent store is created, its capability is resolved in an architecture-convergence matrix — `proposed capability → existing substrate → extend | reuse | build-with-ADR → migration → retirement evidence` — tested against the Program Fact Store, `ProgramReality`, UIL/REV ports, candidate/approval machinery, the existing policy loader, alert machinery and `durable_outbox_store`. A `build-with-ADR` row must name the substrate it provably cannot extend. The matrix is mandatory for `RunEvidenceSnapshot`, `SourceScopeContract`, `PolicyExemption`, `FeedbackTelemetry`, governed improvement proposals, `KnowledgeCandidate`, `OperationCapability` and the local-router registry (open: RELO-W6.6).

**Newsletter convergence matrix (ADR-0022 to ADR-0024):**

| Proposed capability | Existing substrate | Decision |
|---|---|---|
| Editorial items and plans | Status `editions/` and narratives | Build in `programs/<program>/magazine/`; status models cannot represent per-item owner attestation and issue placement. |
| Person identity | People registry bridge | Reuse resolved entity IDs; unresolved or tombstoned references fail. |
| Fact evidence | `ledger/source_refs.py` | Reuse typed references and require newsletter-specific ADO revision, Kusto or operator-assertion semantics. |
| Editorial policy | Program `EditorialRules` and ban-list validator | Reuse QG-4 read-only; MG-1 through MG-6 are additive. |
| Rendering | Outlook Jinja archetypes | Build a separate deterministic SharePoint renderer; preserve status-template outputs. |
| Release archive | Snapshot and archive locking/atomic helpers | Build a status-free single-writer magazine archive over shared mechanisms. |
| Draft save | Outbox/provider clients | Issue an operator-run bundle; Vertex never executes the provider write. |

**Archive adapter boundary (RELO-W0.12r):** `ArchiveStore` and
`FileArchiveStore` expose archive index and scorecard-history reads, not a
confirmed-snapshot write method. Callers of the removed method must use the
confirmation workflow. The fitness test restricts direct imports of the
snapshot writer, including aliases, multiline forms and wildcard imports, to
`confirm.py`. It resolves relative `from` imports against the scanned file's
package path, ignores comments and strings, and fails on invalid scanned
Python. This lexical package assumption does not establish runtime identity.
Module aliases and attribute access, dynamic access, the archive writer's
independent snapshot fallback and staged promotion, and the delegated
confirmation callback remain outside this check. INV-2 as a whole is not yet
qualified.

**Archive hardlock containment (RELO-W0.12s):** The confirmed-issue archive
helper checks its resolved snapshot destination with the existing baseline-lock
helper before acquiring the archive lock or writing artifacts. A recognized
trusted or explicitly locked issue raises `BaselineLockError` for generated,
staged and existing snapshot sources. Refusal leaves caller-owned staging
untouched; if a lock appears after confirmation has staged a snapshot, the
staged file can remain as an orphan and a checkpoint may already exist. The
check does not fence concurrent baseline changes or qualify INV-2.

**Baseline lock-state integrity (RELO-W0.12t):** When the shared lock reader's
existence check finds a baseline, it refuses read errors, undecodable or
syntactically invalid YAML, non-mapping documents, non-list explicit locks,
and issue values other than integers or strings accepted by `int`. Null
trusted values and null/missing lock lists remain supported; null list
entries, booleans and floats are refused. Previously
accepted missing files, empty/null YAML documents and empty mappings remain
unlocked, which does not establish that they are trustworthy. A file that
disappears between this existence check and its read raises rather than
becoming an empty lock state. The selected snapshot, archive and overrides
writers receive `BaselineLockError` before their guarded writes. Its fixed
guidance omits the original read, parser or value error and clears the
exception context, including an active caller exception; traceback frames and
rich locals are not certified private. This does not change the separate
trusted-baseline loader, repair retained records, detect all YAML ambiguities,
fence concurrent changes or qualify INV-2.

**Duplicate baseline keys (RELO-W0.12u):** The baseline lock reader uses the
existing duplicate-explicit-key SafeLoader, extracted from the freshness policy
reader into `yaml_utils`. Duplicate keys in any mapping, including repeated
merge directives, are invalid; aliases, valid merge precedence and explicit
overrides remain supported. Other YAML readers keep their existing loaders,
including the separate trusted-baseline reader. The baseline reader converts
parser-raised `ValueError` to the same fixed lock-state failure without its
original exception chain, while unexpected read-time `ValueError` still
propagates. This does not change missing/empty-baseline compatibility,
repair retained files, fence concurrent changes or qualify INV-2.

**Baseline lookup integrity (RELO-W0.12v):** Hardlock baseline discovery uses
`stat` instead of `Path.exists()`. An initial `FileNotFoundError` retains the
existing missing-baseline behavior; other lookup `OSError` failures produce the
fixed lock-state error without the original exception chain. Unexpected
non-OS errors propagate. Once a baseline has been observed, guarded readers
read that path without a second absence check, so a read-time disappearance
fails closed. Initial absence and a dangling target remain indistinguishable;
this does not change missing/empty policy, fence later changes, or qualify INV-2.

**Bounded actuation admission (RELO-W5.2 partial):** `actuation_engine.actuation_execution_block_reason()` is the shared deterministic gate for actual execute CLI admission and its direct dispatcher. It checks the loaded policy enabled flag, one enabled rule by ID, exact adapter/operation, approval and gap, timezone-aware nonfuture proposal time and current policy TTL. Strictly greater age expires; exact equality preserves existing behavior. The dispatcher repeats this before resolving a client but does not reload/fence policy or approval writers. Global/program/rule YAML enablement must be boolean; omitted flags retain false. `ProgramReality.pending_actuations()` requires boolean approval (omitted remains false), an original parseable timestamp and positive integer/nonboolean TTL (omitted retains 24 hours); legacy naive timestamps retain UTC interpretation. It excludes expired/executed/terminally failed proposals without modifying retained facts, and rejects malformed pending inputs with `ConfigError` instead of synthesizing current time. Review/execute safely report policy/retained-record validation failures as blocked, exit 2. Separately, the qualified outbox admission path binds a real operator principal/machine/session and evidence snapshot to the exact canonical payload hash, policy version, TTL, current approval revision and rate/effect/current-target reservations in SQLite; it atomically cancels pending children on revocation/expiry and rechecks all retained and synthetic preflight evidence before the callback. This is not wired into a live provider path, does not authenticate every legacy approval surface and does not establish generalized effectively-once delivery; the direct-live-write opt-in remains off by default.

**Retained fact capture integrity (RELO-W2.8v):** Run-evidence assembly requires the supplied pin's v2 membership contract, revision count and content digest to match the supplied retained fact snapshot. Pin creation, reconstruction, drift detection and capture assembly reuse the same order-independent revision-content hash; its serialization and stored digest bytes are unchanged. Same-count payload/member substitutions and in-place payload mutation cannot be attributed to an unchanged pin. This is content consistency at assembly, not authentication of the caller or pin origin, temporal identity proof, nonfact-input sealing or a cross-store concurrency fence; the capture remains explicitly unqualified.

**Cooperative assessment fence (RELO-W2.8w):** `ProgramReality.load()` holds exclusive process-lifetime file locks for the resolved fact database and program ledger during local assembly. The fact-store connection path, event single/batch writers and repair-capable reader, event-index connections and canonical candidate SQLite connections participate in the same fence. `workspace_lease.cooperative_capture_fence()` resolves, deduplicates and orders resource paths; nested calls may use held subsets but cannot expand the lock set. Acquisition waits at most five seconds per resource, then refuses with a bounded `ConfigError`; exception or process exit releases locks without deleting sidecars. Assessment loads may retain empty sidecars and their parent directories even when assembly fails; standalone non-repairing event reads do not enter a new fence or create paths. The original single-I/O entrypoint remains `load()`. Independent resources remain concurrent, and existing TTL lease behavior is unchanged. This fences only cooperating accesses to the covered stores: legacy authored stores, configuration/policy/environment, overrides, shared knowledge/vault, archives and multi-step event-to-fact publication remain unsealed. It does not protect against nonparticipating editors or qualify whole-input capture; existing unqualified-capture limitations remain.

**Canonical knowledge-integrity reuse (RELO-W2.8x):** Assessment retains the hash-mismatch fallback count from its already loaded shared-root vault-integrity summary. It does not separately sample `programs/knowledge`; a damaged decoy there cannot generate a false shared-vault finding. Actual canonical corruption and selected-input failures remain visible. This removes a duplicate, wrong-root input but does not seal knowledge against concurrent writers.

**Shared knowledge assessment fence (RELO-W2.8y):** The initial ordered assessment resource set also includes the canonical shared knowledge root, `programs_root.parent / "knowledge"`. Claim append/redaction, candidate append/decision, knowledge-index connections/rebuild, and shared-vault ingest/delete/verification-status writes hold this same resource throughout their covered public operation, including file, audit, index and scope-registry changes. Assessment cannot enter the covered knowledge reads while one of these operations is in progress. Programs sharing that root intentionally serialize this knowledge access; independent workspace roots remain concurrent. Failed operations propagate their errors and release the fence; this does not add rollback or recovery for partial writes. Empty knowledge lock sidecars may remain after assessment or writer failure. Standalone reads are not newly fenced. This extends W2.8w's bounded cooperative exclusion, not its authority: policy/configuration, legacy stores, overrides, proposals/archives, other program vaults, outside editors and multi-call approval/redaction cascades remain unsealed, with all existing unqualified-capture limitations retained.

**Selected knowledge scopes (RELO-W2.8z):** Assessment loads claim revisions with the scope tuple it has already selected and retained, using the existing scoped reader and canonical shared root. It does not reselect scopes from program configuration between those two steps. A later configuration edit cannot silently remove already selected claims from that assessment; initially selected-input failures still propagate. This reuses one selection, not a whole-configuration freeze, authorization proof or complete replay contract.

**Persisted fact-authority assessment fence (RELO-W2.9a):** The ordered `ProgramReality.load()` fence also includes only the selected program's `fact_store_sor.yaml`; the existing `save_fact_sor_state()` writer holds the same resource through its write. The writer stages the complete YAML in the same directory and replaces the selector, so unfenced readers do not observe a partially written selector during a cooperating save; replacement failures propagate without replacing the prior selector. On Windows, selector reads and replacements retry transient permission failures with bounded backoff and surface persistent failures. This prevents a cooperating state update from splitting program-mode and family-mode reads across different persisted generations. The environment override retains its existing precedence and semantics. Empty state lock sidecars may remain after assessment. The fence does not cover environment mutation, other configuration or authority inputs, policy, committed-run generation, outside editors, or non-cooperating writers and does not qualify whole-input capture.

**Program configuration reuse in assessment (RELO-W2.9b):** When committed-gather mode is not explicitly overridden, `ProgramReality.load()` parses the selected `Program` once and reuses that object for both gather activation and knowledge-scope selection. `Program.knowledge_scopes` preserves the existing top-level and nested scope parsing. An explicit gather override continues to bypass strict program parsing and uses the existing scope-only loader. This removes one internally inconsistent repeated read; it adds no file lock, configuration freeze, policy binding or complete capture claim.

**Convergence rule (launch profile):** Extend existing substrates instead of adding parallel ones. A new persistent store, service or generic abstraction requires an ADR showing the existing substrate cannot meet the requirement. Provider protocols grow through capability declarations (identity, paging, revisions, deletes, authorization, limits, reconciliation) plus conformance tests, not a dynamic plugin framework. Command handlers parse and format, then call reusable operations; a catch-all `services` module does not satisfy convergence. Module moves include import, dynamic-lookup, script, fixture, packaging and documentation consumers; no wholesale package rename is required. Retirement rules: PRD §9 RVX-FR-15.


### 1.3a Implementation Snapshot (2026-06-16)

The deterministic implementation is materially ahead of the old feature backlog language. The current code walk-through confirms:

- **re-debt Phases 0–8 code-complete:** All coding-implementable workstreams (WS-1–WS-25) are done. Remaining items are OPERATOR gates, HUMAN GATE blockers, and CALENDAR-gated proofs documented in `.archive/specs/gaps.md` (local-only gap register).
- `gather.py` owns ADO work items/revisions/comments, freshness, trajectories, Kusto, IcM fallback, ADO analytics, sprint, pipeline, PR (via `ado_pr_client.py`), dependency, M365 WorkIQ, channel telemetry, and L1 observation projection.
- `doctor.py` surfaces channel completeness, degraded optional sources, ADO PR repository coverage, M365 discovery debt, metric-binding rollout, readiness, assumptions, decisions, dependencies, circuit breakers, knowledge health, fact-store parity, adapter certs, confirm-readiness (B-1–B-5), operator gates, and platform readiness. `--context` mode validates all 20 Plane 1 files against 21 cross-file invariants and reports context maturity level (L0–L4); `--fix-hints` appends per-invariant remediation guidance.
- `quality_gates.py` implements QG-1 through QG-28 (including QG-26 external-dependency state gate, QG-27 truth-level/material-dispute gate, QG-28 KPI degradation gate, and QG-WS5B AI budget gate) plus bridge gates, with forceable vs hard-block behavior enforced by `confirm.py`. QG-29 is the fail-closed AI release-audit gate (§12.1a), live and enforced across every structured AI generator — `src/core/quality_gates/gate_registry.py` prevented unrelated work from claiming it while it was reserved (see §9.17.1).
- UIL (Unified Integration Layer) phases 0–5 are code-complete: 16 new Zone A modules, 14 `vertex integration` CLI subcommands, 160+ targeted UIL tests. The ADO UIL gather path is now default-on; Kusto, Teams, and IcM remain env-gated (`VERTEX_UIL_KUSTO=1`, `VERTEX_UIL_TEAMS=1`, `VERTEX_UIL_ICM=1`). Full migration design at `.archive/specs/unify.md`.
- **Reality substrate** (`ProgramReality` facade, 5 truth levels, entity registry, trust ledger, signal normalizer, fact schema registry, commitment store, per-family SoR mode, clean-cycle flip gates, actuation engine, ask named intents, reality export, null projection) is fully implemented and contract-tested for the deterministic/accepted policy slice.
- **Governance artifacts:** `governance/threat-model.md` (STRIDE analysis), `governance/privacy-matrix.md` (data-classification + DPA checklist), `governance/model-cards.md` (AI model version lifecycle, all 19 `ai_policy.yaml` features carded), `governance/test-evidence.md` (canonical test-evidence log), `governance/decisions/` (ADR templates), `governance/graduations/` (AI feature graduation records), `governance/nfr-budgets.yaml` (NFR/OpEx budget candidates pending ratification — see §9.17.1), `governance/runbooks/` (tracked, generic operator runbooks — SoR cutover rehearsal, ledger backfill).
- Full test-suite execution evidence is recorded in `governance/test-evidence.md` (the canonical evidence log); `output/__green_run.txt` is a stale local artifact — see `scripts/check_spec_drift.py` `p9-dead-green-run`. The current suite collection count is computed at CI time by `scripts/derive_spec_counts.py` (WS-9 step 2 deliverable).

**Confirmation-readiness diagnostics:** The local check selects the latest numeric program override issue using the existing override resolver and evaluates supported scorecard mapping/list forms with the existing risk parser. It retains the legacy flat-dimensions check, prioritizes program scorecards when both are present, and excludes explicitly hidden dimensions. Unreadable YAML, missing or blank inspected scorecard/dimension names, names containing terminal controls, line separators or surrogate code points, and other invalid inspected structure and fields yield a content-free failure; no inspectable visible overrides yields a warning, not a confirmed-risk claim. Gather freshness uses the resolved edition cadence and existing threshold; unrecognized cadences retain the weekly fallback, and unreadable or invalid gather state is a content-free failure. Gather-state JSON deeper than 1,000 nested object/array levels is rejected before decoding. The archive diagnostic counts only confirmed entries from the selected program or supported legacy index, retains the legacy default for an omitted entry kind, treats an empty index as informational, and warns when the index, an explicit entry kind or the workspace cannot be assessed. It does not repair state, validate archive integrity, validate all override fields or configured dimensions, evaluate every quality gate, or assess a specifically requested confirmation; a healthy result is not proof that confirmation will succeed. It changes no confirmation or QG-8 policy.

### 1.4 Data Flow

> **UIL note (2026-06-02):** The Gather Phase ADO path now uses UIL by default. `ADODiscoveryProvider` + `ADOHydrationProvider` replace the removed OData broad-sweep and legacy `_load_freshness_program_items` path; signals are produced by `ADOSignalExtractor` with `source="ado"`. Kusto/Teams/IcM gather paths remain separately env-gated.

**ADO hydration checkpoints (RELO-W2.3, W2.9):** `ado_hydration_checkpoints(provider_instance_id, work_item_id, subresource ∈ {revisions, comments, relations, attachment_meta}, schema_version, cursor, updated_at)` holds one v2 row per provider/item/subresource and replaces the combined `last_verified_at` watermark for detail-fetch decisions. ADO hydration readers and emitted advances carry the selected registration's provider instance; `ChannelRegistryStore.mark_verified` refuses mixed-instance checkpoint batches and requires every advance to match an ADO work item in that call's exact verified evidence set, then advances rows in the same SQLite transaction as verification, never on `--dry-run`. Schema-v1 tables are preserved as `ado_hydration_checkpoints_legacy_v1` but are never read as v2 authority; all affected provider/item/subresource rows begin `unknown` and force a full rehydration/reseed before becoming current. Missing or older-version rows also read as `unknown`. Relation and attachment cursors are content fingerprints, not paging cursors. `attachment_meta` is metadata only; attachment content is never fetched. Evidence/checkpoint durability, older-history anti-entropy and operational source qualification remain open.

**Durable ADO evidence/recovery (RELO-W2.3/W2.9, 2026-11-21 local closure):** Hydration now retains the canonical evidence payload with each subresource advance, and verification plus evidence plus checkpoint advancement share the registry transaction. Manifest-backed gathers persist replayable verification intent in the promoted run so recovery can resume after a crash between manifest promotion and registry acknowledgement. Independent anti-entropy selects expired checkpoints for bounded full-detail reseed; changed items reuse valid current detail while partial failures retain independently verified subresources. Missing/corrupt/replaced evidence or a changed optimistic position refuses advancement. This establishes bounded local durability and replay, not live ADO permission, token, source-population or cross-host qualification.

Independent registration watermarks also cover `item`. Each untouched detail type falls back to the old single verification timestamp; checkpoint-backed timestamps survive older discovery metadata overwrites. Malformed per-type values warn and preserve other types. A real gather can upgrade an old registration without repeating unchanged detail on the next gather. Attachment content is not read.

```
Gather Phase:
  ADO OData/REST → Signal Journal (programs/<prog>/journal/<week>.jsonl)
  ADO Revisions  → Trajectories  (programs/<prog>/trajectories/<id>.jsonl)
  WorkIQ/Kusto/IcM → Signal Journal (pending or auto-reviewed)
  WorkIQ signals → Provenance Record (programs/<prog>/journal/evidence_provenance.jsonl) [ME-01]
  Transcript signals → ContentExtractionAgent → WorkstreamEvidence (programs/<prog>/journal/evidence_store.jsonl) [ME-02]
  Evidence quality → EvidenceQualityRecord (programs/<prog>/journal/evidence_quality.jsonl) [ME-05]

Draft Phase:
  Edition YAML + Program YAML + Knowledge YAML → Edition Resolution
  ADO OData → Live Work Items
    Saved queries + slice contracts → Additional live work item membership
  Previous Snapshot (archive) + Live Items → Delta Engine → DeltaSet
  Items + Dimensions → Scorecard Engine → ScorecardEvidencePacket[]
    Workstream registry + scorecard packets + narratives → Workstream Issue Snapshot / Association Preview
  Items + Window → Evidence Engine → EvidencePacket[]
  Trajectories → Trajectory Analyzer → DriftPattern[]
  Trajectories + DriftPatterns → Forecast Engine → ETAForecast[]
  Approved WorkIQ evidence + ADO telemetry + reference-doc updates + approved feedback threads
    → WorkstreamEvidenceBundle / AI prompt context
  All above + Overrides + Narratives → RenderContext → HTML/EML/MD

Confirm Phase:
  Draft Artifacts + Quality Gates → Archive Write (atomic staging)
    Confirmed Narratives → AI/Regex Claim Extraction → claims.jsonl
  Approved Draft vs Confirmed Narrative Hashes → Governed Feedback Telemetry
    Draft workstream associations → workstream_associations.jsonl
```

---

### 1.5 Operational planes

Target ordered flow: scoped source acquisition → coverage, entity binding, ACL/classification and quarantine → atomic evidence/checkpoint commit and `RunEvidenceSnapshot` → Event Ledger / Program Fact Store / `ProgramReality` → incremental projections with full-rebuild parity → deterministic verdict, risk, forecast, dependency, planning and lifecycle engines → `StructuredFeatureRunner` (cache → deterministic → certified local → budgeted remote economy → exceptional frontier) → typed schema, grounding and release/audience audit → report, cockpit, brief, meeting and communication drafts → exception inbox, quality gates and human or standing-policy approval → semantic effect key and unified durable outbox → provider → reconciliation, durable receipt and autonomy audit → measurement → typed correction, outcome and knowledge candidates → offline improvement proposal → re-certified version.

| Plane | Owns | Primary existing modules |
|---|---|---|
| Source truth | Source-scope and capability contracts, execution principal, exact identity, pagination, delta/checkpoints, progressive hydration, entity binding, normalization, completeness, ACL/privacy classification, quarantine, atomic evidence/checkpoint commit | `ado_discovery.py`, `ado_hydration.py`, `ado_relations.py`, `channel_registry_store.py`, `entity_registry.py` |
| Reality and deterministic judgment | Accepted facts, immutable run snapshots, stable entity/risk/dependency identity, long-horizon memory, schedule and risk invariants, incremental graph traversal, capacity planning, lifecycle state, cross-surface truth | `program_fact_store.py`, `program_reality.py`, `program_verdict.py`, `ledger/` |
| AI economy and synthesis | Task classification, context compilation, deterministic and released-result caches, deterministic/local/remote-economy/frontier routing, budget reservation, structured validation, grounding, released prose | `context_compiler.py`, `ai_result_cache.py`, `src/ai/structured_feature_runner.py`, `src/ai/tiered_router.py` |
| Actuation | Provider-operation capability, semantic-effect identity, approval binding, durable intent, leasing, compare-and-set, dispatch, uncertain-state reconciliation, receipt, capability-governed retry, rollback/compensation, effect correctness | `actuation_outbox.py`, `ledger/durable_outbox_store.py`, `actuation_approval_store.py`, `operation_capabilities.py`, `actuation_reconciliation.py` |
| Measurement and governance | Quality corpora, streaming tier/cost telemetry, source coverage, binding quality, unit economics, end-to-end latency, RPO/RTO, scheduled-run health, human workflow timing, correction/knowledge proposals, autonomy promotion/demotion, cockpit reporting | `measurement_store.py`, `governed_feedback_lifecycle.py`, `knowledge_candidate_store.py`, `maturity_engine.py` |
| Runtime orchestration | Scheduled and interactive run identity, leases, dependency ordering, timeout, checkpoint/resume, bounded concurrency, backpressure, alerting, exact next-action remediation | Scheduled runtime (open: RELO-W3.9) |

The runtime orchestration plane invokes existing commands and cannot widen their authority (PRD INV-RELO-28). Module paths are under `src/core/` unless shown otherwise.


## §2 Data Models

All value objects use `@dataclass(frozen=True, slots=True)` unless mutation is required. Times are UTC `datetime`. Work item IDs are `int`. All enums are `str` enums with `EnumParserMixin` for fuzzy parsing.

### 2.1 Enums (`src/core/models.py`)

```python
class RiskLevel(EnumParserMixin, str, Enum):
    BLOCKED = "blocked"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    DONE = "done"
    UNKNOWN = "unknown"  # Rendered/operator label: "❓ Needs Input"

class DeltaKind(EnumParserMixin, str, Enum):
    NEW = "new"
    CLOSED = "closed"
    RISK_UP = "risk_up"
    RISK_DOWN = "risk_down"
    ETA_CHANGED = "eta_changed"
    OWNER_CHANGED = "owner_changed"
    UNCHANGED = "unchanged"

class Confidence(EnumParserMixin, str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"

class EditionType(EnumParserMixin, str, Enum):
    DETAILED = "detailed"
    FOCUSED = "focused"
    CONDENSED = "condensed"
    NARRATIVE = "narrative"
    DECK = "deck"
    LOOKBACK = "lookback"

class ReviewState(EnumParserMixin, str, Enum):
    PENDING = "pending"
    SENT = "sent"
    APPROVED = "approved"
    SKIPPED_NO_DELTA = "skipped_no_delta"
    CHANGES_REQUESTED = "changes_requested"
    REJECTED = "rejected"

class AttributionTier(EnumParserMixin, str, Enum):
    TIER1 = "tier1"
    TIER2 = "tier2"
    TIER3 = "tier3"
```

For compatibility with values exposed by older releases, `RiskLevel("UNKNOWN")`
and `Confidence("NONE")` resolve to the canonical lowercase-valued members.
Other invalid constructor values are rejected; `from_string` retains its
configured fallback behavior.

### 2.2 ADO Primitives

```python
@dataclass(frozen=True, slots=True)
class Revision:
    work_item_id: int
    rev_number: int
    changed_by: str
    changed_by_email: str
    changed_date: datetime
    fields_changed: dict[str, tuple[str | None, str | None]]

@dataclass(frozen=True, slots=True)
class Comment:
    work_item_id: int
    comment_id: int
    created_by: str
    created_by_email: str
    created_date: datetime
    text: str

@dataclass(frozen=True, slots=True)
class WorkItem:
    id: int; type: str; title: str; state: str
    assigned_to: str | None; assigned_to_email: str | None
    area_path: str; iteration_path: str
    target_date: date | None; risk_level: RiskLevel
    tags: list[str]; custom_fields: dict[str, object]
    revisions: list[Revision]; comments: list[Comment]
    fetched_at: datetime
```

`WorkItem` is a frozen, slotted post-fetch value object. Its nested `list` and
`dict` fields remain intentionally mutable to support enrichment after fetch;
replacement of the containing object uses `dataclasses.replace(...)`. This
preserves field-level immutability at the work-item boundary without claiming
deep immutability of its nested containers.

### 2.3 Evidence & Attribution

```python
@dataclass(frozen=True, slots=True)
class Enrichment:
    source: Literal["mail", "transcript", "teams_chat", "calendar", "local_kb"]
    source_id: str; author: str; timestamp: datetime | None
    excerpt: str; permalink: str | None
    body_text: str | None = None

@dataclass(frozen=True, slots=True)
class EvidencePacket:
    work_item_id: int
    revisions: tuple[Revision, ...]; comments: tuple[Comment, ...]
    enrichments: tuple[Enrichment, ...]
    confidence: Confidence; tier: AttributionTier
    summary_for_reviewer: str

@dataclass(frozen=True, slots=True)
class ScorecardEvidencePacket:
    dimension_name: str; dimension_description: str
    total_items: int; items_by_risk: dict[str, int]
    stale_items: tuple[int, ...]; stale_count: int
    overdue_items: tuple[int, ...]; overdue_count: int
    blocked_items: tuple[int, ...]; blocked_count: int
    unowned_items: tuple[int, ...]; unowned_count: int
    high_activity_items: tuple[int, ...]
    item_ids: tuple[int, ...]
    prior_confirmed_risk: RiskLevel | None
    author_risk: RiskLevel | None
    ado_query_url: str; item_links: tuple[str, ...]
    derived_risk: RiskLevel
```

### 2.4 Deltas & Scorecards

```python
@dataclass(frozen=True, slots=True)
class ItemDelta:
    work_item_id: int; kind: DeltaKind
    field_changes: dict[str, tuple[str | None, str | None]]
    old_risk: RiskLevel | None; new_risk: RiskLevel | None
    old_eta: date | None; new_eta: date | None
    evidence: EvidencePacket

@dataclass(frozen=True, slots=True)
class DeltaSet:
    issue_number: int; previous_issue_number: int | None
    new_items: tuple[ItemDelta, ...]
    closed_items: tuple[ItemDelta, ...]
    risk_changes: tuple[ItemDelta, ...]
    eta_changes: tuple[ItemDelta, ...]
    owner_changes: tuple[ItemDelta, ...]
    unchanged_count: int

@dataclass(frozen=True, slots=True)
class DimensionRisk:
    name: str; risk: RiskLevel; summary: str
    evidence: EvidencePacket
    derived_risk: RiskLevel; override_risk: RiskLevel | None
```

### 2.5 Freshness

```python
@dataclass(frozen=True, slots=True)
class FreshnessItem:
    work_item_id: int; rule_id: str
    severity: Literal["block", "warn", "info"]
    message: str; suggested_fix: str | None

@dataclass(frozen=True, slots=True)
class FreshnessReport:
    issue_number: int; items: tuple[FreshnessItem, ...]
    blocks: int; warns: int; infos: int
    @property
    def is_clean(self) -> bool: return self.blocks == 0
```

### 2.6 Snapshot & Archive

```python
@dataclass(frozen=True, slots=True)
class SnapshotItem:
    id: int; type: str; title: str; state: str
    assigned_to: str | None; area_path: str
    target_date: date | None; risk_level: RiskLevel; tags: list[str]

@dataclass(frozen=True, slots=True)
class Snapshot:
    issue_number: int; generated_at: datetime; ado_data_as_of: datetime
    edition_type: EditionType
    items: tuple[SnapshotItem, ...]; scorecards: tuple[ConfirmedDimension, ...]
    schema_version: str = "1.0"

@dataclass(frozen=True, slots=True)
class RunManifest:
    manifest_id: str  # uuid4
    issue_number: int; edition: str
    started_at: datetime; ended_at: datetime
    config_hash: str; snapshot_hash: str; html_hash: str; md_hash: str
    ado_calls: int; ai_calls: int; ai_cost_usd: float
    freshness_summary: dict[str, int]
    qg_results: dict[str, bool]; git_sha: str | None
    ai_cost_by_model: dict[str, float]
    notes: tuple[str, ...]
    metadata: dict[str, Any]
    gather_run_id: str | None
    gather_run_hash: str | None
```

### 2.7 V2 Signal Models (`src/core/models_v2.py`)

```python
@dataclass(frozen=True, slots=True)
class Signal:
    id: str                  # UUID
    timestamp: datetime      # UTC
    source: str              # "ado/odata", "ado/revision", "workiq/email", etc.
    program_id: str
    workstream_id: str | None
    entity_refs: tuple[str, ...]  # Format: ("WI:<work_item_id>", "P:<person_id>")
    text: str                # 4000 chars for WorkIQ/M365-derived sources; 500 otherwise
    raw_ref: str | None      # Opaque source reference
    confidence: Confidence
    metadata: dict[str, Any] | None

@dataclass(frozen=True, slots=True)
class SignalReviewDecision:
    record_type: Literal["review"] = "review"
    signal_id: str; decision: Literal["approved", "dismissed", "deferred"]
    reviewed_at: datetime; reviewed_by: str; note: str | None; batch_id: str | None = None

@dataclass(frozen=True, slots=True)
class SignalUsageMarker:
    signal_id: str
    issue_number: int
    edition_id: str
    manifest_id: str
    used_at: datetime
    record_type: Literal["usage_marker"] = "usage_marker"

@dataclass(frozen=True, slots=True)
class TrajectoryPoint:
    date: date; state: str; assigned_to: str | None
    target_date: date | None; risk_level: RiskLevel
    area_path: str; tags: tuple[str, ...] = ()
```

`is_m365_source(source)` normalizes the runtime source with `source.lower()`
and selects the three 4000-character namespaces `workiq`, `teams` and
`transcript`: an exact match or a slash-delimited descendant
(`<namespace>/...`) qualifies. Every other source is limited to 500
characters, including `m365/meeting_transcript`, `calendar`, `email`,
`engms`, `lt_deck` and `sharepoint`. The persisted
`reports/schemas/signal.schema.json` rule matches the same exact-or-descendant
namespace shape case-insensitively with an explicit character-class pattern.
Both runtime and persisted validation reject text above the selected cap.
`Signal.__post_init__` raises `ValueError` above the selected limit, and
the schema applies the corresponding literal `if`/`then`/`else` constraint.
PII scrubbing remains mandatory through the existing admission pipeline; the
higher content-source cap does not permit raw or un-scrubbed text.

### 2.8 V2 Program Models

```python
@dataclass(frozen=True, slots=True)
class Program:
    schema_version: str; id: str; name: str
    chapter_namespace: str | None
    maturity_level: int
    objective: str | None; mission: str | None; current_phase: str | None
    pillars: tuple[str, ...]
    glossary: dict[str, str] | None
    writing_style: WritingStyle | None
    tone_calibration: ToneCalibration | None
    leadership_readers: tuple[LeadershipReader, ...]
    key_dependencies: tuple[LegacyDependency, ...]
    author_defaults: AuthorConfig | None
    distribution_defaults: DistributionConfig | None
    ado: ADOConfig | None
    ai: AIConfig | None = None
    kusto: KustoConfig | None = None; m365: M365Config | None = None
    source_confidence_order: tuple[str, ...]
    storage_backend: str
    expected_gather_cadence_hours: float | None
    golden_queries: tuple[str, ...]
    min_channel_completeness_pct: int
    backfill_max_days: int
    gather: GatherActivationConfig
    knowledge_scopes: tuple[str, ...]

@dataclass(frozen=True, slots=True)
class Workstream:
    id: str; name: str; aliases: tuple[str, ...]
    description: str | None; why_it_matters: str | None
    area_paths: tuple[str, ...]
    ado_team: str | None
    ado_pipeline_ids: tuple[str, ...]; ado_repository_ids: tuple[str, ...]
    pm_owner: str | None; eng_owner: str | None; accountable_owner: str | None
    responsible_owners: tuple[str, ...]; dri_email: str | None
    alternate_owner: str | None
    always_notify: tuple[str, ...]
    history_summary: str | None; leadership_sensitivity: str | None
    current_blocker: str | None
    ado_saved_query_ids: tuple[str, ...] = ()
    signal_sources: WorkstreamSignalSources | None = None
    accountable_email: str | None = None
    consulted_owners: tuple[str, ...] = ()
    informed_owners: tuple[str, ...] = ()
    last_reviewed_date: date | None = None
    owner_person_id: str | None = None
    status: str = "active"

@dataclass(frozen=True, slots=True)
class EditionConfig:
    schema_version: str
    id: str; program_id: str; name: str; type: str; altitude: str; cadence: str
    send_day: str | None; send_time_local: str | None; timezone: str | None
    author: AuthorConfig | None; distribution: DistributionConfig | None
    ado: dict[str, Any] | None; ai: dict[str, Any] | None
    kusto: dict[str, Any] | None; m365: dict[str, Any] | None
    workstream_filter: WorkstreamFilter | None
    brand_name: str | None; brand_header_url: str | None; scope_note: str | None
    scorecard_sort: str = "risk_desc"
    scorecard_plain_text_only: bool = False
    layout_mode: str = "dashboard"
    cadence_note: dict[str, str] | None = None
    ado_fetch_timeout_seconds: int | None = None
    forecast_enabled: bool = False
    mobile_safe_scorecards: str | None = None
    type_scale_v2: bool = False
    executive_style: bool = False
    calibration_pilot: bool = False
    audience_scope_ids: tuple[str, ...] = ()
```

Altitude values are open-vocabulary strings used by templates to choose section depth, such as `helicopter` (weekly tactical), `satellite` (LT/quarterly strategic), and `street` (daily/nudge ground-level). Programs may introduce additional values; `doctor --ids` validates only that the value is non-empty.

**Dependency date-margin inputs (RELO-W2.7a):** `Dependency` adds nullable `provider_forecast_ready_date: date`, `consumer_required_by_date: date`, `date_margin_calendar: str`, `date_margin_calendar_version: str`, `date_margin_timezone: str`, `date_margin_unit: str` and `date_margin_lag: int`. Absent values serialize as null; dates use ISO `YYYY-MM-DD`. Existing additive 1.x YAML and fact-revision history remain the only input surfaces; YAML load/save, fact sync, shim ingress and persisted projection preserve these fields. Malformed dates/types raise `ConfigError`; legacy `needed_by` remains only `planned_resolution_date`, never an inferred forecast or requirement.

`milestone_engine.assess_dependency_date_margin()` returns a frozen/slotted result with dependency ID, nullable integer `margin_days`, `status` (`buffer`, `no_buffer`, `breach`, `unknown`) and ordered reason codes. Only explicit `calendar_days` / version `"1"` / `UTC` / `days`, integer zero lag (not boolean) and `DependencyType.BLOCKS` compute `(consumer_required_by_date - provider_forecast_ready_date).days`, counting weekends. Missing/unsupported declarations or invalid injected assessment values produce unknown; no scheduler, duration float or nonzero-lag support is implied.

`milestones assess` reuses its selected dependency fact snapshot, adding report-level `dependency_date_margins` once per dependency with endpoints, relationship, comparison inputs and reasons. JSON adds `longest_dependency_chain_ids` and row `longest_dependency_chain`; legacy `critical_path*` keys remain compatibility names for node-count chain membership only. CSV appends `record_type`, `longest_dependency_chain` and `dependency_date_margin`, with each dependency entry encoded once as JSON in its own record. Human labels use longest dependency chain. Existing milestone health/scoring and authority precedence are unchanged.

**Milestone commitment revision history (RELO-W4.10a):** Assessment adds command-local `commitment_date_history` with retained accepted target_date/recorded_at/superseded_at/created_by/revision_id, preserving repeated dates and reversions. Read-only selected-program fact storage uses exact selected milestone natural keys and recorded_at<=the already-loaded fact snapshot's as_of, retaining superseded revisions and stored future supersession metadata. Missing DB/table yields no fabricated revisions without initialization; invalid existing storage fails. Human labels Commitment revisions, JSON adds an array and CSV appends its JSON encoding as the final column (blank for dependency records). Existing publication target/completion history, slip/health/confidence/reasoning and downstream shared consumers are unchanged. This is a separate recorded-time membership read, not atomic pinning or historical reconstruction of mutable metadata; concurrent backdated inserts may be visible. Scoring `--as-of` remains distinct.

**Shared milestone evidence qualification:** `assess_milestone_health()` returns UNKNOWN with confidence NONE, absent completion date and the existing unmeasured slip placeholder `0.5` for future/target-day milestones with no observed linked items. Explicit DEFERRED and existing past-due rules take precedence. `coverage_gap` also marks missing required links, and completion resolution refuses an incomplete linked set. Report summaries include UNKNOWN and the existing report gap emitter records actual assessment reasoning rather than a hardcoded past-due claim. Doctor and milestone CLI reuse this assessment; no new model, calibration or ProgramVerdict migration is implied.

The report milestone gap emitter continues best-effort after a write failure and logs a fixed warning without program, milestone or exception details. Log visibility depends on host configuration; the warning does not establish that the gap was recorded and does not add a report-validation warning.

Additional workstream-memory types live outside `models_v2.py` because they are persistence and reporting-adjacent rather than shared core program identity models:

- `src/core/workstream_registry.py` — `WorkstreamRegistryEntry`, `WorkstreamIssueSnapshotEntry`, `WorkstreamIssueSnapshot`
- `src/core/workstream_association_store.py` — `WorkstreamAssociationRecord`
- `src/core/models_v2.py` — `TeamsMeetingSeries`, `TeamsChat`, `ADOCoverageRequirement`, `WorkstreamSignalSources`

These types carry durable lifecycle metadata plus draft-time and confirm-time workstream↔ADO association provenance. `TeamsMeetingSeries`, `TeamsChat`, and `EmailThreadSource` carry the optional durable `series_id` / `thread_id` identifiers plus optional explicit `work_item_ids` sourced from `workstreams.yaml`. Those identifiers feed the direct Teams/email discovery + hydration path, while the explicit `work_item_ids` provide deterministic config-backed `WI:` binding for otherwise provider-only collaboration artifacts. The WorkIQ NL search path (`agency_bridge.py`) does **not** require `series_id` / `thread_id`; `m365_activation: complete` does not depend on those fields being populated.

`src/core/models_v2.py` also carries `KustoQuery`, whose Phase-1 loader-facing metadata now includes `catalog_source`, `validated_at`, `owner_alias`, `expected_cardinality`, and `kusto_no_safety`. Runtime-derived query telemetry such as `last_cycle_succeeded`, `last_error`, row-count history, and freshness/variance fields is populated from `gather_state.json` rather than authored config.

**Explicit scalar cardinality (RELO-W3.5a):** Existing `expected_cardinality: scalar_required` requires exactly one returned row before numeric history, hydration/SLO evaluation or KPI interpretation. A violation withholds authoritative output and reports query identity plus expected/actual cardinality through existing error/degradation state without appending an invalid value or erasing prior valid success/history. Valid zero and current numeric parsing remain compatible. Other cardinality modes and diagnostic table previews retain their behavior; this is not full definition/binding, aggregation, schema, cancellation or result-limit qualification.

**Declared result admission:** `KustoQuery` and report `KustoQuerySettings` carry optional frozen/slotted `KustoResultLimits`. KPI, golden-query, inline-program, report-config and gather-state reconstruction preserve the declaration; golden/inline/report bridges also preserve existing `expected_cardinality`. History identity includes declared limits and nondefault cardinality, invalidating prior validation lineage when either changes; undeclared `zero_ok` queries retain their existing identity. Actual client/executor enforcement is defined in §3.6, not inferred from loader validation or injected custom executors.

**Bound Kusto signal prose (RELO-W3.6b):** Direct gather and UIL reuse the same result formatter and SLO comparator for an admitted single-row bound metric. Prose uses the declared metric identity, normalized numeric value, optional unit and optional SLO verdict; unrelated row fields cannot become bound-metric prose. Missing target or comparison yields a measurement without an invented verdict. Existing invalid-result/cardinality admission remains ahead of signal generation. Direct signal identity, source time, confidence, scope and metadata are unchanged; raw rows remain available to existing extraction/diagnostic consumers. Unbound diagnostic-table previews and full typed table/time-series interpretation remain outside this bounded convergence.

### 2.8a Hygiene, Signal-Source, and Proposal Models

Additional V2 workflow models in `src/core/models_v2.py` capture the Wave A/D maturity surfaces:

```python
@dataclass(frozen=True, slots=True)
class WorkstreamSignalSources:
    workiq_keywords: tuple[str, ...] = ()
    workiq_exclude_keywords: tuple[str, ...] = ()
    kusto_query_ids: tuple[str, ...] = ()
    sharepoint_paths: tuple[str, ...] = ()    # engms_pages.yaml entry IDs (SP-2)
    engms_paths: tuple[str, ...] = ()         # eng.ms page IDs (same format, different host)

@dataclass(frozen=True, slots=True)
class HygieneItem:
    work_item_id: int
    missing_fields: tuple[str, ...]
    freshness_business_days: int
    workstream_id: str | None

@dataclass(frozen=True, slots=True)
class HygieneCoverageAlert:
    recipient_alias: str
    recipient_email: str
    recipient_display_name: str
    total_items: int
    items_missing_multiple_fields: int
    required_fields: tuple[str, ...]
    observed_ratio: float
    threshold_ratio: float
    summary_text: str
    confidence: Confidence

class SectionRevisionStatus(EnumParserMixin, str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    ACCEPTED_MODIFIED = "accepted_modified"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"

@dataclass(frozen=True, slots=True)
class SectionEvidenceBrief:
    section_id: str
    ado_delta_summary: str
    new_items: tuple[int, ...]
    closed_items: tuple[int, ...]
    risk_changed_items: tuple[int, ...]
    eta_changed_items: tuple[int, ...]
    top_signals: tuple[str, ...]
    stale_claims: tuple[str, ...]
    vitality_summary: str
    confidence: Confidence
    kpi_summary: str | None

@dataclass(frozen=True, slots=True)
class SectionRevisionProposal:
    proposal_id: str
    edition_id: str
    issue_number: int
    section_id: str
    current_text: str
    proposed_text: str | None
    evidence_brief: SectionEvidenceBrief
    status: SectionRevisionStatus
    generated_at: datetime
    resolved_at: datetime | None = None
    accepted_text: str | None = None
    rejection_reason: str | None = None
    source_hash: str | None = None
    ai_model_used: str | None = None
    ai_cost_usd: float | None = None
```

FullHygieneArtifacts carries the rendered N-section heat-map surface for `vertex nudge`. The full-hygiene engine is **data-driven**: sections, their candidate sources, stale thresholds, templates, cooldown, audience policy, and action-due policy are declared in per-edition `full_hygiene` config (`NudgeConfig`/`NudgeSectionSpec`/`NudgeSectionCriteria` in `src/core/nudge_models.py`; loaded/validated by `src/core/nudge_config.py`) — there is no hardcoded three-section model. Each `FullHygieneRow` is annotated with `has_valid_target_date`, `has_risk_assessment`, `has_recent_comment`, `comment_has_status_keyword`, and `is_ready`. Sections deduplicate earlier→later so an item appears once. `is_overdue` surfaces when the item's ID appears in `ado_live_state` with "OVERDUE" or "no ETA". The three comment signals (`has_recent_comment`/`comment_has_status_keyword`/`is_ready`) are **tri-state `bool | None`**: `None` means "not evaluated" (comment-fetch budget overflow or API failure) and is never rendered as a hygiene failure. The generated EML is marked `X-Unsent: 1` — it is a draft artifact written to `programs/{program_id}/nudge/drafts/{run_id}.eml`, never sent mail; a human reviews and forwards it. Milestone-linked section deadlines and `[Action DUE …]` subject context resolve via `resolve_sections(config, ProgramReality.load(...))`. Audience policy is enforced before a sendable draft is written, and `vertex nudge --approve-draft <draft-ref>` persists operator approval keyed to the draft content hash when the audience policy requires it. Per-item cooldown is anchored to the attested/imported send recorded by `vertex nudge --mark-sent <draft-ref> [--sent-at <iso>]` or `vertex nudge --import-sent <published-ref> [--sent-at <iso>]`, not to draft generation. Every run appends an audit event to `programs/{program_id}/nudge/nudge_audit.jsonl` (append-only JSONL, ISO-8601). State is persisted to `programs/{program_id}/nudge/nudge_state.json` at schema 1.2 (`item:<id> -> {triggered_at,origin,run_id}`; the reader still accepts legacy bare-numeric or bare-string entries). `--mark-sent` copies the EML from `drafts/` to `published_eml/`, verifies any required draft approval, updates cooldown state, and records publication metadata in `published_eml/index.json` at schema 1.1 (`content_hash`, audience manifest, item IDs, claimed/marked timestamps). `--import-sent` reconstructs the same lifecycle metadata for historical sent EMLs already present under `published_eml/`. Nudge fact writes use `append_nudge_event()` with `event.nudge.generated`, `event.nudge.draft_approved`, `event.nudge.sent_attested`, and `event.nudge.sent_imported`. `--list-drafts` lists available drafts. All nudge paths are derived from `get_nudge_paths(program_id)` in `src/core/edition_resolver.py`. `SectionRevisionProposal` records accepts and `ACCEPTED_MODIFIED` edits so confirm-time archival preserves the accepted narrative text.

### 2.8b Full Hygiene Models

```python
@dataclass(frozen=True, slots=True)
class FullHygieneRow:
    work_item_id: int; title: str; title_original: str; item_url: str
    item_type: str; owner_alias: str | None; owner_email: str | None
    workstream_id: str | None; workstream_name: str | None
    has_valid_target_date: bool; has_committed: bool
    has_risk_assessment: bool; risk_is_on_track: bool
    has_risk_reason: bool | None  # None = N/A (risk is on track)
    has_recent_comment: bool | None  # None = not evaluated (budget/API)
    comment_has_status_keyword: bool | None  # None = not evaluated
    is_ready: bool | None  # None = not evaluated
    stale_business_days: int; is_overdue: bool

@dataclass(frozen=True, slots=True)
class FullHygieneWorkstreamGroup:
    workstream_id: str | None; workstream_name: str | None
    workstream_owner_alias: str | None; workstream_owner_email: str | None
    rows: tuple[FullHygieneRow, ...]

@dataclass(frozen=True, slots=True)
class FullHygieneSection:
    label: str  # section letter (e.g. "A", "B", "C"), data-driven
    title: str; stale_threshold_days: int
    groups: tuple[FullHygieneWorkstreamGroup, ...]
    total_count: int; stale_count: int; ready_count: int

@dataclass(frozen=True, slots=True)
class FullHygieneArtifacts:
    sections: tuple[FullHygieneSection, ...]
    recipient: str; generated_at: datetime
    eml_paths: tuple[Path, ...]
    using_snapshot_fallback: bool; ai_titles_compressed: int
```

`generate_full_hygiene_nudges()` produces an N-section heat-map email whose sections are fully declared by per-edition `full_hygiene` config. Each section's `criteria.source` is one of `registry` (hydrate the workstream registry's `key_ado_items` via a direct batch fetch — zero WIQL calls), `tag` (one WIQL query per section over the program's `area_paths`), or `area_path` (one WIQL query over `area_path_filter`). Sections deduplicate earlier→later so an item appears once. WIQL results are hydrated in batches of `NUDGE_BATCH_SIZE` (200) via `src/core/nudge_query.py`. Each row carries the hygiene signals listed above plus a compressed title. Title compression optionally uses the AI layer (`FallbackStructuredClient`) with a JSON cache at `programs/{program_id}/nudge/title_cache.json`; falls back to word-boundary truncation at 50 chars. Before the EML is written, the resolved recipient set is filtered through `audience_policy` (allowed domains, opt-out set, unresolved-owner behavior, max-recipient cap, `to` vs `bcc` delivery mode). The generated EML is written to `programs/{program_id}/nudge/drafts/{run_id}.eml` and marked `X-Unsent: 1` (draft, never sent). Draft files are pruned to the 20 most recent (`NUDGE_DRAFT_RETAIN`). `vertex nudge --mark-sent <draft-ref> [--sent-at <iso>]` promotes a draft to `nudge/published_eml/` as a human-attested send record and starts cooldown at attested send time via the schema-1.2 state store. Per-section `stale_business_days` and the per-program `comment_fetch_limit` are edition-configured; legacy `--stale-a/b/c` CLI overrides are honored via a backwards-compat shim (`_parse_legacy_shim`) but are deprecated in favor of per-section config. **Exit codes:** 0 success/dry-run/no-items/audit/reset; 2 usage/config/auth/state/lock/EML failure; 3 degraded EML (a `query_error` or any comment-fetch errors). `vertex doctor --nudge` runs the legacy NQ checks plus the `NQD-*` governance checks in `src/commands/doctor_checks/nudge_checks.py`; `vertex fleet` surfaces a per-program nudge summary (`FleetNudgeSummary`).

### 2.9 Vitality Models

```python
@dataclass(frozen=True, slots=True)
class VitalityScore:
    work_item_id: int; owner_alias: str | None; workstream_id: str | None
    freshness_days: int | None; freshness_grade: Literal["green", "amber", "red"]
    richness_score: int; richness_missing: tuple[str, ...]
    leakage_events: int; composite_score: int
    suggested_update: str | None

@dataclass(frozen=True, slots=True)
class VitalityAggregate:
    scope_id: str; scope_type: Literal["owner", "workstream"]
    total_items: int; fresh_items: int; avg_richness: float
    total_leakage: int; composite_score: int
    trend: Literal["improving", "stable", "worsening"] | None
```

### 2.10a Context Maturity Models (`src/core/program_context.py`, `src/core/context_snapshot_store.py`, `src/core/context_gap_store.py`)

```python
class MaturityLevel(int, Enum):
    L0 = 0  # Skeleton
    L1 = 1  # Structural
    L2 = 2  # Operational
    L3 = 3  # Intelligent
    L4 = 4  # Self-Sustaining

@dataclass(frozen=True, slots=True)
class StalenessFlag:
    file: str             # e.g. "program.yaml"
    field: str            # e.g. "last_reviewed_date"
    entity_id: str | None # workstream/milestone ID if applicable
    last_reviewed_date: date | None
    days_stale: int | None # unknown review age, not zero
    warn_threshold: int
    block_threshold: int | None
    severity: Literal["warn", "block", "ok"]

@dataclass(frozen=True, slots=True)
class InvariantViolation:
    code: str             # e.g. "WS-01", "MS-02", "KB-03"
    severity: InvariantSeverity  # ERROR | WARNING
    detail: str

@dataclass(frozen=True, slots=True)
class ProgramContext:
    program_id: str
    maturity_level: MaturityLevel
    invariant_violations: tuple[InvariantViolation, ...]
    staleness_flags: tuple[StalenessFlag, ...]  # only non-ok entries

@dataclass(frozen=True, slots=True)
class ContextSnapshot:
    schema_version: str          # "1.0"
    program_id: str; edition: str; issue_number: int
    confirmed_at: datetime
    milestones: tuple[dict, ...]  # serialized Milestone snapshots
    risks: tuple[dict, ...]       # serialized RiskEntry snapshots
    workstreams: tuple[dict, ...]  # serialized Workstream snapshots
    decisions: tuple[dict, ...]   # serialized DecisionEntry snapshots
    plane1_change_count_since_prior: int  # Plane 1 changes since prior confirm
    context_maturity_level: int = 0  # MaturityLevel.value

@dataclass(frozen=True, slots=True)
class ContextGapRecord:
    ts: datetime; feature: str; program: str
    lane: str | None; field: str
    severity: str; message: str
    impact_estimate: str | None = None
    # Ranked view:
    count: int = 1  # occurrence count after deduplication
```

**`load_program_context(program_id, programs_root, raise_on_error=True) -> ProgramContext`**

Compiled once per operation. Evaluates all 21 invariants across the 20 Plane 1 files and returns a frozen `ProgramContext`. Staleness flags are only appended for entries where `severity != "ok"`.

**Context-review containment (RELO-W0.15d):** Within the existing file/entity review coverage, absent, unparseable or future review dates emit a warning with `days_stale=None`, never a fabricated age or renewed review. Absent optional files are not manufactured into review obligations. Existing inclusive warning/block thresholds and decision `review_by` handling remain unchanged. Unknown reviews also produce informational context gaps; doctor displays the unknown age explicitly. These compiled observations introduce no new persistent gap write.

Maturity promotion is sequential: ERROR invariants/no workstreams remain L0; earlier L2 blockers or blocking staleness cap the current implementation at L1; otherwise unknown review dates cap it at L2. Later source/changelog/snapshot conditions cannot override those blockers. Existing source-recency criteria, numeric levels and implementation names (`MaturityLevel`, Skeleton/Structural/Operational/Intelligent/Self-Sustaining) remain compatibility behavior, not proof of reviewed context or a new qualification floor. Their mismatch with the canonical ladder above is explicitly deferred to Re-Vertex W08 reconciliation. The AI/autonomy `maturity-check` command is a separate surface, not this compiled-context assessment.

### 2.10 Claim Models

```python
@dataclass(frozen=True, slots=True)
class ClaimEntry:
    id: str; program_id: str; edition_id: str; issue_number: int
    workstream_id: str | None; text: str
    entity_refs: tuple[str, ...]; claim_date: date
    owner_alias: str | None; due_date: date | None
    status: Literal["open"] = "open"

@dataclass(frozen=True, slots=True)
class DecisionAsk:
    id: str; program_id: str; edition_id: str; issue_number: int
    text: str; entity_refs: tuple[str, ...]; ask_date: date
    owner_alias: str | None
    status: Literal["open", "resolved", "deferred"]
    resolution: str | None

@dataclass(frozen=True, slots=True)
class ClaimStatusUpdate:
    record_type: Literal["status_update"] = "status_update"
    claim_id: str; new_status: Literal["open", "met", "contradicted", "stale"]
    updated_at: datetime; updated_by: str; note: str | None
```

### 2.11 View Models (`src/core/view_models.py`)

Render-ready dataclasses consumed by Jinja2 templates:

| Type | Key Fields |
|------|-----------|
| `HealthSummary` | `overall_risk`, `high_count`, `medium_count`, `low_count`, `done_count`, `total_count`, `delta_direction`, `trajectory`, `bluf`, `risk_load`, `read_time_minutes` |
| `Top3Item` | `item_type` ("risk"\|"ask"\|"win"), `text`, `owner`, `ado_link`, `anchor`, `by_date` |
| `WorkstreamData` | `section_id`, `title`, `blurb`, `items`, `citations`, `risk`, `review_state`, `kpi_tiles`, `note`, `workstream_id`, `next_step` (High dimensions only) |
| `MilestoneSummaryRow` | `name`, `status`, `target_date_label`, `target_year`, `owner_alias`, `owner_name`, `observed_completion_date` (recorded history only), `sentence`, `detail` |
| `ScorecardData` | `scorecard_name`, `dimensions` |
| `EditionMeta` | `edition`, `issue_number`, `generated_at`, `ado_data_as_of`, `manifest_id`, `qg_status` |
| `AdoVitalitySectionData` | `items_updated`, `items_total`, `updated_percentage`, `freshness_average_days`, `freshness_known_items`, `leakage_events`, `best_documented_*`, `trend_*` |
| `ContinuityRenderData` | `brand_header_url`, `brand_name`, `cadence_note`, `scorecard_bands[]`, `chapters[]`, `jump_links[]`, `edition_intro` |

---

### 2.12 Run evidence, verdict, actuation and governed-learning models

Fields shown in code blocks are implemented. Items tagged `open:` are required target fields or records owned by that work package. PRD §18 INV-RELO-* invariants reference these models.

#### Source scope, evidence binding and run evidence snapshot (`src/core/models.py`)

```python
@dataclass(frozen=True, slots=True)
class SourceScopeContract:
    query_id: str
    scope_id: str
    query_hash: str

@dataclass(frozen=True, slots=True)
class EvidenceBinding:
    fact_revision_id: str
    entity_refs: tuple[str, ...]

@dataclass(frozen=True, slots=True)
class RunEvidenceSnapshot:
    program_id: str
    fact_snapshot_id: str
    fact_content_sha256: str
    as_of: datetime                      # transaction time of the pinned ProgramFactSnapshot
    valid_at: datetime                   # valid time of the pinned ProgramFactSnapshot
    gather_run_id: str | None
    gather_run_hash: str | None
    source_scopes: tuple[SourceScopeContract, ...]
    binding_declarations: tuple[EvidenceBinding, ...]
    fetched_item_ids: tuple[int, ...]
    report_snapshot_hash: str
    config_hash: str
    sha256: str
    effective_family_modes: tuple[tuple[str, str], ...] = ()
    source_scope_sha256: str = ""
    binding_set_sha256: str = ""
    selector_sha256: str = ""
    schema_version: str = "run-evidence-capture.v2"
    capture_state: str = "unqualified_capture"
    limitations: tuple[str, ...] = (...)  # fixed, digest-bound unqualified-capture limitations
```

- `RunEvidenceSnapshot` is an envelope over the pinned `ProgramFactSnapshot` (`src/core/program_fact_store.py`), not a new snapshot store. It is retained in existing manifest metadata and validated by `src/core/manifest_writer.py` `validate_run_evidence_snapshot`. A property the pin lacks is added by extending the existing snapshot-pin schema; a new persistent store requires an ADR proving extension is impossible.
- Qualified contract (open: RELO-W2.8): `SourceScopeContract` becomes an immutable configuration-derived record carrying contract, config, capability, principal and privacy versions, source universe, time horizon, budgets, required fields/content, freshness and required/vision classification. `EvidenceBinding` adds source record/version, program and entity candidates, chosen entity, binding method/version, confidence, review state, source ACL/classification, evidence refs and supersession. The qualified envelope adds run ID, checkpoint and coverage refs, accepted binding IDs, entity-registry/config/policy versions, per-source data `as_of`, maximum inter-source skew, conflicts/gaps and authorization profile. Until then `capture_state` remains `unqualified_capture`.
- Temporal-coherence envelope (open: RELO-W2.8): each artifact class declares maximum inter-source skew, maximum evidence age by materiality (a material claim tolerates less staleness than background context), required consistent `as_of` and `valid_at`, behavior for corrections arriving after the snapshot, and automatic invalidation or retraction when a material source changes after release. Release is blocked, or the artifact marked `partial`, naming the offending source and its age, when required evidence falls outside the envelope. Recording skew without blocking does not satisfy this contract.

#### Source coverage record (RELO-W2.4, RELO-W2.5)

Persisted under the existing gather manifest and cockpit projection; it is not an editable source registry.

```python
@dataclass(frozen=True, slots=True)
class SourceCoverageRecord:
    schema_version: str
    program_id: str
    run_id: str
    source_role: str
    provider: str
    source_scope_contract_id: str
    source_scope_hash: str
    tenant_account: str
    principal_id: str
    provider_capability_version: str
    required: bool
    configured: bool
    permission_status: str
    enumeration_status: str
    page_count: int
    terminal_cursor_observed: bool
    exact_targets_expected: int
    exact_targets_observed: int
    records_discovered: int
    records_hydrated: int
    records_quarantined: int
    checkpoint_before: str | None
    checkpoint_after: str | None
    data_as_of: datetime | None
    truncated: bool
    budget_exhausted: bool
    errors: tuple[SourceError, ...]
    unavailable_reason: str | None
    waiver_id: str | None
    waiver_expires_at: datetime | None
    recorded_at: datetime
    record_checksum: str
```

#### Context manifest (`src/core/context_compiler.py`)

```python
@dataclass(frozen=True, slots=True)
class ContextManifest:                   # CONTEXT_MANIFEST_SCHEMA_VERSION = "1"
    schema_version: str
    program_id: str
    feature: str
    prompt_version: str
    policy_version: str
    tokenizer_id: str
    model_deployment: str | None
    included_evidence_ids: tuple[str, ...]
    excluded: tuple[ExcludedSpan, ...]
    source_distribution: Mapping[str, int]
    token_estimate_total: int
    reserved_tokens: int
    truncated: bool
    classification: str
    compile_ms: float
    cache_key: str
    context_hash: str
    compiled_at: datetime
    selection_identity: str = UNVERIFIED
```

Manifests are content-addressed at `programs/<program_id>/runtime/context_manifests/<context_hash>.json` (`context_manifest_path`), currently written best-effort. Schema V2 (open: RELO-W1.6) adds deployment-chain fingerprint, response-schema and validator versions, rendered-token total, provenance groups after dedupe, policy-resolved source quotas, evidence-gap IDs, persistence status, request/task class, release-audit link, run-evidence snapshot ID and authorized evidence subset, and tenant/principal/audience-authorization profile. Enforce mode requires V2; persistence failure blocks release rather than logging a warning.

#### Tier decision record (`src/core/measurement_store.py`)

```python
@dataclass(frozen=True, slots=True)
class TierDecisionRecord:
    schema_version: str
    program_id: str
    edition_id: str | None
    run_id: str
    feature: str
    chosen_tier: str                     # src/ai/tiered_router.py Tier: deterministic | local | frontier | cache | none
    outcome: str                         # RouteOutcome
    confidence: float | None
    frontier_eligible: bool
    frontier_called: bool
    cache_hit: bool
    policy_version: str
    model_version: str | None
    deployment_id: str | None
    context_hash: str | None
    latency_ms: float | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    execution_mode: str
    recorded_at: str
    execution_class: str | None = None   # src/core/execution_taxonomy.py ExecutionClass
```

Serialization adds `record_checksum`. V2 (open: RELO-W1.9) adds task class, a `remote_economy` routing tier distinct from `frontier`, cache-key prefix, local router/index version, model/deployment chain, reserved and actual cost, latency by tier, prompt/schema/validator versions, released-or-fallback, and durable-append outcome with a measurement-sink health reference. `make_tier_decision_sink` must stop hardcoding `frontier_eligible=False` and leaving context, token, cost and latency fields `None`; records missing those fields are excluded from certified avoidance denominators.

#### Actuation intent and receipts (`src/core/ledger/durable_outbox_store.py`, `src/core/actuation_approval_store.py`)

The actuation intent is the outbox row plus its admission, approval, reservation and receipt rows in the existing actuation outbox database.

| Intent field | Realized by |
|---|---|
| Unique intent ID, distinct from the semantic effect key | `outbox_admissions.intent_id`; `outbox_approvals.intent_id` |
| Semantic effect key and first binding | `outbox_admissions.semantic_effect_key`; `outbox_effects`; `operation_capabilities.semantic_effect_key()` |
| Provider request (idempotency) key | `operation_capabilities.provider_request_key()` |
| Operation type and version | `outbox_admissions.operation` (for example `create_task.v1`), resolved by `lookup_capability()` |
| Target identity and desired effect | `outbox_admissions.target_identity`, `desired_effect_hash`, `payload_sha256`, `causal_occurrence_id` |
| Approval ID, revision, policy, expiry, revocation | `outbox_approvals`; `outbox_current_approvals` |
| Evidence freshness and snapshot | `outbox_approvals.evidence_snapshot_id`, `evidence_expires_at` |
| Blast radius and rate | `outbox_admissions.blast_radius`, `rate_key`, `rate_limit`; `outbox_rate_reservations` |
| Precondition revision/state | `outbox_admissions.expected_revision`, `expected_state` |
| Remote marker | `outbox_marker_reservations` |
| State and fencing token | `outbox.status`, `lease_owner`, `lease_fencing_token`, `lease_expires_at` |
| Attempt count and last error | `outbox.attempt_count`, `failure_reason` |
| Terminal receipt | `outbox_success_receipts`, `outbox_reconciliation_receipts`, append-only `outbox_state_receipts` |
| Compensation state | `outbox.status = compensation_required` |

Open (RELO-W5.5): separate dispatch and reconcile attempt counts, an execution principal distinct from the approver principal, and a run-evidence snapshot reference on every intent (PRD INV-RELO-19). Schema changes are additive.

#### Workflow intent (open: RELO-W5.10)

A multi-effect workflow extends the `durable_outbox_store` schema with a parent/child relation; it is not an independent workflow store.

```text
WorkflowIntent
  workflow_intent_id
  causal_occurrence_id        # shared with semantic_effect_key
  canonical_semantic_payload
  approval_binding + revocation/supersession state
  required_child_effects[]    # each -> actuation intent + receipt ref
  optional_child_effects[]
  completion_state            # pending | partial | compensating | escalated | complete | failed
  compensation_policy         # per child effect class
  recovery_cursor             # last child whose outcome is durably known
```

A workflow is `complete` only when every required child holds a terminal receipt. Required tests: schema migration while effects are outstanding, and recovery after a crash between child completions.

#### Program verdict (`src/core/program_verdict.py`)

```python
@dataclass(frozen=True, slots=True)
class ProgramVerdict:                    # schema_version "program-verdict.v1"
    schema_version: str
    engine_version: str
    policy_version: str
    program_id: str
    snapshot_id: str
    as_of: datetime
    valid_until: datetime | None
    health: RiskLevel
    schedule_risk: RiskLevel
    confidence: Confidence
    completion_phase: str
    reasons: tuple[VerdictReason, ...]           # VerdictReason(code, entity_refs)
    contradictions: tuple[RealityConflict, ...]  # src/core/program_reality.py
    evidence_gaps: tuple[VerdictReason, ...]
    leadership_asks: tuple[LeadershipAsk, ...]   # text, entity_refs, missing_fields, owner_alias, evidence_refs
    source_refs: tuple[str, ...]
    override_refs: tuple[str, ...]
    affected_entity_refs: tuple[str, ...]
    horizon_refs: tuple[str, ...]
```

`ProgramVerdict` is a projection over `ProgramReality` bound to a `RunEvidenceSnapshot`, never a second editable health record. It is retained as a `ProgramVerdictObservation` (observe mode, inputs and verdict hashes).

#### Lifecycle records (open: RELO-W4.9)

Risk, dependency, decision, action, claim, mitigation, escalation and stakeholder-intervention records use stable identity plus immutable revisions and typed state-transition events. Evidence and outcomes attach to revisions and never mutate identity. Every transition records prior and new state, snapshot, actor/policy, evidence, reason, timestamp and resulting obligations.

#### Operation capability (`src/core/operation_capabilities.py`)

```python
class EffectClass(str, Enum):
    CREATE = "create"
    APPEND = "append"
    MUTATE = "mutate"

@dataclass(frozen=True, slots=True)
class OperationCapability:
    operation: str                       # versioned, e.g. "create_task.v1"
    effect_class: EffectClass
    supports_remote_marker: bool
    reconcilable: bool
    compensable: bool
    max_blast_radius: int
    dispatchable: bool = False
    compensation_operation: str | None = None
    marker_strategy: Literal["ado_tag_or_custom_field", "hidden_comment"] | None = None

@dataclass(frozen=True, slots=True)
class CapabilityRefusal:
    operation: str
    reason: Literal["unknown_capability"] = "unknown_capability"
```

`OPERATION_CAPABILITIES` is the registry; an unregistered operation receives `CapabilityRefusal`, never a default. The full contract (open: RELO-W5.8) adds principal and scopes, native idempotency, semantic dedupe window, marker read-back behavior, consistency bound, precondition/compare-and-set support, error taxonomy, safe-retry predicate and receipt evidence. Retry stays disabled for an operation until its contract is approved.

#### Feedback telemetry and governed proposals (`src/core/governed_feedback_lifecycle.py`)

```python
@dataclass(frozen=True, slots=True)
class FeedbackTelemetry:
    observation_id: str
    program_id: str
    kind: FeedbackKind                   # generated_to_final_diff, verdict/risk override, binding/owner/date/category correction, ...
    target_type: str
    target_id: str
    evidence_refs: tuple[str, ...]       # non-empty
    before_value: FeedbackValue          # sha256+length | excerpt (≤240 chars, not RESTRICTED) | enum | integer | number | boolean | redacted
    after_value: FeedbackValue
    reason: str                          # ≤500 chars
    actor_role: str
    snapshot_ref: str
    privacy_class: FeedbackPrivacyClass  # public | internal | restricted
    retention_class: FeedbackRetentionClass  # issue_cycle | short | governed
    approved_by: str
    approved_at: datetime
    approval_ref: str
    observed_at: datetime
    schema_version: str
```

`GovernedFeedbackProposal` is the improvement proposal: `proposal_id`, `program_id`, `subject`, `version`, `parent_proposal_id`, `kind` (`ProposalKind`: rule, prompt, example, index, threshold), `target`, `proposed_value`, `observation_ids`, `owner`, `evidence_refs`, `reason`, privacy and retention classes, `status` (`ProposalStatus`: proposed → evaluating → awaiting_approval → approved → shadow → active, or rejected, expired, superseded, rolled_back), `evaluations` (`FeedbackEvaluation` of kind privacy, contamination, development, frozen_holdout or shadow, with dataset hash and slice results), and a digest-bound `FeedbackApproval` carrying expiry, kill switch, rollback version and rollback plan.

#### Knowledge candidate (`src/core/knowledge_candidate_store.py`)

```python
@dataclass(frozen=True, slots=True)
class KnowledgeCandidate:
    candidate_id: str
    scope: str
    proposed_claim: ProposedKnowledgeClaim   # subject, predicate, value, valid_from, valid_until
    proposed_confidence: str
    source_ref: SourceRef
    pipeline: str
    extraction_confidence: float
    entity_resolution: tuple[KnowledgeCandidateEntityResolution, ...]
    dedupe_key: str
    source_document_key: str
    corroborating_refs: tuple[SourceRef, ...]
    batch_id: str
    created_at: datetime | None = None
    knowledge_class: str | None = None
    requires_authorized_review: bool = False
```

Review outcomes are `KnowledgeCandidateDecisionRecord`s (review validity, resulting claim ID, actor principal); accepted values become knowledge-claim revisions (`src/core/knowledge_claim_store.py`). Candidates retain optional owner, sensitivity, affected consumers and staleness days; legacy defaults are unknown owner/sensitivity, no declared consumers and unknown staleness. Triage shows source/date, competing IDs and validity/staleness, and refuses batch approval when a candidate clashes with any pending or stored value for its exact final write key. The reviewed subject is reused for writing. `knowledge show` preserves baseline selection and prints expired/competing claims separately with source/date. Unknown legacy sensitivity stays visible; malformed/null sensitivity warns and doctor lists unknown or restricted entries. Issue-text filtering is deferred; competing values remain side by side.

#### Policy exemption (open: RELO-W1.10)

An exemption is a durable, versioned record, not a boolean flag: exemption ID, exact program/feature/task/call-site scope, requirement exempted, reason, evidence, owner, approvers, safe fallback, creation and expiry timestamps, review cadence, maximum renewals, terminal action and audit-event references.

- It cannot waive privacy, injection isolation, output validation, authorization, durable telemetry, cost reservation or actuation safety.
- An AI-boundary exemption requires the accountable DRI and the AI safety approver; an implementer cannot approve their own exemption.
- Default maximum duration is 30 days with at most one evidence-backed renewal; no exemption survives a phase exit without explicit reapproval.
- Expiry restores the compliant default or returns typed `UNAVAILABLE`; it never silently renews or promotes the exempt path.
- The cockpit lists active, expiring, expired and over-renewed exemptions.


### 2.13 Editorial-newsletter models (`src/core/magazine/models.py`)

The magazine model is a frozen, slotted, schema-versioned record family. Core enums are `EvidenceLabel` (`measured`, `reported`, `estimated`), `TextOrigin` (`authored`, `fact`, `reference`, `generated`) and `RenderMode` (`issue`, `reference_comparison`). Reference-comparison artifacts can be normalized and inspected but cannot become a release.

`EditionConfig` contains the site/list, audiences, page metadata, intro, sections, static lines, About groups, labels, evidence-label wording, palette, typography, packet-email fields, editorial literals, identifier-format selection and adoption labels. `PageConfig` includes a per-edition `file_name` template and a bounded title web part template; `page.description` and `page.description_policy` are removed and old edition files carrying them fail load explicitly. `TitleWebPartTemplate` permits only title, topic, banner URL and banner alt substitutions. `BannerConfig` requires `url`, `alt`, `site_id`, `web_id`, `list_id` and `unique_id`; the latter four are GUIDs, retained in both title-web-part properties and image-source metadata. Group links and static-line URLs are nullable. `ActionLink.text_decoration` accepts `none` or null. `PaletteConfig` additionally accepts nullable `text_primary`, `text_secondary` and `surface`; current secondary-text and surface rendering falls back to the established gray status pair when absent. `StoryItem`, `PracticeItem` and `UpdateItem` are the only item kinds, and each may carry `facts: tuple[ItemFact, ...]` for inline `{{fact:<id>}}` evidence rendering. Story summaries, status, kind fields, captions and CTAs; practice summaries, steps, help and CTAs; and update summaries support that token. Unknown fact IDs fail rendering instead of surviving as authored placeholders. `IssuePlan` binds issue, target date and section slots plus `about_latest`. `ResolvedItem` adds the placement, resolved owner/contact/help person and reference-token map to one item; `ResolvedIssue` contains the resolved items and registry slice. Edition-level static lines and footer text resolve `{{person:<id>}}` references from the same registry slice.

Person resolution strips one trailing parenthesized display-name qualifier for rendering while retaining the canonical registry entity. Fact dates remain ISO `date` values in models and payloads but render as abbreviated month and day. An `about_latest` update item may have no regular section slot: resolution adds it with `Placement("about:<group>", issue)`. The item must belong to that configured group, be an update and remain subject to the same packet, reply and Owner-approval contracts. Unknown item IDs preserve the established unplaced-item `ValueError`; they are not surfaced as an unrelated configuration read failure.

`PageIdentity`, `PagePin`, `RenderManifest` and `RenderArtifacts` bind provider target and deterministic output. `GateResult(gate_id, passed, diagnostics)` is the shared renderer contract. Every persisted record carries `schema_version`; readers reject unknown major versions. IDs and paths are validated before I/O and remain below the selected `programs/<program>/magazine/` root.

### 2.13a Editorial-newsletter paths, authoring and receipt state

`magazine/paths.py` resolves program, magazine, edition and issue roots after links and junctions, rejects traversal and Windows-reserved identifiers, and confines targets below the selected magazine root. `resolve_ingress_file()` validates an existing regular file, a caller-supplied maximum byte count and malformed or non-object JSON before an operator-selected readback is copied or parsed. No state or lease is opened before containment succeeds.

`run_lint()` executes authoring gates in preview mode, where MG-2 is reported as pending but every other gate remains enforced. It writes `issues/issue_NNN/lint/proposals.yaml` with bounded paths, offsets and context for number-to-fact, registry-name-to-placeholder and typed evidence-label fixes. Proposals never invent a source or locator. Preview rendering is non-issuing: it writes no save script, intent or external receipt. One lifecycle function derives the per-item and issue trail from the complete append-only record set: plans, items, lint, packets, replies, Owner approvals, renders, reads, pin epochs, intents, observations, QA, releases, send attempts, intake and metrics. `status`, doctor, approval and send consume that derivation and do not maintain independent state.

ADR-0026 supersedes the conflicted portions of ADR-0025. Version 3 records are refused when they do not carry the required schema and record discriminators; pre-v3 records are not migrated. Rows are append-only and a `SaveIntent` binds operation, the human-confirmed principal, exact page identity, positive pin epoch, expected version, field hashes, payload fingerprint, render digest, short expiry and approval identity. Agent reads return identity, provider versions, publication state, bounded field hashes and analytics through `src/core/magazine/reads.py`; page bodies come only from the human-run save download. **C35-20/C35-21:** the agent runner accepts Atom XML from v1 REST navigation and normalizes it to the same typed summary as console JSON. D1 has no console-comparison qualification: it passes when the live agent read succeeds and the XML/JSON parity unit test passes. Page observations and the save script use the same normalized field model. `page_layout_type` is a separate observation field, outside the six hashes; it must already be `Article` before a save, and exactly `Article` after save, at check, at publish and at send. The save script never sets it. A matching pin starts a new epoch; stale epochs, `fail` and `no_change` cannot authorize a save. The script can discard once after its own checkout and before a save request is sent or rejected, only if the last pre-save check still matches; after a save is sent or rejected it never discards. A recorded failed download closes the intent; an unrecorded uncertain save stays open until a fresh pin reconciles it or the Owner runs `approve --abandon-save`.

Owner packets are `.eml` files with revision, placement and reply-code bindings. `replies.jsonl` is append-only and each row carries the required excerpt plus packet, item revision, owner and digest bindings. `approve --stage save` records an explicit Owner decision in `approvals.jsonl`; `attest` is removed. Doctor reports open or expired intents, stale replies, unconfirmed replies, incomplete setup and retention candidates. Excerpts older than 14 days and packets or browser outputs older than 90 days are reported for purge; no screenshot files participate in approval or retention. `src/core/magazine/replies.py` and `src/commands/magazine_authoring.py` own the reply and approval admission surfaces, and release-route CLI reachability is contract-tested.

Read-only SharePoint analytics use the drive-item `analytics/allTime` and `getActivitiesByInterval` routes. Provider action counts and actor counts map to complete daily view/unique rows and a lifetime unique value. Publication day is excluded from view sums, daily uniques are never summed, incomplete windows remain unknown, and the first verified publication time is the anchor retained across corrections. Analytics observations may be taken while a newer draft exists because metrics do not compare page content.

For `publication: manual`, metrics require a matching pin whose latest published version is a positive major SitePage version and whose current version is that major or a minor draft on the same major; otherwise the operator takes a fresh pin. AC-M2 fixes the manual publication anchor at the first pin: it records that published version and its publication time, never a draft observation time, and remains unchanged after a republish. The read selects the published version from the full history before the bounded version list; its time comes only from the matching history row, and a missing match refuses metrics even if the provider supplied a timestamp. Manual issues expose metrics only, without a save or release approval, release record or send. Packet tile captions bind the resolved reader-visible text; tokenless captions retain their prior digest.

## §3 ADO Client

> **UIL note (2026-06-02):** The primary ADO ingest path is `ADODiscoveryProvider` (`src/core/ado_discovery.py`) + `ADOHydrationProvider` (`src/core/ado_hydration.py`) by default. The OData broad-sweep path (`_build_odata_filter`, `_load_program_items_from_ado`, `_load_freshness_program_items`) has been removed from `gather.py` (Phase 5 complete). `query_builder.py`'s `build_odata_filter` is retained and still used by `vertex freshness` and `vertex reconcile`. `ADOClient` is used directly by both UIL providers and legacy commands. `ADODiscoveryProvider._discover_scope_group()` deduplicates shared WIQL queries so each unique `(query_id, clause)` pair executes only once per gather cycle.

**Saved-query reuse containment, partial:** Discovery fetches each successfully returned saved-query definition once per invocation rather than retaining it across invocations. A reused provider compares nonempty definitions with its first observed hash for the program, provider instance and query; a change is not executed and reports ERROR/PARTIAL without an execution hash. Partial rediscovery retains unobserved live bindings for failed, partial or unreported scopes without refreshing their observation times; independently successful FULL scopes can still retire missing bindings. An observed null-workstream binding reuses its live row, or the most recently observed retired row if no live row exists; multiple existing live rows for the same key cause a transactional refusal rather than repair. A new provider has no previous hash, filter changes are not covered, and this in-memory check is neither a semantic diff nor source-owner approval. Durable scope governance, retained-data repair and source qualification remain open.

**WIQL response evidence, partial (RELO-W2.16c):** `execute_wiql` requires a flat or link result array, positive integer IDs without boolean or string coercion, valid rows and compatible supplied query/result metadata. Duplicate flat IDs, contradictory populated arrays, malformed endpoints and absent or invalid arrays raise a fixed-message `WIQLResponseError` carrying valid observed IDs; no successful pagination callback is emitted. Valid empty arrays and repeated link endpoints remain supported. An omitted empty array is conservatively unverified and can reduce availability. Link-row counts as well as unique-ID counts can indicate a cap. The WIQL pagination outcome identifies flat versus link or ambiguous shape: capped link results do not enter the flat ID-range rewrite, and link-shaped or ambiguous partition pages cannot complete that scan. Discovery retains observations and prior scope membership, reports malformed responses ERROR/PARTIAL and ignores any callback preceding the error; independent complete scopes retain normal retirement. Both gather paths retain their prior latest-FULL on the resulting partial run, and create reconciliation refuses malformed marker results. Other callers use their existing `QueryError` paths and may discard observations. This does not qualify provider response behavior, WIQL rewriting, independent completeness or full link-query semantics.

**ADO detail completeness, partial:** Full hydration retains the batch item and each independently complete revision or comment history. It withholds a history unless exactly one `PaginationOutcome` confirms a matching integer row count, a positive integer page count and no truncation. It also withholds a paginated history if any selected timestamp is missing, non-string, blank, malformed or overflows UTC conversion, reporting a fixed diagnostic without the provider value; complete empty histories remain valid. Timestamp selection matches conversion: revision `fields["System.ChangedDate"]`, and comment `publishedDate or createdDate`. A failed history produces a retryable error and a failed rather than verified item reference, while independently successful raw history remains recoverable with its scoped checkpoint; production retries select only unknown failed subresources unless a changed item or absent/checkpoint-unaware direct path requires both histories. Partial batch failures keep successful and failed references disjoint. The call counter is not a count of attempted HTTP pages. Gather's rolling signal window can still exclude older history from a display read, but the checkpoint evidence copy retains a canonical full bounded payload for synthetic replay and reseed; consumer replay completeness is not yet operationally qualified. Manifest-backed gather defers successful registry verification as described in §11.3; manifest-off and direct-channel verification retain their existing ordering. Provider edit/delete semantics, cross-store recovery and live source qualification remain open.

**ADO comment page evidence, partial:** The shared client follows an opaque nonempty `continuationToken` from the comment response body or the existing response header, requiring identical values when both are nonempty. Every page must be a JSON object with an array of comment objects; a supplied `count` must be a matching non-boolean integer. Malformed JSON, rows, counts or tokens, conflicting tokens, and a nonempty `nextPage` without a usable token raise a fixed content-free `QueryError` without a successful pagination callback. A supplied `nextPage` must be a string or null and is never fetched as a URL. Valid empty pages and header-only pagination remain supported. Following body tokens can add reads within the existing page cap; callers omitting the callback cannot detect truncation. Page-shape validation does not establish comment-field validity, provider snapshot consistency, permission completeness or source qualification.

**ADO revision page evidence, partial:** Every revision page must be a JSON object with an array of revision objects no larger than the requested page size. A supplied `count` must be a matching non-boolean integer. Malformed JSON or contradictory page evidence raises a fixed content-free `QueryError` without a successful pagination callback; unrelated request errors retain their existing behavior. Valid empty pages, `$top`/`$skip` traversal and the page cap remain unchanged. Hydration withholds the affected history and retains independently complete comments; freshness and vitality use their existing error paths. Callers omitting the callback cannot detect truncation. Page-shape validation does not establish revision-field validity, provider snapshot consistency, permission completeness or source qualification.

**ADO detail authentication, partial:** An authentication or credential-expiry failure during an individual revision or comment request follows the same partial-data path, with fixed diagnostic wording and credential-remediation guidance instead of provider text. Its typed `transient_auth` category is attached to the preceding generic failed-reference error only when the first matching provider error has the same channel, hydration stage, reference kind and ID. Gather state persists an optional category; missing or null categories retain legacy message classification, while malformed non-null categories raise a fixed state error even on incomplete detail entries. Observability still diagnoses only the first persisted error, using its typed category when present. Authentication failures at other ADO stages, other message-based classifications and historical records are unchanged.

### 3.1 Authentication (`src/core/ado_client.py`)

`ADOClient` is a read-only capability client. It has no public saved-query
mutation method or mutation session. Runtime dispatch permits GET plus the
enumerated WIQL and work-items-batch POST shapes only.

**Auth waterfall** (first success wins):

1. When `VERTEX_ADO_AUTH_MODE=pat`, use `ADO_PAT` (or the configured PAT
   environment variable) and fail if it is absent; do not fall through.
2. When `VERTEX_ADO_AUTH_MODE=azure-cli`, use `AzureCliCredential` and fail if
   it cannot acquire an ADO token; do not fall through.
3. With no explicit mode, try `AzureCliCredential`, then
   `DefaultAzureCredential` (when `azure-identity` is installed), then PAT from
   the configured environment variable.
4. Raise `AuthError` if no credential succeeds.

`VERTEX_ADO_AUTH_MODE` accepts only `pat` or `azure-cli`; any other nonempty
value fails before credential selection.

The `auth_method` attribute records which method succeeded.

ADO task creation is an exception path owned by
`src/core/ado_write_gateway.py`. The gateway never reuses the read client's AAD
token or PAT. At the exact-send boundary the Owner enters a one-use write PAT
through a hidden TTY prompt; the credential is not read from environment,
file, keyring or command arguments. The request is canonicalized, displayed,
bound to an eight-character SHA-256 approval prefix, consumed before one
non-retrying provider request, and audited under the private
`vertex-db/security/` root. This is a Vertex-code capability boundary, not a
claim that the Owner's Azure CLI identity is read-only outside Vertex.

### 3.2 Constructor

```python
class ADOClient:
    def __init__(
        self,
        organization: str,
        project: str,
        timeout: int = 30,
        pat_env: str = "ADO_PAT",
        show_progress: bool = True,
        slow_warning_seconds: int = 15,
        progress_poll_seconds: float = 0.2,
    ) -> None
```

Edition-resolved commands may override the default ADO timeout via `edition.ado_fetch_timeout_seconds`; `ado_client.py` honors the resolved value instead of silently falling back to the program default.

### 3.3 OData Query (`src/core/query_builder.py`)

```python
def build_odata_filter(
    area_paths: tuple[str, ...],
    work_item_types: tuple[str, ...] = ("Feature", "Scenario", "Deliverable", "Task"),
    since: datetime | None = None,
    states_excluded: tuple[str, ...] = ("Removed",),
) -> str
```

- Parenthesizes boolean groups, ISO-8601-Z dates, single-quote string literals with `'` escaped as `''`
- Cap `$top` at 1000; paginate via `$skiptoken`
- OData requires `$expand=Area` for area path filtering

### 3.4 ADO REST Endpoints

| Endpoint | Use |
|----------|-----|
| `GET /_apis/wit/workItems/{id}/revisions?api-version=7.1` | Field-level revision history |
| `GET /_apis/wit/workItems/{id}/comments?api-version=7.1-preview.4` | Discussion comments |
| `POST /_apis/wit/workItemsBatch?api-version=7.1` (≤200 IDs) | Batch field expansion |

`ADOClient.query_work_items_batch` splits larger reads into requests of at most
200 IDs and appends each batch's rows in the order ADO returns them.
REST enrichment batches work items in chunks of 200; revision/comment detail is
bounded independently by the shared pagination page cap.

### 3.4a Saved-Query Scope and Relation Inventory

**Saved-query membership (2026-11-24):** Saved-query discovery preserves the configured query's membership and the approved slice predicate. For `FROM WorkItemLinks` queries, `append_wiql_clause` (`src/core/ado_saved_query_helpers.py`) qualifies unqualified field references in the added scope clause as `Source.[...]`, so the slice applies to the link source without switching Source/Target semantics or flattening the link query into another population. Full-scope versus activity-delta behavior, pagination/cap reporting, manifest hashes and the completeness oracle are unchanged. An approved exact-ID companion capture may verify only IDs referenced by retained facts; it requires an identity/hash-valid committed manifest and every requested ID to resolve, and it stays excluded from newsletter saved-query membership and latest/full gather pointers.

**Relation inventory (`src/core/ado_relations.py`):** `KNOWN_RELATION_TYPES_VERSION` versions the reviewed provider relation names (currently `"5"`). Recognized names include hierarchy, related, dependency, `Microsoft.VSTS.Common.Affects-Forward/-Reverse` (kind `AFFECTS`), `System.LinkTypes.Duplicate-Forward/-Reverse` (kind `DUPLICATE`), `System.LinkTypes.Remote.Related` and `System.LinkTypes.Remote.Dependency-Forward/-Reverse`, artifact/external/hyperlink links and `AttachedFile` (artifact link, never a work-item traversal target). Remote-prefixed work-item targets remain remote references: never followed, converted to local dependencies or shown as local items, even when their numeric ID collides. Affects and duplicate links are not ordinary predecessor dependencies. Parsing preserves each raw name, direction and target identity; an unrecognized name is `UNKNOWN`, retained as evidence, reported through `relation_quarantine_errors` and not traversed. Recognition grants no source authority and does not change risk, milestone, dependency or approval decisions by itself. The inventory version is diagnostic only: it does not enter relation/attachment checkpoint fingerprints or fact identities; old records remain readable without reseeding.

**Relation fidelity requirements.** Relation parsing must use the provider reference names (`System.LinkTypes.Dependency-Forward`/`-Reverse`, `System.LinkTypes.Hierarchy-Forward`/`-Reverse`) and one edge-adapter mapping shared by `src/core/ado_relations.py` and `src/core/ado_discovery.py`. `Hierarchy-Forward` identifies the target as the child and `Hierarchy-Reverse` the target as the parent (`RelationKind.HIERARCHY_PARENT` on a forward edge means the source is the parent). Both `vstfs:///WorkItemTracking/WorkItem/<id>` and REST `_apis/wit/workItems/<id>` URLs resolve to work-item targets (`_parse_target`). Additional contract:

| Rule | Requirement |
|---|---|
| Target identity | A target title must never be inferred from relation display metadata; a target's title comes only from hydrating that target. Relation attributes are preserved separately from target fields. |
| Unsupported relations | Unknown, new or unsupported relation names stay visible as quarantined evidence and are never traversed or counted as dependencies. |
| Relation-type inventory | The reviewed name set is versioned (`KNOWN_RELATION_TYPES_VERSION`). Captured fixtures prove known payload behavior only; promotion of the inventory requires fixtures **plus** enumeration of the provider's relation-types metadata from each pilot program's ADO projects. (open: RELO-W2.1) |
| Linked-target hydration | Newly reached work-item targets are batch-hydrated through ordinary discovery (`expand_with_linked_items`), following hierarchy parents/children, related, affects, duplicate and both dependency directions under explicit depth/node/edge budgets (`traverse_relations`). |
| Traversal outcome | Traversal reports `complete`, `truncated`, `permission_denied` or `unresolved` per seed and retains unresolved target IDs. Provider denials, omissions and failures become explicit integration errors; they are not silently reduced to an empty link set. Cross-team/workstream ownership of each endpoint and a stable edge identity with its evidence are preserved. |

### 3.4b ADO rich hydration tiers and subresource positions

Hydration requests fields in two tiers. A field unavailable in a project is a coverage limitation, never an invented value; missing, unsupported, denied and unattempted fields remain distinguishable from an observed empty value.

| Tier | Fields |
|---|---|
| Always | ID, type, title, state, reason, assigned owner, area/iteration, priority, severity, explicit risk fields, target/start/finish dates, effort, tags, revision, changed date |
| Changed or salient | description, acceptance criteria, discussion-rich fields, comments, attachment metadata, complete revision history |

`ADO_BATCH_FIELDS` (`src/core/ado_hydration.py`) currently covers ID, type, title, state, area/iteration, owner, tags, changed date, target date and the explicit risk fields; the remaining always-tier fields and the salient tier are not yet requested (open: RELO-W2.3).

Each subresource (item, revisions, comments, relations, attachment metadata) keeps an independent position under the `ado_hydration_checkpoints` contract (§1.4). Positions obey:

- A position is never advanced beyond evidence that is durably committed and recoverable; dry runs never advance positions. The registry write commits verification, canonical evidence and checkpoint together (`ChannelRegistryStore.mark_verified`).
- Initial and legacy registrations start `unknown`; positions are never manufactured from a combined `last_verified_at` timestamp.
- One subresource failure preserves the item and every independently complete subresource and reports partial completeness; a partial subresource never makes the item appear fully hydrated.
- `$top`/`$skip` revision offsets and comment continuation tokens are not durable cursors unless provider resume semantics are proven. A resumed revision traversal must include the predecessor revision so the first change is not lost.
- Comment edit and deletion coverage is not inferred from comment IDs or creation time; omitted provider parameters (for example deleted-comment inclusion) are not assumed to have a default. (open: RELO-W2.3)
- A persisted continuation token is private state: never logged, written to diagnostics or committed.
- Relation and attachment cursors are content fingerprints (change detectors), not provider identity, authorization or completeness proof. Attachment content is never downloaded by hydration.
- Absence from an incomplete or truncated response is not deletion.

**Anti-entropy and reseed.** Delta feeds are supplemented by a bounded periodic anti-entropy pass. `ADOHydrationConfig` bounds it by checkpoint age and a per-run expired-item cap; the selected population must additionally cover still-open, critical-path, externally linked and old-but-active items (open: RELO-W2.9). Expired or unqualified positions trigger a typed reseed (bounded full re-read); a reseed that cannot finish is reported incomplete. Edits, deletes, access revocation and scope or principal changes reconcile only from explicit evidence; checkpoints are never shared across provider scopes or reused after an execution-principal change.


### 3.5 Retry & Circuit Breaker

- **Read retries:** `urllib3.util.retry.Retry(total=5, backoff_factor=0.5, status_forcelist=(429, 500, 502, 503, 504), allowed_methods=("GET", "POST"), respect_retry_after_header=True)`. The read session retries safe GET and read-only WIQL/batch POST requests and honors `Retry-After`; no explicit jitter is configured.
- **Mutation retries:** the write gateway sends one request with no retry. Its single-use approval is consumed and audited before provider I/O; ambiguous responses remain for explicit reconciliation.
- **Per-call timeout:** Configurable (default 30s)
- **Circuit breaker** (`src/core/circuit_breaker.py`): file-backed state (`CLOSED` → `OPEN` → `HALF_OPEN`). Opens after `failure_threshold` consecutive failures; recovers after `recovery_timeout`.

**Request usage record (`src/core/ado_usage.py`):** each `ADOClient` request appends one JSON line, on success or failure, to `~/.vertex/usage/<UTC date>-<process id>.jsonl`; retries inside the HTTP library stay within that line. Fields are `time` (UTC), `who` (`vertex <command>` when run through the CLI, otherwise the script file name or `python-inline`), `kind` (`wiql`, `odata`, `workitemsbatch`, `revisions`, `comments` or `other`), `query` (WIQL text for `wiql`, otherwise null), `ms` and `status` (HTTP code, `timeout` including 408 and 504, or `error`). The record includes allowlisted `Retry-After` and `X-RateLimit-*` headers when available to the recorder. Replies, error text, web addresses, sign-in data, folder paths and command arguments are never recorded as fields; WIQL text is kept as sent. A recording failure never fails the request and attempts at most one warning per process. The first write in a process deletes dated usage files older than 90 days. The files are listed in the privacy matrix and are not part of support bundles.

### 3.6 Kusto Client (`src/core/kusto_client.py`)

```python
class KustoClient:
    def __init__(self, credential=None, sleep_func=time.sleep) -> None
    def execute(self, cluster, database, kql, timeout=120, max_retries=3, no_safety=False, result_limits=None) -> list[dict]
```

Auth via `DefaultAzureCredential`. Its Azure CLI sign-in may take up to 120 seconds, as ADO sign-in does, instead of the library's 10. Caches client instances per cluster URI. Timeout as `timedelta`. Dependencies: `pyproject.toml`'s `kusto` extra (`azure-kusto-data`).

Safety defaults: `kusto_client.py` injects `max_memory_consumption_per_query_per_node` (8 GB) and `request_timeout` (5 min) by default. Per-query opt-out is allowed via `kusto_no_safety: true` on `KustoQuery`.

Optional query `result_limits` requires exactly `projected_columns` (nonempty, distinct nonblank names in exact order), `max_rows` (positive integer, not boolean), and `max_bytes` (integer at least 2, not boolean). Invalid declarations raise `ConfigError`; absent/null preserves legacy undeclared budgets. The common client sets service `truncationmaxrecords`/`truncationmaxsize` even with `no_safety`, then independently refuses mismatched primary-table schemas, combined row overflow or decoded-byte overflow with `QueryError`, never a successful truncated subset. Every primary table, including an empty one, must match; no table cannot establish a declared projection.

`max_retries` denotes total attempts and must be a positive, non-boolean integer; invalid values raise `QueryError` before client creation. Valid attempt counts retain the existing retry and backoff behavior. For declared result limits, row conversion rejects mappings missing projected keys, sized rows shorter than the projection, and absent fallback attributes; an explicit null remains a value. A rejected row fails the whole result before consumers receive it. Undeclared row conversion remains compatible. These checks do not certify the completeness of arbitrary provider or custom-wrapper representations.

Decoded bytes mean the compact UTF-8 JSON array of decoded rows, including brackets/commas, with unescaped Unicode and no nonfinite numbers. Date/datetime use ISO text; timedelta, UUID and finite Decimal use their explicit text encodings solely for accounting, without changing returned values. Unsupported/nonfinite/unencodable values refuse admission. This is not a wire-byte or SDK-materialization memory guarantee.

Before returning any rows, the common client refuses positive or malformed SDK `errors_count` completion metadata, including plausible partial results; contract refusals are not retried. Legacy wrappers without that attribute retain compatibility, not completion certification. Existing authentication/throttle handling remains. The common query executor also applies existing scalar-required cardinality. Hydration records failure without a result set; report rendering uses existing degradation/warning surfaces. No new ordering, aggregation proof, freshness/watermark, provider cancellation or operating-budget qualification is implied.

**Consumer admission:** The client and injected-executor consumers reuse `admit_kusto_rows` from `kusto_result_limits.py`. It checks declared projected key order, count and decoded bytes incrementally, returning original row objects only after complete admission; overflow stops at the first violating row, never a successful subset. Hydration and the existing shared metric guard forward limits before normalization, signals, numeric history and observation projection. Direct/KPI/history entry points also forward limits; prior scalar/numeric/SLO error priority remains. Refused rows cannot advance successful history/time or supply a new data-freshness timestamp, while independent valid queries continue.

Report primary and fallback executors both admit rows before rendering. Fallback query/auth refusals now use existing explicit degradation/warnings rather than becoming empty data; unrelated legacy fallback exceptions retain their existing handling. The separate chart-gather live path admits limits and scalar cardinality before historical truncation, sanitization or cache write. Existing cached artifacts are not certified for original-response completeness or changed-contract lineage by these checks. Consumer-only empty lists retain zero-ok no-data behavior but cannot prove an absent SDK table schema or completion status. No custom executor's hidden transport/completeness metadata is inferred.

**Typed result admission (RELO-W3.5, local scope):** `KustoResultSet` may carry `KustoResultSchema` with `scalar`, `table` or `time_series` kind, ordered column names/types, row count and semantic time/value columns. Untyped legacy row lists remain compatible, but a supplied typed result must match query identity, partiality, row count and ordered schema; mismatches refuse before consumers. The opt-in live typed executor preserves SDK column types, while injected executors may return the same envelope. Hydration, semantic signal metadata and report sections retain the result kind. Parallel hydration supports a cooperative synthetic cancellation token; timeout cancels that token and isolates the affected query. This is not SDK/provider transport cancellation, wire-memory qualification, server-side ordering/aggregation proof, freshness/watermark certification or an all-query declaration rollout.

**Kusto semantic/cancellation closure (RELO-W3.5/W3.6, 2026-11-21 local scope):** Scalar, table and time-series consumers preserve typed values, declared units/columns, trend and SLO state instead of emitting row-count-only prose. A cooperative timeout cancels queued/eligible work in sequential execution and marks the current result incomplete; an uncooperative running request prevents later sequential queries from starting, so one cycle cannot silently overlap timed-out requests. Parallel execution gives each queued query its own start deadline and each started query its own execution budget, not a new timeout per await. Transport/server cancellation, SDK wire memory and provider ordering/watermark qualification remain external evidence.

Parallel hydration records monotonic finish and outcome together before taking the notification lock, and watches all worker and queue deadlines independently of registration order. It checks for late completion before accepting a result or propagating an unexpected error; an on-time unexpected error still propagates. It reports queued `not_started` separately from running cancellation. A queued query that starts in time receives its own execution budget. No global deadline or provider cancellation is introduced.

**Opt-in Kusto evidence declaration (RELO-W3.5/W3.6):** Applies only to queries with the new `evidence_contract` object; no authored queries currently declare it. Undeclared queries retain baseline behavior. With `source_time_column`, missing, malformed or overflowing times warn as unknown; future times warn separately. Neither advances the prior watermark. A selected primary or fallback result more than 24 hours old warns as stale. Optional `time_order` (`ascending` or `descending`, requires `source_time_column`) checks returned row order; an unparseable or out-of-order source time then refuses the whole result. `max_local_rows` and `max_local_bytes` are explicit local decoded-admission limits, not SDK wire-memory claims. An `entity_identity_column` opts into entity-set interpretation; missing and duplicate identities warn, and omitted facts are counted. Authored delta metric, unit and window must match the existing metric and unit; a change figure is computed only when the row's `CurrentWindow` and `PreviousWindow` both equal the declared window (ignoring case and surrounding space) and the values share a unit; nonfinite inputs or delta overflow retain raw evidence without a delta, as do unequal or missing windows beside a previous value. Conflicting window aliases are ambiguous and give raw evidence only. Declared row values are recursively privacy-scrubbed before gather/report text, including table, highlight and chart modes; an optional `impact_column` overrides `Impact`. Gather, KPI, UIL extraction, report and confirm share the declared interpretation. Cancellation stays local and cooperative: a cancelled result withholds its rows and claims no transport cancellation. Provider cancellation and authored KQL ordering checks are not included; live SDK/wire-memory and freshness/watermark qualification remain open.

**Chart-gather cache admission:** Load only from the selected `programs_root`.
An undeclared zero-ok query may reuse an exact program/query cache entry only
when its age is nonnegative and strictly below `chart_cache_ttl_hours`.
The eviction grace is retention, not freshness. Queries with `result_limits`
or scalar-required cardinality execute live because existing cache metadata
cannot prove original-response admission. This adds no contract-lineage
backfill or cache schema. Cache-loader failures are logged and fall through
to live execution. A size-refused cache write returns an explicit gather
error, no written-row count and the existing integration error, while retaining
previous cache bytes and allowing independent queries to progress.

**Chart-cache definition binding:** Schema-1 entries have an optional
`query_contract_hash`; absent/null legacy values remain readable but cannot
qualify a gather cache hit. Present hashes must be lowercase SHA-256 hex.
Malformed hashes follow existing logged cache-refusal behavior; invalid write
hashes fail before replacing bytes. `chart_cache_contract_identity` binds
cluster, database, actual KQL, render mode, renderer, safe chart configuration,
declared limits and cardinality with sorted compact JSON. Nested key order
does not invalidate the hash; only the hash is persisted, not extra KQL.
Both gather and report chart writeback use this helper; gather requires an
exact definition match in addition to scope/TTL. Old or changed definitions
refresh live. Hash equality is not original-response or authenticated lineage
proof; declared limits/scalar-required still require live admission.

---

**Target per-query result contract (RELO-W3.5).** Every authored Kusto query declares one result contract. `KustoResultLimits` (`src/core/kusto_result_limits.py`), `expected_cardinality` and `KustoResultSchema`/`KustoResultKind` (`src/core/integration_types.py`) implement part of it; the remaining properties are open (open: RELO-W3.5).

| Property | Requirement |
|---|---|
| Result kind | `scalar`, `table` or `time_series` (`KustoResultKind`) |
| Projection | Exact ordered projected columns; schema drift is a typed failure |
| Cardinality | `scalar` returns exactly one row |
| Budgets | Maximum rows and maximum decoded bytes; exceeding either refuses the whole result |
| Ordering | Declared ordering rules; a time series must be ordered |
| Freshness | Freshness column and watermark strategy; every admitted result carries a data-as-of time (open: RELO-W3.5) |
| Aggregation | Declared aggregation semantics; server-side projection, aggregation, ordering and limiting are validated before execution (open: RELO-W3.5) |
| Timeout | Per-query timeout that cancels the provider request, not only local work (open: RELO-W3.5) |

Compact aggregates become evidence; raw tables are investigation-only and do not enter published evidence.

**Failure classification without semantic substitution (owner-approved OC-3).** Every Kusto failure — authentication, throttling, network, timeout, schema drift, permission, contract refusal, cardinality or completion error — is classified with a typed `FailureCategory` (`src/core/failure_taxonomy.py`) and surfaced as a failed or degraded query outcome. A failure must never be replaced by semantically different data: not an empty result, a stale or cached value, a fallback query's result presented as the primary result, a row-count-only summary, or a partial table presented as complete. Independent valid queries continue. In gather, a failed start-up probe does not remove a target: its real queries decide. Only a real query failure classified as `TRANSIENT_AUTH`, `PERMISSION` or `NETWORK` skips later queries for that target; other targets continue. Sign-in advice is given only for an authentication failure. (open: RELO-W3.5)


## §4 Core Engines

### 4.1 Delta Engine (`src/core/delta_engine.py`)

```python
TERMINAL_WORK_ITEM_STATES = {
    "closed", "done", "resolved", "completed", "removed", "cut",
}

def build_deltas(
    current_items: tuple[WorkItem, ...] | list[WorkItem],
    previous_snapshot: Snapshot | None,
    issue_number: int,
    previous_issue_number: int | None,
    evidence_by_item: dict[int, EvidencePacket] | None = None,
    terminal_states: tuple[str, ...] = tuple(sorted(TERMINAL_WORK_ITEM_STATES)),
) -> DeltaSet
```

**DeltaKind computation:**

| Kind | Trigger |
|------|---------|
| `NEW` | Item ID not in previous snapshot |
| `CLOSED` | Previous state non-terminal, current state terminal (case-insensitive) |
| `RISK_UP` | `_risk_delta_kind()`: ordinal comparison where `LOW=0 < MEDIUM=1 < HIGH=2`; `DONE` → always `RISK_DOWN`; `UNKNOWN` → `None` |
| `RISK_DOWN` | Inverse of RISK_UP |
| `ETA_CHANGED` | Both previous and current `target_date` non-None and differ |
| `OWNER_CHANGED` | At least one owner is present and the previous `assigned_to` matches neither the nonempty current assigned name nor email |

A single item can emit multiple deltas. `unchanged_count` increments only when zero changes detected.
Owner deltas store the prior snapshot owner and current email (or assigned name when no email is available) under `field_changes["assigned_to"]`. Publish diff renders that canonical pair first; legacy `Assigned To` and `System.AssignedTo` keys remain supported when it is absent.

### 4.2 Evidence Engine (`src/core/evidence_engine.py`)

```python
def build_evidence(
    item: WorkItem,
    window_start: datetime, window_end: datetime,
    enrichments_by_item: Mapping[int, tuple[Enrichment, ...]] | None = None,
) -> EvidencePacket
```

**Confidence logic:**

| Condition | Confidence | Tier |
|-----------|-----------|------|
| Revisions AND comments in window | `HIGH` | `TIER1` |
| Revisions OR comments (one present) | `MEDIUM` | `TIER1` |
| Only enrichments | `LOW` | `TIER3` |
| Parsed `changed_date` evidence in window, without revisions/comments/enrichments | `LOW` | `TIER3` |
| Nothing in window | `NONE` | `TIER3` |

### 4.3 Scorecard Engine (`src/core/scorecard_engine.py`)

```python
_RISK_PRIORITY = {
    BLOCKED: 6, HIGH: 5, MEDIUM: 4, UNKNOWN: 3,
    LOW: 2, DONE: 1,
}

def build_scorecard(
    items: tuple[WorkItem, ...] | list[WorkItem],
    dimensions: tuple[ScorecardDimensionSettings, ...],
    prev_confirmed: Snapshot | None,
    scorecard_name: str | None = None,
    slice_contracts: dict[tuple[str, str], SliceContract] | None = None,
    stale_warn_days: int = 14,
) -> list[ScorecardEvidencePacket]
```

**Dimension assignment:** Filter items by `ado_filter` DSL, then compute aggregates.

Report scorecard assembly keeps `prior_confirmed_risk` as historical context,
not a fallback for current Unknown. A retained dimension with no current
evidence, no effective override and current Unknown keeps that risk and labels
its prior confirmed value as historical in the summary. Existing known
derived/dependency risks and effective overrides keep precedence; no baseline
mutation or snapshot schema change. Unknown still reaches health and QG-8.

After effective composition, presentation and explicit hide gates, report
assembly appends every selected dimension. No evidence-dependent skip removes
dimensions with `Confidence.NONE`, absent overrides or no prior risk.
Empty selected coverage stays Unknown through health and QG-8; known risks,
counts, overrides and linked-dimension presentation retain existing logic.

**ado_filter DSL grammar:**
```
filter     := predicate ( ("AND" | "OR") predicate )*
predicate  := field_name operator value
field_name := "area_path" | "tag" | "title" | "type" | "state" | "assigned_to" | "risk_level"
operator   := "contains" | "eq" | "ne"
value      := "'" [^']* "'"
```

**Derived risk:** `max(item.risk_level for matched_items)` using `_RISK_PRIORITY`
ordering (Blocked > High > Medium > Unknown > Low > Done); no matched items
yields Unknown.
An unassessed matched peer prevents an assessed Low/Done subset from becoming
the dimension verdict. Known High/Medium findings remain visible; counts and
item identities retain the full matched set. Override application remains in
the report command layer, not the engine, with its existing precedence.
This is the existing scorecard aggregation boundary, not the full
snapshot-bound ProgramVerdict engine or a new source/forecast/trust policy.

**Item classifications:**
- Stale: latest revision/comment older than `stale_warn_days` from `fetched_at`
- Overdue: `target_date < fetched_at.date()` and non-terminal state
- Blocked: "blocked" in tags, or `custom_fields["blocked"] == True`, or "blocked" in state
- High activity: ≥3 revisions + comments in last 7 days

### 4.4 Freshness Engine (`src/core/freshness_engine.py`)

```python
TERMINAL_STATES = {"closed", "done", "resolved", "completed", "removed", "cut"}
ACTIVE_STATES = {"active", "proposed", "on track", "at risk", "off track", "blocked"}
PLACEHOLDER_MARKERS = ("tbd", "wip", "updating", "to be determined", "no update")

def build_freshness_report(
    current_items: tuple[WorkItem, ...] | list[WorkItem],
    issue_number: int, as_of: datetime,
    stale_warn_days: int, stale_block_days: int,
    previous_snapshot: Snapshot | None = None,
    previous_notification_state: PriorNotificationState | None = None,
    program_context: NarrativeProgramContext | None = None,
    workstream_narrative_history: Mapping[str, tuple[str, ...]] | None = None,
) -> FreshnessReport
```

**Key rules (15 registered IDs):**

| Rule | Severity | Trigger |
|------|----------|---------|
| FR-20 | `info` | ADO data unavailable for the selected item |
| FR-46 | `block` | Active item with no assigned owner |
| FR-21 | `block` | `target_date` in the past (overdue) |
| FR-43 | `block` | Target date ≤5 business days away |
| FR-22 | `warn` | No activity in ≥`stale_warn_days` days |
| FR-23 | `warn` | Risk level changed since last confirmed issue |
| FR-24 | `warn` | State changed since last confirmed issue |
| FR-25 | `info` | New item appeared in scope |
| FR-26 | `warn` | ≥3 changes in last 7 days (hot item) |
| FR-26a | `warn` | Ghost change — ADO changed but blurb unchanged across 3 issues |
| FR-42 | `warn` | Placeholder language in recent update |
| FR-42a | `warn` | Description >90% similar to previous confirmed issue |
| FR-44 | `warn` | At-risk/off-track without actionable next steps |
| FR-45 | `warn` | Non-responder after notify |
| FR-47 | `warn` | Escalation — suggests alternate owner |

Sort key: `(severity_rank[block=0, warn=1, info=2], work_item_id, rule_id)`.

### 4.5 Forecast Engine (`src/core/forecast_engine.py`)

```python
_MIN_HISTORY_ENTRIES = 4
_DEFAULT_SLIP_THRESHOLD_DAYS = 5

def forecast_etas(
    trajectories: dict[int, tuple[TrajectoryPoint, ...]],
    drift_patterns: tuple[DriftPattern, ...],
    *, window_days: int = 90, as_of: date | None = None,
) -> dict[int, ETAForecast]
```

**Slip probability algorithm:**
1. Count `prior_slips` via `count_eta_slips()` (consecutive forward-only target_date changes)
2. Base probability by days-to-target: ≤0→0.9, ≤7→0.5, ≤14→0.35, ≤30→0.25, else→0.15
3. Pattern penalty: stale→+0.1, chronic_reassign/state_oscillation→+0.05 each (capped 0.2)
4. Trajectory probability by slip count:
   - 0 slips → `(base + penalty, HIGH)`
   - 1 slip → `(base + 0.2 + penalty, MEDIUM)`
   - 2 slips → `(base + 0.4 + penalty, LOW)`
   - 3+ slips → `(max(0.8, base + penalty), LOW)`

### 4.6 Attribution Engine (`src/core/attribution_engine.py`)

Three-tier citation system:

| Tier | Surface | Limit |
|------|---------|-------|
| Tier 1 (inline) | Table cells: `[#WI]` link | Max 5 per cell; overflow → "+N more" |
| Tier 2 (section) | Narrative trailer: `Sources: #a #b #c` | Unbounded |
| Tier 3 (reviewer) | Full evidence packet | Never published |
### 4.7 Program Verdict Engine (`src/core/program_verdict.py`)

`vertex health explain --program <id>` (`src/commands/health.py`, `src/core/health_explanation.py`) is a read-only diagnostic that shows the saved rating beside a separate proposed rating, with reasons and warnings. It does not change published ratings.

Zone-A engine that every program-status surface consumes. Retained observation, input binding and report-comparison details are specified under "Program verdict observation" in §10; this section states the engine contract.

**Contract types:** `ProgramVerdictInputs` → `evaluate_program_verdict()` → `ProgramVerdict` (schema/engine/policy versions, program, snapshot, `as_of`, `valid_until`, health, schedule risk, confidence, completion phase, `VerdictReason` reasons, contradictions, evidence gaps, `LeadershipAsk` asks, source/override/affected-entity/horizon refs). `verify_program_verdict_oracle()` re-checks identity, clock and conservative floors on every evaluation. Consumers read the reduced `PublishedProgramVerdict` through `load_latest_program_verdict()` and render it with `render_published_verdict_line()`.

**Single verdict for all surfaces:** Report health, cockpit, brief, escalation, review and doctor must show the same retained verdict; no surface may recompute a competing live conclusion. `assert_cross_surface_verdict_parity()` is the parity oracle (report risk equals published health; cockpit color maps Blocked/High→red, Medium→yellow, Low/Done→green, Unknown→unknown). Decision-brief, nudge and proposal consumers must migrate to the same verdict (open: RELO-W4.2).

**Provider neutrality:** Inputs are provider-neutral work-item, program-entity, dependency-relation, evidence-binding and run-evidence interfaces; provider relation names and fields terminate at the source adapter.

**Binding invariants:**

| Invariant | Status |
|---|---|
| Overdue nonterminal target or past p50 cannot be On Track/Low (floors Medium) | Implemented |
| Target-bound miss probability ≥0.50 floors schedule risk Medium; ≥0.80 floors High | Implemented |
| No current evidence yields Unknown, never On Track | Implemented |
| High/critical unmitigated risk without owner or mitigation due date produces one `LeadershipAsk` | Implemented |
| Lower-ranked scorecard rows that undercut an adverse verdict are recorded as contradictions | Implemented (`_detect_verdict_contradictions`) |
| Pending required validation cannot be Done | Open: RELO-W4.1 |
| Human override requires reason, evidence, owner and expiry | Open: RELO-W4.1 |
| A lower-trust source cannot silently reduce a higher-trust risk | Open: RELO-W4.1 |
| Milestone-horizon state, prior decision outcomes, mitigation effectiveness and bounded continuity memory are inputs | Open: RELO-W4.1 / RELO-W4.10 |

**Recompute:** Normal runs must recompute only verdict components whose input fact, entity, edge or governing policy changed; a periodic full rebuild over the same snapshot must produce an equivalent canonical verdict, and a mismatch blocks promotion. Shared capture/verdict invalidation is specified in §9 (RELO-W2.10); verdict-component-level incremental recompute remains open (open: RELO-W4.1).

### 4.8 Risk Model and Lifecycle (`src/core/risk_register_engine.py`)

- Risk identity must be stable across cycles and derives only from normalized
  title and lowercased owner. It excludes evidence lineage and linked work-item
  IDs: new evidence attaches to an immutable risk revision, not a new risk.
  The previous title/owner/work-item key remains observation-only for duplicate
  findings. Merge, split, alias and supersession that resolve identity-key
  collisions require human review.
- Each active risk carries title/statement, state, probability/impact or explicit `unassessed`, category, owner, mitigation and due date, review SLA and last review, evidence refs, linked items/dependencies/milestones, confidence/truth level, dedupe key, supersedes/superseded-by, mitigation actions, contingency trigger, residual risk, escalation state and outcome/effectiveness. The optional `RiskEntry` lifecycle fields and observe-only `risk_dedupe.py` findings are specified in §9 (RELO-W4.3); mitigation actions, review SLA and truth level remain open (open: RELO-W4.3).
- Machine-derived findings create candidates (`RiskImpact.UNASSESSED`/`RiskProbability.UNASSESSED`); only approved policy or human review promotes an authoritative risk judgment.
- `record_risk_lifecycle()` appends a `LifecycleEvent` (`breach`, `escalation`, `mitigation_effectiveness`, `revisit`, `closure`) with actor, evidence refs and optional next review, then applies the matching register transition (escalation → `ESCALATED`; effectiveness → effective/ineffective; revisit → last reviewed; closure → `CLOSED` with outcome). `load_risk_lifecycle()` reads it with optional `as_of`.
- Risk automation is not certified on precision alone: the lifecycle must detect missing material risks, preserve abstentions, stage mitigation proposals, monitor due dates and effectiveness, recompute residual risk and escalate breached or ownerless mitigations (open: RELO-W4.9, RELO-W6.9).

`vertex risks merge --program <prog>` lists register proposals without writing; source, target and approval flags are refused. There is no merge writer or automatic strategic duplicate archive. The existing archive script retains its terminal-row policy. `vertex risks advisory --program <prog>` is opt-in and read-only: it exposes mitigation, linked actions and missing links, overdue actions, recorded effectiveness or unknown, the existing 30-day review rule and next review date, plus ProgramReality provenance, disputes, conflicts, stale facts and unknowns. It is off in published issues and does not change counts, labels, gates or stored rows. The advisory directly opens register/action files and reads an existing fact database without setup; a latest effectiveness event without a result stays unknown. Archive preview counts duplicate proposals separately from archive rows.

### 4.9 Closed-Loop Object Lifecycle

Vertex owns typed lifecycle state beyond artifact creation. Every transition must be deterministic and evidence-linked; models may propose summaries, tradeoffs or next interventions but cannot assert completion or approval. Lifecycle outcomes feed calibration and governed improvement (see Governed Feedback Lifecycle in §6).

| Object | Required loop | Lifecycle writer |
|---|---|---|
| Risk | detect/propose → assess → mitigate/contingency → monitor → escalate → resolve/accept → measure residual outcome | `risk_register_engine.record_risk_lifecycle` |
| Dependency | discover/propose → bind/verify → negotiate/acknowledge → monitor required-by/SLA → breach/escalate → satisfy/waive | `dependency_graph.record_dependency_lifecycle` |
| Decision | formulate → decide/record → create commitments → monitor consequences → revisit/close | `decision_register.record_decision_lifecycle` |
| Meeting action | extract → bind owner/date → approve → create/link work → remind/escalate → verify closure/cancel/supersede | `action_tracker.record_action_lifecycle` |
| Claim/commitment | record → validate against new evidence → met/contradicted/stale → resolve with evidence | `claim_tracker.record_claim_lifecycle` |
| Stakeholder intervention | select audience/ask → approve/send/attest → observe response/outcome → enforce cooldown or escalate | `brief_intervention_store.record_intervention_lifecycle` |

The per-domain writers share `LifecycleEventKind` (`src/core/models_v2.py`) and emit bitemporal lifecycle facts. A unified cross-domain transition policy, breach/escalation scheduling and qualification are not implemented; the former standalone `object_lifecycle.py` was retired and must not be reintroduced as a callerless helper (open: RELO-W4.9).

`src/core/lifecycle_states.py` maps stored risk, dependency, decision, action, claim, intervention and milestone states to `proposed`, `active`, `at_risk`, `blocked`, `breached`, `escalated`, `deferred`, `terminal` or `unknown`, without changing stored values. Dependency schedule refines active dependencies; terminal dependencies stay terminal. Deferred milestone and claim outcomes retain historical inclusion. Older facts stay readable without migration. `load_domain_lifecycle()` reads common history by domain, and `ProgramReality.long_horizon_outcomes()` uses the shared terminal interpretation. Generic event facts preserve event kind and never write `object_lifecycle_state`; domain records supply state.

### 4.10 Long-Horizon Memory (`ProgramReality.long_horizon_outcomes`)

Long-horizon memory must not be an ever-growing prompt. Milestone, risk, decision, dependency, action and claim trajectories retain full attributable history as facts; current context receives bounded active state plus prior outcomes selected by stable entity/milestone identity and explicit relevance rules. `ProgramReality.long_horizon_outcomes(entity_refs, max_items=8, as_of=...)` selects accepted terminal facts and lifecycle facts for the requested entity refs at the selected time. The explicit relevance contract, context-compiler integration and multi-year continuity qualification remain open; the retired `long_horizon_relevance.py` must not be reintroduced (open: RELO-W4.10, RELO-W6.9).

### 4.11 Program Knowledge Candidate Lifecycle (`src/core/knowledge_candidate_store.py`)

- Already-ingested ADO, M365, document and telemetry evidence may produce deterministic or model-proposed `KnowledgeCandidate` records (scope, proposed claim, source ref, extraction confidence, entity resolution, dedupe key, corroborating refs, batch, knowledge class). Candidates pass through the existing triage/review/approval history; machine inference must never silently rewrite authoritative program knowledge. The eight knowledge classes and review gating are specified in §9 (RELO-W4.11).
- Accepted knowledge is versioned, attributable, conflict-aware and read only through the existing knowledge/`ProgramReality` facades.
- Candidates must also carry affected consumers, sensitivity, owner and staleness/expiry; staleness checks must solicit the smallest targeted confirmation rather than asking the TPM to rewrite registries (open: RELO-W4.11).
- Rejected and superseded candidates must feed governed feedback (open: RELO-W6.8).
- Onboarding and maintenance outcomes must be measured per program: source-registration time, manual knowledge lines created, candidate acceptance/correction rate, time to first publishable and first certified issue, unresolved glossary/entity ambiguity, and steady-state knowledge-maintenance minutes per program-month (open: RELO-W6.10).

---

## §5 Signal Journal & Trajectory Store

> **UIL note:** ADO signal production now routes through `ADOSignalExtractor` (`src/core/ado_signal_extractor.py`), a pure Zone A transform over `ADOHydrationOutput`. It emits both `ado:{id}` and legacy `WI:{id}` entity refs for downstream compatibility. Teams signals use `TeamsSignalExtractor`; IcM signals use `IcMSignalExtractor`.

### 5.1 Signal Journal (`src/core/journal.py`)

**Partitioning:** Weekly JSONL at `programs/<prog>/journal/<YYYY>-W<WW>.jsonl`.

**Write safety:** `portalocker.LOCK_EX` (exclusive file lock) + `os.fsync()` for durability.

**Key functions:**
```python
def append_signal(signal: Signal, programs_root=PROGRAMS_ROOT, *, partition_at=None) -> Path
def append_review_decision(program_id, decision: SignalReviewDecision, ...) -> Path
def append_usage_marker(program_id, marker: SignalUsageMarker, ...) -> Path
def append_signal_thread_link(program_id, link: SignalThreadLink, ...) -> Path
def read_signals(program_id, *, start, end, workstream_id=None, ...) -> tuple[Signal, ...]
def load_latest_review_decisions(program_id, ...) -> dict[str, SignalReviewDecision]
```

**Review sidecar:** `reviews.jsonl` - append-only. Entries carry `record_type` discriminator (`"review"`, `"usage_marker"` or `"group_review"`). Latest reviewed time wins for the same `signal_id` and `record_type`; equal times retain file order. Group decisions store a batch ID, decision, reviewer, timestamp, note, undo target and group IDs, digests and members; the reader expands members. Shared review locking covers single decisions, group decisions, usage markers and migration; migration refuses group-review records, and SQLite refuses group writes. Review logs holding group decisions are never pruned. Batch IDs are 1 to 64 letters, digits, dot, dash or underscore. Ambiguous signal IDs are flagged and refused. Groups use meeting series first, then email threads only; other signals remain individual records.

**Journal archival:** `archive_weekly_journal_files(program_id, before_week)` moves old files to `journal_archive/`. Reads scan both active + archived directories.

### 5.2 Signal Dedup (`src/core/signal_dedup.py`)

Source-specific fingerprinting:

| Source | Fingerprint Components |
|--------|----------------------|
| `ado/odata` | source, raw_ref, entity_refs, field, prior, current |
| `ado/revision` | source, raw_ref, entity_refs, revision_number |
| `ado/comment` | source, work_item_id, comment_id |
| `ado/wiql` | source, query_id, entity_refs, date |
| `ado/pr` | source, program_id, workstream_id, repository_ids, date |
| `kusto` / `kusto_kpi` | source, query_id, entity_refs, event_timestamp |
| `workiq/*` | source, message_id, entity_refs |
| `icm` | source, incident_id, entity_refs |
| `manual` | source, sha256(normalized_text), entity_refs |
| `vertex/ado_update` | source, proposal_id, work_item_id, update_type |
| `vertex/freshness` | source, program_id, work_item_id, finding_type, date |
| `vertex/catchup` | catchup origin and source-specific identity, or program/work-item/kind/date/text hash fallback |
| fallback | source, raw_ref, entity_refs, stable_json(metadata), text |

Format: `"|".join(normalized_parts)` — parts lowercased, tuples comma-joined, `None` → empty.
Emitted `ado/pipeline`, `ado/sprint`, `ado/analytics`, `ado/graph`, and
`ado/dependency` sources retain the documented fallback until a dedicated
fingerprint rule is ratified; no hidden family rule is implied.

**Manifest-backed identity normalization (RELO-W2.3, partial):** Before deduplication, gather widens candidate workstream references and classifies candidates, and classifies the existing comparison signals without rewriting them. New canonical IDs are calculated from the same normalized content used for comparison; downstream extractors now receive classified manifest-backed candidates. Fallback fingerprints include classification metadata, so new fallback IDs can differ from IDs produced before this correction. Manifest-off behavior and historical records remain unchanged. The rolling comparison baseline can include failed runs and omit older committed signals; normalization alone does not establish committed-aware replay. The separate SQLite collision guard is described in §11.3.

**Known Kusto source-event identity (RELO-W3.3d):** UIL extraction supplies `event_timestamp` when the existing recognized row fields contain a parseable source time. One shared parser preserves the case-insensitive `Timestamp`, `Date`, `Event_Timestamp`, `CreateDate`, `ResolvedDate`, `Snapshot` aliases and selects the maximum parsed time across rows. Aware values normalize to UTC; historical naive-as-UTC and date-only-midnight handling remain. Metadata uses UTC ISO serialization; absent/unparseable source time remains omitted, not substituted from retrieval time. The legacy command wrapper retains its existing `as_of`-date fallback. Fingerprint format, signal timestamp, metric/cardinality semantics and retained journals are unchanged; this is not a revision identity or unknown-time admission contract.

### 5.3 Trajectory Store (`src/core/trajectory.py`)

**Storage:** Per-item JSONL at `programs/<prog>/trajectories/<work_item_id>.jsonl`.

```python
def append_trajectory_point(program_id, work_item_id, point: TrajectoryPoint, ...) -> bool
def backfill_trajectory_points(program_id, work_item_id, points, ...) -> int
def read_trajectory(program_id, work_item_id, *, start=None, end=None, ...) -> tuple[TrajectoryPoint, ...]
```

**Change detection:** `_has_material_change()` compares `state`, `assigned_to`,
`target_date`, `risk_level`, `risk_assessment`, `risk_assessment_comment`,
`area_path`, and `tags`. Returns `False` (skip write) if all are identical.

**Backfill dedup:** Builds set of existing `(date, state, assigned_to, target_date, risk_level, area_path, tags)` tuples; only novel points appended.

---

### 5.4 Source scope, role inventory and coverage

**Source scope contract.** Completeness is never global or inferred from configuration. Before enumeration each source role resolves one immutable, versioned `SourceScopeContract` (`src/core/models.py`; data model in §2). The contract must cover:

- program, tenant/account, provider, collection/library/project and execution principal;
- query/filter and capability-contract versions;
- entity/workstream scope and expected-universe basis;
- time horizon, recurrence-expansion window and tombstone policy;
- required fields/content classes and progressive-hydration rules;
- freshness/data-as-of SLA;
- row, page, byte, call and wall-clock budgets;
- authorization, ACL, privacy, residency, retention and audience-use policy;
- `required` / `optional` / mandatory-for-vision classification.

The current model carries query/scope identity and the query hash only; the remaining content is open (open: RELO-W2.8). `FULL` is always relative to one contract hash. A contract expansion starts a new completeness population and may require backfill.

**Read-only saved scope explanation (RELO-W2.8, partial):** `vertex sources explain --program <id> [--run <id>] [--format json]` reads saved runs only, never captures or writes, and exempts the `sources` command group from startup work. It reports fixed typed failures, item/query counts, generated scope labels and empty-result proof against the preceding saved run; malformed evidence stays unrecorded and raw provider text and saved scope/query IDs are not displayed. ADO completeness requires valid scope, `FULL`, at least one read page, no cap and no failure field; a zero result also requires a real zero count. Healthy sources without that proof say `no failure recorded; completeness not recorded`. Gather and publication behavior is unchanged; no migration is required.

**Scope contraction.** A narrower query, shorter horizon, fewer collections or lower-privilege principal must not silently report `FULL` against its reduced universe (open: RELO-W2.8):

- contraction requires source-owner approval and a recorded semantic diff of what left the universe;
- no contraction is permitted during a certification window; a material scope change resets the window;
- coverage is reconciled against a provider-side inventory/export count where one exists (`resolve_oracle_result`, `src/core/gather_run_manifest.py`, records operator source-export reconciliation);
- completeness recall is sampled independently of Vertex's own query, including canary entities known to exist upstream.

The in-memory saved-query reuse check (§3) is not approval, a semantic diff or independent sampling.

**Source-role inventory.** The inventory is reconciled from two directions: inside-out (every configured and live provider/gather role) and outside-in (every evidence role each TPM decision and workflow requires). Each row reconciles `TPM decision → required evidence role → source system → provider/collection → scope contract → freshness/skew → disposition`. Every role declares business decisions supported, authority and execution principal, exact collection/query scope, delta/tombstone/history behavior, freshness and temporal-skew budget, entity-binding strategy, ACL and retention rules, disposition (`required` | `optional` | `deferred` | `excluded`), and a test fixture plus live conformance gate. An outside-in role with no provider is explicitly `unavailable` or `excluded` with a named approver; every `required` role also needs an implementation work item and conformance gate. No previously consumed source may be dropped without an `excluded` disposition and a named approver. (open: no dedicated ledger card)

| Role | Disposition |
|---|---|
| ADO work items | `required` |
| Kusto | `required` where a named query owner exists |
| IcM | `optional` (RELO-D18): stays wired and consumed, carries no completeness obligation and cannot block report readiness |
| M365 mail/calendar/Teams | `required`, WorkIQ-sourced and therefore `DEGRADED` under an expiring waiver (§13.1.1) |
| ADO pull requests, builds, pipeline runs, iterations, capacity, analytics | must be dispositioned (already consumed by gather) |
| Capacity, leave, availability (sprint planning) | must be dispositioned |
| Organizational identity, roster, role, delegation, stakeholder resolution (audience authorization) | must be dispositioned |
| Reference and program-governance documents | must be dispositioned |
| Cross-program dependencies and shared initiatives | must be dispositioned, with ACL-safe shared projections |

**Source coverage record.** Coverage extends `RealityCompletenessVector` and the gather manifest; no competing completeness store is created. Each source role records: configured; required; permission probed and result; enumeration started/completed; pages consumed and terminal cursor observed; exact targets expected/observed; discovered/hydrated/quarantined counts; delta/checkpoint persisted; data-as-of time; last successful run; truncation and budget exhaustion; errors by typed category; unavailable reason; waiver ID and expiry; bytes/tokens before and after normalization. `ChannelOutcomeEntry` (`src/core/gather_run_manifest.py`) carries permission, exact-target, quarantine and checkpoint status; `project_effective_completeness` (`src/core/effective_completeness.py`) can only downgrade. Waiver, data-as-of and byte/token fields are open (open: RELO-W2.4).

A source is `FULL` only when every applicable stage passes: permission probed, fully enumerated to a terminal cursor, every exact target hydrated, and checkpoint durably persisted — all relative to one `SourceScopeContract`. Configured-only, one-page, truncated, quarantined or relevance-query evidence is never `FULL`.

### 5.5 Source normalization

Before AI context, source records are normalized into canonical facts:

- strip duplicate email quotes and signatures while preserving source hashes (`src/core/rev/normalizer.py` strips quoted replies);
- collapse repeated Teams reply text without losing reply/reaction metadata;
- store attachment metadata separately from extracted unique text;
- content-hash unchanged records;
- preserve source, entity, timestamp, revision, trust and verification;
- select active/current slices, not entire historical registers;
- generate model context from typed facts, never from rendered reports.

### 5.6 Evidence binding and run evidence snapshot

Every material source record binds to a program entity through the existing identity/UIL/`ProgramReality` machinery: exact IDs and authored mappings first, certified local matching second, review or abstention otherwise. A binding records competing candidates; material evidence below the certified binding threshold never binds silently (open: RELO-W2.8).

After required acquisition closes, one `RunEvidenceSnapshot` (`src/core/models.py`) is pinned. Its qualified form must contain source-scope and checkpoint vectors, accepted fact IDs, `ProgramReality` revision, entity-registry version, policy/config hashes, per-source data-as-of, unresolved conflicts/gaps and the authorization profile. Verdict, context compiler, artifact, approval and outbox consume this snapshot or fail closed with a typed snapshot mismatch. The current capture is `unqualified_capture` with explicit digest-bound limitations (RELO-W2.8o capture contract); the qualified fields and typed mismatch outcome are open (open: RELO-W2.8).

### 5.7 Ingestion unit of work

For each provider page or delta batch:

1. read using the prior checkpoint;
2. validate scope, identity, schema, authorization and budget;
3. normalize and append idempotent evidence records;
4. project accepted facts;
5. atomically record the evidence commit and the next checkpoint, or leave the prior checkpoint intact;
6. replay safely after interruption;
7. periodically compare incremental state with provider samples or full rebuilds; incremental projections and a deterministic full rebuild must agree for the same snapshot.

Required fault tests cover checkpoint expiry, checkpoint corruption, crash before and after evidence commit, schema drift, duplicate page replay, tombstone loss, clock skew, disk full and quarantine reprocessing. ADO detail evidence and checkpoints share one registry transaction (§1.4, §3); atomicity across the signal store, gather manifest and registry is open (open: RELO-W2.9).

Missing source IDs or timestamps are quarantined, never fabricated or replaced by retrieval time; an empty or mismatched result is never recorded as verified hydration.


## §6 Analysis Engines

### 6.1 Trajectory Analyzer (`src/core/trajectory_analyzer.py`)

```python
def analyze_trajectories(
    trajectories: dict[int, tuple[TrajectoryPoint, ...]],
    *, window_days: int = 90, as_of: date | None = None,
) -> tuple[DriftPattern, ...]
```

| Pattern | Detection Rule | Severity |
|---------|---------------|----------|
| `eta_drift` | ≥2 target_date changes, all forward slips in window | `high` if ≥3, else `medium` |
| `chronic_reassign` | ≥3 assigned_to changes in window | `medium` |
| `state_oscillation` | ≥2 Active↔Resolved toggles in window | `medium` |
| `stale` | Zero trajectory points in window AND state is Active | `low` |

### 6.2 Altitude Guard (`src/core/altitude_guard.py`)

```python
def apply_altitude_guard(
    altitude: str,
    signals: tuple[Signal, ...],
    drift_patterns: tuple[DriftPattern, ...],
    escalation_item_id: int | None = None,
) -> AltitudeGuardResult
```

| Altitude | Filtering |
|----------|-----------|
| `satellite` | Only severity=high drift patterns, risk escalations, exec summary |
| `helicopter` | All approved signals; low-confidence shown with caveats |
| `street` | All signals including low-confidence |
| `escalation` | Only signals related to the escalation item |

### 6.3 Cascade Detector (`src/core/cascade_detector.py`)

```python
def detect_dependency_cascades(
    dependencies: tuple[Dependency, ...],
    signals: tuple[Signal, ...],
    drift_patterns: tuple[DriftPattern, ...],
    items: ..., scorecards: ..., workstreams: ...,
) -> tuple[DependencyCascade, ...]
```

When a signal or drift pattern fires on a `from_item` in program
`key_dependencies`, it surfaces downstream impact in the affected workstream
through at most two dependency edges.

### 6.4 Coverage Gap Detection (`src/core/coverage_gap.py`)

```python
def build_coverage_gaps(
    items: tuple[WorkItem, ...],
    approved_signals: tuple[Signal, ...],
    narratives: dict[str, str],
    as_of: datetime, min_age_days: int = 7,
) -> tuple[CoverageGap, ...]
```

Active items (state ∉ excluded, age > `min_age_days`, not in dormant workstreams) with no approved signals AND no narrative mention.

### 6.5 Velocity Metrics (`src/core/velocity_metrics.py`)

```python
def build_velocity_metrics(
    trajectories_by_item: Mapping[int, tuple[TrajectoryPoint, ...]],
    *, as_of: date, window_days: int,
) -> VelocityMetrics | None
```

Computes Active→Resolved throughput and cycle-time (median, P90) from trajectory state transitions. Used as a deterministic fallback when Kusto is disabled.

### 6.6 Scorecard Trends (`src/core/scorecard_trends.py`)

```python
def load_scorecard_trends(
    edition: str, current_dimensions: ...,
    archive_root: Path, history_window: int = 4,
) -> dict[tuple[str, str], ScorecardTrend]
```

Loads last N confirmed scorecards from archive. Per-dimension: current risk,
prior sequence, direction (`improving | stable | worsening | unknown`) and
consecutive-high count.

Undated fallback displays do not establish an elapsed-time window. Report prior/current comparisons render exactly two actual samples and label their direction relative to the prior issue. Escalation history renders at most the last four actual samples, with observation-count and net-change labels; fewer than two samples or an unknown value in the displayed sample set yields no trend. `BLOCKED` ranks above `HIGH` in these comparison helpers. Repeated samples and unsupported four-week/chronicity labels are not permitted. Dated-window trend qualification is a separate contract.

### 6.7 Anticipation Detector (`src/core/anticipation_detector.py`)

```python
def detect_anticipated_questions(
    *, readers: tuple[LeadershipReader, ...],
    workstreams: tuple[WorkstreamData, ...],
    drift_patterns: tuple[DriftPattern, ...],
    approved_signals: tuple[Signal, ...],
    summaries: dict[str, str],
    dependencies: tuple[Dependency, ...] = (),
    as_of: datetime | None = None,
    max_questions: int = 5,
) -> tuple[AnticipationFinding, ...]
```

Deterministic Layer 1: matches drift patterns against reader `cares_about` topics. Yields `AnticipationFinding` records for AI Layer 2 question generation.
### 6.8 Dependency Graph (`src/core/dependency_graph.py`)

`build_dependency_dag()` builds the edge DAG; `compute_blast_radius(trigger, dependencies, max_hops=2)` traverses downstream edges breadth-first by edge ID, matching the §6.3 cascade detector's two-hop limit. `load_inbound_cross_program_dependencies()` reads inbound edges from the shared `dependencies.yaml` and other programs. `record_dependency_lifecycle()` records lifecycle events (breach → schedule `BLOCKED`; closure → `RESOLVED`).

**Edge evidence:** `Dependency.evidence_tier` (`DependencyEvidenceTier`: `authoritative_relation` > `authored` > `source_statement` > `eta_co_movement` > `inferred_comention`) keeps explicit provider relations, authored edges and inferred edges distinguishable. An `inferred_comention` edge never exceeds `Confidence.LOW` and cannot become an authoritative dependency or actuation. A missing provider link is a source-hygiene gap, not proof that no dependency exists. Grounded cross-source inference may propose a candidate edge with exact supporting spans, competing entity bindings, confidence and review state; it becomes authoritative only through standing policy or human approval.

**Canonical edge (open: RELO-W4.9):** Each edge must carry `dependency_id`, predecessor/successor entity refs, relation type, `source_kind` (`provider_relation | approved_inference | authored`), provider (registered adapter name), owner from/to, required-by, state, evidence refs, observed/last-confirmed times, verification state and completeness, plus commitment state, provider/consumer acknowledgement, service expectation, breach/escalation state, resolution evidence and outcome. Provider-native relation names stay in source evidence. Implemented today: endpoints, type, status, owner, evidence tier/refs, `provider_forecast_ready_date`, `consumer_required_by_date` and date-margin fields. Critical-path and blast-radius projections must update incrementally from changed edges with periodic full-graph parity (open: RELO-W2.10).

**Cross-program edges and ACL-safe projections (open: no ledger card):**
- An edge is stored once against canonical entity identity, not duplicated per program.
- Each program reads a projection filtered by its own authorization profile; this projection is the only cross-boundary read.
- An unauthorized counterpart is projected as a typed opaque reference (existence, direction, owning organization, declared date; no title, evidence text or internal detail) and is never silently dropped.
- Shared-initiative membership carries its own authorization and is not inferred from edge visibility.
- An edge whose counterpart cannot be bound with the required confidence enters review rather than attaching to a best-guess entity in another program.
- A wrong-program leakage test has zero tolerance.
`load_inbound_cross_program_dependencies()` currently applies no authorization filter.

### 6.9 Sprint Plan (`src/core/sprint_plan.py`)

Implemented scope is specified in §10 (RELO-W4.4). `plan_sprint()` returns `SprintPlanArtifact` with selected items, deferred items with reasons, omitted IDs, point capacity and source refs. The full planner must additionally use leave, WIP limits, estimates/readiness, target dates/risk and skill/team constraints, and output a stretch set, unresolved prerequisites, capacity utilization, overcommit probability, the dependency-critical sequence, and assumptions/confidence (open: RELO-W4.4). At most one optional synthesis call may explain tradeoffs; it must not choose the feasible set.

### 6.10 Meeting Synthesis Pipeline (`src/core/meeting_action.py`)

One hybrid pipeline, in order: (1) deterministic exact-marker extraction (`extract_deterministic_meeting_actions`, `parse_action_marker_payload`); (2) typed owner/date/reference parsing; (3) removal of confidently extracted spans; (4) structured extraction over residual ambiguous spans only (`src/ai/meeting_action_extractor.py`); (5) merge and dedupe by stable action identity (`merge_meeting_actions`); (6) required source span and meeting ID (`validate_meeting_actions`); (7) human review or standing policy (`approve_meeting_action`/`reject_meeting_action`); (8) approved actions route through the outbox. Marker grammar and residual-span rules are specified in §9 (RELO-W4.5). Legacy duplicate extractors are retired after characterization parity (open: RELO-W4.5).

### 6.11 Status and Executive Synthesis Contract

The synthesis model receives the deterministic verdict, top material changes, active high/critical risks, critical-path dependency changes, required decisions/asks, completeness/freshness limitations, audience profile, evidence refs and relevant prior commitment/decision/risk outcomes. Its output schema requires through-line, what changed, consequence, action/decision, owner, deadline, confidence, claim-to-evidence map and continuity reason when a prior outcome materially changes the message. The model may improve narrative and identify hypotheses; it must not contradict the deterministic verdict, and a contradiction fails release (open: RELO-W4.2). Unsupported material claims are already release-blocked by `claim_evidence_map.evaluate_truth_consistency` (RELO-QG-05, §9).

### 6.12 Decision Brief Contract (`src/core/governance_decision_brief.py`)

A released `GovernanceDecisionBriefProposal` must carry: decision, context, at least two options each with tradeoffs and evidence refs or stated unknowns, recommendation, `consequences_of_delay`, accountable `owner_alias`, `due_date`, `follow_up_action` and evidence refs. `_validate_semantics` in `src/ai/governance_decision_brief_generator.py` enforces these at release; the dataclass stays tolerant for staged and legacy records. Quantified tradeoffs where available and an explicit recommendation rationale are required (open: no ledger card). Editorial review without these fields is not a decision brief.

### 6.13 Stakeholder Communication Contract

Budget and cooldown enforcement are specified in §10 (RELO-W4.7, `communication_budget.py`). Every audience artifact must additionally: name one accountable recipient per ask when known; segment by audience; state why-now and consequence; replace row dumps in leadership mail with drill-down links; carry `X-Unsent: 1` on drafts; and send only through the communication outbox (open: RELO-W4.7).

### 6.14 Per-Function Output Certification

Each TPM function requires a frozen holdout, a preregistered eligibility rule, and precision/recall with confidence bounds (open: RELO-W6.1, RELO-W6.9):

| Function | Certified fields | Additional required metrics |
|---|---|---|
| Meeting action extraction | action, owner, due date, source span, commitment vs. discussion | false-commitment rate |
| Decision capture | decision, alternatives considered, rationale, decider, follow-up | missed-decision rate |
| Status reporting | factual-claim correctness | omission rate, stale-claim rate |
| Sprint planning | capacity feasibility, dependency feasibility | overcommit rate against actual outcome |
| Stakeholder communication | authorized recipient, correct ask, timing | wrong-audience rate (must be zero) |
| Decision briefs | material option coverage, trade-off coverage | missing-consequence rate |

Every function also declares a minimum straight-through completion rate, a correction rate and a post-release reversal threshold; a function whose corrections exceed its threshold is demoted to advisory regardless of component gate results. The dependency holdout must label real dependencies established from meeting, mail and document evidence, not only provider-linked ones, and report `authoritative_edge_recall` and `real_dependency_recall` separately; the gap is reported to the program as a source-hygiene finding.

### 6.15 Governed Feedback Lifecycle (`src/core/governed_feedback_lifecycle.py`)

**Capture:** `record_feedback_observation()` stores typed `FeedbackTelemetry`: kind (`FeedbackKind`: generated-to-final diff, verdict/risk override, binding/owner/date/category/severity/dependency/audience correction, router abstention/false route, blocked-gate false positive/negative, action success/failure/reversal), target, evidence refs, typed before/after `FeedbackValue`, reason, actor role, snapshot ref, privacy class, retention class and approval. Raw sensitive text must not be copied into a generic learning log; only authorized references and bounded excerpts/hashes are retained.

**Improvement proposal lifecycle:** feedback observed → clustered/distilled offline → rule/prompt/example/index/threshold proposal (`ProposalKind`) → privacy and contamination review → development evaluation → frozen-holdout evaluation → human approval → shadow → promote | reject | rollback. `ProposalStatus` values: `proposed`, `evaluating`, `awaiting_approval`, `approved`, `shadow`, `active`, `rejected`, `expired`, `superseded`, `rolled_back`. Approval requires passing privacy, contamination, development and frozen-holdout evaluations; frozen-holdout evaluation must use a frozen dataset, exclude holdout examples from runtime examples and show positive review-burden reduction. `FeedbackApproval` carries approver, expiry, kill switch and rollback plan.

**Prohibitions:** No online weight update and no prompt/index self-edit. Holdout examples must never be injected as few-shot content. Every promoted proposal has a version, owner, evidence, slice results, expiry/review date, kill switch and rollback.

**Legacy learning code:** `src/ai/edit_learner.py` is retained only for forensic compatibility; the legacy distiller and its confirm-stage adapter are deleted. Typed governed-feedback promotion qualification remains open (open: RELO-W6.8).

---

## §7 Vitality System

### 7.1 Vitality Scorer (`src/core/vitality_scorer.py`)

```python
def score_vitality(
    items: tuple[WorkItem, ...], *,
    as_of: datetime,
    workstream_resolver: Callable[[WorkItem], str | None] | None = None,
    leakage: LeakageReport | None = None,
    leakage_signal_threshold: int = 5,
) -> tuple[VitalityScore, ...]
```

**Per-item scoring:**

1. **Freshness** — days since last meaningful ADO update:
   - `<7 days` → green (100%)
   - `≤14 days` → amber (60%)
   - `>14 days` → red (20%)

2. **Richness rubric** (0–100):

   | Check | Points | Rule |
   |-------|--------|------|
   | Target date present | 25 | Set and non-null |
   | Recent owner comment | 25 | By `AssignedTo` within 14 days |
   | Risk assessment | 15 | Override or custom field or risk tags |
   | Description quality | 15 | Non-empty, >50 chars, differs from title |
   | Blocker clarity | 10 | Blocked items mention blocker + owner |
   | Next step | 10 | Action verb + owner/date token in latest comment |

3. **Composite score:**
   - Pre-WorkIQ: `round(freshness_pct × 0.6 + richness_score × 0.4)`
   - Full: `round(freshness_pct × 0.4 + richness_score × 0.3 + leakage_pct × 0.3)`
   - Sparse fallback: if `total_workiq_signals < sparse_workiq_threshold` → pre-WorkIQ formula

**Unknown source time:** `freshness_days` is `None` when no latest meaningful ADO timestamp is known; `fetched_at` and the assessment clock are not substitutes. The grade remains red and uses the existing red freshness contribution in the composite. Summary and program-snapshot averages use known source ages only and carry a known/total count; with no known ages the average is `None`. A policy-only compatibility mapping preserves prior stale-threshold, ordering, and eligibility comparisons (including thresholds at or above 9999); it is never reported as an age or persisted. `VitalityArchiveEntry` retains its existing schema and bytes.

**Best-documented touch window:** Draft and confirmation count retained revision and comment timestamps in the inclusive seven-day window ending at the report's ADO data-as-of time. Timestamps are normalized to UTC, with naive values treated as UTC. The count describes retained history and does not establish that the ADO history is complete; item selection and scoring are unchanged.

**Exclusions:** Terminal states (Resolved/Closed/Removed/Done/Completed/Cut). Initial states (New/Proposed) with age <7 days. Callers derive effective exemptions with `effective_vitality_exempt_aliases()`, combining configured `exempt_aliases` with people-directory entries marked `exempt_from_vitality`.

### 7.2 Leakage Detector (`src/core/leakage_detector.py`)

```python
def detect_leakage(
    items: tuple[WorkItem, ...],
    signals: tuple[Signal, ...],
    *, trajectory_loader: Callable[[int], tuple[TrajectoryPoint, ...]],
) -> LeakageReport
```

1. Operate on the approved entity-linked WorkIQ signal set supplied by the
   caller; `load_approved_workiq_signals()` performs the `workiq/` source-family
   filter before this detector
2. For each `WI:<id>` reference: check for post-signal ADO update in trajectory
3. No post-signal ADO update → leakage event (information flowed via email/Teams but not ADO)
4. Per-owner ratio: `leaks / total_signals_for_owner`

### 7.3 ADO Semantics (`src/core/ado_semantics.py`)

Shared helpers for meaningful-update classification:
- `is_vertex_generated_comment(comment)` — detects `📊 Vertex` header
- `is_meaningful_owner_comment(comment, owner_alias)` — non-Vertex comment by assigned owner
- `is_meaningful_vitality_change(field_name)` — state/target/assignment/risk/discussion changes
- `latest_meaningful_ado_update(item)` → datetime of last meaningful change

---

## §8 Rendering System

### 8.1 Template Hierarchy

Jinja2 `FileSystemLoader` search path (in order):
1. `reports/<edition>/templates/` (selected edition overlay)
2. `templates/` (global)

**Base/support templates (6):**
- `base.email.j2` — 680px outer / 640px content table, Segoe UI font stack, inline CSS
- `base.reviewer.j2` — Two-pane reviewer HTML (CSS vars, light theme)
- `base.review_section.j2` — reviewer section shell
- `base.teams.j2` — Teams/Adaptive Card Markdown; workstream item lines show `Assigned to: <name>` or `Unassigned` for the ADO assignee, which is not presented as the owner
- `decision_brief.j2` — standalone decision brief
- `proposals_review.j2` — proposal review surface

Standalone root templates additionally include `escalation.j2`,
`meeting_close.teams.j2`, and `_kusto_tile.j2`.

**Archetype templates (6):**
- `archetypes/detailed.j2` — full weekly newsletter
- `archetypes/continuity.j2` — band scorecard + chapter layout
- `archetypes/condensed.j2` — daily digest
- `archetypes/narrative.j2` — narrative-driven
- `archetypes/deck.j2` — LT deck Markdown
- `archetypes/lookback.j2` — quarterly retrospective

**Partial templates (38):** the `templates/partials/*.j2` inventory is generated
by `scripts/derive_spec_counts.py`-style filesystem inventory rather than a
hand-maintained count. It includes the stable contract partials (`health_banner`,
`scorecard`, `exec_summary`, `workstream`, continuity partials and provenance)
plus support partials for Kusto groups, KPI bars, chart bodies, projector
typography, review calibration and nudge rendering.

### 8.2 Archetype Selection

```python
# In html_renderer.py _select_template():
LOOKBACK                    → archetypes/lookback.j2
DETAILED/FOCUSED+continuity → archetypes/continuity.j2
NARRATIVE                   → archetypes/narrative.j2
CONDENSED                   → archetypes/condensed.j2
DETAILED/FOCUSED (default)  → archetypes/detailed.j2
```

For `DECK` edition type, `DeckRenderer` is used instead of `HTMLRenderer`.

**Note:** `FOCUSED` routes to the same templates as `DETAILED` — the difference is in the ordering and visibility rules, not the archetype. Explicit section filters still win, but when no explicit filter is present the focused path may keep authored sections visible if registry preview relevance plus authored narrative show that the section still carries live reporting context. The legacy `digest.j2` template and `digest` edition type are no longer accepted; use `condensed.j2` and `condensed`.

### 8.3 RenderContext (`src/core/html_renderer.py`)

The master render payload (frozen dataclass; the code definition is
authoritative):

| Field | Type |
|-------|------|
| `title`, `subtitle`, `preheader` | `str` |
| `report` | `ReportData` |
| `edition_meta` | `EditionMeta` |
| `layout_mode` | `str` (default `"dashboard"`) |
| `health` | `HealthSummary \| None` |
| `top_items` | `tuple[Top3Item, ...]` |
| `scorecards` | `tuple[ScorecardData, ...]` |
| `kusto_sections` | `tuple[KustoSectionData, ...]` |
| `ado_vitality` | `AdoVitalitySectionData \| None` |
| `workstreams` | `tuple[WorkstreamData, ...]` |
| `scorecard_packets` | `dict[str, dict[str, ScorecardEvidencePacket]]` |
| `eta_forecasts` | `dict[int, ETAForecast]` |
| `continuity` | `ContinuityRenderData \| None` |
| `template_contract` | `TemplateFamilyContract \| None` |
| `is_dry_run` | `bool` |
| `header_label` | `str \| None` |
| `footer_label` | `str \| None` |
| `auto_suggestions` | `tuple[Top3Item, ...]` |
| `forwarding_context` | `str \| None` |
| `decision_strip_ack_required` | `bool` |
| `exec_summary_citations` | `tuple[Citation, ...]` |
| `manifest` | `RunManifest \| None` |
| `sections` | `tuple[SectionLink, ...]` |
| `prior_date_label` | `str \| None` |
| `changes_url` | `str \| None` |
| `item_urls` | `dict[int, str]` |
| `scorecard_deltas` | `dict[str, dict[str, ScorecardDelta]]` |
| `scorecard_urls` | `dict[str, str]` |
| `workstream_urls` | `dict[str, str]` |
| `workspace_root` | `str \| None` |
| `mobile_safe_scorecards` | `str \| None` |
| `show_footer` | `bool` |
| `hidden_render_sections` | `frozenset[str]` |
| `exec_summary_chart` | `KustoSectionData \| None` |
| `projector_profile` | `bool` |

**Shared report health presentation:** `report_health._build_health_summary()`
retains all dimensions in `total_count`, including unclassified/Unknown
assessments. `HealthSummary.needs_input_count` derives the difference from
High/Medium/Low/Done counts; `health_state` resolves Critical (three High),
At Risk (High), On Track (Medium), Healthy (nonempty, entirely Low/Done),
otherwise Needs Input. Overall risk preserves High/Medium before Unknown;
unassessed input precludes overall Low/Done. HTML and Teams consume the shared
state, and the email subject uses Healthy only for that state.

Prior counts retain an additive `needs_input` count. Incomplete current/prior
coverage suppresses count-delta display, summary improvement/degradation and
prior risk-load comparison; `risk_load_incomplete` qualifies the retained
numeric diagnostic. New-High trajectory and existing Critical reason remain.
Missing assessment suppresses healthy streak and default all-clear asks,
without overriding explicit author asks/BLUF or Top3 items. Empty reports
request assessment. No new persisted snapshot schema, full verdict engine,
forecast/trust policy or authority is introduced.

### 8.3a DraftState (`src/commands/report_pipeline/assemble_stage.py`)

The internal draft state model used for `--diff` mode comparison. Serialized to `issue_NNN.draft.json`.

```python
@dataclass(frozen=True, slots=True)
class DraftState:
    issue_number: int
    generated_at: datetime
    ado_data_as_of: datetime
    edition_type: EditionType
    items: tuple[WorkItem, ...]
    workstream_blurbs: dict[str, str] = field(default_factory=dict)
    ai_prompt_versions: dict[str, str] = field(default_factory=dict)
    ai_confidences: dict[str, str] = field(default_factory=dict)
    ai_trace_run_id: str | None = None
    kusto_sections: tuple[KustoSectionData, ...] = ()
    override_snapshot: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    program_fact_snapshot: ProgramFactSnapshotDraftState | None = None
    run_evidence_snapshot_sha256: str | None = None
    program_verdict_observation_sha256: str | None = None
    chart_gate_evidence_sha256: str | None = None
    routed_chart_sections: tuple[KustoSectionData, ...] | None = None
    top_3_now: tuple[str, ...] = ()
    exec_summary_text: str = ""
    gather_run_id: str | None = None
    gather_run_hash: str | None = None
    program_context_sha256: str | None = None
```

### 8.4 Section Dispatch

`_build_ordered_sections` maps section IDs to `RenderSection` objects with `kind` values:
`"health"`, `"provenance"`, `"top_3"`, `"exec_summary"`, `"charter_review"`,
`"assumption_lifecycle"`, `"incident_learning"`,
`"retrospective_intelligence"`, `"selected_changes"`, `"scorecard"`,
`"kusto"`, `"kusto_group"`, `"ado_vitality"`, and `"workstream"`.

Section IDs use namespacing: `scorecard:<anchor>`, `kusto:<id>`, `workstream:<id>`.

If a `template_contract` is present, its `.order` list drives ordering (with `scorecards:all` / `kusto:all` expansion). Otherwise `_default_section_order` is used.

### 8.5 Outlook HTML Constraints

- Inline `style=""` on every element — no `<style>` blocks
- `<table>` layout with `cellpadding="0" cellspacing="0"` — no `<div>` layout containers; the hidden preheader `<div>` is the one allowed email-client exception
- Max 680px outer, 640px content area
- Font: `Segoe UI, -apple-system, Roboto, Helvetica, Arial, sans-serif`
- Hex colors only — no CSS variables, `rgb()`, or `hsl()`
- Images: CID or base64 ≤100KB; prefer Unicode emoji
- No JavaScript, no media queries

For newsletter dry runs, `--projector-preview` renders a second HTML document from the same `RenderContext` with the projector profile enabled. The validation stage applies the editorial ban-list to both renders. The output stage writes the second document as `issue_NNN.projector.html` beside the ordinary draft HTML. Email, manifest and confirmation continue to use the ordinary draft. Deck and lookback editions have their own render paths and reject this flag.

`vertex report --structured-runner` is an explicit W1.6 shadow/qualification
switch for report AI synthesis. It is default-off, threads through
`StageContext` and selects the existing request-bound structured-runner
implementations for executive-summary, workstream-blurb and lookback
retrospective generation. The
legacy report AI paths remain the default; the flag does not authorize
publication, delivery or a default-route cutover. Report output and
`RunManifest` evidence remain shared across the two paths.

`vertex synthesize --structured-runner` applies the same default-off boundary
to workstream synthesis. The command passes the flag into
`synthesize_workstream`; the runner path requires a pinned `RunnerContext`,
while omission preserves the legacy synthesizer. Proposal staging, grounding,
review and persistence remain shared and unchanged.

`vertex summarize --structured-runner` threads the same opt-in boundary through
`summarize_program` to every selected workstream. Omission preserves legacy
incremental summary generation; the flag only selects the pinned summary
runner, while summary-store, reset and review behavior stay unchanged.

`vertex prep --structured-runner` opts the satellite-prep anticipation stage
into the pinned `anticipation_engine` path. Omission preserves legacy
anticipation generation; prep workspace resolution, review evidence, writing
and editorial output contracts are unchanged.

`vertex confirm --structured-runner` opts claim extraction into the pinned
`claim_extractor` path. It remains a draft/confirmation helper behind the
existing calibration and evidence gates. Default and `--legacy-regex-extractor`
behavior are unchanged, and confirmed snapshot writes still have only the
single sanctioned `commands/confirm.py` path.

`vertex decision-brief --ai --structured-runner` opts only the AI enrichment
step into the pinned `decision_brief_advisor` path. `--ai` remains the
independent invocation authorization; without it, the structured-runner flag
has no effect. Loading pending proposals, rendering, and output paths are shared.

`vertex program-synthesizer-pilot compare --structured-runner` selects the
structured runner for only the candidate A/B arm. The baseline arm and blind
human-comparison record remain unchanged, so this evaluation command still
does not establish a production default cutover.

`vertex review-full --structured-runner` opts only reviewer anticipation into
the pinned `anticipation_engine`; report ingestion, review rendering and
optional adaptive-card output remain unchanged. Edition-based `ask` AI fallback
is intentionally runner-required and has no safe direct-provider legacy path.

`vertex gather --structured-runner` opts WorkIQ M365 topic routing into
`M365TopicRouter`'s pinned runner. Omission uses `KeywordM365TopicRouter`;
explicitly injected routers still take precedence, and all source acquisition,
review-gating and signal persistence remain shared.

### 8.6 Color System (Single Source: `jinja_filters.py`)

```python
RISK_COLORS = {
    "blocked": {"bg": "#C00000", "fg": "#FFFFFF", "border": "#FFFFFF", "icon": "🔴", "label": "Blocked"},
    "high":    {"bg": "#E97132", "fg": "#000000", "border": "#FFFFFF", "icon": "🔴", "label": "High"},
    "medium":  {"bg": "#FFE699", "fg": "#000000", "border": "#BF8F00", "icon": "🟡", "label": "Medium"},
    "low":     {"bg": "#B4E5A2", "fg": "#000000", "border": "#4EA72E", "icon": "🟢", "label": "Low"},
    "done":    {"bg": "#4EA72E", "fg": "#000000", "border": "#FFFFFF", "icon": "✅", "label": "Done"},
    "unknown": {"bg": "#C00000", "fg": "#FFFFFF", "border": "#FFFFFF", "icon": "⚪", "label": "Needs Input"},
}

DELTA_COLORS = {
    "risk_up":       {"bg": "#FEE2E2", "fg": "#B91C1C"},
    "risk_down":     {"bg": "#D1FAE5", "fg": "#047857"},
    "new":           {"bg": "#DBEAFE", "fg": "#1E40AF"},
    "closed":        {"bg": "#D1FAE5", "fg": "#047857"},
    "eta_changed":   {"bg": "#FEF3C7", "fg": "#92400E"},
    "owner_changed": {"bg": "#FEF3C7", "fg": "#92400E"},
    "unchanged":     {"bg": "#F3F4F6", "fg": "#4B5563"},
}
```

### 8.7 EML Writer (`src/core/eml_writer.py`)

```python
def build_eml_bytes(
    to, cc, subject, html_body, text_body,
    from_display_name, from_email, generated_at, mark_as_draft=True,
) -> bytes

def write_eml(path, eml_bytes) -> Path
```

Produces RFC 2822 `.eml` file with `X-Unsent: 1` for draft marking.

---

### 8.3 Chart Pipeline

The chart pipeline extends Kusto sections (`render_as: chart_image`) with a gather-time cache, renderer registry, placement routing, and quality gates. PNG is the only chart artifact format for confirmed publish.

**Offline continuity placement (RELO-W3.5, OD-11a):** Continuity renders no normal Kusto chart section, preserving its chapter-based layout. When `kusto_sections` contains selected degraded/offline entries, the continuity archetype inserts one compact `KPI data unavailable` table immediately after the executive summary and before jump links. Each row names the selected KPI/query/source and renders the retained `Unavailable` message; available chart output remains on its existing routes. This presence rule prevents selected offline metrics from disappearing, without treating them as chart data or creating a new telemetry section.

**Exact lookback KPI window:** Online lookback constructs a `KustoTemplateContext` from the selected archive's earliest `ado_data_as_of` and latest `ado_data_as_of`. When exact-window mode is enabled, a selected query must contain both `{date_from}` and `{date_to}` and may not rely on relative `{date_range}`. The renderer substitutes UTC ISO values and the selected lookback data-as-of cutoff. A query without that contract is not executed; it becomes a degraded `Unavailable` section, emits QG-20/21/22 evidence and cannot silently represent the execution-time relative period. Normal weekly/detailed rendering retains the existing `date_range` behavior.

**Chart placement refusal:** `_route_chart_placements` attaches a chart only when its configured target is currently present and nonempty. A hidden/empty/missing exec-summary or workstream target, duplicate exec-summary target, or unknown placement produces a degraded, non-renderable placement row with `chart_blocks_publish=true`; it is never rerouted to standalone. The draft and confirmation paths run the same rule, and confirmation re-evaluates current overrides/visibility and adds the resulting QG-22 failure before archive writing. Standalone placement remains explicit and unchanged.

#### Registry

```python
class ChartRendererRegistry:
    def register(self, renderer_id: str, renderer: ChartBuilder) -> None  # renderer_id must contain "::"
        def get_renderer(self, renderer_id: str | None) -> ChartBuilder
    def merge(self, other: ChartRendererRegistry) -> None

def build_default_registry() -> ChartRendererRegistry  # auto-discovers CHART_RENDERERS in src/core/charts/*
```

`src/core/chart_renderer_registry.py` is the single runtime registry. `build_default_registry()` walks `src/core/charts/`, imports modules exposing `CHART_RENDERERS`, and registers namespaced IDs such as `vertex::declarative` and `acme::deployment_velocity`. There is no second registry in `src/core/charts/__init__.py`.

#### Theme Context

```python
@dataclass(frozen=True, slots=True)
class ChartThemeContext:
    primary_color: str = "#2563EB"
    success_color: str = "#16A34A"
    warning_color: str = "#D97706"
    danger_color: str = "#DC2626"
    muted_color: str = "#6B7280"
    grid_color: str = "#F3F4F6"
    font_family: str = "Segoe UI, -apple-system, Roboto, Helvetica, Arial, sans-serif"
    font_size_pt: int = 9

@dataclass(frozen=True, slots=True)
class ThemeContext:
    content_width_px: int = 608
    chart: ChartThemeContext = field(default_factory=ChartThemeContext)
```

`build_theme_context()` is a standalone factory that returns a `ThemeContext` from active edition config.

#### Cache Store (`src/core/chart_cache_store.py`)

Zone A. PII pre-scrub contract enforced at write time (`pii_prescrubbed=True` required). 5 MiB per-entry cap. Eviction formula: `max(ttl * 3, 168)` hours.

Chart gather and report rendering scrub rows before rendering or writing cache;
an unavailable or failing scrubber withholds the rows. Gather rechecks a
matching fresh cache before accepting it and refreshes when scrubbing would
change its contents. This does not inspect or erase historical cache bytes.
Numeric values anywhere under a recognized phone or SSN column are rejected,
including values inside nested mappings and sequences. Strings under those
columns are also rejected if they retain digits after scrubbing; this may
withhold benign digit-bearing labels. Other numeric columns retain their
existing behavior.
The store trusts its caller's pre-scrub assertion, and the scrubber's recognized
patterns are not a complete PII classification.

Decimal or non-finite float row cells are refused before a chart-cache directory
or entry is created or replaced; exact Decimal cache storage is not implemented.
Existing cache rows that parse as non-finite floats are refused and logged
without changing the entry, so chart gather executes live. Chart gather preserves
Decimal cells through sanitization so a write refusal is an explicit integration
error; other queries continue. Live report writeback logs a refusal without
changing the successful observation. Independent stale-cache eviction retains its
existing behavior. Gather cache-write errors and report writeback warnings use
fixed reasons rather than arbitrary exception text; cache-read failures and the
gather eviction warning likewise omit exception text. Invalid UTF-8 cache files
are treated as corrupt on read without rewriting them. This does not qualify
other diagnostics or cache filenames as PII-safe.

```python
def write_chart_cache(
    program_id: str, query_id: str, rows: list[dict[str, Any]],
    captured_at: datetime, chart_config_hash: str, *,
    programs_root: Path, pii_prescrubbed: bool,
    query_contract_hash: str | None = None,
) -> Path | None
def load_chart_cache(program_id: str, query_id: str, *, programs_root: Path) -> ChartCacheEntry | None
def chart_cache_age_hours(entry: ChartCacheEntry, now: datetime | None = None) -> float
def evict_stale_caches(program_id: str, *, programs_root: Path, max_age_hours: int = 168) -> int
```

#### Rendering Decision (kusto_rendering.py)

For a Kusto query with `chart_config` set:
1. Try live render via registry → write result back to cache.
2. If live fails → fall back to cache.
3. If cache miss → fall back to table.
4. Zero-row policy: `fallback_on_empty_rows=True` → table; `False` → placeholder PNG card (608×200px, `#F3F4F6` background).

Internal `render_mode` values: `"chart"` for registry path, `"chart_image"` for legacy path. YAML authoring always uses `render_as: chart_image`.

Caught authentication and query failures use fixed messages instead of
provider exception text in chart-gather errors and Kusto report warnings and
observations. Query identifiers and target metadata, degraded and publish-gate
behavior, existing cache contents, and continuation to later queries are
unchanged. This does not sanitize provider-internal logs, other diagnostics or
historical records.

The current report configuration path carries the publish-blocking and TTL
fields from golden queries, but does not yet carry their chart renderer,
configuration, attachment or empty-row settings. Cache fallback in the
rendering decision above is not yet wired into the live report path.

The declarative renderer warns and skips configured Y columns missing from
the result. Its legend, generated trend and alt text, and series metadata
describe only the surviving columns in their plotted order; nonempty
authored alt text is retained. If no Y column remains, rendering fails. This
skip policy does not establish result completeness.

The built-in declarative and deployment-velocity renderers plot finite Decimal
Y values at the existing float precision, including ordinary rounding. They
refuse numeric Y values that are non-finite, overflow a float, or are nonzero
Decimals that underflow to float zero, with a warning that omits the value.
They also withhold a trend if its calculated percentage is non-finite. On live
renderer refusal, the current caller warns and falls back to the table without
a chart-cache write, while recording the query observation as successful. A
required-chart failure marks the table section degraded and blocks QG-22;
otherwise the fallback section is not degraded. This is not source validation.
Caught rendering exceptions produce a warning with the configured query ID but
without exception text. Other diagnostics, configured identifiers and
historical records are not covered by this correction.

An initial PNG over 102,400 bytes is refused. Above the 80,000-byte target,
line, bar and scatter charts are retried at reduced height with the same
configured goal lines; stacked-bar and combined charts keep the initial
render. The declarative renderer reuses an Agg canvas for layout and saving
on each figure. The final PNG is also refused if it exceeds 102,400 bytes.

In ordinary draft validation, when charts are enabled, QG-20/21/22 run for explicit chart settings, active
chart queries, rendered chart sections, or required chart failures retained
before fallback. With no chart settings and no active chart work, they are
omitted. Disabled charts do not run these gates. Confirmation retains an
explicitly failed draft QG-21 or QG-22 as a non-forceable failure and refuses
malformed recorded chart-gate results. Ordinary enabled-chart drafts retain
compact freshness fields for degraded publish-blocking sections from the
pre-routing and pre-fallback gate inputs in manifest metadata. When the draft
is written, a digest in its state binds that evidence, the recorded QG-21/22
results, the manifest identity, the effective edition type, post-routing
Kusto sections and routed-away chart sections. The manifest records the routing
capture version and type so confirmation can refuse a
changed draft type without disallowing a report's edition-type override.
Confirmation refuses a mismatch, chart evidence without the digest, or an ordinary draft's
recorded QG-22 pass without either artifact, and requests draft regeneration.
When the draft recorded a passing QG-22, confirmation checks those fields and retained
post-routing sections against their capture timestamp and TTL at confirmation
start and again under the archive evidence fence before checkpoint and snapshot
writes. A failure at the fence blocks with CLI exit 3. It refuses invalid present
blocking flags, degradation flags for blocking sections, and freshness fields
for degraded blocking sections. This is negative-only containment: the retained
binding is a consistency check, not authentication, and legacy or lookback
evidence may be absent. Older chart bindings do not include the effective edition type or routed
sections. Removing the evidence, its reference and type marker while
changing the draft type to lookback can still resemble an older lookback draft;
without a recorded QG-22 pass, removing both evidence and its reference is
indistinguishable from an older unbound draft.
Passing or absent results do not establish confirmation-time eligibility;
QG-20 and QG-21 are not re-evaluated. A chart may expire after the fence check
and before archive completion. Complete evidence provenance, legacy handling,
other layout placement and full confirmation-time evaluation remain unresolved.

#### Placement Routing (render_stage.py)

`_route_chart_placements()` dispatches sections by `section_placement`:
- `"workstream:<ws_id>"` → `WorkstreamData.attached_charts`
- `"exec_summary"` → `RenderContext.exec_summary_chart` (at most one)
- `"standalone"` → normal `kusto_sections` list

For ordinary chart-bound dashboard drafts, confirmation restores retained chart
images and replays executive-summary and matching visible-workstream placements.
In draft and confirmation, a chart targeting a missing, hidden or invisible
workstream creates a publish-blocking placement failure; it is never rerouted
to standalone. Confirmation applies the current `removed_sections` render
filter, so a routed executive chart hidden with its section is not reintroduced
after review.
The narrative HTML template also honors explicit executive-summary removal
for a chart attached to that section.
Existing standalone chart fields are also restored for legacy drafts, which
cannot recover previously discarded routed sections. The confirmation
chart-cache index still uses post-routing sections and live cache entries; it
does not establish complete routed-chart provenance.

The HTML chart partials use the registered UTC `format_datetime` filter for
capture and cache timestamps. Their alt text retains `{title} chart` when
there is no message and includes the existing message when present. The
affected Kusto title and message are rendered as literal text, including in
chart attributes; this does not change global template escaping.

The existing Fleet Parity group keeps its section identity, ordering and
visibility rules. Detailed/focused and lookback email render its chart
members with the same body as standalone charts; Teams uses the same chart
summary as standalone output. Grouped messages are literal HTML text, and
grouped metric rows do not rely on an unavailable parent-loop property.


### 8.8 Editorial-newsletter SharePoint renderer (`src/core/magazine/`)

The renderer consumes a `ResolvedIssue`, runs only after fixed magazine gates pass and returns `RenderArtifacts`. `renderer.py` emits byte-identical `canvas.json` and `payload.json` for equal inputs and renderer version. `render_reference_fixture()` uses `RenderMode.reference_comparison` and follows the same normal renderer path; it cannot produce an archive release.

Five registered primitives are validated at edition load: `featured_single` and `grid_2` accept stories, `steps` accepts practices, `rows` accepts updates, and `about` accepts configured groups rather than items. Primitive output is a typed block serialized into SharePoint controls. Empty optional sections render no heading or zone; a required empty `featured_single` fails MG-6. A one-item `grid_2` section uses the full 12-column width. About groups serialize in deterministic rows of three 4-column cards. The intro starts its own row, and the closing follows after the last group row.

The title web part is retained with configured topic and banner identity; the topic has no 24-character cap. Section boundaries use `zoneEmphasis`; text controls use the provider's inline-style allowlist, and configured card CTAs are links rather than Button web parts. Tables inside tinted cells, `fontColor*` classes, `highlightColor*` classes and non-HTTPS authored links are refused; in-page `#anchor` links are allowed. A group link or static-line URL may be absent; when absent, no link control or anchor is emitted. Link decoration is `text-decoration:none` for `none`, or omitted for null. Headline fact dates use `Mon D` rather than ISO; evidence labels remain data and are not printed. Palette and text pairs meet 4.5:1 contrast and exclude red, orange and amber. Render controls have stable IDs derived from the input/render identity. The render-stage email-safety gate requires `border-style:none` on every table and cell; empty decorative cells use `padding:0 !important`; whitespace-only or `&nbsp;`-only cells, gradients, `rgba`, solid borders and em dashes are refused. Large numbers carry their size class on `strong`.

`RenderArtifacts` contains `canvas_json`, `payload_json`, `preview_html`, `expected_json` and a manifest. The manifest hashes each artifact and binds input digest, renderer version and render digest. `render_payload()` returns the exact serialized payload; neither the renderer nor preview opens a provider connection.


## §9 Storage Layer

### 9.1 Snapshot Store (`src/core/snapshot_store.py`)

```python
ARCHIVE_ROOT = REPO_ROOT / "archive"  # legacy compatibility root; canonical program reads resolve selected archive paths
LOCK_MAX_AGE = 1800  # 30 minutes

def write_confirmed(
    edition: str, issue_number: int, snapshot: Snapshot,
    archive_root: Path = ARCHIVE_ROOT, promote: bool = True,
    acquire_lock: bool = True,
) -> Path
```

**Atomic write pipeline:**
1. Check for orphaned staging → raise `StateError` if found
2. `ArchiveLock` context manager — hold a nonblocking exclusive OS guard before checking PID + timestamp metadata; refuse recent abandoned metadata (<30 min)
3. Write to `staging/snapshots/issue_NNN.snapshot.json` via `_write_atomic_json`
4. If `promote=True`: `os.replace()` staging → final, then `shutil.rmtree(staging_root)`
5. Exception → `shutil.rmtree(staging_root)` cleanup

**Archive exclusion:** `ArchiveLock` holds an exclusive `portalocker` lock
on the persistent, empty `.archive.guard` sidecar from before inspecting
`.lock` through metadata cleanup. The guard is never unlinked: changing its
inode could split exclusion. Contention or unavailable locking raises
`StateError`; file I/O errors remain visible. An active guard holder cannot
be displaced when its metadata reaches 30 minutes. Normal exit removes
`.lock` before releasing the guard. Process exit releases the OS lock but
may retain metadata; the existing 30-minute admission rule for abandoned
metadata and malformed-metadata handling remain.

This protocol covers same-host cooperating archive writers using the new
implementation, including confirmation and reconciliation. The empty
guard's existence does not indicate an active operation. Mixed old/new
writers, writers ignoring the guard and network/cross-host exclusion remain
unqualified. The separate confirmation evidence fence covers participating
fact and selector operations; neither mechanism establishes whole-input
capture consistency or full competing-confirmation acceptance.

**File naming:** `issue_{issue_number:03d}.snapshot.json` (zero-padded 3-digit).

### 9.2 Archive Store (`src/core/archive_store.py`)

```python
def read_archive_index(edition, archive_root) -> ArchiveIndex
def find_latest_confirmed_entry(index, before_issue_number=None) -> ArchiveEntry | None
def read_scorecard_history(edition, archive_root) -> tuple[dict, ...]
```

**Archive paths** (`ConfirmedIssueArchivePaths`):
```
programs/<prog>/archive/<edition>/
  index.json, scorecards.json, vitality.json
  snapshots/issue_NNN.snapshot.json
  html/issue_NNN.html
  md/issue_NNN.md
  eml/issue_NNN.eml
  manifests/issue_NNN.json
  overrides/issue_NNN.yaml
  review/issue_NNN.review.yaml
  narratives/issue_NNN/
```

**Archive-index reconciliation:** `scripts/reconcile_archive_index.py` uses the explicitly selected program's `archive/<edition>` for index reads/writes, canonical files, locks and staging checks; it does not infer a second programs root from a program-local archive path. Existing editionless archive fixtures remain supported, and edition identifiers must still be bare names. Readd dry-run prints the plan without writing, verifies that required snapshot/HTML/Markdown/manifest paths are files and that the snapshot is readable, and returns exit 1 with an error when these checks fail. This is not complete publication-eligibility validation or a guarantee of later apply admission. Apply retains existing metadata/unrelated entries and refuses live locks or nonempty staging at that same root. Existing ArchiveLock race limitations remain; no real archive repair is authorized by this implementation.

### 9.3 Override Store (`src/core/overrides_store.py`)

```python
NEEDS_INPUT_VALUE = "❓ Needs input"
```

**OverridesDocument** fields: `issue_number`, `top_3_now`, `scorecards`, `focused_include`, `edition_intro`, `chapter_subtitles`, `chapter_owner_overrides`, `forwarding_context`, `health_bluf`, `leadership_ask`, `show_orientation`, `decision_strip_ack`, `removed_dimensions`

**Merge semantics:** For each expected dimension: existing → preserve; new → `DimensionOverride(risk=None)`; missing from expected → `removed_dimensions`. Never silently drops author data.

### 9.4 Narrative Store (`src/core/narrative_store.py`)

Files at `programs/<prog>/narratives/issue_NNN/<section_id>.md`, with section proposal sidecars at `programs/<prog>/narratives/issue_NNN/proposals.jsonl` and confirm-time accepted sidecars archived as `archive/<edition>/narratives/issue_NNN/proposals_accepted.jsonl`.

- `load_narratives(edition, issue_number, ...) -> dict[str, str]`
- `strip_scaffold_comments(text) -> str` — removes `<!-- ... -->` scaffold markers
- `REMOVED_SECTION_MARKER` — sentinel for suppressed sections
- `write_narrative_section(edition, issue_number, section_id, text, ...) -> Path` — atomic narrative replacement helper used by `apply-proposals`

### 9.4a Section Proposal Store (`src/core/section_proposal_store.py`)

- `load_proposals(program_id, issue_number, ...) -> tuple[SectionRevisionProposal, ...]`
- `append_proposal(proposal, program_id, issue_number, ...) -> Path`
- `update_proposal_status(proposal_id, new_status, accepted_text=None, rejection_reason=None, ...) -> SectionRevisionProposal`
- `supersede_pending_proposals(program_id, issue_number, ...) -> tuple[SectionRevisionProposal, ...]`
- `write_accepted_proposals_archive(proposals, archive_dir) -> Path`

**Recognized section replay (RELO-W0.15o):** Either `proposal_id` or `evidence_brief` identifies a section-proposal row for existing required-field parsing. A missing counterpart fails instead of silently exposing an older accepted state. Mixed hint records and historical rows with neither section discriminator retain their existing handling; this does not establish blanket journal-schema validation or change review authority.

Core proposal models live in `src/core/models_v2.py`: `SectionEvidenceBrief`, `SectionRevisionProposal`, `SectionRevisionStatus`. Nudge artifacts (`FullHygieneRow`, `FullHygieneSection`, `FullHygieneWorkstreamGroup`, `FullHygieneArtifacts`) and the config/state models (`NudgeConfig`, `NudgeSectionSpec`, `NudgeSectionCriteria`) live in `src/core/nudge_models.py`; the query layer (`build_nudge_wiql`, `fetch_section_candidates`, `NudgeADOClient`) lives in `src/core/nudge_query.py`; and state persistence (`load_nudge_state`/`record_nudge_state`/`update_nudge_state`/`reset_nudge_item_state`) lives in `src/core/nudge_state_store.py`.

### 9.5 Review Status Store (`src/core/review_status_store.py`)

YAML at `publications/<edition>/review_status.yaml`.

States: `pending` → `sent` → `approved` | `changes_requested` | `rejected` | `skipped_no_delta`. Archived on confirm.

### 9.6 Claim Tracker (`src/core/claim_tracker.py`)

```python
MAX_CLAIMS_PER_CONFIRM = 20
_DUE_DATE_DEDUP_WINDOW_DAYS = 7
_SIMILARITY_THRESHOLD = 0.82
```

**Claim hints:** `"expected by"`, `"expect by"`, `"targeting"`, `"on track for"`, `"will deliver by"`, `"scheduled for"`, `"follow up by"`, `"commit to"`

**Ask hints:** `"need decision"`, `"needs decision"`, `"decision required"`, `"need lt decision"`, `"ask:"`, `"request decision"`

**Extraction:** `confirm.py` orchestrates an AI-first extraction path when `ai.enabled` and claim-extractor mode permit it, passing a validated `ClaimExtractionResult` DTO into `claim_tracker.py` for deduplication and persistence. Regex extraction remains the deterministic fallback for disabled AI, transient AOAI failure, and explicit `--legacy-regex-extractor` runs. Decision asks are prioritized. Truncate to `MAX_CLAIMS_PER_CONFIRM`. Dedup: same `entity_refs` + due dates within 7 days + text similarity ≥0.82.

The archive transaction passes the applied issue's `removed_sections` to post-confirm claim tracking only; recovery reads the archived overrides when no in-memory value is available. If a matching narrative was supplied to extraction, the tracker reruns on visible archived narratives before persistence (including regex fallback) rather than retaining the precomputed result. Section matching normalizes hyphens and underscores and recognizes `workstream:` and `chapter:` IDs without conflating them. The first tracking run keeps `--structured-runner` when selected; the recovery record does not retain that flag. The original extraction and its `RELO-QG-05` gate are unchanged.

**Claim evidence disposition (RELO-W4.8):** Claim and decision-ask output share `evidence_refs`, with legacy `entity_refs` retained for read compatibility. Before persistence, `claim_tracker.py` evaluates the shared field through `claim_evidence_map.py`; unsupported or dangling evidence is retained as a bounded warning in the write result. Before confirmation, the `RELO-QG-05` stage evaluates the same captured invocation's attributable ADO items and hard-blocks missing, unsupported, dangling or non-`WI:<id>` material-claim references without force, rewrite or coercion. Decision asks remain outside this claim-only gate.

**ID generation:** Deterministic via `uuid5(NAMESPACE_URL, "<kind>|<fields>")`.

**Storage:** Append-only JSONL at `programs/<prog>/journal/claims.jsonl` with `portalocker.LOCK_EX`.

### 9.7 Summary Store (`src/core/summary_store.py`)

Rolling per-workstream Markdown at `programs/<prog>/summaries/ws_<id>.md`.

```python
def load_summary(program_id, workstream_id, ...) -> RollingSummary | None
def save_summary(program_id, summary: RollingSummary, ...) -> Path
```

`RollingSummary` embeds JSON metadata block in Markdown header.

### 9.8 Workstream Registry (`src/core/workstream_registry.py`)

Optional registry at `programs/<prog>/workstream_registry.yaml`.

Responsibilities:

- load authored workstream lifecycle/background/stakeholder memory when present
- derive fallback entries from slice contracts when absent
- build `WorkstreamIssueSnapshot` from current scorecard packet membership, slice contracts, and authored narratives
- render draft-time Markdown and JSON snapshots for operator review

Draft artifacts:

- `publications/<edition>/issue_NNN.workstream_snapshot.json`
- `publications/<edition>/issue_NNN.workstream_snapshot.md`
- `publications/<edition>/issue_NNN.workstream_associations.json`

The draft-time association artifact is inspectable in `--dry-run` and includes provenance such as `curated_slice`, `slice_membership`, `query_derived`, `area_path_derived`, and `narrative_reference`.

### 9.9 Workstream Association Store (`src/core/workstream_association_store.py`)

Durable JSONL store at `programs/<prog>/journal/workstream_associations.jsonl`.

```python
def append_workstream_association_records(program_id, records, programs_root=PROGRAMS_ROOT) -> Path
def read_workstream_association_records(program_id, programs_root=PROGRAMS_ROOT) -> tuple[WorkstreamAssociationRecord, ...]
```

Behavior:

- append-only with `portalocker`
- written only on successful non-dry-run confirm
- source of long-memory workstream↔ADO association history across issues

### 9.10 Backend-Aware Store Layer (`src/core/sqlite_stores.py`, `store_factory.py`, `file_stores.py`)

Vertex supports two storage backends for signal and trajectory stores, selectable per-program via `program.yaml → storage_backend: file | sqlite`.

**`src/core/store_factory.py`** — dispatches store construction based on `storage_backend`:

```python
def build_signal_store(
    *, storage_backend: str | None = None,
    program_id: str | None = None,
    programs_root: Path = PROGRAMS_ROOT,
) -> SignalStore
def build_trajectory_store(
    *, storage_backend: str | None = None,
    program_id: str | None = None,
    programs_root: Path = PROGRAMS_ROOT,
) -> TrajectoryStore
```

For invocations using `resolve_sor_aware_backend`, an explicit backend override wins; otherwise a program in primary fact-SoR mode selects SQLite and valid legacy/shadow modes use the program's configured backend. Calls without a program retain the existing file default. Authority-resolution failures propagate before either backend is constructed: an unreadable or malformed authority record is not permission to read an alternate store. This does not migrate program-specific configuration-based helpers or change explicit override authority.

`resolve_fact_sor_mode` accepts normalized `legacy`, `shadow` or `primary` overrides; unknown explicit `VERTEX_FACT_SOR` values raise `ConfigError`, never select legacy. Missing/blank overrides retain persisted-state/default resolution, and an explicitly supplied empty environment does not inherit ambient values. Live `load_program_facts` validates the mode before opening fact storage; historical `as_of` snapshots retain their existing direct-read path.

**`src/core/sqlite_stores.py`** — protocol-compatible SQLite implementations:

| Class | Protocol | Backing Store |
|-------|----------|--------------|
| `SQLiteSignalStore` | `SignalStore` | `programs/<prog>/signals.db` |
| `SQLiteTrajectoryStore` | `TrajectoryStore` | `programs/<prog>/trajectories.db` |

Both stores implement the same read/write/query interface as the file-backed JSONL stores. Usage markers are tracked in SQLite with the same semantics as file-backed stores.

**Read-only proposal inspection (RELO-W0.72):** Proposal review opts into non-creating signal/thread-link reads through the existing SQLite read-only opener. Missing, corrupt or incompatible selected storage fails safely before review success or HTML output; valid initialized empty/populated stores remain readable. Default SQLite reads retain historical initialization and file reads remain unchanged. Backend/root precedence and intended review HTML artifacts are not altered; no repair or alternate-store fallback occurs.

**Read-only SQLite path identity (RELO-W4.12c):** The shared opener constructs an escaped absolute file URI for read-only connections, preserving literal percent signs, fragment characters, spaces and Unicode in local and relative paths. It still refuses to create a missing database; writable connections and retry behavior are unchanged. This corrects the shared opener, not every SQLite URI construction or network-filesystem qualification.

**`src/core/file_stores.py`** — shared builders for file-backed store construction (JSONL + YAML); consumed by `store_factory.py` when `storage_backend: file`.

**Migration:** `vertex migrate --program <id> --to sqlite|file [--dry-run]` previews or executes storage migration. A preview does not switch the configured backend. Forward previews refuse corrupt trajectory journals without repairing them; normal trajectory reads retain their repair behavior. Reverse previews use SQLite readers that may initialize or upgrade the schema; SQLite may also touch WAL sidecars. Do not treat reverse preview as byte-for-byte read-only. `--rebuild-analytics` rebuilds the program projection and cannot be combined with `--dry-run` or `--to`. Migration dry-run invocations skip unrelated root telemetry registration, scheduled maintenance and catchup.

SQLite signals retain gather-run provenance and all workstream associations, including filtering by an additional workstream. File and SQLite stores explicitly preserve a single association when it cannot be derived from the singular workstream field, while retaining the legacy representation for derivable associations. Legacy databases remain readable without schema writes through read-only connections and are upgraded on a default connection; fields lost before this change cannot be reconstructed. Both stores support the opt-in committed-gather-run filter; existing callers remain unfiltered by default. The current storage migration is not qualified as lossless or idempotent. Reverse migration can duplicate retained file records, exports only the latest review and thread states into active journals, and can leave partial file entries if the SQLite rename fails. Complete SQLite histories remain in the tombstone after a successful rollback. A reviewed migration and recovery design remains required; these observations do not authorize migration of private state.

### 9.11 L1 Reality Store (`src/core/reality_store.py`)

**Scheduled compaction on an uninitialized reality schema:** The startup maintenance hook inspects the existing database read-only before compaction. If no `reality_` table or view exists, it reports compaction as not applicable and creates neither reality tables nor a `.compact_last_run` success sentinel. A later initialization remains eligible on the next invocation. Any partially present or corrupt reality schema retains visible failure; startup still logs maintenance failures without blocking the command. Initialized-schema retention, rollback and successful-compaction sentinel behavior are unchanged. This does not initialize or migrate private databases, change explicit `admin db compact`, or qualify whole-input capture.

Per-program SQLite database at `~/.vertex/<program_id>/vertex.sqlite3` (overridable via `VERTEX_DB_PATH` env var or `db_root` constructor param). WAL mode, `PRAGMA busy_timeout=5000`. 13 RealityStore tables + 3 Program Fact Store tables (§9.16) = **16 total**:

| Table | Purpose |
|-------|---------|
| `reality_metric_source_bindings` | MetricSourceBinding records (metric → data source mapping) |
| `reality_telemetry_assertions` | TelemetryAssertion policy records with versioning and `valid_until` archival |
| `reality_hypotheses` | Hypothesis lifecycle records (`proposed/confirmed/invalidated/rejected`) |
| `reality_challenges` | RealityChallenge records (threshold/delivery/staleness/manual breaches) |
| `reality_metric_observations` | MetricObservation time-series (including `MANUAL` quality state) |
| `reality_assertion_evaluations` | AssertionEvaluation per-evaluation records |
| `reality_maintenance_windows` | MaintenanceWindow suppression windows |
| `reality_suppression_events` | Audit log for suppression decisions |
| `reality_metric_binding_health` | MetricBindingHealth freshness/source-health records |
| `reality_ingestion_runs` | IngestionRun provenance records |
| `reality_digest_cache` | Serialized RealityDigestModel cache per program |
| `schema_versions` | Migration version tracking |
| `reality_assertion_evidence_urls` | Evidence URL attachments to assertions |

**Key invariants:** `upsert_challenge` stores `state_changed_at=NULL` for newly-opened challenges (preserves round-trip identity). `list_telemetry_assertions` returns active assertions before archived ones (`CASE WHEN valid_until IS NULL THEN 1 ELSE 0 END DESC`).

**`src/core/reality_reconciler.py`** — deterministic truth loop. `reconcile_reality(program_id, metric_id)` evaluates threshold, delivery-date, and staleness checks; handles maintenance window suppression, snooze/cooldown lifecycle, and challenge dedup. Called from `vertex reality digest` and related commands.

**`src/core/hypothesis_models.py`** — all L1 dataclasses: `Hypothesis`, `TelemetryAssertion`, `RealityChallenge`, `AssertionEvaluation`, `RealityDigestModel`, `DigestDelta`, `MetricFreshnessEntry`, `StaleHypothesisEntry`.

**`src/core/metric_models.py`** — `MetricDefinition`, `MetricSourceBinding`, `MetricObservation`, `ObservationWindow`, `MetricQualityState` (includes `MANUAL` for injected observations).

**`src/core/metric_registry.py`** — loads `knowledge/metrics/*.yaml` into a `MetricDefinition` map. Optional validation: inject observations for metrics not yet registered without blocking.

**Declared observation grain (RELO-W3.5n):** The actual gather observation wrapper supplies the selected workspace's knowledge-registry root to the existing refresh stage. That stage loads definitions at the supplied evaluation clock only when an explicit root and no definition map are supplied, then forwards the map to KPI projection. Explicit maps, including an empty map, take precedence; omitted roots and pure projector/builder calls perform no registry read. For a known definition, copy only declared `dimension_columns` from the scalar result row; each must be a string, without trimming or normalization. Missing/null/nonstring values and conflicting same-key binding defaults fail through the existing per-query `QueryError` path, after existing failed-query, numeric and window admission. Preserve additional authored defaults and independent valid query progress. Canonical dimension JSON participates in new nonempty-grain observation IDs; empty-grain IDs and store natural-key idempotence remain unchanged. Legacy admission with absent definitions is not certification that unknown metrics are dimensionless. Persisted grain drives existing reconciliation selectors and metric-history JSON. No aggregation, KPI prose correction, schema change or historical rewrite is established.

**`src/core/telemetry_assertion_evaluator.py`** — evaluates a `TelemetryAssertion` against a metric observation window; returns `AssertionEvaluation` with `pass_/fail/indeterminate` result.

**Explicit observation-unit agreement (RELO-W3.5o):** When a selected metric definition is known and the query explicitly declares a unit, exact unit inequality raises the existing per-query `QueryError` before observation persistence, after existing failure, numeric, window and grain checks. Invalid queries contribute no new observation; retained history remains unchanged and independent valid queries continue. Exact matches, absent query units, absent/empty definition maps and unknown definitions retain compatibility without certifying agreement. No aliases, normalization, value conversion or equality between definition-policy and binding-version counters is inferred. This does not repair earlier observations, upstream signal/prose units or immutable historical definition/binding lineage.

**Read-only metric history (RELO-W3.5p):** Public `admin metric history` skips unrelated startup maintenance/catchup, omits initialization and requests the existing store's opt-in read-only observation list. That path uses the shared read-only database opener without schema creation; default store callers retain existing behavior. Missing, unreadable, malformed or incompatible storage produces a safe typed unavailable diagnostic rather than creation, migration, fallback or successful empty history. Valid initialized empty storage remains successful empty history; existing rows retain order and serialization. DB-root precedence, including explicit environment overrides, is unchanged and does not establish coherent workspace mapping or isolation.

**Immutable metric comparability (RELO-W3.5r):** New observations retain the explicit observed unit and a dedicated deterministic semantic-definition fingerprint, separate from mutable `MetricDefinition.policy_version` and binding-version counters. A known definition certifies lineage only when the query explicitly declares the exact matching unit. Trend evaluation requires nonempty, exact unit and fingerprint equality across its selected observations; missing, legacy or mixed lineage is insufficient data, not an inferred conversion, continuous trend or recovery of an existing challenge. Compaction must not blend incompatible lineage, and correction/idempotence paths must preserve it. Metric and hypothesis histories expose recorded units, definition revisions and unknown lineage. Schema evolution is additive and does not backfill or rewrite historical observations; read-only history never performs that upgrade. Qualification uses isolated synthetic stores, not private production databases.

The `vertex.metric-definition-semantic.v1` fingerprint uses the existing canonical `hash_jsonable` SHA-256 representation over metric ID, exact unit, aggregation, sorted dimension columns and `higher_is_better`. Display/ownership metadata, policy versions, source/binding identity, SLO/freshness/retention policy and `comparable_with` are excluded; existing binding ID/version checks remain separate.

**Failed bound report KPI admission (RELO-W3.6a):** Report workstream/chapter KPI selection omits configured bound queries whose loaded `last_cycle_succeeded` is explicitly false. Keep these queries in the configured-ID set so retained approved signals cannot re-enter through extra-signal fallback. Successful and unknown-state queries, unbound diagnostics, unaffected tiles and existing routing retain their behavior. Retained signals, approvals, numeric history, observations and publications are not mutated. Existing QG-28 remains the visible forceable failure warning; omission does not relabel execution failure as awaiting validation or certify other quantitative surfaces.

### 9.12 Channel Registry Store (`src/core/channel_registry_store.py`)

Per-program SQLite database at `programs/<prog>/channel_registry.sqlite3`. WAL mode on network filesystems; DELETE journal mode fallback on `Q:` / UNC paths. `busy_timeout=5000`. `SCHEMA_VERSION = "2"`.

**13 tables (11 registry/discovery tables plus the two ADO checkpoint tables):**

| Table | Purpose |
|-------|---------|
| `registrations` | Canonical registration record per `(program_id, channel, provider_instance_id, ref_kind, ref_id)` with status, governance fields, and TTL |
| `registration_bindings` | N:M join table — workstream and source assignments per registration |
| `registry_deltas` | Delta summaries per discovery run (capped at 1,000 rows, 30-day retention) |
| `scope_health` | Per-scope consecutive failure/success counts for circuit breaker tracking |
| `scope_state` | Last-seen completeness and discovery timestamp per scope |
| `registry_feedback` | Governance feedback events (migrated from `M365RoutingFeedbackEvent`; 180-day retention) |
| `schema_meta` | Schema version guard — fail-closed on unknown version with data |
| `source_intents` | Declared source intent identity and lifecycle |
| `source_candidates` | Discovered source candidates and source identity |
| `candidate_intent_matches` | Candidate-to-intent bindings |
| `discovery_attempts` | Per-attempt discovery evidence and result |
| `ado_hydration_checkpoints` | Current ADO subresource checkpoint rows |
| `ado_hydration_checkpoints_legacy_v1` | Preserved legacy checkpoints; never v2 authority |

**Key invariants:**
- `ref_id` format validated per `ref_kind` at write boundary (`_REFID_VALIDATORS`).
- `metadata` values constrained to `dict[str, str | int | float | bool | None]` — no nested objects.
- `mark_hydration_failed()` transitions registration to `STALE` after 3 consecutive failures.
- Shrinkage guard: `ShrinkageGuardError` fires when FULL discovery removes at least 30% of active registrations and at least 5 registrations, unless `accept_shrinkage=True`.
- `ensure_schema()` is idempotent; unknown `SCHEMA_VERSION` with data raises `SchemaVersionError` (fail-closed).
- `apply_discovery_result()` handles FULL (authoritative replacement), INCREMENTAL (additive), and PARTIAL (scoped additive) completeness modes.
- Expired registrations auto-retired after 2× TTL for incremental channels.
- Owned channel-registry and source-candidate connections use the existing strict-durability unit of work: each context commits or rolls back and closes on success, early return, or error. Helpers receiving a caller-owned connection leave its lifecycle to that caller. The source-candidate schema probe retains its `False` result on SQLite errors and logs a generic diagnostic without the exception or path.
- Network-filesystem WAL fallback uses `PRAGMA journal_mode=DELETE` on paths matching `Q:` or UNC (`\\`).

**Gather provider-instance isolation, partial:** Gather uses the configured instance, or `default` when absent or blank, for discovery freshness and inputs, hydration, attribution, verification and failure updates. Channel-state counts, discovery time, delta and scope health use the same instance. Discovery results with unambiguously foreign nondefault or conflicting instance metadata are degraded before capture or application; hydration may continue from the selected registry. For compatibility, default-valued metadata is still normalized to an explicitly configured nondefault binding, so it does not prove the actual source instance. TTL transitions remain channel-wide. This does not change verification-before-commit timing, repair retained data or establish source qualification.

**Key methods:**

```python
class ChannelRegistryStore:
    def apply_discovery_result(self, result: DiscoveryResult, seen_at: datetime | None = None) -> RegistryDelta
    def confirm(self, channel, ref_id, pm_alias, note=None, provider_instance_id=None) -> ChannelRegistration | None
    def suppress(self, channel, ref_id, pm_alias, note=None, provider_instance_id=None) -> ChannelRegistration | None
    def promote(self, channel, ref_id, pm_alias, note=None, provider_instance_id=None) -> ChannelRegistration | None
    def reassign(self, channel, ref_id, new_workstream_ids, pm_alias, note=None, provider_instance_id=None) -> ChannelRegistration | None
    def set_signal_yield(self, channel, ref_id, yield_value, pm_alias, provider_instance_id=None) -> ChannelRegistration | None
    def registration_count(self, channel, provider_instance_id=None) -> int
    def recent_deltas(self, channel, *, limit=10, provider_instance_id=None) -> list[RegistryDelta]
    def last_discovery_at(self, channel, provider_instance_id=None) -> datetime | None
    def recent_scope_health(self, channel, provider_instance_id=None) -> dict[str, dict]
    def prune(self, channel, *, before: datetime, dry_run=False) -> int
    def prune_feedback_events(self, *, before: datetime, dry_run=False) -> int
    def schema_migrate(self, *, force=False) -> None
```

`vertex integration schema-migrate` calls `schema_migrate()`. On Windows network drives, connection teardown uses `sqlite3.connect("").close()` to flush WAL.

### 9.13 Context Snapshot Store (`src/core/context_snapshot_store.py`)

Forensic snapshot of Plane 1 state written at confirm time (§22 E2).

**Storage:** `programs/<prog>/archive/<edition>/context_snapshots/issue_NNN.context.json`

```python
def write_context_snapshot(
    program_id: str, edition_id: str, issue_number: int,
    milestones: list[Milestone], risks: list[RiskEntry],
    workstreams: list[Workstream], decisions: list[DecisionEntry],
    confirmed_at: datetime,
    plane1_change_count_since_prior: int,
    *,
    archive_root: Path,
    context_maturity_level: int = 0,
) -> Path

def load_context_snapshot(
    program_id: str, edition_id: str, issue_number: int,
    *,
    archive_root: Path,
) -> ContextSnapshot | None
```

`write_context_snapshot` atomically serializes schema `1.1` milestone, risk,
workstream and decision records into `ContextSnapshot`, including
`context_maturity_level` and `plane1_change_count_since_prior`. `archive_root`
is keyword-only on both read and write. Used by `confirm.py` to enable
maturity regression detection (§13.2): if the current context maturity level
is lower than the prior confirmed issue's snapshot, confirm emits a
`⚠ Context maturity regression` warning on stderr.

### 9.14 Plane 1 Changelog (`src/core/plane1_changelog.py`)

Append-only JSONL audit trail of field-level mutations to the five tracked
Plane 1 entity families: milestone, risk, workstream, decision and assumption
(§22 E1).

**Storage:**
- Changelog: `programs/<prog>/changelog/plane1_changes.jsonl`
- Last-seen snapshot: `programs/<prog>/_state/plane1_last_seen.json`

```python
def compute_plane1_changes(...) -> list[Plane1ChangeRecord]
def append_plane1_changes(
    program_id: str,
    changes: list[Plane1ChangeRecord],
    *,
    programs_root: Path,
) -> None

def write_plane1_last_seen(
    program_id: str,
    snapshot: dict[str, dict[str, Any]],
    *,
    programs_root: Path,
) -> None

def load_plane1_changes(
    program_id: str, *, programs_root: Path, since: datetime | None = None,
) -> list[Plane1ChangeRecord]
```

`gather_program`'s finalization stage loads the prior snapshot, computes a
field-level diff, appends changed fields, shadow-writes the current snapshot
as Program Fact Store facts, and then updates the last-seen snapshot.
`context diff` and confirmation read the changelog; compute-stage processing
converts retained rows into signals.

### 9.15 Context Gap Store (`src/core/context_gap_store.py`)

Append-only JSONL feedback store for context gaps detected at feature-run time (§21).

**Storage:** `programs/<prog>/_feedback/context_gaps.jsonl`

```python
def append_context_gap(
    *,
    feature: str,
    program: str,
    field: str,
    message: str,
    lane: str | None = None,
    severity: str = "quality_degraded",
    impact_estimate: str = "medium",
    programs_root: Path = PROGRAMS_ROOT,
    deduplicate: bool = True,
    dedup_window_days: int = 7,
) -> Path

def load_context_gaps(
    program: str,
    *,
    programs_root: Path = PROGRAMS_ROOT,
    since: datetime | None = None,
    impact_filter: str | None = None,
) -> list[ContextGapRecord]

def rank_context_gaps(gaps: list[ContextGapRecord], *, programs_root: Path | None = None) -> list[RankedGap]
def append_context_gap_resolution(
    resolution: ContextGapResolution, *, programs_root: Path = PROGRAMS_ROOT,
) -> Path
def load_context_gap_resolutions(
    program: str, *, programs_root: Path = PROGRAMS_ROOT,
) -> tuple[ContextGapResolution, ...]
```

`rank_context_gaps` deduplicates by `(feature, field, lane)`, sums occurrences into `count`, and sorts by impact (`high` > `medium` > `low` > `None`) then by `count` descending. `vertex doctor --context --ranked` reads and surfaces ranked context gaps, labeling counts as recorded observations rather than gather cycles or elapsed time.

Resolution rows are retained separately at
`programs/<prog>/_feedback/context_gap_resolutions.jsonl`. A ranked gap is
hidden only while a retained resolution is at least as recent as the last
observation and the selected registry still contains the exact applied value.

With append deduplication enabled, the recent-fingerprint check and append share the existing file lock, so cooperating writers cannot both append the same recent gap. Disabling deduplication retains append behavior.

**Retained gap read failure (RELO-W4.11w):** Invalid JSON syntax propagates from gap-history loading rather than silently discarding a record. Nonobject observations, missing required fields, non-string or invalid/overflowing timestamps and unhashable nonempty lanes raise a dedicated invalid-record error before any partial history is returned. The ranked doctor translates syntax and invalid-record errors to distinct fixed safe `BadParameter` diagnostics before empty/ranking success; solicitation and reply intake refuse these records through their existing error boundaries. Absent/empty/blank history, optional defaults and previously groupable record-shape compatibility remain; independent append/dedup behavior is unchanged. No repair or broader schema/foreign-record policy is introduced.

**Structural-gap loop (RELO-W4.11s):** Doctor forwards the selected programs root for every observation. Explicit-root ranking projects only its `deep_context.why/what` missing-field observations against the current selected registry: populated strings remove structural attention, clearing reopens the same fingerprint, and original observations remain intact. One invocation reads each program registry once; no cross-invocation cache or semantic review is implied. Legacy change requests and unknown gap kinds retain their meaning. Actual doctor fingerprints bind through solicitation packets and origin-unverified pending reply intake; fingerprint substitution is rejected without invalidating older canonical packet bindings. Cooldown JSONL records remain individually delimited, including after an unterminated prior record. Structural repair is not business resolution, review renewal, sender authentication or automatic approval/apply.

When the selected program's optional workstream registry is absent, the full `doctor --context` report (without `--ranked`) reports that registry-based workstream gap checks were not evaluated. This is informational: existing cross-file warnings, maturity, failure counts and exit behavior remain unchanged. An existing empty registry still fails and receives manual population guidance. The separate `--ranked` view projects recorded history rather than running gap detectors; when structural gaps require a missing registry, unparseable registry YAML or a registry incompatible with their recorded targets, ranking fails with a fixed, path-free diagnostic and the existing nonzero exit. Other unrelated projection errors retain their existing behavior. These diagnostics do not create a registry, infer its entries from `workstreams.yaml`, or change gap history.

**Pending context issue horizon (RELO-W4.11t):** Pending-proposal staleness uses the latest issue among all retained proposals in the selected program, then returns only pending proposals beyond the unchanged issue-age threshold. Dismissing or applying an unrelated later proposal cannot rejuvenate an unchanged older pending proposal. Empty/all-terminal queues remain empty results; reads preserve queue bytes and program isolation. This is issue-relative queue attention, not elapsed-time currency or verified review renewal.

**Shared context attention (RELO-W4.11x):** The existing context-proposal review module supplies one immutable read projection of pending proposal rows, ranked active gaps, separate safe proposal/gap diagnostics and UTC evaluation time to triage, cockpit and reviewer consumers. The reads are independent: expected proposal failures cannot hide valid gap evidence, and gap-history or ranking failures cannot hide pending proposals; unexpected programming errors propagate. Observations for a foreign program invalidate the selected history before ranking, without reading another program's registry or returning a partial gap set. History-read failures and registry-dependent ranking failures have distinct fixed diagnostics; registry failures identify the selected registry and recorded targets, while the history reference remains observation evidence. Each invocation forwards its selected programs root and evaluates existing structural ranking at most once; renderers do not reopen histories. Existing proposal-row API and manual-only revision semantics remain compatible. First/last observation times remain evidence times; counts measure observations, not cycles. Gaps and proposals are not joined into an authenticated packet association by target equality. Missing owner/due remain unknown. Failures are visible without raw payload/path disclosure; no broader record-shape policy, new store, cross-invocation cache, review renewal or health calculation is introduced.

**Doctor/fleet context diagnostics (RELO-W0.30c):** Existing DoctorCheck metadata/detail and FleetProgramSummary retain the same compiled ProgramContext's `loaded_at`, level and material blocker/invariant/staleness/gap limitations, using the pure shared `summarize_context_limitations` helper in the existing context module. Unsupported or failed evaluation uses null level/count/time with a fixed unavailable reason, never fabricated L0/zeros; successful zero measurements remain zero. All existing output formats carry evaluation and limitations. Expected context-load failures are safely disclosed without payload/path details; programming faults propagate. The evaluation row is informational and preserves existing warning/status/exit mechanics. Compatibility ladder and unqualified context-history comparison are explicit limitations, not a semantic remap or certified trend. No core store/model, clock, source-health, review, threshold or exit-policy change is introduced.

**Action program binding (RELO-W4.9b):** The action journal parser and fact synchronization require the ActionItem's program to match the selected program. Foreign action records fail with a fixed ValueError before returning scoped history or writing append/status/association changes. Association validates action records before replacing the journal; existing status-update records carry no new program field. Valid action/status/fact and resolution-candidate semantics remain unchanged. This is scope integrity, not authenticated completion, a new effect lifecycle, or a journal-schema migration.

**Action closure provenance (2026-11-29):** An `action.lifecycle` closure written by `update_action_status` (resolved status) or `record_action_lifecycle(CLOSURE)` cites the exact actions-journal status line that records it: `source_hash = sha256(<status_update JSON line without line ending>)` and `source_document_key = sha256("actions.jsonl\x1f<action_id>")`, passed through the optional `source_document_key`/`source_hash` parameters of `_write_lifecycle_event`. The journal line is rendered once (`_status_update_line`) for both the hash and the append, so they cannot diverge. Payload, natural key and other lifecycle writers (risk, decision, dependency, claim, intervention) are unchanged. Existing closures may be backfilled through `append_fact` with the hash of their exact journal line; payload and natural key stay unchanged, so the new revision supersedes the old one.

**Action-history containment (RELO-W4.9c):** The action fact shim, status update and work-item association use non-repairing JSONL reads. Invalid JSON, non-object rows, invalid UTF-8 and read failures raise a fixed action-journal error without quarantining or rewriting the failed read; the shim no longer converts action-loading `ConfigError` to an empty projection. The action readers propagate the selected mode through both action and status reads. Truly absent and valid journals remain compatible; historical, fully primary and excluded primary-family snapshots do not read an unused shim. The shared reader and other direct action callers retain their existing repair defaults. This is not comprehensive row-schema validation, an atomic read/write fence, or recovery authorization; the ADO caller's bounded error handling is described in §13.2.

### 9.16 Program Fact Store (`src/core/program_fact_store.py`)

System-of-record for Vertex's synthesized program beliefs (signals.md §7.4). Extends the RealityStore database (`~/.vertex/<program_id>/vertex.sqlite3`) with two recorded-time-travel tables (SD-15: `snapshot()` takes independent `as_of` (transaction time) and `valid_at` (valid time) parameters — `valid_at` defaults to `as_of` when omitted, preserving every existing caller's behavior exactly; GAP-36d, closed 2026-07-22, see `.archive/specs/bklg.md` §12 BL-H1), bringing the per-program SQLite total to **15 tables**.

**Architecture (four-store responsibility model — signals.md §7.4.1):**
- **Raw Evidence Journal** — immutable source events (`journal/*.jsonl`, `vertex_store.sqlite3`)
- **Program Fact Store** — synthesized program beliefs (this module; canonical SoR)
- **Projection Stores** — disposable views over facts (narratives, analytics `confirmed_*`, risk registry view)
- **Archive / Snapshots** — immutable point-in-time audit artifacts (`overrides/issue_NNN.yaml`, `confirmed_*`)

No 5th SQLite database is created. Fact CRUD lives in `program_fact_store.py` (new module; `reality_store.py` budget unaffected). `fact_tables.py` extraction deferred to F3 if `program_fact_store.py` hits budget.

**Key types:**

| Type | Purpose |
|------|---------|
| `ProgramFactInput` | Write contract - immutable input to `append_fact()` and `append_facts()` |
| `ProgramFactRevision` | Read contract — one row from `program_fact_revisions` |
| `ProgramFactSnapshot` | Point-in-time snapshot returned by `snapshot(as_of=)` |
| `FactSnapshotPin` | Draft pin record from `program_fact_snapshot_pins` |
| `FactPrecedence` | `active_pm_judgment > confirmed_governance_decision > verified_system_signal > raw_telemetry` (INV-SG-11) |
| `FactReviewState` | `accepted` \| `proposed` (F2 adds: `candidate`, `disputed`, `superseded`) |
| `FactLifecycleState` | `active` \| `closed` |

**Public API:**

```python
class ProgramFactStore:
    def append_fact(self, fact: ProgramFactInput, *, recorded_at: datetime | None = None) -> ProgramFactWriteResult
    def append_facts(self, facts: Iterable[ProgramFactInput], *, recorded_at: datetime | None = None) -> tuple[ProgramFactWriteResult, ...]
    def snapshot(self, *, as_of: datetime | None = None) -> ProgramFactSnapshot
    def pin_snapshot(self, *, metadata: dict | None = None, created_at: datetime | None = None) -> FactSnapshotPin
    def load_snapshot_pin(self, snapshot_id: str) -> FactSnapshotPin | None
    def detect_drift(self, snapshot_id: str) -> tuple[ProgramFactRevision, ...]
    def list_proposed_revisions(self) -> tuple[ProgramFactRevision, ...]

def load_program_facts(program_id, *, as_of=None, fact_types=None, ...) -> ProgramFactSnapshot
def build_natural_key(fact_type, *, entity_refs, scope) -> str
def persist_program_fact_snapshot(snapshot, *, recorded_at=None, ...) -> tuple[ProgramFactWriteResult, ...]

# Projection helpers (snapshot → domain type by fact_type):
def project_action_items(snapshot) -> tuple[ActionItem, ...]
def project_risk_entries(snapshot) -> tuple[RiskEntry, ...]
def project_dependencies(snapshot) -> tuple[Dependency, ...]
def project_decision_entries(snapshot) -> tuple[DecisionEntry, ...]
def project_assumptions(snapshot) -> tuple[Assumption, ...]
def project_milestones(snapshot) -> tuple[Milestone, ...]
def project_workstreams(snapshot) -> tuple[Workstream, ...]

# Convenience wrappers — load_program_facts() + project_*() in one call:
def load_current_action_items(program_id, ...) -> tuple[ActionItem, ...]
# ... analogues for risk_entries, dependencies, decision_entries, assumptions, milestones, workstreams
```

Gather opts into `append_facts` only for the Plane 1 snapshot and final fact snapshot. Each part takes a capture fence and SQLite write transaction for up to 512 inputs. The fence is released between parts and before retrying SQLite write-lock acquisition; after acquisition, SQLite restores its five-second busy timeout for writes and commit. Both the active revision lookup and the final snapshot's human-history exclusion use the natural-key index after taking the write lock, without a gather-time cutoff. Equal recording timestamps select the highest SQLite row ID. The shared revision helper preserves input order, per-fact gather IDs, event idempotency, precedence, restamping and supersession. A failed part rolls back and fails gather loudly; earlier committed parts remain covered by the unfinished-gather marker. The two gather inputs contain each natural key once, so a rerun can replay them without part-resume state. Other writers and promotion stay single.

**Risk lifecycle fields (RELO-W4.3, partial):** `RiskEntry` carries eight optional
string fields (`dedupe_key`, `supersedes`, `superseded_by`, `escalation_state`,
`contingency_trigger`, `residual_risk`, `outcome`, `effectiveness`), all defaulting
to `None` and omitted from register YAML and fact payloads when unset, so existing
registers and content hashes stay byte-identical. `src/core/risk_dedupe.py`
derives the persisted `dedupe_key` with `derive_risk_dedupe_key()` from the
normalized title and lowercased owner only, excluding linked-work-item lineage.
The previous title/owner/sorted-work-item key is retained solely as an
observe-only fallback for duplicate findings. Evidence lineage and linked
work-item changes do not change the target identity. `detect_risk_duplicates`
returns sorted findings
(duplicates, supersede chains, merges, forks, cycles, dangling references)
without mutating or dropping risks. `RiskStage` retains these findings as
diagnostic warnings in the selected report risk context. Cockpit refuses a
red/yellow/green active-risk aggregate when an explicit duplicate key or
conflicting lifecycle evidence affects active risks, returning Unknown plus
bounded blocked evidence. Derived-key duplicate hints and resolved
inactive-to-active supersession chains retain existing aggregate behavior. The
retained archive reader remains separate. A write-side merge
workflow, merge authority and the separate `program_context.RiskEntry` remain
open.

**ADO actuation outbox (RELO-W5.1 local architecture):** One SQLite outbox/admission service owns registered ADO, Teams and email operation identities, atomic first-effect binding, approval/revision/effect/rate/marker reservations and durable lifecycle receipts. `OperationCapability.dispatchable` is the explicit live boundary: only `create_task.v1` is true. `add_comment.v1`, `add_tag.v1`, `set_field.v1`, `teams_message.v1` and `email_message.v1` can be represented, deduplicated, admitted or refused deterministically but cannot reach a provider callback. Direct adapter and command dispatch paths fail closed; ADO has one retained mutation primitive behind the create-only outbox. A retained create payload may bind one positive `parent_work_item_id`; the desired effect and provider readback include `System.Parent`, and dispatch adds the corresponding hierarchy relation in the same ADO JSON Patch. Live `create_task.v1` admission additionally requires the process-local `VERTEX_ADO_LIVE_CREATE_INTENT` value to equal the retained operation intent; this is a one-shot qualification mechanism, not a default activation. A real provider write must then return an exact readback and completed `AuthorizedEffect` reconciliation before its outbox row completes. Teams/email marker/reconciliation decisions, generalized default enablement and broader real-provider qualification remain external evidence gates.

**Action-extraction consolidation (RELO-W4.5):** `src/core/meeting_action.py::parse_action_marker_payload` is the canonical marker grammar for meeting and signal extraction. Owner omission is null (the action-journal adapter's legacy `unknown` value is generated only at that compatibility boundary), valid markers keep exact source-line bytes and identity, duplicate keys are malformed, and the residual frontier extractor removes only exact matched lines. Every AI action requires a verbatim residual `source_span`; linked work items must belong to the allowed snapshot. The existing parity helper is retained as a deterministic characterization oracle.

**Unknown decision actor:** the basic decision extractor sets `decided_by` to null when the source signal names no sender; it does not substitute a placeholder name. `vertex doctor --decisions` accepts a null `decided_by` only while the decision is `proposed`.

**Snapshot gather provenance (RELO-W2.3, partial):** When persisting a fact
snapshot, pass each fact's `gather_run_id` to newly created, superseding or
proposed revisions; unstamped facts remain unstamped. An equivalent revision
normally remains a no-op. When a caller supplies verified committed run IDs,
an eligible equivalent revision left by a different uncommitted run is
restamped by a new revision; the existing domain-event idempotency check still
applies first. Committed-only loading fails explicitly if an uncommitted
revision has superseded a visible committed revision rather than silently
losing the fact. Other lineage fields, write-time effects on legacy cutoffs,
cross-store atomicity and complete replay remain unqualified.

**Schema:**

```sql
-- Recorded-time-travel fact revisions — each row is one revision; fact_id groups revisions of the same fact.
-- (valid_from/valid_until filtered against an independent valid_at parameter, defaulting to as_of — GAP-36d, closed 2026-07-22)
CREATE TABLE program_fact_revisions (
    revision_id TEXT PRIMARY KEY,            -- pfr_<uuid>
    fact_id TEXT NOT NULL,                   -- pf_<uuid> (shared across revisions of the same fact)
    program_id TEXT NOT NULL,
    natural_key TEXT NOT NULL,               -- hash(fact_type + sorted(entity_refs) + scope)
    fact_type TEXT NOT NULL,
    scope TEXT NOT NULL,                     -- 'program' | workstream_id | dimension_id
    entity_refs_json TEXT NOT NULL,          -- JSON array of entity reference strings
    payload_json TEXT NOT NULL,              -- typed per fact_type (signals.md §7.4.6)
    source_signal_ids_json TEXT NOT NULL,
    confidence TEXT,
    precedence TEXT NOT NULL,                -- FactPrecedence (INV-SG-11 write precedence)
    review_state TEXT NOT NULL,              -- 'accepted' | 'proposed'
    lifecycle_state TEXT NOT NULL,           -- 'active' | 'closed'
    valid_from TEXT,                         -- business/valid time (ISO UTC)
    valid_until TEXT,
    recorded_at TEXT NOT NULL,               -- system/belief time (ISO UTC) — as_of filter axis
    superseded_at TEXT,                      -- closed when superseded (append-only: INV-SG-13)
    projection_history_json TEXT NOT NULL,   -- array of issue/artifact references
    proposed_against_revision_id TEXT,       -- Proposed Revision linkage (INV-SG-11)
    created_by TEXT NOT NULL                 -- 'vertex' | pipeline stage name
    privacy_classification TEXT DEFAULT 'internal',
    accepted_by TEXT
);
CREATE INDEX idx_program_fact_current
  ON program_fact_revisions(program_id, natural_key, review_state, superseded_at);
CREATE INDEX idx_program_fact_recorded_at
  ON program_fact_revisions(program_id, recorded_at);

-- Draft snapshot pins for State Drift Warning (signals.md §7.4.9).
CREATE TABLE program_fact_snapshot_pins (
    snapshot_id TEXT PRIMARY KEY,            -- pfs_<uuid>
    program_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    pinned_recorded_at TEXT,
    pinned_revision_count INTEGER NOT NULL,
    metadata_json TEXT NOT NULL,
    membership_version INTEGER             -- NULL: legacy watermark; 1: persisted membership
);
CREATE TABLE program_fact_snapshot_members (
    snapshot_id TEXT NOT NULL REFERENCES program_fact_snapshot_pins(snapshot_id) ON DELETE CASCADE,
    revision_id TEXT NOT NULL REFERENCES program_fact_revisions(revision_id) ON DELETE CASCADE,
    PRIMARY KEY (snapshot_id, revision_id)
);
CREATE INDEX idx_program_fact_snapshot_member_revision
  ON program_fact_snapshot_members(revision_id);
-- current truth: superseded_at IS NULL AND review_state = 'accepted'
-- as_of(t): recorded_at <= t AND (superseded_at IS NULL OR superseded_at > t)
```

**Key invariants and policies:**
- **WAL mode:** every connection executes `PRAGMA journal_mode=WAL` (database-level setting; persists across connections).
- **Append-only (INV-SG-13):** facts are never updated in place; a new revision row is inserted and the prior row's `superseded_at` is set.
- **Write precedence (INV-SG-11):** a lower-precedence write contradicting an accepted fact becomes a `proposed` revision instead of overwriting. `append_fact()` returns `action="proposed_revision"` for triage surfacing.
- **Bitemporal query:** `snapshot(as_of=t)` filters `review_state='accepted' AND recorded_at <= t AND (superseded_at IS NULL OR superseded_at > t)`.
- **Natural key:** `build_natural_key(fact_type, entity_refs, scope)` → SHA-256 hex. Stable dedup identity across pipeline runs.
- **Draft pinning:** New `pin_snapshot()` records use membership version 1 and persist the accepted snapshot's revision IDs with the pin in one SQLite transaction. `detect_drift(snapshot_id)` compares current accepted membership, returning new revisions and removed facts, without double-counting a replacement's old revision. Equal/backdated changes and validity expiry therefore invalidate review; unchanged or proposed-only state does not. Missing retained members/count mismatch or unsupported versions raise `ConfigError`, never successful no-drift. Pin lookup is program-bound. Rollback fact purges remain possible through member cascade, leaving affected pins invalid rather than silently repinning. A nullable `FactSnapshotPin.membership_version` preserves constructor compatibility; old databases gain the nullable column and membership table idempotently, without inventing old membership. Legacy null-version pins retain timestamp-watermark semantics, including current accepted membership for originally empty pins. This pins revision identity, not payload authenticity, historical replay, all verdict inputs or a multi-store capture.

**Declared draft pin validation (RELO-W0.53):** Only absent `program_fact_snapshot` metadata keeps QG-SG-20's legacy no-op. A present non-object declaration, missing/non-string/blank snapshot ID or missing/blank evaluation program blocks with the existing gate/exit 3 before fact-store access. Valid legacy pins may omit their program binding; explicit foreign/invalid bindings still block. Store read failures and unknown pins do not become successful no-drift results. This validates the declared boundary, not immutable fact membership, coherent multi-store capture or a full `RunEvidenceSnapshot`.

**F1 compatibility shim:** `load_program_facts()` merges live SQLite revisions with a shim over existing YAML/JSONL stores (`risk_register.yaml`, `decisions.yaml`, `actions.jsonl`, etc.) so all call sites read a unified `ProgramFactSnapshot` before F2 shadow writes begin. Shim facts are merged with `setdefault` so any stored revision always wins.

For a legacy or shadow program, when the caller supplies `sor_state`, mapped fact types in an explicitly primary family are excluded before their legacy shim builders run. Other requested builders and unmapped event types retain their existing behavior. `ProgramReality.load()` supplies this state; direct callers without it and legacy comparison snapshots are unchanged. This does not prevent other builders from reading a shared file or establish complete per-family authority convergence.

When the milestone shim is selected for a full load, an absent optional `milestones.yaml` is a successful empty source. A malformed or unreadable present file does not discard other loaded facts or appear as empty: `ProgramFactSnapshot.source_diagnostics` records a safe `invalid`/`unavailable` result. `ProgramReality.freshness()` maps that diagnostic to the milestone domain, while its JSON envelope includes the source filename, status and corrective action. A targeted milestone-only load continues to raise the underlying typed error.

**W1 reader migration:** all ~30 W1 command surfaces call `load_program_facts()` / `project_*()` / `load_current_*()` rather than individual `load_risk_register()` / `load_decisions()` / `load_actions()` calls.

**ProgramEvent — event-style fact seam:**
`ProgramEvent` is a `@dataclass(frozen=True, slots=True)` in `program_fact_store.py` with three fields: `fact_type: str`, `natural_key: str`, `metadata: dict`. `append_program_event(store, event)` is the canonical one-line helper for writing event-style facts — it converts to `ProgramFactInput` and calls `store.append_fact()`. This decouples event writers from ProgramFactStore constructor details.

**Registered event-style fact types:**
| `fact_type` | Description | First writer |
|-------------|-------------|-------------|
| `event.issue.skip` | Canonical seam replacing ad-hoc journal entries when an issue is intentionally skipped | `cli.py --skip-issue` |
| `workstream.association` | Dual-write of workstream–entity association changes to the Fact Store alongside `workstreams.yaml`; confirm-generated revisions retain the draft's verified committed gather run | `integration.py` governance ops / `confirm.py` |
| `baseline.trust_event` | Dual-write of trusted-baseline promotion events for the State Drift Warning (QG-SG-20) audit trail | `trusted_baseline_store.py` |

**F1→F4 migration roadmap (signals.md §7.4.4):**
| Phase | Status | Description |
|-------|--------|-------------|
| F1 Unified read | **Shipped** | Shim over YAML/JSONL; SQLite tables initialized; W1 commands migrated |
| F2 Shadow write | In progress | Unified read API, draft snapshot pinning, `privacy_classification` and `accepted_by` are shipped, and the shadow-write foundation is landed; confirm-time shadow writes and `confirmed_*` → materialized view remain pending |
| F2b Shadow isolation / family mode | Complete | All projectors filter accepted facts, per-family SoR resolution is implemented, divergence is reported per family, and shadow/primary isolation is contract-tested. |
| F3 Flip to SoR | Policy accepted / gated by evidence | ADR-0006 accepts the `source_authority.yaml` family map and `sor_flip` defaults. `evaluate_family_flip_gate()` runs only on complete cycles and requires clean-cycle evidence (`clean_cycles_to_flip=5`, `critical_zero=true`, bounded divergence tolerance, rollback posture). YAML/JSONL remain authoritative until the family gate passes. |
| F4 Override→fact | Pending | `Judgment` fact type; Issue 78 backfill; `❓ Needs input` treadmill eliminated |

**9.16.1 Fact Lineage Coverage (`src/core/fact_lineage_coverage.py`)**: measures, across a program's active fact-store revisions, what fraction are fully lineaged (carry `source_signal_ids`), explicitly waived (`fact_lineage_waiver_store.py`, individual `natural_key` granularity — owner/reason/expiry), or unlineaged (`defect`):
```python
def has_fact_provenance(revision: ProgramFactRevision) -> bool
def compute_lineage_coverage(program_id: str, *, programs_root: Path) -> LineageCoverageReport
```
A `warn`-severity `vertex cockpit`/`vertex doctor` finding, not a publish-blocking gate. Human-authored fact types with no provenance concept (milestones, claims, commitments, decision asks, entity aliases, trust bootstraps/scores, plane1 snapshot facts) count as `defect` under the current literal/conservative classifier by design — an explicit decision (`.archive/specs/arch-data-fix.md` §11.10) to keep the ratio honestly conservative rather than add a fact-type-level exemption that could later mask a real regression.

### 9.17 Program Event Ledger (`src/core/ledger/`)

Append-only event-sourced ledger for per-program reality capture, operator triage, replayable projections, and discovery governance. This substrate is separate from the Program Fact Store: the ledger is the event/candidate/projection system under `programs/<id>/ledger/`, while the Program Fact Store remains the synthesized belief SoR in the shared per-program SQLite database.

**Storage layout:**
- Event log: `programs/<id>/ledger/events/*.jsonl` — monthly append-only event segments, content-hash chained, with write-time payload validation and monotonic ULID event ids.
- Event index: `programs/<id>/ledger/<id>-index.sqlite3` — SQLite metadata/index over the authoritative JSONL event log (`event_index.py`).
- Candidate queue: `programs/<id>/ledger/candidates/pending.jsonl` and `triaged.jsonl` — append-only staged discovery candidates plus immutable triage audit (`candidate_store.py`).
- Current projection: `programs/<id>/ledger/projections/current.sqlite3` — disposable replay output built from the event log (`program_views.py`).
- Projection snapshots: `programs/<id>/ledger/projections/snapshots/` — per-issue baseline artifacts written by confirm-time ledger follow-through.
- Evidence vault: `programs/<id>/ledger/evidence/<hh>/<hash>` + `.meta.json` — content-addressed external-origin evidence excerpts (`evidence_vault.py`).
- Verify sidecar: `programs/<id>/ledger/verify_status.json` — latest persisted `vertex ledger verify` result for operator status surfaces (`verify_status.py`).

**Primary modules and responsibilities:**
- `event_log.py` — typed envelope construction, append-only writes, replay reads, chain verification, and monthly rotation.
- `event_types.py` — registered ledger event taxonomy and write-time payload validation.
- `source_refs.py` — typed provenance refs plus self-containment validation for vault-backed external sources.
- `event_index.py` — SQLite event metadata/entity/vault index; rebuildable from the JSONL log.
- `program_views.py` — deterministic SQLite projection materialization and replay helpers for current/as-of ledger state.
- `candidate_store.py` — staged candidate persistence, active-queue derivation, triage audit, and batch-progress summaries.
- `discovery_run_recorder.py` / `discovery_candidate_builders.py` — Zone A discovery governance seam translating pipeline results into staged candidates and governance events.
- `evidence_vault.py` — content-addressed storage for external evidence excerpts and deep-verify parity helpers.
- `fact_bridge.py` — optional ledger→Program Fact Store bridge families for the currently mapped event types.
- `verify_status.py` — persisted latest verify snapshot surfaced by `vertex ledger status`.
- `entity_ns.py` — bidirectional namespace bridge between signal-layer refs (`WI:<n>`, `P:<alias>`) and ledger entity IDs (`work_item:ado-<n>`, `person:<alias>`). `EntityNsMapper` provides `to_ledger()` / `from_ledger()` round-trip conversion for all supported entity types (§6.2).
- `redaction.py` — §10.8 compliance redaction. `redact_event()` atomically rewrites a payload to `{"redacted": true}` under `portalocker LOCK_EX`, then appends an `EventRedactionRecord` to `.redactions.jsonl` preserving `original_envelope_hash` for hash-chain continuity. This is the sole INV-DM-1 exception and the sole registered exception in the state-reader authority allowlist.

**Non-repairing read containment (RELO-W0.15g):** `read_events(..., repair_corruption=False)` decodes the full observed envelope sequence and checks its program IDs; malformed records or mismatched programs raise rather than return a repaired subset. It performs no quarantine/rewrite. The existing default repair behavior remains compatibility debt in other callers, not a new approved exception to append-only authority. This option is not hash-chain verification, full payload qualification or an atomic multi-file snapshot.

**New envelope admission:** Single and atomic-batch writers validate caller-controlled envelope fields before the cooperative fence and validate the final writer-assigned representation against `EventEnvelope.from_dict` before append. This prevents new records rejected by that reader. The admission adds no history repair or certification; existing read-repair defaults remain, and no concurrent-writer guarantee is established.

Fresh cockpit construction uses this option before downstream summaries and fails on a read error rather than publishing false zero reliability counts. Duplicate-prevention and OM-4 metrics consume the same in-memory tuple. Standalone `compute_om4_audit_coverage` also reads without repair, returning unavailable on expected read failures while implementation errors propagate. Its optional `events` tuple must match the requested program; latest release decisions are folded in linear passes without per-run ledger rereads. Existing no-consumption semantics and deterministic bounded evidence references remain unchanged. Other legacy readers and CLI pre-build effects are not qualified by this containment.

**Outcome API containment (RELO-W0.15h):** Standalone OM-2 also uses strict reads and accepts an optional program-scoped event tuple. `compute_all_outcome_metrics` captures one tuple and shares it with OM-2/4, reading each observed partition once. Expected ledger read/config/encoding errors make both ledger-dependent metrics explicitly unavailable; OM-2 does not report zero preventions and OM-4 does not measure a surviving subset. A valid empty ledger remains distinct. Unexpected implementation errors propagate. OM-2's duplicate outcome remains unavailable even when its separate prevention count is known; the create-task outbox is wired, but local status and prevention counts do not establish provider outcomes. OM-1/5 retain their independent measurement limitations and output order remains OM-1/2/4/5. The existing benchmark script's outcome projection inherits this contract; its other collection paths are not qualified. No hash-chain, complete-history or atomic multi-file snapshot claim is added.

**OM-4 receipt admission (RELO-W0.15q):** Each observed application receipt must have a recognized consumed or non-consumed status and a nonempty string run ID. Invalid or unrecognized receipts yield an unavailable OM-4 result with a content-free explanation and no evidence references, rather than a measured subset. Recognized receipts retain unique-run counting, latest-release semantics and the no-consumption result. Ordinary ratios remain rounded to four decimals; a partial ratio retains its precision when rounding would falsely produce zero or one. Explanations identify recorded consumption and latest terminals; other metrics are unchanged. This check neither repairs events nor establishes complete receipt collection, event-chain integrity or authorization at consumption time.

**Matched release-payload admission (RELO-W0.15s):** Before accepting a release decision already matched to a requested run, the release reader validates its payload against the existing registered schema and raises a content-free `ConfigError` on schema failure. OM-4 validates decisions matched to recorded consumed runs and returns unavailable without evidence references on failure, reusing its existing event tuple. Valid latest-terminal and no-consumption behavior remains; unknown terminal strings, which the schema does not restrict to the enum, retain their existing error behavior. Decisions for unrelated or unidentifiable runs are outside this check, and their handling remains an open policy boundary. This does not repair history, validate payload truth, authenticate the chain, establish complete consumer enforcement or qualify retained records.

**Status risk-load containment (RELO-W0.15k):** A risk-fact configuration error produces an explicit unavailable summary with correction-before-retry guidance in human, JSON and CSV status, without disclosing raw exception details. It is not the absent summary used for successful empty risk facts. Existing known/stale summaries and independent status facts remain available; unexpected implementation errors propagate. The existing report shape, status exit codes and publication gates are unchanged.

**Status gate admission (RELO-W0.15l):** A present, non-null draft-manifest `qg_results` must be a mapping whose values are actual JSON booleans. Reject the entire malformed map with safe `StateError`; do not coerce strings/numbers, retain a valid subset or calculate readiness/blockers from invalid evidence. Status CLI emits the typed error with preservation/regeneration guidance on stderr and exit 2 in every output mode, without a success payload or raw value/path disclosure. Missing/null/empty maps keep their existing unknown behavior; valid boolean calculations, snapshot blocker precedence and fully malformed JSON tolerance are unchanged. This is diagnostic admission, not a publication-gate change.

**Protection and projection modules (`src/core/protection/`, `src/core/projections/`):**
- `protection/supersession.py` — conflict-resolution total order (confidence tier → occurred_at → source-ref priority → ULID), correction-chain folding, tombstone events, cycle detection, shadow-not-overwrite for Tiers 2–4.
- `protection/field_lock_store.py` — field lock CRUD managed as ledger events; lock expiry evaluated at projection time.
- `projections/program_projection.py` — pure `project_program_events()` pipeline: upcast → supersession → lock application → TTL/sunset → projection folds. No wall-clock reads (`datetime.now()` banned in this module — INV-DM-5).
- `projections/program_views.py` — `current_state()`, `as_of(t)`, `timeline()`, `diff(t1, t2)` views over a materialized projection.
- `projections/snapshot_manager.py` — confirm-time projection snapshot with hardlock event; content-addressed; backed by `programs/<id>/ledger/projections/snapshots/`.

**Knowledge plane modules (`src/core/knowledge/`, `src/core/knowledge_claim_store.py`):**
- `src/core/knowledge/predicate_registry.py` — closed vocabulary of claim predicates (e.g., `depends_on`, `is_deprecated`, `owner_changed`, `risk_accepted`); unknown predicates are rejected at claim-write time (QG-DM-12 variant).
- `src/core/knowledge_claim_store.py` — claim assertion, supersession, scope-hierarchy resolution (`knowledge_context()` view), per-scope watermarks, and context-digest generation for snapshot manifests.

**Knowledge candidate completion (RELO-W4.11):** The existing predicate registry assigns every admitted predicate to one of the eight launch classes: glossary, entity aliases, stakeholder roles, workstream ownership, program charter, milestone horizons, recurring risk/dependency patterns and document locations. Candidate, claim, status, triage and resolved-context projections derive that class from the predicate; this is not a second knowledge register and does not write `people_directory.yaml`.

`vertex feedback` exposes `review` (read-only), `evaluate`, `approve`, `shadow` and `promote`. Evaluation and shadow require a saved JSON evidence file, matching caller-supplied SHA-256, and the exact proposal ID/version hash; path and hash are retained as supplied, not independently verified, and command output says so. Activation refuses supplied hashes even when `VERTEX_FEEDBACK_PROMOTION_ENABLED=true`; evaluator-owned evidence remains deferred. Approval records "owner choice recorded by agent", actor, time, question and exact proposal hash; changed proposals are rejected. Approval stops at `APPROVED`; absent new evaluation fields are omitted from digests so legacy saved approvals still verify. Feedback review skips startup maintenance.

New extraction candidates are review-gated. `vertex knowledge triage review|renew --program <id> --candidate <id> --actor <label> --valid-until <ISO> --reason <text>` records `reviewed` or `review_renewed` in the existing `knowledge/candidates/triaged.jsonl` history. The native OS principal must match `review.yaml`'s explicit `knowledge_review_principals`; an empty allowlist authorizes nobody. Expiry is always explicit; absent, malformed, expired, candidate-digest-mismatched or revoked reviews refuse gated approve/edit/reject/skip/batch approval or quarantine before any claim/disposition write. Read-only list/status/doctor consumers re-evaluate the retained authorizing program and render revoked authority as invalid rather than current. Legacy candidate rows without the gating marker retain their historical triage behavior.

Each review records the immutable candidate SHA-256, review-time effective subject, authorizing program, OS principal/machine/session and explicit validity. Approval uses that reviewed subject rather than a later mutable registry resolution; the terminal decision retains the same binding. `verify-resolution` requires a still-current review, a prior terminal approved/rejected decision bound to those candidate bytes and reviewed subject, and for an approval an extant non-redacted resulting claim. It appends `resolution_verified` to the same candidate history; `history` returns the retained review/renewal/decision/verification sequence. Candidate/session metrics count terminal decisions, not review/history events. Review or verification does not apply a registry mutation, renew a claim, authenticate an external source, or close a context gap. Context-gap replies carry immutable `solicitation_id` and `gap_fingerprint` bindings into `ContextUpdateProposal`. After independent origin verification, retained acceptance and an authorized manual target edit equal to `source_value`, `context close-reply` appends a `ContextGapResolution` carrying proposal/source digests, verifier/closer identities, target and applied-value hash. Active-gap ranking honors the resolution only while that exact value remains present; reversion reopens attention. This code path is not operational authorization until the owner populates the program allowlist and resolves the applicable D05/D08/D09 review-window, routing and qualification policy.

**Zone B AI extractors (`src/ai/discovery/`):**
Discovery extractors return `DiscoveryRunResult` objects; they never call the event write API (INV-DM-6). Zone A `discovery_run_recorder.py` translates results into ledger candidates.
- `lt_deck_extractor.py` — LT deck PPTX/EML extraction via python-pptx and MIME parsing.
- `newsletter_extractor.py` — prior newsletter HTML/EML extraction.
- `email_extractor.py` — inbox email extraction.
- `sharepoint_doc_extractor.py` — SharePoint document extraction.
- `kb_claim_extractor.py`, `kb_event_extractor.py`, `kb_decision_log_extractor.py` — Knowledge Base extraction with recorded LLM fixtures for CI.

**Zone C M365 connectors (`src/m365/discovery/`):**
M365 connectors enumerate and hydrate sources; they write only to candidate store via Zone A seam.
- `workiq_pipeline.py`, `teams_pipeline.py`, `sharepoint_pipeline.py`, `outlook_pipeline.py` — four connector implementations. `sharepoint_pipeline.py` is the primary gather path for SharePoint ref docs and LT decks; change-detection via `gather_state.json doc_states`; `--force-refresh` bypasses cadence throttle.

**Quality gate enforcement:**
All 13 data-model quality gates are registered and enforced. Hard-block gates enforced at write time or CI: QG-DM-1 (chain integrity), QG-DM-2 (projection determinism), QG-DM-4 (hardlock immutability), QG-DM-8 (source-ref completeness), QG-DM-11 (knowledge-context determinism), QG-DM-12 (self-containment). Advisory gates surfaced through `vertex ledger status`, `vertex doctor`, and `vertex ledger triage`: QG-DM-3, QG-DM-5, QG-DM-6, QG-DM-7, QG-DM-9, QG-DM-10, QG-DM-13. CI registry anchors in `tests/contracts/test_dm_ci_gate_contract_registry.py`.

**Invariant enforcement (INV-DM-1..6):**
- INV-DM-1 (append-only + §10.8 redaction exception): code review + `verify_event_log` redaction-awareness.
- INV-DM-2 (ULID monotonicity): enforced at write time in `ulid.py`.
- INV-DM-3 (hash-chain integrity): `verify_event_log` + `tests/unit/test_ledger_event_log.py`.
- INV-DM-4/5 (projection determinism + no wall-clock): `tests/golden/test_ledger_projection.py::test_qg_dm_2_projection_golden` and `test_no_wall_clock_in_projection`.
- INV-DM-6 (Zone B/C no event write): AST scan in `tests/contracts/test_import_boundaries.py::test_inv_dm_6_zone_b_c_discovery_never_calls_event_write_api`.

**Operational contract:**
- JSONL is authoritative; SQLite artifacts (`<id>-index.sqlite3`, `current.sqlite3`) are rebuildable caches/projections.
- **Projection input binding (RELO-W2.10c):** Schema version 2 / projector version 5 bind cache reuse to deterministic visible-event representations and program identity, both bitemporal filters, and the acknowledged-gap ID set. Capture triage decisions once and use that same tuple for admission and projection. Changed/contracted history, missing watermark/stamps, old schema (including absent columns), changed filters/acknowledgements or unroutable deltas rebuild before reuse. Supported bounded append-only deltas remain incremental; affected event-owned links/shadows are replaced, orphan links recomputed, and field-lock controls are excluded from domain provenance. Watermark and input stamps commit with derived rows; a failed incremental fold rolls back. Full SQLite and memory projections emit equivalent metadata. Four golden metadata rows change only versions and added digests, preserving all entity/evidence data. This does not seal source writers, qualify full-rebuild concurrency, implement shared verdict invalidation or establish scale/resource budgets.
- **Projection writer contention:** Cooperating full and incremental builders acquire the program-ledger capture fence, then a resolved-target writer lock, before selecting or validating inputs and hold them through commit or replacement. Supplied events for the current target must match the authoritative visible events at the requested cutoffs; explicitly supplied acknowledgements must match the current acknowledged-gap set. Mismatches raise `ProjectionConflictError` without replacing the target. Explicit noncurrent targets retain supplied-input semantics. A historical replay remains historical and can replace the current target; gap decisions are not historically filtered. Full builds use unique same-directory temporary files. Incremental folds also check their selected projection metadata, excluding `built_at`, under `BEGIN IMMEDIATE`. The automatic post-write hook rereads the event log and retries one conflict; on repeated failure it logs the error without undoing the persisted event. Direct callers receive the conflict. The five-second capture-fence timeout can refuse event or triage operations during a long replay; this coordination does not qualify noncooperating or cross-host writers, open-reader/WAL replacement, crash recovery, shared verdict invalidation or operational scale.
- **Dependency replacement parity (RELO-W2.10a):** Incremental projection removes links owned by historical declaration event IDs for affected dependency IDs inside its existing transaction before re-folding. Endpoint-based deletion is not used: unrelated dependencies sharing endpoints retain their links. Projector version 3 forces the existing full-rebuild fallback for older materializations, including replay with no new events. Authoritative events, schema, external checkpoint stores and the separate ProgramReality projection remain unchanged; this is not complete verdict-cache invalidation.

**Shared capture/verdict invalidation (RELO-W2.10, local closure):** Projected dependency inputs and retained report-verdict inputs use one typed deterministic identity. Source-input, selector, snapshot or dependency changes invalidate the affected materialization before reuse; incremental output and full rebuild must agree. The report hashes dependency facts from its captured fact snapshot without reopening the event ledger; unrelated facts do not affect that identity. Confirm and the latest published reader compare against the same current read-only dependencies, not the draft pin. Missing, mismatched or unreadable current identities warn that the verdict may be out of date but do not reject a valid saved verdict. Malformed retained observations still refuse rather than silently falling back to a freshly computed value. Full-projection contention, external reconciliation and live operational scale remain qualification concerns.
- `vertex ledger replay` and `vertex ledger verify` operate over the append-only log, not the projection database.
- `vertex backup` recursively captures the ledger files under its existing `programs/`, `knowledge/` and `editions/` roots, including event logs, candidate audit, projections, snapshots and evidence-vault artifacts. This fixed root subset is not a complete workspace/store inventory.
- **Per-database capture (RELO-W0.13c):** Repository backup and explicit checkpoint database files reuse the SQLite online-backup primitive for `.sqlite3`, `.sqlite` and `.db` suffixes, with a read-only source connection. Repository captures omit corresponding live WAL/SHM/rollback-journal sidecars; the standalone snapshot includes committed WAL content, excluding uncommitted transactions. Unassociated ordinary sidecar-named files remain ordinary files. Capture failures produce no successful backup manifest and the CLI reports create failure with exit 2 in human/JSON/CSV formats. Existing manifests/restores and ordinary files remain compatible. Per-database consistency is not cross-store/config atomicity, source authenticity, complete integrity verification, workspace completeness or recovery/RPO/RTO qualification.
- **Declared canonical store capture (RELO-W0.13d):** New repository-subset manifests use version `1.1` and declare discovered program IDs plus canonical fact/reality database paths as present or absent/unassessed. Existing supported canonical databases are captured individually with the same SQLite primitive; incompatible configured mappings and invalid discovery fail before capture. `included_roots` retains its recursive-root meaning and does not imply recursive capture of the database directory. Offline verification reconciles declared present-store obligations, captured program metadata and file records/bytes; malformed new manifests and unknown versions fail, while legacy manifests retain listed-file integrity semantics with scope unassessed. Default restore verifies before mutation; skip-preflight still validates structure and reports scope not checked. Human/JSON/CSV output distinguishes repository subset, declared-obligation verification and recovery not assessed. This detects inconsistent omissions, not coordinated inventory tampering, complete authoritative scope, cross-store consistency or operational recovery readiness.
- **Verified restore bytes (RELO-W0.13e):** Default repository restore loads one manifest for structural validation, preflight and copying, then checks each copied destination hash against that same verified entry before counting success. Changed source bytes or copy corruption cannot yield a successful restore. Expected copy/hash I/O failures use the existing typed CLI error path; unexpected implementation errors propagate. A later-file failure can leave earlier destination files and does not establish atomic restore, rollback or safe resume. Explicit skip-preflight retains unchecked-integrity semantics and its unassessed-scope disclosure.
- **Bounded capture traversal (RELO-W0.13f):** Classify each fixed root and recursive descendant without following links before collection. Existing roots must be ordinary directories; descendants must be ordinary directories/files. Links, reparse points, unsupported entries, enumeration failures and entries disappearing during enumeration fail through existing `StateError` before payload copying or manifest publication. Absent roots retain omission compatibility. No link target is implicitly authorized by its lexical in-root path. Root list, manifest/verification/restore semantics and database capture remain unchanged; source mutation after enumeration, historical provenance and complete recovery are not qualified.
- **Unambiguous manifest properties (RELO-W0.13g):** The shared JSON manifest loader rejects repeated decoded property names within any object, including equal-valued duplicates and escaped-equivalent names, before structural validation. This applies to every version and to verify, restore (including skipped preflight) and backup-reference search. Ambiguous legacy documents previously accepted by last-property-wins decoding now fail explicitly; uniquely declared current, legacy and unversioned manifests preserve their existing semantics. Diagnostics do not echo arbitrary manifest values. This rule does not authenticate the manifest or establish inventory completeness, and changes no checksum, size, path-containment or capture-scope contract.
- Backfill procedure for Tier A (LT decks), Tier B (newsletters), and Tier C (KB): see `governance/runbooks/ledger-backfill-runbook.md` (tracked, generic) or a workspace's own `docs/ledger-backfill-runbook.md` (gitignored, program-specific detail).
- NFR-3 (50K replay budget): `project_program_events()` for 50K events must complete in < 60 seconds. Validated by `tests/unit/test_ledger_perf.py::test_replay_perf_50k` (`@pytest.mark.slow` and `@pytest.mark.perf`), run as an explicit serial CI gate.

### 9.17.1 Common Persistence Kernel (CPK) — arch-fix.md Part A, Phases 0–1

Foundational persistence primitives closing the architecture-remediation program's Phase 0/1 (see `.archive/specs/arch-fix.md` for the full audit trail and `.archive/specs/bklg.md` §7 for remaining Phase 2/2b/3 work). These exist as reusable Zone A infrastructure. ADO `create_task.v1` is wired through the local admission/outbox/receipt path; AI-safety and the other registered provider operations retain their separately documented wiring and qualification gaps.

**Event-log hardening.** `event_log.py`'s append path was O(n) per write (a full `read_events()` re-scan for the hash chain plus a full-file `_count_lines()` for the index line number). It now maintains a small, self-healing O(1) tail cache (`programs/<id>/ledger/events/_tail.json` — last event hash, last `recorded_at`, active file name/size/line-count) that falls back to the exact prior full-scan behavior whenever the cache is missing, stale, or doesn't name the currently-resolved target file (rotation, cross-process drift, first-ever write). The cache is a pure write-path optimization; every reader (`read_events`, `verify_event_log`, projections) still derives truth from the JSONL files, never the cache. `event_index.py` now opens through `open_program_db()` (network-aware WAL/DELETE journal-mode selection) instead of hardcoding `PRAGMA journal_mode=WAL`.

The event-log and event-index path helpers require the existing lexical bare
program-identifier rule, rejecting invalid selectors with a content-free
`StateError` before path-derived storage access. This applies to event-log
append and read paths and to index reads and rebuilds; valid bare identifiers
retain their existing selected-root mappings. Upstream envelope validation can
reject malformed values earlier with `ValueError`. This is not authentication,
complete platform filename validation or physical containment through links;
it does not extend to other ledger stores or repair historical records.

**New primitives (`src/core/ledger/` unless noted):**
- `program_sequence.py` — monotonic per-program sequence allocator (`next_sequence()`/`current_sequence()`), atomic via SQLite `UPDATE ... RETURNING`.
- `src/core/workspace_lease.py` - coarse-grained pessimistic workspace lease (owner + TTL + fencing token; `acquire_lease()`/`renew_lease()`/`release_lease()`), atomic via `BEGIN IMMEDIATE`. Resolves the multi-host single-writer paradox: a local queue can't serialize writers on other hosts against a shared network workspace. Gather acquires and renews it in every mode, including `off`; facts-only gathers also acquire it. Uses `open_program_db_with_retry()` (`src/core/_db.py`) rather than `open_program_db()` directly: `PRAGMA busy_timeout` doesn't reliably cover the brief exclusive lock a brand-new database file's WAL-mode conversion needs, so many hosts racing to acquire a lease against a not-yet-existing lease file can otherwise hit `sqlite3.OperationalError: database is locked` - a real failure surfaced by `test_workspace_lease.py`'s 8-thread concurrent-acquisition test, fixed with bounded jittered-backoff retry on the connect+PRAGMA phase specifically (not a blanket retry-everything). `program_sequence.py` and `durable_outbox_store.py` use the same retry wrapper for the same reason.
- `projection_checkpoint_store.py` — per-projection watermark (event id + `recorded_at`) plus projector/policy version and an optional checksum, for future replay/drift detection.
- `src/core/unit_of_work.py` — `open_unit_of_work({alias: path, ...})` commits correlated writes across multiple separate SQLite files as one atomic transaction, via SQLite's transactional `ATTACH` (each attached database still gets its own network-aware journal mode, matching `open_program_db()`'s per-store behavior rather than forcing one mode connection-wide).
- `durable_outbox_store.py` — generic, table-agnostic lease/attempt/dead-letter engine: `pending→leased→dispatched→succeeded→audited→completed`, with `failed_retryable` (re-leasable once due) and true terminals `uncertain_remote_state`/`failed_terminal`/`compensation_required`/`dead_letter` requiring an explicit `mark_manually_resolved()`. Stale leases (expired TTL) are reclaimed by a different owner via a bumped fencing token; a caller presenting a superseded fencing token gets `LeaseNoLongerCurrent`, never a silent overwrite.

**Connection setup cleanup:** `open_program_db()` closes a connection if configuration fails before its unit of work is returned. The setup error propagates when cleanup succeeds; a cleanup error is surfaced with the setup error chained. Existing lock/busy retry, journal selection, read-only and successful transaction behavior are unchanged. This does not certify recovery or multi-host operation.

**Expired dispatched uncertainty (RELO-W5.4a):** Create-task retry classifies an expired `dispatched` row as `uncertain_remote_state` before backlog draining, never redispatching it. Classification checks exact key/domain/correlation/payload, observed old owner/token/expiry and the current workspace owner/token/acquisition/expiry in the existing attached unit of work; clock sampling follows transaction locking. It compares timezone-aware expiry instants, not variable-precision timestamp strings: an outbox lease expires at equality and a workspace lease is no longer live at equality. Active, naive or unprovable expiry and changed handles refuse. Classification fences the old worker without renewing expiry or changing attempts/payload/hashes/retry scheduling. Repeated uncertainty returns the unchanged unresolved outcome and completed rows retain repeat refusal without fabricated remote IDs. Enqueue key reuse requires exact persisted payload identity. Existing explicit manual closeout remains separate; no remote outcome, automatic retry or recovery qualification is inferred.

**Shared outbox scheduling containment (RELO-W5.1 partial):** The generic lease engine samples UTC after taking its write lock, compares aware retry/lease deadlines and creation times by instant, and selects the oldest eligible row in the requested domain. It samples UTC again after the scan to set the lease expiry and update time. The returned row is captured from that update within the transaction, so it cannot adopt a successor's owner or fencing token through a post-commit reload. The claim may already be expired or reclaimed when returned, and registry handlers remain at-least-once. Pending and retryable rows without a retry deadline remain eligible; a leased row without expiry remains ineligible; equality is due. Malformed or timezone-naive creation or applicable non-null deadline evidence in any active row in the requested domain raises a content-free `OutboxError` before changing a row, even when another row is ready. A selected leased row's retained retry timestamp is also validated before mutation; unused retry timestamps on other leased rows and unused expiry values on pending/retryable rows are not checked. Other domains and inactive statuses remain outside that check. Selection scans active rows under the lock; no large-queue, multi-host, provider or reconciliation qualification is implied.

**Create pre-dispatch fence (RELO-W5.1 containment):** Before the create callback, the existing attached transaction checks the retained leased row and workspace owner/token/acquisition/expiry against the observed handles and a clock sampled after locking. Changed, missing, expired or naive lease evidence refuses before the callback; a row that cannot be parsed raises `LeaseNoLongerCurrent` with the parsing error chained. On lost evidence the dispatcher retains the workspace lease; otherwise its cleanup releases only the unchanged handle. Generic `mark_dispatched` and expiry comparisons outside the separate shared outbox scheduling containment remain unchanged. Identical reused handle values are indistinguishable, and a worker paused after this local check can still invoke the provider after takeover. This is not external provider fencing, cross-host recovery qualification or generalized actuation.

**Terminal containment (RELO-W5.1b):** Every automatic transition checks the current row status inside its existing immediate transaction, after owner/token admission. All seven true terminals (`uncertain_remote_state`, `failed_terminal`, `compensation_required`, `dead_letter`, `manually_resolved`, `completed`, `cancelled`) reject automatic mutation, including a late success from the same owner/token. Explicit manual closeout remains separate. Create-task dispatch rejects a missing or currently non-dispatchable requested row before acquiring a workspace lease or draining unrelated backlog; uncertainty retains its unresolved return and completion retains repeat refusal. Existing direct leased-to-completed registry handling is unchanged. This establishes neither a complete predecessor-state matrix nor remote reconciliation, retry or compensation authority.

**Transition ordering (RELO-W5.1b follow-through):** The same transaction now enforces predecessor states after owner/token and terminal checks: `dispatched` from `leased`; `succeeded` from `dispatched`; `audited` from `succeeded`; `completed` from `audited` (or `leased` outside the `actuation_dispatch` domain for existing local registry delivery). Retryable failure requires `leased`, never a recorded dispatched effect; terminal failure permits `leased`/`dispatched`, uncertainty requires `dispatched`, compensation requires `succeeded`/`audited`, and dead-letter permits `leased`/`failed_retryable`. Unknown/current-repeat/out-of-order states refuse with `OutboxError` and no row mutation. The prior paragraph's predecessor-matrix exclusion is historical and superseded by this bounded guard; remote reconciliation, receipt authentication, lease-expiry guarantees and completed-effect correctness remain unqualified. Actual create dispatch uses the guard before its provider callback, including a state changed after lease selection; local registry delivery/replay remains unchanged.

**Retained create destination (RELO-W5.2a):** The ADO create callback requires an object payload whose retained `org` and `project` exactly match the current client's destination before constructing a patch or sending a request. Missing/mismatched destinations produce the existing definite failure result and terminal outbox outcome; backlog cannot be silently retargeted after configuration changes. Nonobject JSON uses empty dispatcher diagnostic metadata, but the original raw payload still reaches the callback for explicit rejection, never successful empty-task substitution. No other client is constructed, destination inferred or permission expanded.

**Create acknowledgement receipt (RELO-W5.5 local authority):** Actual create dispatch supplies a version-1 JSON receipt to `mark_succeeded`; the shared store inserts it in the same `BEGIN IMMEDIATE` transaction as `dispatched→succeeded`, with remote ID/revision, exact retained payload SHA-256, approval/authorized-effect reconciliation, compensation intent, acknowledgement time, attempt count and fencing token. Every terminal/failure/reconciliation/compensation transition also receives an atomic `outbox_state_receipts` row. Insert/update/duplicate failure rolls back the state; read-only lookup creates nothing. A replacement worker resumes both `succeeded` and `audited` from the unchanged receipt after lease expiry, without another callback. Compensation intent is reclassified to `compensation_required`, never completed accidentally. Changed, missing, malformed or active-owner evidence refuses; secondary ledger projection remains best effort. Provider principal authentication, legacy backfill and real external acknowledgement remain independently qualified.

**Observed first-create revision (RELO-W5.5 continuation):** `DispatchResult` and `ActuationDispatchOutcome` append optional defaulted `remote_rev` fields, preserving earlier positional construction. The actual ADO callback accepts omitted/null revision as unavailable and a supplied positive integer/nonboolean revision as observed evidence; bool/string/float/nonpositive revisions produce terminal uncertainty after the request. The shared dispatcher repeats supplied revision validation for other callbacks, adds `remote_rev` to the existing version-1 acknowledgement receipt and consumes the persisted revision in its outcome. First-create manifest application uses that outcome rather than hardcoded `1`. No database change/backfill, additional read request or provider retry is introduced. Existing search-before-create adoption still reports an inferred revision and remains outside this bounded qualification; acknowledgement revision is not authenticated approval, current remote-state reconciliation or full terminal receipt certification.

**Create recovery lookup (RELO-W5.4b):** An already-attempted create is adopted only after a complete, single-hit intent-marker WIQL lookup and one matching batch row containing the exact marker tag token and normalized proposed title. Exactly one pagination outcome must report the fetched count, a positive page count and no truncation. Unavailable authentication/query/readback, empty or ambiguous lookup, malformed fields and mismatched marker/title persist a failed proposal requiring explicit reconciliation before enqueue or dispatch; retained outbox rows and successful-adoption events remain untouched. Unmarked title-only recovery is retired. First attempts and verified lost-response adoption remain supported. This does not establish full desired-field equivalence, authenticated principal/approval binding, remote consistency or generalized reconciliation authority.

**Recovery identity/revision follow-through:** `_search_existing_create` now returns the exact readback `(remote_id, remote_rev)`; both selected WIQL ID and object batch row ID must be positive integers/nonboolean and equal. Missing/nonobject batch rows refuse with the existing safe `QueryError` path. The already-required batch read's optional top-level `rev` must be a positive integer/nonboolean when supplied; absent/null remains unavailable, with no coercion or field fallback. Manifest adoption uses this observed revision instead of `1`, without another read, create call, schema/backfill or successful event on refusal. This supersedes the prior inferred-adoption-revision exclusion for new observations only; it does not close uncertain outbox rows, write authoritative reconciliation receipts or prove complete desired fields/current remote-state/authorization.

**Create HTTP uncertainty:** `MutationOutcomeUnknown` subclasses `QueryError` for the existing writer transport. Mutation requests set `allow_redirects=False`; 408, 5xx, nonfinal and redirect statuses raise typed unknown outcome without raw response body. Other 4xx retain definite rejection; 401's credential guidance and 429's single Retry-After courtesy wait/no retry stay unchanged. Successful empty body remains `{}` (create's missing-ID gate yields uncertainty); invalid JSON or a nonobject decoded body raises safe typed uncertainty. Actual create callback handles this type and `QueryTimeoutError` before ordinary definite `QueryError`, emitting an uncertain result that the shared outbox persists with an alert and no automatic re-lease/success receipt. Existing escaped transport failures still use the outbox's uncertainty path. Non-create apply/rollback retain their `QueryError` failure handling and now carry unknown-outcome guidance; they are not thereby migrated to a durable outbox. Read retries remain unchanged. Scripted commit-before-error and exact-marker adoption test one remote effect/no second mutation; this does not certify provider capabilities, full reconciliation or the generalized fault framework.

**Create audit target attribution:** On first-create completion, `ADOWriter` builds one applied entry from the attempted entry and the durable dispatch outcome's remote ID/revision. It passes that value to the existing audit-signal helper and returns it for manifest persistence. Existing signal ID/entity refs/prose/work-item metadata and review ID consequently bind the actual target rather than placeholder `0`; the existing exact fingerprint distinguishes multiple created targets in one proposal without a dedup-policy change. JSONL and SQLite controls preserve legacy signals, retain distinct audits and leave applied-manifest replay unchanged. Failed/uncertain creates do not emit success audits. No historical backfill, new audit for recovery-adopted/backlog creates, action-tracker redesign or audit/manifest atomic transaction is implied; these remain separate convergence/recovery gaps.

**Verified adoption audit follow-through:** The already-attempted create branch builds a resolved adopted entry after verified recovery lookup and passes it to the existing audit helper before returning it for manifest persistence. Optional `adopted_existing=False` preserves ordinary helper callers; adoption sets true, emits explicit adoption prose and adds `adopted_existing: true` metadata. Existing signal fingerprint/review policy and file/SQLite store selection remain unchanged. An existing target audit is retained rather than rewritten; malformed recovery emits no success audit and applied-manifest replay skips adoption. This supersedes the recovery-adoption audit exclusion above, not backlog convergence, atomic signal/review/manifest repair or authoritative reconciliation. No provider request, schema migration or uncertain-row mutation is added.

**Requested-field readback follow-through:** `_search_existing_create` receives the current proposal task data and derives additional desired fields from `_build_create_task_patch`, excluding title/tags already checked by their canonical rules. It requests those fields in the existing single batch call and compares equal type and value without bool/numeric coercion. `System.AssignedTo` alone accepts a string or identity object's `uniqueName` compared with stripped casefolded nonempty requested string; no display-name/alias fallback. Exact description/path/date strings conservatively refuse provider transformations. Omitted/non-sent fields are not constrained. Missing/malformed/different requested fields raise safe `QueryError` before adoption events/audits/manifest success, with no retry or uncertain-outbox mutation. No new schema or extra provider round trip. This retires title/marker-only proof for these supplied fields; current-proposal-to-retained-payload binding, authenticated identity, consistency, terminal reconciliation and audit repair remain unqualified.

**Retained create-reference follow-through:** `ADOUpdateEntry` appends optional defaulted `outbox_id`, serialized as a nullable manifest field and preserved by replay/adoption; missing legacy fields upcast to None, supplied nonstring/blank values raise explicit `ValueError`. The writer constructs its key/payload once for both first-create and recovery, persisting reference/intent/time before enqueue/dispatch. A referenced entry enters recovery even if attempted time is unavailable; missing intent refuses before generating one. Before provider reads, current key must equal the reference and read-only `load_entry` must find an exact actuation-domain/correlation/payload match. Missing row or changed proposal/destination/intent/payload refuses without queue mutation. Legacy reference-free recovery remains supported but outside this binding guarantee; no backfill, new database schema, authenticated reference, downgrade prevention, reconciliation receipt or unknown closeout. A crash before enqueue leaves missing retained evidence requiring explicit reconciliation, never an inferred safe retry.

**Create missing-review repair:** The existing audit helper retains duplicate-fingerprint suppression, but an exact existing create signal ID with no stored review proceeds to the existing `append_review` call without appending/replacing the signal. Any existing review causes return, preserving approved/dismissed/deferred decisions and their actor/time/note. Non-create duplicates and fingerprint duplicates without exact ID remain suppressed. A missing review is recorded at verified recovery time using the existing system audit-review policy; it is not provider execution approval. Store failures propagate before manifest application, permitting another verified rerun without a remote create. Actual JSONL/SQLite first-create signal-write/review-failure tests preserve completed outbox evidence and restore one review after retained-intent/readback gates. No schema, historical sweep, applied-manifest repair, atomic transaction, authenticated review authority or outbox closeout is added.

**Effect identity and first binding (RELO-W5.1, W5.3, W5.8):** `effect_id_v1` hashes operation, target and normalized payload, excluding approval and audience metadata. `semantic_effect_key` separately binds causal occurrence and provider/tenant/project. `outbox_effects` binds each effect to its first row in the enqueue transaction, so same-semantic-effect/different-intent retries return the owner row without an orphan. Marker-capable effects atomically reserve one `vertex-effect-…` approved marker in `outbox_marker_reservations`; changed/missing reservation blocks before callback. Confirmed reconciliation requires exact `AuthorizedEffect`, provider target/value/principal/recipient/manifest and resulting revision evidence; marker ID alone is inconclusive. Effect states remain `intent → dispatched → confirmed`, or `uncertain`; Teams/email markers remain deliberately unqualified.

**RELO-W5 deterministic fault/replay and compensation contract:** `tests/support/actuation_fault_harness.py` replays 11 local scenarios: before lease, after lease, definite failure, response loss confirmed/absent/conflict, crash before receipt, post-success crash, post-audit crash, duplicate semantic intent and compensation request. Each replay compares terminal status, state receipts, callback/effect counts and alerts and permits zero duplicate provider effects. `OperationCapability` names a compensation operation for locally modeled inverse ADO mutations (`delete_comment.v1`, `remove_tag.v1`, `restore_field.v1`), while create-task/Teams/email are non-compensable. Compensation records `compensation_required` and the named action; it never executes a compensating write. Live inverse-action qualification, irreversible send treatment and provider-specific markers remain external gates.

- `program_checkpoint_manifest.py` — `ProgramCheckpointManifest` composes event-log position + `program_sequence` + `projection_checkpoint_store` + caller-supplied outbox watermarks/tracked-file hashes/schema versions into one content-addressed (self-hashing) checkpoint; `verify_manifest_against_disk()` detects drift between a captured manifest and current on-disk store state (the restore-drill check).
- `src/core/quality_gates/gate_registry.py` — central `RESERVED_GATE_IDS` map + a code scanner (`scan_defined_gate_ids()`) so a new gate ID can be checked for collision before it's claimed. QG-29 is the fail-closed AI release-audit gate, live and enforced — see §12.1a.
- `src/core/authority_registry.py` — composed, read-only view over `source_authority.yaml`, the ledger event registry, `fact_sor_state.py`, and `state_reader_registry.py`; answers, per authority family, which source is primary, which fact types/event prefixes back it, and its SoR-flip configuration.

**AI-safety groundwork (`src/ai/safety/`):** `ai_trace_sanitizer.py` (`sanitize_ai_io()` — credential redaction via `src/core/rev/privacy.py::scan_credentials`, then PII scrub via `pii_scrubber.scan_text`, then a size bound — never returns raw text) and `ai_trace_capture.py` (`capture_ai_io()` — opt-in via `VERTEX_AI_TRACE_FULL_IO`, off by default; writes sanitized excerpts to `ai/llm_trace_full_io.jsonl`, a 90-day-TTL sidecar registered in `governance/data-classification.yaml`/`privacy_matrix.py`). This bakes a real-I/O corpus for the AI Safety Boundary's semantic-validator eval harness (§12.1a, live) — `llm_trace.py` itself remains metadata-only, a deliberately separate concern from the durable release-audit trail.

**Test coverage:** `tests/unit/test_program_sequence.py`, `test_workspace_lease.py` (includes a multi-thread concurrent-acquisition test), `test_projection_checkpoint_store.py`, `test_unit_of_work.py` (cross-database commit/rollback atomicity), `test_durable_outbox_store.py` (full lifecycle + stale-fencing-token rejection), `test_program_checkpoint_manifest.py`, `test_ai_trace_sanitizer.py`, `test_ai_trace_capture.py`; contract tests `test_qg_gate_reservation_contract.py`, `test_authority_registry_contract.py`, `test_nfr_budget_freeze_contract.py`.
#### Unified effectively-once actuation contract

**Guarantee.** Vertex guarantees *effectively once per external effect*. It never claims distributed exactly-once delivery or atomicity across independent provider systems. Every ADO state/field/tag update, comment, task creation, Teams post and email send must be admitted, dispatched, reconciled and receipted by the one outbox service (`src/core/actuation_outbox.py` over `src/core/ledger/durable_outbox_store.py`). Only an operation whose `OperationCapability.dispatchable` is true may reach a provider callback; today that is `create_task.v1` alone.

**W5 outbox safeguards:** Expected-entry fencing captures the retained row before provider lookup and refuses stale reconciliation or drain when a row, attempt or effect-owner fence changes. Same-effect enqueue remains atomic. Disabled operations refuse before provider lookup; `OperationCapability` records provider/API, principal and scopes, native idempotency, semantic dedupe, marker/readback, consistency, compare-and-set, errors, retry safety, rate limits, receipt and compensation policy. Missing retry qualification remains unknown and fails closed; an `ABSENT` observation after dispatch is uncertain, not a new pending attempt. Legacy `pending`/`absent` receipts remain untouched for manual review. Supplied approval identity and evidence times must match the durable approval and snapshot; approver and recorder are distinct, with lazy provenance only when needed. Teams/email marker evidence must match content hash, target and approved audience, including a nonempty intended-recipient list; provider correlation is separate from revision. `vertex actuate reconcile-outbound --evidence <file>` reads supplied observations only, never contacts a provider and refuses malformed evidence with a fixed message. Offline compensation intent is fenced to the proposal, target, canonical effect and current workspace; retained ADO rollback acquires/releases the workspace lease. Inverse provider dispatch, Teams/email dispatch and parent/child workflow wiring remain disabled or open as applicable.

**Identity layers.** The layers are distinct and must not be merged:

| Identity | Composition | Purpose | Code |
|---|---|---|---|
| `semantic_effect_key` (`sek1:` prefix) | program + provider + tenant + project + versioned operation + `target_identity` + `causal_occurrence_id` + `desired_effect_hash` of the operation-normalized payload | Deduplicates one external effect across intents, retries and policy revalidation | `src/core/operation_capabilities.py` `semantic_effect_key`, `normalize_semantic_payload`, `desired_effect_hash` |
| `effect_id_v1` | operation + target + normalized payload (approval and audience excluded) | First-row binding in `outbox_effects` | `src/core/actuation_outbox.py` `effect_id_v1` |
| Intent ID (`operation_intent_id`) | Unique per proposal/approval attempt | Lifecycle identity; never part of semantic identity | — |
| Outbox/provider request key | `program_id:org/project:operation:target_identity:operation_intent_id` | Outbox row and capability-level request identity | `src/core/operation_capabilities.py` `provider_request_key` (byte-identical to `actuation_idempotency_key`) |
| Approval | Immutable approval event bound to the exact payload hash, principal, audience, preconditions and policy revision | Authorizes one effect | `src/core/actuation_approval_store.py` `create_actuation_approval` |
| Provider-native request key | Supplied only where the operation's verified capability supports one | Provider-side deduplication | (open: RELO-W5.8) |

Identity rules:

- Approval and policy versions are excluded from semantic identity. They are recorded on the intent and revalidated at claim and immediately before dispatch; they decide whether an effect may proceed, never whether it is the same effect. A policy re-version or re-approval must not create a second effect.
- `causal_occurrence_id` (the lifecycle transition, meeting or publication cadence the effect answers) is required and nonempty. Two distinct occurrences with identical content and target remain two effects.
- A formatting-only payload change must not change `desired_effect_hash`; a material semantic change must.
- A create without a pre-existing target derives its target from origin, destination and desired effect (`create_target_identity`, `origin1:` prefix), never from a freshly generated intent ID.
- Hashes are retained with collision-resistant canonical bytes or verifiable references; a hash is neither authorization nor proof of effect. (open: RELO-W5.8)
- Each operation declares its deduplication window, normalization rules and treatment of intentional repeats (recurring comments/reminders) by recorded owner decision. No global time window applies. (open: RELO-W5.8)
- Required tests: a policy-version change cannot duplicate an effect; two retries of one occurrence deduplicate; two occurrences stay separate; a formatting-only change cannot evade deduplication; a material change creates a new effect. Existing coverage: `tests/unit/test_actuation_effect_identity.py`, `tests/unit/test_operation_capabilities.py`.

**Admission preflight.** Before leasing, and again under the dispatch lease immediately before the provider callback, admission must verify:

| Check | Local mechanism |
|---|---|
| Global, program and rule enablement (YAML flags boolean; omitted = false) | `src/core/actuation_engine.py` `actuation_execution_block_reason`; qualified path `src/core/actuation_approval_store.py` `verify_qualified_admission` |
| Approval present, unrevoked, unsuperseded; payload hash and policy version match; approval TTL valid | `verify_qualified_admission` |
| Evidence/source freshness within the operation's policy | `ActuationPreflightObservation.evidence_snapshot_id`/`observed_at`; per-operation freshness bounds (open: RELO-W5.2) |
| Target identity resolves to exactly one target | `ActuationPreflightObservation.target_count` |
| Current provider revision/state equals the proposal precondition | `ActuationPreflightObservation.current_revision`/`current_state` |
| No existing remote marker/effect and no conflicting active intent | `marker_found`; `outbox_marker_reservations`; `outbox_effects` first binding |
| Rate and blast-radius reservation held under the same durable lease as dispatch eligibility | Qualified admission reservations in the outbox database |

Revocation before the dispatch boundary stops (cancels) the undispatched effect. After an effect is recorded as dispatched, revocation, timeout, lost response, crash or a stale worker requires explicit uncertainty and reconciliation; never cancellation or blind retry. A database check followed by an unfenced write to a separate approval or policy file is not atomic admission: admission must use one enforceable authority/commit protocol across the stores it reads, or fail closed. (open: RELO-W5.2)

The local workspace/outbox lease fence cannot stop a paused process, an older binary or a direct provider client from calling the provider after the local transaction. Automatic recovery therefore requires a proven provider idempotency/readback contract or independently qualified process/credential fencing, and activation on a new host requires exclusion of the old host. (open: RELO-W5.4)

**Remote markers and compare-and-set (decision D-W5.3, approved).** Marker and precondition contracts are per operation:

| Operation | Remote marker | Precondition | State |
|---|---|---|---|
| `create_task.v1` | Stable tag/custom-field marker (`approved_remote_marker`, `vertex-effect-…`) | None (new item) | Implemented |
| `add_comment.v1` | Stable hidden or policy-approved comment marker | — | (open: RELO-W5.3) |
| `add_tag.v1`, `set_field.v1` | Per-capability marker | Revision compare-and-set | (open: RELO-W5.3) |
| `teams_message.v1`, `email_message.v1` | No ADO marker. Persist content hash, target channel/message/thread, audience manifest and provider correlation; reconcile by provider lookup where the API permits | — | Not dispatchable; separate contract (open: RELO-W5.3) |

Preflight and reconciliation search by marker **and** desired effect; a marker hit alone is inconclusive. Provider request/response IDs and the resulting revision are stored. When provider lookup cannot prove the effect, the effect stops in uncertainty requiring explicit manual resolution. A successful transport response is not proof of recipient delivery.

**Operation capability contract.** Every operation version must declare the properties below. Unregistered operations receive `CapabilityRefusal(reason="unknown_capability")`, never a default.

| Declared property | `OperationCapability` today |
|---|---|
| Operation type/version | `operation` |
| Effect class (create/append/mutate) | `effect_class` |
| Live dispatch permission | `dispatchable` |
| Marker write/search semantics | `supports_remote_marker`, `marker_strategy` |
| Reconciliation support | `reconcilable` |
| Rollback or compensating action | `compensable`, `compensation_operation` |
| Maximum blast radius | `max_blast_radius` |
| Provider/API version; execution principal and required scopes; native idempotency semantics and retention; read-after-write consistency bound; complete lookup predicate; compare-and-set support; definite-versus-ambiguous error taxonomy; safe-retry predicate; rate limit; receipt evidence | (open: RELO-W5.8) |

The dispatcher must not infer retryability from HTTP status alone. An ambiguous dispatch is retryable only when native idempotency, or a complete marker/read-back lookup after the declared consistency interval, proves another provider effect cannot be created. Unsupported or unverified operations are unavailable for automatic replay.

**Reconciliation.** On timeout, connection reset, response loss or worker crash the outbox must: (1) mark the row uncertain durably; (2) take a reconciliation lease; (3) query the provider by target, marker, revision and desired effect; (4) record success only when exactly one matching effect exists; (5) when none exists after the bounded consistency window, retry the same intent only if the capability proves the lookup complete and the retry duplicate-safe; (6) block and alert on multiple, conflicting, truncated or unavailable results; (7) emit a terminal receipt and autonomy-audit event. Reconciliation compares destination, principal, target, desired value/content and audience, not only duplicate count, and persists success, failure, uncertainty or compensation evidence before reporting completion. Local mechanisms: `reconcile_uncertain_create_task` (`src/core/actuation_outbox.py`), `reconcile_effect` and `reconcile_uncertain_effect` (`src/core/actuation_reconciliation.py`), `mark_reconciled_confirmed`/`mark_reconciled_absent` (`durable_outbox_store.py`). Reconcilers for operations other than `create_task.v1` remain (open: RELO-W5.4).

**Terminal receipts.** Receipt persistence is part of completion, not auxiliary logging; the outbox receipt is authoritative and any ledger projection is best effort. The per-recipient receipt is `PerRecipientReceipt` (`src/core/actuation_reconciliation.py`):

| Required receipt content | Field(s) |
|---|---|
| Intent and approval IDs | `intent_id`, `approval_id` |
| Provider, tenant, project | `provider`, `tenant_id`, `project` |
| Operation and desired-effect hash | `operation`, `desired_effect_hash` |
| Preflight target revision | `preflight_revision` |
| Provider request/correlation IDs | `provider_request_id`, `provider_correlation_id` |
| Remote target/effect ID and resulting revision | `target_identity`, `remote_effect_id`, `resulting_revision` |
| Response hash | `response_hash` |
| Attempts | `attempt_count` (separate reconcile-attempt count: open: RELO-W5.5) |
| Terminal status and timestamps | `terminal_status`, `dispatched_at`, `observed_at` |
| Rollback mechanism | `rollback_mechanism` |
| Compensation mechanism when rollback is impossible | (open: RELO-W5.5) |
| Evidence and policy versions | `evidence_version`, `policy_version` |
| Principal and audience | `execution_principal`, `audience_manifest_hash`, `authorized_audience_recipients`, `recipient`, `observed_value_hash` |

Completion must prove target identity, desired value/content, execution principal, approval binding, precondition freshness, audience manifest and resulting remote state against `AuthorizedEffect`. Zero duplicates does not certify a wrong or unauthorized effect. Universal terminal/failure receipts for every operation remain (open: RELO-W5.5).

**Multi-effect workflows (`WorkflowIntent`).** An intervention with several external effects (ADO update, channel post, per-owner notices, decision record, follow-up) has a parent record that extends the `durable_outbox_store` schema with a parent/child relation; no separate workflow store. (open: RELO-W5.10)

```text
WorkflowIntent
  workflow_intent_id
  causal_occurrence_id        # shared with semantic_effect_key
  canonical_semantic_payload  # provider-independent assertion
  approval_binding            # with revocation/supersession state
  required_child_effects[]    # each an outbox intent + receipt ref
  optional_child_effects[]    # declared optional at claim time
  per_recipient_receipts[]    # a send to N recipients is N effects
  completion_state            # pending | partial | compensating | escalated | complete | failed
  compensation_policy         # compensate | reconcile | escalate, per child effect class
  recovery_cursor             # last child whose outcome is durably known
```

- A workflow is `complete` only when every required child holds a terminal receipt.
- `partial` is a first-class, terminal-eligible state surfaced in the exception inbox with the exact remaining effects and their safe options.
- Approval revoked after claim stops undispatched children and requires reconciliation of dispatched ones.
- Required tests: schema migration with effects outstanding; recovery after a crash between child completions.

**Compensation.** Compensation is explicit per effect class. ADO comment/tag/field writes name an inverse operation (`delete_comment.v1`, `remove_tag.v1`, `restore_field.v1`); create-task, Teams and email are non-compensable and escalate. Requesting compensation records `compensation_required` and the named action (`request_compensation`, `src/core/actuation_reconciliation.py`); it never executes a compensating write. Executing compensating effects requires per-effect-class policy and separate authorization (open: RELO-W5.10). No contract may describe an irreversible send as rolled back.

**Deterministic provider fault harness.** The fault matrix is executable CI, not live-tenant experiments. Provider doubles sit at the existing ADO/Graph/Teams/mail and AI-provider port boundaries, and the production outbox, adapter, reconciliation, cost and receipt code runs against them; a double may emulate provider behavior but must not mock away the outbox or reconciler. The harness must provide (open: RELO-W5.7; `tests/support/actuation_fault_harness.py` covers 11 create-path scenarios):

- a virtual clock, deterministic barriers, worker interleavings, lease expiry (including clock rollback) and process-restart checkpoints;
- success-before-response-loss, delayed read visibility, duplicate/conflicting/truncated matches, definite rejection, throttling, timeout, malformed/schema-drift responses and provider outage;
- record/replay fixtures with secrets and raw sensitive content removed, schema/version hashes and explicit capability assumptions;
- scenarios for the same effect under different intents, distinct occurrences, normalization and deduplication-window edges, concurrent claims, approval revocation during lease or dispatch, stale policy/revision, every retained row state, partial recipient/provider success, missing receipts, compensation, stale workers before and after the local dispatch mark, and old/new binary interoperation;
- assertions over the remote-effect multiset, intent transitions, reservations, receipts, alerts and retry counts, with zero duplicate, wrong-target, wrong-value, wrong-principal or wrong-recipient effects.

Approved live tenants serve only capability/contract canaries and do not carry the reliability denominator. Provider behavior the double cannot represent blocks certification until the harness and capability contract are updated.

The synthetic harness uses a virtual clock, deterministic worker/provider ordering, hash-only effect identities, explicit capability assumptions and stable same-tick occurrence IDs. It drives real dispatch and reconciliation entry points, records and replays deterministically, and emits receipt events only for persisted rows. The event matrix counts intents, requests, effects, duplicates, receipts, reconciliation, retries and effect-safety flags; it does not enable a provider or change actuation.

**Retained rows and cutover.** Before an operation is generalized: inventory all actual callers and retained row shapes; do not route incompatible payloads (for example meeting-action intents lacking retained destination metadata) through the create drain; never rewrite legacy identities, infer missing approvers, requeue uncertain rows or backfill success. Legacy `pending`, `leased`, `dispatched`, `succeeded`, `audited`, terminal and manually resolved rows need an owner-reviewed disposition based on their actual evidence. A rollback stops new admission, preserves intents, receipts and uncertainty, and never restores a replay-capable legacy path. Payloads, identities, audience and provider-correlation data are privacy-classified before retention or diagnostics; credentials, source text and raw provider errors stay out of logs. (open: RELO-W5.1)

---

### 9.18 Retention and capacity

| Record class | Retention rule |
|---|---|
| Source coverage and run telemetry | Existing runtime telemetry policy; at least eight certification cycles |
| Context manifests | Content-addressed; retain every manifest referenced by a released artifact; prune unreferenced manifests by policy |
| Tier and cost records | At least the full certification window plus the rollback window |
| Actuation intents and receipts | Governance/audit requirements; an unresolved intent is never pruned |
| Raw M365 content | Privacy classification and the no-raw-content-in-journal invariant |
| Labeled corpora | Frozen by hash, annotator role IDs, split, guidelines and code/prompt/model version |
| Long-horizon program memory | Full attributable milestone/risk/dependency/decision/action trajectories under governance policy; model context receives only bounded active or retrieved slices |
| Feedback and knowledge candidates | Authorized typed deltas and evidence references; raw sensitive edits follow source retention/excision and never become a permanent learning corpus |
| Backups | Encrypted, access-controlled, versioned by store/schema, retained through the declared RPO/RTO/rollback window |

Capacity model (open: RELO-W6.10): per high-growth class (ADO revisions/comments/links, M365 metadata/content, SharePoint/OneDrive documents and extracted text, snapshots/manifests, event/projection state, long-horizon trajectories, feedback/knowledge, telemetry, outbox/receipts, backups), project GB/program/year from observed bytes per entity/version, write amplification, dedupe/compression, tombstones, index overhead, backup multiplier and retention/excision, at low/expected/high growth for the two-program and maximum declared profiles. Governance ratifies numeric hot/warm/archive/delete horizons, legal/privacy minima and maxima, restore implications and a twelve-month disk/headroom budget.

- Compaction removes rebuildable indexes and unreferenced raw/cache material before attributable facts, released-snapshot references or audit receipts.
- Capacity pressure never deletes an unresolved intent, a record under active legal/privacy hold, or a released-artifact reference.
- A twelve-month disk projection above 70% blocks admission of another program and starts compaction or a storage-architecture decision.

### 9.19 Migration and compatibility

| Store or record | Rules |
|---|---|
| Source coverage | New gather manifests carry coverage fields. Legacy manifests remain readable but project to `coverage_status=unknown_legacy` and cannot certify completeness. `FULL` is never backfilled from historical channel success. |
| Context manifests and AI cache | v1 manifests are read for historical explanation only; enforce mode requires V2. Affected cache schema versions are bumped; a v1 entry is never promoted by metadata-only rewriting — the value is recomputed and revalidated before a V2 released envelope is stored. |
| Tier and cost telemetry | v1 records are preserved as historical telemetry. Records missing eligibility, model, token, cost or context fields are excluded from certified avoidance denominators. A new certification window starts when V2 telemetry is complete. |
| Actuation outbox | Additive columns/tables and an idempotent migration. Completed create-task rows remain terminal and readable; pending/uncertain rows are mapped without changing semantic keys. A dry run reports collisions, invalid states and missing payload fields before any write. Approved-but-undispatched direct-path proposals are revalidated and re-enqueued only by explicit operator command. No migration infers that an unreceipted provider effect succeeded. |
| Risk and dependency identity | A dry-run mapping from legacy to candidate canonical IDs reports collision groups and split/merge recommendations. Legacy IDs are preserved as aliases; supersession records are used and historical issue artifacts and ledger events are never rewritten. Inactive duplicates are archived only after a reversible mapping and an active-reader audit. |
| `ProgramVerdict` | Introduced as an observe-mode projection, compared with current report/cockpit verdicts, and promoted one consumer surface at a time. A second editable health value is never persisted. |
| Source scopes, bindings and snapshots | Existing gather configuration projects to an explicit v1 `SourceScopeContract`; absence remains `unknown_legacy`. Historical artifacts without a snapshot remain explainable but cannot certify reproducibility. Binding migration is dry-run first, preserves authored mappings and sends ambiguous candidates to review. Snapshot creation is additive and content-addressed and never rewrites historical facts. |
| Feedback and program knowledge | Existing edit/learning sidecars are inventoried and classified as governed feedback, incompatible legacy, synthetic or unknown. Unknown or sensitive legacy records are not imported automatically. Authored knowledge stays authoritative; machine-derived candidates cannot overwrite it during migration. |
| Provider capabilities and semantic effect keys | Existing outbox rows retain their keys and terminal state. New semantic-effect keys are computed in dry run and collision-reviewed. Retry for an operation stays disabled until its capability contract is approved. |

### 9.20 Migration acceptance

Every migration must prove: repeated execution is idempotent; interrupted execution resumes safely; old readers remain compatible or fail with a typed upgrade instruction; new readers identify legacy or unknown evidence honestly; multi-program isolation; backup/restore; rollback within the declared window; and no increase in mutation authority as a side effect.

### 9.21 Run evidence release and recovery contracts

**Release checks.** Confirmation and dispatch admit a pinned run only when:

1. The pin and referenced records exist and match checksums/versions (§10.2 fact pin content integrity, coherent local evidence capture).
2. Required sources satisfy the artifact's freshness/skew/coverage policy, or an unexpired permitted waiver applies.
3. The reviewer approved the current material revision — claim value/status, supporting evidence/conflict, entity/target, interpretation, payload and audience. An unaffected approval survives only with a proven unchanged dependency set; otherwise re-review. Layout-only changes keep factual approval only under a proven semantic-equivalence rule; payload approval always binds the final artifact or effect. When unchanged dependencies cannot be proven, invalidation stays within the declared program scope.
4. Authorization and waiver expiry are rechecked.
5. Current hard gates pass; no `Needs Input` or unreleased AI result enters confirmed output.
6. Confirmation performs its revision/fencing check atomically with the local commit (§10.2 confirmation evidence commit fence); dispatch rechecks approval revocation, current authorization and provider preconditions immediately before the effect. An earlier separate preflight is insufficient.

A gather never mutates a pin. An older pin is releasable only within the artifact's ratified age/skew/approval validity and drift policy; a valid historic pin grants no current disclosure permission. Canonical semantic rebuild parity is required; layout bytes are compared only where deterministic rendering is promised. (open: RELO-W2.8, RELO-W4.2, RELO-W5.2 for checks 3, 4 and 6)

**Recovery protocol.** Extends the repository-subset backup in §9.17 to complete program recovery (PRD §9 RVX-FR-04; objectives PRD §16.2):
- Inventory authoritative stores independently and reconcile it with the path/authority registries; declare acknowledged-commit boundaries for approvals, intents, receipts and AI audit, and cross-store transaction or recoverable intent/replay ordering.
- Capture through write drain/fence plus checkpoint: database-consistent online copies (§9.17 per-database capture) and versioned authored files. Sequential copies of live stores are not atomic, and a quiescent copy can capture an already-inconsistent generation, so verify watermarks and recovery invariants, not only hashes. Live DB/WAL sets are never copied as ordinary files.
- Each backup declares required stores, an independent scope check, omissions, excluded rebuildable data and prerequisites; a backup is not complete merely because every listed file verifies. Secrets/tokens are not backup content; agent memory and tool state are auxiliary, never program authority or a substitute for required records.
- Restore verifies integrity and any policy-required authenticity before use (a plain hash is not authenticity), applies the current revocation/excision/hold state before the restored copy becomes queryable, and keeps it isolated otherwise.
- Dispatch stays fenced until replay, authorization and remote-effect reconciliation pass. Restored pending/uncertain effects reconcile remotely first; a stale outbox is never restored and dispatched. A test clone receives a distinct non-dispatching context. Program restore preserves historical shared prerequisites in isolation or reconciles them under an approved rule; it never overwrites a live shared registry or another program.
- Before a replacement host is enabled, the former host must be unable to dispatch (approved fence, credential or host-isolation procedure; local locks on two hosts are insufficient). If exclusion cannot be established, effects stay disabled.
- Before new writes, rollback may restore the previous active configuration and verified state. After new writes, rollback requires a write fence, reconciliation of new events/intents/receipts and an approved forward repair or lossless reverse migration; otherwise halt writes and keep both copies. Published messages and remote work items are never "rolled back" by reverting code.

**Incremental recovery checkpoints (D-12).** `src/core/backup.py::create_recovery_checkpoint` creates a full checkpoint by default; `parent_checkpoints=(full, delta1, ...)` creates the next incremental from an explicitly ordered, validated parent chain. `restore_recovery_checkpoint(destination, checkpoints=(full, delta1, delta2))` restores that chain to an empty replacement root. `scripts/checkpoint_repository.py` exposes repeated `--parent` for creation and `--restore` with repeated `--checkpoint` for restore; `--change-committed-at` accepts a timezone-aware known committed-change timestamp. The command does not dispatch external effects.

The recovery manifest retains the effective watermarks and database records and adds `kind` (`full`/`incremental`), `sequence`, `parent` (checkpoint ID and sequence), `backup_manifest_sha256`, `capture_started_at`, `change_committed_at` and `recovery_point_lag_seconds`. The checkpoint ID is SHA-256 of a canonical JSON pair of raw recovery-manifest and backup-manifest hashes; it is not written inside itself. Legacy recovery manifests without `kind` are full; their backup-manifest bytes are still bound when referenced as a parent. The backup manifest retains the full effective `files` inventory and declared scope; an incremental additionally records sorted `stored_files` (changed/new paths) and `deleted_files` (tombstones). Unchanged paths are not physically copied. SQLite changes are whole-database deltas captured through `Connection.backup()` under the same run mutex and heartbeats; live DB/WAL sets are never copied as files. Only the resulting temporary snapshot may be copied into the destination. Capture/spot-check temporary data lives beside the external destination. Failed incremental publication leaves an absent destination absent or a preexisting empty destination empty and never mutates prior checkpoints.

Restore refuses missing, altered, duplicated or reordered parents, inconsistent deltas and standalone incremental repository restore. It checks parent IDs and sequence, physically stored hashes, effective inventory continuity, and the full recovery manifest/backup manifest binding; then it applies the full checkpoint followed by each delta's tombstones and replacements. Final effective hashes, SQLite integrity/schema and program watermarks must match. The restore result reports effective file/database counts and elapsed restore seconds; creation reports physically stored and effective file counts plus recovery-point lag in seconds (capture completion minus the supplied known committed-change time, not an inferred event). RPO/RTO per failure domain and recurring operational qualification remain separate evidence; this does not claim external or live qualification.

Full and incremental captures hold a read connection per captured SQLite database across the capture and compare `PRAGMA data_version` plus WAL size/hash before and after the copies; changed generations discard and retry up to three attempts, then fail explicitly. Parent chains bind the resolved source identity and stable store mappings, not the observed present/absent state, so a fact store initialized later can enter the next delta. The current recovery format requires a backup-manifest hash; only the documented legacy full recovery manifest (schema `1.0`, no `kind` or newer chain fields) may omit it. Chains require backup schema `1.1` and reject unknown versions. Every effective/stored/deleted path is checked before writing for containment, case collisions, Windows trailing dots/spaces, reserved names, ADS and 8.3 aliases, and reparse points. Capture and restore build and verify a sibling staging folder, then rename it into place; interruptions leave an absent destination absent and a preexisting empty destination empty. A leftover staging folder is not itself a checkpoint. Restored file attributes are reapplied only after validation; staging copies stay writable.

Database enumeration is frozen for observation and capture, then repeated after copying; a changed list or recomputed declared scope retries the attempt. A canonical database initialized after an absent-unassessed scan is therefore captured on retry. SQLite observer queries and online copies use a 30-second lock wait; only consecutive `SQLITE_BUSY`/`SQLITE_LOCKED` time is bounded, progress resets it, and `SQLITE_DONE` always succeeds. Healthy copies, enumeration and hashing have no total deadline. A SQLite failure names the database and fails the CLI without publishing a checkpoint. Program watermarks are captured once and are the exact values checked against the staged snapshot and published, even if live journals change after the generation checks. A preexisting empty destination remains present through capture and is removed only immediately before rename; a rename failure recreates it. Tombstones apply before additions and are checked against the immediate parent, allowing file-to-folder transitions and case-only file renames without weakening inventory validation. Cloud-placeholder reparse tags are allowed on ancestor directories for synced destinations; symlinks, mount points and junctions remain refused.

Known limits: a process crash between removing an empty destination and renaming staging may leave that destination absent; the rename crash window is not atomic. A case-only directory rename with descendants remains unqualified and may be refused.

Physical path validation lists each directory and checks each ancestor once per validation call; it never reuses those observations across calls. Private archive extraction is checked once when its chain is validated; subsequent checks of that unchanged copy reuse its record, while externally supplied folder parents are revalidated.

**Checkpoint ZIP publication (D-12).** `scripts/checkpoint_repository.py --archive --to <checkpoint.zip>` publishes a full or incremental checkpoint as one ZIP64 archive; `--parent` accepts folder or ZIP checkpoints in the same explicit order. `--restore --checkpoint <checkpoint.zip>` restores a full ZIP or ordered ZIP/folder chain to an empty root; `--archive` is optional on restore. Folder publication remains the default and its format is unchanged. The adjacent `<checkpoint.zip>.sha256` sidecar is required: JSON schema `1.0`, `size_bytes` and `sha256` (a `sha256:`-prefixed digest of the entire ZIP). The ZIP stores both existing manifests plus only the physically stored checkpoint files; unchanged incremental paths are not packed. It is built and verified in sibling staging before rename publication, and an interrupted/failed publication removes only final paths published by that run. Existing targets and sidecars are never overwritten or removed. A folder checkpoint and its equivalent ZIP retain the same checkpoint ID; ZIP container bytes are not the parent hash. Staging is beside the destination and contains the expanded checkpoint tree, so `--to` must be in a local non-synced folder; after success, copy only the finished `.zip` and `.sha256` pair to the synced folder.

Archive validation checks sidecar size/hash, ZIP members and their file hashes, and the existing manifest/chain invariants; duplicates, unlisted members, unsafe Windows paths and links are refused before extraction. Data is streamed in bounded chunks (ZIP64, including large members); restoration extracts only verified member paths into temporary staging and never writes to the archive. Office documents are opaque bytes, not provider-rewritten files; an unmodified ZIP preserves `.docx`, `.pptx` and `.pdf` bytes. This is a local integrity check, not provider-side qualification or external dispatch.

(open: RELO-W6.10)



### 9.22 Editorial-newsletter stores and archive

**Authoring and event stores.** `programs/<program>/magazine/` separates mutable authoring (`items/`, `editions/<id>/edition.yaml`, issue `plan.yaml`), immutable render revisions, overwrite-only save-bundle output, append-only packet/reply/approval/read/receipt/metric events and immutable releases. Every path is derived from validated IDs and stays below the program magazine root.

**Packets, replies and Owner approvals.** A packet is keyed by program, edition, issue and item. Its digest binds item revision, owner entity ID, placement, resolved reader-visible strings, links, labels, source references and locators. `replies.jsonl` carries one bounded excerpt per code; the current row is selected by its receipt order and exact packet binding. At `approve --stage save`, the Owner confirms or rejects each current row, and matching `yes` decisions append to `approvals.jsonl`. Exact duplicate append keys are no-ops; a changed item, placement or resolved identity invalidates the packet and its reply admission. `attest` is removed.

**Page receipts.** `PageObservation` is normalized before use. Pin, draft, publish and send receipts are append-only and deduplicate by observation ID. A later observation decides state order; a failed draft cannot advance the expected page version. A successful published release is required before a sent receipt can be accepted. Issue attempts record `method: sharepoint_send_as_email`, `distribution` (To) and `cc` (empty when none); they carry no draft path or digest. Old draft-based records remain loadable; a correction is a new approval, publish and send, and any notice is written by hand. Metrics retain provider publication time and interval completeness.

**Live Site Pages target facts.** The edition's private `sharepoint.list_id` was confirmed in D1. The list has no `TopicHeader` field: the title-area web part carries the title and topic. The save deliberately leaves the separate page topic and banner null or empty and leaves the automatic description to SharePoint. The list has minor versions enabled, no moderation, and no forced checkout. `drafts_visible_to_readers` is `false` because `DraftVersionVisibility` is `1`. These values are provider observations, not a claim that the remaining D1-D6 end-to-end qualification is complete.

**Q-M2 qualification risk.** D1 does not establish an operator console-read or console-write path. DevTools console paste was blocked for the Owner, so Q-M2 remains live qualification risk rather than a successful operator path. Until separate Q-M2 evidence passes, no workflow may claim that the Owner can execute a DevTools console script.

**Feedback.** `src/core/magazine/feedback.py` owns the edition-level `feedback.md` table. The fixed header is `Date | From | Request | Disposition | Notes`; dates parse as ISO dates, source and request are nonempty, disposition is one of the four enum values, and a `Declined` record requires a nonempty note. Readers refuse malformed headers, row widths, escapes, dates and dispositions. `append_feedback()` deduplicates an exact `FeedbackRecord`, preserves existing order and writes with temp-file fsync plus `os.replace`; a malformed existing table is never repaired or overwritten.

**Bundle.** `DraftVisibilityApproval` binds the page pin, expected version and render digest to the exact affirmative `A draft on this page is visible only to its editors.` `issue_save_bundle()` refuses a mismatched or missing approval. The issued JavaScript checks origin, page identity, version, checkout and the banner file's four GUIDs; it refuses before checkout or any write if the page does not already use `PageLayoutType: Article`, never sets it, and verifies `Article` after the save. Copy a previous `Article` page when creating a new one. The issued script reads back and never retries an ambiguous save. Vertex does not execute the bundle.

**Draft field preservation.** The save POST sends exactly `Title`, `CanvasContent1` and `LayoutWebpartsContent`, where layout is the two-character string `[]`. The pre-write layout-unchanged-since-pin check stays; the expected saved layout is `[]`, and page banner/topic are null or empty. The renderer emits the trailing settings control with `isDefaultDescription: true`, `isDefaultThumbnail: true` and `isEmailReady: false`; `Description` is omitted from save-match hashes but remains observed and compared between verified draft, check and publish. Canvas equivalence tolerates only key-order normalization and five provider rewrites: literal apostrophe for `&#39;`, dropping malformed `style="` on `strong`, encoding `@` as `%40` in the Teams chat link query, same-host absolute links becoming server-relative, and lowercasing banner `customMetadata.imageSource` keys while preserving property-ID camel case. The renderer emits the rewritten form where possible.

**Release archive.** `src/core/magazine/archive.py` is the only writer below the magazine archive. `confirm_release()` binds render digest, page pin, matched draft observation/page version, audience and publisher approval. Exact whole-binding retries reuse the existing revision; every other binding creates a new `arev_N`. Each complete revision contains `canvas.json`, `payload.json`, `preview.html`, `expected.json`, `inputs/` and `manifest.json`. Archived inputs include the exact `edition.yaml`, `plan.yaml`, item YAML, resolved `registry.json` and replay-safe `people_directory.yaml`. Reads verify every manifest hash; replay reproduces all four rendered artifacts byte-for-byte. `withdraw_release()` atomically replaces retained content with a sole `tombstone.json`; it is valid archive state, not corruption, and cannot be replayed, re-confirmed or sent.


## §10 Configuration System

### 10.1 Constants (`src/core/config_loader.py`)

```python
REPO_ROOT = Path(__file__).resolve().parents[2]
REPORTS_ROOT = REPO_ROOT / "reports"
EDITIONS_ROOT = REPO_ROOT / "editions"  # legacy fallback; primary path is programs/<id>/editions/
SCHEMAS_ROOT = REPORTS_ROOT / "schemas"
CORE_SCHEMAS_ROOT = REPO_ROOT / "src" / "core" / "schemas"
PROGRAMS_ROOT  # imported from src.core.workspace_paths
```

`workspace_paths.PROGRAMS_ROOT` is captured once at module import. It resolves
from `VERTEX_PROGRAMS_ROOT` when configured; the compatibility default is
`REPO_ROOT / "programs"`.

### 10.2 Edition Resolution (`src/core/edition_resolver.py`)

**Shared program-root authority (RELO-W0.17):** `src/core/workspace_paths.py` captures the existing `VERTEX_PROGRAMS_ROOT` once when first imported. Configuration, edition/runtime paths, journal, knowledge, ledger, fact-store, lease and command default owners import that same `Path`, retaining their existing exported constants and explicit-root parameters. Unset retains `REPO_ROOT / "programs"` solely as legacy compatibility; blank/control/relative or drive-relative configured values raise `ConfigError`, never cwd fallback. Absolute roots are accepted lexically without existence checks, directory creation or DB opening. Changing the environment after capture does not switch later-imported modules to another workspace; short-lived CLI processes select their root on startup. This does not approve a repository-backed new production home, physical link containment, per-invocation multi-workspace operation, DB override mapping or private-state migration. Those remain separately gated workspace work. Policy/schema/template asset roots remain installation-relative.

**Repository-backed program homes (owner decision 2026-11-29):** Operating programs may use the unset default root: `REPO_ROOT / "programs" / <program>` for authored config, journal, ledger, runtime, publications and per-program archive; `REPO_ROOT / "vertex-db" / <program>` for the fact DB; `REPO_ROOT / "knowledge"` for shared knowledge; `REPO_ROOT / "reports" / <edition>` for report sidecars. All are gitignored (`programs/*` except `programs/_templates/`, `vertex-db/`, `knowledge/*` except tracked `*.example.yaml`, `reports/*/*`, `*.sqlite3*`). `validate_new_programs_root` is unchanged: explicit external roots must still be outside every Git checkout, and onboarding a new program into the checkout remains gated. `resolve_report_workspace_roots` treats an explicit `programs_root` equal to the unconfigured default (`REPO_ROOT / "programs"`) as the default rather than an external workspace, so report, confirm, brief and context run on the repository-backed homes; a configured `VERTEX_PROGRAMS_ROOT` or any other explicit root is still validated as external.

**Canonical fact database root (2026-11-29):** Fact-store callers derive `db_root` only through their module's `_resolve_fact_db_root(programs_root)` (`program_fact_store`, `action_tracker`, `claim_tracker`, `decision_register`, `dependency_graph`, `milestone_engine`, `risk_register_engine`, `workstream_documents`) or omit it. With `VERTEX_DB_PATH` configured every resolver returns `None` for every root, so all fact writers and RealityStore use the configured database. For the default root it returns `None`, so `get_program_reality_db_path` resolves `programs_root.parent / "vertex-db" / <program> / "vertex.sqlite3"`; configured `VERTEX_DB_PATH` takes precedence. Passing `programs_root.parent` directly resolved a second `programs_root.parent / <program> / "vertex.sqlite3"` database; `tests/contracts/test_workspace_root_authority.py` forbids a bare `.parent` `db_root` argument and requires every module's resolver to open the same database as RealityStore for the default root and for any root under configured `VERTEX_DB_PATH`. Gather's default AI action extractor builds its runner context under the stage's selected programs root. Known limitation: for explicit non-default roots the resolver still returns `programs_root.parent`, which differs from the `programs_root.parent / "vertex-db"` root used by gather and RealityStore; external roots must not be used for these programs until that is reconciled.

**External report/confirm runtime mapping (RELO-W0.17w):** For these two flows, the captured explicit programs-root selection derives conventional sibling `reports` and `archive` runtime roots from its parent and reuses safe-root admission before startup/store access. Explicit external roots must remain outside installation assets and Git checkouts; independent mismatched roots still fail coherence checks. Unset legacy behavior, import-time capture and installation-relative schemas/templates/policies remain unchanged. Global report/archive constants and other command defaults are not switched by this slice. External report/confirm never fall back to installation archives or migrate existing state; other command routes require successor qualification.

**Custom report command roots:** `hints`, `deck-companion`, `review-proposals` and `apply-proposals` share a command-only selection helper. An explicit reports or archive root selects its sibling programs root when no programs root is supplied; explicit roots take precedence over the captured default, and split roots are refused. Other callers retain shared resolver precedence. Legacy editions fallback is confined to the selected workspace's sibling `editions` directory; proposal backup, apply and undo validate only the requested edition and program, refuse escaping links before state access, and refuse linked directories or junctions in copy trees without following links. Unset legacy paths remain unchanged.

**External review runtime mapping (RELO-W0.17x):** Full/section review adopts the same resolver at preflight and direct generation/context/export boundaries. External selected history, review status, narratives and artifacts use conventional sibling runtime roots without cwd/installation fallback. Explicit report-root program inference, independent mismatch rejection, installation assets and unset legacy behavior remain. Invalid roots fail before state access; existing scoped set/clear and explicitly requested card-posting semantics are unchanged. This does not qualify remaining command routes or authorize migration or external effects.

**External freshness/prep runtime mapping (RELO-W0.17y):** Freshness and prep reuse that resolver at preflight and direct generation. Omitted installation defaults derive selected conventional runtime siblings; deliberate nondefault roots and explicit report-root program inference remain supported, with independent mismatches rejected before startup/state access. Import-time selection, installation assets and nested unset-legacy calls remain compatible. Selected history/status/output and local notification preview stay in the admitted home without decoy/archive mutation; notification and satellite restrictions are unchanged. No global root-default change, migration or new external-effect authority is introduced.

**Decision-brief workspace mapping (RELO-W0.17 follow-through):** Production generation, pending-brief loading and the blind-comparison pilot reuse the same admitted workspace. An explicit programs root is honored through bundle/proposal/signal reads, AI advice and review HTML; comparison advice, judgment records and summary reads use that same home. Conventional report/archive siblings, reports-only compatibility and captured defaults remain supported. Public callers resolve their original selection independently so nested unset-legacy calls do not become explicitly configured installation roots. CLI preflight rejects invalid roots before shared startup hooks; direct entry points reject them before state/provider/output access. Installation assets, AI-disabled behavior, blind judgment and production/pilot separation remain unchanged. This closes these callers only, not all-command isolation, AI migration, workspace relocation or operating qualification.

**Brief escalation handoff (RELO-W0.17z):** The escalation intervention resolves admitted reports context from its selected programs home and supplies it to both planner and apply, preserving nested unset-legacy behavior and standalone planner defaults. Successful approve dry-run returns the real preview before resolution, brief/EML, ask-touch or audit writes. Existing ordinary local approval remains supported; handoff root admission does not claim startup-wide containment or new send authority.

**Selected context extraction (RELO-W0.17j):** `context extract` resolves omitted or explicit programs/reports roots once through the existing report-workspace resolver before edition, extraction or proposal-staging access. Explicit external selection uses conventional sibling reports; conflicting or unsafe roots fail with the existing typed CLI admission error, never installation override fallback. The route skips unrelated startup maintenance/catchup. Captured environment selection, coherent explicit roots, unset legacy behavior and existing extraction/proposal-review semantics remain unchanged. No shared extractor/store contract, arbitrary mapping, migration or external-effect authority is added.

**New-creation admission (RELO-W0.17a, bounded partial):** Actual onboarding/setup creation resolves the captured canonical root instead of selecting a production home from installation reports, cwd or setup artifact output. Admission checks declared and resolved ancestry against installation assets and Git checkouts, accessible directory storage, bare program/edition identifiers, child containment and report/archive mapping before creation reads/writes. Explicit artifact destinations must also be safe external absolute paths. Setup/onboard skip unrelated CLI startup effects; write-free setup dry-run does not call AI suggestions or ADO discovery. Existing explicit update/migrate and legacy template/flat readers remain compatible. The existing report mapper still requires conventional sibling layout because remaining production callers omit selected artifact context or infer `programs`; unsupported arbitrary-root mappings fail before generation. This safety containment does not complete arbitrary-root reporting, approve a private destination, move existing state or qualify recovery.

**Automatic onboarding validation (RELO-W0.70):** The existing direct report call explicitly requests `dry_run=True`, matching its documented validation intent. Selected roots, output artifacts, returned gate results and expected-failure messages remain unchanged. Dry-run is distinct from offline acquisition and write-free initialization; the existing acquisition default and browser behavior are not changed.

**Ordinary onboarding continuation (RELO-W0.17o):** Update resolves the existing shared workspace context once before edition/state reads or prompts. An explicitly selected external programs home retains its conventional sibling reports context; conflicting overrides fail instead of selecting installation editions. Coherent explicit report-root and unset legacy update behavior remain supported. Generated schema-1 risk registers with `risks: []` round-trip as successful empty; missing/null/non-list collections, invalid schemas/items and duplicate IDs remain errors. No new layout, migration, empty-source completeness or M1a qualification is implied.

**Selected-root authored artifacts (RELO-W0.17b):** Narrative, override and review-status APIs accept an optional keyword-only `programs_root`. Explicit selection resolves the edition exclusively inside an accessible absolute root; missing, ambiguous, malformed, escaping or inaccessible selection raises `ConfigError` before mutation, without sibling/flat fallback. Nested narrative seeding/manifests/sentinels, placeholder dependencies, history, reset/archive operations and pending overrides preserve that selection. Omitted/`None` calls retain their previous inferred-root/flat behavior; omitted override seeding also retains its existing judgment-overlay default. The editorial evaluation command forwards its selected root to override loading. This foundation does not wire every report/confirmation/review caller or relax report admission.

**Selected-root archive foundation (RELO-W0.17q):** Shared strict artifact admission lives in `edition_resolver.resolve_artifact_edition`; the existing overrides-store private name remains an imported compatibility alias, avoiding a snapshot/overrides import cycle. Snapshot staging/write and archive hardlock, previous/history/dimension/streak, integrity, transaction, skipped-issue and metadata operations accept optional keyword-only `programs_root` and retain it through nested operations. Explicit selection fails before locks/mutation rather than selecting flat/sibling decoys; transaction rollback restores only the selected archive. Omitted/`None` selection preserves explicit legacy archive-root behavior, including the skipped-loader archive override. This storage foundation does not adopt every production caller, relax report admission, migrate state or qualify recovery.

**Staged report artifact context (RELO-W0.17c):** Program-backed resolution forwards selected context through reseed cleanup and override seeding; compute through override load/save; narrative through sentinel checks, seeding/sync, load/merge, history and seeding manifests; render through review-state reconciliation and path selection. Flat legacy editions retain omitted/`None` artifact context. The shared report review helper forwards optional selected context through existing/new-state saves. Legacy fallback assembly, lookback and other command consumers still require separate adoption; the report admission guard remains unchanged.

**Prose carry-forward:** The edition setting `carry_forward_prose` must be a YAML boolean and defaults to `false`. When false, override seeding still carries scorecard risk, chapter owner overrides, focused inclusions, removed sections and dimensions, persona overrides and governance other than the LT commitment. It clears dimension notes, summaries, ETAs and reasons, footnotes, edition intro, forwarding context, chapter subtitles, decisions and the LT commitment with its date. Existing current text is preserved. Prior narratives are not seeded, and published-baseline import does not sync them into a target issue. Still-active prior decisions, the prior LT commitment, cleared ETAs and current narrative/override text identical to the prior issue go to stderr and `check_before_publishing.txt` in the issue output folder; confirm preview also prints the list, which is never rendered. Without carry-forward, an empty workstream narrative shows `Narrative gap: no current text.`, except that Medium uses its missing-narrative warning and Low or Done uses the item-count line. An edition that sets `true` keeps the prior seeding behaviour and shows no gap text.

An inactive authored narrative file keeps its text in either mode; inactive scaffold-only files still receive the removed marker and already marked files keep their existing rule. Both AI prompt consumers use the typed context's `carry_forward_prose` to gate rolling summaries, without suppressing live evidence. The draft pins the rendered risk-register summary, truth, disputed, stale-evidence and unconfirmed-source flags and any render warning. Confirmation overlays only that presentation, including after a render fallback; old drafts without the summary field retain their previous page, and malformed pinned types also retain it with an operator warning shown through successful confirmation. Unknown truth levels are absent. The confirmed page's wording check scans the same original line as the draft; only HTML escapes that line and warning, while Markdown and plain email retain raw text with line breaks flattened to spaces. It does not re-read risks or alter the verdict, ratings or gates.
**Lookback/shared report context (RELO-W0.17d):** Actual lookback and output stages retain program-backed selected roots through authored artifacts, downstream lookback consumers and fact-snapshot pins. Compute forwards its selected root directly to the shared scorecard wrapper. That wrapper and the runtime-root helper accept optional keyword-only roots while preserving omitted/`None` behavior, including edition-less scorecard calls. Existing dormant fallback assembly uses the same selected artifact/snapshot context without being reactivated. Forecast-reader inference and other command adoption remain separate; none of these helper changes relaxes report admission.

**Edit context containment (RELO-W0.17f):** `run_edit()` applies existing report workspace validation before draft/archive access. Program-backed targets receive the selected root; flat legacy targets retain omitted artifact context. The target helper accepts optional selected context, rejecting explicit selection failures before directory creation. Built-in report reruns receive the invocation root; injected four-argument rerun callbacks retain their interface. Confirmed/read-only policy is unchanged, and arbitrary-root report admission remains blocked.

**Forecast context (RELO-W0.17g):** The actual compute callback and existing assembly forecast wrapper forward program-backed selected roots to trajectory/calibration loading. Explicit helper selection validates the edition before bundle/history reads without sibling fallback. Omitted/`None` roots retain existing inference and non-v2/unresolved/empty-result behavior. Dormant assembly uses the same helper without reactivation; other command consumers still require separate adoption.

**Review-full context (RELO-W0.17h):** After workspace admission, review preparation resolves its existing program context before status, override, narrative and scorecard reads. Program-backed artifacts and reviewer forecasts receive selected roots; flat editions and omitted helper callers retain compatibility. Explicit status-helper selection validates before archive/status reads. Prep and review-section callers require separate adoption; report admission remains unchanged.

**Review-section context (RELO-W0.17i):** Actual show/set/clear/export retain optional program-backed artifact selection through existing review context, status/save, seeding-manifest and review-full export helpers. Optional manifest display does not swallow explicit root-admission failures. Human/JSON/CSV show output obtains its source from `get_review_status_path`, not a fabricated flat report path. Omitted/`None`/flat compatibility, export `output_root` meaning and existing closed workspace admission remain; this does not establish startup-wide containment or arbitrary-root reporting.

**Confirmation artifact context (RELO-W0.17e):** Normal and standalone confirmation retain program-backed selection through authored override/review/narrative reads, scorecard/history construction, placeholder/stale-decision validation, gate-failure recording, claim preparation/recording, archive source callbacks, edit-pattern recording and next-issue resets. Existing injected callbacks and omitted/flat callers remain compatible. Explicit claim, stale-decision and edit-pattern helper roots admit through the shared artifact resolver before config/evidence reads without legacy fallback; invalid explicit claim configuration is not silently treated as an empty result. Existing report/confirmation admission and single confirmed-snapshot write path remain unchanged.

**Next-issue override preservation:** After archive promotion, confirmation creates a missing program-backed next-issue override file exclusively. An existing file is left byte-for-byte unchanged without validation, including malformed content; the result and human warning identify that preservation. Review and narratives are still prepared (narrative files are blank unless the edition sets `carry_forward_prose`), and the legacy flat active override file retains its reset behavior. A directory at the target is refused; baseline hardlocks and other write errors remain in force. Exclusive creation protects against replacement at that creation boundary, not concurrent editing, atomic visibility or post-promotion rollback. A later report may reseed a seed-like override document from the prior issue; carried risk overrides have their existing effective precedence and do not by themselves establish current review.

**Confirmation archive transaction context (RELO-W0.17s):** The actual program-backed transaction forwards its selected root to archive-lock resolution, both injected snapshot/confirmed writers and the prior-index read. Invalid selected context stops before lock construction, revalidation, checkpoint creation or writers; the context callback receives the selected prior entry rather than a sibling/flat decoy. Existing staging hardlocks and promotion-failure rollback apply to the selected archive. Flat `resolved_v2=None` transactions retain omitted callback keyword shapes and legacy archive overrides. This does not add atomicity across later callbacks, adopt remaining history/semantic-index callers or relax report admission.

**Confirmation semantic-index context (RELO-W0.17u):** The same transaction forwards program-backed selection to semantic refresh and dirty-state callbacks. Existing update/rebuild/path/state/document helpers retain it through confirmed narratives, incident collection, SQLite and state metadata; explicit invalid selection fails before index/state effects rather than reading sibling or flat decoys. Omitted/`None` selection preserves legacy inference and archive overrides. Disabled indexing and flat transactions retain existing callback behavior. Refresh failure retains the existing warning and selected dirty-state handling; this does not add post-archive rollback, adopt other search/maintenance callers or relax report admission.

**Confirmation calibration context:** After archive promotion, an enabled calibration pilot uses the resolved archive root and selected program root. Calibration-prior reads and writes accept an optional keyword-only program root; explicit invalid selection fails before a flat or sibling fallback, while omitted/`None` calls retain legacy inference. Disabled pilots and dry runs do not write calibration priors. Calibration errors retain the existing post-confirm warning and do not roll back the archive; this does not qualify concurrent workspace changes or recovery.

**Remaining report history and streak context (RELO-W0.17v):** Resolution retains selected context through archive-index and previous-confirmed reads; render retains it through vitality history and the shared healthy-streak callback. The existing streak wrapper and actual confirmation artifact caller forward optional selection to archive streak calculation. Flat and omitted/`None` callers retain their downstream keyword behavior; explicit selection does not read or modify sibling/flat decoys. Existing workspace admission and module-size ceilings remain unchanged; this does not by itself qualify arbitrary-root command admission.

**Interactive override context (RELO-W0.17k):** The installed override handler passes the captured program root; direct invocation accepts optional selection and preserves omitted/`None` sibling inference. Existing workspace validation precedes bundle/state access and prompts. Program-backed authored overrides, draft/trusted baseline, pending proposals, backup/save and proposal status updates retain the invocation root. Flat artifact calls retain omitted context; explicit proposal-helper roots validate before edition/proposal reads without fallback. Published-issue hardlock and author prompt policies remain unchanged. This does not establish startup-wide containment or arbitrary-root admission.

**Pending override callers (RELO-W0.17n):** Deprecated report `--write-overrides` and standalone `apply-overrides` forward program-backed selected context to the existing pending-artifact helper; flat calls retain omitted/`None` behavior. The standalone handler repeats existing report admission before edition/output lookup. Pending/no-pending behavior and deprecation messages remain unchanged; startup-wide standalone admission requires separate routing adoption.

**Review/pending startup admission (RELO-W0.17m/p):** Installed review-sections runs its command-local preflight before telemetry, maintenance and catchup for all four nested commands. It uses that module's inherited captured roots without reassignment. Standalone apply-overrides reuses report/draft's existing root callback preflight rather than adding a helper. Invalid configuration is stderr/exit 2; unexpected defects propagate. Existing nested signatures, pending behavior, coherent startup policy and closed workspace mapping are unchanged.

**Authoring startup admission (RELO-W0.17l):** Installed `edit` and `override` now run their command-local workspace preflights before telemetry registration, scheduled maintenance and session catchup. Their handlers repeat admission for direct calls; existing direct implementation guards remain. Preflights use each command's captured roots, not another command's patched/inferred constants. Invalid workspace configuration emits stderr/exit 2, while unexpected defects propagate. Coherent startup behavior and unrelated offline routes are unchanged; this does not adopt other commands or relax workspace mapping.

**Report workspace containment (RELO-W0.18):** `validate_report_workspace()` requires absolute program/report/archive roots and checks that the legacy report/archive sibling mappings both select the declared program root. The root CLI callback runs the shared report preflight for both `report` and `draft` before telemetry registration, scheduled DB maintenance or catchup. The report handler repeats it for direct callers before configuration, archive checks, logging or enrichment; a conflict reports `ConfigError` on stderr with exit code 2, including `--stdout` mode. It forwards the validated program root explicitly to configuration and generation. `ResolutionStage` independently validates before any store access, preserving `StageContext.programs_root` or selecting the shared default rather than overwriting it from the report directory. Direct report/proposal APIs inherit that guard. Coherent existing layouts preserve issue numbering, trusted/archive baselines and reseeding; incompatible artifact roots and external program-root/default-artifact combinations are blocked until explicit store mappings are wired, not silently remapped. This is a lexical compatibility guard, not physical link containment, full workspace qualification or a new production-home choice. Both draft-history readers normalize omitted/`None` roots to the shared default; W0.19 governs their read-error behavior below.

**Confirm workspace containment (RELO-W0.24):** The installed root callback separately runs confirm's preflight before telemetry, maintenance and catchup. The confirm handler repeats it before banner/archive access; `confirm_issue()` and standalone artifact construction apply the same lexical guard before configuration/evidence reads. Both APIs preserve explicit program roots or select the captured shared default, never derive a replacement from report paths. CLI context failures emit stderr/exit 2; dry-run/force do not waive invalid context. Coherent existing layouts remain supported; explicit report/archive roots must be accompanied by a matching explicit or captured program root. This does not approve a production home, introduce a new store map or qualify physical containment/confirmation.

**Freshness/triage workspace containment (RELO-W0.36/W0.37):** Both installed CLI routes preflight their own module program/report/archive defaults before telemetry registration, maintenance or catchup; direct handlers repeat preflight before generation. Context errors use stderr/exit 2, while unexpected defects propagate. Generation APIs validate absolute, coherent roots before metadata, configuration, stores, providers or writes. Omitted/`None` report roots preserve shared program authority. Existing explicit scoped report/archive APIs retain reports-sibling program selection; freshness's explicit program override must match that declared workspace. No new triage parameter, setting or inferred production destination is introduced.

Freshness reuses the selected program root for configuration, trusted baselines, breaker, notification state and fact summaries. Selected archive context reaches fact/history readers instead of a test-only global binding. Triage passes selected archive context to each reality load, including milestone/assumption helpers. `ProgramReality.load()` forwards its existing archive argument to the actual fact loader as well as narrative history; it cannot silently drop the caller's selected history context. Existing optional-history, stale/notification and format policies remain unchanged. These are lexical workspace/consumer guards, not physical-containment or whole-fleet qualification.

**Nudge program selection (RELO-W0.39):** `get_nudge_paths()` applies the existing bare-identifier predicate before constructing canonical state, audit, lock or draft paths. Direct full-hygiene generation resolves these paths before loading program context. All nudge command modes translate invalid selectors to stderr/exit 2 before mode dispatch, without exposing raw selector contents; valid identifiers and program-scoped roots remain unchanged. This does not impose the report/archive sibling layout on nudge, preflight unrelated root CLI startup hooks, approve sends or qualify physical path containment.

**Prep workspace/history containment (RELO-W0.38):** Installed and direct prep routes apply the same workspace preflight before startup effects or generation. Generation preserves explicit program roots; omitted report roots use shared program authority, while explicit coherent legacy report/archive roots retain sibling selection. Selected archive context reaches direct facts, cross-program dependencies and guarded review evidence. The shared assembly/report-AI signal readers accept an optional archive override and forward it to `ProgramReality.load()`; omitted overrides preserve legacy injected-call signatures. Prep, diff, review-full and report assembly forward their already selected archives. This is bounded context propagation, not full qualification of those other commands or a new production store map.

**Review-full/diff workspace containment (RELO-W0.41/W0.42):** Both installed routes preflight their own captured program/report/archive defaults before telemetry, maintenance or catchup, and repeat validation for direct handlers/APIs before access. Review-full generation/preparation and offline/publish diff generation preserve explicit program authority; omitted report roots use shared defaults, while explicit coherent legacy report roots retain sibling selection. Selected roots reach configuration, facts, guarded evidence and history. Conflicts emit stderr/exit 2 without generation; unexpected defects propagate. Lexical containment and synthetic HTML/forecast parity do not qualify physical containment or production review/publication.

**ADO relation quarantine (RELO-W2.1):** Relation parsing and linked-item discovery share the versioned known-type classification; unknown types retain raw identity and structured diagnostics without suffix-based dependency guesses or traversal. Hydration preserves usable items and relation evidence while forwarding quarantine errors to channel degradation. WIQL graph expansion emits an explicitly degraded graph signal even for unknown-only results, preserves proven WIQL membership and valid linked IDs, and forwards diagnostics into gather's existing error sink. Displayed relation errors use the existing 25-entry cap with total counts and a truncation flag; the full error stream remains available to the existing deduplicating sink. Typed discovery/hydration/extraction forwarding preserves retryability and explicit operator guidance, with legacy defaults for untyped errors. Synthetic inventory/fixture tests do not certify provider metadata completeness or live pilot promotion.

**Discovery outcome degradation (RELO-W3.1a):** The shared UIL runtime retains discovery errors, aggregate partial completeness and incomplete/error scope status in its existing channel outcome, including when later hydration supplies usable items without errors. Both loader callback routes preserve that outcome into the committed manifest. Hydration-error precedence, successful-empty discovery, query sidecars and required-scope/FULL-pointer policy remain unchanged. This corrects contradictory healthy outcome metadata; it does not establish exact source coverage or introduce a publication gate.

**Sprint-capacity failure visibility (RELO-W2.4e):** A caught capacity-query failure retains independently usable sprint signals but adds one safe `sprints/capacity` optional integration error, degrades the `sprints` channel outcome and marks the `ado/sprint` ingestion run failed. The error and warning omit provider text and team/iteration identities; the existing optional-error exit and retry guidance apply. Successful empty and zero-capacity results remain non-degraded, and required ADO scope policy is unchanged. Individual sprint metadata still uses null capacity for both failed and empty responses; watch retains only its warning, not a structured capacity-failure result. This does not establish source completeness.

**RELO-W4.4 planning and W4.9/W4.10 bounded lifecycle:** `src/core/sprint_plan.py` plans only from attributable backlog story points, explicit dependency DAG edges, ADO capacity and completed-sprint point observations. `build_ado_sprint_plan()` is wired into `ado_signal_builder_stage`, persists a typed `sprint_plan` signal metadata block and never substitutes item throughput for missing history. It rejects cycles and prevents selected points from exceeding point capacity. Domain-owned risk, dependency, decision, action, claim and intervention stores emit typed lifecycle facts; they validate the retained object before event write and expose bitemporal `as_of` reads. `ProgramReality.long_horizon_outcomes()` selects a bounded set of relevant accepted terminal facts for `ContextCompileRequest`, and `knowledge_context()` retains the separate recorded/world-time knowledge contract. No generic cross-domain transition policy is inferred.
**Sprint plan semantics:** `plan_sprint()` is a deterministic greedy fill in backlog order, made dependency-aware by topological ordering, measured in story points. Point capacity is the median of attributable completed points over the latest three completed sprints (`_point_capacity`), an estimate; no history yields no capacity and every item is deferred with `no_completed_sprint_story_points`, and with history, zero available hours yields zero capacity. Items without positive, attributed story points are excluded and listed in `SprintPlanArtifact.omitted_work_item_ids`. Deferrals carry a reason (`zero_capacity`, `external_prerequisite`, `prerequisite_not_selected`, `over_point_capacity`). The plan makes no optimality or overcommit-probability claim; a rendered overcommit probability must read "Unknown". (open: RELO-W4.4)

**Communication policy (RELO-W4.7):** Edition `communication_budget` accepts `max_asks` (`max_material_asks` compatibility alias) and `cooldown_days`. `communication_budget.py` creates normalized recipient/material-ask manifests and supplies pure findings plus a fail-before-send assertion. Notify, report preview email, freshness notification attestation and nudge `--mark-sent` enforce the default maximum of five and the relevant per-audience cooldown; dry-run and draft generation retain observe findings without sending or publishing.

**Sprint snapshot fallback privacy (RELO-W2.4j):** When the filtered snapshot query fails with `QueryError`, the existing item-scoped fallback emits a fixed warning without the program ID or provider exception text. Query selection, item filtering, call counts, signals and propagation of fallback or unexpected exceptions are unchanged. Other provider diagnostics and historical records remain outside this correction.

**Direct IcM fallback privacy (RELO-W2.4k):** Caught direct-IcM authentication and query failures emit fixed warnings that distinguish the failure class without including the program ID, provider exception text or traceback. Agency/Kusto fallback selection, signals and propagation of fallback or unexpected exceptions are unchanged. Other IcM diagnostics and historical records remain outside this correction.

**IcM payload and no-signal warnings (RELO-W2.4l):** Unexpected direct payloads and missing or unexpected Agency payloads emit fixed fallback warnings without program IDs or payload content. When no signals are returned and Kusto is absent or disabled, the existing gather/watch warning reports that observed condition without claiming a source is unavailable. Warning conditions, source selection, fallback results and exception propagation remain unchanged; this does not establish source availability or repair historical records.

**IcM query recognition (2026-11-30):** Gather, watch and the Kusto doctor share one predicate, `icm_signal_stage.is_icm_query`: a configured Kusto query is an IcM query when its database name, or the first label of its cluster host, starts with `icm` (case-insensitive). No service endpoint is embedded in the product; programs declare their actual IcM cluster and database in private configuration.

**IcM gather exception diagnostics (RELO-W2.4m):** Expected failures caught by the optional IcM gather wrapper use a fixed message and, for recognized failures, only the existing taxonomy's fixed matched-pattern wording in new results, state, manifests, diagnostic signals, ingestion records, logs and CLI output. This preserves the existing observability category, retry classification and next command without copying provider text. Credential-expiry banners retain renewal guidance without provider-supplied connector or authentication fields. Existing source/stage, integration retryability, degradation, exit and fallback behavior remain unchanged; unexpected exceptions still propagate. The diagnostic is classified before deduplication: different provider errors with the same taxonomy match and timestamp may share an ID, while later timestamps remain distinct. Other provider diagnostics and historical records are unchanged by this wrapper.

**UIL IcM provider-caught diagnostics (RELO-W2.4n):** Discovery and hydration exceptions already caught inside the IcM providers use fixed messages and only the taxonomy's fixed matched-pattern wording instead of exception text. Discovery scope errors and newly persisted registry deltas inherit the safe message; gather state, manifests, ingestion records, CLI and observability retain existing failure semantics. The shared formatter preserves the outer IcM wrapper's diagnostic wording and recognized failure classifications. Scope status and completeness, integration source/stage/retryability, per-incident references, usable signals, provider calls and existing exception propagation remain unchanged. Other runtime-caught errors, other sources and historical records are not corrected by this change.

**UIL IcM runtime-caught diagnostics (RELO-W2.4o):** IcM discovery and hydration exceptions caught by the shared runtime use fixed stage-specific messages and only the existing taxonomy's fixed matched-pattern wording, rather than exception text. Runtime messages remain distinct from provider-caught diagnostics so a preceding provider error is not deduplicated against a later runtime failure. Failure classification, integration source/stage/retryability, discovery continuation, hydration failure, degradation, calls, exit and unexpected-exception propagation remain unchanged. Other channels, provider-returned errors and historical records are unchanged.

**UIL ADO provider-caught diagnostics (RELO-W2.4p):** ADO discovery query, work-item batch and detail, relation and pull-request exceptions caught by the existing providers use fixed context and only the taxonomy's fixed matched-pattern wording, not provider exception text. Classification uses the original complete diagnostic, including any existing reference, so taxonomy priority is retained. Existing scope status and membership, error source/stage/retryability, work-item and repository references, successful independent work, calls, degradation, exit and exception propagation remain unchanged. Discovery failures remain scope errors rather than new integration errors; observability still classifies the first recorded error, which may be a generic failed-reference error. Other runtime/provider diagnostics and historical records remain unchanged.

**UIL ADO runtime-caught diagnostics (RELO-W2.4q):** ADO discovery and hydration exceptions caught by the shared runtime use fixed stage-specific messages and only the taxonomy's fixed matched-pattern wording, rather than exception text. Runtime and provider messages remain distinct. Failure classification, integration source/stage/retryability, discovery continuation, hydration failure, degradation, calls, exit and unexpected-exception propagation remain unchanged. IcM, other channels, provider-returned errors and historical records are unchanged by this runtime correction.

**Kusto gather exception diagnostics (RELO-W2.4r):** Expected failures caught by the outer Kusto gather handler use a fixed message and only the taxonomy's fixed matched-pattern wording instead of provider text. Credential-expiry banners retain renewal guidance without provider-supplied connector or authentication fields. Failure-taxonomy classification, integration source/stage/retryability, calls, degradation, exit and unexpected-exception propagation remain unchanged. The system diagnostic is classified from the sanitized message before deduplication, so provider wording no longer controls its signal class or seeds extracted actions or decisions. Failures with the same taxonomy match and timestamp can share an ID, while later timestamps remain distinct. A sanitized failure can be appended alongside an older raw diagnostic at the same timestamp; historical records are not rewritten. Provider-returned and shared-runtime diagnostics and other sources are unchanged.

**UIL Kusto runtime-caught diagnostics (RELO-W2.4s):** Kusto discovery and hydration exceptions caught by the shared runtime use fixed stage-specific messages and only the existing taxonomy's fixed matched-pattern wording, rather than exception text. Failure classification, source/stage/retryability, discovery continuation, hydration failure, calls, degradation, single-failure exit and unexpected-exception propagation remain unchanged. When a caller reuses an error sink across runtime invocations, the existing deduplicator can coalesce same-stage failures that sanitize to the same message; the normal gather route invokes the Kusto channel once. Provider-returned errors, other channels and historical records are unchanged.

**Kusto pre-flight warning privacy (RELO-W2.4t):** The probe warning names the failed cluster/database but omits caught provider exception text and says real queries will be attempted. Failed-target results, warning counts, log suppression and unexpected-exception propagation remain unchanged. Gather's separate target-specific probe diagnostic and its doctor parser are retained; gather records that diagnostic only when a real query on the target also fails, adding the failure category and exception type names. Other diagnostics and historical records are not changed.

**Caught Kusto doctor diagnostics (RELO-W2.4u):** An auth-doctor probe exception already caught as `AuthError` or `QueryError` uses a fixed failure message and the taxonomy's fixed matched-pattern wording rather than exception text. The doctor and existing operator gate retain failure status, query iteration, early exit and target metadata. Successful injected/default probes, failed-target-set results and unexpected-exception propagation remain unchanged. Other doctor and provider-returned diagnostics are not changed.

**Kusto query-doctor diagnostic privacy (RELO-W2.4v):** The lightweight query probe replaces caught `AuthError` and `QueryError` text with a fixed message and the taxonomy's fixed matched-pattern wording. Classification uses the original query-ID-plus-error diagnostic. Query IDs, failure counts, authentication/query early exits, target metadata, successful and disabled probes, status/exit and unexpected-exception propagation remain unchanged. Configured query IDs and targets remain visible; other diagnostics, provider-returned hydration errors and historical records are not changed.

**ADO doctor diagnostic privacy (RELO-W2.4w):** The default ADO probe replaces caught authentication, query and query-timeout exception text with a fixed failure message, access guidance and the taxonomy's fixed matched-pattern wording. Classification uses the original full diagnostic. Failed reachability, token-check status, default and auth-doctor status/exit, successful probe details and unexpected-exception propagation remain unchanged. Successful details and caller-injected probe results may still contain configured identifiers or caller-supplied text; other diagnostics and historical records are not changed.

**Metric-binding probe diagnostic privacy (RELO-W2.4x):** Doctor and admin validation wrap the selected default or injected probe, replacing its `QueryError` and `ValueError` text with fixed guidance and the taxonomy's fixed matched pattern from the original error. WIQL guidance includes current iteration settings; the probe's formerly detailed missing-iteration error becomes general guidance. Field and schema errors generated by the validator remain detailed, and the direct validator API is unchanged. Binding IDs, status/exit, failure counts, probe calls, successful validation, unvalidated-state updates and other exception handling remain unchanged. `ConfigError`, uncaught authentication errors, other diagnostics and historical records are outside this correction.

**Metric-binding authentication traceback privacy (RELO-W2.4y):** At the same selected-probe boundary, escaping authentication failures retain fixed matched taxonomy patterns and sign-in/access guidance without the original exception message or cause/context. They still propagate as `AuthError` or `CredentialExpired`, leaving the failed binding unchanged; expiry `auth_method` and `connector` are preserved verbatim. Exception identity and raw traceback are not preserved, and custom authentication subclasses are normalized to those two types. Direct validator calls, other exception paths, retained metadata and unrelated traceback frames remain outside this correction; this is not a general traceback-privacy guarantee.

**Metric-binding configuration diagnostic privacy (RELO-W2.4z):** The selected-probe wrapper also replaces `ConfigError` text with the same fixed source-specific guidance and matched taxonomy pattern. This includes program YAML errors raised during WIQL probe setup. Configuration-error subclasses normalize to `ConfigError`; subsequent W2.11 removes the original chain. Validator-generated field/schema errors, direct validator calls, errors outside the selected probe, failure behavior and binding state updates remain unchanged.

**Metric-binding secondary traceback privacy (RELO-W2.11):** Sanitized selected-probe `ConfigError`, `QueryError`, `QueryTimeoutError` and `ValueError` exceptions omit their original cause and context, including from an already-active exception handler. Thus a subsequent failed-binding persistence error cannot expose the original probe diagnostic through that chain. Sanitized types, messages and classification, storage-error propagation, binding updates and the direct validator API remain unchanged. Doctor edition resolution occurs before this wrapper; W2.12 separately handles malformed YAML there. Other traceback frames, rich locals and unrelated errors may still contain private information.

**Metric-binding doctor early YAML privacy (RELO-W2.12):** During the CLI edition-path preflight and metric-binding doctor's edition resolution, a `ConfigError` directly caused by a YAML parser error is replaced with fixed syntax/value guidance and no original cause or context. The failure type, exit, binding state and probe behavior remain unchanged; the original parser traceback, path and excerpt are no longer available through these boundaries. Direct resolver calls, unrelated doctor paths, non-parser configuration errors, read/encoding failures and unrelated traceback frames remain unchanged. Operator gates can reach the shared binding resolver; W2.15 separately covers selected earlier stages.

**Metric-binding doctor KPI-query YAML privacy (RELO-W2.13):** At the metric-binding doctor's KPI-query load, a `ConfigError` directly caused by a YAML parser error receives the same fixed guidance without the original cause or context. Unrelated doctor paths, direct loader calls, non-parser configuration errors, read/encoding failures and later rollout errors remain unchanged. Operator gates can reach this shared binding check; W2.15 separately covers selected earlier stages. Other traceback frames and rich locals can still contain private information.

**Metric-binding doctor registry YAML privacy (RELO-W2.14):** At the metric-binding doctor's metric-registry load, raw `yaml.YAMLError` parser exceptions become fixed registry syntax guidance without their original cause or context. The YAML-error family and failure behavior remain, but concrete parser subclasses and exception identity normalize to `yaml.YAMLError`. Direct registry loaders, injected definitions, non-parser configuration and read/encoding failures, later rollout errors, and unrelated doctor paths remain unchanged. Operator gates can inherit this boundary only if its earlier stages reach the shared binding check.

**Operator-gates early YAML privacy (RELO-W2.15):** At the operator-gates CLI edition-path preflight and the composition's initial edition resolution and auth/channel stages, a `ConfigError` directly caused by a YAML parser error receives fixed operator-gates syntax guidance without the original cause or context. The `ConfigError` family and failure behavior remain, while exception identity and concrete subclasses normalize to a new base `ConfigError`. Prior stage effects may already have occurred. Direct resolvers, standalone auth/channel and unrelated doctor paths, non-parser errors, banner and later metric/checkpoint stages remain unchanged; other traceback frames and rich locals can still contain private information.

**Analytics-ingestion failure visibility (RELO-W2.4f):** An existing `analytics` channel error marks the combined `ado/analytics` ingestion run failed, with a static diagnostic rather than copying the provider error into that store. Independent analytics/WIQL signal counts, direct `ado/analytics` error matching, successful-empty outcomes and other source mappings remain unchanged. This does not repair history or establish source completeness.

**Analytics diagnostic privacy (RELO-W2.4g):** Expected failures caught by the optional analytics gather wrapper use a static message and retry guidance in new gather results, state, manifests, diagnostic signals and CLI output. Snapshot-query warnings omit provider text, parsed field names and program identifiers while retaining retry counts; VS403522 retry decisions still inspect the exception in memory. Different provider errors at the same source and timestamp can now share a signal ID. Direct loader exceptions, other source errors, direct `ado/analytics` mappings and historical records remain unchanged.

**Analytics diagnostic replay identity (RELO-W2.4h):** The analytics diagnostic uses the existing classifier before deduplication, so its stored ID and fingerprint include the same classification. Equivalent diagnostics at the same timestamp are suppressed against new or already-classified older records, while different timestamps remain distinct and each gather still reports its failure. Existing IDs and records are not rewritten; deduplication of other signal sources is unchanged and unqualified by this correction.

**Structured-source visibility (RELO-W2.4a):** Configured ADO/Kusto is not complete evidence. `RealityCompletenessVector` uses the existing latest hash-verified committed gather manifest from the selected program root. Missing, unreadable, malformed, foreign-program or invalid source-channel evidence is visibly unknown; recorded execution, including zero results, is at most partial because latest historical evidence is not bound to the current assessment or proof of complete scope. Unknown/partial visibility leaves enumeration `None`; source configuration and query `FULL` do not create a completeness percentage. Health JSON and human output retain these reasons; no new completeness policy or snapshot binding is implied.

**Shared downgrade-only completeness (RELO-W2.4/W2.5; OD-5):** `EffectiveCompleteness` preserves the legacy base vector and adds a second `value` plus bounded reasons. A complete committed manifest leaves a known base unchanged; missing, unreadable, failed, partial, truncated, degraded or quarantined evidence can only make the effective value unavailable, never raise it. `vertex doctor --rev-health` and fresh cockpit findings consume this one projection and its reason list. Doctor JSON retains both values and reasons. Cockpit renders a `source.completeness.downgraded` warning when evidence is known but incomplete and a `source.completeness.unavailable` warning when the projection itself cannot be evaluated; neither failure is silent or presented as an empty/healthy source state. The existing manifest's `FULL` field retains its compatibility meaning and is not redefined. This additive surface does not establish unknown population, cross-store snapshot coherence or source qualification.

**Completeness consumer closure (RELO-W2.4/W2.5, 2026-12-23):** The shared projection also consumes exact-target, source-permission, checkpoint and quarantine status, including unknown status and checkpoint reseed. Missing/configured-only evidence, an uncommitted/one-page population, an expired authorization, or a successful shell with no qualified target cannot report `FULL`. A query without a positive page count, a `FULL` completeness state, or an uncapped, nonfailed capture has an unknown ADO population: preserve the base, emit `population_unknown:ado:<scope>`, suppress the effective percentage, and show `unknown` with the source name. A complete, uncapped, positively paged and independently matched empty query remains known empty; missing evidence is never zero. Report HTML/Teams, issue snapshots, review, status, doctor and cockpit use the same projection and bounded reasons; the publish-gate command surfaces the issue's advisory warning without adding or weakening a gate. Draft and issue snapshots add optional source-completeness metadata, preserve it on confirmation and leave legacy snapshots readable without migration or rewriting. A missing recorded projection is unknown, never an empty or healthy source. This is local semantic convergence, not proof of live provider coverage.

Reader surfaces use at most one plain sentence, with source names and no diagnostic codes. They distinguish a source that could not be read from one whose total is unknown, combine affected sources, and say nothing when all configured sources are fine or a source is optional, waived or manual. WorkIQ is named "email and meetings" in reader sentences. Optionality comes from program source configuration, not literal channel names; an old draft without recorded completeness is silent. Unmapped source IDs use "another source" for readers and retain the original ID only in diagnostic output. Unknown population suppresses fetched-item totals and percentages, including ADO vitality, owner vitality in review and archive breakdowns; only the items read are counted. The editorial ban-list applies to the notice like all rendered text. Doctor, status detail and JSON retain bounded diagnostic codes; cockpit uses the shared formatter. Direct gather outcomes with unevaluated fields do not become warnings merely because a successful path never evaluates them; an ADO query with positive, complete, uncapped evidence is not unknown merely because no separate channel outcome was evaluated. A weak independent oracle and a successful channel's default unproven scope are diagnostic only; a real cap, page cut, failure, permission denial, quarantine or independent export mismatch still warns. An export mismatch makes the ADO population unknown. Checkpoint reasons are diagnostic only when the source's reads are proven complete; otherwise they still warn.

**Doctor channel denominator availability (RELO-W2.5a):** The existing active-channel expected-minimum ratio is unavailable when no channels are active, not measured 100 percent. Reuse the shared channel-health snapshot for summary and delta: unavailable completeness and comparisons serialize as null with advisory warning text; preserve any known comparison side and the recorded gather time. Apply percentage thresholds only to known ratios and retain independently observed query/source regressions. Nonzero-denominator 0/50/100 values, active-only calculation, no-state/empty-telemetry diagnostics and role-gate behavior remain unchanged. This diagnostic ratio does not prove complete source scope or change FULL/partial/WorkIQ policy; cockpit acquisition/probing is not added.

**Kusto access probe results (RELO-W2.5b):** The default auth doctor treats a nonempty failed-target set from the existing Kusto probe as a failed access check. The existing target-label summary identifies up to two failed targets and counts any others; existing metadata still lists all probed targets, not a complete failed-target list. The diagnostic gives generic access guidance without provider exception text. Doctor status/exit and the existing Kusto operator gate consume that failure. Successful probes, query validation, target metadata and unexpected-exception propagation remain unchanged; caught injected-probe exception details follow W2.4u. This does not establish source completeness or live qualification.

**Doctor skip parity (RELO-W0.57):** Flip parity passes both the selected archive and program root to skipped-issue enumeration, so the legacy side uses the same edition inventory as the selected program facts. Historical issue anchoring and comparison rules are unchanged. Synthetic flip-status/parity qualification authors temporary program/edition configuration rather than copying checkout program homes.

**New WorkIQ observation integrity (RELO-W0.40):** Newly parsed observations require a nonblank native `id`, `messageId`, `emailId`, `eventId` or `transcriptId`, plus timezone-qualified source time; conversation/meeting grouping IDs and retrieval clocks are not substitutes. Calendar `startDateTime`, or `start.dateTime` with a provider-supplied `start.timeZone` that resolves, is supported; an unrecognised zone is not guessed, and a local time that is ambiguous or nonexistent at a clock change is rejected. For calendar search results the event ID (`eventId`, else a non-URL `id`) identifies the occurrence and the series ID stays separate. A prose-only reply is not a record; gather quarantines it as no usable record. On the unstructured gather path, UTC conversion overflow and `datetime` values without an effective offset are invalid source times; the host timezone is not substituted. Valid signals retain native parent identity, distinguish derived fragment IDs, and separately label `source_event_time`, `retrieved_at` and source-reported temporal confidence. Invalid observations do not enter routing or ordinary evidence: at most three reason-combination diagnostics per query use existing system signals, with counts, unknown source time, no entity/workstream attribution and `Confidence.NONE`. Existing non-retryable integration errors provide operator guidance without copying source bodies or senders.

**Raw message-alias fallback:** When a truthy higher-priority message field is non-string or blank, gather tries later supported aliases in order and newly admits only non-HTTP(S)-URL candidates passing the existing native-identity checks, preserving the selected raw value. A grouping URL is not a message ID, and other URLs are not qualified as message IDs. Existing first-choice behavior is unchanged; structured previews can still be mislabeled as native messages, so provisional attribution remains an open gap rather than a qualified contract.

**Native parent attribution (RELO-W3.3c):** Gather provenance and the grouped evidence-extraction adapter consume the existing nonempty `native_message_id` as source identity, retaining the adapter's source namespace and legacy message/raw-reference/signal-ID fallbacks when native metadata is absent. Fragment-specific message IDs, raw references, signal IDs, source descriptions and backing approval IDs remain distinct. Grouped extraction preserves both fragments under their native parent; identical extraction remains deduplicated and changed content remains a new revision. This does not change acquisition ID precedence, source-time admission, meeting-action identity or retained evidence. Separate per-fragment evidence rows sharing only a parent canonical ID would collapse in the latest-by-source view and are not introduced or qualified by this change.

Gather signals retain explicit transcript, occurrence and series IDs separately. Base identity-key order and workstream routing remain unchanged; configured series IDs may admit a previously refused meeting but never reroute an admitted one. Missing native identity remains quarantined. Gather's original access predicate stays unchanged; typed REV requires connector and WorkIQ access, while deprecated NL REV retains its explicit CLI fallback. Live transcript semantics remain unqualified.

Committed prefetch snapshots preserve these new diagnostics and restore their error visibility on consumption; malformed quarantine diagnostics warn and follow existing corrupt-snapshot recovery. A usable committed snapshot whose manifest records `completeness=degraded` and whose payload replays no WorkIQ diagnostic adds one retryable `IntegrationError` (source `workiq`, stage `prefetch`, fixed message "WorkIQ cached snapshot is degraded; acquisition may be incomplete.") through `append_integration_error_once`, or logs the same warning without a sink; the cached signals are still returned and no live retry is made, so a failed acquisition is never reported as clean empty evidence. This does not requalify legacy cached or historical observations, implement provisional review, prove coverage or change WorkIQ's accepted degraded status. The shared enum parser excludes its default-member metadata from value matching so `none`/`unknown` deserialize to the actual members; invalid-input default behavior is retained.

**Staged archive propagation (RELO-W0.43):** ComputeStage passes selected archive context into shared signal readers. RenderStage passes it through health assessment and legacy risk fallback to the actual reality/fact readers. Optional health and legacy-risk reader overrides preserve omitted-keyword and injected-reality behavior. Synthetic consumers must not bind a default archive to hide missing propagation. Existing risk/fallback rules and workspace mappings are unchanged.

**Failed risk authority and remaining stage readers (RELO-W0.44/W0.47):** Health-summary loading/access errors propagate through the existing typed-error boundary instead of being converted into an empty risk register. A valid empty register, explicit known risks and injected assessments retain their existing semantics. Legacy action/risk/milestone/dependency readers, audited milestone rollback and the initial deck reality load receive the selected archive. Optional reader overrides preserve omitted-keyword compatibility; authority and rollback rules are unchanged.

**Absent ADO risk fallback (RELO-W2.6a):** The shared enrichment helper's final fallback returns existing `RiskLevel.UNKNOWN` for absent/blank normalized risk, rather than inventing LOW. Gather/report/freshness parsers and child/history consumers share this correction. Earlier recognized, terminal, blocked/tag and textual-state branches, unsupported nonblank fallback, and dimension-level QG-8/FR-23/vitality behavior remain unchanged. A single UNKNOWN item does not necessarily make the effective dimension UNKNOWN; this does not complete risk-precedence convergence.

**Hydrated authored ADO risk (RELO-W2.6b):** The hydration converter reuses shared normalization for recognized `On Track`, `At Risk` and `Off Track` labels after its existing terminal/state and tag precedence. Missing, blank or unsupported authored values retain the hydration path's UNKNOWN fallback; shared unsupported-value behavior is not imported. No risk-register probability/impact, write-back field mapping, score or authority rule changes. This closes discarded explicit labels, not complete risk-policy convergence.

**Shared ADO risk policy (RELO-W2.6):** The completed convergence supersedes the
precedence/unsupported-value compatibility limits of W2.6a/b above.
`ado_enrichment.infer_ado_risk_level` is the single normalization policy for
hydration, report/gather/freshness, children and analytics history. Terminal
Closed/Done/Resolved/Completed/Removed states produce DONE. Recognized authored
On Track/At Risk/Off Track maps to LOW/MEDIUM/HIGH before active-item heuristics.
Otherwise blocked state or blocked/blocker/high-risk tags yield HIGH;
risk/at-risk tags yield MEDIUM; Off Track/At Risk states retain HIGH/MEDIUM.
Absent/blank/unsupported assessment without such evidence yields UNKNOWN.
Hydration's competing helper is retired; the legacy freshness helper delegates
without duplicating policy. Risk-register scoring, strategic proposals, override
precedence, dimension aggregation and QG-8 are unchanged. Identical item inputs
produce identical levels; this does not authenticate authored assessment or
erase independent blocker evidence.

**Editorial workspace propagation (RELO-W0.48):** Narrative placeholder injection loads metric definitions from the knowledge directory adjacent to its selected reports root, not a captured checkout registry. Phase-1b gates accept selected reports context; staged validation, legacy/lookback assembly, confirm and triage forward it into QG-23 executive-summary checks. Omitted phase-1b reports derive from the selected program root; direct QG-23 calls retain their historical default. QG-24 resolves its database with the selected program root through `get_program_reality_db_path()`, preserving configured database overrides. Existing gate outcomes and database initialization behavior are unchanged; these changes do not certify read-only operation.

**Synthetic qualification (RELO-W0.45/W0.46/W0.48):** Report-AI and pipeline-stage fixtures use authored temporary configuration without private copies, default-store bindings or reduced assertions. The guarded runner counts denied reads, mutations, database and network attempts and fails the process even when source catches a denial. A pytest pass count alone therefore does not qualify context isolation. This bounded accidental-access guard is not a physical sandbox or whole-repository qualification.

**Doctor workspace defaults (RELO-W0.64):** An explicit program, report or archive root anchors omitted edition/report/archive siblings using the existing workspace layout, in that selection order. Preserve all explicit roots and the existing defaults when none of these workspace roots is selected. Installed CLI banner, ranked/REV modes and dispatch use those selected roots, retaining deliberate nondefault module overrides rather than forcing unrelated global defaults. This neither adds cross-root validation nor changes database defaults or establishes physical containment.

**Optional doctor edition (RELO-W0.65):** Banner lookup skips only an absent (`None`) edition. Normal-mode selected-workspace discovery remains; fleet-wide platform readiness without an edition does not select an unrelated single-edition banner. An explicitly blank/invalid selector still reaches strict validation and must not become discovery. This does not certify fleet acquisition or suppress its errors.

**Fleet fact history (RELO-W0.66):** Cross-program dependencies, active issue projections and risk-register summaries pass the selected workspace archive root into existing fact acquisition. Canonical per-program archives remain resolved through the existing edition resolver. This adds no root setting, database policy or store relocation.

**Fleet assessment coverage:** Preserve identified blank/missing risk rows as
Unknown in current/prior confirmed-issue aggregation. Rank Blocked > High >
Medium > Unknown > Low > Done. `FleetProgramSummary.trend` includes `unknown`:
use it for missing comparisons, no current dimensions/onboarding or any
Unknown in either selected issue, even when the aggregate retains known
severity. Reuse `trend_detail` to disclose current/prior gap counts or no
current dimensions through human/JSON/CSV/Markdown/HTML. Complete known
comparisons remain; no persisted schema, history rewrite, inferred absent
dimensions, FleetReality/cockpit migration or source-freshness change.

**Metric-binding doctor definitions (RELO-W0.68):** Omitted definitions load through the existing registry from selected workspace `knowledge/metrics`. Supplied mappings, including empty mappings, remain authoritative. Binding validation/revalidation and database authority are unchanged.

**Doctor database authority (RELO-W0.69):** Shared database dispatch reuses metric commands' existing runtime resolver: an explicit database root wins, configured `VERTEX_DB_PATH` is resolved by the backend, and only then does the unchanged workspace `vertex-db` fallback apply. Other catalog/fact acquisitions retain their existing authority; this does not certify single-store capture.

**Storage/lineage context (RELO-W0.67):** Storage doctor preserves configured directory/file database overrides and reads permitted counts read-only. Stray ambient home-store warnings remain, but uninspected row counts are explicitly unknown. `compute_lineage_coverage()` accepts an optional archive override; omitted history follows selected programs-root siblings, and storage doctor forwards its selected archive. Existing cockpit callers inherit selected history without a new cockpit API. No stores are migrated or repaired.

**Storage-doctor SQLite connection lifecycle:** The fact row-count and SQLite integrity readers retain their read-only opens and transaction contexts while closing connections on success, early return and database errors. A missing row-count database is not opened or initialized. Existing diagnostic statuses and failure handling are unchanged.

**Doctor privacy context (RELO-W0.62):** An omitted shared-profile scan root follows the existing selected-program layout. Explicit scan roots remain authoritative even when absent; do not fall back to ambient shared profiles. Doctor's existing selected program argument flows through the same scanner, preserving unselected default behavior.

**Continuity band binding (RELO-W0.60):** Staged render state retains the ordered block IDs derived from its continuity render model; validation and confirm pass these identities to the existing continuity gates. Legacy lookback assembly explicitly has no continuity bands. Never infer expected IDs from rendered HTML or assume historical primary/secondary names. Existing zero/single-band behavior, multi-band ordering checks and tool-attribution enforcement remain unchanged.

**Confirm transaction fact context (RELO-W0.61):** Post-archive fact capture passes the transaction's selected program and archive roots into `load_program_facts()`, including skip-history projection. Preserve existing transaction, drift-gate and shadow-write behavior; selecting a temporary workspace must not scan checkout history.

**Explicit weekly-summary context (RELO-W0.63):** Confirm forwards the selected program root to the existing card helper. Prefer the configured hosted URL for an existing selected output; retain the archived-file fallback when that output is absent. Synthetic sender success/failure does not authorize an actual send.

**Fact database binding (RELO-W2.8b):** Acquisition, report pinning, confirm drift and post-archive fact persistence use the existing fact-root resolver. Explicit `db_root` remains authoritative; configured `VERTEX_DB_PATH` precedes implicit workspace roots and accepts a directory or SQLite file. Unconfigured fact-root fallback and production source-store defaults remain unchanged. Pins follow the current source database instead of a parallel empty database. Old generated pins in a different store require a new report and review; do not migrate/copy pins or source data. This does not establish cross-store snapshot atomicity.

**REV fact database binding (RELO-W2.9e):** REV family-divergence and cross-source conflict readers use the same fact-root resolver, including configured directory/file authority and existing unconfigured workspace and production defaults. Conflict facts are written to the selected store; other stores are not migrated. Startup workspace routing and existing best-effort divergence and conflict failure handling are unchanged.

**Fact pin content integrity (RELO-W2.8c):** New existing-store pins use membership version 2 and retain `content_sha256`. Hash complete typed revision records ordered by revision ID, with sorted JSON keys and UTC datetime serialization. When membership is unchanged, changed content or an absent/malformed digest raises the existing typed `ConfigError` at the drift boundary; no successful empty gate result. If only retained member rows are missing, recovery may use the newest strictly earlier v2 pin only when program, revision count, content digest, transaction clock and valid clock are identical and that predecessor reconstructs exactly. The loaded snapshot discloses `recovered_from_snapshot_id`; QG-SG-20 includes it in a passing gate message. Missing/different content, damaged predecessor state or an unknown pin blocks and is never rebound to “latest.” Ordinary additions/removals/replacements retain their drift results. Legacy watermark/v1 pins remain compatible and are not retroactively content-protected. Schema upgrades preserve existing pins; caller metadata is unchanged. This detects accidental content changes, not authenticated tampering, immutable replay or cross-store consistency.

**Ordinary report fact baseline (RELO-W2.8d):** Resolution captures the existing-store fact pin after resolving ordinary report program/edition/issue identity and before acquisition stages. `StageContext` carries the pin; output verifies scope and current drift before replacing output artifacts, then records the same pin identity. A resolved ordinary report missing its pin fails rather than re-pinning newer facts after render. Configured database authority remains unchanged; lookback retains its existing path. Failed runs may leave unreferenced pins, and earlier narrative/seeding effects are not rolled back. This detects observed fact changes conservatively; domain reads are not frozen, source/config stores are not atomically captured, and a later change still requires the original confirm drift check.

**Pinned gather acceptance (RELO-W2.4b):** The existing exact-run validator requires embedded program/run identity to match the selected pin, `COMMITTED` state and the supported schema before its existing hash, partial-scope and newer-FULL checks. The canonical writer schema is the string `gather-run.v1`; missing schema is unreadable evidence, not an implicit supported version. Wrong scalar types and missing identity/state fields cannot qualify a pin. Parsing type/attribute errors, hash-input type/value errors and excessive nesting during parsing or hashing use the existing blocked diagnostics; other unexpected exceptions still propagate. Invalid pinned evidence yields explicit blocked failures, never a latest-run substitute. Existing absent-pin legacy behavior and optional-hash compatibility remain. This establishes selected-run admission, not current-run source completeness or coherent multi-store capture.

**Persisted fact scope (RELO-W2.8f):** Both early and locked confirmation gates receive the selected edition/issue. Existing persisted scope metadata must match in value and type; another edition/issue and boolean/float substitutes for integer issue numbers cannot qualify merely because facts have not changed. Missing scope keys in legacy pins remain unscoped, without invented historical metadata. Standalone gate callers may retain the old program-only check. No draft authentication, revision sealing or atomic writer fencing is established.

**Bound-metric row cardinality (RELO-W3.5b):** The existing cardinality helper accepts optional metric identity, preserving its old call contract. A bound metric's multiple rows without explicit row-selection semantics cannot yield an arbitrary first-row value, signal, SLO/KPI result or successful numeric-history update. Forward metric identity through hydration, direct signal/KPI builders, numeric extraction and query-state recording. Preserve explicit `scalar_required` errors first, empty `zero_ok`, valid single-row/zero/named-column values and unbound diagnostic tables. `aggregation: last` alone does not define row order or selection. Unsupported interpretation uses existing nonretryable hydration/query errors and preserves previous success/history; no new schema, inferred aggregation or result store.

**Bound scalar validity (RELO-W3.5c):** The shared result-admission helper retains cardinality error priority and requires nonempty bound results to have their declared numeric result column. Missing/null, boolean, nonnumeric and nonfinite values fail through existing hydration/query errors; no first-column inference or raw-value error payload is added. Invalid values cannot emit bound metric signals, advance successful query state/history or become successful numeric observations. Empty `zero_ok` retains its explicit data-gap behavior; unbound diagnostic tables remain supported. The existing numeric coercion is shared from core while preserving the old projection import API and supported comma/percent formatting, finite numeric strings and zero. This does not infer metric units, sample sufficiency or completeness.

**Failed current-query observation admission (RELO-W3.5d):** KPI projection checks explicit `last_cycle_succeeded: false` or nonempty `last_error` before constructing or persisting an observation, even when a finite signal is supplied. Record failed ingestion with a generic current-query failure and zero new metrics; preserve retained observations. Explicit failure also takes precedence in ingestion classification. Existing absent-state success and partial non-query errors remain supported; absence of failure is not evidence of complete current-run coverage.

**Failed current-query history admission (RELO-W3.5e):** The shared query-state recorder contributes no numeric value to successful `value_last_4` history after explicit or interpreted query error. Retain previous successful history and success timestamp without raising a new frozen-value warning from failed rows. Diagnostic row counts and timestamp extraction retain their existing meaning; numeric rows accompanying an error are not successful observations.

**Finite SLO target admission (RELO-W3.5f):** Authored metric definitions and KPI/golden queries reject nonfinite SLO targets through `ConfigError`. Query loaders retain finite numeric strings and absent targets; the metric registry retains its existing numeric-type restriction. Injected typed-query targets fail nonretryably during hydration before SLO interpretation/results/history, preserving existing cardinality/schema error priority and previous successful history. No threshold range, unit, measurement or empty-result policy is inferred.

**Query-state semantic preservation (RELO-W3.5g):** Overlaying persisted execution state on authored KPI or golden queries preserves `unit`, `slo_target` and `comparison`, including finite zero targets. Execution success/failure metadata does not erase the authored SLO contract; the real hydration/extractor path retains units and the corresponding breach verdict. Absent/unmatched state, missing SLO and existing validation-time behavior remain compatible. This repairs overlay loss, not full metric-definition/binding or measurement qualification.

**Numeric-history contract binding (RELO-W3.5m):** Existing query-state metadata records a deterministic SHA-256 identity over the exact authored `(unit, engine, cluster, database, kql, wiql, result_column, metric_id)` tuple. Matching identity retains the four-value roll and frozen diagnostics. A valid numeric success after a known mismatch begins one-value history with `history_break_reason=contract_changed`; first adoption of unversioned history uses `legacy_unverified` instead of assigning unknown old values a new identity. Failed/empty cycles retain prior successful values, identity, break metadata and success time without certifying a revised contract. Loader overlay uses persisted validation/success timestamps only for matching identity, preserving authored validation and current failure visibility. These inspectable state diagnostics neither convert units nor establish query semantic equivalence, a new approval policy or rendered chart trend. Historical observations/publications are not rewritten.

**Query program applicability (RELO-W3.5j):** The common KPI/golden merge admits only queries with no program restriction or an explicit selected-program membership, before duplicate detection and execution-state overlay. Explicitly other-program KPI queries cannot execute or contribute selected-program signals/history. Applicable duplicate IDs still fail; inapplicable entries do not collide with selected queries. Authored parsing and metric semantics remain unchanged.

**Projected metric measurement windows (RELO-W3.5k):** KPI observation construction rejects a resolved measurement start after its end through `QueryError` before persistence. Projection records the explicit per-query error as partial ingestion, preserves existing observations and continues independent valid queries. Equal/ordered windows, existing offset/alias resolution and missing/unparseable-time fallback remain unchanged. This check does not repair upstream signals or establish complete timestamp validity, query-history semantics or metric interpretation.

**Explicit SLO comparison admission (RELO-W3.5h):** Nonempty bound query results with an authored target and explicitly unsupported comparison fail through existing nonretryable hydration errors before result construction. They cannot emit authoritative metric signals or advance successful query history. Cardinality, scalar-schema and finite-target errors retain priority; the five supported operators retain boundary behavior. Missing target/comparison, empty `zero_ok` and unbound diagnostics keep existing semantics; no comparator aliases or additional unit/missing-comparator policy is inferred.

**Direct KPI admission parity (RELO-W3.5l):** The existing shared result validator also admits target/comparison semantics for direct KPI signals, numeric extraction and query-history recording, not hydration alone. All six production callers supply the existing authored target/comparison. Unsupported explicit comparisons and invalid finite targets refuse before successful history or signal construction; the actual gather projection records failed ingestion with zero metrics and preserves prior observations while independent valid queries continue. Cardinality, scalar-schema, finite-target and comparison error priority remains unchanged, as do the existing five operators, absent-input, empty `zero_ok` and unbound diagnostic exemptions. No comparator aliases or timestamp/unit policy is introduced.

**Boolean SLO target admission (RELO-W3.5i):** The shared KPI/golden authored target parser rejects booleans through `ConfigError` before numeric conversion; hydration also rejects injected boolean targets through its existing nonretryable finite-target error. Booleans cannot become thresholds 1/0, emit authoritative metric signals or advance successful history. Existing cardinality/scalar error priority, valid numeric zero, finite numeric strings and absent-target behavior remain unchanged; no threshold-range or unit policy is added.

**Latest committed gather selection (RELO-W2.4c):** The existing report-lineage selector verifies the selected committed manifest's embedded program/directory-run identity, supported schema, status and hash. Corrupt committed manifest evidence fails explicitly rather than selecting an older run. Ordinary RUNNING/FAILED/QUARANTINED scan entries remain excluded; malformed/stale-pointer-only recovery and valid timestamp ordering remain. Missing lineage remains optional under the existing legacy contract. This is producer admission, not complete enumeration or source-health authority.

**Committed gather consumer errors (RELO-W2.4c):** Report translates invalid committed evidence to safe `ConfigError`; gather releases its already-acquired lease before the same failure, without calling acquisition or creating a new run manifest. The completeness doctor reports `error`; leakage withholds its measured denominator and returns explicitly unavailable/invalid evidence. Existing reality visibility retains its explicit unknown path. No raw selector detail is added to user-facing diagnostics.

**Archive prewrite evidence (RELO-W2.8e):** Confirm supplies a mandatory validation callback to the existing archive transaction. After acquiring its archive lock, re-evaluate the original draft fact pin and selected pinned gather evidence before checkpoint or archive writes. Observed late drift, malformed evidence or stale lineage fail explicitly even with `--force`; legacy absent pins retain existing behavior. Lock acquisition failure cannot create a checkpoint. Early gates and dry-run behavior remain unchanged. This is a repeated admission check, not atomic fencing of independent fact/source writers, a coherent cross-store snapshot or rollback.

**Original effective configuration (RELO-W2.8i):** The same single manifest read captures its original strict `sha256:` configuration hash. Missing or malformed hashes require draft regeneration; do not synthesize historical metadata. Compare canonical effective configuration before rendering or claim extraction and freshly reload/compare it after acquiring the archive lock, before checkpoint or writes. Neither force nor stale-approval acknowledgement bypasses drift. Intended post-draft narrative and risk edits and semantically equivalent configuration remain supported. Archive readers are unchanged. This checks only existing `bundle.config` coverage, not every authored contract, audience policy or editor revision, and does not fence concurrent independent writers.

**Draft program-context binding (partial):** Report records a digest of the program context when present. Confirmation rejects a changed or unavailable context when the draft contains that digest, both before rendering and after acquiring the archive lock and evidence fence, before checkpoint or archive writes. The locked check follows configuration, fact/selector and gather checks; force and stale-approval acknowledgement do not bypass it. Older drafts without the digest remain unbound. This does not seal independent authored inputs or establish complete capture.

**Deck reality and assessment clock (RELO-W2.8j/k):** Actual deck rendering supplies the eligible retained fact capture, selected edition and archive root. Fully-primary retained input selects the draft's captured facts and historical `as_of`; missing/foreign eligible capture fails before rendering. Legacy/shadow/mixed modes retain current authored shim behavior. Optional keyword-only `ProgramReality.load(assessment_as_of=...)` selects the assessment clock independently of historical fact selection: `assessment_as_of`, then `as_of`, then current UTC time. Existing `as_of` historical selection is unchanged. The independent companion supplies its resolved archive root, edition and draft assessment clock while preserving current authored inputs; it has no retained snapshot authority and is not historical replay. This is not whole-run snapshot coherence.

**Assessment archive defaults:** Omitted `ProgramReality.load(archive_root=...)` remains unspecified until the selected program workspace resolves its skipped-issue and archived-claim inputs. These reads must not select ambient checkout archives. Archive lookup accepts an explicit program root, including roots not named `programs`; preserve existing explicitly selected archive behavior. `load_skipped_issues_for_program` uses the same distinction between omitted and explicit archive roots. This binds these archive reads, not every remaining consumer or the complete assessment.

**Report-local retained reality reuse (RELO-W2.8l):** After Fetch resolves the assessment clock, MilestoneStage may retain its successfully loaded fully-primary reality in immutable StageContext. RiskStage independently rechecks retained-input eligibility and reuses it only for identical program, roots, edition, clock, invocation, captured snapshot/pin and injected loader. Failed loads/projections are not retained; fresh contexts and legacy/shadow/mixed authority do not share this object. Preserve risk family admission, empty-set cross-check, rollback, lineage and milestone item/trajectory assessment. This reduces two identical milestone/risk loads to one within that invocation; no global cache, new snapshot authority, Action change or complete ProgramVerdict integration is established.

**Assessed milestone trajectory binding (RELO-W2.8n):** Ordinary reports retain the trajectories actually read for milestone assessment in `metadata.milestone_trajectory_snapshot`, with child schema version 1, program, actual backend, sorted unique assessed work-item IDs, store-order `(date, state, target_date)` points and a canonical digest excluding its own field. Each serialized assessment independently retains its exact sorted unique positive `linked_work_item_ids` (including an explicit empty list). Confirmation validates this independent union against the capture, schema/program/backend/digest and current trajectory projection through QG-SG-20, both early and in the existing archive-locked recheck before writes; force does not bypass mismatch. Missing or malformed binding on assessed drafts requires re-report. Explicit empty overall assessments and persisted lookbacks bypass trajectory reads. Preserve the capture in the confirmed manifest. This adds neither authenticated manifest storage nor atomic cross-store capture, backend routing, scoring or archive-transaction policy.

**Empty milestone-register round trip (RELO-W2.7c):** An explicitly authored or canonically serialized `milestones: []` loads as an empty register. Missing, null, false, zero, empty-string and other non-list field values still fail through `ConfigError`; an absent optional file retains its supported empty result. Populated parsing, schema validation and fact synchronization are unchanged.

**Context apply acceptance binding (RELO-W4.11k):** A transition into accepted from another status appends a canonical material-payload SHA-256 digest to the existing decision record. Bind proposal identity, source evidence, target, values/current-value hash and extraction/governance fields; exclude mutable lifecycle/decision/apply metadata. Before journal or authored writes, apply checks the latest actual acceptance against the current payload, including dry-run and interrupted retries. Missing or mismatched binding returns `refused_unbound_approval` with re-review guidance; preserve existing bytes and interrupted journal rather than inventing historical approval. Single and batch CLI return exit 1 for this refusal (repair exit 3 retains precedence). Matching approvals without interrupted work remain supported; W4.11r supersedes the original unchanged-target journal retry behavior with explicit reconciliation. This is not reviewer authentication, tamper-proof storage, an accept-command workflow, replay repair or binding for every accepted-proposal consumer.

**Context successful replay (RELO-W4.11l):** Retain the existing final `applied` journal after success. A bound proposal with a completed journal returns `skipped_already_applied` before authored, changelog or decision-history writes, with or without an original current-value hash. A completed proposal identity cannot be reused for another update. Absent journals retain existing retry behavior; unreadable/malformed, wrong-identity or unknown-state journals explicitly return `needs_repair`, without replacing journal or authored bytes, including dry-run. This is sequential successful replay suppression, not concurrent apply fencing or exactly-once recovery across intermediate crashes.

**Cooperative context apply serialization (RELO-W4.11n):** After approval admission, non-dry-run apply uses the installed `portalocker` with a bounded 30-second program-scoped `_ncfl_apply/_apply.lock`. Read/recheck the completion journal and perform authored/audit/status writes while holding that lock; queue mutation obtains its separate queue lock in apply-to-queue order. Keep the sidecar after release. Lock failure returns explicit repair before journal/authored mutation. Dry-run creates no apply lock; another program's apply is independent. This coordinates these apply callers only: approval revocation by independent queue writers, arbitrary authored editors, shared cross-program registry contention and intermediate-crash exactly-once behavior remain separate requirements.

**Prior-state binding (RELO-W4.11, 2026-11-15):** `ContextUpdateProposal.prior_state: str | None` records either `absent_verified` or `sha256:<hex>` of the target value at extraction and is included in the approval payload digest. Under the apply lock, apply re-reads the target and refuses when it is unavailable. An inactive shared registry is unavailable, not a verified absent factual value; an absent field in an active registry remains eligible for `absent_verified`. A `sha256` binding applies only when the live raw or trimmed hash matches. `absent_verified` applies only while the target is still absent; otherwise the proposal is skipped as stale. A proposal with neither `prior_state` nor `current_value_hash` returns `needs_rereview`; single and batch CLI return exit 1 for this refusal or `skipped_stale`, with repair exit 3 taking precedence. Batch application remains sequential and other proposals may apply. For shared people/team targets, capture the registry generation before reading the target and supply it to the existing lease-checked writer. A changed generation refuses, including a no-op preview; a refusal after `write_started` retains `needs_repair` for reconciliation. Dry-run checks the generation again without taking a write lease, so its result is advisory. This prevents the demonstrated completed cooperating-writer interleavings, not arbitrary editor races, same-principal lease takeover or cross-store atomicity. Context-gap reply binding remains open.

**Live same-principal contention (RELO-W4.11 partial):** A live registry lease refuses another acquisition for the same mutation domain even when the principal matches; only `renew_registry_lease` with the current handle extends it. In NCFL apply, contention after `write_started` retains `needs_repair`, including the no-op generation-check path. This narrows the preceding same-principal takeover limitation only while the lease is live and writers use the current acquisition code. Expiry or force-release takeover, older writers, and check-to-replacement and cross-store races remain unqualified.

**Context synthesis acceptance (RELO-W4.11m):** The existing proposal model exposes one acceptance-binding error check, reused by authored apply, CLI synthesis admission and direct synthesizer execution before dispatch. Changed/historically unbound accepted payloads are unavailable with re-review guidance; no automatic backfill. Direct execution also requires proposal program/edition/issue to match synthesis inputs, even if the proposal has a valid acceptance in another scope. Preserve valid acceptance, accepted-to-accepted metadata and existing pending filtering. This does not authenticate reviewers or replace the distinct section-proposal confirmation contract.

**Optimistic target availability (RELO-W4.11o):** An expected current-value hash requires a readable matching current target. Missing/deleted/malformed target state cannot qualify as matching: return explicit `skipped_stale` with re-review guidance before starting a write journal, including dry-run. An unhashed proposal extracted against an empty value is also stale if a nonempty target value has appeared. Preserve matching-value and other no-expected-hash behavior. This is prewrite admission, not an atomic check-and-write against arbitrary editors; the unhashed check cannot distinguish an unavailable target from an absent value.

Knowledge-document current reads precede YAML-only target selection and reuse the writer's containment and `body`-field validation; otherwise a valid existing document could incorrectly appear unavailable.

**Retained acceptance through apply (RELO-W4.11p):** Actual non-dry-run apply holds its existing apply lock and then the authoritative queue lock while rereading retained approval/revision, writing authored/audit state and appending application metadata through the existing unlocked queue-status helper. A missing/revoked/replaced acceptance cannot be supplied as an old object and silently accepted again during application. Require one retained proposal with valid current binding matching the supplied material digest. Malformed/unavailable queue or lock failure is explicit repair before authored mutation; missing/revoked/replaced approval is explicit refusal. Dry-run rereads without creating writer locks. This supersedes W4.11n's cooperative queue-revocation limitation only: arbitrary editors, cross-store crash atomicity and human reviewer authentication remain separate.

**Terminal apply repair (RELO-W4.11q):** A retained `needs_repair` journal remains a hard ordinary-retry stop, including dry-run. Return explicit repair/reconciliation guidance and preserve the journal/authored bytes; do not overwrite uncertain partial-work disposition with a fresh attempt. Operator reconciliation is separate from this containment; no automatic intermediate-crash recovery is introduced.

**Interrupted apply containment (RELO-W4.11r):** Retained `write_started`, `yaml_written`, `changelog_written` and `ledger_written` states also require reconciliation. After acceptance admission and before current-value checks or dry-run success, return `needs_repair` without replacing journal, authored, changelog or proposal bytes. Actual process-like interruption tests cover the interval after real effects and before their following journal checkpoint. Ordinary and dry-run retries, with or without a current-value hash, cannot restart uncertain writes; single/batch CLI return repair exit 3. The original journal remains the operator's evidence rather than being rewritten to infer completion. No automatic recovery, revision-bound journal upgrade or reconciliation tool is supplied.

Missing persisted fact pins raise safe `ConfigError` at the quality-gate boundary, including disappearance after early checks; the underlying fact-store lookup API remains unchanged.

**Mechanical RELO evidence-packet preflight (RELO-W0.13a/W0.14a/W6.2/W6.10):** `verify_relo.py --evidence-packet <path>` accepts an explicit packet only when `--as-of` supplies the reproducible UTC comparison instant. A packet has schema `1`, a stable packet ID, one of `RELO-D6d`, `RELO-D7`, `RELO-D13` or `RELO-D14`, the exact current card set derived from ledger `blocking_decisions`, UTC `captured_at` and `valid_until`, SHA-256-addressed in-repository artifacts, and non-duplicated claims whose source artifact IDs resolve. Duplicate YAML keys, malformed ledger links/paths and mismatched hashes fail. The verifier enforces these mechanical minima without certifying the decision: D6d requires four shadow runs plus artifact/cycle/program-month/unattributed cost measures; D7 requires five baselines, eight matched cycles spanning at least 49 days, at least one workflow class and a stated 95% lower confidence bound strictly above 0.80 and at most 1.0; D13 requires an exact two-program profile, a maximum profile and typed nonempty dimensions plus next-program and separate-architecture tripwires; D14 requires the three economics ceilings and an exact dependency on a mechanically admissible D6d packet. D14 also carries a non-value-setting reconciliation row for every selected ratified budget; missing, duplicate, unsupported, unlinked or proposed-value rows fail, while `pending` remains an explicit owner decision gap. A complete selected set must contain one packet per decision. Missing, stale, future-dated, malformed, contradictory, hash-mismatch or mislinked packets fail independently; the preflight never writes evidence, loads providers, ratifies a budget or turns a packet into a parent-card completion.

**Qualification-gap reporting (RELO-W6.12a):** `python scripts/verify_relo.py --repo-root <root> --spec <path> --terminal-state [--json] [--budgets <private-registry>]` is an opt-in read-only projection of explicitly selected governance and a supplied private decision table. It never runs the normal verifier's program/telemetry checks. Report `terminal_state: null` and `assessment: not_assessed`, observed all-card and parent-card ledger counts, declared scheduled principal modes, unratified budgets, unresolved/interim decisions and unsupported assessment inputs with citations. The `w6_readiness` section classifies each RELO-W6 parent as completed, decision-blocked, dependency-blocked, bounded-slice-required or agent-ready from the ledger and resolved decision rows; it never infers evidence, qualification or permission. Parent status is derived only from unsuffixed `RELO-W<phase>.<number>` IDs; suffix-bearing child cards remain in the all-card totals. The public `governance/nfr-budgets.yaml` is only an unset candidate template; existing loader APIs accept an explicit private registry path, and `--budgets` selects it for verification. This separation does not revoke private ratifications or make the public template an operational authority. Missing or unratified specification ceilings cannot establish successful size-budget assessment. Code completion, configuration and document status do not prove certification or runtime source health. Unreadable/invalid sections are explicitly unavailable, without raw content/exception payloads. Exit 1 indicates unavailable input; otherwise exit 6 means insufficient certification evidence, never certification success. Full terminal predicates, operational evidence and product-vision gate ownership remain separate work.

**W6 local qualification contract (RELO-W6):** `scripts/verify_relo_w6.py` emits one strict version-1 template per `RELO-W6.1`-`RELO-W6.12` and verifies an explicitly selected packet; `vertex readiness w6 --evidence <packet.json>` exposes the same admission path through the production CLI. Public output contains stable IDs, measurements, missing/invalid fields and failed gates; repository-local artifacts are resolved below the selected root and SHA-256 checked, while private evidence is represented only by an external reference. `owner_review` means mechanical enrollment passed, never owner authentication or production qualification. Templates are read-only inputs until a named owner supplies evidence; the verifier never queries providers or writes packet state.

- W6.1 checks frozen model-assisted annotation, different annotator-family evidence, human adjudication, the mandatory disclosure, `human_model_kappa >= 0.70`, risk/dependency source-diverse strata, 60-item/stratum minimum, 120-item re-verification after two divergences, and a separately ratified human-only audit.
- W6.2 checks frozen alternating/stepped-wedge assignment, >=1,000 deterministic bootstrap resamples, eight non-overlapping weekly cycles across >=49 days, per-cycle completion/displacement/correction/exception/downstream-error metrics, and a deterministic 95% lower bound strictly above 0.80. `run_relo_w6_shadow_harness.py` derives W6.3 counts from checksum-protected tier records and preserves unobserved decisions; cache reuse is never included in deterministic/local coverage.
- W6.4/W6.9 check blinded noninferiority rubric fields, zero material regressions, frozen corpus/snapshot identities, full-rebuild hash parity, binding precision, material and overall recall, and long-horizon reproducibility. `prepare_relo_w6_uat.py` emits only profile names, artifact names, byte lengths, hashes and a private-owner checklist; it does not capture Outlook/projector observations or private client data.
- W6.5/W6.6 resolve deletion and replacement paths below the repository root and require caller/shadow/test artifact links plus a qualified dependency gate. Canonical mappings must cover every declared closed card and no binding decision may exist only in a temporary reference. LOC targets remain planning bounds, not deletion permission.
- W6.7/W6.8 require digest-checked maturity transition history (`journal/maturity_transitions.jsonl`), evidence-window/counters/ceiling, explicit L3/L4 approval and rollback references, typed feedback governance evaluations, positive review-burden reduction and `self_update=false`. Active feedback still requires the existing governed lifecycle approval.
- W6.10 requires a frozen exact profile ID and dimensions, p50/p95/p99 and queue/compiler/storage/economics budgets, isolated RPO/RTO measurements, onboarding proficiency/support burden and explicit admission/separate-architecture tripwires. Synthetic fleet and isolated restore tests are contract evidence only.
- W6.11 reports explicit retained-governed, retained-forensic, replaced or deleted disposition for every named legacy learning path and requires caller/privacy evidence; legacy edit-pattern and distillation paths have `runtime_mutation_allowed=false` and `runtime_prompt_consumer=false`.
- W6.12 accepts only supplied `PROPOSED`, `CONTAINED`, `ADVISORY_OPERATIONAL`, `RELO_PROFILE_COMPLETE` or `HALTED` evidence. `verify_relo.py --terminal-state --w6-evidence <packet>` reports the exact mechanically admissible RELO state while retaining the separate not-assessed governance projection and always `product_vision_complete=false`. HALTED requires explicit subsystem/state/store/evidence disposition and cannot restore removed unsafe authority.

See `governance/runbooks/relo-w6-qualification-runbook.md` for enrollment and live evidence boundaries. Real labels, owner decisions, provider/live qualification, Outlook/projector UAT, private-data review and restore drills remain outside these local tools.

**Work-package shape admission (RELO-W0.12c):** Normal readiness lint reports invalid card identifiers, non-string classes or dependencies, and non-list `AGENT_READY` path fields as failed `RELO-WORK-PACKAGES` checks rather than crashing or interpreting a mapping as a path list. Preserve valid records, checks on other cards and the normal JSON exit policy. This does not validate status, promote readiness or certify execution.

**Work-package dependency cycles (RELO-W0.12c):** Normal readiness lint rejects self and indirect cycles among resolved dependency edges with a fixed, content-free diagnostic, including when another dependency is malformed. Duplicate card IDs retain their existing failure without selecting an ambiguous graph. Preserve acyclic graphs, shared prerequisites, repeated edges and independent findings. This read-only check does not establish semantic prerequisites, card acceptance or complete traceability.

**Compacted specification authority (RELO-W0.12):** The canonical specs retain
unsuffixed parent work obligations. Suffix-bearing child work definitions live
in the ignored `governance/relo-work-packages.yaml`: each card retains its
exact former Markdown row, row SHA-256, and syntactic parent stem. An explicit
`parent_status: rootless` preserves the 25 pre-existing child families that
never had an unsuffixed phase-table row; the verifier does not invent a parent
for them. The 27 `RELO-P` definitions live in ignored
`governance/relo-problem-statements.yaml` as exact Markdown plus hashes, with a
contiguous `RELO-P1` sequence and declared count. Normal specification and
readiness lint resolve cross-file references, reject altered/unknown
definitions and preserve read-only behavior. This relocation does not change
obligation identity, status, evidence or decision authority.

**Disclosure candidate verification (RELO-W6 / FR-18, partial):** `scripts/verify_disclosure_candidate.py` accepts only an explicit `--candidate` or version-1 `--manifest` selected inside the repository root. It composes the existing publication-content scanner, ignores-status check and outgoing-blob SHA-256 check, and emits stable JSON findings for ignored, unavailable, binary, undecodable, allowlisted and disclosure-indicator inputs. Per-match allowlist admission fixes line-level masking of an unrelated secret. Missing/invalid selection and unavailable ignore status fail closed. This is a pre-upload evidence checker, not a public-safe classification, hook, publication permission or operational approval; exact history, metadata, destination and owner review remain separate FR-18/W11 gates.

**Semantic cross-file traceability (RELO-W0.12a):** Normal specification lint binds explicit `RELO-FR`/`RELO-NFR` requirements on compacted ledger cards to one visible requirement row. The row must cover the child directly or through its declared parent, one of the card's declared acceptance-test references must appear in the row's evidence cell, and compacted child references must declare that requirement instead of becoming orphan trace rows. Explicit `RELO-P` references on the same cards must have one problem-registry definition and one matching audit row. Each scoped child, requirement row and problem-audit row has one definition/ownership path across visible phase tables, validated compacted definitions and the problem registry; selected authority citations must resolve inside the repository. This mapping check does not infer card status, acceptance execution, ownership correctness or operational qualification, and retains the separate hash/readiness checks.

**Work-package repository paths (RELO-W0.12c):** Check that each `AGENT_READY` path is lexically inside the selected repository or its resolved root before strictly resolving the original path, and that its resolved target is an existing file inside that root. Preserve in-repository absolute, normalized and linked paths; reject outside targets without echoing their paths. This read-only check is not a race-free filesystem security boundary and does not change missing-file or `creates:` policy.

**Work-package unresolved-path diagnostics (RELO-W0.12c):** For missing, non-file or malformed `AGENT_READY` path entries, report the fixed field name and one-based entry position without echoing the supplied path or malformed value. Preserve path admission, failure status, independent checks and unexpected-error propagation. Other field-derived findings are not covered by this correction.

**Work-package identifier/class diagnostics (RELO-W0.12c):** Identify duplicate and unknown card IDs by one-based work-item positions without echoing unknown IDs; individual findings retain declared card IDs and use positional placeholders for unknown IDs. Distinguish non-string classes from unsupported strings without reporting their values. Preserve ID matching, dependencies, readiness checks and failure status; this does not classify every specification-derived identifier or other diagnostic.

**Work-package decision references (RELO-W0.12c):** Each `NEEDS_DECISION` blocker must exactly match a numeric or single-letter-suffixed ID in the first column of the §20 `ID | Decision` table. Ignore fenced examples and HTML comments; missing tables, prose, other columns and later tables do not declare a decision. Report failures through the existing readiness check without echoing blocker values, and retain minimal specifications without decision-bound cards. This bounded line-oriented recognizer is not a complete Markdown parser and does not determine decision resolution or authorize dependent work.

**Normal verifier decoding (RELO-W0.4/W0.12b/W0.12c):** Undecodable UTF-8 in the selected specification, work-package ledger, baseline or explicitly selected telemetry produces a generic failed check without raw bytes, while independent checks continue and inputs remain unchanged. Preserve optional evidence selection and unexpected-error propagation; terminal-state behavior and qualification policy are unchanged.

**Selected configuration diagnostics (RELO-W0.9a):** The optional deployment-variable check reports mismatched field names and distinguishes invalid YAML, invalid UTF-8 and file-read failures without echoing selected paths, configuration values, parser excerpts or exception messages. Valid-variable admission, optional selection, independent checks and unexpected-error propagation remain unchanged. This is not a privacy audit of other verifier diagnostics.

**Normal verifier evidence diagnostics (RELO-W0.4/W0.12b/W0.12c):** Read failures for specification, work-package, baseline and selected telemetry inputs, and read/parse/loader failures for the selected budget registry, report generic causes without exception text, paths or source excerpts. Keep each check's failure status, optional selection, independent checks and existing unexpected-error behavior. Field-derived lint findings and other diagnostics are outside this bounded correction.

**Declared traceability row integrity (RELO-W0.12h):** Normal specification lint requires five nonempty columns on declared FR/NFR rows in the requirement-to-delivery table (§19.2). Malformed or blank cells fail the existing `RELO-SPEC-LINT` result and normal CLI exit policy without mutation. Shorthand, ranges and prose evidence/gates remain valid text; other tables and minimal specifications without that section retain compatibility. This structural check does not resolve references, prove test execution, detect absent requirement rows or establish full bidirectional traceability.

**Explicit traceability references (RELO-W0.12i):** After row-shape admission, the same lint resolves declared requirement IDs and explicit work/gate references against visible definition rows outside §19.2; fenced and commented examples do not define IDs. Documented optional `RELO-` prefixes and inclusive same-family numeric ranges are supported; undefined range members, descending, cross-family or suffixed ranges, and malformed attached work/gate ID suffixes fail visibly. Terminal punctuation remains separate from an ID. Free-text evidence and non-QG gate descriptions remain text, not inferred file/test execution. No-table fixtures remain supported. This does not detect absent requirement rows, certify evidence or complete all-goal bidirectional coverage.

**Requirement row coverage (RELO-W0.12j):** When §19.2 exists, the same lint requires its five-column table header and separator and a declared row for every FR/NFR in its existing outside-section definition set. Empty tables, malformed headers and missing requirement mappings fail explicitly; fenced or commented examples, prose and rows in unrelated tables do not satisfy the requirement. Complete mappings and minimal specifications without that section remain compatible. This extends the two checks above without inferring test execution, enforcing duplicate-row uniqueness, or certifying G/O mappings, backlinks, evidence or complete bidirectional coverage.

**Requirement work-item admission (RELO-W0.12o):** Each declared FR/NFR row's work-items cell must contain an explicit work-item reference. A placeholder, gate reference or work ID in another column cannot satisfy it. Existing shorthand, range and reference-validation rules, prose gate descriptions, text-only evidence and minimal specifications without §19.2 remain unchanged. This does not determine ownership, detect orphan work items or prove evidence execution.

**Requirement phase admission (RELO-W0.12p):** Each declared FR/NFR row's phase cell must use the current `RELO-0` through `RELO-6` labels, as a single phase, slash-separated list or ascending inclusive hyphen/en-dash range. Invalid cells fail without echoing their contents; hidden/unrelated rows and minimal specifications without §19.2 remain unaffected. Adding a phase requires updating this contract. The check does not establish phase-to-work consistency, ownership or evidence execution.

**Goal and objective traceability (RELO-W0.12n):** When §19.1 exists, normal specification lint requires a well-formed mapping for every defined goal, defined objectives and at least one defined FR/NFR per row, and a reference from a defined goal to every defined objective. Resolve declared requirement, feature and work-item IDs against their respective definition sections; expand inclusive same-family ranges and accept the existing slash/shorthand notation. Reject malformed, descending, cross-family or unresolved ranges and references, including attached dotted ID suffixes; retain terminal punctuation. Ignore fenced and commented examples and unrelated sections; minimal specifications without §19.1 remain compatible. This line-oriented check does not enforce unique goal rows, find orphan work items, prove evidence execution or establish complete bidirectional traceability.

**Phase work-item definition integrity (RELO-W0.12z):** Normal specification lint and work-package coverage share the first visible `ID | Work item` table in each §11.1–11.7. Phase headings may include a terminal period or omit a title; plain and balanced-bold IDs are accepted. Fenced examples, HTML comments and unrelated tables do not define work items. A declared phase without a well-formed table, an orphan or repeated phase heading, or a malformed ID or work-item row fails with a generic phase-table diagnostic. Header cells must be nonempty; each row must have exactly the declared number of nonempty cells. Explicit empty tables and minimal specifications without phase headings remain compatible. Specification lint rejects duplicate IDs, including across phases, through `RELO-SPEC-LINT` and the existing CLI exit policy without echoing the IDs; parent and suffixed IDs remain distinct. The §19.2 requirement-reference resolver retains its existing visible outside-section definition scan rather than using this phase-table-only set, and the separately ratified specification-size obligation count is unchanged. This bounded split-based recognizer does not parse escaped cell pipes, detect orphan work items, establish semantic ownership or prove evidence execution.

Specification lint additionally warns when a phase-defined work item lacks an explicit requirement or goal mapping. The warning does not fail lint or suppress existing errors and is not reviewed semantic coverage.

**Provider invocation frontier (RELO-W1.6a):** The existing AI-call inventory is the single function-level syntactic baseline for named provider calls, with source-order multiplicities and explicit legacy, opt-in-production, test-only-pilot and infrastructure dispositions. Contract ratchets reject additions, stale rows and duplicate identities rather than merely matching filenames or comments. REV adoption checks inspect actual implementation modules, not unreachable compatibility anchors. The current baseline contains 31 legacy feature invocations, 12 opt-in-production runner invocations and three infrastructure expressions (46 total). These static checks neither resolve arbitrary dynamic dispatch nor independently authorize the identities or classify the caller's runtime qualification.

**Dependency pilot input integrity (RELO-W1.6f):** The pilot compiles dependency identity, upstream/downstream context, risk and status as required context alongside every referenced evidence span. Unequal evidence-reference/text lengths produce an explicit evidence gap before compilation or released-cache lookup. Provider input is only the complete compiled prompt, with no uncompiled user-prompt suffix. Required context overflow abstains before dispatch; empty evidence pairs remain supported. The original legacy feature invocation is unchanged. This closes the pilot's input-coverage prerequisite only; W1.6h replaces its fabricated execution context, without production migration.

**Explicit dependency pilot context (RELO-W1.6h):** The additive runner function requires keyword-only `context: RunnerContext` without a default. Before audit, compilation, cache, provider or storage effects, request/context programs and the current feature-policy version must match through `StateError`; omission fails at the Python call boundary. Forward the context unchanged to the runner and its run ID/classification to compiler validation, retaining a distinct fresh per-invocation AI audit ID and observe mode. Snapshot, principal and classification remain cache identities. Caller-supplied metadata is not authenticated identity or coherent-snapshot proof; legacy production dispatch remains unchanged.

**Execution taxonomy and model-registry production wiring (RELO-W1.12):** The dependency blast-radius proposal command remains on legacy dispatch by default. Its `--structured-runner` path requires exactly one configured deployment, reads the matching `ModelPin` from the existing registry, validates a single `ModelRegistryEntry` as `ai_generated`, and refuses a missing, malformed or changed pin before pinning the program fact snapshot or invoking the provider. The admitted `RunnerContext` carries the execution class, model ID and deployment ID into each runner decision; when the command has no injected sink, the runner uses the existing invocation/global tier-decision channel so the durable `TierDecisionRecord` contains the same three values. An injected sink remains authoritative for that runner instance. This closes production wiring for this one opt-in caller only. It does not independently authenticate the model/deployment association, authorize the operator/snapshot/classification tuple, guarantee that the measured deployment identity is the provider's actual backend model, migrate a second caller or establish W1.14 qualification.

Separately, `vertex ai-proposals generate --type dependency_blast_radius --model-registry` is default-off and observes exactly one configured deployment plus its matching feature pin without blocking dispatch. It warns on a missing, malformed or changed pin and continues; a known pin remains the intended model. Serving model remains `unknown` without an explicit provider response naming it. `--model-recertification` implies `--model-registry` and observes current owner recertification and an unexpired deprecation review without blocking dispatch; it is default-off. Legacy rows without recertification still load. Malformed or timezone-less recertification timestamps remain unknown and warn; the row stays readable. Live holdout/outage and model qualification remain open.

**Milestone proxy prompt labels (RELO-W2.7b):** The legacy synthesis category `critical_path_milestone` denotes active-status selection, not proven graph or duration criticality. Executive-summary and decision-advisor supplemental context label it `Active milestone`; workstream-scoped blurbs label their unfiltered scoped records `Milestone`, including terminal records. Category/schema, selected evidence, scope and provider routing remain unchanged; these text labels grant no scheduling or assessment authority.

**Dated publication-risk pairs (RELO-W0.15j):** Report sparkline comparison binds current `data_as_of` to the `generated_at` of the exact usable confirmed continuity snapshot that supplied prior risk, independently of an inherited-settings trusted issue number. Escalation pairs the latest confirmed issue's risk with that issue's publication timestamp and its assessment clock, using the selected programs root's existing archive mapping. Missing/unknown risk, absent/naive clocks and duplicate/non-increasing times withhold the descriptive trend. The shared two-observation rule does not infer source-event dates, elapsed weeks, cadence or chronicity; existing separate consecutive-high inputs remain unchanged.

**Missing scorecard comparison:** `ScorecardTrend.direction` includes
`unknown`; the shared loader uses it for absent prior or Unknown risk on
either side, retaining original risks/history and consecutive-High counts.
Improving/worsening hint selection remains explicit, so these gaps produce
neither hint kind. Report vector comparison likewise excludes Unknown or
absent prior assessment from up/down/New High labels. Preserve observed
stale diagnostics and known-to-known precedence; High streak vectors say
`High N issues`, not weeks. No persisted schema or history rewrite, fleet
aggregate-verdict migration or new dated-policy requirement is introduced.

**Runner admission (RELO-W1.6b/W1.6c):** `RunnerContext` requires nonblank string program/run/policy/snapshot/principal/classification identities through `StateError`. Single and batch compiled manifests must match the invocation's program, feature and prompt version before released-model cache, call reservation or provider dispatch; mismatch yields explicit `BLOCKED`/no value with safe guidance and skipped telemetry. Compiler policy version and routing policy version are distinct namespaces, not compared as equal. Frontier-ineligible batches preserve deterministic/cache/local hits while unresolved items use the existing single-call blocked/fallback contract, before context compilation. These checks neither authenticate opaque identities nor migrate production AI features.

**Runner injected stores (RELO-W1.4/W1.5, partial):** The runner uses an explicitly supplied call-ceiling ledger, released-result cache or deterministic-result cache without truth-testing it; only `None` selects the corresponding default. A released-result cache participates in runner reads and writes only when its paired release-recorder/verifier callbacks bind it; otherwise the runner bypasses that cache while retaining low-level cache compatibility. This preserves supplied counters and callbacks, but does not authenticate the store, reconcile previous writes made to a substituted default, establish shared budget policy or qualify cache authorization.

**Durable recovery and revocation boundaries (RELO-W1.4/W1.5, partial):** Fallback cost-chain rows retain a canonical scope containing the supplied program, feature, edition/run, policy version and configured deployment tuple. The scope is checked again for reservation draws, and `CostGuard.recovery_snapshot()` exposes ordered reservation/chain rows without mutating either the SQLite ledger or projection; callers can reconcile each retained reservation or release only the undrawn remainder after process restart. Released-result cache revocation is durable in the program-scoped cache database: exact identity, feature and principal scopes block subsequent reads and writes, and remove retained matching rows. A release-bound read rechecks the complete observed row after verification/decoding, refusing a changed or removed row rather than returning the superseded payload. Existing `evict()` remains a one-key deletion and does not imply revocation. These controls do not establish operator authentication, remote/provider revocation, crash recovery of process-local fallbacks, cache/audit transactional atomicity or live qualification.

**Runner local-router mapping:** The runner also retains an explicitly supplied local-router mapping without truth-testing it; only `None` selects a new empty mapping. Consequently later edits to a supplied initially empty mapping now affect this runner, as they already did for an initially nonempty mapping. This does not authenticate a router or change tier policy.

**Compiled-prompt hash binding (RELO-W1.2/W1.5, partial):** After compilation, the single-item and native-batch runner checks that the in-memory manifest's context hash equals SHA-256 of the exact UTF-8 prompt bytes. A mismatch, non-string prompt or hash, or unencodable prompt yields `BLOCKED` without a value and with fixed guidance and skipped telemetry before released-model cache access, call reservation, fallback or provider dispatch. Per-item batch fallback follows the single-item path. Pre-context fast paths and compilation effects may already have occurred; valid contexts and existing cache rows are unchanged. Recompilation can produce a new cache identity and a later eligible call may incur cost. Agreement does not authenticate the manifest, compiler key, principal, tokenizer, source evidence or authorization.

**Runner program selectors (RELO-W1.6e):** `RunnerContext` and the direct call-ceiling, released-result and deterministic-result cache path helpers require the shared `workspace_paths.is_bare_identifier()` rule before constructing paths. Invalid selectors raise safe `StateError` without exposing their contents or probing/creating storage. Valid identifiers retain explicit-root mapping. This is lexical validation, not physical containment or a new identity policy.

**Cache identity binding (RELO-W1.6d/W1.6g):** Both existing runner cache identities require program identity, independently of storage-file location. Released-model identity additionally retains compiler policy and routing policy as separate dimensions, and binds execution classification from `RunnerContext` independently of compiled-manifest classification. Every released-cache selection field must be a nonblank string; its canonical ordered JSON is both the SHA-256 key input and the retained selection record, including principal and snapshot identity. Identical complete identities still hit; different programs, compiler policies, execution classifications or delimiter-bearing tuples cannot share the same encoded key. Existing files remain readable only through migration: rows without the retained selection are not release-bound reuse candidates. No production AI migration or additional provider access is authorized.

**Compiler identity metadata (RELO-W1.2/W1.5, partial):** The default estimator's tokenizer ID includes its declared model and its selected backend, encoded as compact JSON after `context_budget.estimate_tokens:`. The backend is `unresolved` until a nonempty estimate successfully resolves it, then `char_heuristic:4cpt` or `tiktoken:<encoding>`. Resolution is synchronized and bound for the estimator's lifetime; a new estimator can select a different backend. Empty input does not initiate resolution: an empty compilation's manifest records `unresolved` only if the estimator is still unresolved when its ID is captured; otherwise it records the selected backend. The compiler snapshots that ID and hashes a canonical ordered tuple of program, feature, prompt version, compiler policy, tokenizer ID, stripped effective schema text and rendered-context hash for its manifest key. The runner's released-result key includes this supplied in-memory manifest key in addition to the tokenizer ID and caller-supplied response-schema version. Different default backends partition new keys; compiler-produced changes to effective schema boundaries also partition the cache even when rendered prompts and schema versions match, while equivalent stripped schema text remains reusable. A cache-enabled single-item invocation reaching this lookup rejects a blank or non-string manifest key with `StateError` before the released-result cache read, call-slot reservation or provider dispatch; uncached and pre-context fast paths are unchanged. Existing released-cache rows remain intact but old model-only keys miss, and a later cache-enabled invocation may reserve a call slot and invoke its provider callback, subject to existing configured admission and budget controls. Native batches do not use the released-result cache; the per-item fallback inherits the single-item identity. The supplied key and selected-backend label do not authenticate the tokenizer or its assets. Prompt-addressed historical manifest files remain unchanged; a different tokenizer ID for the same prompt can retain the earlier on-disk manifest and trigger the existing fixed conflict warning even though the returned in-memory manifest carries the current ID. Deployment and versioned schema/validator identity, durable provenance and full cache qualification remain open.

**Released-cache integrity (RELO-W1.5, partial):** The runner serializes a validated response once and validates its UTF-8 payload/hash pair before writing or deserializing a cache entry. A mismatch raises a content-free `StateError` and conditionally deletes the row only if every observed stored field still matches. If a decoder error names the exact cached payload and standard JSON decoding confirms it is malformed, the runner applies the same conditional eviction and raises a content-free state error; other decoder errors and JSON-check value or recursion errors preserve the original exception and row. A changed row is retained, even if its payload and hash are unchanged; an identical whole-row replacement is indistinguishable and a retained replacement may itself be invalid. Eviction failure is explicit. The invalid-origin and malformed-JSON eviction attempts reopen the store; SQLite and filesystem failures there raise a content-free `StateError`. A failed reopen does not itself mutate the row; initial-read and verifier or decoder exceptions retain their existing behavior. No new provider call is made on the failing invocation; a later invocation may miss and make an admitted, budgeted call. The test-only dependency pilot records a discarded runner-state decision without attributing it to provider failure, subject to the audit-failure exceptions below. A checksum cannot authenticate a pair whose payload and hash are both altered. Generic schema-validity and release-audit enforcement, current authorization, revocation and obsolescence checks, historical repair and operational qualification remain open.

**Released-cache retained-row admission (RELO-W1.5, partial):** A retained row replays only when its stored canonical selection exactly equals the requested identity (including principal and snapshot), its payload hash matches, and its paired release verifier returns exactly `True`. `cached_at` must be an aware zero-offset UTC timestamp, no later than the evaluation time, and younger than seven days; expired rows are misses after conditional eviction, while malformed, future or selection-mismatched rows refuse reuse and are conditionally evicted. A bound runner sweeps retained rows once before its first released-cache read, conditionally evicting malformed, stale or verifier-revoked rows; an explicit sweep is idempotent under concurrent callers because deletion compares every observed field. Verifier errors and non-boolean results remain explicit and preserve the row. This binds the retained selection to the supplied verifier's decision but does not authenticate the principal or snapshot source, prove external release authority, or qualify operational revocation latency.

**Cache miss-sentinel containment (RELO-W1.5, partial):** Both shared runner caches reserve `None` for a miss. When an identity-matching row's decoder returns `None`, including for JSON `null`, the cache raises a content-free `StateError` without itself deleting or rewriting the row. Absent or identity-mismatched rows still miss, and non-`None` falsey values remain hits. The runner does not continue to a later handler, call-slot reservation, fallback or provider dispatch after that read refusal. For each runner-owned deterministic or released-cache write, the runner serializes once and decodes that exact payload before the write or cache release-recording callback; a decoded `None` raises the same content-free state error and decoder exceptions propagate. This adds a decoder invocation and runs deterministic serialization before the cache's `put` call, including its database open. A serializer-raised `sqlite3.DatabaseError` now propagates directly from the runner instead of being wrapped by `put` as `StateError`. A handler, frontier call and call-slot reservation, or earlier batch items may already have acted. Native batches do not write released-model results. Both direct cache `put` methods reject a literal `None` with a content-free `StateError` before serialization, release recording or opening storage, even if a custom serializer would transform it. Non-`None` values can still serialize to payloads that decode to `None`, because direct writes have no decoder; existing rows are not repaired. These checks do not establish decoded-value equivalence or schema validity, authenticate a release or identity, establish current authorization, or qualify batch atomicity; W1.11's completed cache separation is a distinct obligation.

**Runner cache decoded-type containment (RELO-W1.5, partial):** After a cache read and before a runner-owned cache write or release-recording callback, the runner rejects a decoded non-`None` value that is not an `isinstance` of the feature's declared response type with a content-free `StateError`. On read, release verification still precedes decoding where configured; a type mismatch preserves the row and does not proceed to a later handler, fallback, call-slot reservation or provider call. Context compilation, verification or earlier batch-item work may already have occurred. On write, the handler or provider, call-slot reservation and validation may already have occurred. Native batches use this deterministic-cache check but do not use the released-result cache; per-item batch fallback follows single-item behavior. Subclasses are accepted, including `bool` as an `int`; unsupported runtime type declarations can raise `TypeError`. Direct cache APIs do not enforce this decoded-type check. A preserved row can fail repeatedly, and no data is repaired. This decoded-value check alone does not establish the original fresh response's runtime type when serialization produces a compatible decoded value. It is not schema or semantic validation, proof that the original and decoded values are equivalent, release authentication, current authorization or cache qualification.

**Runner fresh outcome-type containment (RELO-W1.5, partial):** The runner checks fresh deterministic and local values, present fallback values for value-carrying statuses, and single-provider responses using `isinstance(value, response_type)`. A mismatch raises a content-free `StateError`; absent fallback values remain allowed. Single-provider checking now precedes semantic validation. For runner-owned cache writes it also precedes serialization, decoding, storage and the cache release callback, retaining the existing cache-specific error wording. A wrong-type native-batch provider response blocks only that item before semantic validation; valid items and failed or missing `UNAVAILABLE` items retain their behavior. Per-item batch execution and native-batch fast paths or fallbacks can instead raise for the whole call. Context, handler, provider, call-slot, fallback telemetry or earlier batch-item work may already have occurred; no batch rollback is implied, and cache reads can initialize storage. Direct cache APIs do not enforce this fresh outcome-type check. Subclasses, including `bool` for `int`, are accepted; unsupported runtime declarations can raise `TypeError`. This is not schema or semantic validation, proof of value equivalence, authentication, authorization, repair or cache qualification.

**Runner released-cache semantic validation (RELO-W1.5, partial):** For a cache-enabled single-item provider result, the runner validates the fresh response and then the exact decoded serialized payload before recording a release or writing the cache. It revalidates a decoded cache hit against the current request before returning it, and returns the validator's evidence references on a valid hit. Only a verdict whose `valid` field is exactly `True` releases a single-provider response or native-batch provider item. An invalid decoded payload blocks release. On a hit, literal `False` conditionally evicts the complete observed row while blocking the current invocation without fallback or another provider call; changed concurrent replacements survive, but identical whole-row replacements are indistinguishable. A later eligible invocation can miss and incur an admitted provider call. Other non-`True` verdicts block without eviction; validator exceptions propagate without semantic eviction. SQLite and filesystem failures during semantic eviction raise a content-free `StateError`. The existing cache `get` signature is unchanged; the runner refuses substituted values or false misses from injected caches after validation, but cannot ensure an injected cache evicts or prevent in-place mutation. A fresh provider call and its reservation, pre-context work or earlier batch-item work may already have occurred. Native batches do not use the released-result cache; per-item batch fallback follows single-item behavior. Direct cache APIs do not apply the feature validator. The test-only dependency pilot revalidates sanitized fields without duplicating lifecycle stages and preserves its replay-refusal reasons and finding counts. This does not prove equivalence to the original response, complete schema validity, authenticated release or identity, current authorization, revocation or cache qualification.

**Runner decision delivery:** A wrong-type single-provider response attempts to emit a zero-confidence `FRONTIER_CALL` before its `StateError`. The runner uses only its optional injected decision sink; it does not automatically invoke router-registered sinks or add to the router ring. Ordinary exceptions escaping that sink are counted without replacing the runner outcome. Release and lifecycle audit callbacks remain separately blocking.

Both cache reads also compare the observed stored feature with the requested
identity, alongside principal and classification. An observed mismatch is a
miss before decoding or release verification and does not itself mutate the
row. A later eligible handler or provider may run. A successful existing-key
upsert replaces feature, principal and classification with the new payload
and timestamp in one SQLite statement; the released cache also replaces the
content hash and release run ID. Pre-write serialization, hash or release
recording failures leave the observed row unchanged. Release recording and
the cache write are not atomic together. This does not authenticate metadata,
establish current authorization, add a concurrency guarantee or sweep
historical rows; unconfigured released caches remain unbound.
For the structured runner, an unconfigured released cache is now bypassed
entirely: no row is read or written, and the invocation recomputes.

**Legacy dependency-proposal cache (RELO-W1.5, partial):** The production dependency generator uses a versioned typed-request key, checks a strict, non-touching cache read against the latest originating release and content hash, and persists sanitized proposal content only after its release decision. A bad identifiable entry fails without staging; an expired entry can miss before its inner content is checked. Cache preflight occurs before prompt/policy loading and new lifecycle writes. The actual fallback client's configured ordered deployment tuple now contributes a versioned canonical SHA-256 fingerprint to this generator's deployment key; different tested chains no longer share the same configured-chain key. Existing cache writes may still prune or evict entries, and historical `unknown` keys miss without a migration, so a later eligible call may incur provider cost. This deployment-key change does not alter other client labels or the test-only runner. The fingerprint does not establish the selected provider, model, endpoint, factory, caller or confidentiality; equal chains can still represent different actual providers. The local hash and audit are not authenticated authorization, and complete cache identity, revocation, concurrency and QG-29 qualification remain open.

**Dependency-proposal response shape (RELO-W1.5, partial):** The production generator and test-only runner require string narrative fields and, when present, an array containing only string evidence references before constructing a proposal. Missing or empty reference arrays remain supported; existing reference-membership checks are unchanged. Malformed fresh responses are rejected without release or cache insertion, and the CLI does not stage them. Before the test-only pilot records release, it also rechecks the returned payload's object shape, bounds and existing dependency semantics, including on a runner cache hit. Syntactically valid non-object cache payloads, including `null`, are refused before they can be mistaken for a cache miss; invalid replay does not invoke another provider. Rows rejected before a semantic verdict or by a non-boolean verdict can remain; explicit semantic rejection and a conclusively invalid origin are conditionally evicted as described above and below. Malformed JSON follows the conditional eviction above. Later eligible requests can invoke the provider again. Previously coerced or filtered cached content cannot be identified from its sanitized representation; source grounding, runner cache authorization and full QG-29 qualification remain open.

**Dependency-runner lifecycle (RELO-W1.5, partial):** The test-only pilot records `responded`, `schema_validated` and `semantically_validated` only after a response is returned, the bounds check passes and the feature-semantic check completes, respectively. A cached response is a response without a new provider call; semantic refusal still records the completed semantic check. Lifecycle-audit write failures propagate and prevent a returned proposal, including when a callback failure would otherwise be caught by the runner. A failed fresh terminal append prevents a new cache write; a failed replay terminal can leave the prior row intact. Authenticated identity, historical repair, production migration and QG-29 qualification remain open.

**Dependency-pilot cache release binding (RELO-W1.5, partial):** `ReleasedResultCache` accepts paired release-recording and origin-verification callbacks. A runner cache without both callbacks is disabled for release lookup and write; it recomputes instead of representing an unverified release. After identity and payload/hash checks, a bound cache verifies the origin before invoking its decoder. The complete cache identity includes the compiler selection identity, and a legacy/unverified or malformed selection cannot opt into released-result reuse. The stored `cached_at` is strict UTC and subject to the shared seven-day AI-result TTL; expired or malformed/future-dated rows are evicted and treated as misses. The dependency pilot serializes only sanitized proposal fields, rechecks the exact decoded payload with the existing bounds, parsing, text-safety and semantic rules, and refuses if revalidation changes those fields. It records a terminal release before the cache write, binding a versioned canonical digest to the serialized payload and complete supplied cache key, and stores the resulting AI run ID. Replay verifies that run's latest terminal and digest with a non-repairing program-scoped ledger read, revalidates the content and records a new release for the replay run. A conclusively invalid origin, including a blank origin, conditionally evicts only the observed row and refuses the invocation; verification errors or invalid verifier results preserve it. A non-repairing preflight reads the ledger before the pilot's first lifecycle write but does not fence later changes. Audit append and cache write are not atomic: an uncertain append propagates without a new cache write, while a later cache-write failure is explicit and can leave an already recorded release or an uncertain committed row. Stored principal equality is still not authentication; current authorization, complete revocation, production migration of all callers and operational qualification remain open.

**Dependency-refusal audit privacy (RELO-W1.5, partial):** The production dependency generator and test-only pilot omit unknown reference values from semantic findings and schema error paths from outbound rejection reasons; the production inbound rejection also omits its schema path. Handled production provider failures and unexpected pilot runner failures record fixed reasons rather than exception text. The existing terminal classifications and finding counts are unchanged. This does not sanitize other logging, other schema-gateway consumers, provider diagnostics or historical records.

**Retained NCFL queue integrity (RELO-W4.11h):** Non-array retained proposal roots and nonobject entries are invalid, not empty queues. Fail before staging/dismissal/import mutation and preserve existing bytes. Absent queues and valid empty arrays remain compatible. Context inspection/manual-diff/apply/batch/synthesis readers use safe CLI parameter errors instead of successful zero-proposal messages; extraction reports failure instead of overwriting damaged retained queues. Pending/manual-only intake and decision-preservation rules remain unchanged; no automatic queue repair or concurrency guarantee is introduced.

Staging and dismissal validate all retained issue queues before changing the selected queue, so observed corruption in another issue cannot cause a partial mutation followed by conflict-index failure. This preflight does not serialize concurrent writers; explicit wholesale-save repair semantics remain unchanged.

**Authoritative pending conflicts (RELO-W4.11i):** Conflict inspection groups validated pending proposals from authoritative issue queues, not the derived conflict index. Missing, corrupt or stale index content cannot omit or fabricate conflicts. Inspection preserves the existing output shape and writes nothing; damaged authoritative queues produce a safe CLI error, including damage outside the selected issue. The derived index remains available for existing compatibility callers; it is not an authority or a concurrency boundary.

**Cooperative queue serialization (RELO-W4.11j):** Staging, status updates, program-wide intake dedupe, explicit saves and index rebuilds share a bounded portalocker lock on the persistent program-scoped `context_proposals/_queue.lock` sidecar. Read/check/mutate/replace/index runs under one acquisition; internal unlocked helpers avoid nested locking. Mutating operations retain strict preflight before sidecar creation and repeat authoritative reads under the lock; explicit wholesale save keeps its existing replacement/repair semantics. Reply intake includes the sidecar in its existing program containment checks. Contention uses existing safe error paths. Inspection does not acquire the lock or write. This serializes cooperative queue writers, not arbitrary editors, read snapshots, authored-context apply transactions or stale wholesale-save merging.

**Retained pinned fact projection (RELO-W2.8g):** Existing fact pin tables retain actual snapshot transaction/valid clocks; member rows retain their captured `superseded_at`. Exact reconstruction joins original retained revisions, restores that captured mutable timestamp and validates program, membership version/count, temporal eligibility and the original v2 content digest. Missing member rows may recover through the compatible-committed-predecessor rule above; missing clocks, damaged member content and incompatible/legacy non-reconstructible pins fail explicitly. Historical drift readers remain compatible. Future-dated supersessions are preserved rather than normalized to absent. No payload copy or new store is introduced.

Ordinary resolution populates the existing `StageContext.fact_snapshot`. Fully-primary report action projection consumes that capture and rejects a missing or foreign-program capture instead of silently reading current facts. Legacy/shadow authored merges, standalone helper compatibility, lookback and other ProgramReality projections remain unchanged. Existing revision/member deletion cascades invalidate affected captures and remove their member metadata. This is not deep object immutability, authenticated capture clocks, new retention entitlement, physical-erasure assurance, coherent cross-store replay or atomic release fencing.

**Unqualified draft evidence capture (RELO-W2.8o):** Actual resolved ordinary report output retains the selected gather manifest once and constructs a content-addressed `RunEvidenceSnapshot` before output-directory creation. It references the original fact pin/content digest and retained transaction/valid clocks, existing report snapshot/config hashes, query declaration triplets, unevaluated fact-revision/entity-ref declarations and the rendered item-ID population. Query membership remains in the referenced gather manifest; it is not the rendered population or an independent completeness denominator. The manifest contains the capture; draft state contains its checksum. Confirm checks both already-captured payloads with its existing single manifest read, rejecting malformed or mismatched declared captures before artifact construction. Historical reads retain v1/absent-capture compatibility; ordinary program-backed confirmation follows the selector-binding extension below. The fixed, digest-bound `unqualified_capture` limitations explicitly exclude qualified source scope, evaluated binding, gather-to-fetch equivalence, authenticated principal, complete effective policy, authorization and sealed nonfact inputs. No new store, accepted-binding path, release gate, dormant-assembly adoption or qualified whole-run snapshot is established.

Saved-query discovery with no usable WIQL retains its `missing_wiql` ERROR query row and empty hash, reports each affected scope as ERROR/PARTIAL and aggregate discovery as PARTIAL, and preserves independent successful scopes and configured explicit refs. Capture construction refuses blank query identity with an explicit instruction to inspect failed gather diagnostics and gather again; it does not omit the failed scope or fabricate a hash. Other hash-present query behavior and persisted capture validation remain unchanged. This corrects failure classification and diagnostics, not failed source acquisition, source completeness or gather qualification.

**ADO discovery pagination admission (RELO-W2.16a, partial):** A saved-query scope requires exactly one typed pagination outcome with an integer count matching the returned IDs, a positive integer page count and a boolean truncation flag. Missing or inconsistent evidence retains returned IDs but marks every affected scope ERROR/PARTIAL and its query row `unverified_pagination`/PARTIAL without claiming a cap or initiating cap recovery. Registry retirement continues only for independently complete scopes; the resulting degraded gather cannot advance latest-FULL. Verified truncated flat outcomes can trigger the partition scan described below; capped link or ambiguous results remain partial as specified in §3. This admission alone does not establish response-parser completeness, historical replay, independent enumeration or operational qualification.

**ADO partition-page integrity (RELO-W2.16b, partial):** Each capped-query scan page requires exactly one typed single-page pagination outcome whose count and truncation flag agree with page length and cap. IDs must be positive integers, strictly increasing above the previous cursor; the existing elapsed-time budget also applies to a short or empty terminal page. A completed scan must include every ID from the original capped result. Invalid or late pages and contradictory membership retain valid observed IDs and prior scope registrations as partial; a scan `QueryError` additionally reports an error without provider text. Independently complete scopes keep their normal retirement behavior, and neither gather path advances latest-FULL for the partial run. A consistent short flat page or an empty flat page after an exact cap multiple remains eligible for completion. These guards alone do not validate WIQL response parsing or rewriting, link-query semantics, independent source completeness or operational qualification.

**Program verdict observation:** `program_verdict.py` adds frozen
`ProgramVerdict`, retained inputs and an observe-mode envelope. Actual
ordinary program-backed output calls the pure full-recompute evaluator
after capture and before artifact writes, retaining it under
`program_verdict_observation` in existing manifest metadata. Reuse the
canonical capture decoder through `validate_run_evidence_snapshot()`;
require the exact rendered snapshot hash and fetched membership. Bind the
retained capture, snapshot and canonical ETAForecast tuple by an input hash.
Sort retained risk- and milestone-diagnostic messages before hashing so
equivalent source-order permutations produce the same observation identity.
Reject nonpositive or non-integer forecast work-item IDs before canonical
ordering, duplicate forecasts, invalid probabilities and naive clocks
explicitly before output writes. Retain foreign/older-target forecasts as
explicit gaps and do not infer current probability/p50 floors from them;
ordinary reports with historical trajectories remain supported.
The observation envelope also retains a canonical verdict-content SHA-256.
New ordinary draft state records the canonical observation-envelope hash.
Confirmation consumes this retained artifact by checking that draft reference,
the input hash, verdict hash, embedded capture and rendered snapshot hash,
program and capture IDs, and the report-health comparison binding. Valid
observations and comparisons are copied to confirmed-manifest metadata without
changing health, gates, forceability or action authority. Legacy drafts lacking
the new observation reference retain their existing confirmation behavior.

Evaluate at the report's selected `ado_data_as_of` normalized to UTC, not
artifact generation time; historical selection is not current clearance.
Preserve Blocked > High > Medium > Unknown > Low > Done across observed
items/dimensions and schedule floors. Nonterminal overdue target/past p50
floors Medium; target day is not overdue; target-bound miss probability
>=0.50 floors Medium and >=0.80 High. Missing forecasts are explicit gaps,
not Low. All capture limitations and unevaluated trust/dependency/validation/
override/contradiction/horizon inputs remain gaps. Confidence NONE,
unknown completion and no validity clearance are intentional. Existing
rendered health, QG/confirmation/AI/action authority and legacy absent-capture
behavior remain unchanged. This is observation-input recomputation, not
qualified whole-ProgramReality replay, incremental invalidation or promoted
consumer migration.

**Report-health observation comparison:** The render stage retains its
already-computed `HealthSummary` for the same invocation. Ordinary
program-backed report output records `report-verdict-comparison.v1` beside
the verdict observation in local manifest metadata: the summary's overall
risk and health state, the observed verdict risk, literal risk-value equality,
and the capture and observation-input hashes. It does not retain summary
prose or reread inputs. Equality, including Unknown-to-Unknown, is not
evidence of completeness, correctness, semantic equivalence or clearance.
Legacy output without an observation remains unchanged. This compares one
report summary only; rendered health, quality gates, confirmation, AI and
action authority do not change.

**First ProgramVerdict consumer (RELO-W4.1, partial):** `load_latest_program_verdict`
reads the newest retained publication manifest for the selected program and
validates the observation's schema, program identity, UTC clock, risk values,
gaps, asks and source references. Fresh cockpit program summary consumes that
snapshot-bound verdict directly when present, including health, schedule risk
and explicit asks/gaps. It does not reread and independently recompute a
competing live risk conclusion. A malformed newest verdict is blocked instead
of falling back to a green calculation; a program with no retained observation
keeps the existing legacy summary compatibility path. Brief, escalation,
review and proposal consumers, shared conflict/override policy, and all-output
parity remain open.

`observe.v2` / `observe-conservative.v2` additionally retain RiskStage's exact
selected risks, assessments, warnings and stale-review IDs in the observation
input hash. Canonical record/assessment ordering supports pure recomputation;
this is not authenticated fact-revision binding or deep immutable capture.
Reuse `risk_register_engine.HIGH_RISK_SCORE_THRESHOLD` (9), also used by
cockpit, and the existing score function. Only active strategic OPEN/
ESCALATED assessed records can establish this High floor. A mitigation plan
is not completed mitigation. Missing nonblank owner or mitigation_due_date
produces one frozen `LeadershipAsk` with the actual missing fields, risk ref,
available owner and matched evidence; no invented edition/issue/date or
persisted `DecisionAsk`. Duplicate/blank IDs and foreign program records
refuse before output. Only one exactly matching assessment revision can
supply evidence; duplicate, missing, differing or unbound assessments remain
explicit gaps. Retain stale/disputed/provisional and load-degradation gaps
without clearing adverse evidence. Absent register input remains unevaluated;
explicit empty input is distinguishable and always coverage-unqualified.
No new reads, rendered asks, publication gates, store writes or authority
promotion are introduced.

Risk-register fact writes now preserve the existing `kind` alongside the
authored YAML row, so newly saved candidate/hygiene records do not reload
through the legacy absent-kind strategic default. Existing stored facts are
not backfilled; this does not certify historical classification or change
cockpit's current eligibility policy. A normal resave can create a new
revision when the prior payload lacked kind; risk identity is unchanged and
there is no historical sweep.

`observe.v3` / `observe-conservative.v3` additionally retain MilestoneStage's
selected records, computed assessments and warnings without new reads.
Canonicalize those tuples in the observation input hash. Match exactly one
assessment by milestone ID; missing/duplicate status context stays unavailable
and orphan assessments remain unbound. Record identity must be nonblank,
unique and in the captured program before output writes. Unlike risk
FactAssessment, MilestoneAssessment has no exact record-revision/clock stamp;
`milestone_inputs_unqualified` remains even for loaded empty sets. Keep
coverage_gap, UNKNOWN and degraded-load diagnostics explicit.

Reuse computed MISSED -> High and AT_RISK -> Medium schedule floors; otherwise
strictly past-target unresolved status floors Medium. Assessed COMPLETED/
DEFERRED is exempt; absent/ambiguous assessment exempts only explicit authored
DEFERRED, not unverified authored completion. Evaluate against selected UTC
data time. Never interpret the existing heuristic slip_probability (including
UNKNOWN's 0.5 placeholder) as a calibrated forecast distribution. No new
trajectory evaluation or duration-criticality inference from critical_path.
Completion validation, confidence and all other qualification limits remain
unchanged; no rendered-health, publication-gate or action migration.

**Source-selector-bound draft evidence (RELO-W2.8u):** Version 2 extends the existing capture with canonical sorted authority-family/effective-mode pairs recorded at actual stage selection, not reconstructed from late output-stage policy reads. Preserve exact legacy/shadow/primary modes for `workitem.state` milestone/dependency consumers and `judgment` risk consumers; repeated selection of one family with conflicting modes fails. Capture admission also rejects repeated family names, including pairs with different modes; valid empty or partial captures remain readable standalone. Direct selector comparison rejects repeated families before reading current policy. Ordinary program-backed confirm requires this v2 capture and exact equality with the current effective selectors, checked both early and again under the archive lock immediately before the confirmed write. Selector drift and old/absent captures require regeneration and review; force cannot bypass either refusal. Historical reads and the explicit lookback path retain their separate compatibility scope. This binds only the selected source modes: it does not seal complete policy, authenticate authority, replay historical modes or establish cross-store atomicity.

**Confirmation evidence commit fence:** Within the archive lock, confirmation holds the existing cooperative capture fence from final evidence revalidation through primary archive promotion. For a selected program, its resources include the fact database when a fact pin is declared and the persisted fact-source state when non-lookback selector comparison applies; the pin path uses the same database authority as the drift gate. When the context is bound or the captured workstream source is non-legacy, also fence the `ProgramReality` reader's fact database, selector, program ledger and shared knowledge root. This includes bound drafts captured with legacy workstreams, whose live selector can change before the lock is acquired. The reader and pin can use different fact databases; promotions sharing a knowledge root can serialize. Bound lookbacks do not gain selector-equality semantics. Unbound legacy or unknown sources retain their narrower historical fence; a pinned fact fence can still trigger the reader's existing fallback when the live source is non-legacy. Cooperating writers cannot change fenced resources between recheck and promotion. Contention refuses before checkpoint or archive mutation, including with force; lock sidecars may remain. Dry-run does not enter this transaction, and the fence is released before subsequent ledger, knowledge and follow-through work. Non-cooperating writers, environment, authored stores, configuration, other draft inputs and post-promotion effects remain unsealed. This does not repair the archive lock or establish complete capture or cross-store consistency (RELO-W2.8r remains open).

**Coherent local evidence capture (RELO-W2.8/W2.8r, 2026-11-21):** Run evidence now binds one program, source-scope declaration, binding set, selector generation and immutable fact/render snapshot. The confirmation reader validates every retained reference and refuses wrong-entity, mixed-family, selector-drift and stale predecessor captures before archive mutation. Capture fences remain cooperative and explicit old-capture compatibility is conservative rather than inferred. This closes local engineering acceptance; it does not authenticate an owner/principal, grant source authority, or qualify nonparticipating writers, external stores or cross-host atomicity.

**Retained fact assessments (RELO-W2.8h):** Selected ordinary report risk/milestone/dependency consumers forward that retained snapshot through the existing ProgramReality loader before projection and assessment. Eligibility requires program-primary mode with no non-primary family overrides; the same conservative rule now governs action capture. Legacy/shadow/mixed programs retain authored merges. Empty captures stay empty, foreign-program captures fail, and eligible resolved report paths cannot silently substitute current facts for a missing capture. The complete captured supporting fact set participates in existing trust/dispute/provisional/evidence assessment; raw record projectors do not replace assessed consumers. Approval-event enrichment is shared consistently between returned family assessments and entity-index views without changing fact IDs/truth rules. Live triage, ledger, knowledge, configuration and other nonfact inputs remain live; whole-ProgramReality or cross-store coherence is not established.

**Active-risk summary attribution (RELO-W2.8p):** Report health and deck risk rows share the existing active-summary priority: ESCALATED before OPEN, descending risk score, then lowercase title, preserving input order for equal keys. Review staleness does not change this published priority. Health truth/dispute/evidence-staleness metadata belongs only to an assessment whose immutable record equals the risk actually named in the summary; missing or different-record assessments cannot supply it. The separate all-assessments unconfirmed-source disclosure remains unchanged. This convergence does not alter other surfaces' priorities, score rules, source authority or snapshot qualification.

**Risk-list review labels (RELO-W0.30a):** Existing risk-list JSON `staleness`, CSV column and human label use `unreviewed` for active open/escalated risks with absent or future authored review dates. Identification dates do not establish review. Valid nonfuture dates retain the existing inclusive 30-day `current` / greater-than-30-day `stale` rule; inactive presentation remains compatible. The string value set expands without changing keys, columns or durable records. Lifecycle attention, scoring, stale counts, fact truth/evidence metadata and review authority remain separate and unchanged; rendering never renews review.

At the existing record parser boundary only, missing required fields, invalid types and invalid datetime/history values reported by `from_json()` are normalized from `KeyError`/`TypeError`/`ValueError` to a generic invalid-record `ValueError`. Filtered reads still validate retained records rather than hiding corruption. This does not add a new schema or swallow unrelated storage/programming failures.

**Dismissal decision integrity (RELO-W4.11g):** Existing NCFL status updates reject foreign embedded program identity and ambiguous IDs without an explicit issue. Dismissal additionally requires pending status: accepted or previously dismissed decisions and their rationale remain unchanged on refusal. The context CLI reports a parameter error before mutation. Explicit issue selection still dismisses its pending proposal, and generic pending-to-accepted transitions remain compatible. No approval/apply/renewal or verified gap-closure authority is added.

Dismissal checks apply to state observed at read time. The existing temp-file/replace writer is not a serialized or conditional read-check-write boundary; concurrent lost-update prevention remains separate work.

**Reply manual-diff baseline (RELO-W4.11f):** A `context_gap_reply` must retain a canonical lowercase `intake-v1:<64 hex>` baseline before manual-diff registry reads. Missing/null/empty/malformed baselines are invalid, not permission to skip concurrency checking. Installed CLI fails without patch output or mutation; valid unchanged replies remain pending/manual-only with unverified-origin warnings, and stale replies still fail. Hashless legacy non-reply behavior remains compatible. No review authority, authored write, renewal or closure is granted.

**Pending context reply intake (RELO-W4.11a):** `vertex context import-reply --edition <id> --issue <n> --source <eml> --gap-fingerprint <id> --solicitation-id <id> [--dry-run]` stages only an origin-unverified, non-batch pending NCFL proposal. Hidden `--programs-root` supports explicit scoped callers. Preserve conflicting proposals and duplicate idempotency; legacy records bind the intake-time baseline without claiming packet-time evidence. Manual diffs allow only `deep_context.why/what/how` beyond existing flat fields, distinguish missing/null/empty, preserve multiline values and reject intervening target changes. The installed intake and solicitation routes skip unrelated telemetry/maintenance/catchup even for help/invalid options; other context commands preserve startup behavior. Dry-run stages nothing. Sender/reference strings are observations, not authentication, approval, review renewal or gap closure; the registry remains manual-diff-only.

**Explicit reply-origin verification (RELO-W4.11z):** New reply intake retains optional immutable `source_sha256`; absent legacy fields are omitted on serialization so existing approval digests remain unchanged. `vertex context verify-reply-origin --edition <id> --issue <n> --proposal-id <id> --reason <text> [--dry-run]` records an independent operator origin check, never exact-change approval. Authorize only an explicit exact principal in the selected program's private `review.yaml` `reply_origin_verifier_principals` string list; missing/empty authorization refuses, malformed lists fail, and reviewer display names grant no entitlement. The strict mode of the existing operator identity capture uses Windows domain-qualified native security-context identity or POSIX effective-user identity; differing principal/host environment overrides cannot impersonate a verifier. Legacy identity-capture callers remain compatible. Local OS attestation is not SSO, provider proof or signed-record tamper protection.

Append a structured frozen `ReplyOriginVerification` to existing `DecisionRecord` history, retaining principal, machine, session, exact source hash, immutable proposal digest and mandatory reason. Keep pending status, non-batch eligibility, original baseline/rationale/conflicts and existing decisions. Preflight before locking and revalidate under the existing queue lock; unchanged replay appends nothing. Legacy hashless replies, absent/edited sources, changed retained payloads, foreign/wrong-issue targets and changed registry baselines cannot be verified. Dry-run and preflight refusals write nothing; this is not atomic protection against uncooperative source/config/registry writers. Subsequent reply acceptance independently rechecks current origin binding, exact source and current verifier authorization, including under the queue lock; generic non-reply acceptance is unchanged. Shared review evidence and manual diffs separately label current verified/unverified origin without rewriting intake history. The verification startup route skips unrelated maintenance/telemetry/catchup. No automatic acceptance, canonical registry writer, send, review renewal or gap-resolution authority is introduced.

**Legacy reply application (RELO-W4.11v):** The older exported `apply_context_gap_answer` helper does not grant registry write authority. Otherwise approved legacy proposals refuse with `ContextGapReplyError` and manual-diff guidance before registry reads, backup/temp creation or replacement. Existing staged/rejected/no-target diagnostics remain. Parser/assembly APIs, pending reply intake and manually reviewed diffs are preserved; refusal neither decides the pending proposal nor renews review or resolves a gap.

**Revision-bound solicitation (RELO-W4.11b):** `vertex context solicit --edition <id> --gap-fingerprint <id> --to <email> [--dry-run]` creates a pending, single-gap packet using existing nudge drafts, cooldown records and the explicit nudge approval index. Bind the selected program/target, typed packet-time baseline and exact EML hash; legacy records retain unknown binding. Selected-root nudge approval and manual mark-sent attestation reject stale/edited/foreign packets and cannot rely on filename-only approval. Routing addresses are not authenticated authority. These offline nudge lifecycle modes skip unrelated startup using actual Click parameter sources, not matching flag-looking option values; other valid nudge modes retain startup. Startup classification uses copied options without filesystem Path conversion; real invocation retains original path validation. Draft/log persistence is not cross-file transactional: a failed append is reported and leaves an unapprovable orphan, never complete success. No automatic approval, delivery, authored-context update, review renewal or gap resolution is authorized.

**Packet-bound pending intake (RELO-W4.11c):** New packet identifiers or any binding metadata require a complete, strictly typed binding and retained exact local draft. Validate program/target/reference, packet bytes and typed packet-time baseline before staging or returning a duplicate; reject drift, tampering, partial/foreign records and boolean version values without downgrade or mutation. Reuse the existing proposal baseline and shared packet validator, preserving genuine legacy intake-only behavior, unchanged replay decisions and conflicting pending answers. No new CLI options or approval-index requirement apply to pending intake. Local consistency is not sender authentication, owner authority or proof of delivery; authored repair, renewal and resolution remain unimplemented.

**Report archive/consumer context (RELO-W0.51):** Archived narrative placeholder reads accept the selected report root; omitted overrides use the selected archive's canonical adjacent reports directory, never ambient checkout reports. Seed/fallback/history/continuation/material-change consumers preserve explicit overrides. Lookback preview uses the combined gate report and passes its selected program root to manifest persistence. Report CLI observability, secondary configuration loads and verbose trusted-baseline reads retain the same selected program context. Both AI synthesis callers bind the selected actual trace file and preserve the selected archive through executive-summary/blurb context and existing program-synthesis assembly; omitted-override calls remain compatible. Dependency-risk scorecards pass the selected archive through the existing breadth-first `ProgramReality` traversal for every visited program. Program-level `m365.artifact_base_url` maps the program publications/output root, so report/confirmation/review card URLs retain edition segments; artifact write locations do not change. Review configured base URLs before operational sends.

**Narrative metric units (RELO-W0.50):** A material numeric/text observation cannot be rendered with an inferred `count` unit when its definition is absent or its unit is blank. Raise existing `ConfigError` with repair guidance, consistent with the registry's required-unit schema. Explicit count/minutes/percent/custom formatting, real zero and unavailable-value placeholders remain compatible. This is not full binding/window/quality/aggregation or historical-comparability qualification.

**Forecast closure membership (RELO-W0.52):** Observed closure velocity counts closure deltas for current workstream members, including completed members without target dates. Unrelated closures do not contribute. Active non-terminal items still determine remaining days, current ETA and unblocked ratio; history, slip and confidence thresholds are unchanged. This corrects an impossible active-only closure count, not forecast calibration or operational accuracy qualification.

**Draft-state reads (RELO-W0.19):** `src/core/draft_artifact_store.py:load_draft_state()` is the shared reader for report resolution, report/diff history and the required confirm adapter. Read the selected existing `.draft.json` directly: only `FileNotFoundError` returns optional absence. IO/access, UTF-8, JSON and non-object failures raise scoped `StateError` with an error class/shape reason and preservation/retry guidance, not raw artifact contents or exception messages. A valid empty object remains `{}`, not absence. Unexpected implementation exceptions propagate. Confirm retains required-state `BadParameter` behavior; report/diff/proposal handlers surface state failures on stderr with exit 2 rather than successful empty comparisons or payloads. No read repairs, recreates or quarantines evidence. This validates the existing object envelope, not a new/deep draft schema or manifest/readiness contract.

**Draft-manifest reads (RELO-W0.20):** `load_draft_manifest()` uses the same object decoder for `.manifest.json`; confirm's identity, AI-safety and readiness readers translate scoped `StateError` to `BadParameter`. A missing manifest remains optional only for metadata projections; identity is required and must be a nonblank string, without coercion or a new ID format. Missing/null metadata and missing/null optional fields remain compatible (lookback writers can emit null metadata). Present non-object metadata or selected fields fail explicitly; valid empty maps remain maps. All confirm manifest projections forward the selected program root. These are read/shape/identity checks, not new gate floors, a deep metadata schema or proof that repeated reads share one immutable transaction snapshot.

**Confirm manifest capture (RELO-W0.23):** `load_confirm_draft_manifest()` reads once and validates the required ID and both optional projections into a frozen/slotted in-memory `ConfirmDraftManifest`, bound to edition, issue and lexical absolute program root. `confirm_issue()` captures before overrides/artifact construction, passes the record to the artifact builder and uses its draft ID for stale-approval comparison. The builder captures once for standalone callers without a supplied record and rejects mismatched scope before other store access. Provisional/final safety and final readiness are deep copies of the captured mappings, not filesystem rereads. Existing standalone loader entry points remain strict and compatible. Confirmed output still receives its existing new manifest ID; no ID-format or approval policy changes. This removes mixed manifest revisions within those fields, not draft/manifest/config/narrative generation skew, concurrent filesystem replacement, a compare-and-swap commit fence or full transaction/recovery qualification.

**Confirm readiness settings (RELO-W0.21):** The local confirm `load_optional_yaml_mapping()` returns `None` only for `FileNotFoundError`, preserves valid empty mappings and raises safe `BadParameter` for IO, UTF-8, YAML or non-mapping failures (including empty/null documents). Read flat-edition configuration first; only actual absence permits program-tree lookup. Program/edition gate enablement remains OR-combined; missing/null optional flags remain false, but present flags must be booleans. A present program `readiness` container must be a mapping. Program snapshot-age precedence and existing integral/numeric-string coercions remain; malformed consumed ages fail rather than select another default. No new age threshold/range or gate policy is introduced. This intentionally changes only the extracted confirm reader's missing-file return from `{}` to `None`; both production callers handle the distinction. Global YAML loaders retain their existing unrelated contracts.

**Configuration inspection (RELO-W0.25/W0.27/W0.29):** Config/KB readers share the additive `yaml_utils.load_yaml_mapping_strict()` adapter, leaving legacy YAML helper contracts unchanged. Its `load_yaml_document_strict()` substrate also supports metric catalogs with bare entry lists. Present non-mapping config documents, including empty/null/falsey YAML, fail; IO, UTF-8, syntax and known constructor/value failures have scoped safe diagnostics, not raw parser excerpts. Schema assessments read directly: only `FileNotFoundError` yields required failure/optional warning, while other read failures are failures. Invalid numeric version conversions are invalid schema assessments, not uncaught exceptions; major/minor version policy is unchanged. Get/set required-file reads and edition resolution translate expected failures to safe CLI `BadParameter`. Validation JSON declares `validation_scope: schema_versions_kb_and_metrics`, bounded `kb_validation` status/detail/document scope and `metric_validation` results. Global `content_validated`/`references_validated` remain false: these checks do not certify all authored context or live bindings. Human output states the same limitation. No inspection repairs or upgrades configuration.

`workspace_paths.is_bare_identifier()` is shared by edition lookup, config program selection and program inventory. It rejects blank/control, path/wildcard and trailing Windows space/dot aliases before path access. This is lexical selector validation, not physical path containment or retirement of legacy/template layout rules.

**Read-only KB validation (RELO-W0.26):** `knowledge_store.parse_knowledge_documents()` contains the existing typed knowledge parser; `load_knowledge()` retains disk/fallback/decryption/cache resolution and delegates to it. `validate_program_kb()` and update preview validate already parsed knowledge/workstream/scorecard documents without temporary YAML copies, serialization or reparsing. Existing schema/reference checks and document-cache deep-copy ownership remain. Referenced KQL uses the selected actual local/shared knowledge context. The `shared_knowledge_cache` argument and explicit `SharedKnowledgeTempCache` API remain for caller compatibility, but validation neither uses nor populates that legacy disk cache; document caching is the supported run-scoped read reuse. Explicit legacy cache operations and approved KB apply still write by design; this does not qualify them as read-only, nor certify full FR-20 coverage.

**Bounded config content/reference validation (RELO-W0.27):** `config validate` runs existing KB schema, charter/RACI/workstream-owner, registry-stakeholder, scorecard/query-workstream and knowledge reference checks for the selected program, whether selected directly or through an edition. Malformed collection/registry entries cannot be silently skipped; only actual optional absence permits default documents. Encrypted-profile and schema-2 people/team adapters remain supported. Any schema/KB failure exits 1; warnings retain exit 0, selection/usage failures exit 2, and unexpected implementation errors propagate. Complete authored-context coverage, dependency-owner resolution, live metric bindings and review-currency qualification remain open under FR-20; W0.29/W0.31 below define the implemented offline subsets. Root CLI config commands bypass unrelated telemetry registration, scheduled DB maintenance and session catchup; explicit set/migrate effects and their existing guards remain in the handlers. No live probes or new validation flag/store are introduced.

**Authored milestone/dependency references (RELO-W0.31):** The existing KB validation and update-preview path additionally validates optional program `milestones.yaml` and local/root `dependencies.yaml` through their canonical parsers. Milestone `owner_alias` resolves against loaded KB people; `linked_workstream_ids` resolve against current/proposed workstreams. Dependency endpoints resolve program directories, workstream IDs and milestone IDs in their respective scopes; referenced milestone documents must exist. Existing duplicate-ID, endpoint-shape and DAG-cycle rules apply. Work-item links receive parser validation only, not offline ADO-existence certification. Optional absence and legacy free-text `key_dependencies` remain compatible. Dependency `owner_alias` has no established cross-program people/stakeholder resolution contract and is deliberately not certified; no owner policy or required-context floor is invented.

**Edition program-reference containment (RELO-W0.28):** Validate raw program references before normalization or joins in existing edition/bundle/report lookup paths. Non-bare, wrong-type or missing required references fail with `ConfigError`; ordinary IDs and sanctioned `template:`/`_templates` layouts retain their existing ownership checks. Reuse the shared bare-identifier rule. This is lexical identity containment, not link/junction or physical-path qualification.

**Offline authored metric bindings (RELO-W0.29):** The existing metric validator exposes `validate_metric_binding_documents()` over authorized parsed metric/query documents, returning frozen scoped errors/warnings and counts without providers, stores or mutation. Config reads the selected workspace's `knowledge/metrics` YAML catalogs, program `kpis.yaml` and effective shared-first/local-fallback `golden_queries.yaml`. A failed shared read cannot select fallback; disappearance of an enumerated catalog is an explicit failure. Existing metric/query parsers and binding rules validate supported references, including metric `comparable_with`; unsupported engines/file-backed queries and unperformed live/persisted checks remain visible warnings. Legacy unbound queries do not require a catalog. JSON reports `scope: offline_metric_query_bindings`, errors/warnings, metric/query/binding counts and `live_validated: false`; read failures have unknown/null counts, not invented zeros. No configured entries yields `not_configured`, not certification. Errors fail validation; warnings do not authorize publish or live binding use.

**Context-review policy (RELO-W0.30):** `FreshnessPolicy.context_review` carries immutable file/entity review rules parsed in the existing freshness engine. `context_review.files.<filename>` and `context_review.entries.<filename>` accept validated `warn_days`/`block_days`; omitted values inherit compatibility defaults or an earlier valid layer. Load defaults, then a present base section, then a present program-local override section. Validate every layer, so a later layer cannot hide an invalid earlier one. Missing override files are optional; present malformed/non-mapping documents, null sections, unknown context rules and incompatible explicit policy-schema versions fail visibly. Legacy override files without an explicit schema version and valid non-context TTL/cadence merging remain compatible. The compiler reads the selected program's existing `freshness_policy.yaml`; no review date is renewed. Local parser imports avoid the policy/config initialization cycle. Source recency, sequential maturity blockers and unknown-review limitations are unchanged; D04/D08 still own lifecycle/qualification decisions.

**Config context-policy admission (RELO-W0.71):** The existing `config validate` command also invokes the same strict base/selected-program freshness loader. Invalid present policy fails overall validation with exit 1 and a bounded `context_review_policy_validation` JSON result and human diagnostic; valid policy or optional missing override preserves existing success behavior. Existing schema/KB/metric results, `validation_scope` and remaining content/reference disclaimers stay unchanged. This validates configured policy, not context review currency, live bindings or a new qualification floor; no provider access or mutation is performed.

**Freshness YAML uniqueness (RELO-W4.12a):** Both base and program-override freshness documents reject recursively duplicated explicit mapping keys before policy merging, including duplicates inside merge-source mappings. Standard aliases/merge precedence and explicit overrides of inherited keys remain supported. A private SafeLoader leaves unrelated YAML consumers unchanged. Missing/read/decode/parse/top-level behavior remains explicit through sanitized `ConfigError`; optional missing overrides stay optional. Actual program-context compilation cannot let a later duplicate hide an invalid blocker value.

Read and parse failures are separated: known YAML-constructor `ValueError` (for example an invalid timestamp) is safely diagnosed, while unexpected implementation errors from the file reader propagate. Failed numeric-string conversion remains an invalid consumed age, including digit characters that Python cannot parse as an integer; it cannot silently select a different age.

```python
def resolve_edition(edition_id, editions_root=None, programs_root=None) -> ResolvedEdition | None
```

1. Globs `programs_root/*/editions/<id>.yaml` → programs-tree lookup; falls back to legacy `editions/<id>.yaml` for backwards compatibility
2. Extracts `program_id` from the resolved YAML; builds paths: `programs/<program_id>/`, `programs/<program_id>/archive/<edition_id>/`, `programs/<program_id>/publications/<edition_id>/`
3. Loads: `program.yaml`, `workstreams.yaml`, `scorecards.yaml` from program dir
4. Parses each into typed models

**Workspace edition identity (RELO-W0.16):** Bare lookup rejects empty/control/path/wildcard identifiers before globbing. More than one canonical match, or more than one template match when canonical lookup is empty, raises `ConfigError` before any edition YAML is read; sorted-first selection is not an ambiguity policy. Canonical `programs/<owner>/editions/<id>.yaml` and `_templates/<owner>/editions/<id>.yaml` must bind their YAML `program_id` to that owning program/template directory before program documents are loaded or publication paths calculated. A matched edition with missing/invalid `program_id` is an error, not the output helper's program-ID fallback. The shared path resolver and output helper enforce this for typed bundle/report consumers. Unique/missing lookup and current canonical-over-template-over-legacy precedence remain compatible. This is not unified root resolution, physical link containment, new production-home approval or removal of implicit template/legacy fallback; those require their own workspace changes.

`workstream_registry.yaml` is an optional adjunct, not part of the typed edition bundle contract yet. It is loaded lazily by report, narrative-stage, and confirm-time workstream-memory flows.

**Area path aggregation:** If `edition.ado.area_paths` set → use directly. Otherwise: filter workstreams by `workstream_filter` (modes: `all`/`include`/`exclude`), collect + sort + deduplicate area paths.

**Config merge:** Edition overrides program defaults field-by-field. Absent
edition fields inherit from the program. Mapping values merge recursively through
`_merge_mapping`; explicit `null` values remain explicit, while list and scalar
values replace the inherited value. The resolved typed models are then built
from the merged documents.

**ADO proposal TTL contract:** `program.yaml -> ado.proposal_ttl_hours` is parsed into the shared ADO config model with a default of `72`. That shared TTL governs `comment`, `vitality_nudge`, and `vitality_tag` proposal expiry when `vertex ado propose` resolves a program/edition.

**Program config fields consumed by the live runtime:** `program.yaml` now also carries `maturity_level` (L0-L4 gating), `communication_plan` (edition cadence and primary-surface selection), `charter` (scope, success criteria, constraints, stakeholder register), `raci` (responsibility mapping used by review/escalation/owner surfaces), `storage_backend` (`file | sqlite` store selection), `catchup` (session-start catchup interval and WorkIQ budgets), `salience` (attention-model tuning and floors), `readiness` (gate enablement and snapshot freshness), `scorecard.include_dependency_risk`, `audit` (retention and archive warning thresholds), and `gather.backend`.

**AI config fields consumed by the live runtime:** `ai.enabled`, deployment/budget settings, `ai.semantic_index`, and `ai.claim_extractor` subfields (`mode`, `calibration_min_confirms`) are now parsed through the governed config surface. Entering production claim-extractor mode is guarded by `vertex config set ai.claim_extractor.mode production` checks rather than direct YAML edits.

**Local semantic index (`src/core/semantic_index.py`):** Retrieval is SQLite FTS5 ranked by BM25 with a deterministic tie order. When FTS5 returns nothing, a token-overlap fallback matches tokens of four or more characters with `rapidfuzz.fuzz.ratio` ≥ 80. There are no embeddings. `rapidfuzz` is pinned at 3.14.6 in the `ai-local` extra; editable install is the only supported install.

**M365 config fields consumed by the live runtime:** `m365.enabled`, `m365.prefer_agency`, optional `m365.workiq_queries`, and optional `m365.icm_incidents_url`. When `m365.icm_incidents_url` is configured, `vertex gather --icm` prefers the direct app-only IcM client (`src/m365/icm_client.py`) and falls back to Agency or Kusto when direct access is unavailable.

#### 10.2.1 Autonomy Ladder (`program.yaml -> maturity_level`)

Vertex uses the L0-L4 Autonomy Ladder below as the canonical meaning of `program.yaml.maturity_level`. L0 is retained as the baseline current state; higher levels describe earned operating envelopes, not permission to bypass deterministic validation or rollback requirements.

| Level | Meaning | System authority | Author role | Promotion gate |
|-------|---------|------------------|-------------|----------------|
| **L0** | Deterministic compiler | Computes, renders, validates | Drives every step | N/A - current baseline |
| **L1** | Advisory detection | Surfaces anomalies and contradictions | Reviews, ignores, or acts | False-positive rate judged acceptable over >=5 sessions |
| **L2** | Proposal staging | Drafts ADO comments, nudges, briefs | Explicitly approves or dismisses each proposal | Prior acceptance rate >= 70% for the action type |
| **L3** | Approved bounded writes | Applies explicitly approved proposals within a defined blast radius | Approves bounded batches, can halt and rollback | Blast radius <= defined bound, rollback path exists, prior acceptance rate >= 90% |
| **L4** | Scheduled low-risk writes | Runs specific low-risk action types on schedule | Receives audit log and can halt at any time | Action type proven at L3 for >=10 cycles and zero contradictions in the prior 5 cycles |

**Approval contract:** L2 and L3 are still author-approved modes; L4 is the first standing-policy mode. No maturity level waives the requirement that external writes pass through deterministic command handlers, record an autonomy-audit entry, and have a documented rollback path.

**Audit invariant:** Every L2+ approval or rejection writes `programs/<prog>/journal/autonomy_audit.jsonl` first and is then projected into `vertex_analytics.sqlite3`. `maturity_level` gates behavior, but the audit and rollback invariants remain unconditional.

#### 10.2.2 Readiness Config Schema (`programs/<prog>/readiness.yaml`)

The readiness engine is defined by `src/core/readiness_engine.py` and configured per program in `programs/<prog>/readiness.yaml`.

**Top-level schema:**

| Field | Type | Notes |
|-------|------|-------|
| `schema_version` | string | Major version `1` is currently supported |
| `snapshot_max_age_days` | int | Optional; defaults to `7` |
| `dimensions` | mapping | Built-in readiness dimensions keyed by dimension id |
| `custom_dimensions` | mapping | Optional additional dimensions keyed by custom id |

At least one dimension must be present across `dimensions` and `custom_dimensions`.

**Built-in dimension ids and default gate bindings:**

| Dimension id | Default name | Default gate |
|--------------|--------------|--------------|
| `slo_definition_complete` | SLO definition complete | `QG-RD1` |
| `dependency_health` | Dependency health | `QG-RD2` |
| `observability_coverage` | Observability coverage | `QG-RD3` |
| `rollback_plan` | Rollback plan | `QG-RD4` |
| `capacity_validation` | Capacity validation | `QG-RD5` |
| `incident_response_owner` | Incident response owner | `QG-RD6` |
| `support_handoff_complete` | Support handoff complete | `QG-RD7` |
| `dora_change_fail_rate` | DORA change fail rate | `QG-RD8` |

Custom dimensions use the same payload shape as built-in dimensions. If a custom dimension omits `gate_id` or supplies a non-`QG-RD-...` gate id, the runtime normalizes it to `QG-RD-<dimension_id>`.

**Per-dimension schema:**

| Field | Type | Notes |
|-------|------|-------|
| `name` | string | Optional; defaults to the built-in label or a humanized custom id |
| `gate_id` | string | Optional; defaults from the built-in map or normalized custom id |
| `source` | mapping | Required |
| `pass_condition` | mapping | Required |

**`source` mapping fields:**

| Field | Type | Notes |
|-------|------|-------|
| `type` | string | Required; supported runtime values are `ado_query`, `kusto_query`, `manual_attestation`, `people_directory`, `dependency_health`, `workstream_risk`, `incident_journal` |
| `query_id` | string | Optional; used by ADO/Kusto-backed dimensions |
| `alias` | string | Optional; used by people-directory backed dimensions |
| `attested_at` | date | Optional manual-attestation date |
| `attested_by` | string | Optional manual-attestation owner |
| `notes` | string | Optional operator note |
| `workstream_id` | string | Optional workstream scoping hint |

**`pass_condition` mapping fields:**

| Field | Type | Notes |
|-------|------|-------|
| `kind` | string | Required; source-specific evaluation mode enforced by `src/core/readiness_engine.py` |
| `allowed_states` | list[string] | Used by ADO state-based checks |
| `operator` | string | Numeric operators supported: `>`, `>=`, `<`, `<=`, `==`, `!=` |
| `threshold` | number | Optional numeric threshold |
| `days` | int | Optional age threshold |
| `result_column` | string | Optional preferred Kusto result column |
| `risk_level` | string | Optional risk threshold parsed through `RiskLevel` |

`vertex readiness fetch` writes the evaluated snapshot to
`programs/<prog>/runtime/readiness_snapshot.yaml` with `schema_version`,
`program_id`, `fetched_at`, `snapshot_max_age_days`, `content_sha256`, and the
ordered `dimensions` payload. Snapshot reads fail closed on unsupported schema
versions or hash mismatches. Program-owned runtime readers and writers resolve
registered T-3 artifacts through `src/core/program_paths.py`; legacy root
locations are read compatibility paths, never competing canonical writers.

`vertex readiness study --evidence <file>` reads a local JSON object with `cycles` and `strata` arrays. Each cycle supplies `cycle_id`, ISO `week_start`, `baseline_minutes`, `assisted_minutes` and Boolean `quality_passed`. It may supply `quality_adjusted_minutes_saved`. Each stratum supplies a unique `stratum_id`, integer `sample_count` and `divergence_count`, and may supply Boolean `reverified_after_pause`. The command skips the usual startup effects and returns JSON with scope `statistical_evaluation`. Exit 0 means the supplied measurements meet the evaluator thresholds, exit 1 reports unmet thresholds and exit 2 reports invalid evidence. Study eligibility, baseline approval and launch qualification remain separate recorded decisions.

**Program-owned adjunct state files:**
1. `programs/<prog>/trusted_baseline.yaml` stores the weekly trusted issue number, baseline history, optional untrusted gap marker, and bridge graduation state used by continuity resolution and `vertex bridge-status`.
2. `programs/<prog>/capability_status.yaml` stores machine-readable completion or deferral state for later-wave external dependencies such as `kusto_activation`, `m365_activation`, and `graph_app_only_auth`; `vertex status`, `vertex fleet`, and `vertex maturity-check` project this state directly.
3. `vertex fleet` (`fleet.py`) now includes three context health columns on each `FleetProgramSummary`: `context_maturity_level` (int, 0–4), `context_invariant_errors` (count of ERROR-severity violations), `context_stale_file_count` (count of non-ok staleness flags). Populated via `load_program_context(raise_on_error=False)` per program. Rendered as a `Context L{level} / {errors} errors / {stale} stale` line in human, Markdown, and CSV formats.
4. `programs/<prog>/journal/autonomy_audit.jsonl` is the durable governance primary for L2+ approvals/rejections, mirrored into `vertex_analytics.sqlite3`.
5. `programs/<prog>/journal/incident_journal.jsonl` is the append-only incident-learning store populated by `vertex gather --icm` and consumed by lookback/history/brief/triage/readiness/decision workflows.
6. `programs/<prog>/_feedback/author_salience.yaml` and `programs/<prog>/_feedback/signal_approval_rules.yaml` store learned-but-governed local feedback policy state.
7. `programs/<prog>/runtime/vertex_analytics.sqlite3` and semantic-index state
   files are maintained by confirm-time projection plus explicit
   `vertex migrate --rebuild-analytics` and `vertex index` operator flows.

#### 10.2.3 Program Directory Taxonomy (`src/core/program_paths.py`)

The program root `programs/<id>/` is partitioned into lifecycle tiers. The single Zone-A source of truth is `src/core/program_paths.py`: `ROOT_ENTRIES` (T-1/T-2/root T-4 files, hidden markers, recognized subdirectories) and `RUNTIME_ARTIFACTS` (the T-3 platform-internal files that live in `runtime/` after Phase 1). `vertex doctor --storage` (DC-01/DC-02/DC-03, `storage_checks.py`) enforces this taxonomy; `scripts/program_inventory.py` reports it. The tier table and per-file rules below are the complete public delete-safety contract for this taxonomy.

**Read-only inventory containment (RELO-W0.22):** The existing inventory script imports the shared lightweight program-root authority. Its JSON `scope` declares root metadata, independent registered legacy/canonical runtime locations, optional recursive sizing, no content reads, no atomic snapshot and no cleanup authority. Canonical-only stores are included in `runtime_artifacts`; duplicate locations and wrong-kind stores are findings, not proof of duplication or permission to remove either copy. Recognized names with wrong kinds and unrecognized tool markers cannot be clean. Only bare program selectors are accepted. Non-following metadata checks reject links/reparse points at declared ancestors, program paths and scanned entries; recursive directory enumeration is explicit rather than glob-based. Expected metadata/enumeration/input failures produce stderr and exit 2 with no successful partial report or raw exception details. Missing programs or findings retain exit 1; clean declared-scope reports exit 0. Root-only mode does not inventory arbitrary nested content, and recursive sizes are not content identity, a database-consistent backup or a concurrency-safe cleanup plan. Workspace/agent-state/ownership/exposure inventory and physical-containment qualification remain separate.

**Authored metadata classification (RELO-W0.32):** Inventory `authored_entries` recognizes exact T-1/T-2 root entries from the existing taxonomy. A recognized directory does not classify its descendants: discovered authored descendants without exact registry coverage remain explicitly unclassified and make recursive inventory exit 1. Scope and recognized/unclassified counts describe only assessed metadata. Root-only mode does not enumerate authored descendants and explicitly discloses that exclusion. Expected metadata/enumeration failures retain exit 2 without partial stdout; classification never reads content, hashes files, opens databases, calls providers or writes state. This is bounded inventory visibility, not context review-currency, complete authored-manifest coverage or cleanup authority.

**Operator overrides (RELO-W0.32a):** Recursive authored metadata also recognizes direct canonical issue override files under the existing T-6 `overrides/` directory. Recognition concerns the existing issue filename contract and regular-file metadata only, not YAML validity or individual ownership. Noncanonical files and nested descendants remain unclassified; recognized overrides alone do not make a clean report dirty. Root-only mode excludes these descendants. No content reads, review/consumer coverage, cleanup/disclosure approval or new taxonomy is implied.

**Authored review-rule coverage (RELO-W4.11y):** Inventory joins discovered authored-file metadata to the existing compatibility review rules and canonical taxonomy. Each file has an existing rule reference or an explicit unassessed/unclassified disposition; a recognized directory is not a reviewed document. Unenumerated shared, entity and field domains remain explicitly unassessed, not a manufactured complete denominator. Unknown content is retained without parsing arbitrary YAML, owners or dates. Existing knowledge-root precedence, containment failures, output/exit semantics, freshness thresholds and publish gates remain unchanged. This read-only coverage projection does not establish review currency, authenticated resolution, context completeness or permission to delete.

| Tier | What lives here | Lifecycle | Operator-editable? | Delete-safe? |
|------|-----------------|-----------|--------------------|--------------|
| **T-1** | Authored config (`program.yaml`, `workstreams.yaml`, `scorecards.yaml`, `editorial_rules.yaml`, `review.yaml`, `chapter_contract.yaml`, `slice_contracts.yaml`, `source_contracts.yaml`, `source_waivers.yaml`, `kpi`/`backfill`/`escalation_rules.yaml`, `ado_comment_template.md`) + `editions/`, `knowledge/` | Stable, operator-owned | Yes | No — operator data |
| **T-2** | Mutable program state (`baseline.yaml`, `trusted_baseline.yaml`, `decisions.yaml`, `assumptions.yaml`, `dependencies.yaml`, `risk_register.yaml`, `milestones.yaml`, `manual_metrics.yaml`, `readiness.yaml`, `earned_autonomy_state.yaml`, `capability_status.yaml`, `fact_store_sor.yaml`, `workstream_registry.yaml`) | Operator + platform written | Sometimes | No — re-derivation cost varies; some is unrecoverable operator judgement |
| **T-3** | Platform-internal runtime files in `runtime/`: `gather_state.json` (T-3b), `run_telemetry.jsonl` (T-3a), `dedup_drop_log.jsonl` (T-3a), `vertex_analytics.sqlite3` (T-3b, **checkpointed** — rebuild not lossless per A-11), `readiness_snapshot.yaml` (T-3a), `m365_registry.yaml` (T-3b, **checkpointed** — `pm_confirmed`), `channel_registry.sqlite3` (T-3b, **checkpointed** — `pm_confirmed`) | Regenerated by the owning command (`gather`, readiness fetch, analytics rebuild, registry/discovery) | No | T-3a delete-safe (regenerated with re-fetch cost); T-3b NOT delete-safe without checkpoint/backup (G-5) |
| **T-4** | Root append-only/proof logs: `platform_proof_log.yaml` (root, **not** `runtime/`), `chronicle.jsonl`, `external_dependencies.jsonl`, `migration_log.jsonl`; `journal/`, `journal_archive/`, `ledger/`, `trajectories/`, `changelog/` | Grow-only, platform-owned | No | No — append-only evidence/audit (durability of `platform_proof_log.yaml` is open under A-10/OQ-7) |
| **T-5** | Outputs: `publications/`, `archive/` | Per-edition render + archived render | No (rendered) | Rendered outputs are reproducible; `archive/` is the confirmed-issue ledger — not delete-safe |
| **T-6** | Operational: `narratives/`, `summaries/`, `nudge/`, `overrides/`, `checkpoints/`, `metrics/`, `backfill/`, `gold_corpus/` | Rolling/operational | No (machine); `overrides/` is operator-controlled | Mostly reproducible; `checkpoints/` + `gold_corpus/` have their own retention (see below) |
| **T-7** | Feedback: `_feedback/` (learned-but-governed policy: `author_salience.yaml`, `signal_approval_rules.yaml`, `claim_extraction_calibration.jsonl`) | Learned state | No (governed) | Not delete-safe — learned policy (R-5; 10+ readers) |
| **T-8** | Docs/research: `docs/` (one-time human documents), `_spike/` (research scratch) | One-time / ephemeral | Yes (`docs/`, `_spike/`) | `docs/` is human record (not delete-safe without review); `_spike/` is clutter-candidate (>50 files → DC-01-b prune) |

**T-3-class sidecars (`_state/`, `_alerts/`):** lazily created by the platform; may not appear in a fresh inventory. Classified T-3-class (not T-7): their contents are platform-read runtime state, distinct from the governed `_feedback/` policy store.

**Per-file delete-safety:** T-3a files (`run_telemetry`, `dedup_drop_log`, `readiness_snapshot`) are safe to delete but regenerated only by their owning command — deleting `readiness_snapshot.yaml` blocks readiness-gated `confirm` flows until `vertex readiness fetch` refreshes it (A-8). T-3b files (`gather_state`, `vertex_analytics`, `m365_registry`, `channel_registry`) are NOT delete-safe: the registry marks them `checkpointed=True` so Phase 1 migration and checkpoint/backup treat them as protected state (G-5 zero silent data loss).

**Runtime path API (R-14):** every runtime artifact has a **canonical write getter** (`get_*_path` — `runtime/<file>` after Phase 1-B; no legacy fallback) and a **transitional read resolver** (`resolve_*_path_for_read` — canonical-first, legacy fallback during the compatibility window). Writers must use the canonical getter; using a fallback resolver for writes creates split-brain state. The R-1a architecture-fitness test (`tests/contracts/test_runtime_path_construction.py`) bans inline construction of any runtime filename outside `program_paths.py`.

**Runtime migration script:** `scripts/migrate_runtime_dir.py` is a dry run unless `--execute` is given, including `--rollback`: `--rollback` alone lists the reversal, and `--rollback --execute [--force]` performs it. Migration aborts for a program when a non-SQLite legacy file already has a destination in `runtime/`; it does not overwrite it.

**`platform_proof_log.yaml`** is T-4 at root (NOT in `runtime/` — purgeable `runtime/` would risk durable proof evidence). Atomic-write/rotation durability is open work under A-10/OQ-7.

**`journal_archive/` — Reserved.** Reserved for future monthly journal rotation. The monthly archival strategy (threshold, tooling, operator confirm) is deferred to a dedicated spec when `journal/` size becomes operationally significant. It is a recognized root directory (in `ROOT_ENTRIES`, T-4) so `vertex doctor` DC-01-c does not flag it as unrecognized, but no platform code reads from or writes to it today.

### 10.3 Bundle Loading (`src/core/config_loader.py`)

`load_bundle(edition_name)` dispatches to `config_loader_v2.load_edition_bundle()`. The V1 `reports/` fallback is removed (V2.3 sunset). Returns `ReportBundle`:

| Field | Type |
|-------|------|
| `config` | `ReportConfig` |
| `editorial_rules` | `EditorialRules` |
| `review` | `ReviewSettings` |
| `program_context` | `NarrativeProgramContext \| None` |
| `program` | `Program` |
| `template_contract` | `TemplateContract \| None` |
| `slice_contracts` | `tuple[SliceContract, ...] \| None` |
| `program_id` | `str \| None` |
| `chapter_namespace` | `str \| None` |
| `chapter_contract` | `ChapterContract \| None` |
| `persona_registry` | `PersonaRegistry \| None` |

Persona cross-scope checks may set `whole_words` and `skip_bullet_label`; both default off. Whole-word matching uses Unicode word boundaries, and `skip_bullet_label` removes only a bullet beginning with that explicit label, not plain bullets under a heading.

**Latest-FULL admission (RELO-W2.4d):** The latest-FULL reader reuses committed-candidate status/program/run/schema/hash admission for pointer and scan paths. Invalid explicit selected evidence fails; ordinary noncommitted scan entries remain excluded. Existing malformed/missing-pointer recovery, FULL filtering, ordering and query-less historical compatibility remain unchanged. A failed run cannot masquerade as a newer FULL capture to invalidate a confirmation pin; this is not complete source enumeration.

**Report risk-review labels (RELO-W0.30b):** Report summary reuses the risk-list review label for active entries and shows absent/future reviews as unreviewed, not current. Existing engine-derived stale counts remain unchanged; simultaneous unreviewed/stale counts explicitly may overlap. Valid reviewed wording, empty/error handling, ordering and selected-risk attribution remain compatible. No review renewal or engine/threshold change occurs.

**History gate admission (RELO-W0.15p):** Recognized archived-manifest `qg_results` objects require actual JSON boolean values before history constructor fallback. Invalid maps fail with safe `BadParameter` and no history payload, never coercion to pass. Existing absent/null/empty and malformed-JSON tolerance remain; no gate-ID whitelist or publication policy changes.

**Direct KPI signal units (RELO-W3.5q):** Direct KPI signal metadata retains the exact optional authored query unit, matching UIL extraction. Missing units remain absent values; no normalization or definition-based default occurs. Projection's existing query/definition agreement is unchanged. Observation/history unit persistence, duplicate/correction/compaction semantics and historical comparability remain separate, not qualified by this propagation.

### 10.4 Knowledge Store (`src/core/knowledge_store.py`)

```python
def load_knowledge(knowledge_root, fallback_root=None) -> KnowledgeStore
def load_program_knowledge(program_id, ...) -> KnowledgeStore
def validate_knowledge(store, *, known_program_ids=()) -> None
```

Resolution: `knowledge/` (shared root) → `programs/<prog>/knowledge/` (fallback). Validates referential integrity: team_ids, alias refs, workstream_ids, program refs.
Validation raises `ValueError` with the collected problems; a successful call
returns `None`. `load_knowledge` invokes validation before returning the store.

**KB preview baseline (RELO-W4.11d):** Each `KbFileChange` captures required `before_exists` with its retained `before_text`. `preflight_kb_update(preview)` checks all local targets' existence/content before any directory, file write or success audit; changes, disappearance, newly appeared files or unreadable targets raise existing `StateError` with safe target/regenerate-and-review guidance. Empty existing files are not missing files. Direct apply repeats the preflight; mixed shared-factual commands preflight before shared writes and expose failure through existing `typer.BadParameter`/exit 2. Shared-only behavior and review authority are unchanged. This is not locking or atomic multi-store application: a later race may leave shared effects committed while local revalidation rejects.

**Canonical KB workstream repair (RELO-W4.11u):** After whole-plan baseline preflight, validated KB apply routes changed workstreams documents once through `save_workstreams_document`, preserving preview bytes while synchronizing retained workstream facts. Current-context and resolved-edition readers therefore observe applied owner set/clear corrections without a later gather or authored fallback override. Other document writers, shared-registry fencing, review dates and history remain unchanged; completion audit follows successful saves. Saver/sync failure cannot produce KB success, but may leave prior effects; no atomic multi-store rollback or authenticated gap-closure claim is made.

**Workstream DB authority on save (RELO-W4.11u containment):** `save_workstreams_document` uses configured `VERTEX_DB_PATH` authority when present; direct external-workspace workstream saves no longer split retained facts into `programs_root.parent/<program>/vertex.sqlite3`. The synchronized `signal_sources.teams_meeting_series` payload, including resolved `series_id` values, therefore reaches the same canonical store used by ProgramReality and gather-channel diagnostics. Without configured DB authority, existing sandbox/default resolution remains unchanged.

**HTML context replies (RELO-W4.11e):** Single-part and multipart HTML-only replies reuse the existing `normalize_html_to_text` extraction, retaining paragraph/division/break boundaries so reference lines and answers match equivalent plaintext. Reference matching, packet association, foreign/ambiguous rejection and dry-run nonmutation remain unchanged. Accepted imports are pending/manual-only proposals, not approval, context application, review renewal or gap closure. Existing normalizer limits apply; this is not browser rendering.

**People/Team/Program-Affiliation Registry:** Uses `EntityRegistry`-integrated typed files (`entities.yaml` schema 2.0, `people_directory.yaml`/`teams.yaml` schema 2.0, `memberships.yaml`/`delegations.yaml` schema 1.0), a workspace-global fenced-lease staged-transaction writer, and a field-level append-only change journal. Ordinary release retains an owner-free released row and advances its fencing token; acquisition and force-release continue the retained sequence. Released rows read as no held lease. Stale same-owner handles cannot renew or release a successor, and prepared transactions with a superseded token are refused at the existing pre-replacement check. Previously deleted history cannot be reconstructed, older writers can still delete it, and registry backups exclude the lease database; cutover and recovery cannot assume fencing continuity. Same-principal takeover, check-to-replacement races and cross-store atomicity remain unqualified. Reads use typed query functions (`src/core/people_query.py`: `find_person`, `find_team`, `team_members`, `search_people`, `list_stale_people`, `list_conflicts`, `find_registry_program_affiliations`), not a single compiled read-model class. `ProgramReality` loads `EntityRegistry` directly for entity resolution. `load_people_directory`/`load_teams`/`load_entities_document`/`read_all_memberships` support scoped/lazy per-program loading. The supported scale contract is **1,000 people / 100 teams / 20 programs**, with a 10-second full-doctor budget enforced by `tests/perf/test_people_registry_scale.py::test_registry_scale_envelope_full_doctor_current_scale`; this is not a statement of deployment population or measured latency. The 10,000-person/2,000-team/100-program target is a future scale profile, not a currently-met commitment; its scale-envelope tests remain `xfail(strict=False)`. `DIR-*` doctor checks cover schema/integrity, freshness, lifecycle, shadow-file hygiene, provider health, audience scope, cache, and manifest integrity. Program-local `people_directory.yaml`/`teams.yaml`/`entities.yaml` records are cleared after migration into the shared root and detected if retained. DIR-08A/08B enforce the workspace-global PII policy: 365-day retention, `sensitive_only`-required/`all`-recommended encryption, and a required reveal-authorization allowlist. DIR-08A checks structure; DIR-08B compares actual with required encryption. Deployment posture and exceptions belong in private governance records. Synthetic example templates at `knowledge/*.example.yaml` illustrate the schema. Persistence remains YAML-authoritative for v1; re-evaluation is evidence-gated, not an immediate SQLite migration.

**Registry lease and recovery containment:** Current writers refuse a second live acquisition, even by the same principal, and refuse renewal once the persisted lease expires. Both registry commit paths check the persisted owner, token and expiry before checkpointing, before each factual replacement and before manifest publication. A valid renewal extends the persisted expiry even when the prepared handle contains an earlier expiry. If a check fails after replacement, the PREPARED state remains for recovery. Recovery of existing shared-file PREPARED records limits replacement candidates to their recorded transaction paths, not all manifest hashes; synthetic single-file records retain their original format. These checks are not atomic with replacement; recovery against successor writers, force release, deleted fencing history, older writers, arbitrary editors and cross-store races remains unqualified.

**Demand-driven freshness/enrichment cadence:** `src/core/people_enrichment.py` (Zone A) selects a field only when its person is a stakeholder in a program's current committed state and the field is stale (past `freshness_policy.yaml`'s `people_registry.stale_after_days`, default 90) or was never verified and is empty. `vertex kb people enrich` (Zone C orchestration) asks WorkIQ one targeted question per candidate, capped per run, and records answers as `pending` events in `programs/<id>/_quality/people_enrichment_candidates.jsonl` — never auto-applied. `enrichment-list`/`enrichment-resolve --decision accept|reject` support human review; only `accept --apply` writes through the staged `apply_shared_registry_patch` writer. The trigger is event-driven: `freshness_policy.yaml`'s `people_registry.enrichment_trigger` (`nudge_run_every`/`report_run_every`, default 5/3) ticks a counter on each completed nudge or report run and raises a between-runs alert at the threshold, using the same no-daemon mechanism as `gather`/`confirm`/`doctor`. `report.py` never calls WorkIQ inline (INV-ADF-2). Provider permission and verification failures do not establish successful enrichment.

**Shared entity read cost (RELO-W0.7b):** Cold/stale registry-cache construction and the shared doctor snapshot each decode the authoritative entity document once through the existing typed payload validation; a fresh cache does not decode it. Strict loader rejection, missing/versionless compatibility, preloaded-data precedence, checksum/version/order identity and freshness remain unchanged. This introduces no cross-call memoization or writer-fencing change and does not qualify the separate cold-compile budget or future fleet profile.

**Shared doctor construction (RELO-W0.7c):** Within one doctor invocation, successful immutable shared knowledge compilation is reused by resolved document paths. Per-program validation and local EngMS pages remain fresh; externally referenced KQL remains freshly read. Shared failures are not cached as success, independent mutable-document reads retain deepcopy isolation, and new doctor invocations see edits. The schema-2 compatibility bridge indexes ACTIVE memberships once in input order, preserving duplicates, last-team-ID precedence, unknown-team omission and existing date non-filtering. No persistent cache, writer or diagnostic contract changes. Synthetic 10,000-person/2,000-team/100-program doctor improves from 105.166s to 69.951s (33.48%); this does not meet the unchanged 10s target or qualify the separate 2.5s traced cold target.

**Revalidated typed doctor reads (RELO-W0.7d):** Existing path loaders delegate to canonical captured-text adapters with unchanged parsing, error and clock semantics. Doctor's DIR05/shared snapshot/DIR03 consumers reread authoritative people/teams text at their existing positions; equal content reuses independently deepcopied successful results. Changed content parses exactly that captured text, avoiding fingerprint/read ABA mismatch; missing/error input is not converted to success. Legacy-email timestamp synthesis bypasses reuse. Local shadows, bridge/entity/membership reads and standalone queries remain fresh. Stale-query loader callback preserves calculation-time-before-loader-time ordering. Same synthetic large doctor fixture improves 71.040s to 59.570s (16.15%) with canonical people decodes4-to2 and exact check/detail/order parity; fixed cold2.5s/doctor10s targets remain unmet.

**Retained risk history (RELO-W4.3a):** Existing risk engine projects frozen archive occurrences from selected-program one-level `.archive/risk_register` writer pairs: manifest schema `"1"` and archive schema `"1.0"`. It validates contained sibling paths, selected program, time/reason/count/unique row membership, summary identity and raw-row content hash before existing risk parsing. Writer and reader share the exact sorted compact JSON/default-str SHA256 helper, preserving Unicode encoding/list order. Occurrences are not merged or reintroduced into current risk truth. `risks history` combines this read projection with separately labeled journal events; unfiltered journal aggregation validates selected-program containment before checking journal existence and parses without quarantine/repair, while existing string-filter API recovery behavior remains compatible. No new writable store, archive selection, identity migration or lifecycle authority.

### 10.5 Editorial Rules

`programs/<prog>/editorial_rules.yaml`:

```yaml
banned_phrases: [...]           # Forbidden in all rendered content
banned_openings: [...]          # Forbidden sentence starters
verbosity:
  workstream_blurb_max_sentences: 4
  workstream_blurb_max_words: 90
  exec_bullet_max_words: 25
  exec_max_bullets: 3
  scorecard_summary_max_sentences: 3
stale_warn_days: 14
stale_block_days: 30
```

`schema_version`, `stale_warn_days` and `stale_block_days` are required and
missing direct-key input raises rather than receiving implicit defaults.
`load_editorial_rules_for_program` translates supported missing-file and
selected-program load failures into `ConfigError`; `banned_phrases`,
`banned_openings` and absent optional verbosity fields retain their documented
defaults.

### 10.6 Contract Files

| File | Purpose |
|------|---------|
| `template_contract.yaml` | Section ordering per edition family; `families.<name>.order[]`, `.mandatory[]`, `.optional[]`, `.rules` |
| `slice_contracts.yaml` | Per-dimension: source_of_truth, ADO assignment, freshness SLAs, degradation templates. Schema `1.1` (backward-compatible with `1.0`, complete as of 2026-07-22 — §11.3) adds `workstream_id`, per-binding query-consumption `mode`, `workstream_ids[]`/`lane_ids[]` attribution, and a closed filter-operator set; see §11.3 |
| `chapter_contract.yaml` | Chapter grouping: chapter definitions → sections → dimensions; used by continuity layout |

`programs/<program>/kpis.yaml` is the authoritative KPI-to-chapter binding surface via each `KustoQuery.chapter` value. `chapter_contract.yaml` governs continuity-layout grouping/visibility for chapter-based rendering, and contract checks validate those references against the canonical configured dimensions and workstream surfaces.

### 10.7 Edition YAML Schema

All editions carry `schema_version: "2.0"`. Required fields: `id`, `program_id`,
`name`, `type`, `altitude`, `cadence`. Key optional fields: `layout_mode`
(default `"dashboard"`), `scorecard_sort` (default `"risk_desc"`), `ado`
overrides, `ai` overrides, `distribution`, `brand_name`, `cadence_note`,
`forecast_enabled`, `workstream_filter`.

**Generated config reference:** The complete required/defaulted field inventory
for `Program`, `EditionConfig`, `ADOConfig`, `AIConfig`, `KustoConfig`,
`M365Config`, `WorkIQRetrievalConfig` and `GatherActivationConfig` is generated
from the live dataclasses in
[`tests/contracts/spec_reference_snapshot.md`](../tests/contracts/spec_reference_snapshot.md#typed-config-reference).
Regenerate with `python scripts/generate_spec_references.py`; do not hand-edit
that table. This reference complements, rather than replaces, the behavioral
schema notes below.

**KPI chart selection (`kpi_charts`, RELO-W3.5):** optional `list[str]` of program KPI ids. Selected KPI charts are appended after golden queries in declared order. A duplicate id, an id colliding with a golden query, an unknown id or a non-string entry raises `ConfigError` at load time. Absent or empty selects no KPI charts.

`chapter_contract.yaml` `include_in` accepts `[detailed, focused, deck, condensed, lookback]`; `nudge`-type editions bypass `chapter_contract.yaml` entirely.

`template_contract.yaml` family `allowed` values accept `[detailed, focused, deck, condensed, lookback, nudge]`.

**Nudge-type edition additional fields:**

| Field | Level | Default | Description |
|-------|-------|---------|-------------|
| `brand_label` | top-level | `"ADO Hygiene"` | Brand name used in email subject and header labels |
| `send_day` | top-level | (none) | Target day of week for sending (`monday`–`friday`); validated by `doctor` as a valid weekday |
| `send_time_local` | top-level | (none) | Local time for delivery, `HH:MM` format |
| `timezone` | top-level | (none) | IANA timezone string, e.g. `America/Los_Angeles` |
| `hygiene.stale_business_days` | hygiene | `3` | Business-day staleness threshold for flagging items |
| `hygiene.comment_window_days` | hygiene | `14` | Days within which a comment counts as “recent” for `recent_comment` field checks |
| `hygiene.deadline_offset_days` | hygiene | `1` | How many days from run-time to set the action-needed deadline date |
| `hygiene.cooldown_days` | hygiene | `14` | Minimum days before re-nudging the same owner on the same item |
| `hygiene.per_owner_dedup` | hygiene | `false` | Suppress duplicate item rows across owner emails |
| `hygiene.consolidated_email` | hygiene | `false` | Send one consolidated EML to all owners instead of per-owner emails |
| `hygiene.coverage_alert_threshold` | hygiene | `0.6` | Minimum field-population ratio before a coverage alert fires |
| `hygiene.workstream_coverage_alerts` | hygiene | `true` | Whether to compute per-workstream coverage alerts |
| `hygiene.required_fields` | hygiene | see code | List of ADO fields that must be populated (`assigned_to`, `target_date`, `description`, `risk_assessment`, `recent_comment`) |
| `hygiene.sub_program_filter` | hygiene | (none) | Restrict scope to workstreams with matching `sub_program_id` |
| `hygiene.include_children` | hygiene | `false` | Include child work items (Tasks, Bug) in field-quality checks |
| `hygiene.min_ado_count` | hygiene | `1` | Minimum number of active ADO items in a workstream before coverage alerts fire |

**Full-hygiene-type edition additional fields (`full_hygiene:` block):**

The canonical config is a data-driven `sections:` list. Each `NudgeSectionSpec` declares its own `id`, `title`, `letter`, `stale_business_days`, `template`, and a `criteria` block (`source` ∈ `registry` | `tag` | `area_path`, plus `tags` / `area_path_filter` / `required_tags` as the source requires). There is no fixed section count or hardcoded program-specific model.

| Field | Default | Description |
|-------|---------|-------------|
| `sections` | (required) | Ordered list of `NudgeSectionSpec`; sections deduplicate earlier→later. Each section: `criteria.source` `registry`/`tag`/`area_path`, per-section `stale_business_days`, `template`, `letter` |
| `recipient` | (required) | Alias or email for the consolidated heat-map email (resolved via the shared people directory; `example.com` addresses are rejected) |
| `cooldown_days` | per-edition `full_hygiene.cooldown_days` (schema 2.1 canonical; `hygiene.cooldown_days` fallback-only) | Per-item nudge cooldown (minimum across matching sections), anchored to attested send |
| `comment_fetch_limit` | `100` | Max work items whose comments are fetched per run; overflow renders as tri-state `None` ("not evaluated") |
| `comment_window_days` | `7` | Days within which a comment counts as "recent" for `has_recent_comment` signal |
| `compress_titles_with_ai` | `false` | Enable AI-powered title compression; falls back to word-boundary truncation |
| `status_keywords` | see code | Keywords that must appear in a recent comment to set `comment_has_status_keyword` |
| `risk_on_track_values` | `["On Track", "on track"]` | Risk-assessment field values that count as "on track" (suppresses `has_risk_reason` check) |
| `brand_label` | `"ADO Hygiene"` | Brand name used in the heat-map email subject and header |

> **Legacy backwards-compat shim (deprecated).** Editions may still use `section_a_tag`/`ramp_p1_tag`/`post_ramp_tag`, `stale_business_days.section_a/b/c`, and `area_paths`; `_parse_legacy_shim` (`src/core/nudge_config.py`) translates these into the equivalent three-section `sections:` list and emits a `DeprecationWarning`. New editions should use `sections:` directly. Existing production editions have been migrated to the canonical form.

**Shared ADO config fields:** `organization`, `project`, `area_paths`, `work_item_types`, `excluded_states`, `date_window_days`, `api_timeout_seconds`, optional `proposal_ttl_hours`.

For query-backed runtime state, `programs/<prog>/gather_state.json` is the source of truth for per-query freshness/variance telemetry and operator-visible execution history across Kusto, WIQL, ADO analytics, sprint, pipeline, PR, and dependency surfaces. `kpis.yaml` remains authored config and is never mutated by gather.

**Proposal TTL precedence:**
1. `program.yaml -> ado.proposal_ttl_hours` sets the default expiry for comment and vitality proposals.
2. `programs/<prog>/ado_field_map.yaml -> proposal_ttl_hours` overrides the shared default for `field` proposals only.
3. If neither value is present, the expiry default remains `72` hours.

---

### 10.7a Chart Configuration Fields

Chart-related fields on `KustoQuery` (edition `queries` list):

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `chart_renderer_id` | `str \| None` | `None` | Registered renderer ID (`namespace::name`). Required when `chart_config` is set. |
| `chart_config` | `dict \| None` | `None` | Renderer-specific chart configuration. Activates the registry pipeline. |
| `chart_cache_ttl_hours` | `int` | `26` | Positive per-query cache TTL in hours. |
| `chart_blocks_publish` | `bool` | `False` | When true, degraded chart data with missing, invalid, future or expired capture time blocks publish (QG-22). |
| `attachment` | `AttachmentConfig \| None` | `None` | Routes chart to a workstream or exec summary. |
| `fallback_on_empty_rows` | `bool` | `True` | When false, empty Kusto result renders a placeholder PNG. |

Golden, KPI, inline program and report query loading reject non-boolean
`chart_blocks_publish` and non-positive or non-integer `chart_cache_ttl_hours`
with `ConfigError`; omitted fields retain the defaults above. Inline program
queries preserve those two values in their parsed `KustoQuery`. Effective
inline edition query policies are validated even when golden queries replace
them, including when Kusto or charts are disabled.

KPI charts selected by edition `kpi_charts` use the KPI's `chart_cache_ttl_hours` (default `26`); a KPI with `required: true` sets `chart_blocks_publish` and therefore joins QG-22. Offline report runs render selected KPI charts as degraded `Unavailable` sections that do not gate publish. KPI renderer fields are not yet carried through, so selected KPI charts render as `chart_image`.

The separate lookback path evaluates offline chart gates when explicit chart settings are enabled; online lookback does not yet build selected KPI sections or evaluate chart gates.

When Kusto and charts are enabled, report configuration rejects an inline
publish-blocking chart that would otherwise be replaced by selected golden
queries. The operator must resolve that conflict; query-selection semantics
and the remaining chart-field propagation are not changed.

`AttachmentConfig` fields: `target` (workstream ID or `"exec_summary"`), `position` (`"after"`, default), `fallback` (`"standalone"`, default).

Edition-level chart settings (`KustoQuerySettings` / `ChartEditionSettings`):

| Field | Description |
|-------|-------------|
| `chart.enabled` | Edition switch; `false` disables chart rendering and gates. `VERTEX_CHARTS=0` disables them globally and is read on module import. Disabled charts render scrubbed tables and skip renderer discovery. |
| `chart.renderer_modules` | Parsed extension hook for future module-based chart registration. Current runtime behavior is built-in auto-discovery from `src/core/charts/*`; this field is not yet merged into the default registry. |

### 10.8 Program home ownership, identity and migration

Normative ownership target for program homes (PRD §9 RVX-FR-01/02/19). This is an ownership contract, not a move command; authored paths stay relative to the program and no `config/content/state` rename is required.

**Ownership.** Operating programs use the repository-backed homes in §10.2; new homes follow `validate_new_programs_root` (outside every Git checkout unless an owner decision admits a specific in-repository program). The checkout's tracked content is limited to GitHub-eligible material: `src/`, `tests/`, `templates/`, `reports/schemas/`, sealed synthetic `programs/_templates/`, and generic `specs/` and `governance/` contracts. Real configuration, knowledge, governance records, evidence and generated data exist only in gitignored or external private locations, and no real program value is authored into a template. A private version store in a program home implies no GitHub remote.
- Each program's manifest maps every authoritative store and shared prerequisite to exactly one declared location. Legacy locations (root strays, a home-directory `.vertex` database, a global `output` tree, old runtime paths) are inventoried migration sources or explicit bounded readers, never competing canonical writers. Drafts and confirmed output have one edition-scoped home.
- Program listing derives from validated `program.yaml` (stable ID, display name, active/paused/archived status, owner, classification) through existing inventory/fleet tools; `knowledge/registry.yaml` remains the shared identity/policy home, and any cached fleet index is discardable. No second editable workspace catalog exists. (open: lifecycle status field and default discovery filter)
- Sandboxes use isolated knowledge and credentials with synthetic defaults; real-data shadow copies stay private and dispatch-fenced. Developer tests use explicit temporary workspaces outside the checkout.

**Path and identity rules.**
- Relative configuration resolves once against its declared root; writes never default to cwd, package assets or GitHub-bound paths, and a missing context fails before initialization.
- New machine IDs are lowercase alphanumeric/hyphen slugs with separate display names; traversal, separators, absolute paths, Windows reserved or trailing-dot/space names and case-insensitive collisions are rejected. Legacy IDs get explicit validated mappings, never destructive renames. Current enforcement is the lexical `is_bare_identifier` rule in `src/core/workspace_paths.py`. (open: slug, reserved-name and case-collision rules)
- Containment checks account for drive/UNC, case, junction/link and filesystem semantics; string-prefix comparison is insufficient. Root/store mapping changes are approved, fenced migrations.
- Program, edition, DB, cache, ledger, approval, outbox/dedup, credential-reference and artifact keys include workspace/program/source/authorization/snapshot scope; a single-file DB override cannot silently serve several programs.
- Read-only inspection never creates databases or schema; connection policy and online backup reuse `src/core/_db.py`.
- Rename changes display metadata, not identity. Pause/archive excludes a program from normal fleet execution but keeps histories and holds; closure or deletion needs a manifest, approval and effect disposition; restore preserves identity with fencing and reconciliation.
- Permissions on shared/fleet views and credentials are enforced per principal/program/audience; file ACLs or separate trust-boundary workspaces protect data at rest, because application filtering cannot protect files from a principal who can already read them.
- `doctor` validates root ownership, required entries, types, identity, store map and unclassified/orphan paths through the existing taxonomy (§10.2.3) and shows the resolved workspace/program/edition/authority and edit/review/managed paths. Inventory never deletes files to pass validation.

**Cleanup categories.** Category assignment uses the existing `RuntimeArtifact` taxonomy (`src/core/program_paths.py`); `vertex_analytics.sqlite3`, confirmed registry state and learned policy state are not disposable because they sit under `runtime/`.

| Category | Default action |
|---|---|
| Source, tests, templates, schemas | Preserve; change only through caller-aware refactoring |
| Authored config, narratives, overrides | Preserve; migrate losslessly |
| Ledger, publication and approval history | Preserve identity, chain integrity and retention |
| Non-rebuildable runtime state | Consistent backup before any movement |
| Proven rebuildable cache | Explicit invalidation/rebuild under retention policy |
| Scratch/log output | Review sensitivity, provenance and retention; relocate before optional removal |
| Unknown files, duplicate-looking DBs | Quarantine/inventory without deletion; owner resolves |
| Active environment/tool state | Untouched unless separately scoped and inactive |

**Migration state machine.** Moving a program home or store follows:

```text
inventoried -> planned -> approved -> backed_up -> staged
  -> verified -> cutover -> observed -> retired
                   \ failure -> halted / rollback_required
```

| State | Guard |
|---|---|
| inventoried | All authoritative stores and external references identified |
| planned | Immutable move manifest with hashes, schema versions, old/new roots and free-space check |
| approved | Owner authorizes this exact plan; changed inputs require re-approval |
| backed_up | Complete backup and isolated restore verification pass |
| staged | Data copied to a non-active destination; no second writer enabled |
| verified | Contents, ledger chain, fact IDs, approvals, publications and reconstruction parity pass |
| cutover | Existing lease/fencing drains writers and flips the active root/config once |
| observed | Only new locations receive writes; legacy reader use is measured |
| retired | Compatibility paths removed after the policy window and rollback disposition; cleanup receipt kept |

Resume checks actual state and hashes rather than replaying completed moves; interruption at every boundary is tested. Cut over one approved program at a time, outside its publication cadence freeze, with external dispatch disabled during parity comparison; migrating one program never migrates another or its shared registry. Rollback limits: §9 "Run evidence release and recovery contracts". (open: no ledger card; gated by verified off-host protection, PRD §16.2)

**Schema compatibility.** Readers honor the ratified schema compatibility window in `governance/nfr-budgets.yaml` (at least N-2 schema versions); a retired production path does not make a historical archive unreadable. Migration handles missing fields explicitly and never fabricates native identities or upgrades confidence. A new writer cannot emit a schema an active reader does not support without an approved cutover, and a code rollback cannot reverse an incompatible state migration. (open: RVX-D06 release/schema compatibility matrix)

**Fleet operation.** Fleet/triage/inventory show authorized program ID, display name, status, data age, exceptions and next action without loading every program's evidence. Cross-program dependencies reuse existing entity/edge contracts with workspace/program/entity identity and authorized snapshot references, showing source age/skew and shared-registry generation, and never read mutable neighboring programs. Runs use per-program leases, short shared-registry coordination, bounded provider/cost concurrency and fair backlog processing; a failing or throttled program cannot block healthy ones. (open: RELO-W6.10)



## §11 Command Implementations

### 11.0 Context refresh exchange

`vertex context refresh begin|check|finish|status|repair|drop|facts` is offline. `src/core/exchange/` owns request parsing, draft checks, guarded publishing and the versioned private receipt; it imports neither commands nor providers. `begin` issues staged work orders; `check` reads drafts and independent review records without publishing; `finish` freezes required requests, publishes ordered hash-bound bytes and verifies local read-back. A later `finish` re-verifies completed targets without republishing them and can restore missing entries in the private fact index. Exit codes are 0 complete, 1 incomplete or unsafe, 3 disabled and 4 unavailable. Only configured, guarded local targets are written; local read-back is not cloud delivery.

**Modules and seam types.** The listed record types are frozen, slotted dataclasses; `DraftRole`, `PublishStatus` and `Outcome` are string enums.

| Module | Role | Types |
|---|---|---|
| `src/core/exchange/requests.py` | Parse requests; find open ones and replacements | `KindRule`, `Question`, `Request`, `Problem`, `Inbox` |
| `src/core/exchange/checks.py` | Draft, fact and review-record checks; comparison; stubs | `DraftRole`, `ProgramName`, `Finding`, `ReviewRecord`, `Fact` |
| `src/core/exchange/facts.py` | Private fact index and citation marker | `FactRecord`, `FactAnswer`, `Citation` |
| `src/core/exchange/publish.py` | Settings, path guards, lock, writes | `ExchangeConfig`, `PublishItem`, `PublishStatus`, `PublishResult` |
| `src/core/exchange/refresh.py` | Runs, receipt, recovery, checked facts, notice data | `Outcome`, `RefreshPaths`, `WorkOrder`, `OpenItem`, `RefreshReport`, `DraftResult`, `CheckReport`, `FactsReport`, `Notice` |
| `src/commands/context_refresh.py` | CLI output, exit codes, notices | |

**Requests and checks.** `questions/REQ-YYYYMMDD-NN.md` is strict UTF-8 with a header of `id` (matching the name), `kind`, offset-aware `asked`, and optional `since` and `from`; other or duplicate keys and gaps in question numbers make it malformed. Names containing `conflict`, `conflicted copy` or `copy of` are reported and never count. A request is open until `answers/` holds a file of that name with the same `id` and a last non-empty line of `END OF ANSWER`. `kind_rule` maps `status_update` to `status.md`, `profile_update` to `profile.md`, `map_check` to the map check with no rolling file, and any other kind to the full check. A request without `since` gets a date 30 days before `asked` on its work order, marked as a provisional default. A malformed request is named and keeps the outcome incomplete (non-zero exit) even when nothing else is open.

Staged answer and rolling drafts must be UTF-8, under 150 KiB, with a header (`id`, `source: vertex`, offset-aware `updated` and `data_as_of`), the end line, no em dash or secret pattern, and a heading for each question in order. The bare 8-digit ID check skips code fences, HTML comments, link and reference syntax, URLs and request IDs. Each staged draft requires a passing `<stem>.review.json` record bound to its SHA-256; generated replacement stubs do not. `status.md` is limited to 15,000 characters. Full drafts name every configured program (name or alias) in every section. A `map_check` answer instead has one `yaml` block before the notes, validated against a closed key set with `confirmed: true`, and a non-empty note per question; the sibling work map must be readable.

**Reusing an earlier answer.** `begin` pins the latest earlier complete answer to the same kind and numbered questions as `previous.md` in staging, by SHA-256. The work order names it as reference only, not proof or approval, and asks for changes only since the `since` date. `check` reports each section as changed or unchanged by exact bytes, and a changed header, without failing on these; unchanged sections are requested to stay byte-identical, not enforced, and the whole draft is still reviewed. A missing or altered pinned copy is a blocking finding. Rolling drafts have no reviewed baseline.

**Fact IDs.** A fact line in an answer is `- [F:<program-id>-<number>] YYYY-MM-DD | <label> | <claim> | source: <link or ID>`, with label `confirmed`, `reported`, `inferred` or `unknown`. A fact prefix must identify a configured program. Duplicate IDs within an answer are refused; later answers can reuse the same ID for the same normalized claim in that program. An ID keeps its claim (ignoring case and spacing), and a claim keeps its ID. Malformed or conflicting facts fail `check` and stop `finish` before publication. Work orders give each program's next number.

**Settings and receipt.** Private state is `programs/.exchange/`: `config.yaml` (`sync`, `root`), `programs.yaml`, `receipt.json`, `exchange.lock` and `staging/<id>-<12 hash characters>/`. After repair, staging adds `-g-<32 hex characters>`; `-reissued-<REQ-id>` is appended when a drop resets an affected prior request. The private `staging-generation` marker retains the latest repair generation independently of clock order; `repair` regenerates a corrupt marker under the lock without touching a healthy receipt. A missing or unreadable `config.yaml`, invalid YAML, an invalid `sync` value or a missing or blank `root` turns the exchange off. A refused root reports incomplete; missing or invalid program configuration blocks draft checks without disabling the exchange. `receipt.json` is versioned and bound to the resolved root. It records per request its ID, kind, SHA-256, attempts, last failure, void reason, planned bytes and target hashes, plus replacement edges and verified, frozen and completed state. An entry also records any pinned earlier answer's request ID and SHA-256. `facts.json` in the same private folder is the versioned fact index, described below. A receipt that is missing or bound to another root is treated as absent. An unreadable, unparseable, unsupported or malformed receipt is damaged: `begin`, `check`, `finish`, `status` and `drop` report it and do not resume it. Only `vertex context refresh repair` acts on it, by renaming it to `receipt.damaged-<UTC stamp>.json`; the next `begin` issues new staging folders, so drafts and reviews are redone. No route locks or writes private state through a path that traverses a link or non-cloud reparse point, or that overlaps the shared root by path or filesystem identity.

**Write boundary.** The root must end in `vertex-link` under the profile's `OneDrive` folder; symlinks, junctions and non-cloud reparse points are refused. The only targets are `answers/<id>.md`, `status.md` and `profile.md`; `answers/` is the only folder created. All targets, including rolling files, use an exclusive temporary file inside `answers/`, `fsync`, rename and hash read-back, with the request and settings rechecked before each rename; a locked rename is retried twice. A call removes only its own temporary file; foreign files, including matching names, are preserved. An existing answer is replaced only if it is incomplete and its hash is one Vertex recorded. The two rolling files are replaced without an ownership test. Vertex can adopt a complete external answer if it has no recorded targets for that request. An incomplete answer blocks publication unless its hash is recorded for the target.

**Publish order and recovery.** The first `finish` of a run freezes its request set; later arrivals are reported as `Later`. For each request, the plan puts any rolling file before the answer. The main publication batch stops at the first refusal or failure; a refusal or failure in the later per-stub pass is recorded without stopping that pass. A later run resumes the frozen plan, skips targets that already have the intended hash, and voids an entry whose request changed or whose staged bytes were lost; `begin` reissues its work order. A missing frozen request keeps the run incomplete until it returns or `vertex context refresh drop <id>` removes it. `drop` accepts only a tracked request whose file is missing, and records the drop in the receipt. Dropping a missing replacement resets an affected prior request only when its replacement was marked unavailable or its planned stub no longer verifies. A reset adds `-reissued-<REQ-id>`; a still-verified stub is not reissued. Dropping the last tracked request closes the run.

**Fact index.** `facts.json` is bound to the resolved root; an unreadable index, or one for another root, stops `begin`, `check` and `finish`. During a run the index uses receipt-hash-matching published answer bytes, excluding external answers and replacement stubs. It is updated before a run is marked complete, and a later `finish` on the completed run restores missing entries from those bytes. `vertex context refresh repair` rebuilds a damaged index from complete exact-name files containing fact lines, skipping external answers identified by an available receipt, verifies the replacement, and keeps the damaged copy as `facts.damaged-<UTC stamp>.json`; the damaged index stays blocking until replaced. The rebuild needs no receipt and leaves a healthy receipt unchanged.

**Checked fact review.** `vertex context refresh facts --program <id>` writes nothing and lists only facts whose index root is the configured root and whose current published answer bytes match the indexed SHA-256 and fact fields. `--check <file>...` is an operator review aid, not a gate or truth endorsement. It reads only regular `.md` files under the programs root or exchange staging, refusing links and junctions in their resolved paths before reading; a refused file's text is never echoed. For each `<!-- fact: <id> -->`, citation review shows the draft text around the marker beside the checked fact's claim, date, label and source; it does not retrieve the original source passage. A missing, changed or other-program fact exits 1. A draft with no markers reports `no checked citations found`. `strip_scaffold_comments` removes only fact markers, including inline, before checking placeholders or scaffolding, without restoring text suppressed by D3. HTML, Markdown and EML do not contain these markers.

**Replacement.** An older request is replaced only when its kind and its numbered question texts (ignoring case and whitespace) equal a newer one's. It receives a stub, `replaced by <id>`, written after the newer answer is verified. Different questions are each answered.

**Notices.** `cli.py` wraps `gather` with `with_open_request_notice`. After the callback, the wrapper waits up to two seconds for the notice worker and may emit one stderr line without changing stdout or the exit code. The notice estimates open requests from filenames, not answer contents. Default human `doctor` output can show that estimate, the oldest request's filename-based age if over three days, an unfinished refresh or an unreadable inbox.

**Tests:** `tests/unit/test_exchange_requests.py`, `tests/unit/test_exchange_checks.py`, `tests/unit/test_exchange_publish.py`, `tests/unit/test_exchange_refresh.py`, `tests/unit/test_exchange_refresh_recovery.py` and `tests/unit/test_commands_context_refresh.py`.

**Related behaviour shipped on 2026-12-23.**

- `health explain --surfaces` compares the report's retained rating with the shared saved rating. Cockpit, brief, escalate and review values are labelled expected, not read; a missing status value is a note.
- Meeting retrieval keeps transcript, occurrence and series IDs separately. A configured series ID may admit a meeting that was refused, but never reroutes an admitted one. A missing native identity stays quarantined.
- Offline outbound reconciliation prints exactly `Invalid supplied evidence.` for malformed evidence and requires a non-empty intended-recipient list.

### 11.1 Report Pipeline (`src/commands/report.py`)

**Entry:** `report_command` accepts `--edition`, `--issue`, `--dry-run`,
`--projector-preview`, `--reseed`, `--no-seed`, `--offline`, `--diff`,
`--send-draft`, `--ai-review`, `--no-ai`, `--structured-runner`, `--as-of`,
`--edition-type`, `--range`, repeatable/comma-separated `--sections`,
`--stdout`, `--format` and `--verbose`.

`--send-draft` is incompatible with `--dry-run`: an explicit preview send requires a non-dry run, which may write local run state. For `report` and `draft`, the parsed conflicting flags skip root workspace preflight, AI-mode reset, telemetry registration, scheduled maintenance and catchup before the command reports the error; normal invocations retain their startup behavior. Module-import environment loading is unchanged.
`--reseed` is a dry-run-only operator flag refused for Lookback and Deck. It writes only a separate, clearly labelled prior-text preview and its operator check list in the issue output folder; normal draft and manifest files that confirm reads remain byte-identical, and no narrative or override file is written. An opted-in edition keeps its usual seeding preview for ordinary dry runs.
`--no-seed` suppresses trusted-baseline narrative seeding (which happens only for editions that opt in) for the current run so the draft falls back to scaffold templates or existing authored narratives. A `.no-seed` sentinel file in the target issue narrative directory provides the same behavior without changing the command line.

**`generate_report_draft()` — staged pipeline:**

| Phase | Stages | Key Operations |
|-------|-------|---------------|
| **Resolution** (1–10) | Load bundle, resolve V2 edition, read archive index, determine issue number, load previous snapshot |
| **Data fetch** (11–13) | Early return for LOOKBACK; fetch ADO items via OData plus best-effort saved-query hydration with persisted ADO integration diagnostics and batched ADO analytics-history backfill; load ETA forecasts |
| **Computation** (14–22) | Build evidence packets, compute deltas, merge overrides, build scorecard packets/data, load signal context, build exec summary |
| **Narrative** (23–33) | Build top items, resolve chapters/workstreams, load narratives, apply focused visibility rules, build workstream snapshot and association preview, resolve blurbs |
| **Freshness** (34–37) | Build freshness report, ensure review status |
| **AI synthesis** (38–40) | Prepare AI context (summaries, signals, drift), generate blurbs + exec summary (Zone B, optional) |
| **Assembly** (41–53) | Build ReportData, workstream data, continuity data, health summary, Kusto sections, vitality snapshot, quality matrix |
| **Rendering** (54–59) | Build citations, email subject/preheader, RenderContext; render HTML + MD (or Deck MD) |
| **Validation** (60–68) | Build snapshot, ban-list check, voice check, verbosity check, hygiene check, manifest build, quality gate evaluation |
| **Output** (69–74) | Classify warnings, build readiness, diff summary, write files, open browser |

**Output files** (under `publications/<edition>/`):

| File | Condition |
|------|-----------|
| `issue_NNN.html` | Non-DECK |
| `issue_NNN.eml` | Non-DECK |
| `issue_NNN.md` | Non-DECK |
| `issue_NNN.deck.md` | DECK only |
| `issue_NNN.snapshot.json` | Always |
| `issue_NNN.draft.json` | Always |
| `issue_NNN.manifest.json` | Always |
| `issue_NNN.workstream_snapshot.json` | Always when workstream memory can be resolved |
| `issue_NNN.workstream_snapshot.md` | Always when workstream memory can be resolved |
| `issue_NNN.workstream_associations.json` | Always when workstream memory can be resolved |
| `issue_NNN.quality_matrix.{md,json}` | Always |
| `issue_NNN.remediation.{md,json}` | Always |

**Exit-code reference:** Use the generated
[`tests/contracts/cli_reference_snapshot.md`](../tests/contracts/cli_reference_snapshot.md)
for command-specific CLI exits. Do not reinterpret an internal gate evaluation
exit as the `vertex report` command's exit.
**Blocked-draft contract:** When any non-forceable gate fails, the report still produces draft artifacts but:
- the preview EML subject begins `[BLOCKED DRAFT]`, recipient headers are absent, and the failing gate IDs and a publication-prohibited notice appear at the top of the HTML and text bodies (`report_email._build_preview_eml_bytes`, `blocking_gate_ids`);
- send and apply commands must refuse a blocked draft, and confirmed/published directories must not be written;
- HTML and Teams previews must use a visible blocked treatment (open: RELO-W0.2 residual);
- forceable warnings remain visibly disclosed and require a reasoned override receipt (not yet implemented; see §11.2).

### 11.2 Confirm (`src/commands/confirm.py`)

```python
def confirm_issue(
    edition_name: str, issue_number: int,
    dry_run: bool = False, force: bool = False,
    ack_forecast: bool = False, ack_stale_approval: bool = False,
    untrusted: bool = False, untrusted_reason: str | None = None,
    legacy_regex_extractor: bool = False,
    post_weekly_summary_card: bool = False,
    skip_ncfl: bool = False, use_structured_runner: bool = False,
    reports_root: Path | None = None, archive_root: Path | None = None,
    output_root: Path | None = None, programs_root: Path | None = None,
    version: str | None = None, choice: dict[str, Any] | None = None,
    force_gate: tuple[str, ...] = (), candidate: bool = False, readiness: bool = False,
) -> ConfirmResult
```

**Flags:**
- `confirm-ready --edition <edition> [--issue <issue>] [--format human|json] [--force-gate GATE:REASON]` computes a read-only blocker summary without writing files or invoking AI; it links only matching preview bytes. `confirm-preview` is the separate named step that writes candidate HTML/Markdown/EML artifacts, never an archive. The SHA-256 version hashes exact artifact bytes and the draft/evidence snapshot, config and explicit review state; the inputs and force expiry are checked again under the archive lock. The same checked bytes are archived, including the review bytes captured once for rendering, gates and hash.
- Real `confirm` requires `--version` and `--choice` (JSON: `who`, `when`, `question`, `option`, `edition`, `issue`, `version`); edition, issue and version must match. The command never prompts. `--force` alone is refused on a real confirm; `--force-gate GATE:REASON` is repeatable and each gate must be named. The actor is a chat-recorded choice, not identity proof. An already confirmed issue is refused under the archive lock before staging, including untrusted mode.
- The approved reason map is `FRESHNESS_DEFERRED` (QG-1), `ADO_DATE_UNVERIFIED` (QG-9 or QG-1 for the same overdue IDs when both fire), `ACTION_DATE_MISSING` (QG-15, named owner), `EDITORIAL_WARNING` (QG-2/QG-18), and `OTHER_POLICY_APPROVED` (no generic mapping; unsupported gates are refused). QG-3 uses section approval, not force. Unnamed gates and hard gates remain blocking.
- `RunManifest.metadata["operator_force"]` records schema version, actor, candidate hash, decision/expiry, and each gate's reason, fingerprint and complete affected IDs/dates. It is committed in the existing archive transaction; failed `qg_results` remain false. Expiry is 24 hours from the decision or a candidate change, whichever is first. Existing manifests without this field still load.
- Forced freshness/past-due notices are inserted into the exact candidate HTML/Markdown/EML bytes before approval; the archive reuses those bytes. Dates are not rewritten, and no owner agreement is implied. The returned EML path is for Ved's manual Outlook send; no send or Teams post is performed by default.
- `--ack-forecast`: pre-acknowledge ETA forecast warnings that would otherwise require interactive confirmation mid-confirm; use when the forecast shift is understood and the confirm should be non-interactive.
  Draft and confirm use the same forecast-row and assessment builders. Program-backed detailed and focused confirms rebuild milestone rows from captured draft assessments and current milestone context with the report row builder.
- `--ack-stale-approval`: acknowledge that ADO changed after approval when
  the operator has reviewed the new data.
- `--untrusted --reason`: archive without advancing the trusted continuity
  baseline.
- `--legacy-regex-extractor`, `--structured-runner`,
  `--post-weekly-summary-card` and `--skip-ncfl`: select explicit compatibility,
  runner, notification-preview and NCFL behavior.

**Transaction steps:**
1. Load bundle, draft state, overrides
2. Build confirm artifacts (snapshot, HTML, MD, manifest)
3. Evaluate quality gates → blocking vs forced results
4. **Archive write** (inside `ArchiveLock`): stage → promote snapshot, HTML, MD, EML, manifest, overrides copy, captured review bytes, narratives copy, vitality record → index last. Recovery runs under the lock before leftover checks; unindexed promotions are removed or restored from their journal, and indexed promotions clear only staging. A dead owner is recoverable; unknown staging is refused.
5. **Claim extraction:** AI-first claim + decision-ask extraction with governed regex fallback → `claims.jsonl`
6. **Workstream association persistence:** append confirmed draft association records into `programs/<prog>/journal/workstream_associations.jsonl` when present
7. **State reset:** overrides → carry forward dimensions; narratives → scaffold; review status → blank
8. **Governed feedback:** record approved generated-to-final differences as typed SHA-256 values and lengths in `_feedback/feedback_observations.jsonl`; raw prose is not retained in the learning store
9. **Offline proposal handoff:** explicit offline tooling may stage rule/prompt/example/index/threshold proposals. Confirm performs no distillation, online update, prompt edit or index edit
10. **Context snapshot write** (§22 E2): `write_context_snapshot()` records Plane 1 file hashes + `context_maturity_level` at `programs/<prog>/archive/<edition>/context_snapshots/issue_NNN.context.json`
11. **Maturity regression check** (§13.2): `load_context_snapshot()` loads prior issue's snapshot; if `prior.context_maturity_level > current`, emits `⚠ Context maturity regression: LX → LY` warning to stderr with `vertex doctor --context` remediation hint

### 11.3 Gather (`src/commands/gather.py`)

```python
def gather_program(
    program_id: str, *, as_of=None, programs_root=None,
    loader=None, include_workiq=False, include_kusto=False, include_icm=False,
    ...,
) -> GatherArtifacts
```

**Steps:**
1. Load program context (program.yaml, workstreams.yaml)
2. Fetch live ADO items
3. Read current week's existing signals (dedup baseline)
4. Build candidate signals from: ADO revisions, freshness findings, WorkIQ (opt-in), Kusto (opt-in), IcM (opt-in)
5. **Echo-chamber guard:** `dedupe_signals(candidates, existing)` → prevents Vertex's own ADO writes from re-ingesting as signals
6. Write new signals via `append_signal()`
7. **Auto-review:** the persistence stage appends `approved` rows with
   `reviewed_by="system"` for source classes admitted by the current
   auto-approval policy. ADO, validated Kusto, IcM, manual and
   vertex/freshness paths are admitted; WorkIQ and unvalidated Kusto remain
   human-review inputs. **FR-SG-38 population auto-approval:**
   `compute_auto_approval_policies(signals, review_states, min_sample=10,
   ceiling_rate=0.8, floor_rate=0.2)` promotes remaining PENDING rows from an
   eligible source to `AUTO_APPROVED` during the same gather.
8. **Trajectory updates:** for each item, build trajectory point → `append_trajectory_point()`
9. **Plane 1 changelog** (§22 E1): diff the loaded Plane 1 bundle against
   `_state/plane1_last_seen.json`; append field-level changes to
   `changelog/plane1_changes.jsonl`, shadow-write the selected snapshot into
   the Program Fact Store, then update `_state/plane1_last_seen.json`
10. **Evidence extraction** (`--extract-evidence` flag, ME-02): if enabled, calls `run_evidence_extraction_stage()` from `gather_pipeline/evidence_extraction_stage.py`. Filters transcript signals, groups by workstream lane, and invokes `ContentExtractionAgent` per lane. Admitted `WorkstreamEvidence` is written to `programs/<prog>/journal/evidence_store.jsonl` through the shared writer behind `persist_evidence()`, and the stage attempts to record an `EvidenceQualityRecord` in `evidence_quality.jsonl` (ME-05). Zone C `AgencyBridge` is injected as a callable; default factory is `_AgencyBridge = AgencyBridge` (lazy import).

**Unfinished gather marker:** Configuration-only preflight rejects a missing `program.yaml` before taking the gather lease. Every gather mode takes that lease and atomically writes `programs/<p>/runtime/gather_unfinished.json` before opening the fact store or mutating program data. The marker records program, run ID, UTC start, step and state; a separate `facts_only` record cannot clear a full gather failure, while a completed full gather retires an older failed facts-only state. Only the live matching lease holder may clear its own or superseded marker, retaining the file as `complete`; failed, killed or lease-lost gathers retain it. Atomic marker replacement retries briefly on Windows sharing violations. Missing markers remain compatible with older programs. `require_finished_gather(program_id, programs_root, *, since=None)` refuses unreadable or unfinished markers and detects changes to the marker or latest pointer between evidence reads and output writes. Drafts, previews, proposals, reviews, exports, nudges and confirmation use this guard; confirmation recovery compares the original mark inside the archive lock. Text-only read surfaces warn, including brief output when its artifact is withheld. Rejection, approval clearing and already-sent recording stay usable. Gather-owned background synthesis, UIL relation synchronization and completion tracing use the active lease fence. A rerun may supersede mixed data; incident journal entries are idempotent by program and signal ID. Plane 1 fact-load failures propagate, including facts-only gathers.

**AI action fallback diagnostic:** If optional AI action-extractor setup or extraction raises the existing caught `ActionExtractorError` or `RuntimeError`, gather continues without AI-derived actions and emits a fixed warning without the program ID, exception text or traceback. Other exceptions and successful extraction are unchanged. This does not sanitize provider-internal logs or other diagnostics.

**KPI gather warning:** A caught KPI query failure emits a fixed warning without the query ID, exception text or traceback. When the exception text is empty, the KPI gather stage records a fixed nonempty failure message so Kusto, WIQL and ADO-PR query states remain failed and degraded, including for zero-allowed queries. The shared Kusto query-state recorder also treats an explicitly supplied empty error as a failure, including when forwarded by UIL hydration; an absent error still triggers normal result validation. KPI failures retain fixed diagnostics and separate category/exception fields; exact local contract/scalar diagnostics remain unchanged. Other diagnostics and historical data are not sanitized.

**Per-query failure isolation:** A failed Kusto, ADO search or ADO pull request query does not remove other queries' results. UIL isolates per-query execution and result-processing exceptions. Gather reports query failures as `kusto` integration errors and may consolidate reports for a failed target. It emits an error-only signal only when there is a Kusto error, no result signal, and no successful Kusto or KPI query, including successful empty queries; a failure of the whole Kusto step emits it whenever no result signal exists.

**Contradiction refresh admission:** Gather replaces stored contradictions only after complete ADO discovery in that run (every search full and uncapped) and successful item hydration; a program with only explicit item IDs qualifies. If discovery is not due, the list is kept as not refreshed. KPI, sprint and analytics failures do not count. `vertex reconcile --refresh` applies the same test and forces discovery to verify completeness, but never updates the channel registry, so items found for the first time wait for the next gather; `--dry-run` also skips the contradiction-state write. `reconcile` without `--refresh` shows a stored list when one exists. When the read is incomplete, gather logs and `reconcile` shows `Contradiction state not refreshed: ADO item read incomplete.` Analytics rebuild does not delete `contradiction_state`.

**Fetch timing:** The `fetch` step is counted in the `ado` channel of run telemetry.

**Kusto channel yield accounting:** An active Kusto channel derives its expected signal minimum from query states attempted in the current gather, clamped to `1..10`. Programs with one validated wired query therefore require one signal rather than the legacy ten-signal floor, while established multi-query catalogs retain the existing cap. Query errors and zero-row advisories remain visible through query state and doctor checks; this minimum does not redefine scalar cardinality or mark failed or zero-row queries as successful.

**M365 configured-source helpers:** `gather.py` delegates configured meeting/chat counts and configured M365 artifact-ID collection to `gather_pipeline/m365_discovery_stage.py`, retaining its existing callback and thread-ID-normalizer seams. This changes code placement, not discovery behavior. The WorkIQ follow-on steps after query plans, with their step receipts, live in `gather_workiq_steps.py`.

**Vitality side step and failed-run record:** A failure while computing vitality reasons for background synthesis is recorded as a `vitality`/`synthesis` integration error with a fixed message and failure-taxonomy category. Vitality reasons are unavailable for that run, leakage triggers are kept, and the command exits 2 unless required-scope degradation takes precedence. Required-source, save and promotion failures keep their existing handling. When manifest mode is on, failure recording is best effort once staging has started: a sidecar failure produces a failed record when recording succeeds, naming `failure_step` and `failure_category`; recording failures never replace the original error. Promotion failure after the staging directory moves and deferred ADO verification failure after commit are recorded when possible; the unfinished marker remains.

**Gather-run manifests (`gather-run.v1`):** an opt-in, program-configured activation layer (`GatherActivationConfig`, `off`/`shadow`/`enforce`, parsed and enforced by `gather_pipeline/lifecycle_policy.py`) wraps `gather_program()` with a versioned run-lifecycle state machine — `staging` → `committed`/`failed`/`quarantined` — implemented in `src/core/gather_run_manifest.py`. Staged artifacts (`ado_items.jsonl`, `query_results.json`, channel outcomes) are written under a run-scoped directory and promoted atomically (`os.replace`, with bounded retry on transient Windows handle-release failures) only once a run commits; `latest.json`/`latest_full.json` pointers are updated atomically last, so no reader ever observes a partially-written run. Each manifest carries a canonical content hash (absent `failure_step` and `failure_category` fields are left out of it), per-query capture/skew timestamps, discovered/hydrated global unique counts plus per-query raw counts, a resolved completeness-oracle result (`resolve_oracle_result()`; order-2 operator-recorded source-export reconciliation via `vertex gather --source-export <scope_id>=<count>`, order-1 independent Kusto/OData oracle intentionally deferred pending qualification evidence), shrinkage classification, and freshness state (next-expected-full timestamp, current/warn/block thresholds). `report.py`, draft state, and `confirm.py` all resolve and pin the same committed manifest once per run rather than re-fetching membership. A one-time `create_legacy_cutoff_manifest()` / `vertex admin bootstrap-legacy-cutoff --program <id>` bootstraps a synthetic cutoff manifest so `journal.read_signals()` and `program_fact_store.load_program_facts()` can safely bound pre-activation, unstamped record pass-through once a program flips `enforce`; absent a cutoff, today's unconditional pass-through is preserved exactly (full backward compatibility). Both enforcement readers obtain verified committed IDs and the earliest valid cutoff from one committed-directory scan, avoiding a mixed pair of independently sampled values. Retention (`privacy_purge`) removes expired non-current committed/failed/quarantined run directories (90-day default) while always preserving pointer-named and confirm-bound runs; `observability bundle` emits a redacted `gather_runs.json` summary excluding raw delivery-scope membership. A workspace-scoped lease/fencing mechanism serializes concurrent gather attempts, and `gather_schedule_monitor` opens/resolves a `gather_missed_attempt` alert independent of data freshness. Slice-contract schema `1.1` (`src/core/slice_contract_loader.py`, backward-compatible with `1.0`) adds `workstream_id`, per-binding `mode` (`full_scope`/`activity_delta`/`analytics_history`), `workstream_ids[]`/`lane_ids[]` multi-lane attribution, and a closed filter-operator set (`area_path`, `work_item_type`, `title`, `tag`); `report_fetch.py` partitions saved-query bindings by mode so `full_scope` bindings are never date-bounded while `activity_delta` bindings retain the existing recency window, and `analytics_history` bindings never render as current scope. Golden queries (`knowledge/golden_queries.yaml`) carry a closed `classification` (`validation`/`analytics_history`/`evidence`/`hygiene`/`retired`) so no golden query can be mistaken for authoritative delivery scope.

**Offline and scheduled readiness (RELO-W3.8/W3.9, local preparation):** Optional/scheduled source readiness resolves exact source/deployment references and requires evidence-backed, approved shadow and measured-cycle artifacts before a ready result. Unavailable configured channels remain blocked, not complete. Scheduled acquisition requires a trusted nonempty principal derived from the scheduler/runtime identity; caller-asserted identity is not authorization. Overlap, missed-start, crash and resume state are surfaced through `gather_schedule_monitor`/doctor with a bounded retry/alert result. Malformed scheduled configuration is a failed readiness check rather than a doctor crash. No local test enables a live deployment or scheduled principal; actual activation still requires owner/provider evidence and the corresponding authorization.

**Committed gather identity (RELO-W2.3/W2.9, partial):** The single enforcement scan accepts a manifest only when its program, directory/run ID, committed status, supported schema and canonical hash agree; invalid candidates emit a fixed warning and are excluded. Excessively nested candidate JSON or hash inputs follow the existing invalid-candidate policies; excessively nested pointers follow the existing scan fallback. Pointer run IDs must be bare identifiers; invalid pointers use the existing scan fallback. Pinned run IDs must also be bare identifiers and block before path lookup when invalid; an absent legacy pin remains allowed. This is lexical validation, not physical containment or symlink protection. The ordinary latest resolver still reports invalid selected evidence, whereas the latest-FULL resolver may recover from an invalid candidate. Valid partial and full runs remain eligible. Cutoff bootstrap revalidates the matching synthetic manifest and fails if a previously verified cutoff cannot be revalidated rather than creating a replacement. When no valid cutoff exists, the existing unstamped-record pass-through remains, including for invalid cutoff evidence. Hash checks do not authenticate origin or verify sidecars; concurrent changes, recovery and gather retry durability remain unqualified.

**Enforced retained report facts:** For an ordinary program-backed report in `enforce` mode, resolution pins the existing full fact snapshot and checks every retained fact against the verified committed-run IDs and legacy cutoff before reseeding, acquisition or rendering. If any fact is ineligible, the report fails with a generic provenance diagnostic; the pin and its membership remain unchanged, and existing report and editorial artifacts are not rewritten. Confirmation's drift gate now accepts only exact reconstruction or the disclosed identical-committed-predecessor rule; it is not atomic cross-store capture or operational qualification. Off/shadow mode, non-report consumers and lookback reports retain their existing paths.

**Committed signal read parity (RELO-W2.3, partial):** `SQLiteSignalStore.read` accepts the same opt-in committed-run filter as the file store, using the same verified scan and legacy cutoff, including on read-only legacy schemas. Manifest-backed gather requests this filter for its recent-signal deduplication window; other callers remain unfiltered unless they request it. This does not establish safe replay.

**Manifest-backed SQLite signal collision containment (RELO-W2.3, partial):** For manifest-backed signals, gather uses the optional `AtomicSignalBatchStore` capability where available; SQLite inserts a same-program batch with `INSERT` in one transaction. A collision or serialization failure rolls back the batch. A collision with a different terminal failed or quarantined run may replace its invisible row only when both the retained and retry timestamps lie within the inclusive recent-signal window; other existing or duplicate IDs still raise an integrity error. The atomic capability accepts `replace_failed_since` and the optional `replace_failed_until`; direct callers omitting the end apply only the lower bound. Custom atomic implementations must accept the end argument. With a lower bound, SQLite acquires the write lock before checking an existing row, so competing retries serialize. Mixed-program batches are refused before opening storage. File and custom stores without the capability retain per-signal `SignalStore.append(..., append_only=True)` behavior; file journals can contain duplicate IDs. Manifest-off SQLite writes retain replacement behavior. A later gather failure can still leave an entire signal batch, and other writes are outside this transaction. ADO registry evidence/checkpoints now share one local transaction, but atomicity across the signal store, manifest and registry remains unresolved.

**Gather lifecycle cleanup (RELO-W2.3, partial):** Acquire the gather lease before quarantining abandoned staging, start its renewal before recovery and setup, and attempt heartbeat stop and lease release on every post-acquisition exit. Implementation and pre-promotion renewal failures retain failed-manifest handling; other interruptions leave staging for recovery. A promotion error is not automatically classified as a failed run because directory promotion can precede pointer writing. Heartbeat stop has a bounded join and does not guarantee a blocked renewal has terminated. This does not make the lease atomic with filesystem promotion or establish recovery and replay.

**ADO verification ordering (RELO-W2.3, partial):** Manifest-backed gathers queue ADO UIL verification until `commit_staging_run` returns, then renew the gather lease before applying the update. The scoped registry write atomically commits item verification, every supplied canonical evidence payload and independently successful subresource checkpoints with optimistic prior-state checks. Partial failures can retain successful subresource evidence without changing the failed item's verification. Manifest-off and direct-channel paths retain immediate updates, and failures propagate. Local interruption before that registry commit leaves positions unchanged and forces retry; interruption after it leaves recoverable evidence and a current position. Directory/pointer promotion and the registry write are still separate stores, however, and this does not prove cross-store crash recovery, live provider semantics, downstream replay qualification or principal continuity.

**Tag-hygiene leakage-rate metric (`.archive/specs/bklg.md` BL-F1, shipped 2026-07-24):** any program that configures an `ado_odata`-engine `hygiene`-classified golden query gets a `leakage_rate = likely_missing_tag_items / max(authoritative_scope_items + likely_missing_tag_items, 1)` measurement, computed by `src/core/tag_hygiene.py`'s `compute_leakage_rate()` against `resolve_latest_committed_manifest()`'s authoritative-scope count. Candidates are tracked in an event-sourced ledger (`programs/<id>/_quality/leakage_candidates.jsonl`) with first-seen/reseen/reopened/auto-resolved lifecycle transitions, a 7-day owner-disposition and 14-day no-unresolved-candidate SLA clock (measured from `first_seen_at`, never paused), and a `correctly_untagged` disposition that durably suppresses a false positive from future counts. Surfaced as a warn-only `vertex doctor --storage` check (never blocks) — the metric is a longer-horizon certification trend target, not a per-run gate. Deployment leakage measurements, candidate records, and SLA dispositions remain private.

### 11.4 Triage (`src/commands/triage.py`)

**Readiness score formula:**
```
score = avg(quality_gate_pass_rate, narrative_score, override_score, signal_score, coverage_score)
```
Where:
- `narrative_score = (written / total) × 100`
- `override_score = (set / total) × 100`
- `signal_score = max(0, 100 - min(100, unreviewed × 10))`
- `coverage_score = max(0, 100 - min(100, gaps × 10))`

### 11.5 Other Commands

| Command | Module | Key Behavior |
|---------|--------|-------------|
| `catchup` | `catchup.py` | Explicit session-change sweep using catchup runner/classifier state; same substrate as the session-start banner |
| `brief` | `brief.py` | Private operator brief over catchup, contradictions, claims, decision asks, and staged interventions |
| `next` | `next.py` | Ranked, read-only next-step suggestions for an edition or static goal recipes from `program.yaml -> goals` |
| `calibration` | `calibration.py` | Forecast/claim calibration reports and operator-facing accuracy summaries |
| `reconcile` | `reconcile.py` | Cross-source contradiction review with refreshable contradiction state; an incomplete ADO item read keeps the stored state (§11.3) |
| `freshness` | `freshness.py` | Build freshness report, group by DRI, optional Teams format |
| `override` | `override.py` | Interactive per-dimension risk editor with evidence display |
| `edit` | `edit.py` | Open narrative file in `$EDITOR`; scaffold if missing |
| `evidence` | `evidence.py` | Show attribution lineage for section/claim/work-item |
| `diff` | `diff.py` | Semantic diff via `publish_diff.py`; modes: `last-draft`, `last-confirmed`, `issue-N` |
| `doctor` | `doctor.py` | Config validation, ADO probe, knowledge integrity, archive check, analytics parity/recovery guidance, semantic-index health. `--context`: validates 20 Plane 1 files against 21 cross-file invariants; reports `context_maturity_level` (L0–L4), violation codes (WS-01…KB-03), staleness flags, and ranked context gaps from `_feedback/context_gaps.jsonl`. `--fix-hints`: appends per-invariant remediation strings from `_FIX_HINT_MAP` and per-file staleness guidance. `--source-waivers`: validates each program's `source_waivers.yaml` against `vertex/policies/source_waivers.schema.yaml` (field presence, allowed values, future expiry dates); reports expired/invalid waivers as ❌ with suggested remediation. `--nudge`: runs NQ-1..NQ-10 nudge hygiene checks (state schema, cooldown validity, draft count, oversized-audit, policy compliance, audience-policy file, circuit breaker, deadline clock, state 1.2 fields, legacy `output/<id>_nudge/` path detection). Storage checks (always): **PO-01** workspace layout — 6 states: OK (canonical `publications/` present, no legacy), WARN (legacy `output/` still present post-migration or label mismatch), ERROR (split-brain: both `output/` and `publications/` exist, aborts), INFO (fresh install or partially migrated). |
| `history` | `history.py` | Browse/search confirmed archive plus local semantic retrieval over archive and incident-journal content |
| `index` | `index.py` | Rebuild or optimize the local semantic archive index |
| `review-sections` | `review_sections.py` | Show/set/clear per-section review state |
| `review-full` | `review_full.py` | Two-pane reviewer HTML: newsletter + evidence/vitality/drift/anticipation |
| `vitality` | `vitality.py` | Per-owner/workstream vitality scores with leakage detection |
| `signals` | `signals.py` | List/review/add/link journal signals; human pending and review surfaces preserve signal confidence alongside source/workstream metadata |
| `nudge` | `nudge.py` | Full-hygiene heat-map EML **draft** (`X-Unsent: 1`, never sent) written to `programs/<prog>/nudge/drafts/{run_id}.eml`; data-driven N-section engine from per-edition `full_hygiene` config; `--approve-draft <draft-ref>` persists operator approval for approval-gated audience diffs; `--mark-sent <draft-ref>` promotes draft to `nudge/published_eml/`; `--import-sent <published-ref>` reconstructs lifecycle state for historical sent EMLs; `--list-drafts` lists available drafts; legacy `--stale-a/b/c` honored as a deprecated shim. Exit 0 success, 2 config/auth/EML failure, 3 degraded |
| `watch` | `watch.py` | Foreground polling loop over ready signal sources with cadence-aware default source selection and readiness validation |
| `propose` | `propose.py` | Seed the next issue and generate per-section revision proposals |
| `review-proposals` | `review_proposals.py` | Render read-only proposal review HTML with optional `--section` filtering and `--resolved-only` history mode |
| `apply-proposals` | `apply_proposals.py` | Accept, reject, bulk-accept, modify, undo, or interactively apply section proposals |
| `claims` | `claims.py` | List/resolve tracked claims and decision asks |
| `actions` | `actions.py` | Action register list/review/resolve surface with grouped meeting-close batch summaries, deterministic recurring cross-meeting pattern detection, and reviewed-batch `--apply-ado` handoff |
| `meeting-close` | `meeting_close.py` | Transcript-to-action closure packet with review/apply, HTML, Teams, action-promotion surfaces, and inline `--apply-ado` handoff |
| `ask` | `ask.py` | Scoped named-intent answers or advisory natural-language routing over a bounded deterministic command subset |
| `hints` | `hints.py` | Narrative delta hints: list pending hints, accept/reject/modify per-workstream hints with interactive flow; writes `hints.jsonl` to issue narratives directory. **Path fix (commit 9adee32):** `hints.py` uses `bundle.program.id` (not `edition_name`) for the proposal store path — proposals written to `programs/{program_id}/narratives/issue_{n:03d}/proposals.jsonl` (where `program_id` comes from edition YAML's `program_id:` field). |
| `decisions` | `decisions.py` | Decision register management: `list`, `add`, `resolve`, `aging`, `nudge`; `governance show` renders DFD date, escalation state, LT commitment; `governance edit` updates governance YAML interactively |
| `ado status` | `ado.py` | Area path coverage, orphans, coverage gaps, gather stats |
| `ado propose` | `ado.py` | Generate ADO update manifest (comment/field/vitality_nudge/vitality_tag) |
| `ado apply` | `ado.py` | Apply proposal via locked manifest after approval through interactive confirmation, `--yes`, or a matching promoted batch rule; live create dispatch additionally requires exactly one enabled `ado/work_item_create` actuation rule |
| `ado reconcile` | `ado.py` | Read-only Vertex vs ADO state comparison |
| `gather` | `gather.py` | Evidence ingestion from ADO/WorkIQ/Kusto/IcM plus optional dependency-scout refresh. `--extract-evidence` flag triggers ME-02 evidence extraction stage post-gather. |
| `enrich` | `enrich.py` | **ME-03.** Standalone evidence enrichment: `vertex enrich --edition <name> [--lane <id>] [--since 7d] [--dry-run] [--accept] [--format human\|json] [--batch/--no-batch]`. Loads workstream registry lanes, builds WorkIQ queries, extracts `WorkstreamEvidence`, and persists through `persist_evidence()` outside dry-run. `--since` accepts day syntax and defaults to `7d`; dry-run still may write WorkIQ budget and circuit-breaker state. |
| `summarize` | `summarize.py` | AI rolling workstream summaries from approved signals |
| `dependencies` | `dependencies.py` | Proposal-only dependency scout review, accept, and dismiss flow |
| `prep` | `prep.py` | Meeting prep brief for satellite editions |
| `owner-pack` | `owner_pack.py` | Per-owner remediation Markdown |
| `readiness` | `readiness.py` | Readiness fetch/report surface over readiness engine and snapshot state |
| `trust` | `trust.py` | Trust calibration and slice reporting over autonomy audit/history |
| `salience` | `salience.py` | Inspect or reset local author-salience state |
| `config` | `config.py` | Allowlisted governed program-config get/set surface plus explicit schema `validate` / `migrate` commands and claim-extractor promotion checks |
| `policy` | `policy.py` | Promote learned signal-approval proposals into active local policy with autonomy-audit trace |
| `audit archive` | `audit.py` | Archive autonomy-audit history by date or configured retention window; rewrites the active journal, writes yearly `autonomy_audit_archive_<year>.jsonl` files, and rebuilds analytics projection |
| `migrate` | `migrate.py` | File→SQLite migration plus `--rebuild-analytics` projection rebuild path |
| `integration show` | `integration.py` | Show UIL registry status for a channel: registration count, last discovery, scope health, per-channel config |
| `integration discover` | `integration.py` | Run UIL discovery for a program's configured channels; writes `channel_registry.sqlite3`; updates `gather_state.json` |
| `integration list` | `integration.py` | List UIL registrations with filtering by status, workstream, channel |
| `integration confirm/suppress/promote/reassign/signal-yield` | `integration.py` | Governance operations on UIL registrations |
| `integration candidates` | `integration.py` | List persisted source-discovery candidates with `--requires-decision`, `--status`, `--workstream`, `--source-type`, `--json`, and privacy-reveal toggles |
| `integration candidate-accept/reject/reassign/candidate-clear-rejection` | `integration.py` | Govern source-candidate lifecycle, multi-intent disambiguation, and reversible rejection windows |
| `integration intent-suppress/retire/intent-clear-suppression/intent-reopen` | `integration.py` | Govern source-intent lifecycle without silently re-opening retired/suppressed declarations |
| `integration seed-id` | `integration.py` | Create an accepted manual durable-ID binding for one source intent and write the corresponding UIL registration |
| `integration explain-source` | `integration.py` | Render a single source's intent state, attempts, candidates, decisions, and next recommended action |
| `integration ref-id` | `integration.py` | Migrate a UIL registration to a new ref_id (e.g. after Teams thread rotation); atomic DELETE+INSERT with cascading bindings and audit record in `registry_feedback` |
| `integration schema-migrate` | `integration.py` | Idempotent schema migration; `--force` re-initializes empty DB |
| `integration prune` | `integration.py` | Prune retired/suppressed registrations and feedback events older than retention window |
| `integration migrate` | `integration.py` | Migrate `m365_registry.yaml` YAML entries into UIL Teams channel registrations (preserves all governance fields) |
| `integration report` | `integration.py` | UIL channel health report (per-scope, delta history, completeness) |
| `integration feedback` | `integration.py` | Show feedback event history for a channel |
| `integration health` | `integration.py` | Channel health summary across all configured UIL channels |
| `kb changelog` | `kb.py` | Git-based people_directory.yaml change history |
| `kb update` | `kb.py` | AI-assisted KB correction with safety model |
| `setup` | `setup.py`, `setup_preview.py` | Conversational AI-assisted onboarding concierge. State machine in `src/core/setup_state.py`; AI assistant in `src/ai/setup_assistant.py`. Program, edition, workstream, item and scorecard text is HTML-escaped in the preview. |
| `onboard` | `onboard.py` | Interactive program/edition scaffold wizard (power-user path) |
| `deck-companion` | `deck_companion.py` | Markdown deck from draft/confirmed state |
| `archive-journals` | `archive_journals.py` | Move old journal partitions to archive |
| `--skip-issue` | `cli.py` (top-level callback) | Record issue as intentionally skipped in archive index; `--reason` required |
| `hypothesis propose/confirm/update/show/challenge/reject/reinstate/invalidate/from-assumption/quickstart` | `hypothesis.py` | Full L1 hypothesis lifecycle management |
| `assertion add/update/list/export/history/add-evidence-url` | `assertion.py` | TelemetryAssertion CRUD and export surface |
| `observation inject` | `observation.py` | PM-injected manual MetricObservation with optional registry validation |
| `reality digest/snooze/pending-review/challenges/dismiss/reopen` | `reality.py` | Reality reconciliation output, snooze, challenge management |
| `bootstrap` | `bootstrap.py` | Seed L1 state from claims, assumptions, milestones, and KPI query assertions |
| `admin db verify/backup/migrate/compact/relocate` | `db.py` | L1 SQLite DB operations |
| `admin auth setup` | `auth.py` | Auth/token setup |
| `admin reconcile` | `admin_reconcile.py` | Administrative state reconciliation |
| `admin metric list/history/validate` | `metric.py` | Metric registry inspection |
| `admin notifications` | `notifications.py` | Notification state management |
| `admin assertion` | `assertion.py` (admin subcommand) | Admin assertion operations |
| `facts export/import/rebuild` | `facts.py` | Program Fact Store backup/export/rebuild: `export` serializes the store to JSON, `import` ingests a JSON dump and re-persists all revisions, `rebuild` re-persists canonical authored-state from program YAML/JSONL (FR-SG-68) |
| `facts parity-check` | `facts.py` | Compare fact-store families against legacy YAML/JSONL sidecars; report parity ratio per family; families in `_PENDING_ZERO_TOLERANCE_FAMILIES` warn when ratio < 1.0; families in `_ZERO_TOLERANCE_FAMILIES` block when any parity gap exists |
| `facts dual-read-log` | `facts.py` | Run N parity-check cycles in a tight loop, appending one JSONL record per cycle to `fact_store_parity_log.jsonl`; mismatched families also written to `fact_store_quarantine.jsonl`; exit 0 iff every cycle passes — operator uses this to fulfill the §22 Step 4 sustained dual-read shadow window requirement |
| `facts pin-snapshot` | `facts.py` | Pin the current fact snapshot to a confirmed issue via `ProgramFactStore.pin_snapshot()` → `fact_snapshot_pins` table; returns a `pin_id` (`pfs_<hex>`) |
| `facts detect-drift` | `facts.py` | List fact revisions recorded after a snapshot pin; exit 0 on no drift, exit 2 on drift (supports CI guard / pre-publish hook) |
| `connectors poll` | `connectors.py` | Poll read-only non-ADO external dependency connectors (SharePoint Lists, GitHub Issues) via `connector_polling.py`; persists `ExternalDependency` snapshots to `external_dependencies.jsonl`; errors logged and skipped, never gates gather (FR-SG-48) |
| `rollback` | `rollback.py` | Restore program stores (risk register, decisions, actions, chronicle, overrides) from a checkpoint snapshot created by `checkpoint_store.create_checkpoint_snapshot()` before fact-layer promotion (FR-SG-49); `--drill` runs a side-effect-free sandbox simulation (copies workspace to `.rollback_sandbox/<id>_<ts>`, applies most-recent checkpoint, verifies replayability, cleans up) and records an `s7a_rollback_drill` proof entry via `record_platform_proof(...)` |

**Scoped ask admission:** An explicit `ask` requires a nonblank child `--edition` or `--program`; the root `--edition` applies to the natural-language fallback, not an explicit `ask` child. Missing scope refuses before root startup hooks, provider calls, miss-log access or writes. Program identifiers must be bare; a supplied program retains precedence over edition and the existing named-intent path. Edition routing resolves the configured owning program rather than deriving it from the edition name; unknown, ambiguous, malformed, split-layout and template editions are refused before startup or routing. Templates remain sealed scaffolds and are not changed by this restriction. Valid edition routing uses the resolved program for startup and AI audit records. Scoped `--cluster-misses` retains its existing shared miss-log behavior, and bare program existence and AI-suggested command scope are not established by this admission.

#### Remediation operator commands

Each failed remediation gate must name a read-only verification command and an exact next action. Existing surfaces: `scripts/verify_relo.py` (aggregate read-only verification; never regenerates evidence; exit 6 for insufficient evidence), `vertex cockpit exceptions` (exception inbox), `vertex cockpit measure` (matched workflow measurement), `vertex knowledge triage` (knowledge candidates), `vertex doctor --schedule-health` (scheduled-run health) and `vertex readiness w6` (qualification packets). The remaining operator capabilities are required; command names may be adapted to existing command groups when implemented, but each contract is binding:

| Capability | Proposed command | Contract | Status |
|---|---|---|---|
| Aggregate gate status | `vertex doctor --relo` | Read-only projection of the verifier's gate status | (open: RELO-W0.12) |
| Source coverage | `vertex doctor --source-coverage` | Per-source-role coverage vector and exact failure stage | (open: RELO-W2.5) |
| AI economics | `vertex ai economics --program <id>` | Remote-provider avoidance, remote-economy and frontier-model calls, unit cost, cache and deterministic/local coverage, each with numerator, denominator, window and evidence class | (open: RELO-W6.3) |
| AI inventory | `vertex ai inventory --verify` | Fails when any feature bypasses the structured runner, context compiler, response schema or lower-tier policy | (open: RELO-W1.6) |
| Outbox listing | `vertex actuation outbox list` | Active, uncertain, reconciling, blocked and terminal intents | (open: RELO-W5.1) |
| Reconciliation | `vertex actuation reconcile <intent>` | Deterministic reconciliation only; never a blind retry; exit 5 while the remote outcome cannot be established | (open: RELO-W5.4) |
| Intent explanation | `vertex actuation explain <intent>` | Approval, preflight, attempts, provider evidence and receipt | (open: RELO-W5.5) |
| Accuracy evaluation | `vertex quality evaluate --family risk\|dependency` | Evaluates the frozen eligible holdout under the PRD §19 evaluation protocol | (open: RELO-W6.1) |
| Feedback review | `vertex feedback review` | Reviews correction-derived improvement proposals; cannot self-promote | (open: RELO-W6.8) |
| Snapshot explanation | `vertex snapshot explain <id>` | Exact source scopes, bindings, facts, versions, gaps and authorization used by an artifact or action | (open: RELO-W2.8) |


**Action owners:** Vertex does not infer owners from sender metadata. Basic extraction reads an owner named in the signal text, including dotted aliases. When the model omits the owner or returns `unknown`, the parser tries an owner named in the returned action text; otherwise it returns `unknown`. An existing action that carries an earlier sender-inferred owner is retained for operator review rather than duplicated.

**Migration log shapes:** `read_migration_log()` loads rows written in either known shape, the full entry and the `from_version`/`to_version`/`applied_at` form. Reading never rewrites a row.

**Incremental projection scale:** `test_four_writers_scale_matches_full_rebuild_after_incremental_folds` adds 600 events on 200 entities and compares incremental folds with a full rebuild; `test_four_writers_hook_overlap_smoke` adds 12 events on 4 entities and asserts hook overlap. Live scale remains open (RELO-W2.10).

### 11.6 Next And Watch Contracts

**`vertex next` (`src/commands/next.py`):**
- `suggest_next_steps(...)` is a read-only ranking function that resolves the active issue from the latest confirmed archive entry and inspects the current draft manifest plus overrides.
- Edition mode is intentionally bounded to up to 3 deduplicated suggestions, sorted by hard-coded priority bands rather than free-form scoring.
- The command is advisory only: it emits suggested CLI commands and rationales, but does not write files, mutate review state, or call external providers.
- Goal mode loads deterministic recipes from `program.yaml -> goals`; validation fails if the goal or its step schema is missing or malformed.

**`vertex watch` (`src/commands/watch.py`):**
- `watch_program(...)` is a foreground loop, not a background service. It polls, prints cycle summaries, sleeps for `--interval`, and exits on Ctrl+C or test-bounded `max_cycles`.
- Default source resolution is cadence-aware and conservative: `ado` only unless intraday cadence proves an `icm` path is ready, in which case the default becomes `(ado, icm)`.
- Explicit source selection is gated by readiness validation before polling begins. `workiq`, `kusto`, and `icm` each fail fast with actionable readiness errors when auth/config/provider prerequisites are not met.
- The command shares the governed discovery substrate with gather/watch-scan helpers, so new signals, auto-review records, and trajectory updates are written through the same deterministic stores rather than a separate watch-only path.
- Analytics polling through watch or catchup loads saved WIQL queries from the selected program workspace, retaining its existing shared-knowledge and program-local precedence. The default workspace remains unchanged; previously retained signals are not rewritten (RELO-W2.4i).
### 11.6a Editorial-newsletter commands (`src/commands/magazine.py`)

The Typer group requires explicit `--program` and `--edition` on every command. The final v35 contract is:

| Route | Purpose |
|---|---|
| `vertex magazine plan new\|place\|drop\|content` | Create and revise an issue plan; `content --issue N --file F` sets issue-only `tiles`, `article_plugs` and `closing`. |
| `vertex magazine item new\|edit` | Create a typed item scaffold or revision-check an existing item. |
| `vertex magazine lint --issue N` | Run preview gates and write bounded, source-safe proposals. |
| `vertex magazine render --issue N [--check]` | Always write the review preview; `--check` evaluates release gates without writing and exits 1 for failed gates except pending MG-2. The ordinary preview exits 0. |
| `vertex magazine packets --issue N [--reminders]` | Issue current owner packets or unanswered-owner reminders and declare the next Owner Outlook handoff. |
| `vertex magazine replies add ...` | Record one revision-bound owner reply with a required excerpt. |
| `vertex magazine read` / `record` | Issue a bounded read plan and record a summary or save download. |
| `vertex magazine qa --issue N ...` | Record structural QA with a result, code and optional note. |
| `vertex magazine approve --issue N --stage save\|release` | Run the human-only save or sole release approval flow. |
| `vertex magazine approve --issue N --abandon-save --reason TEXT` | Reconcile and close an uncertain open save explicitly. |
| `vertex magazine intake import\|vet` | Import read/status results or propose and human-decide intake rows. |
| `vertex magazine status --issue N\|--intake [--json]` | Derive the current lifecycle and exact next actor/action. |
| `vertex magazine send --issue N` | Select the latest publish observation for the pin epoch by `observed_at` (append order breaks ties) and require a match, `page_layout_type: Article`, and an age of 0 to 120 minutes at send; print the published URL and Share > Send as email, confirm To/Cc (and empty Bcc), and record the human's `sent` or `failed`. If `sent` is recorded after the window or the release was withdrawn while waiting, ask for the actual send time: it must be from attempt start through now, within 120 minutes of publish, and strictly before any recorded withdrawal; record it as `sent_at` with later `resolved_at`. No prompt holds a lease; reload and revalidate after prompts, and refuse relevant changes while waiting. A withdrawn release cannot start a new attempt; `failed` always closes the identified pending attempt without publish evidence. Issue sends create no EML, and after a recorded `sent` a repeated send refuses without a new attempt. Corrections require new approval, publication and send; notices are written by hand. |
| `vertex magazine withdraw --issue N --arev K --reason TEXT` | Replace a release with a privacy tombstone. |
| `vertex magazine feedback record` | Append one validated, idempotent feedback row to the selected edition's `feedback.md`. |
| `vertex magazine feedback list` | Render all valid feedback rows in retained order. |

`confirm` and `attest` exit 2 with replacement guidance. `approve --stage release` is the only path that writes an archive revision and is the provider-read path for cited ADO revision verification. `approve --stage save` is the only route that records a save intent and issues `save.js`; no command executes provider JavaScript. `record` derives state only from the supplied read summary or observation; `record --sent` is removed in favor of interactive `send`. Approval stages, withdraw, `intake vet` in decision mode and send require a terminal and captured human identity. Intake, replies, read summaries, observations and script output are untrusted data. Removed-command behavior and approval-route reachability are contract-tested. The checked-in generated command reference remains authoritative for executable options.

The lane is built and tested against mocks. No live SharePoint save, publish or send through it has been qualified: Ved stopped the trial before any save and rejected the PowerShell approvals, typed prompts and script-pasting operator experience. A new specification replaces that experience. Human-only external authority remains unchanged. Ved command elapsed time is recorded in `ved_minutes` receipts and shown by `status`; `send` does not ask for off-terminal minutes, and `engagement.md` uses its plan's `ved_minutes` value rather than those receipts.

**C35-16 packet and reply handoffs.** `packets` and `packets --reminders` issue Outlook `.eml` drafts and declare one `ved` `outlook` handoff naming the generated packet files and the expected action, send the current drafts from Outlook. Issuing the files does not prove that they were sent. At lifecycle position `packets_out` with no admitted reply rows, `status` emits an `agent` handoff with `type: reply_search` whose expected evidence is the owner reply codes and source excerpts. The Outlook handoff ends only when `replies add` creates the corresponding revision-bound rows in `replies.jsonl` and `reply_excerpts.jsonl`; packet presence, an Outlook draft, command output or an unrecorded Owner statement is not closure evidence.

**C35-17 render preview handoff.** `render` writes `render/preview.html` and declares one `ved` `ui_action` handoff naming that file and the expected action, review the preview. The preview review is advisory and keeps no receipt, approval or lifecycle record. The lifecycle does not wait for preview-review evidence: after a lint-clean render, `status` proceeds to `packets`.

Feedback `record` requires `--date`, `--from`, `--request`, `--disposition` and `--note`; it accepts enum values or their normalized names and returns `recorded` for a new row and `duplicate` for an exact repeat. `feedback list` is read-only. `vertex doctor --edition <magazine-edition> --magazine` resolves exactly one magazine program without requiring a status edition and reports references, replies and Owner approvals, archive integrity, publish/send/metrics state and edition-ID isolation independently.

### 11.7 Scheduled Runtime and Runtime Alerts

Manual operation is the supported mode. Vertex never runs as a background service; any cadence comes from an OS-level scheduler invoking ordinary commands. Scheduled unattended operation must not be enabled until ADR-0019 (gather refresh mode) is amended or superseded and the contract below is qualified (open: RELO-W3.9). Scheduled-readiness checks are specified in §11.3.

**Scheduled run record (open: RELO-W3.9):** Each scheduled invocation must record job/trigger ID, executable and config hash, program and source scopes, execution principal, lease/fencing token, dependency graph, timeout, checkpoints, retry budget, alert route and terminal outcome. Missed or overlapping runs coalesce safely and must not create duplicate provider work or publication.

**Incremental operation:** Changed facts and edges invalidate only affected verdict, graph, planning, retrieval and context projections, reusing the existing event ledger, projection fold, checkpoints and `ProgramReality` facade (§9, RELO-W2.10). Content-addressed caches record their dependency set. Periodic full rebuilds and anti-entropy compare canonical outputs, and a mismatch blocks promotion (open: RELO-W2.10).

**Runtime alerts:** Alerts use `src/core/alerts.py`: `append_or_suppress_alert()` keys an open alert by `(category, entity_type, entity_id)` with severity, owner, `next_command`, cooldown, occurrence and suppression counts. No alert may contain sensitive source content. Required alert conditions (open: RELO-W3.9): missed/failed scheduled run; required-source freshness or checkpoint regression; provider schema/capability drift; telemetry sink loss; leaked/uncertain cost reservation; quarantine/dead-letter or reconciliation backlog; fact/checkpoint/snapshot storage corruption; backup/restore failure; budget, end-to-end latency, disk/memory or scale-envelope breach. Each links to a read-only diagnosis and exact next action.

**Off-host dead-man monitoring (open: RELO-W3.9):** Unattended operation requires a heartbeat observed outside the Vertex execution host:
- each scheduled run writes a signed, content-addressed heartbeat artifact with run ID, outcome and next-expected-run time and no sensitive source content;
- the observer is an existing enterprise monitor/SRE alerting route (ADR-0020 decision 18); no new Vertex service is permitted;
- two independent alert routes are required; the secondary must not share the primary's transport or credential;
- heartbeat signing-key storage and rotation, sequence and clock-skew semantics, observer health checks and flapping/false-positive handling must be specified before enablement;
- fault tests for host shutdown, scheduler disabled, credential expired before startup, disk exhaustion, local alert-store corruption and alert-provider failure must each produce an off-host alert within the ratified detection budget.

---

## §12 AI Layer

### 12.1 Safety Pipeline (`src/ai/_pipeline.py`)

```python
def process_generated_text(
    text: str, *, allowed_items: tuple[WorkItem, ...] = (),
) -> ProcessedAIText  # (text, cited_work_item_ids)
```

**4-stage sequential pipeline:**
1. **PII scrub** (`safety/pii_scrubber.py`): strip non-MS emails, phones, SSNs → `scrubbed_text`
2. **Injection detection** (`src/core/injection_detector.py`): regex scan for prompt injection phrases, delimiters, base64, data URIs, webhooks → reject with `AIPipelineError`
3. **Causality sanitization** (`safety/causality_sanitizer.py`): rewrite causal claims ("caused by" → "observed with")
4. **Grounding** (`src/ai/grounding.py`): every sentence must cite an allowed `WorkItem`; uncitable sentences removed

**Mandatory enforcement:** Every `src/ai/` generation path must call `process_generated_text()`. Direct re-implementation of any pipeline stage inline is prohibited. `tests/contracts/test_ai_safety_pipeline.py` enforces this via AST scan of all `src/ai/` modules — any AI output path that bypasses the wrapper fails the contract test. There is no opt-out path.

**Related, additive mechanism:** `src/ai/safety/ai_trace_sanitizer.py` + `ai_trace_capture.py` (§9.17.1) sanitize and optionally (opt-in only) durably capture prompt/response text for corpus-building — a different concern from this pipeline's output-shaping, and not a substitute for it.

### 12.1a AI Safety Boundary — schema gateway, semantic validation, fail-closed release audit (`src/core/ai_schema_gateway.py`, `src/core/quality_gates/ai_release_audit.py`)

The per-feature AI Safety Boundary named in `.archive/specs/arch-fix.md`
(originally `AF-1`/`AF-2`/`AF-3`) is documented by
`governance/ai-call-inventory.md`. That inventory deliberately separates two
questions: the provider-expression disposition (`runner-adopted`, `legacy` or
`infrastructure`) and the separate application-consumer gate
(`opt-in-production`, runner-required or pilot/evaluation). `runner-adopted`
means the provider expression is owned by `StructuredFeatureRunner`; it does
not by itself claim that every application consumer is enabled for
production. The consumer baseline is the binding source for those gates.
Production-classified call sites and their current compatibility paths retain
the bounds-check → semantic-validation → QG-29 lifecycle sequence described
below. **One stated exception:** `anticipation_engine`'s
`program_id is None` branch applies bounds and semantic validation but cannot
write a durable QG-29 audit record because no program exists to own it.

**AISchemaGateway (`src/core/ai_schema_gateway.py`)** — schema-only bounds checking (deliberately never queries the Fact Store, keeping it a pure structural gate):
```python
def validate_bounded_payload(payload: Any, *, bounds: BoundsPolicy = BoundsPolicy()) -> None  # raises SchemaGatewayError
class SemanticValidator(Protocol): ...  # per-feature domain validation, e.g. RiskProposalSemanticValidator
```
Called on both the outbound request payload (before the provider call) and the inbound response (before parsing) at every call site. A feature may supply its own `SemanticValidator[T]` implementation for domain-specific checks beyond bounds (e.g. `program_synthesizer`'s validator enforces "every recommendation must cite an `item_id` actually present in the assembled request").

**Release-audit lifecycle (`src/core/quality_gates/ai_release_audit.py`, QG-29)** — a durable, immutable event trail every AI-generated output must pass through before consumption:
```python
class AIRunState(str, Enum):  # PLANNED -> REQUESTED -> RESPONDED -> SCHEMA_VALIDATED -> SEMANTICALLY_VALIDATED
class ReleaseTerminal(str, Enum):  # RELEASED | REJECTED | FALLBACK | DISCARDED
class ApplicationReceipt(str, Enum):  # RENDERED | PROPOSED | APPLIED | NOT_APPLIED | FAILED

def record_ai_run_lifecycle(*, program_id, ai_run_id, feature, state, prompt_version, policy_version, programs_root) -> None
def record_ai_release_decision(*, program_id, ai_run_id, terminal, reason, validator_finding_count, programs_root) -> None
def record_ai_application_receipt(...) -> None
def is_ai_output_released(ai_run_id, *, program_id, programs_root) -> bool  # the only Zone-A-safe consumer read
```
Three separated concerns, matching the original arch-fix design: run lifecycle (five states, each a ledger event), a consumption-authorization terminal (`RELEASED` required before any consumer may read the output — `is_ai_output_released()` is the sole check a Zone A read path may call), and an application receipt recorded strictly after consumption. A run that fails schema or semantic validation is discarded/rejected before ever reaching `RELEASED`; nothing bypasses this to force-consume an unreleased output.

**Release-ledger read containment (RELO-W0.15r):** Release checks use the existing non-repairing, program-scoped ledger read. Invalid envelopes or foreign-program records raise rather than authorize a surviving subset, and invalid encoding or read errors propagate without rewriting the ledger. An absent ledger still means no recorded release. This does not verify event hashes, complete payload validity, concurrent capture or every AI consumer.

The dependency runner uses this read to verify its cache's originating release and content/identity digest; its bounded ordering, failure and authentication limits are specified in §9.17.1. `vertex ai-proposals generate --type dependency_blast_radius --structured-runner` is the first opt-in production caller (RELO-W1.3/OD-13). Before dispatch it requires an attested OS principal, pins the current program fact snapshot, labels the operator-supplied spans and binds that context to the runner. The flag is default-off and is rejected for every other proposal type; their command paths retain the legacy generator.

**Pilot dual-path pattern:** two comparison features (`decision_brief_advisor`, `program_synthesizer`) route through `DeterministicContextCompiler` (§12.1b) on opt-in pilot paths, and the dependency blast-radius proposal command now provides the first opt-in production-caller migration through the complete structured runner. The comparison features retain their blind A/B commands and record judgments through `src/core/blind_ab_comparison.py`; the dependency path retains the legacy generator as its default until caller parity, cache, cost and release behavior are qualified. All paths retain the AISchemaGateway/QG-29 lifecycle and no opt-in runner path is a launch-qualification claim. The adapter inventory in `governance/ai-call-inventory.md` records additional opt-in integrations across report drafting, claim extraction, anticipation, routing, review and synthesis. Testable function parameters exercise many of these paths. Production caller activation requires request-bound provenance, parity and provider qualification.

**Blind-review input integrity:** Both pilot commands use `src/commands/blind_ab_prompt.py` to normalize case and whitespace and require a preference of `a`, `b`, `tie` or `neither` and a critical-error answer of `y`/`yes` or `n`/`no`. Invalid answers produce fixed guidance and are re-prompted without recording a judgment or rerunning either AI path. An interrupted or end-of-input review writes no judgment for the current item; already recorded items remain. For compatibility, an injected prompt callback returning an empty critical-error answer still means no, while the actual Typer prompt requires an entered value. The direct record writer rejects invalid choices and non-boolean candidate mappings or critical-error flags with a fixed `ValueError` before creating or appending a journal. Its `critical_error=False` default remains compatible. Historical records are not repaired or reclassified: the existing reader still defaults a missing `critical_error` to false and coerces retained values with `bool`. Independent evaluation and the existing BL-D3 decision and approval requirements remain unchanged.

**Blind-review read containment:** The active comparison journal is read without automatic repair. Malformed or non-object JSONL, invalid encoding or read errors, missing or mismatched program identity on any row, and selected-surface records that cannot be constructed raise a fixed `StateError`; the program check precedes surface filtering. Both pilot summaries report a content-free error on stderr and exit 2 without a tally or recommendation. An absent or empty journal remains empty. No historical judgment or checksum is rewritten, and valid surface filtering and the existing BL-D3 rule are unchanged. This does not authenticate provenance, verify checksums or all retained fields, validate off-surface record content, account for rotated journals or concurrent writes, or qualify historical judgments.

**Shared JSONL rotation and migration:** `jsonl_utils.py` allocates a new same-second numeric suffix above the existing matching maximum and lists numeric suffixes in numeric order. Nonnumeric suffixes for that timestamp sort before numeric ones; other noncanonical names use lexical fallback. For timestamp-plus-numeric filenames, listing applies the requested stem glob to the stem encoded before the timestamp; rotation escapes glob metacharacters in its literal stem. Windows name matching is case-insensitive. Retention preserves the just-rotated segment and prunes previously retained matching segments in listing order as needed; the default limit of five rotated segments and active-file checksum behavior are unchanged. Candidate JSONL-to-SQLite migration reads the listed segments before the active file and retains the first duplicate candidate ID, so a future migration can select a different duplicate payload than under the former lexical order and excludes canonical-form names assigned to another encoded stem. Existing databases and journals are not rewritten. Legacy names remain prefix-matched and can ambiguously select another stem for deletion or import; a legacy convention can also give a canonical-form name a different intended owner. Retention can delete segments; filenames cannot establish complete or chronological history after suffix reuse, noncanonical naming or clock regression. Legacy ownership, concurrent rotation and historical recovery remain unqualified.

**Production proposal evidence pairing (RELO-W1.15):** Risk, governance-decision-brief and dependency-blast-radius generators discard unequal evidence-reference/text counts after PLANNED and before REQUESTED, policy/cache lookup or provider invocation. Existing discard auditing and matched/direct-empty behavior remain; unsupported risk-CLI empty input stays unsupported. No truncation/padding is permitted. Client construction precedes this generator boundary; pilot migration, citation semantics and historical releases remain unchanged.

**Runner batch admission (RELO-W1.8):** `StructuredFeatureRunner.run_batch()`
requires distinct nonblank result keys before processing any item. A configured
batch uses its item IDs; the per-item fallback retains request-hash keys when
provided and index keys otherwise. Collisions and invalid keys raise `StateError`
without including the key. An explicit batch size must be a positive integer;
`None` remains uncapped, and an unused size on the per-item fallback is unchanged.
Rejection precedes cache, handler, context, reservation, provider and decision
work. This validation does not authenticate identities or migrate production
callers, and the released-model cache remains outside the batch path.

**Runner call-slot reservation:** A frontier invocation reserves its bounded
remote and frontier call counters together in one ledger transaction. If
either ceiling is exhausted, that invocation consumes neither slot and the
fallback names the exhausted ceiling, including when it abstains or is
otherwise non-released. Existing non-released fallback status, evidence and
other limitations remain intact; a released fallback is still relabeled as
deterministic fallback. A precommit SQL failure also rolls back both updates.
Single-kind and unbounded reservations retain their existing behavior; slots
already reserved before an uncertain provider outcome remain consumed. Existing
counter history is not repaired. Commit-outcome recovery, cost reservation,
ceiling values and production runner integration remain outside this correction.

**Runner call-slot state integrity:** Each bounded limit must be a nonnegative
integer, excluding booleans. For each bounded counter, the retained SQLite
value must be a nonnegative integer; invalid limits or retained values raise a
fixed, content-free `StateError` before the provider callback. At SQLite's
maximum integer, ordinary exhaustion remains a ceiling outcome; a requested
increment beyond that storage boundary is refused. Refusals roll back the
transaction's counter changes. Unbounded counters are neither read nor updated.
This validates the stored representation, not its provenance, and does not
repair historical counters or resolve the scope-key limitation below.

**Bounded exact packing and selection identity (RELO-W1.2, W1.5 partial):** Estimators that declare `incremental_estimates` use the linear packing path. All other estimators use exact whole-prefix greedy packing, bounded at 8 MiB of cumulative estimator input; exceeding the bound raises `ContextPackingUnavailable` with no partial prompt and no dispatch. `CompiledContext` and the persisted manifest store `selection_identity_v1` (`src/core/selection_identity.py`) beside `prompt_hash`; a legacy manifest without it reads as `unverified`. A released-runner cache identity now includes the verified selection ID and refuses cache reuse when the compiled and manifest values differ or fail the structural identity contract. The shared seven-day TTL and release binding are defined above; authentication of caller-supplied identities remains outside the cache layer.

**Runner call-slot scope limitation:** The current scope key joins program,
run, feature and policy identifiers with `:`. Admitted identifiers containing
that delimiter can make distinct tuples share a counter, causing one tuple
to exhaust another's ceiling. Identity admission, a collision-free encoding
and treatment of retained counters require a compatibility decision.

**Runner budget refusal:** A `BudgetExceeded`, `BudgetConfigurationError`,
`BudgetStateError` or `AIPreflightError` from the provider callable produces
a non-retryable fallback with the respective `budget_exceeded`,
`budget_configuration_invalid`, `budget_state_invalid` or `ai_preflight_failed`
limitation, including when that fallback is not released. Other non-released
fallback fields remain intact, and a released fallback keeps its existing
deterministic mapping. For these failures the runner's `frontier_called`
decision records that it entered the provider callback, not proof of an
external dispatch. The exception alone does not distinguish a pre-dispatch
refusal from a failure after dispatch; the runner does not release call slots
or alter the cost ledger. Later independent batch items retain their existing
admission behavior.

**Runner compiler rejection:** Single and batch outcomes retain the existing
unreleased evidence-gap status and rejection details and direct the operator to
resolve the issue without dropping required evidence or bypassing safety checks.
The runner does not dispatch, invoke fallback or reserve a call slot for that
rejection.

### 12.1b Deterministic ContextCompiler (`src/core/context_compiler.py`)

The mandatory evidence-assembly stage every AI feature's context must be compiled through before prompting — replacing ad hoc context-building with one auditable, deterministic pipeline:

```python
class ContextCompiler(Protocol): ...
@dataclass(frozen=True, slots=True)
class EvidenceSpan:  # evidence_id, source_family, text, required, origin, trust_level, verification_state, injection_screen, salience_inputs, token_estimate
@dataclass(frozen=True, slots=True)
class ContextCompileRequest:  # program_id, edition_id, feature, prompt_version, system_instructions, output_schema_text, required_evidence, optional_evidence, max_input_tokens, reserved_output_tokens, per_source_quotas
class DeterministicContextCompiler:
    def compile(self, request: ContextCompileRequest, *, validation_context: ValidationContext) -> CompiledContext  # raises ContextCompileRejected
```

Ordered stages: privacy filter → injection screening → required-evidence reservation (a required span that can't fit raises `ContextCompileRejected` rather than silently dropping it) → entity/authority filtering → dedup → deterministic salience ranking → per-source quotas → token-budget packing → manifest emission. The emitted `ContextManifest` records exactly what evidence was included/excluded and why, giving every compiled prompt an audit trail. `decision_brief_advisor`'s pilot path (§12.1a) is the reference caller: required spans (current text, evidence delta, prior AI proposal, stale claims) plus optional spans (ranked signals with decaying recency salience, KPI/vitality summaries) — the compiler's own quota/token-budget logic replaces what used to be a hardcoded `[:6]` truncation.

**Program identity admission:** Before screening or token estimation, the
compiler requires a bare request program identifier equal to the validation
context's program identifier. Otherwise it raises a fixed
`ContextCompileRejected` without writing a compiler-owned alert or manifest.
The manifest-path helper also rejects non-bare program or hash components with
`StateError`. Both checks use the existing lexical identifier rule; they do not
authenticate identity, validate a hash digest or establish physical filesystem
containment. On paths that reach compilation, the structured runner returns an
evidence gap without fallback, call reservation or provider dispatch; its
earlier deterministic fast paths need not compile. Both program-synthesis
entry points may record caller-owned lifecycle state before compilation, but
the event-log boundary rejects non-bare selectors before that state is written.

**Budget input admission:** The compiler requires nonnegative integer input
and output-reservation budgets, excluding booleans, before screening,
estimation or compiler-owned alert/manifest writes. Every token estimate used
by the compiler must also be a nonnegative integer, excluding booleans.
Invalid values raise a fixed, content-free `ContextCompileRejected`; zero
remains valid. This validates the estimator's output shape, not its accuracy
or equivalence to provider billing. On compiled paths, the structured runner
reports an evidence gap without fallback, call reservation or provider
dispatch. Valid callers can still perform their own lifecycle writes before
compilation.

**Evidence requiredness admission:** Every span in `required_evidence` must
declare `required=True`, and every span in `optional_evidence` must declare
`required=False`; non-boolean values are not coerced. After identity and
budget admission, the compiler rejects a mismatch with a fixed, content-free
`ContextCompileRejected` before screening, estimation, or compiler-owned
alert or manifest writes. Valid selection and rendering are unchanged. On
compiled single and batch runner paths, rejection produces an evidence gap
without fallback, call reservation or provider dispatch; the single path
also stops before released-result lookup. Pre-context fast paths and any
caller-owned writes before compilation remain unchanged.

**Source-quota admission, partial:** Before screening, estimation or
compiler-owned alert/manifest writes, the compiler snapshots the supplied
quota mapping and requires string keys and nonnegative integer values,
excluding booleans. A malformed mapping or entry raises a fixed, content-free
`ContextCompileRejected`, even when the entry is unused. The admitted
snapshot is used for quota selection, so later caller mutations do not alter
that compilation. Quotas apply to optional evidence; zero and missing entries
remain unlimited, while required evidence is not quota-limited. No additional
source-family naming rule is imposed. Compiled single and batch runner paths
report an evidence gap without fallback, call reservation or provider dispatch;
the single path also stops before released-result lookup. Pre-context fast
paths and earlier caller-owned writes remain unchanged. Mandatory quotas for
provider-bound production features, concurrency during snapshot creation and
broader compiler qualification remain open.

**Salience-input admission, partial:** After screening and span token
estimation, but before optional redundancy collapse and ranking, the compiler
snapshots each surviving optional span's salience mapping. Its
`source_authority` and any factor used by the configured weights must be
integer or floating-point values in the inclusive range 0–1, excluding
booleans. A malformed mapping or consumed value raises a fixed, content-free
`ContextCompileRejected` before compiler-owned alert or manifest writes.
Missing factors still default to zero; unknown unweighted factors, required
spans and hard-excluded optional spans retain their existing handling.
Selection uses the admitted snapshot, so later caller mutations do not alter
it. On compiled single and batch runner paths, rejection produces an evidence
gap without fallback, call reservation or provider dispatch; the single path
also stops before released-result lookup. Screening, token estimation,
pre-context fast paths and earlier caller-owned effects can already have
occurred. This does not validate weight policy, guarantee concurrent mutation
during snapshot creation or qualify the compiler.

**Salience-score containment, partial:** After screening, span estimation,
salience-input admission and duplicate collapse, each surviving optional
span's weighted score must be finite. A non-finite score, or a `TypeError` or
`OverflowError` during its calculation or finiteness check, raises a fixed,
content-free `ContextCompileRejected` before quota selection, packing or
compiler-owned alert or manifest writes. Existing finite ranking behavior is
unchanged; weights are not evaluated when no optional span reaches ranking.
Compiled single and native-batch runner paths report an evidence gap without
fallback, call reservation or provider dispatch; the single path also stops
before released-result lookup. Screening, token estimation, pre-context fast
paths and earlier caller-owned effects can already have occurred. This
containment does not define weight ranges or normalization, guarantee exact
arithmetic, or qualify the compiler.

**Screening-verdict admission:** Before screening, estimation or
compiler-owned alert/manifest writes, the compiler rejects evidence whose
screening verdict is not `pass`, `flagged` or `excluded`, using a fixed,
content-free `ContextCompileRejected`. Valid verdict handling is unchanged.
Compiled single and batch runner paths return an evidence gap without
fallback, call reservation or provider dispatch; the single path also stops
before released-result lookup. Pre-context fast paths and earlier caller-owned
effects remain outside this boundary. Validating a verdict does not
authenticate an upstream screening result.

**Default compiler-tokenizer failures:** For nonempty input, the default
compiler estimator uses the core budget helper's strict backend resolver. A top-level
`ModuleNotFoundError` naming `tiktoken` retains the character heuristic; the
exception name is an import signal, not independent proof of absence or
package integrity. An unrecognized model's documented name-lookup
`KeyError` retains the `cl100k_base` fallback. Other expected import,
name-lookup, encoding-loading or ordinary-encoding failures become a fixed,
content-free `ContextCompileRejected`; unexpected failures propagate. On
compiled single and batch runner paths, the handled rejection produces an
evidence gap without fallback, call reservation or provider dispatch; the
single path also stops before released-result lookup. Pre-context fast paths
and caller-owned earlier writes remain unchanged. The estimator retains a
successfully resolved backend even if a later encoding call fails; it does not
silently switch to the heuristic. Direct strict-helper calls resolve per call,
and other callers of the core helper retain its legacy fallback behavior.
The backend label does not authenticate tokenizer assets or establish
provider framing or billed token counts.

**Literal tokenizer markers:** When a real `tiktoken` encoding is available,
the core budget helper and provider-specific estimator count literal special
token markers as ordinary text in that encoding. This also applies to the
joined system and user text used by `AIClient` before its cost reservation.
After a provider-specific encoding is resolved, `ValueError`, `TypeError`,
`RuntimeError` and `OverflowError` from ordinary encoding become a fixed,
content-free `ContextCompileRejected`; other exceptions propagate rather than
producing a heuristic estimate. A compiled single or batch runner reports the
handled rejection as an evidence gap before its frontier call-slot reservation;
the single-item path also stops before its released-result lookup. When
`AIClient` uses that estimator for an enabled cost reservation, its existing
non-retryable preflight error occurs before the affected reservation or
dispatch; a prior uncertain attempt remains reserved. Pre-context fast paths
are unchanged. The provider factory selects a separately identified heuristic
when the top-level `tiktoken` import raises `ModuleNotFoundError` naming
`tiktoken`, or when a deployment is unrecognized. Missing submodules or
dependencies and other import failures propagate; the exception name is an
import signal, not independent proof of package integrity. Its model-name
lookup uses `encoding_name_for_model()` and treats its documented `KeyError`
as unrecognized; other lookup failures and subsequent encoding loading
failures propagate instead of selecting a heuristic. Explicit legacy
overrides and successful-estimator caching remain unchanged, and failed
construction is not cached. Raw construction exceptions can expose library
details; the guarded AI preflight boundary provides its own content-free
error. These checks do not authenticate tokenizer assets or establish provider
framing or billed counts.

**Rendered-budget accounting, partial:** The compiler estimates the complete
required prompt and each of the first two quota-kept optional candidates.
Later optional candidates still use separately estimated span and separator
costs, so a fitting span can be excluded or the final check can reject a
usable smaller selection. The complete selected prompt is checked before
returning; an over-budget result is rejected before persisting a manifest.
Newly returned and newly persisted manifest totals reflect the selected estimator;
existing content-addressed manifests are not rewritten. The estimator may use a
character heuristic and does not establish provider-billed tokens or separate
message framing. Exact bounded packing and scale qualification remain open.

An explicitly supplied token estimator or injection detector is used without
truth-testing the object; only `None` selects the corresponding default. This
does not authenticate either dependency or qualify its behavior.

If writing a context-budget alert raises `OSError` or `StateError`, the
compiler logs a content-free warning and preserves the QG-32 rejection.
This warning is not durable run-health or release-audit evidence.

If best-effort context-manifest persistence fails, the compiler retains its
in-memory result and logs a fixed warning without the exception, traceback,
path, identifiers or content hash. This does not provide the required
persistence outcome in run health or release audit, repair earlier logs or
qualify persistence recovery.

**Manifest publication and collision diagnostics, partial:** A new manifest
is written to a same-directory temporary file, then published without replacing
an existing destination via a hard link, or via a no-replace rename on
Windows if linking fails. An existing or concurrently published manifest is
read with a bounded byte limit and compared with the current stable metadata;
specified malformed, unverifiable or different records produce content-free
warnings and are not rewritten. On Windows, permission-denied verification
reads are retried up to five times at 10 ms intervals before the existing
unverifiable warning. A valid UTC compilation timestamp and finite,
nonnegative duration may differ. The prompt hash alone does not uniquely bind
all manifest metadata, and a warning is not a durable persistence outcome or
recovery contract. On non-Windows filesystems without hard-link support,
persistence now fails with a warning even where the previous direct write
could succeed. Controlled same-host Windows tests cover a two-process collision
for hard-link publication and the simulated no-replace-rename fallback.
These tests do not establish general concurrency, cross-host, crash,
power-loss or filesystem durability; the writer does not explicitly sync the
file or directory.

Compiler rejection is terminal for that attempted context: callers must not
rebuild an ad-hoc prompt or reuse a cached release to bypass it. The
program-synthesis context-gateway path returns an unreleased, discarded outcome
with required-evidence/budget review guidance before provider/cache access.
The existing comparison caller skips human judgment when either path is
unreleased; prior released synthesis history remains unchanged. This does not
promote the pilot or qualify production runner/snapshot/principal integration.
**Required-evidence admissibility.** Only compact authoritative facts may be marked required: target entity identity and current revision; explicit approved facts needed to answer the request; quality/safety instructions; the output schema; and a material unresolved contradiction or evidence gap. Whole narrative files, full risk registers, entire knowledge stores and every item summary must not be required evidence. A required span hard-excluded by injection screening rejects compilation as an evidence gap.

**Overflow sequence.** On overflow the compiler must, in order: (1) remove optional spans by deterministic salience and quotas; (2) collapse repeated facts while merging provenance; (3) apply bounded extractive compression to long required facts without changing values; (4) split a batch by stable item ID where allowed; (5) otherwise reject the attempt with the typed `context_required_overflow` reason. No unbounded prompt path is permitted. Duplicate collapse retains the highest-authority rendering, merges unique provenance references and records every loser as `redundant_duplicate`. Required-span compression is conservative: it collapses whitespace and removes only repeated normalized extractive units; it never rewrites a retained literal or value. If a required context still does not fit, the compiler raises `ContextRequiredOverflow`; batched callers deterministically bisect that chunk by stable item ID and produce the same typed rejection for an unsplittable item (RELO-W1.2).

**Context telemetry.** Every successful compilation records raw candidate count and tokens, rendered included tokens, reserved output, included/excluded evidence counts, exclusion reasons, source distribution, dedupe ratio, compile latency, truncation, evidence gaps, merged provenance references and the manifest persistence outcome. `ContextManifest` carries included IDs, `ExcludedSpan` reasons (`quota_exceeded | token_budget | redundant_duplicate | injection_excluded | privacy_filtered`), `source_distribution`, `token_estimate_total`, `reserved_tokens`, `truncated`, `compile_ms`, `raw_candidate_count`, `raw_candidate_tokens`, `included_evidence_count`, `excluded_evidence_count`, `dedupe_ratio`, `evidence_gaps`, `manifest_persistence_outcome`, `compressed_required_count` and `included_provenance_refs`. Persistence remains best-effort; its actual `persisted`, `existing` or `failed` result is returned on the in-memory manifest, while a newly persisted manifest records the expected `persisted` outcome. A failed persistence attempt does not turn the context into a success-shaped durable audit record (RELO-W1.2).

**Complexity and scale contract.** "Normal artifact" is not an acceptance category. Compiler benchmark classes are defined by candidate-span count, total raw bytes/tokens, provenance references per dedupe group, source count and required-span count. Provisional lower-bound classes are 1,000 spans / 250,000 raw tokens; 10,000 spans / 2,500,000 raw tokens; the observed p99 live artifact class; and at least 2× the projected post-remediation p99 evidence volume for the declared scale profile (including full-revision, document, attachment and long-horizon inputs). The compiler must stream candidate metadata, bound retained text and use indexed/content-hash dedupe rather than pairwise comparison. Above the certified envelope it must return `context_scale_exceeded`, record the scale dimensions and apply stable partitioning or deterministic fallback, never an unbounded slow path. The whole-prefix packing bound (`ContextPackingUnavailable`, §12.1a) is implemented; ratified classes and `context_scale_exceeded` are not (open: RELO-W6.10).

### 12.1c Structured Feature Runner — mandatory feature boundary (`src/ai/structured_feature_runner.py`)

`StructuredFeatureRunner` composes the tier router (§12.2a), the context compiler (§12.1b), the provider client and its cost guard (§12.2, §12.5), the schema/semantic gateway and QG-29 release audit (§12.1a), and the released/deterministic caches into one mandatory execution path. It is one façade over independently testable, provider-neutral seams, not one object owning every concern. The micro-contracts already specified in §12.1a, §12.1b and §10 (runner admission, call slots, cache identity/integrity, batch admission) refine this contract; this section states the binding shape.

**Feature registration.** Each feature registers one reusable `StructuredFeatureSpec[RequestT, ResponseT]`:

| Field | Contract |
|---|---|
| `feature`, `prompt_version`, `schema_version`, `response_type` | Required identity; `response_type` is enforced on every fresh and cached value |
| `task_class` | Required; one of the task classes below |
| `deterministic_handler`, `local_router_name` | Optional lower tiers, tried before context compilation |
| `fallback_handler` | Required; produces the typed non-provider outcome |
| `semantic_validator` | Required; returns `ValidationResult(valid, reason, limitations, evidence_refs)`; only `valid is True` releases |
| `build_context`, `call_provider` | Provider path; `call_provider` owns `AIClient` invocation and its cost reservation — the runner never adds a second reservation against another `CostGuard` |
| `max_remote_calls_per_run`, `max_frontier_calls_per_run` | Call-count ceilings (§12.7) |
| `request_hash`, `deployment_fingerprint`, `validator_version`, `serialize_response`, `deserialize_response`, `deterministic_engine_version` | Cache opt-in; all-or-nothing per cache |
| `item_id`, `build_batch_context`, `call_provider_batch`, `max_batch_size` | Batch opt-in |

**Typed outcome.** The runner returns `FeatureOutcome[T]` (`status`, `value`, `tier`, `limitations`, `evidence_refs`, `retryable`, `next_action`), never an unqualified value. `FeatureOutcomeStatus` is closed: `released | deterministic_fallback | abstained | partial | blocked | unavailable | evidence_gap`. `value` is meaningful only for `released`, `deterministic_fallback` and `partial`; callers must branch on `status`. Every non-released outcome carries typed limitations, evidence, retryability and an exact next action. Fallback relabels only a `released` outcome to `deterministic_fallback`; every other non-released status passes through unchanged, so none can surface as released.

**Collaborator seams.** The required collaborator roles map to injectable seams: tier executor → pre-context fast path (deterministic cache, `deterministic_handler`, local routers); context provider → `build_context`/`build_batch_context` over `DeterministicContextCompiler`; provider invoker → `call_provider`/`call_provider_batch`; response validator → `semantic_validator`; released cache → `ReleasedResultCache`/`DeterministicResultCache` (constructor-injected); execution recorder → `decision_sink`; release policy → the closed outcome vocabulary; budget reservation store → `AIClient`'s internal `CostGuard`. Snapshot pinning and execution-principal/authorization binding are supplied by the caller as `RunnerContext` identities; the runner does not authenticate them (open: RELO-W2.8).

**Execution order.** For each request the runner must:

1. resolve policy and execution mode;
2. bind the pinned `RunEvidenceSnapshot`, execution principal and authorization profile (caller-supplied, open: RELO-W2.8);
3. build a stable typed request identity;
4. read the optional deterministic-result cache (keyed without model context);
5. run the deterministic handler;
6. run the registered certified local router;
7. compile and persist bounded context from the pinned snapshot (§12.1b);
8. build the released-model cache key from the compiled manifest and load only a previously released typed envelope;
9. select the remote-economy or exceptional frontier deployment by certified task policy;
10. atomically reserve the applicable call slots and the worst-case chain cost;
11. call the provider with a field-level JSON schema;
12. validate the typed response against its schema;
13. run grounding, semantic, privacy, audience and release audit;
14. settle, release or quarantine the cost reservation according to a definite or uncertain provider outcome;
15. cache only the released typed envelope;
16. emit tier, context, provider, validation, release and cost telemetry;
17. return the typed outcome.

Compiler rejection (step 7) is terminal: no fallback ad-hoc prompt, no call reservation and no provider dispatch.

**Direct-call prohibition.** `AIClient.chat()`/`.structured()` may be called only by the runner, by explicitly allowlisted low-level provider tests, and by migration shims that carry a removal card and deadline. The provider-invocation inventory and its ratchet (§10, RELO-W1.6a) enforce this statically; production-caller qualification of every migrated feature remains open (open: RELO-W1.6).

**Task classes and tier policy.** `task_class` is one of `routing`, `classification`, `structured_extraction`, `synthesis`, `evaluation`, `style`, `retrieval`, `planning`, with these policy defaults:

| Task class | Required lower tier | Remote-economy default | Frontier-model default |
|---|---|---|---|
| routing | deterministic + local abstention | prohibited after shadow | prohibited |
| classification | deterministic or local | prohibited after shadow certification | prohibited |
| structured_extraction | deterministic residual filter | allowed if certified | exception only |
| synthesis | deterministic fact assembly + cache/compiler | preferred remote tier | only with certified quality lift |
| evaluation | deterministic metrics first | separate certified judge only | prohibited by default |
| style | deterministic hard constraints | same synthesis call preferred | no separate critic |
| retrieval | exact/FTS/BM25 and ACL filter | prohibited | prohibited |
| planning | deterministic optimizer/constraints | explanation only | prohibited by default |

`StructuredFeatureSpec.task_class` is currently an unvalidated string and these defaults are not enforced at dispatch (open: RELO-W1.12).

**Local router registry.** Local routers implement the provider-neutral `LocalRouter` protocol (`route(request) -> TierResult | None`, `None` = abstain) and are registered by name in the runner's injected router mapping, selected by `AIFeaturePolicy.local_router`. The registry is configuration-driven and open-ended: a new source registers an artifact, feature/task-class compatibility, input/output schema and certification record without changing the runner core; source-specific fields terminate inside the registration adapter. Every local router must return confidence and evidence, abstain below its certified threshold, be deterministic for a fixed model/index version, expose a signed model/index identity, pass privacy and local-artifact integrity checks, and have a kill switch. The approved baseline technique is declarative aliases plus SQLite FTS5/BM25 and `rapidfuzz`; embeddings are separately gated. `VERTEX_AI_LOCAL_ROUTER_SHADOW=1` explicitly enables observe-only routing for `intent_catalog_v1`, `m365_topic_v1`, `prose_residual_v1` and `activity_label_v1`. Intent, M365 and prose use the shared bridge; `activity_label` is registration only without a production feature caller. Shadow routing records only feature, router name, artifact identity, state and confidence; it never supplies a response, alters dispatch or contributes a local-hit telemetry outcome. Observer failures are isolated and logged without input or exception text. Gather's low-confidence reroute observes the already-computed keyword decision at the caller without a provider call, prompt text or call-count change. The lexical baselines are not live qualified; embeddings remain separately gated (open: RELO-W1.7).

**Remote and frontier call ceilings.** `CallCeilingLedger` holds separate hard atomic `remote` and `frontier` counters in `programs/<id>/runtime/ai_call_ceilings.sqlite3`, scoped by program, run, feature and policy version. Exhaustion is checked before dispatch — an exhausted ceiling never starts a request — and appends `remote_cap_exhausted` or `frontier_cap_exhausted` to the outcome's limitations. A remote-economy call must not be counted or labeled as a frontier-model call; the runner currently reserves both counters for every provider dispatch because the selected launch profile has no distinct frontier lane (open: RELO-W1.10).

**Cost reservation contract.** Cost admission follows:

```text
available = budget - settled_cost - active_reservations
reserve(estimated_input + max_output_cost)        # worst case of the allowed deployment/retry chain
provider_call()
settle(reservation, actual_cost)                  # definite outcome
release(reservation)                              # proven non-dispatch only
retain_at_worst_case(reservation)                 # timeout/unknown outcome
reconcile(reservation, provider usage/billing evidence)
```

Primary and fallback deployments share one logical request and one reservation ledger. `BudgetExceeded`, policy blocks, invalid schema and configuration errors are non-retryable. An uncertain provider outcome is neither released nor charged as zero: it stays reserved at worst case until reconciled (`CostGuard.reconcile_reservation`, `CostGuard.recovery_snapshot`; §12.2, §12.5). An uncertain reservation that expires without proof must move to an explicit unattributed-cost population under operator review (open: RELO-W6.10). Crash recovery, duplicate settlement, pricing-version change and uncertain usage are required fault scenarios (open: RELO-W1.14).

**Cache contract.** Two caches exist and must not be conflated:

- the deterministic-result cache, keyed by typed request, immutable snapshot subset, deterministic engine version and authorization profile;
- the released-model-result cache, consulted only after the compiled context manifest exists.

The released-model key must include feature, normalized request hash, context hash, compiler manifest key and selection identity, prompt version, routing and compiler policy versions, deployment-chain fingerprint, tokenizer ID, response-schema version, validator version, privacy/classification and execution classification, principal, and run-snapshot identity (`CacheIdentity`); an audience-authorization profile dimension is also required (open: RELO-W1.6). The cached envelope carries the released-content hash and release-audit run ID; only `RELEASED` output is cached. Authorization must be rechecked on every read, and invalid, revoked, privacy-excised or obsolete entries are evicted rather than replayed (current authorization and privacy-excision eviction: open: RELO-W1.6).

**Batching.** Only cache misses are batched, with stable per-item identity and per-item partial failure. Candidate batch features are decision-brief items, action-extraction residuals, missing report sections, prose-discovery documents and ambiguous M365 artifacts. A batch must not exceed the compiler, schema, cost or output-item-count (`max_batch_size`) budgets of the equivalent single calls. Native batches do not use the released-model cache.

**Execution taxonomy and model registry (`src/core/execution_taxonomy.py`).** Every AI unit of work carries an `ExecutionClass` (`deterministic | ai_assisted | ai_generated | external_effect`), orthogonal to the routing `Tier` (`cache | deterministic | local | frontier | none`). `ModelRegistryEntry` (`model_id`, `provider`, `purpose`, `execution_class`, `enabled`) is a declarative, in-memory projection of a persisted `ModelPin` (`model_pin_to_registry_entry`); deployment lifecycle stays with the pin. `validate_registry` reports `duplicate_model_id`, `unknown_execution_class` and `deterministic_model` (a model entry may not be `deterministic`); `check_model_use` reports `unknown_model`, `duplicate_model_id` and `disabled_model`. Each call must resolve to an unambiguous class, price/version, capability and metric population; runtime lookup beyond the single opt-in caller (§10, RELO-W1.12) and price/capability fields remain open (open: RELO-W1.12).


### 12.2 AIClient (`src/ai/client.py`)

```python
class AIClient:
    TIMEOUT_SECONDS = 20
    MAX_RETRIES = 2

    def __init__(
        self, deployment, temperature, budget_usd, *,
        endpoint=None, api_key=None, api_version=None,
        requests_per_minute=None, trace_context=None, ...
    )
    def chat(
        self, system, user, *, max_tokens=800, prompt_version=None,
    ) -> str
    def structured(
        self, system, user, *, parser, max_tokens=800, prompt_version=None,
    )
```

Budget guard: `_spent_usd >= _budget_usd` → raises `BudgetExceeded`.
Model input/output prices are loaded from the model-cost policy for the
selected deployment, not held as `AIClient` constants. Cost is computed
per call from the resolved policy and provider-reported token counts.
For a traced, guarded request, the client refuses before run reservation or
dispatch when its applicable process-local settled spend, retained reservation
estimates and estimated next-call cost exceed its feature budget. Equality
remains admissible under existing floating-point arithmetic unless settled
spend has already exhausted the ceiling. Admission and usage settlement are
serialized over that local state, but provider dispatch is not. Successful
settlement replaces the local estimate with actual spend; unsettled estimates,
including uncertain provider outcomes, remain held for the state's lifetime.
A settlement failure may retain both the estimate and already-recorded
actual spend.

After successful settlement, actual process-local feature spend strictly
above the feature ceiling raises `BudgetExceeded`; an actual run-ceiling
overrun takes precedence when both occur. Spend exactly at the feature ceiling
may return that response but prevents a subsequent call. This detects an
overrun after provider usage, not before or instead of the incurred cost.
When reporting a known run or feature overrun, `OSError`, `StateError` and
`UnicodeError` from trace writing produce a content-free log and do not mask
the budget exception or trigger deployment fallback. Other trace failures,
trace durability and provider billing remain unqualified.
The metadata trace's existing best-effort write block emits a content-free
warning when writing, serialization, locking or sync fails; it continues to
attempt telemetry without changing the provider outcome. A failed write may
have partially written or synced the trace. When telemetry append succeeds, a
known post-settlement run or feature overrun is recorded with
`budget_exceeded` status while preserving accounted usage. This does not
guarantee telemetry for pre-dispatch refusals or failures outside that trace
write block or in telemetry append. Failures caught by the existing telemetry
append handler emit a content-free warning without changing the provider
outcome or budget exception; this does not establish whether an append
partially completed or make telemetry durable.

When an existing post-reservation trace is written, it includes the returned
SQLite `cost_reservation_id` as an optional top-level field, separate from
caller metadata. Observe-only and other records without a returned reservation
omit it. The ID is scoped to the current edition ledger; copying, restoring,
deleting or recreating a ledger can reuse it. Disabled or failed traces,
crashes and reservation commits whose projection refresh fails before
returning a handle remain uncorrelated. The ID does not prove provider
dispatch, billed usage or successful reconciliation.

Returned cost-reservation handles are bound in memory to the resolved ledger
path. Settlement and proven non-dispatch release reject unbound handles and
handles bound to another path before opening the target ledger; equivalent
relative and absolute paths can use the same handle. Manually constructed
legacy handles without a binding can no longer be settled or released.
State-only `reserve` and amount-based `settle_reservation` remain available,
with internally reconstructed handles bound to their selected ledger. The
new refusal messages and default handle representation omit ledger paths;
paths are not added to AI traces or stored reservation rows. Path binding
prevents cross-ledger mistakes but is not authentication or a durable ledger
identity, and cannot detect replacement or restoration at the same path.

For a guarded request, the router obtains rate admission before each provider
attempt. Before a retry it retains the preceding attempt's reservation and
obtains a new one; only a successfully accounted attempt is settled. A known
budget, configuration or cost-state refusal stops before the next attempt and
does not trigger deployment fallback. This is incremental containment, not an
up-front reservation for the worst-case deployment and retry chain. Other
non-dispatch sites and uncertain-cost reconciliation remain open.

Within `reserve_call`, a `StateError`, `OSError` or `UnicodeError` from
projection refresh after the reservation commit occurs before that handle is
returned and before the guarded attempt can dispatch. The guard settles only
that identity-bound reservation at zero cost and zero calls, inserts its
non-dispatch release marker in the same SQLite transaction, and re-raises the
original refresh error without retrying the projection. Selected cleanup
errors produce a class-only `StateError` requiring reconciliation, which the
guarded client translates to non-retryable `BudgetStateError`. Ordinary
unexpected cleanup exceptions propagate unchanged to direct guard callers;
the guarded client converts them to a class-only, non-retryable
`AIPreflightError` with the standard exception chain suppressed. Inspectable
exception context remains available. A cleanup error does not establish
whether its transaction committed.

If the built-in router's initial execution-mode check or the current
attempt's rate-admission wait fails, the client can prove that attempt has
not reached the SDK. It settles the returned current reservation at zero cost
and zero calls and inserts its ID into `ai_cost_non_dispatch_releases` in the
same SQLite transaction. Ordinary zero-cost settlements have no release marker.
Only successful release and projection refresh remove the local feature
estimate. A failed release raises a non-retryable `BudgetStateError`; after a
commit followed by projection failure, SQLite can show the release while
JSON is stale and the local estimate remains held. The local admission error
becomes a non-retryable, class-only `AIPreflightError` and does not create a
provider trace or telemetry row for that undispatched attempt. Standard
tracebacks suppress the underlying exception chain, but its context remains
inspectable. Direct router callers without the callback retain their
existing exception behavior.

Previously dispatched uncertain attempts and reservations whose handles were
not returned outside the selected internal cleanup boundary remain held.
Provider failures, retry-preflight and backoff failures, interruptions and
other admission sites are not released by these changes. The client's earlier
observe-only check can still write its existing diagnostic before reservation.
Structured-runner call slots and the report-wide and unknown-cost gate
policies are unchanged.

When the pre-retry callback is reached, the existing best-effort trace and
telemetry path reports the preceding attempt with a fixed diagnostic. An
intermediate trace includes the returned reservation ID; the separate telemetry
row does not carry that ID. The new intermediate telemetry rows have `other`
status and unknown cost, and omit latency to avoid double-counting overlapping
logical-request durations. The final row retains the existing logical-request
latency. Feature summaries count those additional rows as calls and errors,
but sum only known costs, so failed-attempt billing can be missing from the
displayed total. Trace or telemetry failure can leave rows absent; selected
intermediate trace failures log a content-free warning without masking the
retry. Other trace failures remain unqualified.

For AIClient, `CostGuard.ai_calls` increments on accounted settlement rather
than every attempt, and structured-runner call ceilings can count the logical
request rather than internal retries. After settlement, the existing response
rule checks actual spend rather than actual spend plus retained estimates;
their combined value can exceed the ceiling without changing that response.
Provider billing, attempt-level call ceilings and operational cost
qualification remain open.

Within one fallback wrapper, lazy client creation is serialized and each
deployment reuses its client. When the wrapper uses the built-in `AIClient`,
whether supplied explicitly or selected by default, its deployment clients
share that local spend and outstanding estimates; their individual usage
statistics remain separate. A budget refusal stops fallback and can therefore
reduce backup availability. Other custom factories and replaced default
factories keep their existing arguments and do not receive shared state.
Standalone clients, separate wrappers,
processes and restarts do not share it. This wrapper lifetime is not a
durable program/run/feature/policy identity and can span trace contexts;
unguarded calls do not reserve a pre-dispatch estimate. A projection error
observed by the reservation preflight prevents a new reservation, but a
SQLite reservation may still remain committed without a returned handle when
cleanup fails or a later refresh raises outside the selected errors; that
estimate may be absent from local state (§12.5). The local check neither
pre-reserves the worst-case retry/fallback chain nor reconciles provider
billing; durable shared feature-budget enforcement remains open.
The feature budget must be a finite nonnegative number, excluding booleans.
An explicit `run_budget_usd` must also be finite and nonnegative; numeric strings
are accepted, and missing or `None` uses the feature budget. Invalid values
raise a content-free `BudgetConfigurationError`. A zero run budget raises
`BudgetExceeded` before the router is created; a zero feature budget blocks
before dispatch. Positive run budgets retain the existing durable reservation
path. For retained SQLite and legacy JSON state, negative, nonfinite or
malformed budget, spent and reserved amounts are rejected without exposing
their values. A stored zero budget is preserved rather than replaced by a
later supplied budget. Each guard's checked admission uses the lower of its
configured ceiling and the retained run ceiling, including the reservation
and checked-record transaction rechecks. A guarded client reports settled
actual spend exceeding that same ceiling as a run overrun, while still
recording already-incurred cost; exact equality remains allowed. Other active
reservations count for admission but are not actual spend for this post-usage
signal. The retained ceiling and `CostRunState.within_budget` remain unchanged,
and a lower ceiling supplied to one guard does not propagate to another.
Durable shared policy changes, complete cross-client enforcement and
qualification remain open. The selected deployment's input and output prices,
or the existing default when no deployment entry is selected, must be finite
nonnegative numbers; booleans, nonnumeric values and float-conversion overflow
are rejected. Pricing-loader `ConfigError` becomes a non-retryable,
content-free `BudgetConfigurationError` before cost-state or router creation.
Its original exception chain is suppressed in standard tracebacks; this does
not erase the retained exception context.

Before a traced provider request reserves run budget, the requested output
maximum and selected prompt estimate must be nonnegative integers, excluding
booleans; zero remains valid. Invalid counts or an unrepresentable or
nonfinite reservation cost raise a content-free `BudgetConfigurationError`
before cost-state mutation or provider dispatch. Arithmetic-overflow context
is suppressed in standard tracebacks, not erased. Existing trace, observe-only
and exhausted-feature-budget checks retain their precedence. The router may
already be constructed, and runner call slots reserved before the callback
remain consumed. This validates inputs and finite arithmetic, not estimate
accuracy, provider message framing, model limits or billed cost.

Before the first provider dispatch of a deployment-fallback chain,
`AIClient.open_cost_chain` requires a nonblank known `ai_feature` identifier
and a deployment-specific model-price entry for every deployment. The
compatibility default price remains available to standalone and legacy
per-attempt callers, but a fallback chain never treats it as a qualified
bound. A missing/unknown feature or an absent/invalid explicit price refuses
the chain before any ledger write or dispatch.
The worst case is (`MAX_RETRIES` + 1) attempts multiplied by the sum, over
deployments, of estimated input tokens times input price plus `max_tokens`
times output price. The first attempt's `CostGuard.reserve_call(estimate,
chain_total_usd=worst_case)` holds the whole worst case against the run
ceiling in the same SQLite transaction as that attempt's reservation
(`ai_cost_chains`). The wrapper's process-local feature budget reserves the
same whole-chain bound and transfers each drawn attempt out of that undrawn
remainder without double-counting it. Later attempts draw from the durable
hold through
`reserve_call(estimate, chain=...)`, recorded in `ai_cost_chain_draws`, without
adding reserved money; a draw exceeding the remaining feature or durable hold
raises `BudgetStateError`. Each
attempt settles its actual cost, uncertain-call reservations are never
released, and `release_chain` frees only the undrawn remainder when the chain
ends. Backup prompt sizes are estimated from the primary estimate. A
standalone `AIClient` and separate cost guards retain per-attempt admission;
non-`AIClient` providers cannot claim this whole-chain qualification. No new
monetary values are introduced.

Direct `CostGuard` constructor budgets, estimates, reservations and actual
amounts must be finite, nonnegative numbers, excluding booleans and strings.
Invalid amounts raise a content-free `StateError` before the affected operation
mutates state. Live `ai_calls` values must be nonboolean integers between zero
and SQLite's signed 64-bit maximum; retained integer strings and integral
floats remain readable, while malformed, fractional, negative, nonfinite,
boolean or out-of-range retained counts are rejected. A cumulative count
overflow is rejected before the affected ledger update or reservation
settlement. If that failure follows a provider response, client in-memory
usage and spend may already have been updated; the durable reservation remains
for reconciliation and deployment fallback does not retry.
`record_actual`, legacy settlement and per-call settlement also reject a
nonfinite resulting spend before persistence or reservation settlement.
These checks do not qualify other arithmetic. Recording actual spend and
unmatched legacy settlements reread the current SQLite run state under an
immediate write transaction; this prevents those cooperating updates from
replacing an intervening committed reservation, settlement or spend with an
older snapshot.

The checked compatibility `record()` retains its early run-ceiling preflight,
then rechecks spent plus reserved plus requested cost against the current
SQLite row in the same immediate transaction as its spend update. An
intervening cooperating update can therefore cause `BudgetExceeded`; equality
is allowed using the existing floating-point comparison and refusal message.
`record_actual()` and settlement still record already-incurred amounts
without this admission check. The later JSON projection is not part of the
ledger transaction. Standalone WorkIQ's separate `check()` and
`record_actual()` calls remain non-atomic.

Cost-guard SQLite connections use the existing bounded setup retry for
lock/busy errors. This retries connection and PRAGMA setup, not transactions
or provider calls. If a reader sees the database before `ai_cost_runs` is
created, it retries that exact missing-table error seven times with
exponential sleeps totaling 2.54 seconds. A persistently missing table and
other database errors remain explicit state failures; an invalid ledger is
not treated as empty. This bounds selected startup races, not all concurrent
initialization, filesystem or crash behavior.

After a provider response, both token counts must be nonnegative integers,
excluding booleans. Missing, malformed or unrepresentable counts, a
nonfinite computed cost or a nonfinite cumulative client spend raise a
non-retryable `BudgetStateError` before client usage or spend is changed.
An existing per-call reservation is retained for reconciliation. Valid zero
counts remain valid and settle normally. An error trace omits unaccountable
counts and cost; if only cumulative spend overflows, the individually valid
counts and cost can still be traced. This does not independently verify
provider-reported usage, provider billing, configured-price accuracy, or
the pre-dispatch estimate and fallback-chain upper bound.

Retry: up to 2 retries with exponential backoff (`0.5 × 2^attempt`). Retryable: `RateLimitError`, HTTP 429, 5xx.

For a single deployment, the router recognizes the configured
`RateLimitError` class or an integer `status_code` of 429 or 500–599.
Exception-message text and missing or malformed status values do not
independently authorize a retry. The separate deployment-fallback wrapper
can still try another deployment after an ordinary wrapped provider error.
Failed dispatched attempts retain their reservations for reconciliation.

`AIClient` wraps `StateError`, `OSError` and `UnicodeError` from cost
reservation or settlement as `BudgetStateError`. The latter two use a fixed
message; existing `StateError` messages are retained and are not generally
sanitized. Invalid retained cost-state timestamps are an exception: their
field-specific error omits the invalid value. The wrapper suppresses the
original exception chain in ordinary tracebacks; Python exception context
remains inspectable, and rich locals and other diagnostics are not covered.
After a response, the client attempts an error trace with valid
reported token counts and estimated cost. If that trace raises one of the
same three error types, a fixed error is logged and the original cost-state
failure is preserved. Other unexpected trace failures are not covered by this
handling.

Unexpected exceptions during initial reservation or retry preflight become
`AIPreflightError`, with the underlying exception class but not its message
in the new error. The original chain is suppressed in ordinary tracebacks,
but exception context remains inspectable. A reservation committed before
its handle is returned remains retained for reconciliation.

`FallbackAIClient.chat()` and `.structured()` immediately propagate the
original `BudgetExceeded`, `BudgetConfigurationError`, `BudgetStateError`
or `AIPreflightError`, including when raised during client construction or
when a custom retry tuple includes it. They do not try a later deployment
after these failures; other configured retry behavior is unchanged. The
exception alone does not establish whether provider dispatch occurred. Claim
resolution receives its existing budget-specific error for exhaustion instead
of mistaking it for a generic provider failure. Confirmation's outer handling
of claim-extraction failures remains unchanged.

When these errors arise inside routed generation, the exec-summary and
workstream-blurb generators record a content-free QG-29 discard and re-raise
the original error; workstream synthesis records a discard. Its caller also
stops deployment fallback for these errors from client construction. The report's
per-request fallback stops at the failed request and records an exception-class
warning without the error text. Later independent synthesis requests can
still run; this is not a report-wide AI stop or an approved report-abort
policy. The proposal API retains its existing abort behavior before proposal
supersession and writes, while `vertex propose` reports the error class on
stderr and exits 2. Earlier report-stage or steering effects are not undone;
other `StateError` handling and ordinary provider fallback are unchanged.

### 12.2a Tiered Routing, Result Caching, and Correlation Telemetry (`src/ai/tiered_router.py`, `src/core/ai_result_cache.py`, `src/core/operation_trace.py`)

Every AI feature call is routed through one centralized function rather than calling a provider directly:

```python
def route_through_tiers(
    feature: str, *,
    deterministic_fn: Callable[[], TierResult[T] | None] | None = None,
    local_fn: Callable[[], TierResult[T] | None] | None = None,
    frontier_fn: Callable[[], T],
    policy: FeaturePolicy,
    cache_lookup_fn: Callable[[], T | None] | None = None,
    cache_store_fn: Callable[[T], None] | None = None,
) -> RouteResult[T]
```

**Routing order**: `CACHE → DETERMINISTIC (Tier 0) → LOCAL (Tier 1, economy) → FRONTIER (Tier 2)`, first tier to produce a value wins. Every route is recorded as a `TierDecision` (`feature`, `tier`, `outcome`, `confidence`, `frontier_called`, trace id) via a registrable decision-sink (`register_decision_sink`); `RouteOutcome` is a closed vocabulary (`deterministic_hit | local_hit | frontier_call | frontier_blocked | frontier_disabled | cache_hit | skipped`) — `CACHE_HIT` is a first-class outcome, not a bypass of the audit trail. A feature may only route through `LOCAL` (Tier 1, economy-lane) after clearing the local-tier graduation gate (§1.3's changelog: signed model artifact, model card, holdout evaluation, Wilson lower-bound ≥0.95, abstention behavior, kill switch) — `local_tier.py` was deleted 2026-07-13 for never clearing this gate; the `local_fn` extensibility seam remains available to a future implementation that does.

Registered decision sinks are called synchronously outside the router lock. Ordinary errors escaping a sink increment a process-global counter and do not stop delivery to other sinks or change the routing outcome. The durable sink propagates its own errors to this boundary; direct invocation of the sink can therefore raise. A sink that swallows its own failures is not observable, and a sink can write before raising. The resettable counter neither identifies a run nor automatically invalidates measurement windows and has no discovered production consumer; it does not establish durable telemetry completeness.

The root CLI binds its optional durable sink to the invocation context and restores the preceding binding on exit; explicitly registered global sinks remain global. Sequential, nested and overlapping tested invocations do not share that scoped sink. A copied context cannot start a new sink call after its owning invocation exits, but a call already in progress may finish afterward. Context variables do not automatically propagate to new threads, so this is not a completeness guarantee.

For ordinary resolved commands, scoped sink registration, scheduled maintenance and interactive catchup use one cached startup program selection. A conservative command-argument preview withholds those effects when it cannot safely establish an explicit program or edition, including conflicting identifiers or unsafe parameter processing. Rejected previews and unresolved named scopes emit a fixed warning; commands without a selected scope can skip the effects silently. The requested command still uses its own parser and may run or fail independently. Edition lookup can itself raise, and command-level resolution may occur later; this preview does not qualify every command, other startup probes, process-global AI-mode selection or the full supported Click/Typer version range.

Tier-decision measurement reads check the active JSONL file's object shape and each row checksum without repairing the file. An unreadable, malformed or unchecked row raises `MeasurementReadError`; the cockpit leaves both tier-derived ratios unavailable and reports a warning instead of using a surviving subset. A missing or empty file remains an empty read. Checksums do not authenticate records, validate their semantics, include rotated files or establish a complete measurement window.

Fresh cockpit projections leave `frontier_avoidance` unavailable even for intact rows: the current records do not establish eligible attempts, actual frontier-model calls or complete window coverage. For a nonempty active file, `cache_hit_rate` remains the fraction of rows marked with a cache tier or hit and is accompanied by a warning that it is an unqualified active-file diagnostic, not a window rate. Empty history gives an informational explanation. Retained snapshots are not recomputed; qualified tier economics and durable coverage remain open.

`cache_hit_stats()` counts observed cache hits in its supplied snapshot or bounded in-process log. Its existing `frontier_calls_avoided_by_cache` and `actual_frontier_calls` keys now return `None`, including for an empty snapshot: cache hits do not establish eligible counterfactual calls, and callback outcomes do not establish model dispatch. Callers must handle these formerly integer-valued fields as unavailable. Routing and persisted records are unchanged; these diagnostics do not establish a complete measurement window.

**Result cache (`src/core/ai_result_cache.py`)**: a generalized, content-hash-keyed cache any `route_through_tiers` caller may opt into via `cache_lookup_fn`/`cache_store_fn`:
```python
@dataclass(frozen=True, slots=True)
class AIResultCacheKey:
    program_id: str; feature: str; canonical_input_hash: str
    prompt_version: str; policy_version: str; model_deployment: str
    context_manifest_hash: str; output_schema_version: str

def get_ai_result(key: AIResultCacheKey, *, programs_root: Path) -> CachedAIResult | None
def put_ai_result(key: AIResultCacheKey, value: Any, *, programs_root: Path) -> None
```
An identical request (same program, feature, canonical input, prompt/policy
version, model, compiled-context manifest hash, and output schema version) is
served from cache rather than re-calling the provider. The eight-field key
means changing any of those dimensions invalidates the entry, so a
prompt-version bump or a context-compile difference cannot silently serve a
stale result.

The shared REV/AI file cache preserves the existing filename for ordinary delimiter-free ordered keys. Keys containing `|`, the empty tuple and the single-empty-string tuple use a separately prefixed fingerprint over canonical ordered JSON; their older ambiguous files are not read and may cause a later admitted provider call. Labeled reads and writes require one unique label per key component and reject violations before filesystem access; unlabeled non-strict reads and empty tuples remain supported. If an ordinary key's legacy filename holds a different stored identity, an ordinary read logs a content-free warning and misses without touching or pruning that file; a strict read raises. A subsequent write uses the separate fingerprint rather than overwriting the foreign file, and reads prefer that entry. Normal TTL/LRU eviction remains in effect, so writes can still evict older files. The fingerprint encodes values, not label names: different label schemas for the same kind and ordered values are not isolated, although the current REV and AI wrappers use fixed labels per kind. This does not establish cache-entry authentication, release authorization, input-equivalence proof or W1.5 qualification.

**Correlation telemetry (`src/core/operation_trace.py`)**: a purely internal, Vertex-generated `correlation_id` (a `uuid.uuid4().hex`, never touching any external system) links every artifact one logical run produces — source acquisition, fact write, context manifest, AI release decision, rendered output, actuation intent/receipt — into one queryable `OperationTrace`:
```python
def record_trace_link(*, program_id, correlation_id, workflow_id, run_id, stage, ref_type, ref_id, programs_root) -> None
def load_operation_trace(program_id, correlation_id, *, programs_root) -> OperationTrace  # aggregates all events sharing the id
```
Pipeline commands (`report_command`, `gather_program`, and the REV pipeline)
mint one correlation identity and thread it through their stages. Current
standalone callers also mint identities for selected fact, meeting-close and
review-debrief mutations where their implementation records a trace. Every
link remains best-effort (`if correlation_id:` and local exception
containment); it is observability, never a write blocker, and absence does not
authorize treating a mutation as traced.

**Durable tier telemetry requirement.** The in-memory decision log is diagnostic only. Every production tier decision must be persisted as a checksummed `TierDecisionRecord` (`src/core/measurement_store.py`; `runtime/tier_decisions.jsonl`, with `execution_class`, `deployment_id`, `model_version`, `policy_version`, `context_hash`, tokens, cost and `execution_mode`) synchronously or through a crash-safe local queue before the feature returns. A production sink write failure appends an independent checksummed `TierMeasurementFailureRecord` to `runtime/tier_measurement_failures.jsonl`, marks the run health `degraded`, attempts the entity-scoped `tier_measurement_failure` alert immediately and re-raises to the router while routing continues. The cockpit reads the durable failure store without repair: a surviving tier row in an affected window is not used for cache or frontier-efficiency ratios, and malformed or unavailable health evidence makes those ratios unavailable. The process-local `sink_failure_count()` remains diagnostic and is not the durable health authority (RELO-W6.3).


### 12.2b ProgramSynthesis — Shared Program-Level Synthesis Contract (`src/core/program_synthesis.py`, `src/ai/program_synthesizer.py`)

One normalized, program-wide synthesis (through-line, long poles, facts, inferences, source-backed recommendations) replaces N independent per-surface narrative-generation paths:

```python
@dataclass(frozen=True, slots=True)
class SynthesisInputItem:
    category: str; item_id: str; summary: str; evidence_refs: tuple[str, ...] = (); severity: str | None = None
@dataclass(frozen=True, slots=True)
class ProgramSynthesis:
    program_id: str; ai_run_id: str; through_line: str; long_poles: tuple[str, ...]
    facts: tuple[str, ...]; inferences: tuple[str, ...]
    recommendations: tuple[ProgramSynthesisRecommendation, ...]; generated_at: datetime

def assemble_program_synthesis_request(program_id: str, *, programs_root: Path, as_of: datetime) -> ProgramSynthesisRequest
def load_latest_released_program_synthesis(program_id: str, *, programs_root: Path) -> ProgramSynthesis | None
```

`assemble_program_synthesis_request()` deterministically assembles six input categories from already-existing accessors — `strategic_risk` (risk register), `contradiction` (`ProgramReality.conflicts(open_only=True)`), `critical_path_milestone` (`ProgramReality.milestones()`, non-terminal status), `kusto_slo_breach`, `verified_workstream_synthesis`, `source_degradation`; three further categories (dependency blast radius, decisions/overdue asks, learned slip bias) are left empty and reported in `coverage_notes` because no standalone program_id-keyed accessor exists for them yet. `src/ai/program_synthesizer.py::generate_program_synthesis` runs the full AISchemaGateway/QG-29 lifecycle (§12.1a) over the assembled request, with a concrete `SemanticValidator` enforcing that every recommendation cites an `item_id` actually present in the request. `load_latest_released_program_synthesis()` is the sole Zone-A-safe consumer read — it checks `is_ai_output_released()` and never returns an unreleased draft.

**Consumers** (each folds the synthesis's through-line/long-poles into an *existing* narrative surface via that surface's own extension point, not a new render path): the cockpit's `IntelligenceCockpitSummary` (§16.5, first consumer, read-only); the newsletter exec summary (`report_ai.py::_program_synthesis_exec_summary_context_lines`, via `draft_exec_summary`'s `supplemental_context` parameter); per-workstream blurbs (`report_ai.py::_program_synthesis_blurb_context_lines`, workstream-scoped by each risk/milestone record's own `linked_workstream_ids` since `SynthesisInputItem` itself carries no workstream field); `decision_brief_advisor.py`'s AI verdict generation (`_program_synthesis_context_lines`, both the baseline prompt path and the `ContextCompiler`-based pilot path); and `vertex brief`'s always-last "Program Narrative" section (`brief.py::_build_program_narrative_lines`). A production-swap decision for `decision_brief_advisor`/`program_synthesizer`'s own `ContextCompiler`-piloted generation path (as opposed to consuming the synthesis) remains open pending real blind-comparison data — see `.archive/specs/bklg.md`.

**Retained read failure (RELO-W2.8q):** Genuine absent/empty collections and valid unreleased candidates retain `None` compatibility. Expected directory enumeration, candidate read and existing record-deserialization failures raise bounded safe `ConfigError`, not successful empty or silent selection of an older readable candidate. Unexpected release-evaluation/programming errors propagate. The brief contains normalized read failures in its existing Now diagnostic line; cockpit uses nullable synthesis fields plus a blocked `intelligence.synthesis.read_failed` finding and terminal data-trust qualifier. Independent risk and lineage remain visible; retained history rendering does not reread current synthesis. No new schema, release/gate/forceability policy, regeneration or repair is introduced.

**Retained synthesis identity (RELO-W0.15u):** An explicit `program_id` in a retained candidate must match the selected program; a mismatch is an invalid read, including for an unreleased candidate, and cannot be relabeled or skipped for an older synthesis. The existing bounded read diagnostics apply without echoing the ID or payload. An absent `program_id` retains existing compatibility. This check neither verifies released-content hashes nor qualifies retained-history compatibility.

**Incomparable released synthesis times (RELO-W0.15t):** If released candidates mix timezone-naive and timezone-aware generation times, the retained reader raises a content-free `ConfigError` instead of crashing or selecting an apparently latest candidate. The existing brief and cockpit read-failure diagnostics apply. Single released candidates, comparable naive-only or aware-only sets, and incompatible timestamps belonging only to unreleased candidates retain their prior behavior. The reader does not infer a timezone, rewrite history or qualify timestamp provenance.

**Brief synthesis editorial admission (RELO-W2.8s):** Before admitting the through-line and long poles to the brief, apply the existing editorial ban-list checker with built-ins and the selected program's optional `editorial_rules.yaml` extensions. Resolve that program directory through the existing output-root helper and selected programs root. Missing extensions mean built-ins only; present malformed or unreadable rules withhold the contribution and produce a safe Now configuration diagnostic. A detected violation withholds the entire synthesis contribution and produces a distinct non-echoing Now diagnostic. Clean synthesis, absent/unreleased behavior and independent sections remain unchanged; neither refusal changes QG-29 release records or retained history. This contribution-level check does not qualify every rendered brief field or other synthesis consumers.

**Complete brief editorial admission (RELO-W2.8t):** Validate the complete rendered plain text, including every section and header, against the same built-in and selected-program ban-list before display. Check bullet content without its generated marker so banned openings remain detectable. `render_brief` accepts the selected `programs_root`; `write_brief_artifact` independently validates its supplied text before creating directories or replacing an artifact. Missing optional extensions retain built-ins; invalid or unreadable present rules and prohibited text raise a safe `ConfigError` without quoting rejected content. The CLI reports exit 2 before displaying the brief or writing its artifact; `--dry-run` still writes no artifact. Clean text and retained source/release records remain unchanged. Synthesis-contribution omission remains distinct from final-output refusal; no intervention or publication authority is added.

**Active report preview release (RELO-W0.2b):** Regular report output supplies the failed boolean quality-gate IDs from its existing validation manifest to the preview-EML helper. Failed drafts remain reviewable but have no To/Cc recipients and carry the existing blocked subject and text/HTML gate reasons. Warning text alone does not add a blocker; clean, lookback and confirmed output contracts and exit codes remain unchanged. Explicit author-only draft preview is separate from publication and receives no new permission.

**Recommendation evidence shape (RELO-W4.8a):** Both synthesis generators require recommendation `evidence_refs` to be a JSON array containing only strings before existing item-ID membership validation. Malformed containers/entries use existing parser refusal and durable `REJECTED` handling, without coercion or filtering, including raw cache hits. Valid reference order and exact IDs remain unchanged; missing/empty/foreign references retain existing semantic refusal. Rejected runs persist no consumable candidate and do not replace earlier valid released history. Prompt, cache identity, versions and release authority remain unchanged. Structural validity and item membership do not prove claim entailment, factual truth or source authority; prior releases are not repaired or revoked.

**Owner-pack editorial admission (RELO-W0.73):** Direct Markdown writing checks complete rendered content before output creation/replacement. The owner-pack CLI supplies its existing format to generation so selected JSON/CSV output is admitted before Markdown persistence. Both use the selected program's optional editorial rules and existing ban-list; absent rules retain defaults, invalid present rules fail safely without raw content diagnostics. The shared optional loader preserves brief behavior. No new CLI format/policy or repeated acquisition is introduced.

### 12.3 Content Generators

| Module | Input | Output | Max Tokens |
|--------|-------|--------|-----------|
| `blurb_generator.py` | Items, evidence, deltas, editorial rules, program context | `WorkstreamBlurb` (≤160 tokens) | 160 |
| `exec_summary_drafter.py` | Dimension risks, deltas, blurbs, signals, drift | Exec summary text (≤150 words) | 500 |
| `summary_generator.py` | Approved signals, drift patterns, prior summary | Rolling summary (<500 words) | 1000 |
| `anticipation_engine.py` | Readers, signals, drift, summaries | ≤5 anticipated questions | 800 |

### 12.4 Review & Learning

- `draft_reviewer.py`: Three passes — data gaps, leadership questions, structural checks → `DraftReviewReport`
- `governed_feedback_lifecycle.py`: Typed `FeedbackTelemetry`; versioned offline proposal/evaluation/approval/shadow/promotion/rollback state
- `edit_learner.py`: Retained legacy forensic reader/writer only; no confirm writer and no AI prompt consumer
- Salience refresh and intervention ranking ignore legacy edit-pattern observations; only typed event inputs remain active in those projections. `author_salience.yaml` schema 2.0 rejects older edit-derived caches as unavailable until an eligible refresh

Promotion is refused unless privacy, contamination, development, frozen-holdout, digest-bound human approval and shadow results are present. Holdout examples are marked as excluded from runtime examples. Every active version carries owner, evidence, expiry/review date, kill switch and rollback plan; expired active versions are unavailable.

### 12.5 Cost Management

- `cost_guard.py`: Per-edition, per-run budget tracking with ceiling. **D-16 retirement status:** `cost_guard.json` is a backward-compatibility projection only; `_persist_projection` is the sole `_write_atomic_json` caller. SQLite is authoritative when retained run state exists; `load_run_states` reads the ledger before falling back to legacy JSON. Reservations, settlements and spend updates reread the run under an immediate write transaction. An amount-only legacy settlement that initially matches a tracked reservation rechecks inside that transaction that the same row is the only active match in the edition and run, using the existing `1e-12` tolerance. The scan validates each encountered active amount and refuses invalid values; it can stop after a second match proves ambiguity. Invalid, ambiguous or changed matches are refused before ledger or projection updates, without repairing retained data. Explicit-handle settlement is unchanged. When no active per-call reservation matches a legacy settlement by amount, the legacy path checks the remaining untracked balance against the sum of active tracked reservations before updating it. A single amount match does not establish call ownership or resolve tracked/untracked coexistence, and the existing floating-point and tolerance behavior is not exact-arithmetic qualification. The matching scan holds the SQLite write lock and has not been performance-qualified.

  The effective checked ceiling for each guard is the smaller of its
  configured value and the retained run budget; changing one instance does
  not update the stored value or other instances (§12.2).

  Retained SQLite and legacy JSON runs are ordered by descending normalized
  UTC `updated_at`, then descending run ID for equal instants; naive timestamps
  retain their existing UTC interpretation. Invalid timestamps and offset
  timestamps that cannot be represented in UTC raise a field-specific
  `StateError` without the offending value. Brief and triage use the latest
  run for budget warnings, and doctor uses it for storage metadata. Reading
  does not rewrite retained state. The additional in-memory SQLite sort has
  not been performance-qualified for large retained histories.

  A projection refresh acquires an immediate SQLite write transaction, rereads the latest run and holds the lock while merging and writing the shared edition JSON. This serializes cooperating projection writers, including writers for different runs, but holds the database write lock across filesystem write and `fsync`; contention and timeout behavior remain operationally unqualified. The ledger update commits before its projection refresh, so a refresh failure or crash can leave SQLite and JSON divergent. Selected reservation-refresh errors receive the pre-dispatch cleanup described in §12.2; cleanup failure, crashes, other errors, settlement and spend updates are not automatically reconciled. The bounded tests cover selected same-host thread interleavings, not all processes, hosts, filesystems, crashes, initial database creation or noncooperating writers. Retained numeric validation does not establish provider billing or uncertain-outcome reconciliation.

  After the run-ceiling check and before inserting a reservation, the reservation transaction reads the compatibility projection through the same outer-payload validation as refresh. An error observed by this preflight aborts the transaction without adding a reservation; previously active reservations are not released. It reads while holding the SQLite write lock, so the added contention is not operationally qualified. It does not validate every legacy run entry, repair state or prevent noncooperating changes.

  On these preflight and refresh reads, invalid JSON, a non-object payload, a missing or foreign edition, or missing or non-object `runs` raises a fixed, content-free `StateError`; its standard traceback suppresses the original exception, but the exception context remains accessible. Invalid UTF-8 retains the existing `UnicodeDecodeError` behavior. This does not claim that every read or filesystem error has a fixed diagnostic. A genuinely absent projection may be created; a valid projection retains other legacy-only run entries, but they are not migrated into SQLite or restored if previously lost, and SQLite-first reads do not include them. A failure after preflight or during refresh does not roll back the preceding ledger transaction. The selected reservation cleanup may release its SQLite row while JSON remains stale or ahead if replacement already occurred; a later successful projection can catch up. Other reservation failures can leave a committed row without a returned handle, and settlement or WorkIQ spend can already be committed after a provider response. Inspect and reconcile before retrying; no general repair or reconciliation is automatic.
- Standalone WorkIQ enrichment currently uses an optional check-then-record guard, not an atomic reservation. In batched cluster prefetch, `BudgetExceeded` stops prefetch and, as fail-closed containment, stops all later lane work: no per-lane or extraction-callback WorkIQ call, lane-result recording or evidence persistence follows. The command reports `WorkIQ budget exceeded` on stdout; JSON output is then an object with an empty `results` list and a `stopped` message instead of the usual list. Whether already-prefetched cluster responses may be salvaged as partial results remains undecided. Other check failures propagate. Provider failures retain the query-estimate recording path, while a recording failure after either provider success or failure propagates without a second recording attempt or a later cluster call. SQLite may already contain the recorded estimate when projection fails; no reconciliation is automatic. This does not cover every WorkIQ invocation: per-thread retrieval and the extraction callback are not passed this guard, and the guard is absent when AI is disabled or its configured run budget is finite and nonpositive. When AI is enabled, NaN and both infinities reach constructor validation and are rejected before registry loading or bridge setup. WorkIQ budget authority, concurrency, provider billing and complete call coverage remain open.
- `context_budget.py`: Token-budget management; truncates dated updates/comments to fit LLM windows
- `llm_trace.py`: opt-in metadata trace for AI calls that reach its wrapper;
  `VERTEX_LLM_TRACE` enables append to `llm_trace.jsonl` (tokens, latency,
  cost, model and caller). Trace writes are best effort and are not a complete
  provider-call denominator.

### 12.6 Prompt Templates

The prompt registry contains 33 versioned `.txt` assets plus `registry.yaml`
under `src/ai/prompts/`. The registry is authoritative; prompt inventory and
version membership must be derived from those files rather than copied here as
a closed list.

### 12.7 Feature Policy (`ai_policy.yaml`)

**`frontier_eligible` kill switch:** `ai_policy.yaml` carries a
`frontier_eligible: bool` field per feature. This is an operator kill switch,
not metadata. It is enforced in
`deployment_fallback.py::resolve_ai_deployments_for_feature` **before** any AI
client object is constructed and in the structured runner. When
`frontier_eligible: false`, the feature receives no frontier deployment and
follows its deterministic fallback path; frontier calls are blocked. Setting
the flag in YAML disables AI for that feature without a code change.

**`AI_PROPOSAL_TTL_DAYS = 14`:** Constant defined in `ai_proposal_store.py`. Controls the garbage-collection horizon for pending AI proposals. Proposals older than 14 days are surfaced as expired by `vertex doctor --ai-proposals` and are eligible for automatic pruning on the next doctor run with `--fix`. Changing this constant requires a code change + redeploy.
**Runner policy fields:** `src/core/policy_loader.py::AIFeaturePolicy` also loads, per feature with `ai_features.default` fallback: `local_router` (registered `LocalRouter` name, blank = none), `max_remote_calls_per_run` and `max_frontier_calls_per_run` (nonnegative integer call-count ceilings; absent = unbounded). The shipped default and `kb_update_planner` set both ceilings to `1`. These are count ceilings enforced by `CallCeilingLedger` (Structured Feature Runner section, §12), distinct from the dollar ceilings `ai.budget_usd_per_run`/`ai.budget_usd_per_feature` (§16.4).

---

## §13 M365 Integration Layer

> **UIL note:** M365 channel discovery/hydration now uses UIL providers: `TeamsDiscoveryProvider` + `TeamsHydrationProvider` (`src/m365/`) and `IcMDiscoveryProvider` + `IcMHydrationProvider` (`src/m365/`). All channels share `ChannelRegistryStore` (`src/core/channel_registry_store.py`) as the unified registry, replacing the channel-specific `m365_registry.yaml` during the migration window. `vertex integration migrate` moves existing `m365_registry.yaml` artifacts into the UIL store.

### 13.1 Agency Bridge (`src/m365/agency_bridge.py`)

```python
class AgencyBridge:
    TIMEOUT = 30
    PROBE_TIMEOUT = 5

    def probe() -> AgencyCapabilities
    def ask_workiq(question: str) -> dict | None
    def invoke_mcp_tool(server, tool, args) -> dict | None
```

Allowlisted servers and tools via `_STATIC_ALLOWED_TOOLS` frozensets. `shell=False` always.

`invoke_mcp_tool` uses JSON-RPC 2.0 over STDIO (`_invoke_stdio_mcp_tool`): spawns `agency mcp <server>`, sends `initialize` → `notifications/initialized` → `tools/call`, reads response on stdout. The `--tool`/`--args` flag syntax (Agency ≤2025.x) is no longer supported and was removed in Agency 2026.x.

The optional local WorkIQ fallback invokes `ask --question <question> --json
--no-streaming`. It requires a JSON object with boolean `isError: false` and a
nonblank string `response`, retaining that string and envelope metadata unchanged.
Human-formatted output, malformed/empty envelopes, provider-error envelopes and
license prompts fail visibly through the existing bridge diagnostic and breaker
path and are not memoized. It never repairs terminal wrapping or mistakes the
outer transport envelope for the inner domain answer. MCP preference, caller
fallback controls, timeouts and the raw process-inspection result are unchanged.
Transport success does not authenticate source identity/time or prove complete
enumeration.

**Server routing:**
- `bluebird`: ADO/code-search MCP. No M365 personal data tools; static allowlist is empty.
- `workiq`: M365 personal data MCP. Confirmed tool: `ask_work_iq` (NL reasoning agent over the user's full M365 graph - Outlook, Calendar, Teams, SharePoint). Legacy typed-fallback tools (uncertain availability, fail-silently if absent): `search_emails`, `search_teams`, `get_meetings`, `get_transcript`. Gather mail and calendar use direct read-only `fetch`; Teams discovery retains `ask_work_iq`, with manual `seed-id` as the fallback when NL returns no candidates.
- `ado`: Static allowlist: `get_work_items`, `get_revisions`, `get_comments`, `query_wiql`.
- `icm`: Dynamically allowlisted after probe.

WorkIQ routing supports workstream-scoped prompt generation: `gather.py` composes per-workstream WorkIQ questions from `signal_sources.workiq_keywords` / `workiq_exclude_keywords`, with program-level M365 defaults as fallback when a workstream has not authored signal-source metadata. Keyword routing matches workstream names and aliases on word boundaries, without changing keyword matching; zero scores retain the queried workstream in gather and are dropped from mail-thread and calendar discovery with a `zero_score` count. Stored records retain their workstream.

#### 13.1.1 WorkIQ Retrieval Contract

`M365Config.retrieval` is a typed `WorkIQRetrievalConfig`; it is deliberately separate from the legacy `m365.workiq` query map. Preview enumeration fields are `discovery_mode` (`legacy_nl | structured_json`), `discovery_union_runs` (1–5), and `discovery_lookback_days` (1–90). Rich-evidence fields are `per_thread_extraction` (default `false`), `per_thread_top_k`, `per_thread_one_hop`, `max_calls_per_cycle`, and `max_wall_clock_seconds`. The corresponding optional workstream enumeration fields are `signal_sources.workiq_discovery_mode`, `workiq_discovery_union_runs`, and `workiq_discovery_lookback_days`; a non-null lane value overrides program policy.

For `structured_json`, `_build_workiq_query_plans` creates a `DiscoveryRequest` with a fixed UTC date window and renders it through `build_structured_discovery_question()`. Union repetitions reuse the exact prompt and bypass `AgencyBridge` memoization after the first call. Targeted mail/calendar plans use direct fetch; Teams and `legacy_nl` discovery retain their existing paths.

`validate_structured_discovery_payload()` is the fail-closed boundary before signal construction. It recovers CLI presentation wrapping only after ordinary JSON parsing fails; rejects terminal controls, malformed envelopes, transient `turn…search…` identities, unsafe URL hosts, malformed or out-of-window timestamps; normalizes timezone-less ISO values to UTC; bounds output; and deduplicates by selected source identity. When no native message or thread identity exists, a SHA-256 identity derived from normalized subject, sender, and timestamp may remain in the in-memory discovery preview payload. It is not a gather `Signal`, prefetch snapshot, provenance record, action, evidence source, or corroborating thread.

For native identity selection, validate each normalized `conversationId`, `threadId` and `id` independently in that order. A blank, malformed, transient or semantic higher-priority field cannot mask a later supported native identifier. Preserve a native message ID separately from the selected thread identity; a thread-only fallback may identify a gathered signal but must not populate `native_message_id`. Mark that signal as `source_identity_kind=native_thread`; derived fragment IDs remain distinct from the parent thread ID. Remove malformed or transient grouping fields, and do not let a semantic thread field override a selected native identity. Rich retrieval also normalizes each candidate before rejecting malformed or encoded provisional identities. If no native candidate exists, retain semantic-preview behavior only in the in-memory discovery result; it must not enter gather signal construction, prefetch persistence, provenance, action extraction, evidence, AI feedback context, or source-family corroboration. This correction can admit or re-key records previously discarded or keyed provisionally; it does not authenticate provider identity or change source permissions (RELO-W3.3i).

The bounded gather and downstream admission correction is implemented, but not fully qualified: native thread fallbacks retain a distinct source kind and cannot populate `native_message_id`, while semantic-only previews do not enter gather or prefetch persistence. Detectable provisional legacy records are excluded by downstream consumers; this syntactic filter neither authenticates source identity nor migrates retained state. Three prefetch-stage deep-nesting expectations and broader suite, coverage, provider and operational checks remain open (RELO-W3.3i).

The compatible payload-only API delegates to `validate_structured_discovery_payload_with_diagnostics()`, which also counts missing or invalid source times, including UTC-conversion overflow, among records that reach the time check. The scan stops at the existing accepted-result limit; the count precedes later subject/thread filters and excludes ordinary out-of-window records. Gather aggregates inspected record occurrences across attempted structured plans into the existing count-only quarantine signal and integration-error path. Distinct quarantine signals survive prefetch deduplication and replay, and a snapshot containing a WorkIQ quarantine is labeled degraded. Counts do not identify records, measure unique sources or establish collection completeness (RELO-W3.3f).

The typed result also counts in-window records that lack both a usable source identity and the existing subject/sender-based preview fallback. This check occurs after time/window validation and before duplicate or URL checks, within the same accepted-result prefix. Gather carries these counts through the existing quarantine and degraded-prefetch paths. Rich retrieval combines them with its disjoint post-validation rejections of non-native preview identities, retaining valid partial evidence and the existing rejected-only zero-yield safeguard. Counts describe inspected record occurrences, not unique sources or source completeness; admission and preview fallback remain unchanged (RELO-W3.3h).

The typed result also distinguishes a usable `emails` list, including a valid empty or wrapped list, from an unavailable or malformed response. Gather reports the number of attempted plans with unusable responses through a generic retryable discovery diagnostic; prefetch marks its snapshot degraded and restores that error on replay. Rich retrieval carries the state to enrichment, which emits a generic warning and does not advance zero-yield lane state for an unusable response. Diagnostics never include response contents or query identifiers, do not count rejected records, and do not establish mailbox completeness. The payload-only API, valid empty behavior and transport retry/breaker policy remain unchanged (RELO-W3.3g).

The typed result also counts non-object records, records containing terminal controls, and records rejected for a disallowed mail URL at the existing rejection points. Shape and control checks precede time/window validation; URL checks follow time, identity and duplicate validation. Counts cover only the examined prefix and remain separate from time, identity and unusable-response diagnostics. Gather emits count-only quarantine diagnostics; prefetch marks the snapshot degraded and replays the appropriate static operator guidance using an additive diagnostic marker. Rich retrieval reports the count to enrichment, which preserves zero-yield lane state when no evidence survives. Existing records, preview admission, URL policy, limits and budgets are unchanged; the count does not establish unique sources or mailbox completeness (RELO-W3.3l).

Catchup preserves distinct WorkIQ quarantine and unusable-discovery diagnostics alongside ordinary observations. Their transformed IDs include a hash of the diagnostic identity; their fingerprints coalesce equivalent diagnostics per program and UTC day, including equivalent retained catchup signals from the older ID scheme. Diagnostic text and classified event summaries use static wording and validated counts without copying error or query text. Signals remain pending, and the existing three-summary display limit, ordinary catchup fingerprints and source admission are unchanged. Existing journals and cached results are not rewritten; previously dropped diagnostics are not recovered (RELO-W3.3m).

When the supplied WorkIQ query-plan budget is exhausted before another plan starts, gather retains attempted results and emits one distinct pending system diagnostic and retryable integration error stating that at least one plan was not attempted. The existing optional-source degradation, manifest and exit behavior applies; watch and catchup retain the signal even without an error sink. Its static summary contains no query or source content, and catchup deduplicates it separately from other diagnostics. The snapshot path recognizes and replays this marker. A system signal with the budget marker set to `true` but a missing or incorrect integration source, a WorkIQ system marker with a value other than boolean `true`, or an invalid or conflicting diagnostic uses existing corrupt-snapshot recovery. Prefetch itself does not currently supply this budget. No diagnostic is emitted when all plans were attempted, even if the last call exceeded the budget. This diagnostic does not restore previously skipped plans (RELO-W3.3n).

**WorkIQ gather stage deadline and receipts:** WorkIQ retrieval stops 30 seconds before the stage deadline. Typed calls, seeded resolution and post-loop discovery draw on that time; each seeded resolution pass gets at most half of the usable time left and half of the remaining calls. A discovery search starts only with at least 90 seconds, or its own smaller per-call limit, left. Discovery ranks query and source pairs using receipts from up to 20 recent committed runs: pairs not yet attempted first, then the least recently attempted. For search receipts with known counts, received equals kept plus discarded. A step stopped by a limit says `call_limit` or `time_limit`. Each discarded search record has a reason (`unknown` when none is established). No configured limit is raised. Bounded process-tree termination is attempted where the system allows. Late retrieval results are discarded; work already admitted can still be saved during the reserve. A skipped query plan is receipted `not_started`, and the configured, budgeted follow-on steps are receipted as finished, failed or not started. Search receipts record received, kept and discarded counts where known; an unknown count is omitted, not zero. The first failure of the direct WorkIQ connection keeps a fixed category. Direct MCP sends query text as tool data; the CLI fallback passes it as one argument without invoking a batch wrapper, and an unsupported wrapper is refused. `legacy_nl` remains the default (FR-WIQ-6); live transport and deadline qualification remain open.

**Direct WorkIQ mail and calendar:** Gather uses one bounded stdio session for direct mail and calendar evidence, waiting for initialize ID 1 before initialized and serializing fetch calls with matching JSON-RPC IDs. Only `fetch` and typed relative event-instance, calendar-view and mailbox-message paths are allowed. Continuations must preserve the resource and every query option except a lower `$top`, and add only one skip option; provider errors and cursors are never persisted. The adapter unwraps `results[].data.value`, retains status and paging separately, maps `webLink` to `webUrl` and organizer to sender, discards restricted sensitivity labels and records with a true encryption flag, and retains mail with an unverified label; absent label evidence is unverified, while an explicit empty list is verified. Its signals carry `label_unverified`. That mail is excluded from action and decision extraction, with or without AI, unless a person has approved it; a system approval is not a person. A meeting whose label cannot be read is discarded. Calendar occurrences and series stay distinct; discovery never substitutes an occurrence for a missing series ID. Mail terms are separate candidate searches with local window filtering, not completeness evidence. A failed later page makes the plan incomplete; failed startup marks moved lanes not read without question-route fallback. Receipts add route and pages. Teams and seeded resolution retain their existing paths.

Direct output is bounded to 256 KiB per line, 2 MiB of queued bytes and 64 queued replies. Duplicate JSON keys, mixed result/error replies and replies dequeued after the deadline are refused. The process tree is owned independently of the root process and stopped within the teardown budget. The page limit is checked before each fetch and is at most 50; meeting plans and calendar discovery derive it from their result limit. Calendar discovery requests up to 50 records per fetch and a mail search requests 25, the most the service returns. A continuation may lower the page size but never raise it. Mail term continuations rotate behind terms awaiting their next turn. The whole quoted search is `<term> AND received>=YYYY-MM-DD`, using the window start minus one day; the term and bound stay pinned across continuations. A term reads until pages end or the cap, and local window filtering stays. Parentheses, square brackets, slashes, ampersands and colons in a term are sent as spaces; standalone uppercase AND, OR, NOT, NEAR, ONEAR, XRANK and WORDS are lowercased; other unsupported characters and nonplain continuation terms are refused. Cursor history applies to one request. Reaching the page limit is `stopped_by_limit`, distinct from a failed fetch; calendar discovery retains candidates already admitted at that limit. Startup and direct reads consume time and the page limit but not the WorkIQ call limit, which bounds questions. A present null or ambiguous sensitivity field is unknown; any restriction wins, including a true flag on a label wrapper or a restricted label inside a resource wrapper. WorkIQ resource wrappers bind by `/value/<zero-based index>` to the original page order. Unavailable resolutions and records absent from a scoped list are unknown. A restricted or unknown wrapper that cannot bind applies to the whole page. The adapter validates selected scalar fields, rebuilds nested fields and scrubs stored text before routing or persistence; sender and organizer addresses are reduced to aliases before scrubbing. Prefetch requires a successful direct page receipt and no failed moved lane to serve as direct evidence. Candidate-only mail reads do not make the snapshot complete.

The WorkIQ snapshot consumer requires a JSON object with a `signals` array of objects. An invalid shape produces a static warning and uses the existing live fallback; an empty array remains a valid cached result. The direct payload helper retains its missing-key behavior. This shape check does not verify snapshot hashes, change completeness interpretation or repair stored data (RELO-W3.3o).

The prefetch store rejects a selected manifest whose snapshot ID differs from its pointer and verifies the SHA-256 content address against the exact payload bytes before decoding them (RELO-W3.3p). Mismatches produce static warnings; direct payload reads raise `ValueError`, while WorkIQ uses its existing corrupt-snapshot fallback. Schedule health checks manifest selection and age, not payload integrity; an identity mismatch uses the existing missing/info status with a generic explanation and warning. These checks do not authenticate manifests, validate program/channel or path/schema policy, interpret completeness, or repair snapshots.

Unreadable or invalid prefetch pointer and manifest metadata, including invalid UTF-8, oversized JSON integers and excessive nesting, produces a static warning and is treated as an unusable snapshot (RELO-W3.3q). Content-addressed payloads deeper than 1,000 nested object/array levels are rejected before decoding; decoder recursion failures use the same content-free WorkIQ live fallback. Schedule health retains its missing/info classification. Ordinary missing pointers and uncommitted directories remain absent without an invalid-metadata warning. Stored bytes, completeness interpretation and provider retry policy are unchanged.

Excessive nesting in a WorkIQ cached payload is detected iteratively after decoding and produces a static warning before the existing live fallback (RELO-W3.3r); this also covers runtimes whose JSON decoder accepts nesting beyond the Python recursion limit. The direct store reader retains its existing decode behavior, and unexpected errors in subsequent signal processing propagate. Snapshot pointer and manifest identities must be lowercase SHA-256 content addresses before they are used for path selection. Stored bytes and completeness interpretation are unchanged.

When a prefetch writer revisits a snapshot whose commit marker exists, it
reuses the canonical payload only if its size and exact bytes match the new
encoded payload (RELO-W3.3s). It otherwise retains the existing write and
fsync-before-manifest ordering, including for an identical uncommitted file.
Metadata and the latest pointer still update, while comparison errors
propagate before mutation. This preserves a matching committed payload during
a normal refresh; it does not qualify concurrent uncoordinated writers,
external mutation, power-loss durability, metadata authenticity or historical
repair.

Live qualification uses `scripts/ga_s1_spike.py`, with mailbox identity and lane declarations required at runtime. Captures must resolve under an ignored operator directory; raw M365 content is never committed. Promotion from opt-in requires representative multi-program yield and relevance proof plus resolution of pending-signal aging/review policy.

When explicitly enabled, `workiq_retriever.py` enumerates bounded candidates and extracts one evidence record per canonical thread under call and wall-clock budgets. A single per-run budget is shared across all selected lanes; `per_thread_top_k` still bounds each lane. The remaining call budget and wall-clock deadline bound both discovery and extraction calls, and exhaustion is reported without treating unattempted lanes as successful empty discovery. SHA-256 freshness identity uses algorithm version + conversation id + message count + newest message identity; a cache entry becomes skippable only after parse, privacy, and persistence succeed. Failed, quarantined, stale, or merely retrieved entries are retried.

**WorkIQ run budget (RELO-W3.4):** Legacy gather, REV and per-thread retrieval use the same governed call/wall-clock policy and share an injected budget when composed; separate command invocations own separate budgets. The minimum reserve is 15 seconds per not-started named query or later phase; a query can exceed an equal share without taking that reserve (discovery searches hold none for later queries), subject to the existing per-call limit. A fallback that never starts consumes no call; each started attempt shares the remaining query deadline. Results already received survive later budget exhaustion. A query cut off or not started is recorded by name as incomplete, not empty: gather records names in plan receipts and only a count in its privacy-safe diagnostic, and any cutoff degrades the run even when later discovery succeeds; REV retains names on `Incomplete.query_names` and in cycle checkpoints, and per-thread retrieval reports `incomplete_queries` without advancing zero-yield suspension. Discovery query IDs and continuation labels use stable hashes, never raw search text or tokens in errors, reports or history. The existing configured ceilings are unchanged; a run budget does not fix provider-side latency or qualify live completeness.

The optional `vertex rev run --workiq-query` route uses the WorkIQ REV adapter for a configured date window. Paged queries carry an opaque bounded cursor into a window-scoped sync state; the cursor advances atomically only after the selected page was fully consumed by the REV pipeline. A restart before that commit replays the same page, while later runs resume after the committed cursor and a completed window returns an empty deterministic result without another provider call. A checkpointed page with more distinct candidates than the requested limit returns no candidates and `page_limit_mismatch:limit=<n>,candidates=<m>`, and its cursor is not saved. Exact native IDs deduplicate edits within a page, tombstone records are carried as deletion metadata and are not admitted as evidence, and unknown source times remain visible to the existing downstream admission boundary rather than being fabricated. This is synthetic/offline mechanism coverage for restart and bounded continuation; it does not qualify live WorkIQ identity, completeness, provider cursor stability, or deletion propagation (RELO-W3.2/W3.4).

**WorkIQ identity/time/continuation closure (RELO-W3.1-W3.4, 2026-11-21 local scope):** Native message and thread identities, occurrence identity, page cursor, tombstone and edit state are retained through the REV ports; completed-page acknowledgement is restart-safe and duplicate replay is idempotent. Structured records with missing/mismatched identity or source time are quarantine-only and never receive a retrieval clock or trigger extraction/persistence. Already-admitted nullable chronology can remain `None` for downstream typed consumers; it carries an explicit unknown-time state and cannot imply mailbox completeness. Calls and wall-clock remain bounded. Live provider identity, cursor stability, ACL/delete propagation and population completeness remain operator/provider qualification.

Without a checkpoint, the adapter follows structured `WorkIQPage` cursors for up to four pages in each date window and does not save them. A legacy list page that reaches the page limit, a legacy continuation flag, a fourth page that still has a next cursor (a terminal fourth page does not hit the cap), a repeated cursor (`provider_error:cursor_cycle`), a malformed cursor (`provider_error:cursor_invalid`), a spent run budget, or more distinct candidates than the requested limit returns `Incomplete`. The current `vertex rev run` routes do not use this traversal: `--workiq` supplies only a legacy continuation flag, and `--workiq-query` reads one checkpointed page per run. Tombstones remain deletion metadata without evicting evidence. Window traversal does not write a checkpoint. The separate checkpointed path commits an eligible checkpoint only after REV finishes handling the selected page. Live continuation completeness and cross-consumer delete cascade remain unqualified.

Rich extraction requires a nonempty string source identifier; semantic preview keys and transient citation identifiers cannot establish canonical identity or enter extraction/freshness admission (RELO-W3.3a). Native fallback identifiers and valid partial results remain supported. The enrichment caller reports rejected identities as a bounded count-only warning without subjects, participants or identifiers. This admission does not authenticate provider identity or establish collection completeness; preview fallback remains available only under its existing provisional contract.

Rich retrieval also returns the examined source-time rejection count for a privacy-safe enrichment warning. When no evidence is produced and candidates were rejected for time or native identity, the existing lane zero-yield state is not advanced; valid partial evidence continues to use the existing yield path. No undated candidate enters extraction and no source-time or completeness authority is inferred.

For an uncached rich-retrieval candidate, the normalized source time is checked again using the discovery parser before thread extraction. An invalid value at that boundary raises a fixed error instead of substituting the retrieval clock; it does not write the freshness cache. Ordinary window admission and timezone-less normalization are unchanged. This defensive check does not admit undated evidence or complete W3.3b.

Rich WorkIQ persistence is a composite safety boundary. `sanitize_workiq_evidence()` scrubs email/phone/SSN fields and quarantines credential patterns or sensitivity-marked content without retaining the offending excerpt. `SourceRef` round-trips `canonical_id` and `extraction_method`. The reader keeps the latest revision per `(lane_id, canonical_source_id)`, applies approval per source, and deterministically aggregates only admitted sources. `VerificationState` distinguishes `unverified`, `model_self_attested`, `human_verified`, and `source_verified`; approval promotes admitted evidence to `human_verified`. Zone A owns models, freshness identity, and aggregation; Zone C owns WorkIQ retrieval; command orchestration owns budgets, privacy, persistence, and review-signal creation.

The sanitizer also checks and scrubs ETA labels and owners; non-string labels
or non-null, non-string owners are unsafe. Standalone enrichment uses the
sanitized summary for its review signal and, on the legacy `--accept` path,
for the registry update, including safe duplicate evidence. Empty signal
summaries use a fixed fallback rather than the query. An unsafe legacy
`--accept` update is refused without content and produces a nonzero exit
after other selected lanes are processed (RELO-W3.3v).

The evidence writer invokes the sanitizer for every `workiq_` source ref and
when the transcript or standalone enrichment callers identify WorkIQ origin,
even if refs are absent. It quarantines the whole bundle when no WorkIQ ref
exists, a WorkIQ ID is missing, blank or non-string, or any other ref ID is
non-null and non-string. New quarantine metadata omits source IDs, and
malformed IDs do not prevent enrichment from reaching this boundary.
Non-WorkIQ calls retain their existing behavior. This syntactic admission
does not establish native identity or authenticity. ETA ADO IDs, source IDs
and permalinks are not covered by the text-field correction, existing
quarantine entries are not rewritten, and field privacy, atomic signal/
evidence persistence and retained-record repair remain open (RELO-W3.3x).

The transcript extraction stage returns the sanitizer-admitted evidence and
attempts its per-run quality record for new and safely deduplicated
extractions. Quarantined evidence is omitted from both the returned results
and quality recording; other lanes continue. The stage's in-memory dry-run
applies the same sanitizer and emits a content-free warning for unsafe
evidence without writing evidence, quarantine or quality records. This does
not change the public writer's Boolean result, backing IDs, approval rules,
or legacy standalone enrichment result handling. Admission does not prove native
identity or source authenticity (RELO-W3.3y).

Per-thread standalone enrichment uses the same admission outcome for its
result rows and lane yield, counting admitted new and safely deduplicated
evidence but omitting quarantined extractions. If none are admitted and any
were rejected, lane state is preserved; complete empty discovery retains its
zero-yield behavior, while incomplete empty discovery preserves state.
Dry-run applies the sanitizer in memory without writing evidence, quarantine,
lane outcomes or freshness. Normal writes retain the existing pending-review
signal and original-evidence-derived backing ID, and mark freshness only for
new evidence with a first source ID. Lane outcomes are recorded after evidence
and signal processing, so their failures do not record a later successful
outcome; evidence and signal writes are not atomic. This does not validate
source IDs for privacy or authenticity, repair prior records, or change legacy
enrichment and budget behavior (RELO-W3.10a).

The existing caught transcript extraction and quality, standalone enrichment
query, extraction, cluster, provenance and quality, and content-parser
failures use static diagnostics without exception or cluster-key text. Existing
lane identifiers and per-lane failure categories remain. Invalid textual
confidence still raises `ValueError`, but its message is fixed and its prior
context is suppressed in the standard formatted traceback. The context remains
directly inspectable; provider-internal logs and uncaught failures elsewhere are
outside this correction (RELO-W3.3z).

The content parser rejects non-finite confidence after numeric conversion and
before clamping, using the same fixed `ValueError` as invalid textual confidence.
Missing or null values and finite values retain their existing defaults and
clamping. Gather and legacy standalone enrichment retain their per-lane error
handling; rich per-thread enrichment propagates the error before persisting
that lane's evidence. Earlier lanes may already have written results, and
retrieval may have recorded freshness as `retrieved` before extraction fails.
Existing evidence is not repaired, and lane-wide or cross-store atomicity is
not established.

**Unresolved standalone enrichment gap:** The legacy non-per-thread path
constructs `enrich:<lane>:<date>` as a source ID and can persist it without
a native source identity; this does not meet the native-identity requirement
above. In a cached batch, evidence can be written before an unbound `query`
prevents its review signal. The empty-summary fallback no longer copies a
preceding lane's query, but the unbound-query partial-write defect remains.
The legacy-path disposition, review-signal consistency and retained-record
repair remain open; this observation is not an exception to the identity
contract.

**Standalone enrichment dry-run gap:** The command does not persist extracted
evidence, record lane outcomes or write the per-thread freshness cache during
dry-run; it still reads the cache. Existing cost accounting and circuit-breaker
behavior remain active, so their state may be written. The root CLI skips
scheduled maintenance and interactive catchup for a parsed enrichment
dry-run, while retaining tier-decision sink registration when scoped startup
is admitted. Other startup state may still change. A warning describes the
remaining risk, but the complete write-free contract in §11.5 remains unmet. This does not add cost guarding
to per-thread calls or resolve the legacy-identity and budget-refusal gaps.

**M365 acquisition route and completeness disposition.** Delegated Graph scopes are unavailable, so WorkIQ is the authorized interim acquisition surface for mail, calendar and Teams; all non-M365 sources use direct provider APIs or MCP. This is a source decision, not a completeness decision:

- A WorkIQ-sourced role is `DEGRADED`, never `FULL`. A relevance query is not an enumerated collection, so recall against the true universe is unknown by construction; every surface consuming M365 evidence states that its recall basis is unknown. (open: RELO-W3.1)
- M365 roles run under a named, expiring waiver with an owner and a review date. A waiver may permit a disclosed degraded artifact but cannot satisfy full source closure. (open: RELO-W3.1)
- Delegated Graph or an approved enterprise export supersedes this route as soon as either is available; the waiver review date forces that re-check.
- If no authorized provider exists, the role reports `UNAVAILABLE` with owner, reason, last probe and next review date.

**WorkIQ rules.** WorkIQ cannot certify enumeration completeness, fabricate a durable ID or timestamp, or mark an empty or mismatched search as exact hydration. It must not repeat a query solely to raise confidence or claim completeness (union repetitions widen candidate recall only, FR-WIQ-4). It runs asynchronously or inside a strict optional-channel call and wall-clock budget, at most one discovery attempt per changed acquisition cycle, and is used only for bounded search/synthesis after deterministic narrowing.

**Approved-provider requirements.** A provider that replaces WorkIQ is implemented through the REV ports (`CandidateEnumerator`, `ContentHydrator`, `ChangeFeed`, `EvidenceVerifier`, §13.6.2) and must:

- enumerate mail, calendar, chats/channels, replies and occurrences, plus approved SharePoint sites/drives/libraries, OneDrive scopes, LT decks, reference pages and governed message attachments;
- use native stable message/thread/event/series IDs and persist continuation and delta/checkpoint tokens;
- hydrate exact registered targets, metadata first, then progressively hydrate unique body text, reply structure, governed attachment/document content, edits/deletes, reactions, attendee responses, recurrence exceptions and transcript linkage only where scope and selection policy require it;
- quarantine missing or mismatched identities and timestamps;
- preserve provider source time and ingestion time separately.


### 13.2 ADO Writer (`src/m365/ado_writer.py`)

**Meeting exact-marker fallback (RELO-W4.5a):** In the existing ActionExtractor malformed-marker fallback branch, successful exact-marker lines retain their original action identity and order. Only their raw-line spans are removed from fallback input; malformed markers and all nonmarker content retain signal identity/metadata and existing heuristic/frontier routing. Preserved actions precede fallback results, excluding duplicate preserved IDs. All-valid/no-valid extraction, parser rejection and candidate/effect authority remain unchanged; this does not select a consolidated meeting pipeline or add residual extraction to the all-valid path.

**Bcc primary admission (RELO-W4.7a):** Existing nudge audience filtering must admit the primary recipient before Bcc mode places that recipient in To. A filtered primary raises ConfigError through existing CLI exit2 before HTML/draft rendering, pruning, EML writing, generated-fact and audit-success writes; no substitute audience is selected. Existing earlier lock/directory activity and opt-out gap signaling remain. Admitted Bcc/To bytes, domain-rejection diagnostics and cooldown/publication state are unchanged.

```python
class ADOWriter:
    def apply_manifest(self, manifest_path: Path, *, applied_at=None) -> ADOApplyArtifacts
```

**Locked manifest pattern:**
1. `open_locked_proposal_manifest(path)` → `portalocker` file lock for entire apply
2. Check expiry (72-hour default unless overridden by proposal generation config)
3. Loop pending/failed entries:
   - Re-fetch live ADO state → revision conflict check → dispatch by action type
   - `add_comment`: duplicate detection (Vertex header check) requires one valid, non-truncated comment-history pagination outcome; incomplete or unavailable history records a conflict, while `AuthError`/`QueryError` records a failed entry. Comment-page validation and body-token handling are specified in §3. Only complete history can authorize the existing duplicate-signature decision and subsequent POST; page-shape checks alone do not prove comment content or provider consistency.
     For the existing persisted `update_type="meeting_action"`, duplicate equality compares the entire comment body so a shared meeting title cannot suppress distinct approved obligations (RELO-W4.9a). Exact-body replay remains suppressed; other update types and rollback retain header-signature compatibility. This does not establish source-occurrence identity or new external-effect authority.
   - `add_tag`/`remove_tag`: compute tag delta, PATCH `System.Tags`
   - `set_field`: current_value conflict check, PATCH field
4. Update manifest after each entry (crash recovery)
5. Auto-log each write as `vertex/ado_update` journal signal

**Post-create association errors (RELO-W4.9d):** After an applied `create_task`, expected local action-history, validation, filesystem, lock and fact-store exceptions produce a fixed warning without exception details. The applied entry keeps its remote ID and existing status reason, with the warning appended; applied entries carrying it emit the warning again on replay without another create or association attempt. Unexpected association exceptions propagate after the writer attempts to persist the applied entry and warning, leaving later entries unprocessed. A failed manifest write remains an error; neither it nor a partial local association is rolled back. Existing absent-journal behavior remains unchanged. This reports exceptions only: it does not prove a source action was identified or matched, repair an association, bind a manifest to a source action, or certify crash/recovery atomicity.

### 13.3 Service Clients

| Client | Service | Via |
|--------|---------|-----|
| `GraphMailClient` | Email search | WorkIQ `ask_work_iq` NL primary + `search_emails` typed fallback |
| `GraphCalendarClient` | Calendar search | WorkIQ `ask_work_iq` NL primary + `get_meetings` typed fallback |
| `TeamsReader` | Teams messages | WorkIQ `ask_work_iq` NL only (no typed fallback) |
| `TranscriptReader` | Meeting transcripts | WorkIQ `ask_work_iq` NL primary + `get_transcript` typed fallback |
| `GraphSendClient` | Email send | Graph API `POST /me/sendMail` (requires admin-consented service principal) |
| `M365Enricher` | Orchestrator | Collects mail/calendar/Teams/transcript per workstream |

### 13.4 Autonomous Source Discovery Contract

Autonomous M365 source discovery is implemented as a persisted UIL sidecar over `channel_registry.sqlite3`, not as ephemeral gather heuristics.

- **Author intent vs. durable binding.** Authored `workstreams.yaml -> signal_sources` entries bootstrap `SourceIntent` rows (`source_intents`) for meeting series, Teams chats/channels, and email threads. Durable provider IDs are attached later through `SourceCandidate` rows (`source_candidates`) plus `candidate_intent_matches`, rather than being treated as required authored config from day one.
- **Providers and ranking.** `gather.py` reuses `registry.py` lookup helpers and the Zone C `WorkIQMailDiscovery` / `WorkIQCalendarDiscovery` adapters, with shared normalization and ranking helpers in `m365_discovery_support.py`. Meeting ranking blends title similarity, topic overlap, workstream-owner overlap, recurrence hints, and bounded transcript-title corroboration when available.
- **Attempt ledger.** Every discovery pass records a `DiscoveryAttempt` row in `discovery_attempts` with provider, query/config hashes, result count, duration, expiry, and outcome (`no_candidates`, `candidates_found`, `ambiguous`, `auth_blocked`, `rejected_candidate_suppressed`, `stale_plan`, etc.). This is the source of truth for `doctor --operator-gates` and `integration explain-source`.
- **Safe auto-resolution gate.** The decision to auto-bind is centralized in the Zone A `discovery_resolution.passes_auto_resolution_gate(ref_kind, ctx)` predicate, which gather consults instead of inlining thresholds. The gate never duplicates adapter scoring (the WorkIQ adapters own ranking); it only governs whether a ranked candidate may auto-resolve. Rules: a candidate must be unique and not recently rejected; an exact match or confidence `>= 0.85` (`HARD_GATE`) auto-resolves; confidence below `0.75` (`SOFT_GATE`) never auto-resolves; in the `0.75–0.85` band, per-source-type corroboration is required — meeting series need workstream-owner overlap, Teams chats/channels need ≥2 non-zero yield windows, and email threads need ≥1 non-zero yield window plus subject/thread continuity. When the gate passes, gather writes the UIL `ChannelRegistration` immediately, marks the candidate `accepted`, and moves the intent to `resolved`; all other cases remain pending for PM review through `integration candidates`.
- **Concurrency guard.** Auto-resolution plans are versioned against `source_intents.decision_version`. If PM/operator action changes the intent before gather commits, gather records `stale_plan` and skips the write so human decisions always win.
- **Anti-overwrite posture.** Gather does not re-open retired/suppressed intents and suppresses rediscovery of recently rejected durable refs for 60 days. Manual `seed-id` bindings remain reversible but are never silently replaced by autonomous discovery.

### 13.5 Registry Promotion Contract

The current M365 route-promotion contract is implemented jointly by `src/commands/gather.py`, `src/commands/registry.py`, `src/core/m365_registry_store.py`, and `src/commands/doctor.py`.

- **Discovery refresh:** `gather` updates `M365RegistryArtifact.signal_yield_last_3`, `high_confidence_streak`, and route confidence on every WorkIQ-backed pass, then computes `promotion_candidates` plus blocked-artifact buckets for gather output and `gather_state.json`.
- **Candidate eligibility:** `describe_current_m365_registry_promotion_blockers(...)` is the canonical gate. An artifact is promotable only when it is not already promoted, has `sum(signal_yield_last_3) >= 3`, has the required durable identifier (`series_id` for `meeting_series`, `thread_id` for `teams_channel` / `email_thread`), has no active recent rejection, and either:
  - is PM-confirmed, or
  - satisfies the bounded auto-promotion confidence gate (`_artifact_meets_auto_promotion_confidence_gate(...)`), which uses confidence plus `high_confidence_streak`.
- **Governed write path:** `vertex registry promote` writes the promoted route into `workstreams.yaml` and marks the registry artifact as `promoted_to_workstreams_yaml=True`. PM-confirmed artifacts that fail the signal-yield gate are rejected with a config error instead of being silently promoted.
- **Observability:** `doctor` publishes `M365 Registry Review` and `M365 Registry Promotion` checks using the same blocker categories, ensuring gather, registry, and health-report surfaces stay aligned.
- **Validation evidence:** Promotion-ready, recent-rejection-blocked, missing-ID-blocked, and low-yield-blocked cases are covered across `tests/unit/test_commands_gather.py`, `tests/unit/test_commands_registry.py`, `tests/unit/test_m365_registry_store.py`, and `tests/unit/test_commands_doctor.py`.

### 13.6 REV — Program-Context Intelligence Pipeline

REV is the M365 collaboration arm of Vertex's program-context intelligence. See [PRD §12.7](vertex-prd.md#127-rev--program-context-intelligence-pipeline) for product requirements. This section covers module inventory, port contracts, and implementation signatures.

#### 13.6.1 Module inventory

**Zone A — `src/core/rev/`** (18 modules):

| Module | Purpose |
|---|---|
| `ports.py` | Typed port interfaces (`CandidateEnumerator`, `ContentHydrator`, `ChangeFeed`, `SemanticChunkRetriever`, `EvidenceVerifier`); `PortResult` union (`Success|Unsupported|Forbidden|RateLimited|Incomplete`); `GOutcome` enum (`complete/truncated_by_budget/provider_limited/failed/unsupported`) |
| `entity_types.py` | `EntityType` enum (message, event, chatMessage, listItem, driveItem) |
| `identity.py` | `HydrationLocator` → `CanonicalItemIdentity` → `SourceRouteIdentity`; `ItemToRouteBinder`; `SearchHitLocator`; cache key derivation |
| `query_planner.py` | `RetrievalIntent`; port-agnostic intent compiled by `MessageQueryCompiler`/`EventQueryCompiler`/`TeamsQueryCompiler`/`SharePointQueryCompiler`/`NLQueryCompiler`; versioned provider capability tables; unsupported restrictions recorded not silently dropped |
| `governor.py` | `BudgetLimits` (all dimensions — search_requests total + per-entity, hydrated_bytes, chunk_count, model_tokens, content_safety_requests, monetized_spend_usd, wall_clock_seconds, concurrency_per_provider, fleet_concurrency_cap, quiet_lane_relevance_threshold); `Governor` (check each dimension; `check_quiet_lane()` for early exit); reuses `src/core/retry.py` + `circuit_breaker.py` |
| `run_state.py` | `RunStage` enum (enumerated → locator_resolved → hydration_required → extracted_ephemerally → excerpts_vaulted → candidate_staged → candidate_verified → accepted); durable-vs-ephemeral distinction; crash-revert of ephemeral stages to `hydration_required`; append-only JSONL; `current_state()` derived |
| `sync_state.py` | `SyncStateStore` — keyed by (tenant_id, principal_mailbox, container, api_version); TTL eviction (default 30 days); LRU ceiling (500 entries); invalidation precedence: apiVersion > token expiry > query-hash; persists as `programs/<prog>/rev_gap_lifecycle.json` |
| `normalizer.py` | Fixed-order pipeline: HTML/MIME strip → quoted-reply removal → PII scrub → **pseudonymize display names (W5-3)** → chunk (500-char overlap, stable `chunk_id`, codepoint offsets); `normalize(known_display_names=...)` accepts a list of person display names from email headers → replaces with `PERSON_N` tokens; `NormalizationResult.pseudonym_table: dict[str, str] \| None` carries the token→original mapping; `merge_chunk_evidence()` (dedupe_core_hash, evidence-ref union, contradiction → consistency_fail assertion) |
| `privacy.py` | `scrub_pii()`, `scan_credentials()`, `run_local_checks()` (fail-closed on credential hit; date-protected phone regex; `scrubber_version="scrub.v1"`); **W5-3**: `PseudonymTable` (bidirectional token mapping, stable PERSON_N assignment, `to_dict()` for storage); `build_pseudonym_table_from_display_names(names)` (multi-word names only); `pseudonymize_text(text, table)` (longest-match-first, word-boundary anchored) |
| `prompt_shields.py` | `LocalOnlyPromptShields` — visible degrade (`VERDICT_UNAVAILABLE`) until Azure Prompt Shields wired; chunk-by-chunk scan design documented |
| `pipeline.py` | `run_rev_cycle()` — Zone A orchestrator; claim→ledger-event shaping (`_CLAIM_TO_LEDGER_EVENT`); priority sort (relevance_score descending); quiet-lane early exit; short-circuit metadata-only/no-claim items; strict source-time promotion for message/SharePoint evidence; typed `WorkIQRef`/`SharePointDocRef` lineage; `_drive_gap_lifecycle` gap-fill driver (P2-6); `_finalize_source_file` 3-dir atomicity for local-import |
| `health.py` | `RevHealthReport` v3 — `hydration_fallback_count/rate`, `enumeration_completion` distribution, `pending_queue_age_p50/max_seconds`, `legacy_unverified_count`; inbox-staleness + quarantine telemetry; circuit-breaker alert; `build_rev_health_report()`, `render_rev_health_human()` |
| `inbox_rotation.py` | `rotate_processed_dir()` — moves stale/surplus files from `processed/` → `processed/archive/` (>90 days or >500 files); timestamp-based collision handling; surface-agnostic (duck-typed on enumerator `processed_dir()`); auto-fires at cycle end via `_rotate_processed_best_effort` |
| `quality_metrics.py` | Quality floor gate — `compute_quality_metrics()` measures G-xtract-prec (≥80%), G-accept-prec (≥85%), G-reject-rate, per-event-type recall (≥50%, N≥5 guard → `insufficient_sample_for_gate`), Cohen's kappa (≥0.70 on first 20 dual-labeled items); exits 1 on gated failure; P2-11 judge-independence enforcement |
| `rev_cache_store.py` | `RevCacheStore` — atomic tmp+`os.replace` writes; `MAX_ENTRY_BYTES=5MiB`; `schema_version="rev_cache.v1"`; content-addressed filenames; load returns `None` on corrupt/expired/stale-schema; extraction cache (90d TTL + LRU 500) + judge cache keyed by `(message_id, "rev_judge.v1", ground-truth-hash)` |
| `corpus_export.py` | `export_corpus()` — PII-scrubbed backup bundle: `candidates.jsonl` + `triage_decisions.jsonl` + labeled-corpus copy + optional `evidence_vault.jsonl` + `manifest.json`; direct identifiers (sender SMTP, message_id, principal_mailbox, tenant_id, triage_actor) hash-redacted with display names preserved |
| `result.py` | Result union helpers |
| `__init__.py` | Package exports |

**Zone A ledger — `src/core/ledger/` additions**:

| Module | Purpose |
|---|---|
| `rev_evidence.py` | `EvidenceRef(vault_hash, representation_version, start_codepoint, end_codepoint, excerpt_hash, normalized_source_hash)`; `store_admitted_excerpt()` two-stage vault; versioned `.revmeta.json` sidecar; retention-by-reference |
| `verification_assertions.py` | `VerificationAssertion(candidate_id, resulting_event_id, check_type, status, policy_version, evidence_refs, set_by, set_at)`; append-only store; `effective_verification_state()` derived; `is_candidate_verified()`; `human_pass_assertion()`; legacy migration → `legacy_unverified` |
| `gap_lifecycle.py` | `GapStatus` (open/filling/resolved/reopened); `ContextGapRecord` with append-only transition log; `GapLifecycleStore` (JSON at `programs/<prog>/rev_gap_lifecycle.json`); `CoverageMaturity` + `compute_coverage_maturity()` |

`CandidateEvent` (`candidate_store.py`) extended: `evidence_refs: tuple[EvidenceRef, ...] = ()` + `schema_version = "1"`, backward-compatible readers.

**Zone B — `src/ai/rev/`** (6 modules):

| Module | Purpose |
|---|---|
| `extractor.py` | `DeterministicRevExtractor` (regex) + `LLMRevExtractor` (always-frontier, `{"events": [...]}` output, `--extractor llm`); `MATERIAL_EVENT_TYPES`; `_ground_excerpt` offset grounding; extraction cache integration; `cache_hits`/`cache_misses` counters |
| `judge.py` | `judge_extractions()` — LLM-as-judge harness; `JudgementReport` with per-claim verdicts (CORRECT/PARTIAL/HALLUCINATED); `verify_judge_independence()` (judge model ≠ extractor model); judge cache integration |
| `rev_extractor.py` | WI-4.2 router-adoption anchor — canonical feature-module alias for `extractor.py`; AST anchor for `_REQUIRED_COUNT` ratchet |
| `rev_judge.py` | WI-4.2 router-adoption anchor — canonical feature-module alias for `judge.py`; routes through tiered router |
| `verification.py` | `run_layered_verification()` — `check_quote_span()` (normalized excerpt presence + offset validity) + `check_entity_date_value()` (entity/date/value consistency); entailment/groundedness advisory deferred |
| `__init__.py` | Package exports |

**Zone C — `src/m365/rev/`** (17 modules):

| Module | Purpose |
|---|---|
| `graph_client.py` | `RevGraphClient` Protocol + `FakeRevGraphClient` (in-process KQL parser for testing) |
| `enumerators.py` | `MailboxContext`; `CollectionSearchEnumerator` (Phase-1 mail default, Graph `GET /me/messages?$search=…`, native `message.id`); `SearchApiEnumerator`/`SearchHitLocator` (secondary, opaque `hitId` not assumed = resource_id) |
| `hydrator.py` | `MailHydrator` — uniqueBody→full-body→conversation→attachment ladder; ImmutableId via `Prefer` header at hydration GET; privacy gate before normalize; `LiveMailHydrator` operator-gated |
| `change_feeds.py` | `FakeChangeFeed` (fully controllable in-process); `MailDeltaFeed`, `CalendarDeltaFeed`, `SharePointDriveItemDeltaFeed` — live paths return `Unsupported` with RV-S1 spike ref; **deprecated** (local-import replaces all live paths per ADR-008) |
| `calendar_hydrator.py` | `GraphEvent` model (`seriesMasterId` for series identity); `FakeRevCalendarClient`; `CalendarHydrator`; `LiveCalendarHydrator` (RV-S1-CALENDAR gated) |
| `sharepoint_hydrator.py` | `GraphDriveItem` model; `FakeRevSharePointClient`; `SharePointHydrator` (text-type extraction + binary→metadata_only; §5.4 no-registry-route note); `LiveSharePointHydrator` (RV-S1-SHAREPOINT gated) |
| `teams_hydrator.py` | `GraphTeamsMessage` + `TeamsContext`; `FakeRevTeamsClient`; `TeamsHydrator` (chat + channel paths; mandatory body hydration; no ImmutableId; metadata-only fallback); `LiveTeamsHydrator` (RV-S1-TEAMS-CHAT/CHANNEL gated) |
| `workiq_enumerator.py` | WorkIQ `CandidateEnumerator` + preview hydrator; bounded reverse-chronological date windows; native-ID admission; typed page diagnostics for rejected identity/time/content/window evidence; missing/invalid source time never becomes the retrieval clock |
| `sharepoint_enumerator.py` | `SharePointEnumerator` over configured engms pages and an injected resolver; deterministic page order, page/candidate limits and typed partial outcomes |

The REV SharePoint path is metadata-first and bounded (`RELO-W3.7`, 2026-11-21). Fixture-backed enumeration persists drive/container/item identity, etag/version, source offset and byte length, and a checkpoint before admitting hydrated bytes. Restart replays an uncommitted item; committed deltas resume from the retained checkpoint. Deleted, inaccessible or forbidden items are tombstone/quarantine outcomes and cannot remain authoritative from stale metadata. Attachment/MIME/privacy gates still bound hydration. This establishes local ACL-preserving and restart contracts, not live Graph consent, malware/DLP, owner authorization or registry promotion.

Live SharePoint hydration remains default-refused. The fixture command uses its injected fake reader and commits only full-success fixture marker digests; restart and fake access denial are tested. No command enables live access; live provider ACL, delta/restart and malware/DLP qualification remain open.
| `local_inbox.py` | `LocalInboxClaimer` — shared Zone C base: 3-dir atomicity (`inbox/` → `claimed/` → `processed/`); FIFO mtime order; portalocker `cycle.lock` guard; network-drive `OSError` fallback; oversized-file quarantine at claim time; crash-loop guard |
| `eml_enumerator.py` | `EmlEnumerator` — implements `CandidateEnumerator`; scans `inbox/` for `.eml` files; FIFO `(mtime, SHA-256(Message-ID)[:8])` ordering; missing-ID fingerprint for claiming only; `claimed_at_startup_count` + `count_quarantine_files()` |
| `eml_hydrator.py` | `EmlHydrator` — implements `ContentHydrator`; requires a single matching `Message-ID`; MIME walk (text/plain first, text/html via BeautifulSoup fallback); charset norm; quoted-reply strip via `normalizer.py`; 30s per-file timeout; `body_empty` quarantine; Winmail.dat + `application/*` → `attachment_denied.jsonl`; `message/rfc822` depth ≤3; `unique_body_ratio` safer fallback; 10 MB guard |
| `ics_enumerator.py` | `IcsEnumerator` — implements `CandidateEnumerator`; scans `inbox/` for `.ics` files; SHA-256-based UID fallback; FIFO mtime + SHA-256 secondary sort |
| `ics_hydrator.py` | `IcsHydrator` (P3-1) — implements `ContentHydrator`; requires `icalendar>=5.0`; `_select_primary_vevent` (highest SEQUENCE, RECURRENCE-ID skipped); VALARM/VTODO/VJOURNAL silently skipped; cancellation (METHOD:CANCEL + STATUS:CANCELLED) → `metadata_only`; RRULE expansion ≤52 via `dateutil.rrule`; organizer CN only (no `mailto:` — OA-9 privacy); all-day + TZID→UTC; 30s POSIX timeout; 10 MB guard |
| `local_file_enumerator.py` | `LocalFileEnumerator` (P3-5) — implements `CandidateEnumerator`; dual-surface `.docx`+`.pdf` via two sequential `LocalInboxClaimer` instances sharing same `cycle.lock`; SHA-256 content-addressed logical ID; per-cycle quarantine counts |
| `local_file_hydrator.py` | `LocalFileHydrator` (P3-5) — implements `ContentHydrator`; `.docx` via `python-docx>=1.1` (paragraph+table extraction); VBA macro denial (`word/vbaProject.bin` ZIP check → `macro_denied_count`); `.pdf` via `pypdf` (already core dep); `pdf_no_text` quarantine for image-only PDFs; `pdf_encrypted` Unsupported; `pdf_no_text_count` per-cycle counter; 30s POSIX timeout; 10 MB guard |
| `__init__.py` | Package exports |

**Zone D — `src/commands/`**:

| Module | Purpose |
|---|---|
| `rev.py` | `vertex rev run` — wires ports into `RevPipelineDeps`; supports `--mock-fixture`, `--eml-inbox`, `--ics-inbox`, `--docs-inbox`, bounded `--workiq` windows and local fixture-backed `--sharepoint-fixture`. Exactly one acquisition source is admitted and incomplete source qualification exits non-zero. `vertex rev rotate-processed` performs retained-file housekeeping; `vertex rev export-corpus` builds a PII-scrubbed corpus bundle |
| `doctor.py` | `--rev-health` / `--rev-program` (FR-PCI-12/§5.13) |
| `ledger.py` | Profile-gated verification gate (`_rev_verification_gate_active` + `_enforce_rev_verification_gate`): `triage approve`/`triage edit` reject unverified candidates (exit 7) — only active under `rev_verified` profile + `verification_gate_enabled`; no-op for `legacy_nl`/no-rev programs |

#### 13.6.2 Zone A capability port contracts

```python
# src/core/rev/ports.py
PortResult = Success[T] | Unsupported | Forbidden | RateLimited | Incomplete

class CandidateEnumerator(Protocol):
    def enumerate(self, intent: RetrievalIntent, ctx: MailboxContext) -> PortResult[list[EnumeratedCandidate]]: ...

class ContentHydrator(Protocol):
    def hydrate(self, locator: HydrationLocator) -> PortResult[HydratedContent]: ...

class ChangeFeed(Protocol):
    def get_changes(self, state: SyncState) -> PortResult[list[ChangeEvent]]: ...

class EvidenceVerifier(Protocol):
    def verify(self, candidate: CandidateEvent, refs: tuple[EvidenceRef, ...]) -> list[VerificationAssertion]: ...
```

All Zone C implementations implement these Zone A port interfaces. The Zone A orchestrator (`pipeline.py`) never imports Zone C directly — it receives implementations via `RevPipelineDeps` (dependency injection from Zone D).

**Incomplete outcomes:** The governor preserves `Incomplete` as
`truncated_by_budget` for budget/page/item-ceiling reasons and `provider_limited`
otherwise, with a nonempty diagnostic reason. Enumeration may still process its
salvaged candidates, including an empty batch, but the returned report and
persisted checkpoint/history retain the incomplete category. Quiet-lane exit
cannot replace that category with `complete`. Incomplete hydration stops before
extraction or staging; complete-only family gates do not run on these cycles.
This result contract does not certify provider recall or grant source authority.

**REV mail source containment (RELO-W3.3t):** An EML must have exactly one
nonblank `Message-ID` matching its locator and any supplied enumerated ID.
Missing, duplicate or mismatched IDs produce the fixed `eml_identity_invalid`
rejection; the existing missing-ID fingerprint remains an internal claim key,
not a native message ID. Duplicate EML `Date` headers are invalid. After
hydration-budget accounting, and before metadata-only finalization, shield
scanning, extraction, vaulting or staging, mail must have a parseable
timezone-aware source time convertible to UTC. Missing, invalid,
unknown-offset or unconvertible times use the existing quarantine path,
counters and run-state with reason
`source_time_invalid`; local file moves remain best-effort and log failures.
The parser rejects out-of-range numeric offset components in the supported ISO
and RFC forms rather than accepting the standard library's normalization.
For RFC-style dates it also refuses values whose time and zone cannot be
identified for that check; this is not complete RFC syntax validation.
Budget stops retain precedence; independent admissible items continue.
Direct staging also refuses an invalid mail time, and complete-only family
flip gates are not invoked when the cycle records a quarantine or date failure.

This containment does not authenticate source metadata or prove collection
completeness. It does not repair retained records or reset existing family-gate
streaks, admit provisional candidates, correct Graph received-time labeling, or
provide source-specific identity and time semantics for non-mail items. A valid
mail source time is still used as an exact proposed event occurrence; it does not
establish when the extracted event actually happened.

**EML hydration diagnostic privacy (RELO-W3.3u):** Missing-source results and
timeout warnings omit the local path; caught hydration, HTML-fallback and
attachment-log failures omit exception text. The existing error categories,
timeout duration, fallback, hydration and quarantine behavior are unchanged,
but operators receive less failure detail. The intended attachment sidecar,
other diagnostics and previously written records are not changed.

**Unsupported enumeration (RELO-W3.3j):** When the selected enumerator
returns `Unsupported`, the cycle report uses `unsupported` for both stop
category and cycle status, with a generic reason rather than provider-supplied
entity or reason text. The existing CLI exits 1. The pipeline attempts its
normal best-effort last-cycle and history checkpoints without running the
conflict, divergence or family-flip readers; checkpoint failures remain logged
and may leave a previous last-cycle summary or incomplete bounded history.
Unsupported cycles participate in existing history-based health diagnostics.
When the last cycle is unsupported, the health report adds a generic warning
and `doctor --rev-health` exits 2. If zero items were enumerated, the warning
also states that no items were scanned and shield availability was not
assessed; `shield_degrade: false` is not a shield verification. Other
categories retain their existing exit behavior, including the shield-only
exit 1. On the unsupported path, history is read without automatic repair:
undecodable, malformed or non-object records and fallback counts the health
reader cannot interpret remain unchanged and produce a generic checkpoint
warning. Existing count coercions remain compatible. Health reports missing or unreadable history as
unavailable rather than assessing history-based diagnostics. The independent
last-cycle write is still attempted. Other categories retain their existing
history handling. If that write fails and the older category remains, health
can still follow that category's existing JSONL recovery behavior.
Successful empty enumeration and per-item unsupported handling are unchanged.
No shield scan or source-authority qualification is implied, and this does not
repair existing authority streaks.

**REV-health root startup isolation (RELO-W3.3k):** The selected
`doctor --rev-health` route bypasses unrelated root tier-sink registration,
scheduled database maintenance and session catchup before invoking the
diagnostic, including for its argument errors and help. Actual Click option
parsing distinguishes the flag from flag-looking values of other options.
Other successful doctor routes and REV execution retain their startup behavior.
This does not change diagnostic-reader recovery, REV-run workspace selection
or the process-global sink lifecycle.

#### 13.6.3 Evidence metadata schema

Stored as versioned `.revmeta.json` sidecar alongside each vaulted excerpt:

```
schema_version, tenant_id_hash, principal_mailbox_container_hash,
canonical_item_id, canonical_route_id, native_etag, native_change_key,
retrieval_timestamp, normalization_version, scrubber_version,
injection_policy_version, prompt_version, extraction_policy_version,
chunking_version, extraction_model, extraction_schema_version,
content_safety_result, content_safety_policy_version,
human_materiality_policy_version, source_classification, sensitivity_label,
retention_class, purge_deadline, resulting_event_id
```

Fixed-order normalization ensures reproducible offsets: PII scrub → credential scan → HTML/MIME strip → chunk → hash. Retention by reference state (not age): unreferenced → short TTL; rejected → 30 days; pending → 14-day grace; accepted-event evidence → ledger-governed (deleted only via `ledger redact` with compliance reason, QG-DM-4).

#### 13.6.4 Implementation status

| Item | Phase | Status |
|---|---|---|
| REV-00 / RV-S1-* | P0 | **OPERATOR-GATED** — live access requires separate authorization; unsupported live paths exit 2. |
| REV-01 Foundation | P1 | ✅ `src/core/rev/ports.py`, `entity_types.py`, `query_planner.py`, `governor.py`, `run_state.py` |
| REV-02 Privacy lifecycle | P1 | ✅ `src/core/rev/privacy.py`, `prompt_shields.py`; two-stage ephemeral→persist lifecycle |
| REV-03 Enumerator + Identity | P1 | ✅ `src/m365/rev/enumerators.py`, `graph_client.py`; `HydrationLocator → CanonicalItemIdentity → SourceRouteIdentity` |
| REV-04 Mail Hydrator + chunk | P1 | ✅ `src/m365/rev/hydrator.py`, `src/core/rev/normalizer.py` |
| REV-05 EvidenceRef + VerificationAssertion | P1 | ✅ `src/core/ledger/rev_evidence.py`, `verification_assertions.py`; `CandidateEvent.evidence_refs` + schema_version |
| REV-06 Structured extraction | P1 | ✅ `src/ai/rev/extractor.py` (deterministic); LLM probe deferred to live P0 |
| REV-07 Layered verification | P1/P2 | ✅ `src/ai/rev/verification.py` + `src/commands/ledger.py` profile-gated gate |
| REV-08 E2E + `doctor --rev-health` | P1 gate | ✅ `src/core/rev/pipeline.py`, `src/commands/rev.py`, `src/commands/doctor.py`, `src/core/rev/health.py` |
| REV-09 Governor enforcement | P2 | ✅ quiet-lane early exit + priority ordering; async concurrency pool deferred to live P2 |
| REV-10 ChangeFeed/delta | P2 | ✅ stubs (`sync_state.py`, `change_feeds.py`); live delta deferred to RV-S1 |
| REV-11 Calendar + SharePoint | P2 | ✅ `calendar_hydrator.py`, `sharepoint_hydrator.py`; live paths operator-gated |
| REV-12 Teams | P2 | ✅ `teams_hydrator.py`; live paths RV-S1-TEAMS gated |
| REV-13 Split measurement full | P2 | ✅ `health.py` v2 metrics; multi-program aggregation deferred to live P2 |
| REV-14 Copilot Retrieval | P3 | ⏳ Deferred to RV-S1(f) license confirmation |
| REV-15 NL/A2A fallback | P3 | ⏳ A2A spike-gated; NL fallback active via `AgencyBridge.ask_workiq` |
| REV-16 Coverage maturity | P3 | ✅ `src/core/ledger/gap_lifecycle.py`; active loop deferred (OS-7) |
| REV-17 LLM extractor + judge | P1/P2 | ✅ `src/ai/rev/extractor.py` (`LLMRevExtractor`); `src/ai/rev/judge.py` (`judge_extractions()`); extraction cache 90d+LRU-500; judge cache; judge-independence enforcement; 34 extractor + judge tests |
| REV-18 Quality floor tooling | P2 | ✅ `src/core/rev/quality_metrics.py` (G-xtract-prec/G-accept-prec/kappa gates); `scripts/rev_quality_check.py` (CLI); pre-commit hook in `.githooks/pre-commit`; corpus export `src/core/rev/corpus_export.py`; processed-dir rotation `src/core/rev/inbox_rotation.py`; 37 tests |
| REV-19 Calendar + local file import | P3 | ✅ `src/m365/rev/ics_enumerator.py`+`ics_hydrator.py` (P3-1, `icalendar>=5.0`); `src/m365/rev/local_file_enumerator.py`+`local_file_hydrator.py` (P3-5, `python-docx>=1.1`); 50 tests |
| REV-20 Authority policy | P2 | v1 authoritative event set: `deployment.completed`, `milestone.completed`, `commitment.date_set`, `ownership.changed`. `risk.blocking_milestone`, `deployment.rollback`, `deployment.started`, and `incident.severity_changed` remain detected but non-authoritative in v1. |
| REV-21 SoR flip gate | P2 | ✅ `evaluate_family_flip_gate()` plus cycle-integrity accounting and family divergence guard; runs only on complete cycles and requires 5 clean cycles before a family can flip to primary. |
| REV-22 Deliverable/incident Phase 2 scaffolding | P3 | ✅ Models and project/load stubs exist for deliverable and incident entries. They are not v1-authoritative until Phase 2 adds policy, accessors, and promotion evidence. |
| REV-23 ProgramReality read-path overlays (S-8a/c/d) | P2 | ✅ Milestone (S-8a, `MilestoneStage`), commitment (S-8c, `commitment_store.load_commitment_entries`), and workstream/ownership (S-8d, `program_fact_store.load_current_workstreams`) each project from `ProgramReality` when their family SoR mode is non-legacy, with graceful legacy fallback + WARNING on failure. Covers 3 of 4 v1-authoritative families; `deployment.completed` rides the same `workitem.state` family as milestone/ownership. Production authority promotion requires S-9e corpus certification. |
| REV-24 Corpus G-floor + faithful typing | P2 | Quality-floor tooling evaluates G-xtract-prec (≥80%) and G-accept-prec (≥85%); no deployment result is asserted here. The status-table "Done" guard (`_is_status_table_cell`) and faithful event types (`deployment.rollback/started`, `incident.severity_changed`) are implemented. Certification requires the applicable annotation and sample evidence. |
| REV-25 Activation verification | P2 | `scripts/verify_activation.py --program <id>` evaluates whether an approved, cited source fact changes a render (§13.6.7). Deployment-specific results and proof artifacts remain private; tooling existence is not activation qualification. |

**Test coverage (2026-07-07):** 737+ REV-focused and platform test files; the 2026-07-07 fixes (§13.6.7) added focused regression coverage for the candidate-store outbox init, the milestone bridge stub fallback, the fact↔record entity-ref join, bridge lineage propagation, the counterfactual-proof harness, and the read-time approval-event-id join — all green with zero regressions across the lineage/reality/bridge/commitment/workstream suites.

#### 13.6.5 Authority decision gates

ADR-gated mutation/authority work requires an applicable accepted private decision record. `src/core/consolidated_gate_approval.py` is the machine-readable guard; `python scripts/audit_consolidated_decision_gates.py --program <id> --require-accepted` must exit 0 before such work is treated as production-ready. This public specification does not assert that a deployment has obtained approval.

Technical contracts and deployment-policy inputs:

- The applicable private policy declares `security_profile`; no deployment selection is asserted here.
- The applicable private policy declares `automation_scope`; no deployment authorization is asserted here.
- NCFL v1 writeable target stores: `assumptions`, `decisions`, `milestones`, `risk_register`, `workstreams`, and `knowledge_doc` (Zone B synthesis path, Amendment A1)
- v1 authoritative REV event types: `deployment.completed`, `milestone.completed`, `commitment.date_set`, `ownership.changed`
- deterministic extractor remains production default until the S-9 corpus proves LLM precision/recall and judge independence
- `source_authority.yaml` remains the source of truth for authority families and `sor_flip`
- NCFL apply reuses beta outbox/idempotency plus a minimal recoverable apply-state journal

**Deployment gates:**

- **Corpus certification (S-9e):** requires extraction-sourced samples of the certifying event types, the applicable sample floor, dual annotation, agreement evidence, and a corpus freeze. Reachable-document counts do not establish extraction yield or certification. Record counts, labels, operating-tier decisions, and deferrals privately.
- **Production extractor promotion (Q7):** requires certified quality and judge-independence evidence before promotion; implementing the LLM extractor does not authorize its production use.
- **Azure Content Safety (S-10a):** requires approved provisioning and verified configured-provider behavior. Source provisioning alone does not satisfy `is_clean_cycle()` or the authority ladder (§13.6.7); evaluate those gates separately.

#### 13.6.6 SharePoint §13.5 route binding (REV-G4a ✅ identity layer; REV-G4b ☐ registry promotion)

**Identity layer (REV-G4a ✅ closed 2026-06-24):** `normalize_site_library()` in `src/core/m365_identifiers.py` (strips scheme+host, URL-decodes, lowercases) resolves `ItemToRouteBinder.bind(DRIVE_ITEM, …)` which previously raised `IdentityResolutionError`. `DRIVE_ITEM` is in `REGISTRY_ROUTE_ENTITY_TYPES` (`src/core/rev/entity_types.py`) with a `_route_for` DRIVE_ITEM case in `src/core/rev/identity.py`. 69 SharePoint + identity contract tests pass.

**Registry promotion (REV-G4b ☐ deferred to Phase 3 / P3-6):** the §13.5 registry (`src/core/m365_registry_store.py`) still accepts only `meeting_series`/`teams_channel`/`email_thread` route types — a SharePoint/`DRIVE_ITEM` promotion branch + `M365RegistryArtifact.site_library` field is not yet added. SharePoint-sourced `CandidateEvent`s enter Workflow C (fact discovery via triage) but cannot promote via §13.5 until P3-5 produces live `DRIVE_ITEM` candidates and P3-6 adds the registry branch. Tracked in `.archive/specs/gaps.md` (REV-G4b).

#### Document and governed-attachment acquisition (M365 evidence governance, owner-approved OC-5)

Document acquisition reuses the existing SharePoint/REV provider paths (`src/m365/rev/sharepoint_enumerator.py`, `src/m365/rev/sharepoint_hydrator.py`); no parallel document store is created.

| Rule | Requirement |
|---|---|
| Identity | Preserve site/drive/item/version identity, source ACL, classification, modified time, content hash and deletion state |
| Extraction | Extract supported text deterministically; binary or unsupported formats remain metadata-only unless an approved bounded extractor exists |
| Admission scan | Governed attachment and document content is scanned for malware, DLP and privacy before admission; unscanned content is not admitted (open: RELO-W3.7) |
| Retrieval | Exact metadata and FTS/BM25 run after deterministic program/entity narrowing; local embeddings are optional and only after local-embedding certification (RELO-D4) |
| Provenance | Every retrieved chunk retains document, version and offset provenance and its audience authorization; synthesis, caching and audience resolution cannot widen source authorization or classification |
| Qualification | Live Graph consent, ACL/delta/restart behavior against a live tenant and owner authorization are separate qualification evidence (open: RELO-W3.7) |


#### 13.6.7 Activation — acceptance contract, hardening, and self-verification

Activation qualification evaluates the end-to-end approval → fact-store bridge → `ProgramReality` → render path. The following contracts describe the implementation; actual source records, approvals, measurements, and qualification decisions remain in private operational evidence.

**Activation acceptance contract:** a source-derived fact, after authorized human approval, must appear cited and reverse-linkable to its source in the next render and demonstrably change the rendered content. Compare the section with and without the fact and attribute the delta through `source_document_key`. `scripts/verify_activation.py --write-counterfactual-pair --fact-id <id> --counterfactual-diff <path>` generates the proof artifact; store actual artifacts privately. This contract does not assert that any deployment has passed.

**Bridge and render safeguards:**

1. **Candidate-store schema drift.** `triage approve`/`triage batch-approve` (`src/commands/ledger.py`) never called `init_candidate_db()` before writing to the `projection_outbox` table, so any `candidates.db` created before the S-1 outbox migration landed crashed on approval. Fixed by calling `init_candidate_db(db_dir)` (idempotent, `CREATE TABLE IF NOT EXISTS`) at both approval call sites.
2. **Milestone stub `target_date`.** `_bridge_milestone_payload`'s `milestone.completed.v1` handling (`src/core/ledger/fact_bridge.py`) left `target_date: None` on the synthesized stub milestone when no prior `milestone.created.v1` event exists. The read side (`_milestone_from_fact`, `src/core/program_fact_store.py`) requires a non-null `target_date` and raised, so `ProgramReality.load()` crashed for the **entire program** when such a milestone bridges. Fixed with a fallback to the completion date.
3. **Fact↔record join used the wrong key.** The join in `ProgramReality.load()` (`fact_by_type_and_ref`, `src/core/program_reality.py`) indexed facts by their prefixed `entity_refs` (e.g. `"MILESTONE:milestone:abc"`) but looked records up by their bare `id` (`"milestone:abc"`) — silently dropping `fact_id`/`lineage` for **every** REV-bridged fact type (milestone, risk, dependency, workstream, decision, assumption), not only milestones. Fixed by also indexing the unprefixed suffix.
4. **`source_document_key` never wired.** `build_bridge_fact_input` (the shared helper behind every bridge appender, `src/core/ledger/fact_bridge.py`) never set `source_document_key` on the resulting `ProgramFactInput`, so no bridge-appended fact of any family could satisfy the reverse-lookup citation contract. Fixed to derive it from the originating event's `source_ref` via `src.core.ledger.source_refs.source_document_key()` (best-effort — never blocks the write on a malformed/unsupported `source_ref`).
5. **Counterfactual-proof harness passed the wrong assessment type.** `src/commands/counterfactual_render.py` (moved from `src/core/` — see below) passed raw `FactAssessment` objects where `_build_deck_milestone_rows` (`src/commands/report_deck.py`) requires computed `MilestoneAssessment` health objects (`assess_milestone_health()`), raising `AttributeError` that was silently caught and returned as an *empty* render both with and without the fact — masking every counterfactual attempt as "no diff" regardless of whether the underlying data was correct. Fixed to compute real `assess_milestone_health()` results per milestone. **Also relocated** `counterfactual_render.py` from `src/core/` to `src/commands/`: it depends on `src/commands/report_deck.py`'s row builders, and `src/core/` must never import from `src/commands/` (a pre-existing zone-boundary violation this session's contract-test sweep caught).

A sixth gap — **`approval_event_id` reverse-lookup** — required a different approach: the REV bridge fires synchronously while persisting the resulting domain event, before the separate `discovery.candidate_approved.v1` audit event exists, so no bridge appender can know the approval event id at *write* time. Closed at *read* time instead: `ProgramReality.load()` now joins every bridge-appended fact's `lineage.domain_event_id` against `CandidateDecisionRecord.resulting_event_id → .approval_event_id` (already recorded by every `ledger triage approve`, historical and new), covering both the generic domain-object assessment list and the separately-assembled `commitments_assessed` (S-2a). This closes the citation reverse-lookup contract fully: source EML **and** approval event, not source EML alone.

**Hardening contracts** (covered by `scripts/verify_activation.py`'s self-test):

- **`is_clean_cycle()`** — the contract a REV cycle must meet to count toward the family authority ladder: `cycle_status == complete` ∧ `¬shield_degrade` ∧ `¬extraction_degraded` ∧ no terminal failures ∧ `enumerated ≥ 1` ∧ `candidates_staged ≥ 1` ∧ a real EML was present. An empty `acquisition_complete` cycle does **not** count, closing a gaming vector where a no-op cycle could accumulate toward the 5-cycle flip requirement.
- **Cycle classes** — *publication-valid* (completed; may be `extraction_degraded`) ⊂ *quality-valid* (LLM used, no fallback) ⊂ *authority-valid* (quality-valid ∧ clean). Only authority-valid cycles count toward a family's shadow→primary flip.
- **Composite privacy gate (`_projection_privacy_gate`)** — re-runs `run_local_checks` on every `OPERATOR_CONFIRMED` (ACCEPTED) fact at the bridge chokepoint, fail-closed on a credential hit, in addition to the existing ingest-time check.
- **Entity resolution wiring** — `_stage_candidates` resolves person/owner refs via the program `EntityRegistry` at staging time; orphaned refs are marked `UNRESOLVED` rather than staged as an empty tuple.
- **Cross-source conflict detection wired** — `detect_corroboration_and_conflicts` is invoked by `_run_cross_source_conflict_check` in the REV cycle finalize path, writing `fact.conflict`/`fact.corroboration` with a `counter_source_as_of` timestamp when an EML-derived fact and a store-authored fact share an entity key and disagree.

**Self-verification tool.** `scripts/verify_activation.py --program <id> [--json <path>] [--markdown <path>] [--write-counterfactual-pair --fact-id <id>] [--write-corpus-freeze] [--self-test]` evaluates activation readiness against a commit-SHA-stamped, dirty-worktree-aware input. It regenerates the family/accessor matrix, `is_clean_cycle()` evaluation, counterfactual-diff proof, and corpus certification/freeze state. Actual reports and qualification results are private evidence, not public product-completion claims.

#### 13.6.8 Newsletter read-path closure (2026-07-08)

Newsletter read-path contracts cover each rendered family and the related hardening mechanisms described below. Implementation coverage does not establish operational activation or qualification.

**Track A — bridge default-on (`ADR-0011`).** `fact_bridge_enabled` now defaults to `true` at both the dataclass level (`RevRetrievalProfile`, `src/core/models_v2.py`) and config-parsing (`_parse_rev_profile`, `src/core/edition_resolver.py`); an explicit `false` in `program.yaml` still wins. The previously-silent `PASSTHROUGH` disposition branch now logs at `debug`; `vertex doctor --fact-bridge` proactively WARNs when a REV-configured program's bridge is disabled, and a reactive stderr warning fires the moment a bridgeable event is actually silenced. Skipped/failed bridge events append to `programs/<id>/ledger/bridge_failures.jsonl` (`src.core.jsonl_utils.append_jsonl_line`), backing a bridge-failure-backlog doctor check.

**Track B — `risk_stage.py` and dependency onto `ProgramReality`.** `RiskStage` (`src/core/stages/risk_stage.py`) SoR-gates on `resolve_family_sor_mode(program_id, "judgment", ...)` — `judgment` is risk/decision/assumption's shared authority family per `source_authority.yaml`'s `family_map`, not an invented per-fact-type name (a load-bearing correction discovered mid-implementation; see the migration-protocol doc below). `StageContext` gained `risk_assessments`/`risk_lineage` fields (`src/core/pipeline.py`). Dependency's SoR gate lives inside `milestone_stage.py` on the same `resolve_family_sor_mode(program_id, "workitem.state", ...)` milestone already uses — direct investigation found the main newsletter has no standalone dependency section; dependency only feeds `MilestoneStage`'s `build_critical_path(...)`. The platform's first-ever trust-badge rendering markup, `templates/partials/truth_badge.j2` (reusable macros for the 5-level truth vocabulary, `[DISPUTED ⚠]`, and the unconfirmed-sources footer), is implemented as **inline-style `<span style="...">` elements, not CSS classes** — a deliberate, verified deviation from [vertex-ux-spec.md](vertex-ux-spec.md) §3.6b/§3.6c's literal `<span class="...">` prose, matching this codebase's actual Outlook-safe convention (no `<style>` blocks anywhere in the render pipeline). Wired into `health_banner.j2`/`continuity_exec_summary.j2` (risk) and `milestone_rows.j2` (milestone). An empty-set cross-check and a visible render-time fallback banner (not a silent one) cover two new bug classes risk's migration surfaced that milestone's original pattern didn't need. `tests/contracts/test_newsletter_reads_through_program_reality.py` is an AST-based durability guardrail against silent regression to a direct `load_program_facts()` call.

**Track B.5 — `sor_gated_family_load()` helper.** Extracted to `src/core/stages/sor_gated_load.py` and refactored into `risk_stage.py` (the mandatory gate for Track C — at least one family must call it before family migration continues). `docs/contributing/migrate-fact-family.md` is the required protocol document; its most load-bearing section is "find the fact type's real authority family first" (per `source_authority.yaml`'s `family_map`), codifying the judgment/workitem.state correction so it cannot be silently re-forgotten by whoever migrates the next family. The bridge-idempotency assertion is parameterized across 6 of 7 appenders (risk/decision/assumption/milestone/dependency/workstream; commitment's differing signature is left for whoever migrates commitment).

Risk and lookback-assumption non-legacy empty-set checks and audited rollback read the selected program's authored legacy source via `build_legacy_program_fact_snapshot()` and the existing projectors, rather than a merged/current fact reader. MilestoneStage's separately gated audited rollback likewise projects authored milestones and dependencies, preserving selected roots and propagating fallback read errors; it adds no empty-set cross-check. Ordinary legacy-mode reads remain unchanged. A malformed risk/assumption authored source is reported as an unavailable cross-check; other comparison-read errors propagate without being retried as reality failures. Lookback retains assumption-loader warnings in the draft's non-blocking warnings and warning exit status, even when no lifecycle section is rendered; it does not invent zero counts or copy source diagnostics into HTML/Teams. Quality-gate and authority-selection policy are unchanged. This does not resolve other family readers, general precedence or render-shaping fallback.

**Track C — per-family disposition (assumption migrated; four families found to have no read path).** `report_lookback.py`'s assumption-lifecycle summary is a genuine main-newsletter (lookback archetype) read path — migrated onto `ProgramReality.assumptions()`, gated on `judgment` (shared with risk), with badges/footer/fallback banner. Direct, non-assumed investigation of the remaining four originally-scoped families found: **action** — `action.item` only feeds the deck's issue-projection logic, no standalone newsletter section; **decision** — no current main-report-HTML reader (deck-only plus diagnostic surfaces); **commitment** — current readers are the dedicated `vertex commitment` CLI/store surface, not the main report; **workstream** — the fact type is already SoR-gated at the fact-store layer independent of this work, but the newsletter's visible "workstream" content is dimension/narrative-driven prose, not a direct per-fact section, so migrating it needs a larger render-model change than a stage-wiring mirror of risk/assumption (deferred, not forced).

If lookback assumption assessment-row shaping fails, the HTML fallback retains the existing unconfirmed-source footer when a displayed in-window assessment is `RAW_OBSERVED`. Per-row badges remain unavailable in that fallback, and legacy or rollback records without assessments are not assigned an inferred truth level. The existing fallback warning copy and separate Teams disclosure remain unresolved.

**Track D — incremental projection wired as an automatic write hook (`ADR-0010`).** `project_events_incremental_to_sqlite()` now fires from `_persist_event`/`_persist_events` (`src/commands/ledger.py`) on every append, reusing the manual `vertex ledger replay` path's event-loading shape — no separate manual rebuild step. The incremental entity selector covers every supported family, including SKU generation, KPI and metric, playbook and published-artifact events; synthetic two-call tests compare the complete canonical incremental output with a full rebuild. The projector version advances when fold behavior changes, forcing old cached projections through the existing rebuild fallback. Concurrency mechanism: **WAL mode only** (evaluated first per the mandated order; 25 two-thread concurrent-rebuild trials, 50 hook invocations, zero `database is locked` errors — a file mutex was not needed). Opt-out: `VERTEX_DISABLE_AUTO_PROJECTION_REBUILD=1`. A coupled `operator.field_lock`/`unlock` incremental-fold bug (wrong-entity mutation during incremental, not full, refresh) was found and fixed in `src/core/ledger/program_views.py` as a direct consequence of exercising the incremental path automatically for the first time. `tests/contracts/test_incremental_projection_write_hook.py` covers full-rebuild triggers, concurrent-append-vs-read, and concurrent-append-vs-append. Step 2 (`ProgramReality.load()` reading the on-disk projection instead of re-folding in memory) remains conditionally deferred — see `.archive/specs/bklg.md` BL-B2.

Full projection rebuilds close the same-directory temporary SQLite file before replacing the existing projection without first deleting it. A failure before replacement leaves the previous projection available; the automatic post-write hook logs a rebuild failure and retains its existing retry behavior. `ledger verify --deep` and both `ledger diff` rebuilds use their selected programs root for triage decisions. These guarantees do not establish concurrent-writer, open-reader/WAL, network-filesystem or crash recovery safety.

**Track E — render-pipeline call-site consolidation.** Of 7 confirmed `ProgramReality.load()` call sites feeding the render pipeline: 3 consolidated (`report_deck.py`'s risk/decision/assumption row-builders now accept an optional pre-loaded `reality: ProgramReality | None`); 1 consolidated conditionally (`report_health.py`'s fallback branch); 2 deliberately kept separate with inline documentation (`report_scorecards.py`'s cross-program dependency BFS — inherently multi-program; `report_lookback.py`'s historical `as_of` load, now correctly threading `as_of=as_of`); 1 resolved via reuse (`render_stage.py`'s former independent risk loader now reuses `ctx.risks` when populated by `RiskStage`). `DeckRiskRow`/`DeckDecisionRow`/`DeckAssumptionRow` (`src/core/deck_renderer.py`) and `HealthSummary`/`AssumptionLifecycleRow` (`src/core/view_models.py`) gained additive `evidence_truth_level`/`evidence_disputed`/`evidence_stale` fields populated from `FactAssessment` instead of discarded. A broader Track J audit later found 9 more `.record`-stripping instances outside the render pipeline proper (`report_ai.py`, `report_lookback.py`, `report_scorecards.py`, `risks.py`, `triage.py`) — each is now annotated with an explicit `# .record strip is intentional` comment recording why that call site's consumer only needs structural fields, not `FactAssessment` metadata (CLI/triage text output, cross-program BFS, CSV export back-compat), rather than being silently left ambiguous.

The dependency-risk BFS selects only the legacy dependency shim at each fenced `ProgramReality` load; stored facts, authority selection and archive context remain unchanged. An invalid selected dependency source now propagates rather than silently dropping a program from the graph. The report-signal context omits the unrelated legacy action shim while retaining its other sources and milestone diagnostics for the reused AI summary; ordinary full reality loads retain their existing non-primary action-source failure behavior. Neither path repairs action history or changes quality-gate policy.

A completed empty `RiskStage` read is retained as the selected result for health rendering, whether it came from the legacy loader or non-legacy reality, including when a reality comparison warns; health does not independently reload current risks in that case. Only a completed legacy read counts as selected: a caught read failure remains distinct. Direct health callers, failed reads, empty audited rollback, nonempty selections and the render-shaping fallback retain their existing handling. Quality-gate readers remain independent. This does not establish complete capture or reconcile the remaining source and failure policies.

**Track F — regression tests, six first-contact bugs.** `tests/unit/test_first_contact_regressions.py`: one test per §13.6.7 bug (candidate-store schema drift, milestone stub `target_date`, fact↔record join, `source_document_key` wiring, counterfactual-harness assessment type, `approval_event_id` reverse-lookup) plus one bridge-idempotency test, each with the minimal failing input stated inline.

**Track G — doc reconciliation.** The structured `<!-- spec-posture -->` machine-readable block (parsed by `scripts/check_spec_drift.py` `p12-posture-block`) replaced phrase-matching in [vertex-prd.md](vertex-prd.md) §1.1; adversarial tests cover missing-block, contradiction, and malformed-line cases. `scripts/verify_spec_citations.py` samples and re-resolves `file:line` citations across specs against the current tree — added specifically because this spec's own citations drifted across its 13 revisions and required repeated manual re-verification.

The curated citation registry describes current producers or explicit replacements rather than superseded bypasses. Each claim retains a precise path, line and narrow anchor window; missing/changed evidence remains a failing check. Synthetic file/window/content and human/JSON CLI controls exercise the verifier independently of the current-tree registry check. Passing this sample is not exhaustive specification or operational qualification (RELO-W0.12g).

**Track H — `--pipeline-v2` removal.** The CLI flag, its `typer.Option`, and the `pipeline_v2`-vs-default branch removed from `src/commands/report.py`. `generate_report_draft_v2` is now a thin delegating alias (full deletion would have required rewriting ~30 existing fixture-referencing tests, out of scope for housekeeping).

**Track J — AI-narrative reality-substrate sourcing.** The audit (PR-11a) found the AI exec-summary/blurb drafters' only program-narrative input was `bundle.program_context` (`NarrativeProgramContext`, sourced from `narrative_context.yaml`) — a third representation carrying zero `truth_level`/`disputed`/`stale` concept, distinct from both the legacy path and `ProgramReality`. The implementation (PR-11b, `src/commands/reality_context.py`) closes this: `build_reality_assessment_summary()` condenses `ProgramReality`'s risk/decision/assumption/milestone/dependency facts into a token-bounded (`REALITY_CONTEXT_MAX_TOKENS = 900`) summary — disputed facts first, then stale, then low-truth, then a representative sample — rendered as compact per-fact lines (`◆ risk: [DISPUTED] title [status]`) via `reality_context_lines()`. Wired into `report_ai.py`'s exec-summary and workstream-blurb prompt assembly (`ai_context.reality_assessments`). No raw `FactAssessment`/evidence/lineage payload is ever serialized into a prompt — the explicit R18 mitigation this spec's design review required. `tests/unit/test_reality_context_track_j.py` covers the condensation, prioritization, and token-ceiling logic.

The ceiling applies to the formatted reality-summary bullets, including counts, caution and separators, as measured by the existing estimator; its heuristic fallback is not a guarantee of actual provider tokens. Oversized or excess facts are omitted with an explicit caution, smaller facts may still fit, and a custom budget too small for the required summary is rejected. Family counts remain available, with overlapping disputed, stale and low-truth properties counted independently. Family-access failures retain independent facts, identify unavailable families in the prompt, and log only the family and exception class; they are distinct from a successful empty substrate. Trust flags precede fact text, and the workstream prompt puts the leading caution before its independent supplemental-context cap, which can still trim later details or other context. This does not qualify source completeness, AI execution or downstream model behavior.

The report signal context retains its already-loaded `ProgramReality` for dependency cascades; the AI-only summary is constructed from that same selected-archive snapshot only when an enabled, non-disabled draft requests it. Offline report, diff and review readers do not construct the summary. Active and observe-only drafts retain the same token budgeting and prompt content; this boundary does not certify other offline paths or tokenizer-asset availability.

**Track K — substrate health monitor.** `vertex doctor --storage` gained: a gather-freshness check (WARNs when the most recent gather run is >24h old or never recorded, via the `run_telemetry.jsonl` sidecar); a per-issue render manifest recording `family_read_paths` (`validation_stage.py`'s `_build_manifest_metadata`, reusing the existing `RunManifest.metadata` field) plus a SoR-vs-manifest consistency check comparing the latest confirmed issue's recorded read paths against what `resolve_family_sor_mode` resolves to right now; the pre-existing fact-store location/schema-version consistency check (detects PS-14's stray-database symptom) plus a loud `CRITICAL` log on `reality_store.py`'s previously-silent path-fallback (the root cause); a path-resolution-determinism contract test. `governance/runbook.md` §9 documents the multi-database cleanup procedure; actual database locations and cleanup evidence remain private.

After an enabled audited milestone rollback returns authored milestone and dependency projections, including empty projections, the manifest records `legacy` for those two paths while the evidence capture retains the selected `workitem.state` mode. After a nonempty audited risk rollback, the manifest records `legacy` for the risk-stage path while the capture retains the selected `judgment` mode. The existing doctor check can therefore warn when a current mode remains non-legacy. Empty risk rollback and other path values remain selector-derived: they do not prove successful reads or account for all assumption, deck or render-shaping fallbacks. This stage-path accounting adds no quality gate, complete rendered-source provenance or capture-fencing claim.

**Track L — fact-schema deserialization safety net.** `run_fact_deserialization_doctor` (`src/commands/doctor_checks/fact_store_flip_checks.py`, `vertex doctor --fact-deserialization`) loads each supported fact family and runs it through the same projector function the report pipeline uses, failing loudly and pointing at `vertex admin fact-store migrate-legacy-state` on a deserialization mismatch. A schema-precondition helper is proven against a synthetic 23-column pre-lineage fixture reproducing PS-14's exact stray-database symptom. Scoped explicitly to persisted-mirror rows, not transient read-time shim facts (a distinction PS-11's investigation established).

**Track M — bridge privacy-gate coverage.** Confirmed, not built: `_maybe_bridge_event_to_fact_store`'s composite privacy gate (`_projection_privacy_gate`, AG-11) already runs once, generically, on every `OPERATOR_CONFIRMED` envelope before dispatch to any family's appender — risk and dependency were already covered by the existing architecture. `tests/unit/test_bridge_privacy_gate_risk_dependency.py` proves this directly for risk/dependency payload shapes.

**Modules:** `src/core/stages/sor_gated_load.py` (Track B.5), `src/commands/reality_context.py` (Track J), `scripts/verify_spec_citations.py` (Track G), `templates/partials/truth_badge.j2` (Track B). **Architecture records:** `governance/decisions/0010-incremental-projection-rebuild-on-write.md` (Track D), `governance/decisions/0011-fact-bridge-default-on.md` (Track A). Deployment activation results and remaining operational gates are maintained privately.

---

## §14 Quality Gates

### 14.1 Gate Registry

```python
def evaluate_phase_1a_gates(ban_list_violations, verbosity_violations, manifest, expected_snapshot_hash, dimension_risks) -> QualityGateReport
def evaluate_phase_1b_gates(freshness_report) -> QualityGateReport
def evaluate_phase_1c_gates(hygiene_warnings, review_status, review_required, archive_inconsistencies) -> QualityGateReport
def evaluate_continuity_gates(html_content, issue_number) -> QualityGateReport
def evaluate_bridge_gates(continuation_contract, narratives, review_status, bridge_graduated=False) -> QualityGateReport
def combine_gate_reports(*reports) -> QualityGateReport
def evaluate_chart_gates(kusto_sections, chart_enabled=True) -> QualityGateReport
```

**Generated gate registry:** The runtime, contract-only, reserved and policy gate
tables are generated from `src/core/quality_gates/gate_registry.py` and checked
in at
[`tests/contracts/spec_reference_snapshot.md`](../tests/contracts/spec_reference_snapshot.md#runtime-quality-gates).
Regenerate with `python scripts/generate_spec_references.py`; do not extend a
second hand-maintained gate inventory here. The generated table's forceability
comes from the registry's `GateReference` rows, and its evaluator exit values
come from current `GateEvaluation(..., passed=False, exit_code=...)` call sites.

Only forceable registry rows accept a reasoned `--force` override (RELO-D8).
Bridge gates (`QG-B1`, `QG-B2`, `QG-B3`) evaluate only when a trusted baseline
exists. `RiskLevel.BLOCKED` renders as "Blocked"; `RiskLevel.UNKNOWN` renders as
"Needs Input" and remains the missing-risk condition admitted by QG-8.

**CLI exit-code authority:** Gate-evaluator exit values are not command exits.
Numeric command behavior is generated and cited by
[`tests/contracts/cli_reference_snapshot.md`](../tests/contracts/cli_reference_snapshot.md);
canonical Tech/UX prose must point there instead of restating a competing
global taxonomy. A command may preserve its own narrow codes, so 2/3/4 meanings
must be interpreted at the selected command boundary.

### 14.1a Editorial-newsletter gates (`src/core/magazine/gates.py`)

`GateContext` binds the resolved issue and event context to six additive evaluators. `evaluate_all()` returns fixed IDs MG-1 through MG-6 and `GateResult(gate_id, passed, diagnostics)` rows. Evaluator inventory and invocation are covered by a contract test.

| Gate | Evaluator contract |
|---|---|
| MG-1 | Reject invalid records, IDs, kinds, major versions, unresolved person/workstream/group/audience references, missing fact sources/locators, malformed CTAs, non-HTTPS authored links, registry display names copied into authored prose and ADO citations outside the program binding. Static-line URLs are optional; present URLs must be HTTPS. |
| MG-2 | Reject a section-placed or `about:<group>`-placed item without a current `yes` reply and matching Owner approval for this issue, item revision and exact packet digest. |
| MG-3 | Reject `[TBD]`, `TBD`, `TODO` and missing headline facts. |
| MG-4 | Scan authored spans only for unsupported digit-bearing values and typed evidence-label prose; fact displays and fixed identifier/status-date formats are excluded. |
| MG-5 | Reject `restricted` items. |
| MG-6 | Enforce section min/max, `requires`, headline limits, primitive/kind compatibility, single group membership, configured style literals and SharePoint renderer safety. An `about:<group>` placement must match `plan.about_latest`, name an existing group, contain an update item and match that item's group. It does not increment any section count. |

No MG evaluator is forceable or configuration-disableable. Edition load runs MG-6; release render runs all six; `approve --stage release` reruns MG-1 and MG-2 and consumes the render manifest plus ADO revision verification. `evaluate_for_mode(..., mode='preview')` reports MG-2 as pending instead of blocking authoring preview, while MG-1 and MG-3 through MG-6 remain hard. QG-4 runs over the complete rendered preview text through the existing ban-list validator. Preview issuance of a save script or intent is never permitted.

### 14.2 Ban-List Validator (`src/core/ban_list_validator.py`)

Single-pass regex/word-boundary scan on all rendered content (Zone A + Zone B output):

| ID Range | Category | Examples |
|----------|----------|---------|
| BF-1..5 | Causality | `\bdue to\b`, `\bcaused by\b`, `\bled to\b`, `\bresulted in\b`, `\bbecause of\b` |
| BF-6..15 | AI-isms | `\bdelve\b`, `\btapestry\b`, `\bfurthermore\b`, `\bcrucial\b`, `\btestament\b`, `\bin conclusion\b`, `\bleverage\b` |
| BF-16..18 | Banned openings | `^This week`, `^As mentioned`, `^It should be noted` |
| BF-19..23 | Weak hedges | `\bsomewhat\b`, `\bperhaps\b`, `\bvarious\b`, `\bnumerous\b`, `\bmany\b` |

Programs extend via `editorial_rules.yaml → banned_phrases[]`.

### 14.3 Verbosity Enforcer (`src/core/verbosity_enforcer.py`)

| Surface | Limit |
|---------|-------|
| Workstream blurb | ≤4 sentences, ≤90 words |
| Exec summary | ≤150 words |
| Exec bullet | ≤25 words |
| Scorecard summary | ≤3 sentences |
| Subject line | ≤80 chars |

Word count: `len(re.findall(r'\b\w+\b', text))`. Sentence split: `re.split(r'(?<=[.!?])\s+', text.strip())`.

---

## §15 Error Handling & Resilience

### 15.1 Exception Hierarchy (`src/core/exceptions.py`)

```
VertexError (base)
├── ConfigError        — invalid configuration
│   └── PersonaSchemaError
├── AuthError          — authentication failure
│   └── CredentialExpired
├── QueryError         — external query failure
│   ├── WIQLResponseError
│   ├── QueryTimeoutError
│   └── MutationOutcomeUnknown  — ambiguous external-mutation outcome; never blind-retried
├── RenderError        — template rendering failure
├── ConfirmError       — archive promotion failure
├── StateError         — workflow state inconsistency
│   └── StateConsistencyError
└── VertexMigrationError — layout migration state inconsistency
```

### 15.2 Degradation Strategy

| Boundary | On Failure | Behavior |
|----------|-----------|----------|
| ADO OData | Circuit breaker open | Degrade to last snapshot + STALE banner + exit 3 (unless `--allow-stale`) |
| ADO REST | Retry exhausted | `revisions=[]` + warning; evidence confidence drops |
| OpenAI | Budget exceeded | Omit AI sections, render deterministic output |
| Kusto | Cluster unreachable | Render `reference_url` link; "No data available" |
| Graph | 15s timeout | Enrichment empty; non-fatal |
| WorkIQ | Agency unavailable | Skip WorkIQ signals; warning |
| File lock | Lock held | Refuse write + exit 4; suggest `--force-lock` |
| Override YAML | Parse error | Refuse confirm; report line:col |
| Snapshot | Corruption | Walk backwards through archive until valid; freshness block |
| External mutation (outbox) | Ambiguous outcome: timeout, 408/5xx, redirect or nonfinal status, invalid body, lost response, crash after dispatch | `uncertain_remote_state` + alert; no automatic re-lease or success receipt; reconcile (§9.17.1) |
| External mutation (outbox) | Definite provider rejection or destination mismatch | `failed_terminal` with an atomic state receipt; never retargeted |

### 15.3 Resilience Patterns

- **Retry:** `src/core/retry.py` — exponential backoff with jitter, `Retry-After` support
- **Circuit breaker:** `src/core/circuit_breaker.py` — file-backed CLOSED→OPEN→HALF_OPEN
- **Locked writes:** All journal/trajectory/proposal writes use `portalocker.LOCK_EX` + `fsync`
- **Atomic staging:** Snapshot writes use staging dir → `os.replace()` → cleanup
- **No blind retry of external mutations:** `src/core/retry.py` backoff must not wrap an external mutation. A mutation is retried only when its operation capability proves the retry duplicate-safe (native idempotency key, or complete marker/read-back lookup after the declared consistency interval); HTTP status alone never establishes retryability. Ambiguous outcomes raise `MutationOutcomeUnknown` (`src/core/exceptions.py`) and become `uncertain_remote_state`. Conflicting, incomplete or unavailable evidence blocks and alerts; an unprovable effect requires explicit `mark_manually_resolved` (`durable_outbox_store.py`).

Proposal workflow writes follow the same pattern: `apply-proposals` backs up the entire issue narrative directory before AI or accepted-modified writes, uses atomic section replacement via `write_narrative_section(...)`, and archives `ACCEPTED` / `ACCEPTED_MODIFIED` proposal sidecars on confirm.
### 15.4 Abuse-resistance mechanisms

Mechanisms implementing the PRD §17 trust-boundary requirements:

| Control | Mechanism | State |
|---|---|---|
| Untrusted content screened before context admission | `DeterministicContextCompiler` stage order: privacy filter → injection screening → required-evidence reservation (`src/core/context_compiler.py`) | Implemented |
| Hard injection finding excludes the span; a required span with a hard finding rejects compilation | `_HARD_INJECTION_SIGNAL_TYPES` (`base64`, `data_uri`, `webhook`); `ContextCompileRejected` | Implemented |
| Soft imperative/override finding downgraded and labeled | `_screen_span` sets `injection_screen="flagged"`, origin `external_unverified`, trust `downgraded` | Implemented |
| Excluded/flagged spans recorded without prohibited raw content | `ContextManifest` included/excluded reasons | Implemented |
| Model output cannot approve; approval bound to payload hash and principal before enqueue | `create_actuation_approval`, `enqueue_approved_actuation_intent` (`src/core/actuation_approval_store.py`) | Implemented on the qualified outbox path |
| Rate/blast-radius caps under the dispatch lease | Qualified admission reservations | Implemented locally |
| Direct provider dispatch refused | `_dispatch_execution` (`src/commands/actuate.py`), `AdoActuationAdapter.execute` (`src/core/ado_actuation_adapter.py`); `tests/contracts/test_relo_actuation_single_path.py` | Implemented |
| Credentials resolved only inside the provider adapter after preflight; never in intent payloads | — | (open: RELO-W5.2) |
| Full AI prompt/response capture off by default and sanitized | `capture_ai_io` (`src/ai/safety/ai_trace_capture.py`, `VERTEX_AI_TRACE_FULL_IO`) | Implemented |
| Local model/index artifacts admitted only after supply-chain gates | — | (open: RELO-W1.7) |

---

## §16 Observability

### 16.1 Structured Logging (`src/core/observability.py`)

```python
def configure_logging(run_id, level, json_output, stream=None, logger_name="vertex") -> RunLoggerAdapter
```

Two formatters: `StructuredFormatter` (JSON lines) and `HumanFormatter` (one-line-per-stage). `run_id` = `manifest_id` (UUID4) prefixed to every log line.

### 16.2 Run Manifest

Per-issue audit record with: `manifest_id`, `issue_number`, `edition`, timestamps, content hashes (SHA-256 for config/snapshot/HTML/MD), `ado_calls`, `ai_calls`, `ai_cost_usd`, `freshness_summary`, `qg_results`, `git_sha`.

### 16.3 LLM Trace (`src/ai/llm_trace.py`)

When `VERTEX_LLM_TRACE` is nonblank, calls that reach `llm_trace()` append:
edition, run_id, caller module, model, prompt version, token counts
(prompt/completion/total), latency_ms, cost_usd and timestamp. The trace is
opt-in and best effort. Failures within its write
block produce a content-free warning; this is not durable trace evidence or
a run-health or release-audit record.

### 16.4 Cost Guard (`src/ai/cost_guard.py`)

Per-edition, per-run budget tracking. Persists state across calls within a run.
The run ceiling comes from `ai.budget_usd_per_run`; each AI feature uses the
separate `ai.budget_usd_per_feature` ceiling, defaulting to the run ceiling for
backward compatibility. Admission enforces the stricter effective bound.

### 16.5 Cockpit — Unified Observability & Value Surface (`src/core/cockpit_models.py`, `src/core/cockpit_builder.py`, `src/commands/cockpit.py`)

A single read-only projection (`CockpitSnapshot`) answering, at three depths (glance/scan/deep) for three audiences (TPM/EM/operator): what changed, what can be trusted, what did Vertex automate, what needs a human, what value was delivered, what's next.

```python
@dataclass(frozen=True, slots=True)
class CockpitSnapshot:
    program: ProgramCockpitSummary
    sources: SourceCockpitSummary
    intelligence: IntelligenceCockpitSummary
    economics: EconomicsCockpitSummary
    value: ValueCockpitSummary
    reliability: ReliabilityCockpitSummary
    trust: TrustCockpitSummary
    findings: tuple[CockpitFinding, ...]
    # ... generated_at, input_hash, next_action, etc.

def build_cockpit_snapshot(program_id: str, *, programs_root: Path, observed_at: datetime) -> CockpitSnapshot
```

Each summary sub-model is built by its own Zone-A-only reader (`_build_program_summary`, `_build_source_summary`, `_build_intelligence_summary`, `_build_economics_summary`, `_build_reliability_summary`, `_build_trust_summary`). Read failures must remain distinguishable from successful-empty observations; they are not permission to substitute healthy defaults. The containment contracts below specify explicit unknown/blocked results and fail-fast prerequisites; remaining legacy catch-to-default readers are not thereby qualified. `IntelligenceCockpitSummary` includes a release-gated read of the latest QG-29-*released* `ProgramSynthesis` (§12.1a) through-line, never an unreleased draft. `TrustCockpitSummary` surfaces, per `(program_id, proposal_class)`, the current autonomy level, precision/acceptance rates, and promotion evidence (§15.x-adjacent autonomy-ladder material) via `ProposalClassTrustSummary`.

**Actuation-journal reliability projection (RELO-W4.12c, locally implemented; operational qualification open):** Fresh cockpit reads a single transaction of status counts for the `actuation_dispatch` domain in the selected program's `runtime/actuation/outbox.db`, without loading payloads or failure reasons. Existing `outbox_pending`, `uncertain_remote_state` and `dead_letter_count` keys count exactly `pending`, `uncertain_remote_state` and `dead_letter` rows; other states are not folded into those counts. Before opening SQLite, the reader refuses a database whose header indicates WAL mode or whose `-wal`, `-shm` or `-journal` sidecar exists; these counts remain `null` with a warning under the strict no-write policy. Rollback-journal reads retain exact counts. A missing journal gives an informational unavailable finding; unsafe selection, expected read errors, a nonordinary or incomplete table, or an unrecognized selected-domain status gives a warning. In both cases the three counts are `null`, not zero. Unexpected SQLite interface, internal, unsupported-operation and programming errors propagate. Observed uncertain, dead-letter, failed-terminal and compensation-required rows produce separate warnings. Existing integer-valued snapshots remain readable; duplicate-prevention and audit-coverage calculations retain their existing sources. Program and SQLite sidecar containment checks are not a race-free filesystem boundary, and counts do not certify journal integrity, provider outcomes, other outboxes or current inbox completeness. No journal repair, dispatch or reconciliation is performed.

**Risk-summary failure contract:** An expected risk-register read or active-risk scoring failure produces `overall_risk="unknown"`, `blocker_count=None` (JSON `null`) and a blocked finding, never a green summary or a false zero. Successfully scored high-risk evidence remains visible separately when another score fails. Unexpected implementation errors propagate rather than becoming a success-shaped fallback. Terminal, HTML and comparison output display unavailable counts as `unknown`; retained snapshots round-trip the nullable count and continue accepting historical integer counts. Successful reads retain the existing green/yellow/red rules, including the risk loader's existing absent-register-as-empty behavior; this containment does not establish coverage or freshness qualification.

**Current risk authority (RELO-W2.8m):** Fresh primary-judgment cockpit summaries score retained `ProgramReality.risks()` records, not authored mirror risks. Current selection remains distinct from the supplied assessment clock; an older assessment clock does not silently filter currently retained facts. Explicit non-primary mode retains the existing authored-register compatibility path. Failed or inconsistent primary authority produces the existing blocked unknown-risk result without mirror fallback; unexpected programming exceptions propagate. Numeric scoring and evidence IDs are unchanged. This consumer alignment does not establish a sealed cross-store snapshot, historical verdict parity or complete program-risk coverage.

**Configuration failure contract (RELO-W0.15f):** Fresh cockpit construction loads governance configuration before downstream summaries. Invalid/unreadable configuration and implementation errors propagate; they never substitute `mode=off`, imply zero required channels or produce a new snapshot. Fresh show/build/explain and preview paths inherit that failure. Existing retained-history rendering does not reconstruct current state. The configuration loader's documented absent-program/block and explicit-OFF defaults remain compatibility behavior, not proof of valid workspace selection or source health. CLI pre-build alert behavior is unchanged; this contract does not certify all command paths as side-effect-free. Ledger read/repair and other catch-to-default paths remain separate containment work.

**Earned-autonomy read failure (RELO-W0.15n):** Expected file/decode/YAML and persisted record-conversion failures in the earned-state loader raise sanitized `ConfigError`. Only actual absence returns `None`; existing valid empty/default forms remain compatible. Fresh cockpit trust presents empty classes plus a blocked `trust.autonomy_ladder.read_failed` finding, never fabricated L0/zero-review/not-evaluated state. Independent risk, lineage and released intelligence remain visible; JSON/history, terminal, HTML and TUI retain the finding. Existing direct ladder/review/writer callers refuse failed loads before their mutations; no repair, older-state fallback, threshold/ceiling/date-renewal or approval policy is introduced. Unexpected programming failures propagate.

**Lineage failure contract (RELO-W0.15i):** Expected `OSError`, `ConfigError`, `UnicodeError` and SQLite `OperationalError` during lineage evaluation produce `lineage_coverage=None` and a blocked `intelligence.lineage.read_failed` finding, not `intelligence.lineage.no_facts`. Guidance identifies the error class and asks the operator to inspect fact-store access and lineage waivers; raw exception messages are not rendered and no lineage repair is attempted. Unexpected implementation errors, including SQLite `ProgrammingError`, propagate. Successful zero-fact evaluation retains its informational `no_facts` finding. Valid coverage/defect thresholds, known business risk and independently released synthesis remain unchanged. JSON/history retain the existing nullable field and findings schema; terminal output labels the failed read `lineage unavailable (read failed)` and HTML shows the blocked finding.

**Retained verdict authority (RELO-W4.1/W4.2):** Report records the run's snapshot-bound verdict observation and confirmation retains it in the archive. Once the archive index has a confirmation, verdict loading reads observations from the archive writer's indexed `manifests/issue_NNN.json` paths. In a shared archive, configured edition ownership scopes the scan to the selected program. Regenerating the draft for the same issue cannot change the chosen confirmed verdict or block access with a corrupt draft. `load_authoritative_program_risk()` requires an archived observation and is the shared consumer authority for report scorecards, fleet, triage, cockpit, brief, escalation, review and doctor; draft observations remain advisory until confirmation. A cross-surface parity oracle and synthetic golden assert zero status conflicts.

A stored capture or observation binding requires the complete observation, the capture and payload digest checks used by confirmation, and agreement with any separate manifest capture. An unreadable archive index blocks retained verdict selection. Default doctor uses confirmed-only selection and reports the confirmed verdict's snapshot ID, as-of and health, or a bounded unavailable diagnostic.

**Synthesis failure contract (RELO-W2.8q):** The normalized retained-read failures in §12.2b produce nullable synthesis fields and a blocked synthesis-read finding, never an indistinguishable no-release result. HTML/explain display bounded inspect-before-retry guidance; terminal output includes `synthesis unavailable (read failed)`. Known business risk and independent lineage results are preserved, including simultaneous lineage failure. Existing JSON/history preserve these findings without schema migration; unexpected errors propagate.

**Value measurement contract**: `ValueMetric`/`ValueConfidence` (`measured | calibrated | proxy | unavailable`) replace the retired count-based `productivity_dividend_hours` metric with timer-based baseline capture. `TimeSavingsCertification` requires 8+ matched before/after `WorkflowMeasurement` pairs and a bootstrap confidence interval before a workflow may claim a certified "&gt;80% saved" figure — below that evidence bar, the value is reported as `proxy` or `unavailable`, never silently inflated to `measured`.

**Persistence**: `programs/<id>/runtime/cockpit/latest.json` (current snapshot), `runtime/cockpit/history/<timestamp>.json` (rolling history, retained per §9.7-equivalent rotation), `runtime/cockpit/latest.html` (typed local HTML render, no server). Content-addressed via `compute_cockpit_input_hash()`.

**Commands** (`vertex cockpit ...`): `show` (build fresh human/JSON output, or read retained history with `--as-of <timestamp>`; `--format html` requires retained selection), `build` (recompute + persist a fresh snapshot), `explain --finding <finding_id> [--as-of <timestamp>]` (drill into fresh or explicitly retained finding evidence), `tui` (interactive terminal cockpit — review/launch flows for all six human-reviewable AISchemaGateway proposal types plus risk review), `compare <earlier> <later>` (delta between two history snapshots), `measure` (`WorkflowMeasurementReport` — before/after timer-based value measurement), `adoption` / `adoption-skip` (golden-workflow adoption telemetry), `autonomy-evaluate` / `autonomy-promote` / `autonomy-demote` (per-proposal-class autonomy-ladder state transitions, §18.1-equivalent), `exceptions --program <id> [--as-of YYYY-MM-DD]` (read-only ranked exception queue from `src/core/exception_queue.py::build_exception_queue`: unassessed open/escalated risks rank first as Needs Input, then overdue journal actions, then stale risks; ties break oldest-first then subject id; reads the risk register and, when present, the action journal with `repair_corruption=False`, and never writes, sends or configures. The ordinary queue also includes unresolved dispatch reconciliation. With `--extended`, it adds blocked drafts, approval expiries, runtime incidents, knowledge proposals, source/context gaps and unvalidated bindings. Accessibility and operator-proficiency qualification remain open). A separate, pre-existing `vertex fleet` command (`src/commands/fleet.py`) reports a lighter-weight multi-program summary today; a fuller multi-program cockpit fleet view remains not-yet-built, subject to separate fleet qualification.

The `exceptions` output identifies the checked categories for the selected mode and states that input completeness is unevaluated. It states that risk exceptions use the risk register, not primary judgment facts; this differs from the fresh primary-judgment cockpit summary and does not resolve source authority. It names the risk register and action journal when their paths are not detected at the respective checks; these checks can race with reads and do not establish accessibility, freshness or completeness. When a stale risk lacks a review date, its reason labels the identification date and says the review date is unavailable; the existing staleness calculation still ages from identification, so recently identified unreviewed risks need not appear. It also states that only the current action journal is read: rotated or pruned actions and status updates may be omitted, and action statuses may be stale. The date affects age checks on current files; output and option help state that historical state is not reconstructed. An explicit date must use `YYYY-MM-DD`; empty, invalid and other ISO representations are rejected before the queue inputs are read. An empty result means no matching exceptions in available inputs, not overall clearance. Root dispatch preserves the prior in-process AI mode and skips tier-sink registration, scheduled database maintenance and session catch-up for this subcommand, including its help and argument-error paths; other cockpit commands retain their existing startup behavior. The CLI module's pre-dispatch `.env` loader is not suppressed or qualified by this dispatch guard.
### 16.6 Measurement contracts — accuracy, economics, reliability and human value

These contracts define how quality, economics, reliability and value are measured. Numeric acceptance thresholds live in the PRD; local qualification packets are verified by `src/core/relo_w6.py` and `scripts/verify_relo_w6.py` (§10). A metric whose inputs are missing, unexecuted or below its preregistered denominator reports `INSUFFICIENT_EVIDENCE`, never a pass; near-zero cost on an unexecuted workflow is unavailable, not a pass.

**Accuracy populations.** Population filtering must precede per-type expected/predicted/correct counts, precision/recall/F1, macro aggregation, acceptance/grounding counts and gate evaluation. `src/core/rev/quality_metrics.py::compute_quality_report` restricts headline gates and per-type metrics to the `extraction` population and reports `import` fidelity separately and ungated; `unknown` rows never count as extraction. Separate report sections are also required for synthetic regression, replay, shadow extraction, live extraction and human-authored facts, and only the declared eligible extraction population can certify automated quality (open: RELO-W6.9).

**Risk evaluation.** The holdout must include positive explicit risks, negative/no-risk examples, implicit but grounded risks, stale/duplicate records, conflicting sources, ambiguous ownership, varied source families, at least two programs when available, and time-split examples after the prompt-development period. Report precision, recall, F1, abstention and coverage, material-risk recall, severity-weighted miss rate, material-error rate, grounding/source accuracy, owner/date/value accuracy, calibration and inter-annotator kappa. Matching scores risk identity, hazard/cause, consequence, entity/scope, severity, owner/date and evidence separately. Minimum positive counts, eligible coverage and source/severity slices are preregistered so a small high-confidence subset cannot pass (open: RELO-W6.1, RELO-W6.9).

**Statistical adequacy.** Before labeling, the evaluation plan fixes minimum positive examples and statistical power per slice: program, source family, severity/materiality band, new versus previously known risk, and entity-binding ambiguity class. A slice whose population cannot support its denominator reports `INSUFFICIENT_EVIDENCE`; thresholds are never lowered and slices are never merged after observation. A gate passes only when every declared slice passes or is reported insufficient — a strong slice cannot carry a weak one; slice definitions are frozen with the holdout. Every probabilistic output (risk severity, slip probability, binding confidence, router confidence) reports a calibration measure (Brier score or expected calibration error) against realized outcomes, with a ratified ceiling. Precision gates are paired with coverage floors (risk auto-decision coverage; evidence auto-binding coverage) so abstention cannot manufacture a pass. Correction rate, retraction rate and detection lead time are monitored in production; a sustained regression against the certified holdout reopens certification (open: RELO-W6.9).

**Dependency evaluation.** Score exact tuples `(predecessor, successor, direction, relation type, program/workstream)`. Provider relation parsing/hydration, target hydration completeness, authored dependency accuracy, inferred dependency proposal quality, entity binding and cascade/blast-radius correctness are reported separately; provider/authored edges and inferred candidates have separate precision/recall/coverage gates and are never averaged (open: RELO-W6.9).

**Execution-tier economics.**

```text
remote_provider_avoidance =
  (valid_cache_hits + deterministic_hits + certified_local_hits + deterministic_fallback_hits)
  / routine_task_attempts
deterministic_local_coverage =
  (deterministic_hits + certified_local_hits + deterministic_fallback_hits) / routine_task_attempts
frontier_model_avoidance = 1 - frontier_model_calls / frontier_model_eligible_attempts
```

`deterministic_local_coverage` excludes cache reuse and is reported alongside, never merged into, avoidance. An `abstained` task resolved by zero-remote-cost deterministic fallback counts in `deterministic_fallback_hits` (reported as its own component); an abstained task that escalates counts only in the denominator. `routine_task_attempts` counts every eligible routine task: `blocked`, `evidence_gap`, `unavailable` and `abstained` outcomes stay in the denominator, and a separate routine-task completion rate is reported. Exclude only globally disabled AI, observe-only calls that never attempted a routine task, work classified ineligible before the window opened, frontier-only high-value synthesis, tests/fixtures and missing/corrupt telemetry. Eligibility is versioned before the window and cannot be reclassified retroactively. Report each numerator component, remote-economy calls, frontier-model calls, tokens, cost and completed workflow/artifact outcomes. Lane reachability is proven by a controlled non-production capability canary plus a valid model registry, not by a production frontier call; disabled or unreachable lanes are `INSUFFICIENT_EVIDENCE`. The W6.3 packet verifier currently derives avoidance and coverage from supplied tier-decision counts (deterministic/local, cache, remote) rather than from `routine_task_attempts` including unserved eligible tasks, and does not compute `frontier_model_avoidance` (open: RELO-W6.3).

**Human-value measurement.** Measure active human seconds for source acquisition/follow-up, risk/dependency reconciliation, status drafting, sprint planning, meeting close/action transfer, stakeholder communication, review/correction, approval and send/apply, source onboarding/configuration and recurring knowledge maintenance, incident/recovery/uncertain-state resolution, and work displaced to DRIs or reviewers. Each record carries workflow and issue ID, start/end and active time, human edits, proposals accepted/modified/rejected, material errors caught, source follow-ups, approval count, model cost and latency, confidence/evidence class, completed/abandoned status and downstream correction time. The primary cohort is matched operating cycles each containing the declared applicable workflow classes; missing, failed or unavailable workflows remain in the denominator. Report per-function results, a task-frequency-weighted aggregate, completion rate, human interventions, confidence interval and material-error externalities. `src/core/adf_workflow_metrics.py::WorkflowMeasurementReport` measures review latency only, an explicitly labeled proxy for active time (open: RELO-W6.2).

**Outcome metrics.** Alongside time saved, report with denominator and window: touchless completion rate, approvals and edits per artifact, operator touch time per cycle, risk-warning lead time, dependency-breach lead time, action closure rate, mitigation effectiveness, false-escalation burden, post-send correction rate, and correction/retraction rate by function. A rising false-escalation burden or post-send correction rate demotes the affected function even when time savings look favorable (open: RELO-W6.2).

**Human-impact study design.** Certification uses alternating or stepped-wedge assignment with workflow-instance matching (type, program, scope, complexity), per-cycle workload controls, learning-effect handling (training time counts against the result), effect size with confidence intervals and a preregistered analysis plan frozen before the window. `src/core/study_evaluator.py` computes a deterministic bootstrap lower bound over complete matched cycles. A point-estimate improvement whose interval does not exclude the target is `INSUFFICIENT_EVIDENCE`.

Saved packets without a mode retain fixed behavior. Explicit rolling mode uses the latest eight distinct verified confirmation records and reports `not_enough_data` below four without an estimate; the 95% lower-bound threshold is a proposal, never a gate or qualification. Rehearsals and unconfirmed issues are excluded. Archive aliases use the resolved archive identity; overlap checks use admitted observations.

**Total cost of ownership.** Report, over a stated amortization window, remediation engineering effort amortized over the certified benefit period; maintenance, provider/schema-drift response and re-certification; connector, license and local-compute cost; storage and backup at the projected retention profile; and operational support (exception triage, approvals, incident handling, restore drills). TCO is compared against quality-adjusted human time recovered at a stated loaded rate; a vertical slice with no credible payback path is re-scoped rather than continued by default (open: RELO-W6.10).

**Reliability measurement.** Every actuation fault scenario records intent count, provider request count, provider effect count, duplicate effect count, terminal receipt count, reconciliation latency and manual-resolution count, plus wrong-target, wrong-value/content, unauthorized, stale-precondition, wrong-recipient and unverifiable effects. The target is zero duplicate provider effects, not merely zero duplicate local rows (open: RELO-W5.7).

**Binding and snapshot evaluation.** Measure auto-binding precision and coverage, abstention, competing-candidate rate, wrong-program/workstream/entity material errors and correction rate by source. A sample of released snapshots is rebuilt and must produce byte-stable deterministic verdict/input identity for fixed code, policy and clock (open: RELO-W6.9).

**Unit economics.** Report provider and frontier-model calls/tokens/cost per certified artifact; total AI/source API cost per completed operating cycle; active and allocated cost per program-month; unattributed and uncertain cost; human review/correction cost; cost avoided by cache/deterministic/local tiers; and pricing/model version and confidence class. The W6.10 packet verifies `cost_per_certified_artifact`, `cost_per_completed_cycle`, `cost_per_active_program_month`, `unattributed_cost` and `uncertain_cost` against ratified budgets.

**Runtime, scale and recovery.** Measure scheduled success rate, source-staleness detection time, cycle-start-to-publishable-draft p50/p95/p99, backlog age and recovery time, alert latency, compiler/verdict/graph resource use, storage growth, backup/restore time and full-rebuild parity at each declared scale profile (open: RELO-W6.10).

**Governed-learning effectiveness.** For every correction-derived proposal, report source feedback count, affected rule/prompt/index, offline holdout delta, slice regressions, reviewer decision, promoted version, rollback, and subsequent review-time/error change. Feedback is never trained and evaluated on the same example population (§12.4; open: RELO-W6.8).

---

## §17 Testing Strategy

### 17.1 Test Suite

Suite counts are derived by `scripts/derive_spec_counts.py`; the canonical specs
do not hard-code them. The required selection is owned by
`governance/test-policy.json`, not by directory names alone.

| Category | Location | Purpose |
|----------|---------|---------|
| Unit tests | `tests/unit/` | Per-module correctness |
| Contract tests | `tests/contracts/` | Zone boundary, AI safety pipeline usage, provider/integration protocols, architecture fitness guards (no-growth budgets for known god-modules, broad-exception regression ceilings on critical commands), and INV-2 single-write-path enforcement (`test_inv2_write_confirmed_single_write_path`) |
| Golden file tests | `tests/golden/` | Byte-level output comparison |
| Deterministic integration | `tests/integration/` | Offline cassettes and synthetic REV end-to-end cases |
| Live integration | `@pytest.mark.integration` | Authorized provider qualification (`--run-integration`) |
| Performance | `@pytest.mark.perf` | Bounded required budgets and scheduled scale qualification |
| Operator | `@pytest.mark.operator` | Private-data or operator-only qualification |

### 17.2 Test Infrastructure

- **Fixtures:** `tests/data/` — tracked synthetic provider, journal, and evaluation data
- **Shared helpers:** `tests/support/report_test_setup.py` — stages V2 temp workspace with `editions/`, `programs/`, `knowledge/`, `reports/schemas`
- **Golden update:** `--update-golden` flag
- **Shared source index:** `tests/support/source_index.py` parses immutable tracked source once per worker and reuses literal/import inventories for contract checks.
- **Synthetic report seed:** `tests/conftest.py` builds one worker-local synthetic source per session; individual cases receive fresh writable copies.
- **Partition manifest:** `governance/test-file-timings.json` is generated from JUnit evidence and consumed by `scripts/partition_tests.py`.
- **Execution gate:** `scripts/check_test_evidence.py` rejects missing/failed required cases, forbidden private-data skips, incomplete JUnit partitions, stale coverage, or coverage below the approved floor.

**Performance lanes (RELO-W0.7):** The default pytest selection excludes `perf`. Required CI runs exactly the eight bounded node IDs in `governance/test-policy.json`: chart, 50K replay, two structural-gap checks, two pilot replay checks, persona evaluation, and 50-item gather. The job reuses one runner preparation and runs the measured operations serially with `-n 0`. Registry-scale, broad compatibility and soak evidence run on `scale.yml`, not in every PR. Product thresholds remain binding.

**Functional partitioning:** CI partitions the complete disjoint selection into 12 measured file shards and runs six explicit workers per shard. `governance/test-file-timings.json` is a planning input; union/disjointness is checked by `scripts/partition_tests.py`, while `scripts/check_test_evidence.py` proves execution from JUnit. Seven-worker measurement regressed both the slowest shard and total gate time, so it was rolled back rather than retained as nominal concurrency. A long-file imbalance must be reduced by test-file timing, xdist, or test-level work rather than dropping cases.

**Coverage policy:** `pyproject.toml` enables line, branch, relative-path, and parallel-safe measurement. The full functional shards cover `src/` and root `cli.py`. The enforced whole-source floor is a no-regression ratchet measured at the current complete selection; its long-term statement target remains ≥95%. Changed executable production lines must reach ≥95%. Branch coverage is reported and ratcheted separately. The aggregate rejects missing, stale, partial, or incorrectly scoped JSON.

**Public cockpit baselines (RELO-W0.33a):** Fixed authored synthetic cockpit terminal/HTML snapshots use reviewed files in `tests/golden/public_snapshots/`, not ignored operator baselines. Missing baselines fail without creating directories or files; only explicit `--update-golden` creates or replaces output. Regression tests also preserve existing mismatched baselines. These comparisons establish synthetic byte-level parity, not real-program visual or operational qualification.

**Exception inbox and vertical evaluation (RELO-W4.12/13):** `cockpit
exceptions [--extended]` ranks the current, non-rotated action journal plus
the selected current risk register and, in extended mode, retained
operational exception sources including non-repairing claim reads.
Rotated/pruned actions remain outside this queue unless a future caller opts
into them explicitly. Human/JSON/HTML rows expose source authority/status,
evidence, observed diff, expected no-mutation effect and a fingerprint-bound
`cockpit exception` revalidation command. Extended mode covers claims,
blocked drafts, approval expiry, runtime incidents, knowledge proposals,
source/context gaps and unvalidated bindings. Missing/pruned history remains
explicitly incomplete and malformed retained input fails rather than
repairing. The static HTML contains semantic landmarks, a skip link and no
controls; human WCAG and operator proficiency remain unqualified.

**Retained exception scan (RELO-W4.12b):** `cockpit show --program <id> --as-of <timezone-aware-ISO> --format human|json|html` and `cockpit explain --program <id> --as-of <timezone-aware-ISO> --finding <id>` inspect one retained snapshot without rebuilding, persistence, alert/adoption writes or browser launch. HTML is emitted to stdout and requires `--as-of`; fresh `show` retains human/JSON behavior and is not qualified as fully non-mutating by `--no-persist`. A pure selector orders blocked findings before warnings, preserving recorded order within each status; the terminal action glance uses at most three distinct commands from that ordering. JSON preserves stored finding order, schema and input hash. Selected-root containment, program identity and retained timestamp are checked; absent history is unavailable, while unreadable, malformed or inconsistent selected history fails without older/current fallback. The same strict history failures reach existing build/compare callers; retained build still writes `cockpit.html`. This historical scan is distinct from the current authority-labelled inbox.

**Canonical count collection (RELO-W0.12e):** `scripts/derive_spec_counts.py` invokes pytest through its active `sys.executable`, not a different Python resolved from PATH. Collection has a 600-second limit to accommodate subprocess coverage and parses summary lines rather than test IDs. A nonzero pytest exit, timeout or unrecognized summary leaves the metric unresolved and makes the command fail; partial collection output is not treated as a successful count.

**Bounded synthetic isolation (RELO-W0.33):** A primed report-test cache may substitute only for its recorded source owner; an explicit synthetic source must not inherit another workspace's programs, knowledge or seed overrides. Pytest configure/unconfigure hooks disable dotenv loading before collection and restore the prior loader afterward. Unconditional session-autouse repository priming is retired. Source lookup, explicit cache priming and staging reject source/cache/destination roots inside the checkout, including descendants, before copying or directory creation, with an explicit synthetic-workspace error rather than a skip or private fallback. A subprocess regression executes the actual root plugin with private read/copy guards; selected synthetic suites also pass with normal root hooks enabled. This qualifies the bounded startup/shared-helper paths, not every repository test: legacy report/triage tests that supply the checkout must migrate to genuine synthetic inputs before broader/full-suite parity is claimed. Direct private-state readers outside these helpers remain outside this qualification.

**Synthetic fixture paths (RELO-W0.33b):** Context-reference workspaces and the trace-capture invalid-parent test use pytest temporary paths rather than the current directory or source files. The nested startup regression disables its own pytest cache provider and bounds its subprocess wait; other pytest configuration is unchanged. These scoped tests do not establish full-suite isolation or operational qualification.

### 17.3 Determinism

Command fixtures must bind archive/fact-store inputs as well as report/program configuration to their temporary workspace. Staging synthetic program YAML alone does not prevent a command helper from using a checkout-global archive root. The freshness command tests exercise the existing behavior with these roots bound, without private fixtures or application API changes.

Clock injection (`datetime(2025,11,10,17,0,0,UTC)`), seeded UUIDs, sort-before-emit. All golden tests are byte-identical comparisons.

### 17.4 Key Contract Tests

| Contract | File | Assertion |
|----------|------|-----------|
| Zone boundary | `test_import_boundaries.py` | AST scan: zero `src.ai` or `src.m365` imports in `src/core/` |
| Journal immutability | Unit tests | Journal files never modified; review decisions in sidecar |
| Status single write path | `test_inv2_write_confirmed_single_write_path` | Only `snapshot_store.write_confirmed()` writes confirmed status snapshots, and only `commands/confirm.py` calls it |
| Magazine single write path | Magazine archive contract | Only `magazine/archive.py` creates, replaces or removes newsletter release content |
| Magazine render replay | Synthetic renderer golden and archive replay tests | Equal inputs and renderer version are byte-identical; replay reproduces `canvas.json` and `payload.json` |
| Magazine bundle safety | Bundle contract | Approval, pin, version and render digest must match; only allowlisted SharePoint POST endpoints are present |
| Signal dedup | `test_signal_dedup.py` | Same fingerprint → deduplicated; different sources → both kept |
| Single external mutation path | `test_relo_actuation_single_path.py` | Direct actuation dispatch is refused even with an environment override; retired direct provider calls are absent from command paths; `ado_writer.py` has exactly one provider request primitive |
| Legacy dual-path ratchet | `test_legacy_path_retirement.py` | D-16 `cost_guard.json` projection write frozen at one site; SQLite read precedes JSON fallback; governance tokens present in this spec |
| Architecture fitness ratchets | `test_architecture_fitness.py` | `LINE_BUDGETS` and `BROAD_EXCEPTION_BUDGETS` cannot grow; no new zero-importer `src/` module beyond `_R1_ZERO_IMPORTER_SRC_BASELINE`; retired callerless helpers stay absent |

#### Code deletion and maintainability ratchets

**Deletion rules.** Production code may be deleted only when: (1) its behavior is characterized; (2) the replacement path exists; (3) deterministic safety/truth behavior is preserved; (4) blind or golden comparison passes; (5) shadow telemetry shows no regression; (6) rollback is available; (7) imports, callers, tests and docs are removed in the same change; (8) a no-growth ratchet prevents reintroduction.

**Size target.** Removing superseded paths is expected to delete roughly 3,500–5,000 net production LOC. This is a planning outcome, not a gate, and cannot justify removing deterministic safety. Test/evaluation code, and production truth, recovery, privacy and safety code, may grow.

**Protected code.** Never deleted to reach a size target: source parsing and identity; dates, revisions, pagination, deltas and relations; graph traversal and planning; risk/forecast arithmetic; schema/semantic validation; evidence and lineage; privacy/injection screening; budgets, quality gates, outbox, reconciliation and audit; deterministic exact-marker extraction; deterministic rendering and Outlook constraints. The AI-output controls `src/core/ai_schema_gateway.py`, `src/core/injection_detector.py`, `src/ai/safety/pii_scrubber.py`, `src/ai/grounding.py` and `src/core/quality_gates/ai_release_audit.py` are protected and must be strengthened before the AI layer is enabled. Hard word/count, schema, recipient, Outlook, accessibility and prohibited-content checks remain compact deterministic validators; prompting does not replace them, and a synthesis model is not its own independent reviewer. AI-governance code is deleted only after the layer has run in shadow (enable, observe, then delete).

**Deletion candidates** (open: RELO-W6.5; learning paths open: RELO-W6.11):

| Candidate | Deletion gate |
|---|---|
| `_route_known_intent` branch chain → declarative route catalog with typed handlers | Characterization parity; local holdout |
| Repeated AI cache/deployment/context/validation/release helpers → `StructuredFeatureRunner` | All call sites on the runner |
| Deprecated Graph/change-feed/hydrator implementations | One approved M365 provider operational |
| Semantic prose heuristics in `src/core/voice_validator.py` and `src/core/verbosity_enforcer.py` (hard constraints retained) | Hard-constraint parity plus blind comparison |
| Rigid telemetry prose assembly (numeric fact calculation retained) | Typed fact parity; zero-cost fallback |
| Direct actuation adapter/dispatch remnants | Unified outbox fault matrix |
| Losing context-compiler pilot/baseline path | Preregistered comparison |
| Repeated WorkIQ discovery and duplicate provider paths | Durable enumeration path |
| Duplicate risk normalizers and `_risk_rank` helpers | Focused-scan parity |
| `src/ai/edit_learner.py` | Forensic retention; no runtime prompt consumer |
| `src/ai/draft_reviewer.py` (re-evaluate) | Deterministic release checks retained; offline blind/human evaluation |

**Maintainability gates.**

- Architecture tests enforce one AI runner and one external mutation path.
- New routing aliases are data, not branches. New source providers implement existing ports. A new prose builder must justify why the deterministic-fact-plus-synthesis path is insufficient.
- Duplicate `_risk_rank`, risk-normalization, deployment-resolution and cache-key helpers are prohibited by focused scans. (open: RELO-W6.5)
- Every migration shim or dual path has an owner, a removal condition and a deadline, and a contract that lets it only shrink.
- Ratchets apply to gross figures, not only net: production LOC added and removed separately; counts of new persistent stores, registries, wrappers and background workers; new third-party dependencies; new persistent schemas; abstractions retired. Every new persistent boundary requires an ADR. (open: RELO-W6.5)

**Dual-path retirement.** The tracked authority for dual-path retirement is this specification plus `tests/contracts/test_legacy_path_retirement.py`; the human-facing `docs/legacy-retirement-ledger.md` is a local mirror. To retire an entry: (1) confirm its retirement trigger (no remaining consumers); (2) delete the legacy path and its dead helpers in one atomic change; (3) change the contract to assert the legacy path is absent (ceiling 0) and remove the entry; (4) mark the underlying debt item resolved here.

**RELO-W6.6 canonical closure trace.** Before a deletion or card closure,
the qualification packet names every closed card and maps each one exactly
once to a permanent `canonical_target` and `permanent_surface`:
`spec_invariant`, `governance_decision`, `budget`, `test`, `runbook`, or
`evidence_ledger`. The mapping's `evidence_ref` must identify a real
qualification artifact. `temporary_binding_only_refs` is empty: no binding
decision may remain only in an archived or temporary specification. A
mapping without a closed card, or a closed card without a mapping, fails.
For each replaced repository path, the packet also retains the exact old and
new paths, caller inventory, shadow evidence, test artifacts, qualified
dependency gate, rollback window and bounded production LOC. A valid mapping
or manifest is evidence for a later deletion decision; it is not deletion
permission.


### 17.5 Execution

```bash
pytest tests/ -q -m "not perf and not integration and not operator"
pytest tests/ -q -n 4 -m "not perf and not integration and not operator"
pytest tests/ -q -m perf
pytest tests/ --run-integration     # Authorized live provider qualification
```

Each hosted functional shard prepares the hash-verified tokenizer cache before
tests start. The required CI job combines fresh statement and branch evidence
from all ten functional shards. It checks the complete `src/` and `cli.py`
inventory and enforces the whole-source and changed-code floors in
`governance/test-policy.json`.

Latest full-suite execution evidence is recorded in `governance/test-evidence.md` (the canonical evidence log); `output/__green_run.txt` is a stale local artifact and must not be cited — see `scripts/check_spec_drift.py` `p9-dead-green-run`. The current suite shape is computed at CI time by `scripts/derive_spec_counts.py` (WS-9 step 2 deliverable); UIL additions remain a tracked evidence entry.

---

## §18 Dependencies & Build

**BL-C5 (2026-07-22): `pyproject.toml` is the sole packaging authority.** The
former flat `requirements.txt` is retired; a base install (`pip install -e
.`) gets §18.1 only, and each optional integration is an extra a caller
opts into explicitly (§18.2).

### 18.1 Core Dependencies (`pyproject.toml` — `[project.dependencies]`)

```
azure-identity>=1.17.1   # Azure auth
cryptography>=43.0.0     # Encrypted profile storage
Jinja2>=3.1.4            # Template rendering
jsonschema>=4.23.0       # Config schema validation
keyring>=25.3.0          # OS-backed secret storage
beautifulsoup4>=4.12     # HTML parsing
soupsieve>=4.0           # Patched Beautiful Soup selector dependency
icalendar>=5.0           # Calendar (.ics) parsing
portalocker>=3.1.1       # Cross-platform file locking
pypdf>=7.2.0             # PDF text extraction
python-docx>=1.1         # Word document generation
PyYAML>=6.0.2            # YAML parsing
requests>=2.32.3         # HTTP client
rich>=13.7.1             # CLI output formatting
python-dotenv>=1.0.0     # .env file loading
typer>=0.12.3,<0.26      # CLI framework (upper-bounded — see pyproject.toml's own comment)
click>=8.1.7,<8.4        # typer's dependency (same upper-bound reasoning)
```

Current repo-managed base dependency count: 17 packages in `pyproject.toml`'s `[project.dependencies]`.

### 18.2 Optional Dependencies (`pyproject.toml` — `[project.optional-dependencies]`)

```
dev       = pip-audit>=2.7.0, pytest>=8.3.0, pytest-cov>=7.1.0, pytest-xdist>=3.6.0, pytest-mock>=3.14.0, mypy>=1.10.0
ai        = openai>=1.30.0, tiktoken>=0.7.0
ai-local  = rapidfuzz==3.14.6            # current local fuzzy/FTS fallback; no local-inference engine
m365      = msgraph-sdk>=1.15.0, opentelemetry-api>=1.45.2
kusto     = azure-kusto-data>=4.3
render    = matplotlib>=3.8
```

### 18.3 Package Config (`pyproject.toml`)

```toml
[project]
name = "vertex"
version = "0.1.0"
requires-python = ">=3.11.5"
# See §18.1 for the full [project.dependencies] list and §18.2 for extras.

[project.scripts]
vx = "cli:app"
vertex = "cli:app"

[tool.setuptools]
py-modules = ["cli"]

[tool.setuptools.packages.find]
where = ["."]
include = ["src*"]
```

### 18.4 Runtime Requirements

- **Python:** ≥3.11.5 (slots=True, structural pattern matching)
- **OS:** Windows (primary), macOS/Linux (supported via portalocker)
- **Git:** Required for `vertex kb changelog`
- **Editor:** `$EDITOR` for `vertex edit`

- Last updated: 2026-11-18 — OD-11 wires bounded WorkIQ windows and the read-only SharePoint enumerator/hydrator into `vertex rev run`. WorkIQ is limited to four configurable seven-day windows by default and exposes budget/truncation as `Incomplete`; SharePoint fixture acquisition is explicit and read-only while live Graph consent remains separately gated (§13.6).

---

*End of tech spec.*
