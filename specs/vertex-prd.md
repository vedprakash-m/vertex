# Vertex — Product Requirements Document

**Version:** 1.0  
**Status:** Reflects implemented state as of 2026-07-08 — the newsletter read-path closure (`specs/fix-data-flow.md`, archived) landed on top of the 2026-07-07 REV activation proof; remaining operator/human-paced work is governed by ADR-0021 and the selected private RELO work ledger.
**Companion specs:** [vertex-tech-spec.md](vertex-tech-spec.md) (technical specification) and [vertex-ux-spec.md](vertex-ux-spec.md) (binding for visual design, layout tokens, rendering rules). Current work status derives from `scripts/derive_relo_progress.py` and `scripts/verify_relo.py`, never from a private plan path.
**Scope split:** This PRD owns product intent, operator workflows, constraints, and acceptance criteria. Exact schemas, module inventories, and implementation signatures live in [vertex-tech-spec.md](vertex-tech-spec.md).  

## Changelog

- Last updated: 2026-12-27 - State the four effectiveness goals (§19.2) and require that failed reads neither remove other query results nor clear stored contradictions (§9.1).
- Last updated: 2026-12-24 - Add checked fact listing and draft citation review to the Program Context exchange (§9.32, §10.2).
- Last updated: 2026-12-24 - Require direct read-only WorkIQ mail and calendar candidate evidence and honest failure reporting.
- Last updated: 2026-12-24 - Keep removed-section claims out of post-confirm persistence without narrowing the release gate (§9.12).
- Last updated: 2026-12-24 - Require explicit windows matching the declared window for change figures and source-time warnings on selected results (RVX-FR-06).
- Last updated: 2026-12-24 - Clarify unknown action owners (QG-15) and record the incremental projection scale test (INV-RELO-25).
- Last updated: 2026-12-24 - Add explicit repair and drop routes to the Program Context refresh exchange (§10.2).
- Last updated: 2026-12-24 - Make carrying prior-issue prose forward opt-in per edition (§14.7).
- Last updated: 2026-12-23 - Document deterministic actuation fault evidence, rolling confirmed-cycle measurement, advisory specification mapping, default-off AI model/shadow safeguards, ADO dependency/watermark hardening, bounded M365 identities, knowledge/feedback safeguards, read-only risk/lifecycle behavior, W4 health explanation and partial surface comparison, W5 offline outbox safeguards and opt-in Kusto evidence declarations.
- Last updated: 2026-12-23 - Add a private opt-in exchange hook for Program Context refresh; agents write and review drafts, and completion requires verified publication.
- Last updated: 2026-12-22 - Align the SharePoint newsletter lane with Article layout, title-banner identity, deterministic save normalization and human-only Share > Send as email; retain evidence gates without printing their labels. Live qualification remains separate.
- Last updated: 2026-12-12 - Ratify the v35 refix newsletter decisions: agent reads, human-run writes, hash-summary observations, one release approval path, required reply excerpts and Owner confirmation, derived lifecycle, reconciliation rather than automatic discard, and no legacy-record migration. D1-D6 and Q live evidence remains `TODO-VERIFY`.
- Last updated: 2026-12-12 - Extend the SharePoint editorial-newsletter capability with the human-run intent lane, source-safe authoring preview, owner-email admission and governed status trail defined by ADR-0025; live qualification remains separate.
- Last updated: 2026-12-10 - Add the SharePoint editorial-newsletter capability (ADR-0022 to ADR-0024): program-scoped magazine authoring, owner packets and replies, MG-1 through MG-6, deterministic SharePoint rendering, operator-run draft bundles, page observations, and a separate release archive.
- Last updated: 2026-11-30 — Backfilled durable requirements from the retired RELO and launch specifications (ADR-0021): non-goals NG-7..NG-19; §4.5—§4.6 roles; §9.30 launch-profile requirements RVX-FR-01..20 (program homes per the 2026-11-29 repository-home decision); §14.7 RELO-QG gates; §16.6—§16.8 envelopes and remediation NFRs; §17.4 trust boundaries; §18 INV-RELO-1..29; §19.4 launch acceptance; §19.5 remediation acceptance and terminal states. Unimplemented items are tagged with their open ledger card.
- Last updated: 2026-11-21 — RELO-W2/W3 adds hydrated-evidence checkpoints, shared fail-closed completeness, bounded WorkIQ/SharePoint restart semantics, typed Kusto interpretation and cancellation, and explicit scheduled-acquisition degradation. Live provider permission, revocation and operational evidence remain separate.

- Last updated: 2026-11-21 — RELO W2/W3 local acquisition and capture acceptance is implemented: ADO evidence/checkpoint recovery, anti-entropy and shared completeness; immutable scope/binding/snapshot invalidation; bounded native-ID WorkIQ continuation with unqualified-time quarantine; typed Kusto evidence and cooperative cancellation; SharePoint restart/ACL/deletion fixtures; and fail-closed optional/scheduled readiness. Live provider, owner and scheduled-principal evidence remain independently gated.
- Last updated: 2026-11-21 - Completed the RELO-W4 local implementation wave: confirmed verdict authority across report, cockpit, fleet, triage, brief, escalation and review; attributable sprint planning; canonical grounded action extraction; enforced communication budgets; shared claim release grounding; domain lifecycle and bounded historical relevance; verified maintained-context reply closure; and an authority-labelled, fingerprint-revalidated exception/evaluation protocol. D9/owner/blind/live and human WCAG/proficiency evidence remain separate qualification gates (§9.8-§9.12, §18).
- Last updated: 2026-11-21 — RELO-W5's local governed-actuation architecture now has operation-scoped semantic binding, exact payload/approval/principal/evidence marker reservations, exact authorized-effect reconciliation, authoritative terminal receipts, `succeeded`/`audited` restart, deterministic record/replay fault coverage and named compensation policy. Only `create_task.v1` remains dispatch-capable; unqualified ADO mutations and Teams/email remain fail-closed, and real-provider, recipient-delivery and compensation execution qualification remain separate evidence gates.
- Last updated: 2026-11-21 — Add RELO-W6 local qualification enrollment and evidence contracts for dual-label study, matched cycles, routing/economics, blind UAT, dependency-gated retirement, canonical traceability, maturity transitions, governed feedback, continuity holdouts, scale/restore profiles and terminal-state predicates (§18.1, §19.2). These tools enroll and verify owner-selected evidence; live labels, client/projector UAT, private-data review, owner decisions, provider qualification and restore execution remain separate acceptance gates.
- Last updated: 2026-11-19 — Knowledge candidates cover the eight required maintained-context classes and retain explicit OS-principal review/renewal plus verified resolution history; live policy population and qualification remain gated (§7.4, §10.2).
- Last updated: 2026-11-19 — Ratified RELO-D19 (ADR-0020 decision 17): only typed, approved, evidence-linked feedback remains reusable. Confirm now records hash-only governed telemetry, while offline proposals require privacy, contamination, development, frozen-holdout, human-approval and shadow gates before promotion; rollback restores a governed prior version. Raw edit-pattern learning and confirm-time distillation are no longer runtime prompt inputs.

- Last updated: 2026-11-08 — WorkIQ FQ-01 now keeps semantic-only discovery records as in-memory previews; only native-identity-backed WorkIQ signals enter persistence, evidence, actions, provenance, AI feedback context, or source-family corroboration.

- Last updated: 2026-07-08 — Incorporated `specs/fix-data-flow.md` (v1.0→v1.13, archived to `.archive/specs/fix-data-flow.md`) into the canonical PRD/tech-spec. All 13 tracks (A–M) closed: the newsletter's risk and dependency read paths now route through `ProgramReality` (Track B), with the platform's first-ever trust-badge rendering markup (`templates/partials/truth_badge.j2`) live for risk, milestone, and assumption facts; `fact_bridge_enabled` now defaults to `true` with a visible doctor warning when it doesn't (Track A, ADR-0011); the incremental event-projection fold is now wired as an automatic post-write hook under WAL-mode concurrency (Track D, ADR-0010); all 7 render-pipeline `ProgramReality.load()` call sites are consolidated or documented (Track E); the AI-generated executive summary and workstream blurbs now draw on a token-budgeted reality-substrate summary (`src/commands/reality_context.py`) instead of the narrative-only `bundle.program_context`, so structured trust badges and AI prose can no longer silently contradict each other (Track J, PR-11b — closed ahead of this spec's own "next priority after Track C" schedule); a substrate health monitor (gather-freshness, bridge backlog, SoR-vs-actual-read-path consistency via a per-issue render manifest, fact-store location/schema-version consistency) is live in `vertex doctor --storage` (Track K). Per-family investigation found action/decision/commitment have no current main-newsletter read path and workstream's newsletter content is narrative-driven, not fact-per-row — reported honestly rather than force-migrated (§1.1 updated). Two operator-paced follow-ups remain in the private RELO work ledger: deployment-specific stray-database cleanup (BL-B1) and Track D Step 2's conditional production-observation gate (BL-B2). Full suite: 6922 passed, 901 skipped, 0 failed; Deployment activation results remain private and are not certified by these implementation checks.

- Last updated: 2026-07-07 — Incorporated `specs/activation.md` (ACTIVATION-1 v1.0→v1.29, archived to `.archive/specs/activation.md`) into the canonical PRD. §12.7.8 added: **the REV activation sentence has fired on real data** — a human-approved fact from a real program email now appears, cited and reverse-linkable, in a real render, proven by a counterfactual render diff. Getting there surfaced and fixed five previously-undetected code gaps on first real contact (see [tech-spec §13.6.7](vertex-tech-spec.md#1367-activation--real-data-proof-hardening-contracts-and-self-verification-2026-07-07) for the technical detail). `scripts/verify_activation.py --program <id>` now reports 51/56 checks passing for the pilot program; the remaining external/human-paced obligations (Azure Content Safety provisioning and corpus dual-annotation) remain in the ADR-0021-governed private work ledger, not in the canonical specs.

- Last updated: 2026-06-29 — All model-implementable engineering is complete, including the WS-1 read-path migration. The three v1-authoritative families now have `ProgramReality` read-path overlays (`commitment.date_set`, `ownership.changed`, plus the existing `milestone.completed`); `deployment.completed` rides the same `workitem.state` family. The deterministic extractor independently clears the G-floor (G-xtract-prec 86.7%, G-accept-prec 100%) on the preliminary corpus, so the LLM extractor is not required for the precision floor. What remains is purely operator/human-paced (ADR-0006 Amendment A4.2): (1) **S-9e** — recruit a second annotator for the κ dual-label set (0 of 539 candidates dual-labeled today), grow the extraction population, freeze the train/dev/test split; (2) **Q7** — production-extractor promotion deferred until S-9e certifies; (3) **S-10a** — IT provisioning of Azure Content Safety + `VERTEX_AI_JUDGE_DEPLOYMENT` (cycle-time SLO precondition, not on the authority path). The local-only consolidated implementation spec was archived to `.archive/specs/consolidated.md`; PRD/Tech/UX are the only GitHub-synced specs and the source of truth.

- Last updated: 2026-06-27 — Incorporated the remaining consolidated feature-spec decisions into the canonical PRD and made the three core specs the only GitHub-synced specs. ADR-0006 is accepted: `pilot-local` security profile, `automatic_after_deposit` automation scope, NCFL v1 writeable targets (`assumptions`, `decisions`, `milestones`, `risk_register`, `workstreams`), v1 REV-authoritative event set of 4 (`deployment.completed`, `milestone.completed`, `commitment.date_set`, `ownership.changed`), and deterministic extraction as the production default until the S-9 corpus proves LLM quality. NCFL apply is now a governed L3-style local write workflow with optimistic concurrency, recoverable state journal, canonical `save_*` writers, changelog, and ledger recording. Deliverable and incident authority remain Phase 2; scaffolding may exist, but v1 must not treat them as authoritative.

- Last updated: 2026-06-25 — REV Waves 1–7 coding complete. §12.7 implementation posture updated: normalizer data-loss fix + full PII wiring (W1); acceptance as review-state transition + shadow isolation (defense-in-depth, 11 contract tests) + typed lineage fields on fact schema (`domain_event_id`/`candidate_id`) + unified event-type registry (`event_type_registry.py`) + selective family replay + gap lifecycle `GapMatchCriteria` (W2); `RealityCompletenessVector` 3-area platform-level vector + `vertex doctor --rev-health` (W3); ICS/docs wired into `vertex rev run` (W6-1); SQLite candidate/decision store (`candidate_sqlite_store.py`, WAL mode, auto-migration from JSONL+rotated files) replacing JSONL operational state (W7-1); real incremental projection fold `_incremental_fold` with full-rebuild triggers (W7-2); PII pseudonymization with `PseudonymTable` / display-name header extraction / `PERSON_N` token substitution in `privacy.py` + `normalizer.py` + `eml_hydrator.py` (W5-3). 1455 contract tests pass (up from 1405). The historical working spec is archived; remaining work derives from the private ADR-0021 ledger and is OPERATOR-gated or WS-1 large-scope deferred.

- Last updated: 2026-06-24 — Incorporated `specs/program-context-intelligence.md` (REV v1.6, archived to `.archive/specs/`) into the canonical M365 integration requirements. §12.7 REV — Program-Context Intelligence Pipeline added: capability-port pipeline (FR-PCI-1..13), `vertex rev run` command, `doctor --rev-health` diagnostic, capability profiles (`legacy_nl | search_hydrate | rev_verified`), acceptance gates (RV-E1/RV-VP1/RV-V1/RV-A1), and implementation status (P1 engineering skeleton implemented; P0 live consent operator-gated). Working spec archived to `.archive/specs/program-context-intelligence.md`.

- Last updated: 2026-06-22 — Incorporated `specs/move-output-newsletter.md` (archived to `.archive/specs/`) into the canonical workspace layout requirements. §5.3 Issue lifecycle: rendered deliverables land in `programs/<id>/publications/<edition_id>/` (renamed from `output/`; operator runs `python scripts/migrate_edition_output.py --all --verify` to rename existing directories). New **PO-01** doctor storage check surfaces workspace layout state (OK / WARN / ERROR-split-brain / INFO-fresh) on every `vertex doctor` run; split-brain errors abort to prevent artifact divergence. Phase 5 cleanup (remove legacy `output/` fallback) triggers when PO-01 is clean for 2 consecutive runs. The `output_dir` field on `ResolvedEditionPaths` is a deprecated alias for `publications_dir`; remove in Phase 5.

- Last updated: 2026-06-22 — Incorporated `specs/nudge-gaps.md` into the canonical nudge requirements and archived the working spec. The nudge contract now reflects schema 2.1 `full_hygiene` ownership, ProgramReality-backed milestone/action-due resolution, audience-policy enforcement before draft creation, lifecycle-v2 cooldown semantics anchored to human send attestation (`--mark-sent`, optional `--sent-at`), state schema 1.2, publication-index schema 1.1 with content-hash + audience manifest, and `event.nudge.*` fact writes through the single sanctioned seam.

- Last updated: 2026-06-21 — WorkIQ structured retrieval (FQ-01). WorkIQ discovery is now rollback-safe by default (`m365.retrieval.discovery_mode: legacy_nl`); qualified programs can opt into bounded structured JSON enumeration (`structured_json`) with strict client-side validation, uncached union repetitions, and semantic-identity fallback. FQ-01 is preview-only (no new privacy exposure; signals still flow through the existing PENDING/approval gate and scrubbed signal path). The richer FQ-02 bundle (per-thread body extraction, composite privacy policy, source-keyed read model, grounding) is deferred and separately gated. Canonical contract in [tech-spec §13.1.1](vertex-tech-spec.md#1311-workiq-retrieval-contract); UX contract in [ux-spec §12.6.4](vertex-ux-spec.md). The working specification was archived locally under `.archive/specs/fix-workiq.md`.

- Last updated: 2026-06-19 — SharePoint as first-class data source. `vertex gather --sharepoint [--lt-deck] [--force-refresh]` wires the existing SharePoint pipeline into the governed gather loop. LT deck signals (native .pptx extraction via `lt_deck_extractor.py` or WorkIQ NL query) produce PENDING `Signal` entries, require explicit approval, and flow into `WorkstreamEvidence` via `sharepoint_evidence_stage.py`. New config: `m365.sharepoint` block (`SharePointConfig`, `SharePointLtDeckConfig`). New data model fields: `EngMsPage.source_subtype/cadence_days`, `WorkstreamSignalSources.sharepoint_paths/engms_paths`, `WorkstreamEvidence.lt_deck_alignment`. New doctor checks: QG-SP-1 through QG-SP-8. Detail spec archived to `.archive/specs/sharepoint.md`.

- Last updated: 2026-06-19 — Consolidated the WorkIQ/M365 newsletter-enrichment spec into the core PRD. `vertex enrich` is now documented as the governed pre-report M365 evidence path: WorkIQ email/Teams evidence is extracted into `WorkstreamEvidence`, review-gated as pending signals, and made available to report/propose AI only after approval. Reference-doc updates (eng.ms / SharePoint-backed knowledge pages), ADO telemetry summaries, feedback-loop context reuse, and rendered section-level source footnotes are now part of the canonical requirements. The working spec `specs/newsletter-workiq.md` is archived locally under `.archive/specs/`.

- Last updated: 2026-06-19 — Evidence extraction pipeline (ME-01 through ME-05) incorporated. §5.3 Issue Lifecycle: `vertex enrich` noted as optional evidence enrichment step after gather. §9.1: §9.1b Evidence Extraction added documenting `--extract-evidence`, `vertex enrich`, and the WorkIQ → WorkstreamEvidence → evidence_store.jsonl pipeline. §19.1: `vertex enrich` success criterion added.

 Evidence pipeline Phases 1-4 complete (BL-19/20/21/22/25/26/27/31/32/40 from commit 4c3838b): `WorkstreamEvidence`/`EtaRecord`/`SourceRef` domain models (`evidence_models.py`), `ContentExtractionAgent` (`content_extractor.py`), `LocalKbReader` (`local_kb_reader.py`), `EvidenceProvenanceRecord` (`evidence_provenance.py`). Edition resolver migrated to programs-tree lookup (`programs/*/editions/<id>.yaml`) with backwards-compat root fallback (GAP-31). BL-09/10/11 doctor checks for empty workstream registry and missing `name` fields. Companion docs no longer treat retired gap or backlog files as current authority.

- Last updated: 2026-06-21 — Incorporated `specs/fix-nudge.md` (v2.3, archived to `.archive/specs/`) into the canonical nudge requirements. §10.2 `nudge` row: clarified the heat-map EML is a generated **draft** (`X-Unsent: 1`, never sent), driven by per-edition `full_hygiene` config (data-driven N-section engine, no hardcoded A/B/C model), with cooldown from `hygiene.cooldown_days` (minimum across matching sections), `nudge_audit.jsonl` audit, and `vertex doctor --nudge` (NQ-1..NQ-9) validation. Command-options table: `--stale-a/b/c` marked as a deprecated shim (`--stale-override` is canonical).
- Last updated: 2026-06-16 — Incorporated Acme onboarding learnings: §9.2 FR-SG-38 auto-approval policy added (≥10 signals at ≥80% approval rate → remaining PENDING auto-approved, `min_sample=10`, `ceiling_rate=0.8`, `floor_rate=0.2`); §10.2 `nudge` row updated to note `FullHygieneRow` covers QG-1/QG-9/QG-24 natively and M365/DPA approval is not required; §10.2 `discover candidates` row updated to add `--source prose_extract`, `--source-dir`, `--wave 1|2|3|4` flags (W1-W4 prose extraction implemented, commit 1eb3c30); §10.2 `confirm` flags updated to include `--ack-forecast`. Spec `specs/acme-onboard.md` archived to `.archive/specs/acme-onboard.md` (rev bw, 97% completion).

- Last updated: 2026-06-12 — Incorporated `specs/data-model.md` (event-sourced program ledger) into core specs and archived the feature spec to `.archive/specs/data-model.md`. §2: Added 5 ledger/knowledge-plane glossary terms (`LedgerEvent`, `CandidateEvent`, `TemporalConfidence`, `ConfidenceTier`, `KnowledgeClaim`). §7: Added §7.4 Ledger & Knowledge Plane Models. §10.2: Added `ledger`, `discover`, and `knowledge` commands. §14.7: Added QG-DM-1..13 quality gates. §18: Added INV-DM-1..6 invariants. All implementation is complete; only OPERATOR-gated work (backfill execution, live discovery validation) remains.

- Last updated: 2026-06-10 — Spec consolidation: re-debt.md and remains.md archived to `.archive/specs/`; operational readiness moved to the private ADR-0021 work ledger; `specs/` folder now contains only canonical committed specs. §2 Glossary expanded with reality substrate terms (TruthLevel, FactAssessment, ProgramReality, FleetReality, RealityConflict, AttentionItem, RealityDelta, ActuationProposal, FactSorState, EntityRegistry). §5.1 module counts updated to current (295/35/26/235). Former plan forward-references were retired.

- Last updated: 2026-06-15 — re-debt WI-8.1 closeout: §1.1 TPM/EM Operating Thesis added (reality-substrate model, `ProgramReality` facade, G-1 read-contract, truth-level attribution, disposable-projection rule); §4.4 Jobs-displaced Matrix added (cross-ref to re-debt §3.2; 15 grunt-job rows with absorbing capability and phase); §1 implementation posture updated (241 Zone A modules, 30 Zone B modules; reality substrate phases 1–7.4 complete summary; Phase 5 + 7.1/7.2 + 8.2 remaining work noted).

- Last updated: 2026-06-09 — Phase 4/5/6 debt-remediation wave closed (debt.md rev 277–351): persisted-state grounding hardened across all 28 file-backed stores (strict loader contracts, no silent coercion on replay); JSONL append-only rotation live for all 7 high-risk writers (10 MB per-stem cap, bounded `retain=5` window); AI safety pipeline (`process_generated_text`) now mandatory on every AI handoff — no bypass path in `src/ai/`; `frontier_eligible` flag in `ai_policy.yaml` is a real operator kill switch enforced at deployment-resolution time; `AI_PROPOSAL_TTL_DAYS = 14` constant governs proposal GC and `doctor --ai-proposals` reporting. New CLI surfaces: `vertex doctor --source-waivers` (schema validation + expiry check); `vertex rollback --drill [--archetype <name>] [--notes <text>]` (side-effect-free sandbox simulation + `s7a_rollback_drill` proof recording); `vertex facts dual-read-log`, `vertex facts pin-snapshot`, `vertex facts detect-drift`. `ProgramEvent` dataclass is the canonical seam for event-style fact types; `event.issue.skip` is the first migration; `workstream.association` and `baseline.trust_event` fact types now dual-write to the Fact Store. `ProviderRegistry` extended with connector registration (`register_connector` / `resolve_connector` / `connector_types()`). Working docs `debt.md`, `ops-ready.md`, and `prod.md` archived to `.archive/specs/`; remaining work derives from the private ADR-0021 work ledger. Implementation posture: test suite at 4,300+ tests (4,023 unit + contract tests in recent targeted slice).

- Last updated: 2026-06-02 — Folded autonomous M365 source-discovery behavior from `discover.md` into the canonical PRD: authored meeting/chat/email names are discovery intent, gather now auto-resolves unique high-confidence matches into UIL registrations, ambiguous matches stay in the governed candidate queue, and `doctor --operator-gates` now maps discovery debt into six actionable states.

- Last updated: 2026-06-02 — P1 scope decision applied: §1 and §3 now scope Vertex to any Microsoft TPM program within the declared archetypes/exclusions, while broader TPM/EM global + non-ADO ecosystem expansion remains roadmap, not current supported scope.
- Last updated: 2026-06-02 — P7 spec-drift closure: §9.1 updated to describe ADO UIL as default-on while Kusto/Teams/IcM remain env-gated; §2 and §9.1 source-health wording refined so `required: false` roles warn without blocking and required roles remain the bounded confirm gate; fact-store migration text kept aligned with shadow-write foundation landed / SoR flip pending.
- Last updated: 2026-06-01 — §2: Added signals-fidelity glossary terms (`ProgramFactStore`, `ProgramFact`, `SourceContract`, `SourceHealth`, `SignalClass`, `Judgment`, `Chronicle`/`ProgramEvent`, `ExternalDependency`, `ReviewPack`, `ConversionFidelity`, `ETACredibility`, `Checkpoint`); §9.x: Signal Sourcing & Synthesis Fidelity capability (Program Fact Store system-of-record, fail-loud source health); §10.2: `facts`, `connectors`, `rollback` commands; §14.7: QG-SG-01, QG-SG-09, QG-SG-20 gates; §18: INV-SG invariants note. Reflects the implemented (coding-agent) portion of signals.md. Remaining operator/human-gate work from the former signals and readiness plans derives from the private ADR-0021 ledger.
- Last updated: 2026-05-30 — §2: Added chart pipeline glossary terms (`ChartPipeline`, `ChartCacheEntry`, `ChartRenderer`); §9.1: Chart pipeline listed as Phase L0 capability; §14.1: QG-20/21/22 added to quality gate framework; §14.7: QG-20, QG-21, QG-22 chart gates added. Reflects charts.md implementation (archived to `.archive/specs/`).
- Last updated: 2026-05-29 — §2: Added `HintKind`, `NarrativeDeltaHint`, `HintProposal`, `GovernanceState`, `DecisionRecord`, `ExecSummaryStalenessFinding`, `PullRequestSummary` glossary terms; §10.2: `hints` command and `decisions governance` subcommand; §14.7: QG-23, QG-24, QG-25 quality gates; §19.1: hint engine and governance functional completeness criteria. Reflects hands-off.md implementation (archived to `.archive/specs/`).
- Last updated: 2026-05-27 — §2: Added `ProgramContext`, `ContextMaturityLevel`, `ContextGap` glossary terms; §4.1: doctor --context/--fix-hints PM need; §10.2: doctor `--context`/`--fix-hints` flags, fleet context health columns; §18: context health invariants note; §18.1: context maturity integration. Reflects program-context-maturity.md implementation (spec archived to `.archive/specs/`).
- Last updated: 2026-05-27 — §9.1: Phase 4a parity gate PASSED (`VERTEX_UIL_ADO=1` ready for default rollout), Phase 5 ADO old-path removal confirmed complete; §12.1: UIL migration spec archived (`.archive/specs/unify.md`), M365 migration ready.
- Last updated: 2026-05-26 — Updated §9.1 with UIL channel abstraction, §10.2 with `vertex integration` commands and `vertex registry` UIL bridge, §12 with UIL architecture note.
- Last updated: 2026-05-23 — Consolidated the former ingestion, feature and readiness plans into historical archived records; current status derives from the private ADR-0021 ledger.

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Glossary](#2-glossary)
3. [Problem Statement](#3-problem-statement)
4. [Personas & Needs](#4-personas--needs)
5. [Architecture Overview](#5-architecture-overview)
6. [Directory Structure](#6-directory-structure)
7. [Data Models](#7-data-models)
8. [Configuration System](#8-configuration-system)
9. [Functional Requirements](#9-functional-requirements)
10. [CLI Reference](#10-cli-reference)
11. [AI Layer](#11-ai-layer)
12. [M365 Integration Layer](#12-m365-integration-layer)
13. [Visual Design & Rendering](#13-visual-design--rendering)
14. [Quality Gates & Editorial Contract](#14-quality-gates--editorial-contract)
15. [Testing Strategy](#15-testing-strategy)
16. [Non-Functional Requirements](#16-non-functional-requirements)
17. [Privacy & Data Sensitivity](#17-privacy--data-sensitivity)
18. [Invariants](#18-invariants)
19. [Success Criteria](#19-success-criteria)
20. [Dependencies & Infrastructure](#20-dependencies--infrastructure)

---

## §1 Executive Summary

Vertex is a config-driven TPM intelligence platform for **Microsoft TPM programs** operating within the declared supported archetypes and exclusions. It maintains a shared program model across workstreams, risks, milestones, dependencies, decisions, and evidence, then projects that model into Outlook-compatible HTML newsletters, daily digests, LT decks, quarterly retrospectives, Teams messages, and related operator surfaces.

The current deterministic kernel pulls live data from Azure DevOps (ADO), computes week-over-week deltas, scores risk across workstreams, and renders the weekly newsletter plus adjacent output surfaces from that shared program model. Weekly publication remains the primary operating loop today, but it is a projection of the program model rather than the system's defining boundary.

**Current supported scope:** Microsoft TPM programs using the declared supported archetypes and exclusions (SD-8 scope decision pending formal enumeration in a 3-row scope matrix). **Roadmap direction:** broader TPM/EM adoption outside Microsoft and additional non-ADO ecosystems (for example Jira and Slack) are intentional future expansion areas, not part of the current supported V-11 bar.

The system operates as a **CLI tool** invoked by an author (the PM), not a service. Every published fact must be source-traceable. The author retains editorial control: Vertex surfaces evidence; the author applies judgment. AI features are opt-in and operate behind a safety pipeline; deterministic output is the default.

### 1.1 TPM/EM Operating Thesis *(adopted from re-debt.md §1.1 — WI-8.1)*

Vertex is the source-of-truth **reality substrate** for technical program management and engineering management. It continuously ingests data from authoritative systems, **validates and reconciles** it (cleaning, entity resolution, cross-source corroboration, conflict adjudication), tracks freshness and provenance for every fact, and powers a growing set of applications that remove manual status chasing, source reconciliation, evidence gathering, stale reporting, repetitive narrative assembly, and routine data entry.

Source systems (ADO, Kusto, IcM, M365) remain authoritative for their *native records*. **Vertex becomes authoritative for cross-source program reality**: the validated, linked, aged, explained picture no single source holds. Every application — report, nudge, risk board, decision brief, ask — is a disposable projection over that model, never a source of truth itself.

`ProgramReality` is the single read facade enforcing this contract (G-1). All projections must read exclusively through `ProgramReality.load()`; the domain accessors return `FactAssessment` tuples with truth level, staleness, disputed flag, and evidence references attached to every fact. The facade is the platform contract; the underlying stores are implementation detail.

Vertex does not replace TPM/EM judgment. Human-confirmed facts outrank machine inference everywhere; machine writes to human-judgment fields never happen; nothing Vertex writes outward executes without approval.

**Key capabilities:**

- **Multi-altitude output.** A single program model produces daily, weekly, deck, lookback, and escalation outputs by changing the edition config — not by duplicating the pipeline.
- **Program memory.** Per-item ADO field trajectories accumulate across issues, enabling ETA drift detection, chronic reassignment alerts, and state oscillation warnings.
- **Multi-source evidence.** ADO, WorkIQ (email/Teams), Kusto, IcM, and SharePoint/LT deck signals feed an append-only journal with an explicit approval workflow before they reach published output.
- **Governed M365 enrichment.** `vertex enrich` turns WorkIQ-derived email/Teams context into `WorkstreamEvidence`, evidence-provenance records, and evidence-quality records; only approved backing signals can influence AI-generated report or proposal text.
- **Reference and telemetry context.** Approved eng.ms / SharePoint-backed reference-doc updates, ADO analytics/sprint telemetry, and approved prior-issue feedback now flow into AI drafting context instead of remaining detached operator-only artifacts.
- **Multi-program support.** Shared knowledge (people, teams, products) lives at the repo root. Program-specific knowledge (workstreams, history, milestones) is isolated per program.
- **ADO write-back.** Comment, tag and field proposal models retain a local preview/audit contract, but every current apply path is fail-closed pending per-operation qualification under RVX-FR-10. No unqualified proposal reaches an ADO provider.
- **ADO vitality.** A culture-change capability measuring how well ADO items reflect reality (freshness, richness, leakage), with graduated nudge surfaces from author-only triage to newsletter sections to ADO board tags.

**Current implementation posture (2026-07-08):**

- Codebase shape: **569** Zone A core modules, 65 Zone B AI modules, 52 Zone C M365 modules, and 286 command modules (re-derived 2026-12-24 via `scripts/derive_spec_counts.py`, whose `collected_tests`/`top_level_cli_*` metrics arch-fix.md Phase 0 fixed — see its changelog). These figures are probe-derived, not hand-maintained; re-run the script rather than editing this line by hand.
- Full test-suite evidence: see `governance/test-evidence.md` (the canonical evidence log; `output/__green_run.txt` is a stale local artifact — see `scripts/check_spec_drift.py` `p9-dead-green-run`). Counts in this section are computed by `scripts/derive_spec_counts.py` (WS-9 step 2).
- Acme Phases 0-2 are code-complete for deterministic operation; remaining issue-078 work is PM/operator execution: approve 20 pending sections, run `review-full`, confirm issue 078 with `--untrusted`, and resolve external ADO/Kusto/M365 data-plane gaps.
- Ingestion is approximately 94% implemented. The remaining gap is primarily live configuration and authenticated validation: ADO PR repository IDs, meeting `series_id` / Teams `thread_id`, Kusto query validation/RBAC, IcM provisioning, L1 metric rollout, and multi-session operational proof.
- AI framework and safety plumbing are present; Acme has `ai.enabled: true`, but AI output remains gated by explicit invocation flags and missing AOAI deployment environment variables.
- Current work identity and status come from ADR-0021 and the selected private RELO work ledger, read through `scripts/verify_relo.py` and `scripts/derive_relo_progress.py`. Former gap, backlog and readiness plans are historical archives only; they do not override the canonical specs, derived ledger state or owner decisions.
- **Reality substrate (Phases 1–7.4 complete):** `ProgramReality` is the single read facade for all projections (G-1 contract). The 5-level truth ladder (GOVERNANCE_LOCKED→RAW_OBSERVED), `disputed` flag, and `provisional_inputs` flag are all wired at read time via `derive_truth_level` + snapshot-indexed conflict and signal sets (GAP-5 complete as of 2026-06-16). Entity registry (exact/fuzzy/casefold), trust ledger, signal normalizer, fact schema registry, commitment store with slip history, and the `vertex ask` named-intent surface (10 intents, zero-frontier O-14) are implemented and contract-tested. `vertex reality export` (§6.12.2) with timeseries replay, per-program cursor manifest, audit log, `sor_flip_boundary` frames, and `NullProjection` O-15 proof are live. The WS-1 read-path migration landed on 2026-06-29: `ProgramReality` read-path overlays exist for the three v1-authoritative families (`commitment.date_set`, `ownership.changed`, plus `milestone.completed`); `deployment.completed` rides the same `workitem.state` family. **The newsletter read-path closure (formerly `specs/fix-data-flow.md`, now archived to `.archive/specs/fix-data-flow.md`) is fully closed as of 2026-07-08**: `risk_stage.py` and the dependency read path inside `milestone_stage.py` now route through `ProgramReality` when a program's SoR mode is non-legacy; the platform's first-ever trust-badge rendering markup (`templates/partials/truth_badge.j2`) now renders for risk, milestone, and assumption facts (correcting [vertex-ux-spec.md](vertex-ux-spec.md)'s 2026-06-15 changelog claim that badges were "already implemented" — direct code investigation found no trust-badge rendering markup existed anywhere until this closure); `assumption` was also migrated (`report_lookback.py`); direct per-family investigation found **action, decision, and commitment have no current main-newsletter read path to migrate**, and **workstream's newsletter content is narrative/dimension-driven prose, not a per-fact section** — reported honestly as a verified finding rather than force-migrated. `fact_bridge_enabled` now defaults to `true` platform-wide (ADR-0011) with a visible `vertex doctor` warning + durable failure backlog when a program's bridge is disabled or failing. The incremental event-projection fold is wired as an automatic post-write hook under WAL-mode concurrency (ADR-0010), removing the need for a manual rebuild step. A substrate health monitor (gather-freshness, bridge backlog, SoR-vs-actual-read-path consistency via a per-issue render manifest, fact-store location/schema-version consistency) is live in `vertex doctor --storage`. The AI-generated executive summary and workstream blurbs now draw on a token-budgeted reality-substrate summary (`src/commands/reality_context.py`) instead of the narrative-only `bundle.program_context`, so AI prose can no longer silently contradict a structured trust badge. Remaining epistemic surfaces: corroboration/conflict E2E proofs (GAP-36); EXPLAIN drill-down (GAP-37) — the mechanism is built (`vertex reality explain`/`vertex ask open_conflicts` render source, counter-source, real display values, truth level, and resolution reason), but unproven end-to-end because no real cross-source conflict has occurred in production data yet, same blocker as GAP-36; and workstream's larger render-model migration (deferred — no current per-fact section to migrate onto).
- **REV pipeline (Waves 1–7 plus deterministic authority slices complete, 2026-06-27):** Program-Context Intelligence (REV) coding waves W1–W7 are substantially complete. Key deliverables: normalizer data-loss fix + PII wiring (W1); acceptance as review-state transition + shadow isolation + typed lineage + unified event-type registry + selective family replay + gap lifecycle (W2); `RealityCompletenessVector` + `vertex doctor --rev-health` (W3); ICS/docs wired into `rev run` (W6-1); SQLite candidate/decision store replacing JSONL operational state (W7-1); real incremental projection fold via `_incremental_fold` (W7-2); PII pseudonymization with `PseudonymTable` + display-name extraction from email headers (W5-3). ADR-0006 accepts the v1 authority boundary: REV `human_comms` can become secondary input for `workitem.state` and `commitment` after clean-cycle gates, not for `judgment`; v1 authoritative REV event types are `deployment.completed`, `milestone.completed`, `commitment.date_set`, and `ownership.changed`. Remaining: S-9 corpus proof before production LLM extraction, UX/privacy/operator proof cycles, and any Phase 2 deliverable/incident authority work.
- **Remaining work (operator / human gates):** All coding-implementable re-debt Phases 0–8, the newsletter read-path closure, and accepted ADR-0006 deterministic gates are code-complete. Remaining items are OPERATOR gates governed by private acceptance evidence and the private ADR-0021 work ledger, with current status derived by the RELO tools: production corpus proof for LLM extraction, live multi-program and multi-cycle operational proof, UX certification, privacy DPA review, deployment-specific stray-database cleanup (BL-B1), and Track D Step 2's conditional production-observation gate (BL-B2).
- **Architecture remediation (`arch-fix`, formerly `specs/arch-fix.md`, archived 2026-07-10):** a 12-audit-reconciled program closing the gap between promised and enforced AI-safety/persistence/actuation guarantees. **Phase 0 (Contract & Evidence Freeze) is fully code-complete**: count-probe repair, model-card reconciliation (all 19 `ai_policy.yaml` features carded), the composed authority-registry view, an opt-in sanitized AI I/O capture prerequisite, and an NFR/OpEx budget freeze scaffold. **Phase 1 (Common Persistence Kernel) primitives** (monotonic sequence allocator, workspace leasing with fencing tokens, projection checkpoints, cross-database `UnitOfWork`, a generic durable outbox engine, a content-addressed program checkpoint manifest) were built here and wired into production AI-safety/actuation paths by the successor program below. **`arch-fix`'s remaining scope (the AI Safety Boundary, fail-closed AI audit, approval-anchored actuation) was inherited and completed by `arch-data-fix` (formerly `specs/arch-data-fix.md`, archived 2026-07-15)** — see §12.1a/§12.1b of `vertex-tech-spec.md` for the shipped AI Safety Boundary (`AISchemaGateway`, per-feature `SemanticValidator[T]`, the QG-29 fail-closed release-audit lifecycle, live across every structured AI generator) and the deterministic `ContextCompiler`. `arch-data-fix` additionally shipped the TPM/EM cockpit, a shared program-synthesis narrative contract, gap-driven proactive solicitation, and full operational telemetry/correlation tracing. Its own remaining scope (a production-swap decision pending real comparison data, an unfilled second-annotator governance role, and several calendar-bound items) is tracked in the private ADR-0021 work ledger; `scripts/verify_relo.py` and `scripts/derive_relo_progress.py` are the current read surfaces.

<!--
  spec-posture (machine-readable; parsed by scripts/check_spec_drift.py `p12-posture-block`
  while the private ADR-0021 ledger and `verify_relo.py`/`derive_relo_progress.py` determine current status).
  Each line: `<work-item>: <status> (<date>)`. Statuses: complete | in-progress | deferred | not-started.
  This block is a backwards-compatible posture summary. The prose is narrative; current
  work-item authority is the private ADR-0021 ledger read by the RELO progress tools.

  This legacy posture block is diagnostic history only. Current BL-* identity, status, lifecycle
  and evidence authority come from the private ADR-0021 work ledger as read by
  `scripts/verify_relo.py` and `scripts/derive_relo_progress.py`; the canonical PRD never links
  to a private plan path. `not-started`, `deferred` and `in-progress` rows are retained here only
  as a backwards-compatible posture summary, not as an independent backlog contract.
-->
<!-- spec-posture
WS-1: complete (2026-06-29)
GAP-5: complete (2026-06-16)
GAP-36: not-started [no-backlog-row: tracked under BL-H1]
GAP-36d: complete (2026-07-22)
GAP-37: deferred (2026-07-26) [no-backlog-row: tracked under BL-H1]
T0-4-trust-badges: complete (2026-07-08)
data-flow-v1: complete (2026-07-08)
arch-fix-phase0: complete (2026-07-09)
arch-fix-phase1-cpk: complete (2026-07-15)
arch-data-fix: complete (2026-07-15)
BL-A1: deferred (2026-07-22)
BL-A2: deferred (2026-07-22)
BL-A3: complete (2026-07-22)
BL-B1: complete (2026-07-22)
BL-B2: deferred (2026-07-22)
BL-C1: complete (2026-07-22)
BL-C2: complete (2026-07-22)
BL-C3: complete (2026-07-15)
BL-C4: complete (2026-07-15)
BL-C5: complete (2026-07-22)
BL-C6: deferred (2026-07-22)
BL-C7: complete (2026-07-22)
BL-D1: complete (2026-07-15)
BL-D2: deferred (2026-07-22)
BL-D3: deferred (2026-07-22)
BL-D4: deferred (2026-07-22)
BL-D5: deferred (2026-07-22)
BL-E1: complete (2026-07-24)
BL-E2: complete (2026-07-22)
BL-E3: complete (2026-07-27)
BL-E4: in-progress (2026-07-26)
BL-F1: complete (2026-07-24)
BL-F2: complete (2026-07-25)
BL-G1: deferred (2026-07-22)
BL-H1: deferred (2026-07-26)
BL-H2: complete (2026-07-26)
BL-H3: complete (2026-07-24)
BL-I1: in-progress (2026-07-22)
BL-J1: deferred (2026-07-22)
BL-K1: complete (2026-07-22)
BL-L1: complete (2026-07-22)
-->

---

## §2 Glossary

| Term | Definition |
|------|-----------|
| **Altitude** | The abstraction level of an output: `street` (daily), `helicopter` (weekly), `satellite` (LT deck), `escalation` (incident). Controls signal filtering and template selection. |
| **Claim** | A narrative commitment extracted from a confirmed newsletter (e.g., "UD chunking fix expected by June 15"). Tracked across issues for staleness or contradiction against ADO state. |
| **Confidence** | A four-level assessment (`high`, `medium`, `low`, `none`) attached to signals, forecasts, and evidence packets. |
| **Coverage gap** | An active ADO item with no approved signals and no narrative mention in the current journal window. |
| **Decision-ask** | A leadership ask or decision request surfaced in a confirmed newsletter. Tracked until resolved. |
| **ChartCacheEntry** | A pre-scrubbed, timestamped local snapshot of Kusto rows written by the gather phase, scoped to one edition and query, with a configurable TTL. Stored in `chart_cache/` under the edition root. |
| **ChartPipeline** | The gather-time cache, renderer registry, quality gates, and archive lineage system that extends Kusto sections to support PNG image output via `render_as: chart_image` with `chart_config`. |
| **ChartRenderer** | A registered callable that accepts a `KustoQuery` and pre-scrubbed row data and returns PNG bytes plus metadata; identified by a namespaced ID (`namespace::name`). |
| **Delta** | A change between the current ADO state and the last confirmed snapshot. Types: `NEW`, `CLOSED`, `RISK_UP`, `RISK_DOWN`, `ETA_CHANGED`, `OWNER_CHANGED`, `UNCHANGED`. |
| **DRI** | Directly Responsible Individual — the workstream owner who reviews their section before publish. |
| **Edition** | A specific output configuration: program + altitude + audience + template. e.g., `acme_weekly`. Thin YAML declaration pointing to a shared program model. |
| **Entity graph** | The YAML knowledge base: people, teams, products. Shared across programs. |
| **Evidence packet** | Per-item justification bundle: revisions, comments, enrichments, confidence assessment. |
| **Forecast** | A confidence-weighted ETA prediction based on trajectory history. Shows slip probability alongside the ADO TargetDate. |
| **Freshness** | Per-item staleness assessment: days since last meaningful ADO update, overdue ETAs, ghost items. |
| **Gather** | The process of fetching evidence from all sources and appending signals and trajectory points to the program journal. |
| **Journal** | The append-only JSONL signal ledger. One file per ISO week per program. Review decisions stored in a separate sidecar. |
| **Leakage** | An information leakage event: a WorkIQ signal references a work item, but that item has no corresponding ADO update in the same 7-day window. |
| **Lookback** | A quarterly retrospective edition that aggregates confirmed archive data over a configurable window. |
| **Override** | A per-issue, per-dimension risk level set by the author, taking precedence over the derived risk. |
| **Program** | An organizational context (e.g., Acme, Platform) with workstreams, history, milestones, and program-specific knowledge. |
| **Proposal** | A batch manifest of proposed ADO updates. It remains local preview evidence and expires after a default 72 hours unless overridden by proposal TTL config. Current comment, tag and field apply paths fail closed until separately qualified. |
| **Risk level** | Five-level scale: `High`, `Medium`, `Low`, `Done`, `❓ Needs Input`. The stored enum remains `unknown`; the rendered/operator label is `❓ Needs Input`. |
| **Rolling summary** | AI-generated compressed workstream state (~500 words), regenerated periodically from approved signals. |
| **Scorecard** | A named grid of dimensions, each mapped to a workstream and area-path filter. Cells show risk level, delta, and trend. |
| **Signal** | A single evidence entry in the journal from any source (ADO, WorkIQ, Kusto, IcM, manual). Immutable after write. |
| **Snapshot** | The confirmed state of all work items at the time of `vertex confirm`. |
| **Trajectory** | Per-item ADO field history over time. One JSONL file per work item. Grows only on state change. |
| **Triage** | A prioritized author checklist aggregating all pending work before an editing session. |
| **Vitality** | Composite score (0–100) measuring how well an ADO item reflects reality: freshness, richness, and leakage. |
| **Workstream** | A fluid grouping of work toward a goal, defined by the PM, spanning multiple teams. Not tied to org chart. |
| **Zone** | Architectural isolation boundary. Zone A = deterministic core. Zone B = AI layer. Zone C = M365/external I/O. |
| **ProgramContext** | A compiled, immutable knowledge graph loaded once per operation from the 20 Plane 1 YAML files (`program.yaml`, `workstreams.yaml`, `milestones.yaml`, etc.). Contains `invariant_violations`, `staleness_flags`, and `maturity_level`. Built by `src/core/program_context.py`. |
| **ContextMaturityLevel** | A five-level scale (L0–L4) measuring program-file health: L0 = critical errors, L1 = schema/structure errors, L2 = critical context gaps, L3 = quality degraded, L4 = fully healthy. Computed from invariant violations and staleness. Orthogonal to the program autonomy maturity level. |
| **ContextGap** | A record of a missing or low-quality context field detected at feature-run time (gather, doctor, nudge, etc.). Persisted to `programs/<prog>/_feedback/context_gaps.jsonl` via `src/core/context_gap_store.py` for prioritized remediation. |
| **Plane 1 changelog** | An append-only JSONL log at `programs/<prog>/changelog/plane1_changes.jsonl` that records field-level mutations to the 20 Plane 1 program YAML files across gather cycles (§22 E1 context versioning). |
| **ProgramFactStore** | The program-scoped, bitemporal, append-only system-of-record for synthesized program beliefs (`src/core/program_fact_store.py`). Holds typed facts (Claim, Decision, Action, Risk, MetricObservation, ExternalDependency, ProgramEvent, Milestone, ReviewFinding) keyed by a durable `fact_id` independent of any issue. Newsletters, nudges, the risk registry, action tracking, reviews, and reports are *projections* over this store. Stored in the per-program SQLite DB at `~/.vertex/<program_id>/vertex.sqlite3`. |
| **ProgramFact** | A single durable, source-linked program belief carrying `fact_id`, `program_id`, temporal validity (`recorded_at`, `valid_from`/`valid_until`), precedence, review state, and a `natural_key` for dedup. A change inserts a new revision row and closes the prior row's `superseded_at`; `as_of(t)` time-travel reads the believed state at any past time. |
| **SourceContract** | A per-scorecard-dimension declaration of required vs optional source roles, minimum freshness, and minimum yield (authored in `programs/<prog>/slice_contracts.yaml`). Surfaced in `doctor --channels`; unhealthy required roles block non-forced confirm unless waived (QG-SG-01), while unhealthy optional roles remain warning-only. |
| **SourceHealth** | The runtime evaluation of a SourceContract role as `healthy`, `stale`, `zero_yield`, `auth_failed`, or `unbound`. Transient failures may be waived with owner/date/reason in `programs/<prog>/source_waivers.yaml`; structural `unbound` misconfiguration is non-waivable. |
| **SourceIntent** | A declared meeting/chat/email source Vertex should discover and maintain. It captures PM-authored intent even before a durable `series_id` or `thread_id` exists. |
| **SourceCandidate** | A discovered durable meeting/chat/email identifier with confidence, evidence, lifecycle state, and decision history. |
| **DiscoveryAttempt** | An auditable record of one autonomous discovery pass, including provider, outcome (`no_candidates`, `ambiguous`, `auth_blocked`, `stale_plan`, etc.), count, and expiry window. |
| **SignalClass** | A semantic classification of a signal — `status`, `rca`, `mitigation`, `decision`, `risk`, `dependency` — used to weight synthesis (rca/mitigation/decision rank higher), route decisions to the Decision register, and de-prioritize status-only noise. |
| **Judgment** | A PM override persisted as a typed fact with `owner`, `reason`, `scope`, `provenance`, and `expiry`/`review_date`. Overrides a lower-precedence fact for a bounded window and is itself reviewable; recurring judgments surface as optimization proposals rather than silently mutating derivation. |
| **Chronicle / ProgramEvent** | An append-only log of program-level events (`pause`, `resume`, `dfd_slip`, `pivot`, `commitment`, `approval`, `pm_steering`) feeding exec-summary historical grounding and ETA credibility (`src/core/chronicle.py`). |
| **ExternalDependency** | A tracked cross-team or non-ADO dependency (e.g., a SharePoint List item or GitHub issue) polled read-only via a connector and surfaced in `doctor` with cross-team freshness. |
| **ReviewPack** | A per-DRI bundle of only the claims/signals needing validation for that DRI's workstreams; SME corrections are captured as structured feedback (source-fix / claim-fix / risk-fix / owner-fix / taxonomy-fix) rather than one-off prose edits. |
| **ConversionFidelity** | Per-function (newsletter, nudge, risk, action, review) fraction of required inputs arriving as automatic, source-traceable facts. Persisted to `programs/<prog>/metrics/conversion_fidelity.yaml` and shown in `doctor` so degradation is attributed to the right function. |
| **ETACredibility** | A 0–1 score `max(0, 1 − slip_count·0.15 − slip_magnitude_days/60)` derived from trajectory slip history; surfaced in scorecard tooltip and `doctor`; low credibility on a non-High dimension suggests a risk upgrade. Slip history renders as `~~d1~~ ~~d2~~ d3`. |
| **Checkpoint** | A timestamped snapshot of program stores (risk register, decisions, actions, chronicle, overrides) taken before fact-layer promotion, enabling `vertex rollback --to <checkpoint>` to reverse a bad promotion. |
| **HintKind** | An enum of narrative delta hint categories: `metric_stale`, `hint_stale`, `decision_stale`, `workstream_lead_missing`. Produced by `ado_narrative_hint_engine.py`. |
| **NarrativeDeltaHint** | A single detected gap between ADO evidence and the current narrative. Carries `kind`, `workstream_id`, `severity`, `evidence_refs`, `suggested_text`, `staleness_days`. |
| **HintProposal** | A pending narrative hint awaiting author accept/reject/modify. Persisted to `programs/<prog>/narratives/issue_NNN/hints.jsonl`. |
| **GovernanceState** | DFD date, DFD history, escalation active flag, escalation workstreams, and LT commitment. Persisted to `overrides/<issue>.yaml → governance:`. |
| **DecisionRecord** | A single governance decision with `id`, `workstream`, `type`, `statement`, `source_type`, `source_ref`, `owner`, `status`, `effective_date`, `resolved_date`. Stored in `overrides/<issue>.yaml → decisions[]`. |
| **ExecSummaryStalenessFinding** | A finding from `exec_summary_diff_engine.py` indicating the exec summary has diverged from ADO evidence by more than the similarity threshold (~0.82). Triggers QG-23. |
| **PullRequestSummary** | A pull request record from the ADO Git REST API with 11 fields: `pr_id`, `title`, `status`, `created_by`, `creation_date`, `source_branch`, `target_branch`, `merge_status`, `reviewers`, `repository_id`, `url`. Produced by `ado_pr_client.py`. |
| **TruthLevel** | Five-level belief classification: `GOVERNANCE_LOCKED` (baseline-locked fact), `HUMAN_CONFIRMED` (approved by human in review/confirm loop), `CORROBORATED` (independently confirmed by multiple sources), `SOURCE_VALIDATED` (primary authority source, no contradiction), `RAW_OBSERVED` (ingested but not yet validated). Every `FactAssessment` carries a `TruthLevel`. The truth derivation ladder (5 rules) is in `src/core/truth_model.py`. |
| **FactAssessment** | The read-time wrapper returned by every `ProgramReality` domain accessor. Carries the family's domain view model (`record: ActionItem | RiskEntry | ...`), `fact_id`, `truth_level`, `disputed` (open conflict), `stale`, `provisional_inputs` (INV-16 propagation), and `evidence` (source refs). Applications never receive raw store records; they receive `FactAssessment` tuples. |
| **ProgramReality** | The single read facade (G-1 contract) that all projections must use. `ProgramReality.load(program_id, *, programs_root, as_of, domains)` returns a fully-loaded reality snapshot. Domain accessors: `actions()`, `risks()`, `decisions()`, `dependencies()`, `milestones()`, `assumptions()`, `workstreams()`, `claims()`, `commitments()`. Reality API: `evidence_for()`, `conflicts()`, `stale_facts()`, `attention()`, `pending_actuations()`, `diff()`. Platform contracts: `to_dict()`, `events_since()`, `freshness()`. Implemented in `src/core/program_reality.py`. |
| **FleetReality** | Org-scope, multi-program read facade (`src/core/program_reality.py`). Aggregates per-program `ProgramReality` instances. `FleetReality.load(programs_root)` enables fleet-level `reality status`, cross-program attention, and portfolio health in one call. |
| **RealityConflict** | A detected disagreement between two or more sources about the same fact. Carries `conflict_id`, `entity_id`, `authority_family`, `sources`, `materiality` (material or minor), `resolution` (open/resolved). Material conflicts block rendering (QG-27 forceable). `conflicts(open_only=True)` on `ProgramReality`. |
| **AttentionItem** | A structured triage item from `attention()`. Kinds (closed enum): `DISPUTED_FACT`, `STALE_HIGH_SEVERITY`, `UNANSWERED_DECISION`, `PENDING_ACTUATION`, `CORROBORATED_RISK_AWAITING_REVIEW`, `COMMITMENT_SLIPPED`, `STRUCTURAL_GAP`, `DECISION_OUTCOME_DRIFT`, `OVERRIDE_RECERTIFICATION_DUE`. Carries `priority`, `description`, `action_hint`, `provisional_inputs` flag. `vertex triage --full` is the daily front door for all attention items. |
| **RealityDelta** | What changed between two `ProgramReality` snapshots. Returned by `diff()`. Fields: `added`, `changed`, `retired`, `dispute_opened`, `dispute_resolved`, `non_replayable_families`. Drives "what changed?" prep without manual source checking. |
| **ActuationProposal** | A governed propose→approve→execute→verify record. Three origins: fact-derived (G-11), claim-derived (WI-7.1b), gap-fix (§6.11.3). Every proposal has a TTL, requires explicit human approval (INV-12), and produces a `fact.executed` event or a reverse-proposal on failure. `pending_actuations()` on `ProgramReality`. `vertex actuate review` is the operator surface. Execute admission, including dry-run, requires the currently loaded policy and one enabled matching rule, matching adapter/operation, explicit approval, no gap, and a nonfuture proposal time within the current TTL. Direct dispatch repeats admission before client resolution and retains its default-deny kill switch. Invalid stored approval/time/TTL and nonboolean policy enablement require correction before review, not inferred approval or renewed time. The separate qualified outbox path now binds a real operator identity/current snapshot to the exact normalized payload/effect, atomically reserves revision/effect/rate capacity, and cancels un-dispatched children on revocation or expiry. It remains synthetic/default-off; legacy approval surfaces are not authenticated by that path and effectively-once provider delivery is not certified. |
| **FactSorState** | Per-program, per-family source-of-record mode: `legacy` (reads from artifact stores; fact-store shadow only), `shadow` (dual-read, parity-checked), `primary` (fact-store is authoritative). Accessed via `load_fact_sor_state(program_id)`. Family flip from shadow → primary requires ≥5 clean gather-triage cycles (`fact-store-flip --family`). |
| **NCFL Apply** | Governed context-update write workflow for accepted `ContextUpdateProposal`s. V1 may write only the ADR-0006-approved Plane 1 targets: `assumptions`, `decisions`, `milestones`, `risk_register`, and `workstreams`. Apply requires a fresh hash, optimistic concurrency, canonical `save_*` path, changelog entry, ledger/outbox recording, and repairable journal state. |
| **EntityRegistry** | Program + org-scope canonical entity registry (`src/core/entity_registry.py`). Three-tier resolution: exact match → casefold match → fuzzy match (rapidfuzz WRatio, per-scope thresholds). Aliases learned via `entity_alias_emitter.py`. Enables cross-source entity linking for corroboration and conflict detection. |
| **LedgerEvent** | An append-only, hash-chained record in the program event log. Envelope: ULID `event_id`, `event_type` (one of 52 registered types in 7 categories), bi-temporal `occurred_at`/`recorded_at`, `temporal_confidence`, `confidence` tier, `actor`, typed `payload`, and `source_ref`. Written by `src/core/ledger/event_log.py`; JSONL is authoritative, SQLite index is disposable cache. |
| **CandidateEvent** | A staged discovery output awaiting human triage (accept / edit / reject / skip). Zone B AI extractors and Zone C M365 connectors produce `DiscoveryRunResult` objects; Zone A `discovery_run_recorder.py` is the sole writer of candidate rows. `vertex ledger triage` governs the lifecycle through `pending.jsonl` → `triaged.jsonl`. |
| **TemporalConfidence** | Four-level confidence in an event's `occurred_at` timestamp accuracy: `exact` (known to the minute), `day` (date known, time approximate), `week` (week known, date approximate), `approximate` (only rough period known). Governs projection ordering and conflict resolution. |
| **ConfidenceTier** | Four-level source authority for ledger events: `operator_confirmed > source_authoritative > ai_extracted > inferred`. Maps to `TruthLevel` for the fact bridge (`fact_bridge.py`): `operator_confirmed` → `HUMAN_CONFIRMED`, `source_authoritative` → `SOURCE_VALIDATED`, `ai_extracted` → `CORROBORATED`, `inferred` → `RAW_OBSERVED`. |
| **KnowledgeClaim** | A scope-tagged, predicate-driven knowledge assertion about a program or its context. Stored via `src/core/knowledge/` (claim store + closed predicate registry). Scope hierarchy: `operator > org > portfolio > domain > program`. Surfaced by `vertex knowledge`. Distinct from narrative claims tracked by `claim_tracker.py`. |
| **CockpitSnapshot** | A single, versioned, read-only projection answering "what changed, what can be trusted, what did Vertex automate, what needs a human, what value was delivered, what's next" at glance/scan/deep depth for TPM/EM/operator audiences. Persisted to `programs/<id>/runtime/cockpit/latest.json` + rolling history. `vertex cockpit show\|build\|explain\|compare\|tui\|measure`. See §16.5 of `vertex-tech-spec.md`. |
| **ValueConfidence** | A four-tier honesty bar on any claimed value/time-savings figure: `measured` (real timer-based before/after data), `calibrated` (adjusted from a measured baseline), `proxy` (a heuristic estimate), `unavailable`. A "&gt;80% time saved" claim may only render as `measured` after 8+ matched `WorkflowMeasurement` pairs clear a bootstrap confidence interval — never silently inflated. |
| **AI Safety Boundary** | The mandatory pipeline every structured AI output passes through before consumption: `AISchemaGateway` (schema-only bounds check, both outbound request and inbound response) → per-feature `SemanticValidator[T]` (domain-specific checks) → a durable, fail-closed release-audit lifecycle (`AIRunState`: planned→requested→responded→schema_validated→semantically_validated, then a terminal `released\|rejected\|fallback\|discarded`) enforced by quality gate QG-29. No consumer may read an AI output that isn't durably `released`. See §12.1a of `vertex-tech-spec.md`. |
| **ContextCompiler / ContextManifest** | The deterministic, mandatory evidence-assembly stage every AI feature's prompt context must be compiled through: privacy filter → injection screening → required-evidence reservation → entity/authority filtering → dedup with provenance merge → salience ranking → per-source quotas → token-budget packing, bounded compression and stable batch partitioning. Emits an auditable `ContextManifest` recording included/excluded evidence, telemetry, overflow status and the manifest persistence outcome; an uncompressible required context is rejected rather than unbounded or silently dropped. See §12.1b of `vertex-tech-spec.md`. |
| **ProgramSynthesis** | One shared, program-wide narrative synthesis (through-line, long poles, facts, inferences, source-backed recommendations) assembled deterministically from strategic risks, contradictions, critical-path milestones, and other program-level signals, then AI-authored and QG-29-released before any consumer reads it. Feeds the cockpit, the newsletter exec summary, per-workstream blurbs, `decision_brief_advisor`'s verdict generation, and `vertex brief`'s "Program Narrative" section — one contract, multiple consumer surfaces, never re-derived per surface. See §12.2b of `vertex-tech-spec.md`. |
| **OperationTrace** | A purely internal, Vertex-generated `correlation_id` linking every artifact one logical pipeline run produces (source acquisition, fact write, context manifest, AI release decision, rendered output, actuation intent/receipt) into one queryable trace. Never touches an external system; observability only, never a write blocker. See §12.2a of `vertex-tech-spec.md`. |
| **Solicitation** | A targeted, human-approved question Vertex proposes to a stakeholder when required evidence is stale or missing (e.g. no recent update on a claim nearing its due date). Never auto-sent — routed through the same nudge/Teams/email review-and-approval pipeline as any other outbound draft. A reply feeds back into re-evaluating the originating context gap. |

**Outbox lifecycle admission:** A stored actuation cannot skip from pending/leased to completion, redispatch recorded success, or downgrade a dispatched effect to automatically retryable. The shared store checks transition order transactionally after owner/token admission; rejected transitions preserve retained evidence. Qualified W5 admission additionally binds the retained authorized-effect document to exact approval ID/principal, policy, evidence snapshot, desired value, operation, destination and semantic marker; rejects changed approval revision/payload, stale evidence, disabled scope/rule, exhausted rate/blast capacity, target/revision/state drift, a changed marker/effect reservation or a conflicting active intent; and cancels pending/leased children atomically on revocation or expiry. Confirmed reconciliation requires exact target, value, principal, recipient/manifest and resulting revision evidence. `succeeded` and `audited` rows restart from the retained authoritative receipt without another provider callback. This is complete local state integrity, not live provider qualification or proof of externally visible delivery.

**Create acknowledgement durability:** Completed create-task dispatch retains an append-once provider acknowledgement receipt atomically with its succeeded transition. It records remote ID/revision, exact payload hash, approval/authorized-effect reconciliation and compensation intent independently of the secondary ledger. Terminal, failure, reconciliation and compensation transitions retain atomic state receipts. A post-request response without a positive integer/nonboolean work-item ID remains uncertain, not completed or automatically retryable. Restart from `succeeded` or `audited` consumes the same retained receipt; a changed/missing receipt refuses. No legacy rows are backfilled, and real remote acknowledgement, authenticated provider principal and cross-provider delivery remain separately qualified.

**Observed create revision:** First-create acknowledgements, durable receipts and applied manifests retain the provider's positive integer revision, not a guessed `1`. Missing/null revision remains unavailable; a malformed supplied revision is uncertain and cannot complete or automatically retry. This adds evidence to the acknowledgement contract, not a full remote-state proof or certification of legacy/recovery-adoption revisions.

**Recovery adoption evidence:** Existing marker/title recovery now also requires exact positive integer/nonboolean candidate and readback IDs, and retains the already-required batch read's optional revision instead of guessing `1`. Missing/null revision stays unavailable; malformed identity/row/revision refuses adoption before a success event or create request. This supersedes the prior adoption-revision exclusion only for these observations; uncertain outbox rows, full-field effect proof and authoritative reconciliation receipts remain unqualified.

**Ambiguous create HTTP outcomes:** Mutation transport does not follow redirects or transparently retry. HTTP 408/5xx/nonfinal/redirect responses and invalid/nonobject successful JSON are inconclusive, not evidence that no effect occurred. Creates persist existing terminal uncertainty and reconciliation guidance; definite other 4xx/credential/throttle handling remains unchanged. No automatic recovery, complete effect proof or generalized outbox qualification is implied.

**Create audit target:** Successful first-create audit signals use the resolved applied entry's actual remote work-item ID, matching the receipt and manifest rather than placeholder `WI:0`. Signal identity, entity refs, prose, metadata and review links agree; distinct creates remain distinct audits. Replays do not add success audits and failed/uncertain creates emit none. Historical audit rows are not rewritten; adoption/backlog audit convergence and atomic audit/manifest recovery remain open.

**Verified adoption audit:** Recovery that passes the existing exact marker/title/identity/revision gates records the adopted target through the same audit/review stores. New audit prose explicitly says adoption and metadata marks `adopted_existing`; it does not claim a new remote create or full effect verification. Existing target audits are preserved by dedup; replay and refused recovery add none. This closes the preceding recovery-adoption audit exclusion only; uncertain outbox closeout, backlog audit convergence and atomic audit recovery remain open.

**Requested create-field recovery:** Recovery now also compares every additional field selected by the existing create-patch builder in the same batch read. Missing, malformed or mismatching requested fields block adoption before success audit or dispatch. Assignees require a matching explicit string/`uniqueName` identity, not display-name inference; other additional fields use type-and-value equality. Title normalization and intent-tag membership remain unchanged. This supersedes title/marker-only recovery for new observations; conservative refusal of provider-normalized strings, proposal/retained-intent binding, remote consistency and authoritative reconciliation remain separate requirements.

**Retained create binding:** New attempts persist their original outbox reference before dispatch. Recovery must match that reference's current program/destination/intent key and the retained row's domain, correlation and exact serialized proposal/payload before provider lookup. Semantic effect and approved-marker bindings are atomic first-writer reservations, and a repeated semantic effect under another intent returns the existing outbox owner rather than enqueueing a second provider request. Missing or changed retained evidence refuses with reconciliation guidance, not a new create or adoption. Missing intent on an attempted/referenced entry cannot generate a replacement identity. Legacy manifests without a reference remain supported but unqualified; no authenticated approval, provider fencing, live mutation permission, or legacy backfill is implied.

**RELO-W5 local qualification boundary:** A deterministic synthetic harness records/replays before-lease, after-lease, definite-failure, response-loss confirmed/absent/conflict, pre-receipt crash, succeeded/audited restart, semantic duplicate and compensation scenarios. Replay assertions cover final state, durable receipts, provider callbacks/effects and alerts; zero duplicate provider effects are permitted in the synthetic matrix. The operation registry includes ADO mutation and Teams/email shapes for identity/admission/policy, but only `create_task.v1` is dispatchable and its real ADO transport remains separately gated. Teams/email markers, recipient delivery, irreversible-send compensation and live provider identity/effect semantics still require provider-owned evidence before any parent qualification claim.

**Create audit review recovery:** Verified create recovery can restore a missing review when the exact target audit signal was saved before a review-write failure. It preserves the original signal and every existing review decision, including dismissed/deferred operator decisions. Failed repair remains explicit and does not mark the manifest applied; unverified remote state cannot repair the review. This is bounded missing-review recovery, not an atomic signal/review/manifest transaction or historical sweep.

---

## §3 Problem Statement

Microsoft TPM programs manage evolving program state that leadership consumes through weekly newsletters, LT decks, daily digests, quarterly retrospectives, and related decision surfaces. The weekly newsletter remains the primary publication surface today, and producing it still requires:

1. Pulling dozens of ADO work items across multiple area paths and work item types.
2. Computing deltas against the prior week's confirmed state.
3. Assigning risk to 10+ scorecard dimensions — each requiring judgment informed by ADO state, freshness, comments, and offline signals.
4. Writing workstream narratives that comply with editorial rules (no causal claims, concise, delta-first).
5. Rendering Outlook-compatible HTML that survives email client rendering quirks.
6. Producing derivative outputs (daily digest, LT deck, Teams messages) from the same data.

Without Vertex, this process takes 4–6 hours per issue and is error-prone: stale data, missed items, inconsistent risk assessments, and manual HTML formatting.

**Structural limits Vertex solves:**

| Problem | How Vertex Solves It |
|---------|---------------------|
| No program memory | Per-item trajectories detect ETA drift, chronic reassignment, and state oscillation across issues. |
| Single output format | Edition system projects daily/weekly/deck/lookback from a shared program model. |
| Evidence blind spots | Journal ingests ADO + WorkIQ + Kusto + IcM with approval workflow. |
| Collaboration context stranded outside the newsletter | `vertex enrich` and approved reference-doc/feedback loops feed governed M365 evidence into newsletter and proposal drafting without bypassing author review. |
| Flat config duplication | Thin edition YAML (~15 lines) inherits from shared program config. Adding a program is `vertex onboard`. |
| No feedback loop to ADO | Write-back pipeline proposes bulk comments/tags/fields with revision-based concurrency checks. |

### 3.1 Non-Goals

| ID | Non-Goal | Reason |
|----|----------|--------|
| NG-1 | **Auto-send emails.** | Author controls send until confidence is established. Vertex produces EML files; author proofreads and sends manually. |
| NG-2 | **Ungoverned orchestration.** | Author-in-the-loop advisory and proposal-staging flows are allowed, but Vertex must not take external action or write to ADO/communications without explicit approval for each application. |
| NG-3 | **Real-time streaming.** | Vertex runs on-demand via CLI. No daemon, no webhook listener, no event-driven architecture. |
| NG-4 | **PowerPoint generation.** | Generate slide-ready Markdown for LT decks. Actual `.pptx` generation is out of scope. |
| NG-5 | **Cloud vector store / semantic dependency.** | No external vector DB or cloud semantic memory service. Local semantic indexing under program storage is permitted when justified by operator volume and privacy constraints. |
| NG-6 | **Multi-author concurrent editing.** | Single-author model. Handoff is manual (transfer overrides + narratives). |
| NG-7 | **Replacing collaboration or source tools.** | Vertex does not replace Outlook, Teams, SharePoint, ADO, Kusto or Power BI, and is not a universal portfolio-management, financial/resource-planning or general scheduling product. |
| NG-8 | **Parallel substrates.** | No second knowledge graph, metric registry, workflow database, evidence store, program registry or runtime gate registry. A new persistent store, service or generic abstraction requires an ADR showing the existing substrate cannot meet the requirement. |
| NG-9 | **Broader source permissions.** | Launch work never broadens source permissions or bypasses the current Graph restriction; non-Microsoft adapters are not a launch prerequisite. |
| NG-10 | **Deletion to reduce size.** | Tests, history and governance records are not deleted merely to reduce size; retirement follows RVX-FR-15. |
| NG-11 | **Hosted or write-capable control plane.** | No hosted web service, resident daemon, webhook listener or write-capable browser control plane. An approved OS scheduler may invoke the existing CLI for bounded jobs; browser-rendered content never mutates state. |
| NG-12 | **Model authority over facts or effects.** | An LLM is never the authority for dates, IDs, relations, arithmetic, budgets, approvals or external mutation. Models propose; deterministic policy or a human decides. |
| NG-13 | **Replacing human judgment.** | Prioritization, negotiation, ethical judgment and leadership accountability remain human. |
| NG-14 | **Premature model training or promotion.** | No fine-tuning before routing, prompt, schema, corpus and telemetry basics are correct. No local or economy model is promoted on observed accuracy alone without a lower-confidence-bound and abstention gate. |
| NG-15 | **Manual imports presented as autonomy.** | Manual `.eml`, `.ics` or local-export ingestion is never presented as autonomous M365 acquisition. |
| NG-16 | **Rewriting the truth substrate.** | The event ledger, Program Fact Store, `ProgramReality` facade and quality-gate framework are extended, not rewritten. |
| NG-17 | **Activity counted as value.** | Counts of generated artifacts, proposals or model calls are not human value. |
| NG-18 | **Self-modifying production.** | Feedback never changes production prompts, examples, router weights, thresholds, indexes or policies without versioned review, offline evaluation and re-certification. |
| NG-19 | **Waivers presented as closure.** | A required-source waiver, an advisory terminal state or an on-demand-only posture is never reported as product-vision closure. |

---

## §4 Personas & Needs

### 4.1 Primary: Program Manager (Author)

The author is the single person who owns the editorial output. They use Vertex 1–3 times per week.

| Need | Vertex Feature |
|------|---------------|
| See what changed since the last session before doing deeper triage | Session-start catchup banner plus `vertex catchup` |
| Start with a prioritized local action view instead of checking multiple commands manually | `vertex brief` synthesizes catchup, contradictions, claims, asks, and staged interventions |
| See what changed since last issue at a glance | `vertex triage`, delta engine, What Changed section |
| Set risk overrides efficiently | `vertex override` (interactive), `overrides.yaml` (direct edit) |
| Write narratives with evidence at hand | `vertex edit` opens editor; `vertex evidence` shows attribution |
| Review draft before publish | `vertex report --dry-run` renders HTML and opens browser |
| Get reviewer sign-off per section | `vertex review-sections set`, `vertex review-full` |
| Confirm and archive | `vertex confirm` — quality gates enforce completeness |
| Produce daily/weekly/deck outputs | Edition system — one program, multiple `vertex report --edition` calls |
| Detect stale items and nudge owners | `vertex freshness`, `vertex vitality`, ADO vitality nudge proposals |
| Send weekly hygiene nudges ahead of the newsletter gather | `vertex nudge --program <prog> [--dry-run]` writes a full-hygiene heat-map EML **draft** (`X-Unsent: 1`, never sent) to `programs/<prog>/nudge/drafts/{run_id}.eml`; deadlines and subject urgency resolve through `ProgramReality` when milestone references are present; audience policy (allowed domains, opt-out handling, unresolved-owner behavior, delivery mode, recipient cap) is enforced before a sendable draft is written; `--approve-draft <draft-ref>` records operator audience approval against the draft content hash when approval is required; `--mark-sent <draft-ref> [--sent-at <iso>]` attests the send, promotes the draft to `nudge/published_eml/`, writes publication metadata (content hash + audience manifest), and starts cooldown from attested send time; `--import-sent <published-ref> [--sent-at <iso>]` reconstructs cooldown/publication tracking for already-sent EMLs; `--list-drafts` lists available drafts; sections, sources, stale thresholds, and cooldown are data-driven from per-edition `full_hygiene`; `--stale-a/b/c` retained as a deprecated backwards-compat shim; runs are audited to `nudge/nudge_audit.jsonl`; `vertex doctor --nudge` validates legacy `NQ-*` checks and the `NQD-*` hardening checks |
| Track commitments made in prior issues | `vertex claims`, stale claim detection in triage |
| Search prior confirmed narratives and incident learnings without manual archive grep | `vertex history --semantic` with local semantic index support |
| Prepare for LT meetings | `vertex prep` generates a brief with anticipated questions |
| Close meetings into follow-up actions and draft artifacts | `vertex meeting-close` maps transcript actions into local review, Teams/HTML follow-up, and optional action promotion |
| Diagnose system health | `vertex doctor` validates config, ADO access, knowledge base integrity |
| Diagnose program context health | `vertex doctor --context` validates all 20 Plane 1 program files, reports invariant violations (WS-01…KB-03), staleness flags, and context maturity level (L0–L4); `--fix-hints` appends per-invariant remediation guidance |
| Review and apply section revision proposals without editing every file by hand | `vertex propose`, `vertex review-proposals`, `vertex apply-proposals` |

Valid exact-marker commitments keep their identity when a malformed peer triggers existing fallback extraction, so reacquiring that unchanged commitment does not queue a new identity. Malformed markers and nonmarker content remain eligible for the existing fallback; this does not change approval or effect authority (RELO-W4.5a).

`vertex risks history --program <prog> [--risk-id <id>]` exposes retained archive occurrences and status-update events without restoring archived risks into current judgment. Archive provenance is validated before display; reading does not approve, close, reopen or renew review (RELO-W4.3a).

`milestones assess` exposes attributable accepted commitment-date revisions separately from publication-based target history. This does not infer an approved baseline, forecast, actual completion or exit evidence, and does not change slip/health scoring (RELO-W4.10a).

**Milestone evidence qualification:** A future or target-day milestone with no observed linked work items is Unknown, not On Track or Completed. Non-deferred milestones with no observed items or missing required links carry a coverage gap; missing links preclude inferring completion from only the observed closed subset. Past-due MISSED/declared-complete UNKNOWN and explicit DEFERRED rules remain. Report health counts Unknown, doctor warns, and milestone assessment consumes the same result. This shared assessment does not establish a unified program verdict or new publish authority.

**Report health completeness:** Unassessed dimensions remain in report totals.
An assessed Low/Done subset cannot imply HEALTHY, overall Low/Done, a healthy
streak or a default no-decisions message while other dimensions need input.
Observed High/Medium findings remain visible alongside missing-assessment
counts. Empty reports request assessments. Explicit author asks/BLUF and Top3
items retain priority. Incomplete current/prior assessment coverage suppresses
risk-load comparisons and comparative improvement claims; the existing numeric
diagnostic is labeled incomplete. HTML, Teams and email share this boundary;
QG-8 remains a hard publish block. This is not a full ProgramVerdict migration.

### 4.2 Secondary: DRI (Section Reviewer)

DRIs review their workstream section in Teams format. They do not use the CLI.

| Need | Vertex Feature |
|------|---------------|
| See only my section, not the full newsletter | Per-section Teams review via `review-sections` |
| Correct data errors | ADO edit link in review format |
| Approve or request changes | Author records DRI feedback via `vertex review-sections set` |

### 4.3 Tertiary: Leadership Reader

Leadership consumes the published newsletter, deck, or quarterly lookback. They have no interaction with the tool.

| Need | Vertex Feature |
|------|---------------|
| 10-second health check | Health Banner + Top 3 Now |
| 60-second scan | What Changed + Scorecards |
| Deep dive when needed | Executive Summary + Workstream sections |
| Track trends across issues | Scorecard trend annotations, vitality trend line |

### 4.4 Jobs-displaced Matrix *(re-debt §3.2 cross-ref — WI-8.1)*

Each row names a TPM/EM grunt job, the Vertex capability that absorbs it, and the implementation phase.

| TPM/EM grunt job | Absorbing capability | Phase |
|---|---|---|
| Weekly report assembly & evidence lookup | report projection + `evidence_for()` + `as_of` deltas | 1, 6 |
| Pre-meeting "what changed?" prep | `diff()` + decision-brief projection | 1 |
| Reconciling structured sources (ADO vs Kusto vs IcM) | corroboration engine + materiality-filtered conflict triage | 3 |
| Reconciling human text vs systems | claim-derived proposals through actuation governance (§6.11.4) — structured-ref-bearing claims only | 7 |
| Chasing DRIs for stale status | freshness ledger + nudge projection + structural-gap attention | 3, 5 |
| Manual ADO updates after meetings | actuation: propose → one-click approve → execute → verify | 7 |
| Creating the obvious missing artifact (mitigation task for uncovered risk) | gap-fix proposals (§6.11.3) | 7 |
| Mirroring uncontested system state into program records | `fact.source_sync` — automatic, mirror fields only, after family's primary flip | 5+ |
| Answering repeated stakeholder questions | `vertex ask` 10 named intents (O-14 zero-frontier) | 7.3 |
| Risk rollups across workstreams | risk-board projection + truth levels | 1, 3 |
| Dependency chasing | dependency board + cross-program entities | 1, 2 |
| Spotting silent slippage (theirs and ours) | directional `commitment.entry` + slip history + ETA-credibility digest | 2, 3 |
| Re-checking whether past decisions still hold | decision-outcome tracking via linked assumptions (§6.2.8) | 3 |
| Noticing what's structurally missing | structural-gap rules in `attention()` (§6.1.3) | 3 |
| Multi-program portfolio review | `FleetReality` + fleet-default `reality status` | 5 |

---

### 4.5 Launch supporting roles

The launch profile (§9 "Launch-profile requirements") adds two supporting roles; one authorized operator remains the single writer/coordinator, and additional reviewers do not imply a multi-user database or service.

| Role | Need |
|------|------|
| **Metric owner** | Approves each metric's meaning, source binding, aggregation, freshness and correction policy (RVX-FR-06). |
| **Platform maintainer** | Reproduces behavior from a fresh clone, migrates program homes safely and restores complete program state (RVX-FR-04, RVX-FR-14). |

### 4.6 Operator and governance personas

| Persona | Needs |
|---|---|
| Vertex operator | Truthful source health, cost, latency, quality, outbox and rollback state, plus the exact next command for every blocked item. |
| AI safety / governance reviewer | Model, prompt, schema, context, grounding, approval and release evidence that an independent reviewer can reproduce. |

The DRI persona (§4.2) additionally needs precise asks carrying evidence, owner, due date, dependency and consequence rather than broad status requests. The leadership reader (§4.3) needs what changed, what is at risk, which decision is required, by when, and the consequence of no decision.



## §5 Architecture Overview

### 5.1 Three-Zone Hybrid

```
┌─────────────────────────────────────────────────────┐
│  Zone A — Deterministic Core (src/core/)             │
│  569 modules. No AI imports. No M365 imports.        │
│  Models, engines, stores, renderers, validators,     │
│  reality substrate. ADO/Kusto data acquisition is    │
│  the controlled external I/O exception.              │
├─────────────────────────────────────────────────────┤
│  Zone B — AI Layer (src/ai/)                         │
│  65 modules + prompt assets.                         │
│  Blurb generation, exec summary, anticipation,       │
│  rolling summaries, draft review, safety pipeline,   │
│  tiered router, local tier.                          │
├─────────────────────────────────────────────────────┤
│  Zone C — M365 Integration (src/m365/)               │
│  52 modules. ADO writer, Agency bridge, Graph mail,  │
│  Graph calendar, Teams reader, transcript reader,    │
│  enricher, discovery adapters, backfill.             │
├─────────────────────────────────────────────────────┤
│  Orchestrator (src/commands/)                        │
│  286 command modules. Wires zones together.          │
│  CLI entry point: cli.py → Typer app → commands.     │
└─────────────────────────────────────────────────────┘
```

**Sacred boundary:** `src/core/` must not import from `src/ai/` or `src/m365/`. Enforced by `tests/contracts/test_import_boundaries.py` (AST-level check on every `src/core/*.py` file).

**Five-Plane Architecture (vocabulary only — not enforced):** The implementation can also be understood through a conceptual Five-Plane model:

| Plane | Purpose | Primary Modules |
|-------|---------|----------------|
| Evidence Plane | Ingest and validate signals from all sources | `journal.py`, `trajectory.py`, `ado_client.py`, `agency_bridge.py` |
| Program Model Plane | Maintain structured state across workstreams, risks, milestones, dependencies, decisions, assumptions | `scorecard_engine.py`, `delta_engine.py`, `forecast_engine.py`, RAID stores |
| Automation Plane | Stage and audit ADO proposal evidence; signal dedup; vitality observations | `ado_proposal.py`, `ado_reconcile.py`, `vitality_scorer.py`; comment/tag/field provider dispatch is fail-closed pending qualification |
| Collaboration Plane | Reviewer pane, Adaptive Cards, escalation, nudge, prep briefs | `review_full.py`, `escalate.py`, `notify.py`, reviewer templates |
| Governance Plane | Quality gates, audit, manifest, lineage, maturity gating | `quality_gates.py`, `manifest_writer.py`, `lineage.py`, `maturity_check.py` |

This is an organizational vocabulary overlay — the binding architecture is the three-zone model.

**Note on Zone A I/O:** `ado_client.py` and `kusto_client.py` reside in Zone A and make HTTP calls for data acquisition. The zone boundary forbids AI and M365 imports — not all external I/O. ADO/Kusto calls are deterministic data acquisition, not probabilistic AI or M365 integration.

### 5.2 Data Flow

```
┌─────────────── Gather Phase ───────────────────┐
│  ADO OData ──┐                                  │
│  ADO REST ───┤                                  │
│  WorkIQ ─────┤──→ Signal Journal (JSONL)        │
│  Kusto ──────┤     programs/<prog>/journal/     │
│  IcM ────────┘                                  │
│                                                 │
│  ADO Revisions ──→ Trajectories (JSONL)         │
│                     programs/<prog>/trajectories/│
└─────────────────────────────────────────────────┘

┌─────────────── Draft Phase ────────────────────┐
│  Knowledge (YAML) ─────┐                        │
│  Edition Config (YAML) ─┤                        │
│  Journal (JSONL) ───────┤──→ Pipeline ──→ Output │
│  Trajectories (JSONL) ──┤    (Zone A)    (HTML/  │
│  Rolling Summaries (MD) ┤                MD/EML) │
│  Overrides (YAML) ──────┤                        │
│  Narratives (MD) ───────┘                        │
│                                                 │
│  AI Synthesis (Zone B) ←→ Pipeline (optional)   │
└─────────────────────────────────────────────────┘

┌─────────────── Confirm Phase ──────────────────┐
│  Output artifacts ──→ Quality Gates ──→ Archive │
│                       (Zone A)         programs/ │
│                                        <prog>/  │
│                                        archive/ │
└─────────────────────────────────────────────────┘
```

### 5.3 Issue Lifecycle

The editorial workflow follows an eight-stage state machine per issue:

```
1. GATHER    → vertex gather --program <prog> [--cadence daily|weekly] [--workiq] [--kusto] [--icm] [--analytics] [--sprints] [--pipelines] [--extract-evidence]
                 Fetches evidence, appends signals + trajectories. `--extract-evidence` runs ME-02 extraction stage.

1b. ENRICH   → vertex enrich --edition <edition> [--since <YYYY-MM-DD>] [--dry-run]  (optional; recommended when gather's --extract-evidence is insufficient)
                 Queries WorkIQ per workstream lane, extracts WorkstreamEvidence via AI, persists to evidence_store.jsonl.

2. TRIAGE    → vertex triage --edition <edition>
                 Prioritized checklist: blockers, missing overrides,
                 missing narratives, stale claims, coverage gaps.

3. PROPOSE   → vertex propose --edition <edition> [--no-ai|--ai]
                 Seeds the next issue, assembles evidence briefs,
                 and writes `proposals.jsonl` for pending section revisions.

4. REVIEW-PROPOSALS → vertex review-proposals --edition <edition> [--section <id>] [--resolved-only]
                 Read-only proposal review pane for pending current vs proposed text,
                 or resolved-only proposal history once no pending proposals remain.

5. APPLY-PROPOSALS → vertex apply-proposals --edition <edition>
                 Records accept/reject decisions, supports `--interactive`,
                 `--accept-modified`, `--accept-all`, and `--undo`, and updates
                 narratives atomically.

6. DRAFT     → vertex report --edition <edition> --dry-run
                 Renders HTML/EML/Markdown draft. Opens in browser.
                 Author edits narratives (vertex edit), sets overrides
                 (vertex override), reviews sections (review-sections).

7. REVIEW    → vertex review-full --edition <edition>
                 Leadership review pane with evidence, anticipated
                 questions, vitality bars, drift patterns.

8. CONFIRM   → vertex confirm-ready --edition <edition>, then vertex confirm-preview; real confirm requires the approved version and recorded chat choice
                 Quality gates validated. Snapshot archived.
                 Claims extracted. Edit patterns and accepted proposals archived.
```

### 5.3a SharePoint editorial-newsletter lifecycle

A program may opt into a separate `vertex magazine` capability when it needs an editorial SharePoint page rather than a status-edition EML. Adoption is configuration-driven under `programs/<program>/magazine/`; it never changes `editions/`, `narratives/`, `overrides/`, status snapshots or the status archive.

The built and mock-tested execution lane is split by authority: the agent performs bounded SharePoint reads and records the resulting summaries; the Owner creates the issue page, reviews decisions, runs the issued write script, publishes and sends. Vertex never executes a provider script, publishes the page, sends mail or performs another external write. The authoring loop is lint and preview first, then current owner packets, recorded replies, Owner confirmation at save approval, a pinned page, a matching draft receipt, one release approval path, a fresh pre-publish check, publication and send recording. One lifecycle function derives the next action from the complete journal; product surfaces do not maintain a second state machine. Ved stopped the live trial before any save and rejected the operator experience (PowerShell approvals, typed prompts and script pasting); a new specification replaces that experience. No live SharePoint save, publish or send through this lane has been qualified.

For `publication: manual`, a pin must positively identify the pinned version as published before metrics can be recorded; a minor draft on the same published major is allowed, but an absent or mismatched published version requires a fresh pin. Manual publication offers metrics only and never save or release approval, a release, or send.

The page must already use `Article` layout before a save; otherwise the script refuses before checkout or any write and never sets the layout. Copy a previous `Article` page when creating a new one. `Article` is verified after save, at check, at publish and at send. The save sends exactly `Title`, `CanvasContent1` and `LayoutWebpartsContent: "[]"`; banner and topic page fields must be empty and the description is SharePoint-generated. Issue send uses the published Article page and SharePoint's **Share > Send as email**. The send card names the published URL; the Owner confirms To and Cc, sends manually, then types `sent` or `failed`. The latest publish observation for the pin epoch, ordered by observation time, must match and be 0 to 120 minutes old at send; a missing layout refuses send. If `sent` is recorded after the window or the release was withdrawn while waiting, ask for the actual send time: it must be from attempt start through now, within 120 minutes of publish, and strictly before any recorded withdrawal. A withdrawn release cannot start a new attempt; `failed` still closes the identified pending attempt without publish evidence. Issue sends create no `.eml`; a correction is a new approval, publish and send, and any notice is written by hand. Old draft-based records remain loadable. The publish and send cards repeat: do not save the page in the SharePoint editor.

`magazine render --check` evaluates without writing and exits 1 for failed gates; MG-2 remains pending and non-failing in preview. The ordinary preview command still writes its review artifact and exits 0.

Owner packets are generated as per-item `.eml` drafts for the operator to send. Every reply is recorded with the exact current code, verdict, sender, received time and a required excerpt. `approve --stage save` presents every current reply to the Owner, who confirms or rejects each row before a matching `yes` approval is written to `approvals.jsonl`. Unverified, ambiguous or forwarded text is not approval, and no email, Teams, intake, page or script output becomes authority or executable instruction. Intake is part of this lane; an intake-backed issue blocks on an absent, incomplete or stale intake read.

Every placed item needs a current `yes` reply and the corresponding Owner approval for its item revision and digest. These deterministic checks and records are implemented and integration-tested, but do not claim that the live SharePoint site, mailbox or audience is qualified. D4-D6 and the corresponding Q evidence remain `TODO-VERIFY`. The packet digest binds the resolved owner, reader-visible text, links, labels, placement, source references and locators. A changed source, owner, placement or resolved name requires a new packet and reply. Corrections create a new release; earlier releases remain immutable unless withdrawn under the privacy lifecycle.

---

## §6 Directory Structure

```
vertex/
├── knowledge/                      # Shared entity graph (YAML)
│   ├── people_directory.yaml       # Factual: alias, email, title, team, org_chain
│   ├── people_profiles.yaml        # Subjective: comm_style, cares_about (.gitignore'd)
│   ├── people_profiles.example.yaml # Template for people_profiles.yaml
│   ├── teams.yaml                  # Teams → area paths, eng chains
│   ├── products.yaml               # Product taxonomy
│   └── golden_queries.yaml         # KQL query registry
│
├── programs/                       # Per-program data
│   ├── acme/
│   │   ├── program.yaml            # Mission, phases, milestones, leadership readers
│   │   ├── workstreams.yaml        # Workstream definitions + owners
│   │   ├── scorecards.yaml         # Scorecard dimensions → workstream mapping
│   │   ├── kpis.yaml               # Per-workstream KPI query registry
│   │   ├── editorial_rules.yaml    # Banned phrases, verbosity limits
│   │   ├── review.yaml             # Reviewer assignment config
│   │   ├── slice_contracts.yaml    # Per-dimension data source contracts
│   │   ├── template_contract.yaml  # Section ordering rules
│   │   ├── chapter_contract.yaml   # Chapter grouping definitions
│   │   ├── ado_comment_template.md # Customizable ADO comment template
│   │   ├── ado_field_map.yaml      # ADO field mapping (opt-in)
│   │   ├── journal/                # Append-only JSONL signal journal
│   │   │   ├── 2026-W19.jsonl      # Weekly partition (immutable after week)
│   │   │   ├── reviews.jsonl       # Review decisions sidecar
│   │   │   ├── claims.jsonl        # Claim/commitment ledger
│   │   │   ├── edit_patterns.jsonl # Legacy forensic input; not written by confirm
│   │   │   ├── kb_edits.jsonl      # KB edit audit trail
│   │   │   └── signal_threads.jsonl # Signal correlation links
│   │   ├── trajectories/           # Per-item ADO field history (JSONL)
│   │   │   ├── 91000001.jsonl
│   │   │   └── 91000002.jsonl
│   │   ├── overrides/              # Per-issue risk overrides (YAML)
│   │   │   └── issue_077.yaml
│   │   ├── narratives/             # Per-issue narrative files (Markdown)
│   │   │   └── issue_077/
│   │   │       ├── .seeding_manifest.json  # Source hashes from trusted-baseline seeding
│   │   │       ├── exec_summary.md
│   │   │       ├── proposals.jsonl         # Pending section revision proposals
│   │   │       └── ws_acme.md
│   │   ├── summaries/              # AI-generated rolling summaries (Markdown)
│   │   ├── magazine/               # Editorial newsletter items, editions, events, renders and releases
│   │   │   ├── items/
│   │   │   ├── editions/<edition>/issues/issue_NNN/
│   │   │   └── archive/<edition>/issue_NNN/arev_N/
│   │   ├── knowledge/              # Program-local knowledge (fallback)
│   │   ├── trusted_baseline.yaml   # Weekly continuation baseline, bridge graduation state
│   │   ├── capability_status.yaml  # Kusto/M365/Graph capability activation state for maturity gating
│   │   └── archive/                # Per-edition confirmed artifacts
│   │       └── acme_weekly/
│   │           ├── index.json
│   │           ├── scorecards.json
│   │           ├── vitality.json
│   │           ├── snapshots/
│   │           ├── html/
│   │           ├── md/
│   │           ├── manifests/
│   │           ├── narratives/     # Archived per-issue narrative directories
│   │           └── eml/
│   └── platform/                   # Second program (same structure)
│
├── editions/                       # Thin output declarations (YAML)
│   ├── acme_weekly.yaml             # program: acme, altitude: helicopter, type: detailed
│   ├── acme_nudge.yaml              # program: acme, weekly hygiene email surface (send_day + deadline_offset configurable)
│   ├── acme_daily.yaml              # program: acme, altitude: street, type: condensed
│   ├── acme_lt_deck.yaml            # program: acme, altitude: satellite, type: deck
│   ├── acme_quarterly.yaml          # program: acme, altitude: satellite, type: lookback
│   └── platform_weekly.yaml          # program: platform, type: narrative
│
├── publications/                   # Rendered deliverables + edition runtime state
│   └── acme_weekly/
│       ├── issue_078.html
│       ├── issue_078.eml
│       ├── issue_078.md
│       ├── issue_078.manifest.json
│       ├── issue_078.snapshot.json
│       ├── issue_078.continuation_contract.json  # Continuation inheritance record
│       ├── review_status.yaml
│       └── review/
│
├── reports/schemas/                # JSON Schema files
│   ├── report_config.schema.json
│   ├── signal.schema.json
│   ├── quality_matrix.schema.json
│   └── remediation.schema.json
│
├── src/                            # Source code
│   ├── core/                       # Zone A — 569 modules
│   ├── ai/                         # Zone B — 65 modules + prompt assets
│   ├── m365/                       # Zone C — 52 modules
│   └── commands/                   # Orchestrator — 286 command modules
│
├── templates/                      # Jinja2 templates
│   ├── base.email.j2               # Outlook-compatible HTML shell
│   ├── base.deck.j2                # Markdown deck shell
│   ├── base.reviewer.j2            # Reviewer dashboard HTML
│   ├── base.teams.j2               # Teams message format
│   ├── archetypes/                 # 6 archetype templates
│   │   ├── detailed.j2             # Weekly newsletter
│   │   ├── continuity.j2           # Band scorecard layout
│   │   ├── condensed.j2            # Daily digest
│   │   ├── narrative.j2            # Narrative-driven
│   │   ├── deck.j2                 # LT deck Markdown
│   │   └── lookback.j2             # Quarterly retrospective
│   └── partials/                   # 25 reusable partial templates
│
├── tests/                          # Test suite (count derived by derive_spec_counts.py)
├── scripts/                        # Utility scripts
├── specs/                          # Specifications
├── cli.py                          # CLI entry point (Typer)
└── pyproject.toml                  # Package metadata
```

### Program Directory Taxonomy

Each `programs/<id>/` root communicates its own structure at a glance via an **authored-vs-machine** tiered layout. The single source of truth is `src/core/program_paths.py` (`ROOT_ENTRIES` + `RUNTIME_ARTIFACTS`); `vertex doctor --storage` (DC-01/DC-02/DC-03) enforces it. Full per-file delete-safety, retention, and operator-editability live in [vertex-tech-spec.md §10.2.3](vertex-tech-spec.md#1023-program-directory-taxonomy); the design rationale is in `specs/declutter.md`.

| Tier | What lives here | Operator-editable? |
|------|-----------------|--------------------|
| **T-1** Authored config | `program.yaml`, `workstreams.yaml`, `scorecards.yaml`, `editorial_rules.yaml`, `review.yaml`, contract files, `editions/`, `knowledge/` | Yes — operator owns it |
| **T-2** Mutable state | `decisions.yaml`, `milestones.yaml`, `trusted_baseline.yaml`, `readiness.yaml`, `risk_register.yaml`, … | Sometimes — operator + platform |
| **T-3** Platform runtime | `runtime/` subdir: `gather_state.json`, `run_telemetry.jsonl`, `channel_registry.sqlite3`, `vertex_analytics.sqlite3`, `m365_registry.yaml`, `readiness_snapshot.yaml`, `dedup_drop_log.jsonl` | No — machine-owned, regenerated by its command |
| **T-4** Append-only logs | `platform_proof_log.yaml` (root), `chronicle.jsonl`, `journal/`, `ledger/`, `trajectories/`, `changelog/` | No — grow-only evidence/audit |
| **T-5** Outputs | `publications/`, `archive/` | No — rendered / confirmed-issue ledger |
| **T-6** Operational | `narratives/`, `summaries/`, `nudge/`, `overrides/`, `checkpoints/`, `metrics/`, `backfill/`, `gold_corpus/` | No (machine); `overrides/` is operator-controlled |
| **T-7** Feedback | `_feedback/` — learned-but-governed policy | No — governed learned state |
| **T-8** Docs/research | `docs/` (one-time human documents), `_spike/` (research scratch) | Yes |

The key safety property: an operator can only break what they own. `runtime/` is platform-only (misfiling a machine file or hand-editing `gather_state.json` is detectable, not just discouraged), and `docs/` is human-only (a platform artifact dropped there is flagged by DC-03). This is the substrate that makes "the operator can only break what they own" a platform-checked invariant — a precondition for the trust/autonomy progression (completion gate V-8).

---

## §7 Data Models

This section names the product-facing entities and responsibilities. Exact typed field definitions, enum spellings, and storage contracts live in [vertex-tech-spec.md](vertex-tech-spec.md).

All value objects use `@dataclass(frozen=True, slots=True)`. Times are UTC `datetime`. IDs are `int` for ADO work items. Enums are `str` enums for JSON portability. No `datetime.utcnow()` — use `datetime.now(timezone.utc)`.

### 7.1 Core Domain Models (`src/core/models.py`)

**Enums:**

| Enum | Values | Usage |
|------|--------|-------|
| `RiskLevel` | BLOCKED, HIGH, MEDIUM, LOW, DONE, UNKNOWN | Scorecard dimensions, overrides, quality gates |
| `DeltaKind` | NEW, CLOSED, RISK_UP, RISK_DOWN, ETA_CHANGED, OWNER_CHANGED, UNCHANGED | Change tracking between snapshots |
| `Confidence` | HIGH, MEDIUM, LOW, NONE | Evidence packets, signals, forecasts |
| `EditionType` | DETAILED, FOCUSED, CONDENSED, NARRATIVE, DECK, LOOKBACK | Edition rendering archetype selection |
| `ReviewState` | PENDING, SENT, APPROVED, SKIPPED_NO_DELTA, CHANGES_REQUESTED, REJECTED | Per-section review status |
| `AttributionTier` | TIER1, TIER2, TIER3 | Citation level (inline, section, reviewer) |

**Key types:**

| Type | Purpose | Key Fields |
|------|---------|------------|
| `WorkItem` | ADO work item with revisions and comments | `id`, `title`, `state`, `assigned_to`, `area_path`, `target_date`, `revisions`, `comments`, `fetched_at` |
| `EvidencePacket` | Per-item justification bundle | `work_item_id`, `revisions`, `comments`, `enrichments`, `confidence`, `tier`, `summary_for_reviewer` |
| `ItemDelta` | Single item change record | `work_item_id`, `kind`, `field_changes`, `old_risk`, `new_risk`, `old_eta`, `new_eta`, `evidence` |
| `DeltaSet` | Aggregated deltas for an issue | `issue_number`, `previous_issue_number`, `new_items`, `closed_items`, `risk_changes`, `eta_changes`, `owner_changes`, `unchanged_count` |
| `DimensionRisk` | Scorecard dimension with derived risk | `name`, `risk`, `summary`, `evidence`, `derived_risk`, `override_risk`, `vector_label`, `risk_sparkline`, `trend_label` |
| `Snapshot` | Confirmed point-in-time state | `issue_number`, `generated_at`, `ado_data_as_of`, `edition_type`, `items`, `scorecards` |
| `RunManifest` | Full run audit record | `manifest_id`, `issue_number`, `edition`, `config_hash`, `snapshot_hash`, `html_hash`, `md_hash`, `ado_calls`, `ai_calls`, `ai_cost_usd`, `qg_results` |
| `FreshnessReport` | Per-DRI freshness findings | `issue_number`, `items`, `blocks`, `warns`, `infos` |
| `ReportData` | Full report rendering payload | `issue_number`, `edition`, `generated_at`, `items`, `deltas`, `scorecard`, `exec_summary_text`, `workstream_blurbs`, `freshness`, `review_status`, `manifest_id` |

### 7.2 V2 Models (`src/core/models_v2.py`)

**Knowledge models:**

| Type | Purpose |
|------|---------|
| `PersonDirectory` | Factual person data: alias, email, title, tier, org_chain, team_ids |
| `PersonProfile` | Subjective data: comm_style, cares_about, pet_peeves (`.gitignore`'d) |
| `Team` | Engineering team with area path mappings |
| `Product` | Product taxonomy entry |

**Program models:**

| Type | Purpose |
|------|---------|
| `Program` | Program identity: mission, pillars, dependencies, writing style, leadership readers, runtime defaults (ADO, AI, Kusto, M365) |
| `Workstream` | Fluid work grouping: area paths, owners, leadership sensitivity, status |
| `Scorecard` | Named scorecard with dimensions. Composite key: `(scorecard_name, dimension_name)` |
| `EditionConfig` | Thin output declaration: program_id, altitude, cadence, type, distribution, overrides |

**Signal models:**

| Type | Purpose |
|------|---------|
| `Signal` | Append-only evidence entry: source, entity_refs, text, confidence, metadata |
| `SignalReviewDecision` | Approved/dismissed/deferred decision in `reviews.jsonl` sidecar |
| `SignalUsageMarker` | Records signal-to-confirmed-issue link |
| `SignalThreadLink` | Manual signal correlation link |
| `TrajectoryPoint` | Per-item ADO field snapshot: date, state, assigned_to, target_date, risk_level |

**Typed signal metadata:** `ADOFieldChangeMetadata`, `KustoMetadata`, `WorkIQMetadata`, `IcMMetadata`.

**Vitality models:**

| Type | Purpose |
|------|---------|
| `VitalityScore` | Per-item: freshness_grade, richness_score, leakage_events, composite_score |
| `VitalityAggregate` | Per-owner or per-workstream aggregate |
| `VitalityArchiveEntry` | Confirmed vitality history for trend computation |

**Claim models:**

| Type | Purpose |
|------|---------|
| `ClaimEntry` | Narrative commitment with due_date, entity_refs, owner |
| `DecisionAsk` | Leadership ask with status and resolution |
| `ClaimStatusUpdate` | Status change record (met, contradicted, stale) |

**ADO write-back models:**

| Type | Purpose |
|------|---------|
| `ADOUpdateProposal` | Batch manifest of proposed ADO updates |
| `ADOUpdateEntry` | Single proposed update: work_item_id, action, proposed_value, revision_id |

### 7.3 View Models (`src/core/view_models.py`)

Render-ready dataclasses consumed by Jinja2 templates. These decouple domain logic from presentation.

| Type | Purpose |
|------|---------|
| `HealthSummary` | Banner: overall risk, high/medium/low counts, trajectory, BLUF |
| `Top3Item` | Author-curated top-3-now strip item |
| `WorkstreamData` | Per-workstream render payload: blurb, items, citations, risk |
| `ScorecardData` | Scorecard render data with dimensions and trend annotations |
| `EditionMeta` | Edition metadata for template variables |
| `AdoVitalitySectionData` | Newsletter vitality section data |

### 7.4 Ledger & Knowledge Plane Models (`src/core/ledger/`, `src/core/projections/`, `src/core/protection/`, `src/core/knowledge/`)

The program event ledger and knowledge plane sit above the Program Fact Store and provide longitudinal reality capture, replayable projections, and scope-tagged knowledge assertions. Exact typed schemas and storage contracts live in [vertex-tech-spec.md](vertex-tech-spec.md) §9.17.

**Ledger core models:**

| Type | Purpose |
|------|---------|
| `EventEnvelope` | Typed ledger event with ULID `event_id`, bi-temporal timestamps, hash-chain fields (`content_hash`, `prev_event_hash`), `ConfidenceTier`, `TemporalConfidence`, `actor`, and a typed `payload` validated against the 52-type registry |
| `CandidateEvent` | Staged discovery candidate with `candidate_id`, source extractor attribution, `triage_state` (`pending`/`accepted`/`rejected`/`skipped`/`edited`), and immutable triage audit entry |
| `EventWriteResult` | Result of `write_event()` or `write_events_atomic()`; carries the persisted `envelope` (with assigned event_id) and rotation metadata |
| `EvidenceVaultEntry` | Content-addressed external-origin evidence excerpt stored under `programs/<id>/ledger/evidence/<hh>/<hash>` plus `.meta.json` sidecar |
| `EventRedactionRecord` | Compliance redaction registry entry in `.redactions.jsonl`; preserves `original_envelope_hash` so the hash chain remains verifiable after a §10.8 physical payload scrub |

**Projection and protection models:**

| Type | Purpose |
|------|---------|
| `ProgramProjection` | Deterministic, replayable SQLite snapshot built from the event log via `project_program_events()`; represents current or as-of program state |
| `ProjectionView` | Named view over a projection: `current_state`, `as_of(t)`, `timeline()`, `diff(t1, t2)` |
| `FieldLockEntry` | Operator-asserted field lock event that pins a field value and diverts contradicting writes to the candidate queue |

**Knowledge plane models:**

| Type | Purpose |
|------|---------|
| `KnowledgeClaim` | A predicate-driven assertion with `claim_id`, `scope`, `predicate` (from closed registry), `subject`, `value`, `valid_from`/`valid_until`, `confidence`, and `source_ref` |
| `ClaimCandidate` | A knowledge claim awaiting triage. The closed class registry covers glossary, entity aliases, stakeholder roles, workstream ownership, program charter, milestone horizons, recurring risk/dependency patterns and document locations. Extracted candidates require an OS-principal-authorized review, optional explicit renewal and terminal resolution verification; people aliases remain in the separate people registry |

---

## §8 Configuration System

This section describes configuration ownership and operator meaning. Exact file schemas, merge rules, and loader behavior live in [vertex-tech-spec.md](vertex-tech-spec.md).

### 8.1 Edition Config

Each edition is a single YAML file in `editions/` with `schema_version: "2.0"`. Typical size: ~15–30 lines.

**Required fields:** `id`, `program_id`, `type`, `altitude`, `cadence`

**Optional fields (inherit from program):** `ado`, `ai`, `kusto`, `m365`, `distribution`, `workstream_filter`, `brand_name`, `scorecard_sort`, `layout_mode`, `cadence_note`

**Edition types and archetype mapping:**

| `type` | `altitude` | Archetype Template | Description |
|--------|-----------|-------------------|-------------|
| `detailed` | `helicopter` | `detailed.j2` or `continuity.j2` | Full weekly newsletter |
| `condensed` | `street` | `condensed.j2` | Daily digest |
| `deck` | `satellite` | `deck.j2` | LT deck Markdown |
| `lookback` | `satellite` | `lookback.j2` | Quarterly retrospective |
| `narrative` | `helicopter` | `narrative.j2` | Narrative-driven (Platform) |
| `focused` | `helicopter` | `detailed.j2` or `continuity.j2` via a focused `template_contract` family | Condensed weekly variant using the same base templates as `detailed` with different ordering and visibility rules |

**Layout modes:** `continuity` (band scorecards with chapters) or `dashboard` (standard section dispatch).

**Config merge:** Edition fields override program defaults field-by-field via `dataclasses.replace()`. Absent edition fields inherit from program.

### 8.2 Program Config

Each program has `programs/<prog>/program.yaml` containing:

- `id`, `name`, `objective`, `mission`, `current_phase`
- `maturity_level` — feature-gating level for governance and automation surfaces
- `communication_plan` — authored cadence plan across editions, including primary operating surface
- `charter` — scope, success criteria, constraints, and stakeholder register
- `raci` — responsibility model used by review, escalation, and owner-facing surfaces
- `storage_backend` — `file` or `sqlite` backing store selection for signal and trajectory persistence
- `pillars` — strategic pillars
- `glossary` — domain-specific terms
- `people` — people references with roles and workstreams
- `leadership_readers` — readers with `cares_about`, `prefers`, `pet_peeves`
- `writing_style` — voice, structure, risk_framing patterns
- `tone_calibration` — overall tone + per-theme overrides
- `ado` — program-level ADO defaults (org, project, area_paths, work_item_types, optional `proposal_ttl_hours`)
- `ai` — program-level AI defaults (enabled, budget, deployments, local semantic index enablement, claim-extractor mode)
- `kusto` — program-level Kusto defaults
- `m365` — program-level M365/WorkIQ defaults, including optional direct IcM incidents URL when app-only IcM access is configured
- `vitality` — culture rollout config with per-surface feature flags
- `catchup` — session-start catchup controls including interval and WorkIQ time budgets
- `salience` — author-attention model controls and decay settings
- `readiness` — readiness-gate enablement and snapshot freshness thresholds
- `scorecard` — scorecard behavior toggles including dependency-risk uplift
- `audit` — autonomy-audit retention and archive warning thresholds
- `gather` - gather execution backend selection, plus an optional `gather-run.v1` manifest activation mode (`off`/`shadow`/`enforce`, complete as of 2026-07-22) that gates committed-run visibility for run-aware readers; gather leases and unfinished markers apply in every mode - see Tech Spec §11.3 for the full binding contract

Program-owned runtime metadata also includes:

- `trusted_baseline.yaml` — weekly continuation baseline state, trusted issue history, and bridge graduation marker
- `capability_status.yaml` — machine-readable completion or deferral state for later-wave external dependencies such as M365 activation and Graph app-only auth

### 8.3 Workstream Config

`programs/<prog>/workstreams.yaml` defines fluid workstream groupings:

- `id`, `name`, `aliases`, `description`, `why_it_matters`
- `area_paths` — ADO area path patterns for scoping
- `team_ids` — references to `knowledge/teams.yaml`
- `pm_owner`, `eng_owner`, `alternate` — owner aliases
- `style_note` — how to write about this workstream
- `leadership_sensitivity` — high/medium/low
- `status` — active/dormant/closed
- `ado_saved_query_ids` — saved query GUIDs

### 8.4 Scorecard Config

`programs/<prog>/scorecards.yaml` defines named scorecards with dimensions:

- Each dimension maps to a workstream via `workstream_id`
- Optional `ado_filter` for area-path overrides
- Composite key is `(scorecard_name, dimension_name)` — dimension names can repeat across scorecards

### 8.5 Knowledge Store

Shared knowledge at `knowledge/` (top-level) with program-local fallback at `programs/<prog>/knowledge/`:

| File | Content | Git-tracked | Required |
|------|---------|------------|----------|
| `people_directory.yaml` | Alias, email, title, tier, org_chain, team_ids | Yes | Yes |
| `people_profiles.yaml` | comm_style, cares_about, pet_peeves | No (`.gitignore`'d) | No — optional |
| `teams.yaml` | Team definitions with area paths | Yes | Yes |
| `products.yaml` | Product taxonomy | Yes | Yes |
| `golden_queries.yaml` | KQL query registry (validated flag per query) | Yes | Yes |

**Resolution order:** `knowledge/` (shared) → `programs/<prog>/knowledge/` (fallback).

**Referential integrity rules** (enforced by `vertex doctor --kb`):

1. Every `team_ids` ref in `people_directory.yaml` must exist in `teams.yaml`
2. Every `alias` in `people_profiles.yaml` must exist in `people_directory.yaml`
3. Every `pm_owner`/`eng_owner` in `workstreams.yaml` must exist in `people_directory.yaml`
4. Every `workstream_id` in `scorecards.yaml` must exist in `workstreams.yaml`

**People/Team/Program-Affiliation Registry (governed evolution of the shape above, fully closed as of 2026-07-27):** the alias-keyed shape above has been superseded by a governed, `EntityRegistry`-integrated People/Team/Program-Affiliation Registry — stable canonical entity IDs (not alias), typed temporal team membership, field/relation-level provenance and freshness, a pluggable identity-provider port, and safe transactional shared writes. The registry extends rather than replaces this section's mechanisms; alias-keyed reads continue to work unchanged throughout the migration window (schema 2.x); the schema-3.0 hard-removal horizon is defined and measured, not open-ended — zero live legacy-alias reads across 8 consecutive weeks of real usage (instrumentation live since 2026-07-22, so the earliest possible date the horizon can report `met` is 2026-09-16). Every phase is complete: durable shared-store foundation, identity/migration, query/doctor (including scale-envelope and scoped/lazy-loading work that cut full-doctor time at a hypothetical 10,000-person/100-program fleet-scale fixture by ~84%, still short of the 10s budget at that scale — see the private ADR-0021 work ledger (BL-E2) and its derived progress report; the currently-supported, currently-met profile is 1,000 people/100 teams/20 programs, a synthetic qualification profile, not a deployment measurement), provider refresh, audience/delegation, and material ledger projection — `team.membership.changed`, `ownership.changed`, and `identity.lifecycle_changed` all register and emit for affected active programs via a steward-authorized `vertex kb people lifecycle-set` transition path. A full `DIR-*` doctor-check contract (schema/integrity, freshness, lifecycle, shadow-file hygiene, provider health, audience scope, cache, manifest-integrity) covers the shared registry end to end. The graded PII policy (365-day retention; `sensitive_only`-required/`all`-recommended encryption; an always-required reveal-authorization allowlist, workspace-global) was decided and shipped 2026-07-24. Operational pilot evidence, acceptance decisions and registry identifiers are private; the public [pilot procedure](../governance/runbooks/ppl-w64-onboarding-pilot-runbook.md) does not certify a deployment's acceptance gates. Beyond the original spec's own scope, a demand-driven freshness/enrichment cadence now runs on top of the registry: fields that are stale or were never verified become WorkIQ-question candidates for real stakeholders only, review is always human-in-the-loop (a WorkIQ answer is never auto-applied), and the cadence itself is tied to Vertex's own operational rhythm (every Nth completed report/nudge run) rather than an OS-level scheduler. The original spec is archived to `.archive/specs/people.md`; see that document for the full binding contract and work-item ledger, and the private ADR-0021 work ledger §9 for the closure evidence.

### 8.6 Editorial Rules

`programs/<prog>/editorial_rules.yaml` defines:

- `banned_phrases` — phrases forbidden in all rendered content (e.g., "due to", "caused by", "delve")
- `banned_openings` — forbidden sentence starters (e.g., "This week", "As mentioned")
- `verbosity` — word/sentence limits: blurb max words, exec summary max bullets, scorecard summary max sentences
- `stale_warn_days` / `stale_block_days` — freshness thresholds

### 8.7 Contract Files

Three contract files define structural rules:

| File | Purpose |
|------|---------|
| `template_contract.yaml` | Section ordering (mandatory/optional), per-layout-family rules |
| `slice_contracts.yaml` | Per-dimension data source contracts, freshness SLAs, degradation handling |
| `chapter_contract.yaml` | Chapter grouping definitions for continuity layout |

---

## §9 Functional Requirements

### 9.1 Evidence Gathering (`vertex gather`)

**Purpose:** Fetch evidence from external sources and append to the program's signal journal and trajectory store.

**Sources and auto-approval:**

| Source | `--flag` | Signal `src` | Auto-approved? |
|--------|---------|-------------|----------------|
| ADO OData (live items) | always | `ado/odata` | Yes |
| ADO Revisions (field changes) | always | `ado/revision` | Yes |
| WorkIQ Email | `--workiq` | `workiq/email` | No — requires review |
| WorkIQ Teams | `--workiq` | `workiq/teams` | No |
| Kusto (validated query) | `--kusto` | `kusto` | Yes |
| Kusto (unvalidated) | `--kusto` | `kusto` | No |
| IcM Incident | `--icm` | `icm` | Yes |
| Vertex Freshness | always | `vertex/freshness` | Yes |

**Key behaviors:**
- Deduplication uses source-specific fingerprinting (§7.2 signal dedup)
- Trajectories are appended only when key fields change (state, assigned_to, target_date, risk_level, area_path)
- Echo-chamber guard: gather skips revisions authored by Vertex itself or matching the Vertex comment header (`📊 Vertex`)
- Freshness findings are written as `vertex/freshness` signals for temporal tracking
- IcM signals resolve `owning_team` to workstream via `teams.yaml`
- WorkIQ signals require explicit human review before reaching published output
- All signal `text` is PII-scrubbed at gather time (max 500 chars)
- One failed Kusto, ADO search or ADO pull request query never removes other queries' results.
- An incomplete ADO item read never clears stored contradictions. If the run continues, it reports that they were not refreshed. Analytics rebuild preserves them.
- Optional WorkIQ, Kusto, and IcM integrations degrade without blocking the core ADO gather; remediation hints are persisted with the gather result and surfaced through `vertex doctor`, `vertex triage`, `vertex status`, and `vertex fleet`.
- The shared Kusto client refuses SDK-reported partial completion before returning evidence. Optional authored `result_limits` enforces exact projected column order, combined row count and decoded-byte limits without inventing legacy budgets; `kusto_no_safety` cannot disable declared limits. Existing scalar-required declarations survive query/report loading. Refusals use hydration failure/report degradation, not a successful subset or metric verdict; full typed semantics, freshness and provider cancellation remain separate obligations.
- Injected Kusto executors do not bypass authored row admission at hydration, direct/KPI signal/history, report primary/fallback or live chart-gather boundaries. Refused rows cannot become successful observations, refresh successful history/time or reach chart sanitization/cache writes. Previous valid history/cache bytes survive refusal and independent valid queries continue. Empty consumer-only lists and previously cached artifacts do not establish original SDK schema/completeness or current contract lineage.
- Chart gather loads cache from the selected workspace only. Legacy undeclared zero-ok entries require exact program/query identity and nonnegative age below the query TTL; retention grace does not extend freshness. Declared limits or scalar-required cardinality require live admission until cache lineage exists. A refused cache write is an explicit integration failure, never a successful written-row claim; previous valid bytes and independent queries remain.
- Chart-cache reuse also requires the current query-definition hash, binding source/KQL, render mode/renderer/configuration and authored admission. Gather and report writeback share this identity; missing/null legacy hashes remain readable but require live refresh, and malformed hashes are refused explicitly. Definition equality is not proof of original-result completeness or permission.
- Gather commit, completeness and publication paths retain bounded evidence for exact source target, permission, checkpoint, page/quarantine and snapshot binding. Missing or degraded evidence is unknown/partial, never an inferred FULL population.
- ADO detail checkpoints are per provider/item/subresource and persist canonical evidence atomically with verification. A crash after gather promotion is recoverable from replayable intent, and bounded anti-entropy refresh prevents stale checkpoints from suppressing independently changed history.
- Kusto typed results preserve scalar/table/time-series semantics and compact value/trend/SLO evidence. Cooperative cancellation is bounded; an uncooperative timeout stops later sequential work rather than silently overlapping provider calls. Parallel queued queries retain their own deadlines.

**UIL Channel Abstraction (Phases 0–5 complete):**

Vertex has migrated all signal-producing integrations to the Unified Integration Layer (UIL) — a Zone A channel abstraction with a common `DiscoveryProvider` / `HydrationProvider` / `SignalExtractor` protocol. Each UIL channel stores its registry in `programs/<prog>/channel_registry.sqlite3` (managed by `ChannelRegistryStore`). The ADO UIL gather path is now default-on; Kusto, Teams, and IcM remain env-gated via `VERTEX_UIL_KUSTO=1`, `VERTEX_UIL_TEAMS=1`, and `VERTEX_UIL_ICM=1`.

**Phase 4a parity gate PASSED (2026-05-27):** Two ADO UIL gather cycles completed; UIL=36 items, old-path OData=0 items, miss-set=0. ADO UIL is now the default path. **Phase 5 (ADO old-path removal) complete:** `_build_odata_filter`, `_load_program_items_from_ado`, `_load_freshness_program_items`, and `_load_live_program_items` have been removed from `gather.py`. Note: identically-named functions in `freshness.py` and `reconcile.py` are different functions serving those commands and are not affected. The full UIL migration design is archived at `.archive/specs/unify.md`.

Implemented UIL providers (Zone A, `src/core/`):

| Channel | Discovery | Hydration | Extraction |
|---------|-----------|-----------|------------|
| ADO | `ADODiscoveryProvider` | `ADOHydrationProvider` | `ADOSignalExtractor` |
| Kusto | `KustoDiscoveryProvider` | `KustoHydrationProvider` | `KustoSignalExtractor` |
| Teams | `TeamsDiscoveryProvider` | `TeamsHydrationProvider` | `TeamsSignalExtractor` |
| IcM | `IcMDiscoveryProvider` | `IcMHydrationProvider` | `IcMSignalExtractor` |

The `PROVIDER_REGISTRY` in `channel_wiring.py` maps channel names to their provider trio. `vertex integration discover` runs discovery for all configured channels and writes UIL health metadata to `gather_state.json`. `vertex integration show` displays per-channel registry status without instantiating providers.

### 9.1b Evidence Extraction (`vertex enrich` / `--extract-evidence`)

**Purpose:** Convert approved WorkIQ signals (meeting transcripts, Teams discussions) into structured `WorkstreamEvidence` records — the structured, lane-aligned evidence layer that feeds doctor checks, ETA credibility, and AI grounding.

**Two entry points:**

| Entry Point | When to Use |
|-------------|-------------|
| `vertex gather --program <prog> --extract-evidence` | Inline extraction immediately after gather; evidence is always current-run signals |
| `vertex enrich --edition <edition> [--since <date>]` | Standalone enrichment; re-enriches over a configurable window (default 7 days); idempotent |

**Key behaviors:**
- Filters transcript signals from the journal (`source="transcript"`, min 200 chars); groups by lane via `workstream_registry.yaml`
- Invokes `ContentExtractionAgent` (Zone B) per lane; parses `WorkstreamEvidence` (risk_level, blocking_items, etas, owners, confidence) from AI response
- Persists to `programs/<prog>/journal/evidence_store.jsonl` (last-write-wins per lane); records `EvidenceQualityRecord` to `evidence_quality.jsonl`
- Human corrections via `append_evidence_correction()` feed the edit-learner loop (`journal/evidence_corrections.jsonl`)
- Zone boundary maintained: `AgencyBridge` (Zone C) injected as a callable; extraction runs from the unrestricted `src/commands/gather_pipeline/` zone

**Doctor integration:**
- `check_eta_slippage` and `check_false_done_lanes` accept `evidence_override` to substitute loaded evidence over placeholder confidence=0.0 objects
- `check_evidence_quality_drift` detects per-lane confidence drop or all-zero confidence
- `run_context_doctor()` automatically loads the evidence store and passes it to evidence-aware checks

### 9.2 Signal Review (`vertex signals`)

- `vertex signals --program <prog>` — lists signals without review decisions, preserving review state and signal confidence in human, JSON, and CSV output
- `vertex signals review` - interactive loop: approve / dismiss / defer / skip / quit, preserving signal confidence in the human review prompt; `vertex signals groups` lists pending group identities, and `vertex signals decide` / `vertex signals reopen` apply and undo file-backed group decisions.
- `vertex signals add "<text>"` — manually add a signal (auto-approved)
- `vertex signals link --signal <id1> --signal <id2>` — create signal thread for correlated signals

**Review sidecar:** `reviews.jsonl` is append-only. Latest reviewed time wins for the same `signal_id` and `record_type`; equal times retain file order. Group decisions expand to individual records and are ordinary evidence, but excluded from learners. Signals without any review decision appear in the reviewer pane but not in published output.

**FR-SG-38 auto-approval:** When ≥10 signals from a single source have been reviewed and the approval rate is ≥80%, all remaining PENDING signals from that source are promoted to AUTO_APPROVED (floor guard: rate must also be >20%). Group decisions, including undo, are excluded from both numerator and denominator. The rule never applies to a signal marked `label_unverified`: it stays pending and is not evidence until a person approves it, whatever a rule or policy recorded. Applied in `persistence_stage.py` during `vertex gather`. Parameters: `min_sample=10`, `ceiling_rate=0.8`, `floor_rate=0.2`. Once the auto-approval threshold is reached, `vertex signals review` is no longer required for that source in subsequent gathers.

### 9.2a Signal Sourcing & Synthesis Fidelity

**Purpose:** Vertex's quality ceiling is set by signal quality, not prose. This capability raises sourcing and synthesis fidelity along four layers — source identity & health → atomic extraction & classification → a durable program fact layer → cross-workstream synthesis — so that *every* function (newsletter, nudge, risk registry, action tracking, review, report) draws from one fact graph rather than re-deriving state.

**Governing principle — fail loud, never silent.** A required input that is missing, stale, auth-failed, or zero-yield is made visible, attributed, and blocking (or explicitly waived with owner/date/reason) rather than silently absorbed and shifted back onto the PM.

- **Source health (FR-SG-05/06).** Each scorecard dimension declares a `SourceContract` (required/optional source roles, min freshness, min yield) in `slice_contracts.yaml`. `doctor --channels` reports `SourceHealth` per role; unhealthy required roles enforce the bounded source-health gate (QG-SG-01), while unhealthy optional roles remain warning-only. Transient failures are waivable via `source_waivers.yaml`; structural `unbound` misconfiguration is not. Narrative/onboarding programs (no slice contracts) are evaluated against available channels and never hard-blocked.
- **Atomic, classified extraction (FR-SG-08/09/10).** Collaboration content (WorkIQ/Teams/transcript/email) decomposes into individual signals, each carrying non-empty work-item `refs` and a resolved workstream; every stored signal carries a `SignalClass`. Classification weights synthesis, routes decisions, and de-prioritizes status-only noise.
- **Program Fact Store (FR-SG-54..73).** A program-scoped, bitemporal, append-only system-of-record (`program_fact_store.py`) holds typed facts (Claim, Decision, Action, Risk, MetricObservation, ExternalDependency, ProgramEvent, Milestone, ReviewFinding). A write precedence hierarchy — `Active PM Judgment > Confirmed Governance Decision > Verified System Signal > Raw Telemetry` — means a lower-precedence write contradicting a higher-precedence accepted fact is queued as a **Proposed Revision**, never a silent overwrite. `report` pins a `ProgramFactSnapshot` to the draft; `confirm` raises a **State Drift Warning** (QG-SG-20) if live facts have materially diverged. Issue N+1 *inherits* the last accepted fact instead of carrying forward a `❓ Needs input` override (current-truth inheritance). The full storage + API contract is reconciled in [vertex-tech-spec.md](vertex-tech-spec.md) §9.16. *Migration status: the unified read API and shadow-write foundation are landed, with shadow isolation, lineage reverse lookup, per-family SoR mode resolution, divergence detection, and accepted flip-gate policy implemented. The irreversible flip to system-of-record still requires clean-cycle evidence and rollback posture before any family is treated as primary in production.*
- **Synthesis & judgment (FR-SG-19..25).** Per-workstream evidence packets, strategic risk derivation, ETA credibility scoring with slip-history rendering, auto section-scope suppression, and cross-workstream executive summaries extract value from data already present.
- **Closed loops (FR-SG-37..44).** Nudge outcome tracking, evidence-governed risk auto-upsert, per-function ConversionFidelity, QG-failure root-cause learning, signal-approval auto-enforcement, and earned-autonomy maturity advancement remain individually governed. Under RELO-D19, only typed correction outcomes with explicit provenance and approval may produce offline proposals; promotion requires versioned evaluation, human approval, shadow evidence, expiry, a kill switch, and rollback.

**Operator-gated dependencies:** live M365 identifier population, Kusto auth/RBAC, IcM enablement, cross-team ADO PAT scope, and the Teams bot / Outlook add-in registration are configuration/access tasks owned by the operator, not the platform.

### 9.3 Draft Generation (`vertex report` / `vertex draft`)

**Purpose:** Render a newsletter draft from current data. `report` and `draft` are permanent aliases.

**Pipeline steps:**

1. **Resolve edition** → program → workstreams → knowledge → editorial rules → overrides → narratives
2. **Fetch ADO items** — OData query with resolved area paths and work item types
3. **Load evidence** — journal signals, review decisions, trajectories, rolling summaries
4. **Compute deltas** — `build_deltas(current_items, previous_snapshot)` → `DeltaSet`
5. **Build scorecards** — `build_scorecard(items, dimensions, prev_confirmed)` → `DimensionRisk[]`
6. **Build evidence packets** — per-item revisions, comments, enrichments → `EvidencePacket`
7. **Build freshness report** — stale/overdue/ghost/placeholder items
8. **Trajectory analysis** — `analyze_trajectories()` → `DriftPattern[]`
9. **ETA forecasting** — `forecast_etas(trajectories, drift_patterns)` → confidence-weighted predictions
10. **Dependency cascades** — detect cross-workstream impact from `key_dependencies`
11. **Scorecard trends** — load archive history, compute direction/consecutive-high counts
12. **Coverage gaps** — active items with no signals and no narrative mention
13. **Vitality scoring** — per-item freshness/richness/leakage composite
14. **Altitude guard** — filter signals/patterns by edition altitude
15. **AI synthesis** (optional) — workstream blurbs, exec summary, rolling summary context
16. **Render** — select archetype template, build `RenderContext`, produce HTML/EML/Markdown
17. **Quality gates** — ban-list, verbosity, risk input, manifest integrity
18. **Write output** — `publications/<edition>/issue_NNN.{html,eml,md,manifest.json,snapshot.json}`

**Key flags:** `--dry-run` (no archive writes), `--diff` (compare to prior dry-run), `--ai-review` (AI advisory), `--no-ai` (suppress AI), `--as-of` (override ADO timestamp), `--format` (stdout output format)

For newsletter editions, `--dry-run --projector-preview` emits a separate projector HTML file for presentation review. The project uses the ordinary HTML and EML for Outlook review and the projector file for 1920×1080 review.

### 9.4 Triage (`vertex triage`)

**Purpose:** Prioritized author checklist showing everything that needs attention before an editing session.

**Output sections:**
- **🔴 Blockers:** Quality gate failures (e.g., `❓ Needs Input` = QG-8 hard block)
- **🟡 Needs Attention:** Unreviewed signals, ETA drift items needing narrative decision, missing narratives, stale claims, stale narratives (narrative file predates latest ETA change)
- **📋 Coverage Gaps:** Active items with no signals or narrative mention
- **📊 ADO Vitality:** Items updated this week, owners with stale items, freshness average
- **🟢 Ready:** Completed narratives, set overrides, passing quality gates
- **Draft readiness score:** Percentage with breakdown; failed preview checks are surfaced, and paths without a publish-gate result must say publish gates were not evaluated, never no outstanding blockers.

**Maintained-context attention (RELO-W4.11x):** Triage, cockpit and reviewer surfaces project existing active context-gap observations alongside pending context revisions. The shared projection uses the selected program root and an explicit evaluation time. Gaps remain distinct from proposals, with unknown owner/due information explicit. A reply is bound to its packet, gap, source hash and retained baseline; origin verification and approval remain separate. `context close-reply` records closure only after an authorized OS principal verifies that the accepted reply value is present in the manually maintained target. A later target reversion reopens the gap. Evaluation, import and draft creation alone never renew review or close a gap. Unreadable gap history is visibly unavailable, not healthy/empty. Context limitations do not change business-health scoring.

**Authored review coverage (RELO-W4.11y):** Read-only inventory makes discovered authored files without an existing review rule visible as unassessed or unclassified. Containers are not reviewed documents, and shared/entity/field domains that were not enumerated remain explicitly unassessed. This metadata-only scope does not parse content, certify review currency, infer complete context coverage or change freshness/publish policy.

### 9.4a Next-Step Guidance (`vertex next`)

**Purpose:** Provide a bounded, ranked "what should I do next?" operator surface over the active issue instead of requiring the PM to inspect multiple commands manually.

**Operating modes:**
- **Edition mode (`vertex next --edition <edition>`):** Computes up to 3 ranked suggestions from the latest confirmed issue, the current draft manifest, quality-gate state, freshness summary, narrative readiness, and override completeness.
- **Goal mode (`vertex next --goal <name> --program <id>` or `--edition <edition>`):** Prints a static operating recipe from `program.yaml -> goals`, including ordered `vertex ...` steps and optional `success_when` criteria.

**Bounded scope:**
- Advisory only: `vertex next` never mutates repo state, writes to ADO, or advances issue/archive state.
- Ranked output is intentionally capped at 3 suggestions to keep the PM action set focused and deterministic.
- Edition-mode suggestions are limited to concrete control-loop blockers already tracked by Vertex, including stale drafts, QG-8 risk gaps, QG-5 verbosity violations, missing narratives, pending section approvals, freshness blocks, and empty `top_3_now`.
- Goal-mode output is config-authored and deterministic; it does not invent new plans at runtime.

### 9.5 Confirmation (`vertex confirm`)

**Purpose:** Promotes a draft to confirmed status. Archives snapshot, validates all quality gates.

**Behaviors:**
- Only `snapshot_store.write_confirmed()` writes confirmed snapshots (single write path invariant)
- Quality gates must pass (or be force-overridden for forceable gates; hard blocks cannot be forced)
- `vertex confirm-ready` computes a read-only blocker summary without writing files or invoking AI; it links only a preview whose bytes equal the current candidate. `vertex confirm-preview` separately writes candidate HTML, Markdown and EML. JSON exposes the exact candidate hash, item IDs and dates; plain text uses edition and section titles, short blocker counts and choices. The hash binds the exact bytes and evidence snapshot.
- Real status confirmation requires the hash shown to Ved and his recorded chat choice (who, when, question, option, edition, issue and version); all three identifiers must match. The record says `owner choice recorded by agent in chat`; it is not proof of identity. The command never prompts, requires a TTY or asks for typed text. A missing choice and `--issue --force` alone are refused; dry-run keeps its existing non-archiving behavior.
- Force is named per gate and reason, never blanket. The existing archive manifest stores actor, reason, gate, affected items, decision time and expiry: 24 hours or a version change, whichever is first. Failed gate results remain false. QG-3 section approvals can use the same recorded choice but are never forced. Hard gates stay hard.
- A forced past-due item retains its actual date. The preview and archive use the same bytes and disclose the exception neutrally, without implying owner agreement. Confirm returns the EML path; only Ved sends from Outlook. No Teams post is enabled by default.
- `❓ Needs Input` is a hard publish-block (QG-8, exit code 3)
- After confirm: claims and decision-asks extracted from narratives (AI-first when enabled, regex fallback available, max 20 per confirm)
- Hash-only generated-to-final feedback captured in `programs/<prog>/_feedback/feedback_observations.jsonl`; raw draft/final prose is not copied into a learning log
- Signal usage markers appended to `reviews.jsonl`
- Vitality archive entry written to `vitality.json`
- Next-issue review and narratives are prepared after confirmation. A missing
  program-backed override file is initialized; an existing next-issue override
  file is preserved without validation and reported as a warning. The legacy
  single active override file retains its reset behavior. Later draft seeding
  and review still apply; preservation is not approval.
- Where a program has activated `gather-run.v1` manifests (see Tech Spec §11.3), confirm binds to exactly one pinned committed gather run (run id + content hash) and computes a non-mutating risk-delta preview (new/updated/no-change rows, plus a stable preview hash) before any real archive write. A stale, partial, or hash-mismatched pinned run blocks confirm rather than silently drafting off unverified evidence; the first trusted confirm for a program is a non-destructive but effectively irreversible baseline commit — later corrections happen through new governed records, not rollback.
- An ordinary program-backed report in gather enforcement mode refuses to render if its retained fact snapshot contains facts outside verified committed runs or the eligible legacy cutoff; it preserves the pin rather than silently changing its membership.

### 9.6 Freshness Report (`vertex freshness`)

**Purpose:** Identifies stale work items grouped by DRI. Author-facing only, never published.

**Severity levels:**

| Severity | Condition |
|----------|-----------|
| 🛑 BLOCK | ETA 30+ days overdue AND risk High/Off Track |
| ⚠ WARN | ETA overdue OR stale 14+ days |
| ⏰ INFO | Approaching deadline (≤5 biz days) OR status changed |
| ⚡ BAD FRESH | Updated recently but placeholder/copy-paste content |

**15+ finding rules** (FR-20 through FR-47): ghost items, unowned items, stale items, overdue ETAs, approaching deadlines, placeholder detection, bad fresh detection, etc.

**Freshness-to-signal bridge:** Freshness findings are also written as `vertex/freshness` journal signals during gather, enabling temporal tracking across weeks.

### 9.7 Review Workflow

**Per-section review (`vertex review-sections`):**
- `show` — display review status for all sections
- `set --section <id> --state <state>` — record approval/rejection with note
- `clear` — reset a section's review state

**States:** `pending`, `sent`, `approved`, `skipped_no_delta`, `changes_requested`, `rejected`

**Leadership review (`vertex review-full`):**
- Generates a two-pane HTML: newsletter (left) + evidence/context (right)
- Includes: review status per section, evidence packets, drift patterns, anticipated questions, vitality bars, open claims/asks, coverage gaps
- Opens in browser

### 9.8 Override System (`vertex override`)

**Purpose:** Interactive scorecard dimension risk-level override editor.

**Interactive mode:** Walks through each dimension showing evidence. Options: [L]ow [M]edium [H]igh [D]one [C]lear [S]kip [K]eep.

**Override file:** `programs/<prog>/overrides/issue_NNN.yaml` contains:
- `top_3_now[]` — author-curated (never auto-generated) decision strip items
- `scorecards{}` — per-scorecard → per-dimension → `{risk, note, hide_details, summary}`

**Resolution rule:** Override risk takes precedence over derived risk. Published scorecard shows only the resolved value.

**Derived dimension completeness:** Shared scorecard aggregation orders
High > Medium > Unknown > Low > Done. Unassessed matched work items cannot be
hidden by assessed Low/Done peers; no matches remains Unknown. Known
High/Medium findings remain visible, and explicit dimension overrides retain
their separate precedence. Without an override, resulting Unknown dimensions
reach report health and the existing QG-8 hard block.

**Historical baseline separation:** Retain inherited dimensions, but do not
substitute their prior confirmed risk for a currently Unknown assessment.
Without current evidence or an explicit override, the dimension stays Unknown
and blocks QG-8; its summary labels the prior confirmed value as historical.
Current known derived risks and existing dependency uplift remain unchanged.

**Selected coverage:** Every presented dimension selected by effective
scorecard composition remains in the report, including zero-match dimensions
without overrides or a baseline. Missing evidence is not permission to hide
an assessment gap. Existing explicit scorecard hides, composition and
presentation rules remain; unmatched Unknown dimensions reach QG-8.

**Missing assessment trends:** Shared scorecard trend direction is unknown
when either assessment is Unknown or there is no prior assessment. Such
pairs cannot produce improvement/worsening narrative hints. Report vectors
do not label them up/down or New High. Known comparison rules remain; stale
diagnostics and consecutive-High observation counts are independent and
counts are labeled in issues, not elapsed weeks.

**Fleet confirmed-issue coverage:** The existing fleet rollup orders
Blocked > High > Medium > Unknown > Low > Done. Identified dimensions with
blank or missing risk remain Unknown. Any Unknown in the current or prior
selected issue withholds aggregate comparison, even alongside known
Blocked/High/Medium; absent prior assessment, no current dimensions and
onboarding also produce unknown trend. Existing trend detail discloses
incomplete coverage in all five formats. Keep publication staleness and
context diagnostics separate; this is not live source or fleet qualification.

**Shared retained program verdict:** Ordinary program-backed reports retain a
versioned deterministic verdict observation in local manifest metadata,
bound to the existing report/capture and its complete observation inputs.
It preserves known adverse risk and applies Medium/High schedule floors
at miss probability >=0.50/>=0.80; overdue targets and past p50 dates floor
at Medium. Terminal items do not acquire overdue findings. Unqualified
capture/trust/validation/policy and other unevaluated inputs remain explicit
gaps: no Low/Done clearance, confidence NONE and unknown completion.
Confirmed archive observations are the cross-surface authority for report
health, cockpit, fleet, triage, brief, escalation, review and doctor.
Unconfirmed draft observations remain bounded advisory fallback only where no
confirmed authority exists. The shared selector fails closed on corrupt or
foreign retained evidence. A verdict display still does not change publication
gates, create authoritative asks or authorize an external action.
New ordinary drafts additionally retain the observation envelope's canonical
content hash in draft state. Confirmation verifies that reference, the
capture/snapshot/input bindings and the content hashes before consuming the
observation, then carries the verified observation/comparison into confirmed
manifest metadata. Mismatch refuses confirmation for regeneration; legacy
drafts without the observation reference remain on their existing path.

The observer now retains the already-selected risk register, assessments,
stale-review IDs and load diagnostics without rereading sources. Active
strategic OPEN/ESCALATED risks reuse the existing probability x impact >=9
high-risk threshold and establish a High observation floor. Missing owner
or mitigation ETA yields a linked, nonauthoritative leadership ask, not a
persisted decision/journal item or action. Candidates, hygiene, unassessed,
mitigated, accepted and closed records do not establish this strategic floor.
Missing, ambiguous or different-revision assessments cannot supply an ask's
evidence; stale/disputed/provisional context and incomplete coverage remain
explicit gaps and cannot erase known adverse observations.
Report risk selection also retains sorted duplicate, merge, fork, cycle and
dangling lifecycle findings as warnings. They do not drop, merge or mutate
risks, and cockpit withholds its active-risk aggregate as Unknown when an
explicit duplicate key affects multiple active risks or a conflicting active
lifecycle is present. Derived-key similarity remains warning-only. An
inactive duplicate with exactly one active canonical successor may move to
validated risk-archive history only after its source, claim, action, milestone,
entity and outcome lineage is merged into the canonical active record; archive
reads remain separate from current risk truth.

Selected milestone records, computed assessments and load diagnostics also
participate in the observation. Computed Missed floors schedule/health at
High; At Risk floors Medium. Unresolved past-target milestones floor Medium,
excluding assessed completed/deferred states and explicit deferral when
assessment is unavailable. An unverified authored completion claim cannot
clear that floor. Future/target-day Unknown does not become a Medium forecast
from the milestone heuristic's uncertainty placeholder. Missing/ambiguous
assessments, coverage and input qualification remain explicit; neither
completed milestones nor critical-path compatibility flags establish global
Done, validated completion or duration-criticality.

**Planning and action extraction (RELO-W4.4/W4.5):** Sprint planning is an
executable observation over attributable ADO story points, capacity and
completed-sprint point totals. It refuses cycles, never overcommits point
capacity and never substitutes item throughput for missing history. Meeting
and signal action extraction share one marker grammar. Valid marker identities
and exact source spans are preserved, malformed markers remain residual input,
and LLM output is admitted only with verbatim residual grounding and approved
work-item references. For meeting/transcript sources the marker pipeline remains
canonical and generic extraction stays observe-only. Meeting-close warns on
generic deterministic parity differences without calling AI or replacing
canonical actions; distinct commitments are preserved and missing marker
owners stay unknown.

**Closed-loop maintenance (RELO-W4.9/W4.10):** Risk, dependency, decision,
action, claim and intervention histories retain breach, escalation, mitigation
effectiveness, revisit and closure events in bitemporal program facts.
Long-horizon context selects at most eight relevant accepted terminal outcomes
for requested entity references; it is bounded, time-travel aware and never a
substitute for an unbounded prompt replay. Missing, unreadable historical
evaluation fails as unavailable rather than silently degrading to empty.

**ADO item normalization:** Hydration, report/gather/freshness, child items and
analytics history share one policy. Terminal Closed/Done/Resolved/Completed/
Removed items are Done. For active items, recognized authored On Track/At
Risk/Off Track assessments take precedence over tag/state heuristics. Without
a recognized assessment, explicit blocked/high-risk or at-risk state/tag
fallbacks remain; otherwise missing or unsupported values are Unknown, never
implicit Low. Dimension overrides and strategic risk proposals remain separate.

### 9.9 Vitality System (`vertex vitality`)

**Three signals:**

| Signal | What It Measures | Source |
|--------|-----------------|--------|
| **Freshness** | Days since last meaningful ADO update when source time is known; otherwise unknown | Trajectory data, ADO revisions/comments |
| **Richness** | Field completeness (0–100 rubric) | ADO item fields |
| **Leakage** | WorkIQ signals with no ADO update in same window | Journal + trajectory |

When no meaningful ADO source timestamp is known, source age is unknown—not the time since fetch or assessment—and the item retains the existing red freshness contribution to its composite score.

**Richness rubric (per item, 0–100):**

| Check | Points | Rule |
|-------|--------|------|
| Target Date present | 25 | Present and in the future |
| Recent owner comment | 25 | Comment by `AssignedTo` within 14 days |
| Risk assessment | 15 | Override or custom field exists |
| Description quality | 15 | Non-empty, >50 chars |
| Blocker clarity | 10 | Blocked items mention blocker + owner |
| Next step | 10 | Latest comment contains concrete action |

**Composite score formula:**
- Pre-WorkIQ: `freshness_pct × 0.6 + richness_pct × 0.4`
- Full: `freshness_pct × 0.4 + richness_pct × 0.3 + (1 - leakage_ratio) × 0.3`
- Sparse-data fallback: if `total_workiq_signals < 5`, use pre-WorkIQ formula

**Exclusions:** Terminal items (Resolved/Closed/Removed). Initial items (Proposed/New) < 7 days old. Aliases with `exempt_from_vitality: true` in knowledge or `vitality.exempt_aliases` in program config.

**Five graduated surfaces:**

| Surface | Audience | Intensity | Feature Flag |
|---------|----------|-----------|-------------|
| Triage section | Author only | Low | `vitality.surfaces.triage` |
| Newsletter aggregate | All readers | Low | `vitality.surfaces.newsletter_aggregate` |
| Reviewer-pane per-owner bars | Author only | Low | `vitality.surfaces.reviewer_pane` |
| ADO nudge comment proposal | Item owners | Medium | `vitality.surfaces.ado_nudge_comments`; provider dispatch fail-closed pending qualification |
| ADO board-tag proposal | Item owners (visual) | Medium | `vitality.surfaces.ado_tags`; provider dispatch fail-closed pending qualification |

**Privacy boundary:** Any future ADO nudge comment must never quote WorkIQ content; local proposals use neutral language: "Recent non-ADO activity was detected for this item." No provider write occurs in the current qualification posture.

**Communication budget and nudge cooldown:** Every governed audience artifact is capped at five material asks/changes by default, overridable with `communication_budget.max_asks`. Send consumers enforce that cap and the selected cooldown before a real send, attestation or confirmed-send record. Nudge item cooldown remains separately anchored to the attested/imported send record and defaults to 14 days. Dry-run surfaces deterministic observe findings without mutation.

**Vitality trend:** Aggregate vitality stored in `vitality.json` on confirm. Trend computed from confirmed archive history.

### 9.10 ADO Write-Back Containment

**Proposal-only contract:**

1. Proposal construction may generate a local, expiring manifest in `publications/<scope>/ado_proposals/` for synthetic evidence and later operation qualification.
2. The public/operator CLI keeps `ado propose` and `ado apply` hidden or unavailable while comment, tag and field operations are unqualified.
3. Any invoked apply path refuses before provider access, reports the exact unqualified operation and makes zero ADO calls.
4. Admission/refusal evidence is audited locally; `vertex/ado_update` records may claim only an actually completed qualified provider effect.

**Update types:**

| Type | What It Does |
|------|-------------|
| `comment` | Local proposal shape for a structured citation comment; provider dispatch currently blocked |
| `field` | Local proposal shape for an opted-in ADO custom field; provider dispatch currently blocked |
| `vitality_nudge` | Local proposal shape for a neutral stale-item comment; provider dispatch currently blocked |
| `vitality_tag` | Local proposal shape for a configurable coverage-gap tag; provider dispatch currently blocked |

**Safety guards:**
- Proposal evidence expires after a default 72 hours (configurable via `proposal_ttl_hours`)
- `proposal_ttl_hours` is authored under `program.yaml -> ado`
- The shared ADO TTL applies to `comment`, `vitality_nudge`, and `vitality_tag` proposals; `field` proposals may override it in `ado_field_map.yaml`
- Revision-based concurrency check before each write — skip if work item modified since proposal
- Duplicate comment detection — skip if Vertex header already present
- Locked proposal manifest during apply (prevents concurrent apply runs)
- Per-entry result tracking: `applied`, `failed`, `conflict`, `skipped`
- These guards become dispatch admission only after that operation's qualification; until then every path fails before provider access.

An applied create retains its remote outcome when a subsequent local action-association operation fails. Expected local errors produce a content-free warning retained in the entry and repeated on replay; unexpected errors propagate after an attempt to persist that applied outcome. This does not certify that an action identity was present or matched, repair an association, or guarantee an atomic manifest write (RELO-W4.9d).

**ADO status (`vertex ado status`):** Area path coverage, orphaned items, coverage gaps, last gather stats.

**ADO reconciliation (`vertex ado reconcile`):** Read-only diagnostic comparing Vertex overrides/claims against ADO state.

### 9.11 Trajectory Analysis

**Drift pattern detection** (deterministic, Zone A):

| Pattern | Rule | Severity |
|---------|------|----------|
| `eta_drift` | `target_date` changed ≥2 times in 90 days, always later | High if ≥3 slips, Medium if 2 |
| `chronic_reassign` | `assigned_to` changed ≥3 times in 90 days | Medium |
| `state_oscillation` | State cycled Active↔Resolved ≥2 times in 90 days | Medium |
| `stale` | No trajectory point in 90 days AND state is Active | Low |

**ETA forecasting:**
- 0 slips → confidence=high, base slip probability
- 1 slip → confidence=medium, +0.2 slip probability
- 2 slips → confidence=low, +0.4 slip probability
- 3+ slips → confidence=low, slip_probability = max(0.8, base)
- Rendered as "(low confidence — N prior slips, M% miss probability)" alongside ADO TargetDate
  When p50, p80 and p95 are all before the issue's edition-local day, the annotation is hidden. Any missing percentile keeps the annotation. The assessment is unchanged.

**Velocity metrics:** When Kusto is disabled, trajectory-derived Active→Resolved throughput and cycle-time metrics appear as a synthetic section.

### 9.12 Claim Tracking (`vertex claims`)

**Extraction:** During `vertex confirm`, claims and decision-asks are extracted from narratives through an AI-first path when AI is enabled, with governed regex fallback retained for calibration, resilience, and explicit reproducibility runs. Max 20 claims per confirm. Deduplication against existing open claims (same entity_refs + similar due_date within ±7 days).

The applied issue's `removed_sections` are excluded from post-confirm claim and decision-ask persistence only. If extraction included a removed narrative, confirm reruns extraction on visible archived narratives for persistence; hyphens and underscores are equivalent, and qualified section IDs remain distinct. The original extraction still feeds `RELO-QG-05`, so hidden material cannot bypass its release gate.

**Claim evidence release rule:** Claim and decision-ask DTOs and persisted rows retain one compatibility-safe `evidence_refs` grounding field, with `entity_refs` retained for existing readers. Before confirmation, only `WI:<id>` references from the captured confirm snapshot are approved claim evidence. Missing evidence, unsupported claims and dangling or other unapproved reference families hard-block release through `RELO-QG-05`; the gate cannot be forced, does not rewrite claims, and decision asks remain outside this claim-only rule (RELO-W4.8).

**Lifecycle:** Claims start as `open`. Status updates (`met`, `contradicted`, `stale`) are appended to `claims.jsonl` as sidecar entries. Claims are never auto-closed — author resolves via `vertex claims resolve`.

**Staleness detection:** During draft/triage, open claims are checked against current trajectories. If claimed ETA has passed or ADO state contradicts the claim, it is flagged.

**Decision-asks:** Separate type tracked alongside claims. Open asks appear in triage and deck editions.

### 9.13 Publish Diff (`vertex diff`)

**Purpose:** Semantic diff between current draft and a reference point.

**Reference modes:** `--since last-confirmed`, `--since last-draft`, `--since issue-N`

**Diff content:** Item deltas (new/closed/risk/ETA/owner changes), scorecard risk movements, narrative section diffs, approved signal changes, drift pattern changes.

### 9.14 Coverage Gap Detection

Active ADO items (state ∉ excluded_states, age > 7 days, not in dormant workstreams) with:
- No approved signals in current journal window, AND
- No narrative mention

Reported in triage, draft readiness, and reviewer pane (helicopter altitude). Suppressed at satellite altitude.

### 9.15 Scorecard Trend Analysis

Loads last N confirmed scorecards from archive (default: 4 issues). Per-dimension: current risk, prior risk sequence, trend direction (improving/stable/worsening), consecutive-high count. Rendered as annotations: "⬆ High for 4 consecutive issues", "⬇ Improved from High to Medium".

### 9.16 Dependency Cascade Detection

When a signal or drift pattern fires on a `from_item` in `Program.key_dependencies`, the pipeline surfaces downstream impact in the affected workstream's section through a bounded two-hop cascade. It does not claim unbounded transitive closure.

**Explicit dependency date margins:** Structured dependencies may separately declare provider forecast-ready and consumer required-by dates. The initial supported comparison is required-by minus forecast-ready in explicitly versioned calendar days/UTC, for `blocks` with zero lag only. Positive/zero/negative values mean buffer/no buffer/breach under those declarations; missing or unsupported semantics remain unknown. Existing planned-resolution, target and due dates do not substitute for either role. The milestones assessment command exposes each selected dependency once. Node-count chain membership is not duration-based criticality or total float.

### 9.17 Anticipation Engine

**Layer 1 (Zone A, deterministic):** Detects patterns warranting leadership questions — ETA drift on a reader's topic, risk escalation, stale workstreams, dependency chain impact.

**Layer 2 (Zone B, AI):** Generates natural-language questions with suggested responses using reader profiles.

**Surface:** Reviewer pane and prep brief only. Never in published output.

### 9.18 Meeting Prep (`vertex prep`)

For satellite-altitude editions only. Generates `prep_brief.md` with: latest draft summary, anticipated questions, unresolved drift patterns, recent unincorporated signals, open decision-asks, scorecard trend summary.

### 9.19 KB Management (`vertex kb`)

- `vertex kb changelog --since <week>` — diffs `people_directory.yaml` across git commits
- `vertex kb update "<correction>" [--apply]` — AI-assisted KB correction with safety model: patch preview → schema validation → referential integrity check → explicit apply → audit trail

### 9.20 Owner Packs (`vertex owner-pack`)

Per-owner Markdown remediation packet: their items, high/medium risks, stale items, open decision-asks, matching ADO proposal entries, vitality mini-scorecard (composite score, fresh count, avg richness, leakage).

### 9.21 Deck Companion (`vertex deck-companion`)

Plain Markdown deck from confirmed or draft state. No HTML, no colors. Emoji icons. Includes health rows, top risks, what changed, open/closed asks. Suitable for PowerPoint paste.

### 9.22 Journal Archival (`vertex archive-journals`)

Moves weekly journal partitions older than a given week to `programs/<prog>/journal_archive/`. Archived files remain readable by historical queries (active + archived weekly files scanned together).

### 9.23 Historical Backfill (`vertex backfill`)

Discovers historical newsletters via M365 search and extracts structured data using AI. Modes: auto, offline, m365, hybrid.

`scripts/backfill_archive_to_journal.py` — seeds journal and claims from confirmed archive history.

### 9.24 Onboarding

**`vertex setup`** — Conversational, AI-assisted onboarding for first-time users. Discovers plausible workstreams and scorecard dimensions from live ADO data (or guided manual mode when ADO is unavailable), renders a live HTML preview before writing any files, and supports session save/resume. Proposed and sample values in the preview are literal text, not executable markup. Falls back to deterministic heuristics if AI is unavailable. Produces a valid, doctor-passing program in under 10 minutes. Additive to `vertex onboard`.

**`vertex onboard`** — Interactive form wizard to scaffold a new program/edition. Generates `editions/<id>.yaml`, `programs/<prog>/program.yaml`, workstreams, scorecards, editorial rules, review config. Supports V2 update-mode merges. Power-user path for explicit, deterministic config generation.

### 9.25 Rolling Summaries (`vertex summarize`)

AI-generated per-workstream summaries from approved signals + drift patterns. Compressed to <500 words. Incremental by default; `--reset` regenerates from raw signals. Staleness warning if >14 days old with no new signals.

### 9.26 DRI Notifications (`vertex notify`)

**Purpose:** Generate per-DRI freshness notification drafts from the current freshness report. Provider-side email and Teams delivery is not qualified.

**Channels:**

| Channel | Behavior | Current scope |
|---------|----------|---------------|
| `eml` | Writes manual-send draft `.eml` files per DRI | Default L0-L1 path |
| `adaptive-card` | Writes local Adaptive Card JSON | Teams webhook post is fail-closed pending qualification |
| `email` | Writes a local EML draft | Graph/provider send is fail-closed pending qualification |

**Key behaviors:**
- Recipients come from freshness DRI grouping, not a separate notification roster.
- Content is a per-DRI stale-item list with ADO deep links and neutral language.
- `--dry-run` previews the run without sending or recording confirmation-side notify state.
- Non-dry-run runs record notification state/logs for auditability.
- Manual-send EML is the only operational delivery path. Email, Teams and webhook send paths refuse before provider access until their operation, audience and recipient evidence is separately qualified.

### 9.26a Watch Polling (`vertex watch`)

**Purpose:** Poll already-configured signal sources between full gathers so the PM can monitor intraday or daily changes without turning Vertex into a daemonized service.

**Bounded scope:**
- `vertex watch` is a foreground CLI loop. It polls on an operator-specified interval, emits per-cycle summaries, and stops on Ctrl+C.
- It is read-side signal discovery only. `vertex watch` may append newly discovered signals, auto-review records, and trajectory updates through the same governed gather/watch substrate, but it does not publish drafts, confirm issues, or apply external write-backs.
- Source scope is maturity- and readiness-bound. The default source set is `ado`; `icm` is auto-added only for intraday cadence when the program has a proven ready path. `workiq`, `kusto`, and explicit `icm` polling require corresponding auth/config readiness.
- It is not a replacement for `vertex gather`; it is a lightweight monitoring loop for already-approved, already-wired channels.

**Saved source evidence (RELO-W2.8, partial):** `vertex sources explain --program <id> [--run <id>] [--format json]` reads saved source and scope evidence only; it captures nothing new and skips startup maintenance. It explains fixed typed failures, item/query counts and empty-result proof against the preceding saved run. Missing or malformed evidence stays unrecorded; existing gather, status, report, confirmation and doctor behavior is unchanged.

### 9.27 L1 Epistemological Engine

The L1 engine provides a typed telemetry substrate for hypothesis-driven program observability. It is a Zone A subsystem stored in a per-program SQLite database at `~/.vertex/<program_id>/vertex.sqlite3`.

**Core lifecycle:**
- **Hypothesis:** A testable belief about program health (`proposed → confirmed → invalidated/rejected`). Confirmed hypotheses drive assertion evaluation.
- **TelemetryAssertion:** A policy rule binding a hypothesis to a metric with a threshold/delivery-date/staleness check and a version-controlled evaluation policy.
- **MetricObservation:** A typed time-series observation (ADO-sourced, Kusto-sourced, or PM-injected `MANUAL`) for a metric. Ingestion runs track provenance.
- **RealityChallenge:** A breach detected by `reconcile_reality()` — threshold failure, missed delivery date, stale metric, or manual override. Lifecycle: `open → snoozed → dismissed/acknowledged`.
- **RealityDigestModel:** Aggregated reconciliation output — challenge list, freshness, snooze state, evaluation results. Cached per program.

**Commands:** `vertex hypothesis`, `vertex assertion`, `vertex observation inject`, `vertex reality digest/snooze/pending-review/challenges/dismiss/reopen`, `vertex bootstrap`, `vertex admin db/auth/reconcile/metric/notifications/assertion`.

**Implementation status:** L1-M0, L1-M1, and L1-M2 are complete. L1-M3 core is substantially complete: CompositeAssertion authoring/evaluation, BETWEEN, dependency cascade, cross-program reality digest rollup, linear forecast assertions, and burn-rate assertions are implemented and covered by focused tests. Remaining L1 work is operational proof, live metric provisioning in the production reality store, and later non-linear/calibration-aware forecast extensions. See the ADR-0021 ledger entry for T0-11 and the V-3 reality loop gate.

### 9.28 Cockpit (`vertex cockpit`)

**Purpose:** One unified reading surface answering, at three depths (glance ≤10s / scan ≤60s / deep 2-8min) for three audiences (TPM, EM, platform operator): what changed, what can be trusted, what did Vertex automate on my behalf, what needs a human decision, what measurable value was delivered, and what's the single next action.

**Composition:** a `CockpitSnapshot` (see Glossary) aggregates program status, source health, AI-generated intelligence (release-gated `ProgramSynthesis` through-line, when one exists), operational economics (AI spend/tier routing), earned autonomy/trust state per proposal class, and time-savings value — each built by its own best-effort reader so one subsystem's failure never blanks the whole cockpit.

**Exception inbox and evaluation protocol (RELO-W4.12/W4.13):** `cockpit exceptions` is the local authority-labelled inbox over current risks, retained action history, claims, drafts, approvals, incidents, knowledge proposals, context gaps and bindings. Every item carries evidence, observed diff/preview, authority/availability, a fingerprint-bound read-only revalidation command and explicit no-mutation scope. Claim/action journals refuse read repair; retained action segments are read in recorded order while pruned history remains unevaluated. The HTML protocol is static, keyboard-readable and has no action controls. `readiness vertical-evaluate` evaluates deterministic status/dependency/meeting-close factual non-inferiority and cost/review-time evidence, and returns not-qualified when D9, owner, approved blind, live or real-program evidence is absent. Mechanical and synthetic contracts do not establish WCAG human audit, provider readiness or measured operator proficiency.

**Value measurement is honesty-gated**, not aspirational: a workflow may only claim a `measured` time-savings figure after 8+ real, timer-based before/after `WorkflowMeasurement` pairs clear a bootstrap statistical confidence interval (`TimeSavingsCertification`). Below that evidence bar, value renders as `proxy` or `calibrated`, explicitly labeled — never silently presented as a hard number a leader could cite without caveat.

**Outcome metrics OM-1/2/4/5** (`governance/outcome-metrics.md`, `src/core/outcome_metrics.py`, shipped 2026-07-22) apply the same honesty discipline to the platform's own safety/reliability claims, not just time-savings: OM-1 (zero hallucinated facts reach a published newsletter, 8-week window), OM-2 (zero duplicate ADO entities created, 6 months), OM-4 (zero unaudited AI outputs consumed), and OM-5 (a weekly cycle completes with zero forced overrides in steady state) are the platform's own MVP acceptance bar for the reliability canary window (§9.7). Each carries an explicit confidence tier (`measured`/`unavailable`) surfaced in `vertex cockpit`/`vertex doctor` — a tier is never silently promoted. OM-4 can be measured from recognized, identifiable recorded receipts; absent consumption, invalid receipt evidence or a matching schema-invalid release decision is unavailable, and the result does not prove complete collection or authorization at consumption time. OM-1/2/5 are `unavailable` for stated structural reasons (OM-1 needs the AI safety boundary to cover the REV extractor/judge path; OM-2 lacks qualified provider-correlated duplicate-outcome measurement; OM-5 needs a pre-registered "what is timed, for whom, against what baseline" protocol) — see the governance doc for current status and what each metric needs to become measurable.

**Interactive review surface:** `vertex cockpit tui` is also the review-and-launch point for every human-reviewable AI proposal type (risk promotions and all AISchemaGateway-generated proposal classes) — approve/reject a staged proposal without leaving the cockpit.

**Acceptance criteria:**
1. `vertex cockpit show --program <id>` builds a fresh snapshot in human/JSON format; `--as-of <timestamp>` reads retained history without rebuilding, with `--format html` available only for retained selection. Historical output does not assess current readiness.
2. A subsystem failure (e.g., no released synthesis yet, a source degraded) degrades that section to an honest empty/default state, never a crash or a silently stale figure.
3. `vertex cockpit explain --program <id> --finding <finding_id>` traces a finding to its evidence; optional `--as-of <timestamp>` explains retained history without rebuilding.
4. No value metric renders as `measured` without a certified `TimeSavingsCertification` behind it.
5. `vertex cockpit exceptions --program <id>` ranks unresolved dispatch reconciliation, unassessed risks, overdue actions and stale risks from available local inputs. `--extended` also checks blocked drafts, approval expiries, runtime incidents, knowledge proposals, source gaps and unvalidated bindings. The age-check date applies to current files.

### 9.29 Gap-Driven Solicitation

**Purpose:** When required evidence is stale or missing for a claim, decision, or milestone nearing its due date, Vertex may propose — never auto-send — a targeted, specific question to the right stakeholder, closing the loop that today requires a PM to notice the gap and chase it manually.

**Flow:** context gap detected → eligibility/cooldown check (no repeat-pestering the same person) → recipient/question/channel proposed → human approves or edits → local EML/draft prepared for manual delivery. Email and Teams provider send remains fail-closed pending qualification; a reply from an approved manual delivery path is ingested and feeds back into re-evaluating whether the gap is closed.

**Non-goal:** this is not a scheduled/daemon capability. Cadence comes from the operator invoking the existing prefetch/cockpit draft surfaces on their own schedule (an OS-level scheduler such as Task Scheduler or cron, if desired) — Vertex itself never runs as a background service and no `alerts deliver` send path is part of T1.

**Acceptance criteria:**
1. No solicitation is ever sent without an explicit human approval step, matching every other outbound-draft surface's contract.
2. A stakeholder is never solicited more than once within the configured cooldown window for the same gap.
3. A reply to a solicitation is ingested and visibly changes the originating gap's state (closed, partially answered, or still open).

---

### 9.30 Launch-profile requirements

The launch profile converges the existing platform on one supported evidence → decision → action loop: authorized sources → acquisition with identity/time/coverage → pinned fact snapshot and run evidence → `ProgramReality` → deterministic `ProgramVerdict` and contracted metric observations → scoped review → report/brief/cockpit/owner packet → confirm or approved action intent → verified outcome and correction history. AI proposes narratives, classifications and structured actions from this context; it never computes authoritative metrics, selects source authority or mutates human judgment.

`RVX-FR-01`..`RVX-FR-20` are stable IDs cited by the work ledger and by §19 "Launch acceptance". Each is mandatory for the launch profile unless marked as an extension. Implementation contracts are in the named Tech Spec sections; `(open: …)` names the ledger card that still owns unimplemented obligations. None of these requirements adds a store, service, registry, runtime gate or CLI flag; a new public setting requires a Tech Spec update first.

A private launch manifest (RVX-D09), kept in existing configuration/work records, lists the program and operating mode, mandatory sources, every enabled fact/status/metric consumer, AI caller, audience, external operation and required context class, each with its authoritative read path, snapshot/assessment/metric binding, inherited obligation, test and owner. Full launch requires every mandatory row to pass. Excluded capabilities are visibly disabled or constrained and never compute competing launch truth; active consumers are not omitted because parity is difficult.

**RVX-FR-01 — Workspace inventory and safe cleanup.** A read-only inventory classifies source/assets, authored state, append-only history, non-rebuildable runtime state, rebuildable cache and unknown content (Tech §10.2.3, read-only inventory). Every proposed move or removal names absolute source and destination, content hash or database snapshot identity, category, owner, reason, rebuildability, retention/hold, dependencies and approval. Unknown content defaults to preserve. Cleanup acts only on enumerated paths, never broad globs; a concurrent edit or hash mismatch invalidates the plan. A second same-named database is not evidence of duplication. Category defaults: Tech §10 "Program home ownership, identity and migration". (open: no ledger card; destructive cleanup is additionally gated by verified off-host protection, §16.2)

**RVX-FR-02 — Unified workspace and authority resolution.** An invocation resolves workspace, program and edition once, before store access. Conflicting roots, two writable canonical locations, inaccessible required storage or invalid authority configuration fail with a typed diagnostic before mutation and never trigger an alternate-backend fallback (Tech §9.10, §10.2). Operating programs may use the repository-backed homes in the gitignored `programs/`, `vertex-db/`, `knowledge/` and `reports/` folders (Tech §10.2 "Repository-backed program homes"). A new program home is never created inside a Git checkout without its own owner decision; an explicit external root must be outside every checkout, including resolved links (`src/core/workspace_paths.py` `validate_new_programs_root`), and uses the conventional `VERTEX_PROGRAMS_ROOT=<home>\programs` layout with `reports`/`archive` siblings — arbitrary programs-directory basenames are not supported. Initialization never defaults to the shell directory or installation assets; a template is an explicit initialization input, never a production fallback. Bare edition lookup must be unique in the selected workspace (Tech §10.2 workspace edition identity). `VERTEX_PROGRAMS_ROOT` and `VERTEX_DB_PATH` remain supported only as coherent per-program mappings that cannot widen disclosure or select another program. (open: RELO-W6.10 onboarding and multi-program qualification)

**RVX-FR-03 — Truthful unavailable and degraded states.** Every material assessment consumer distinguishes successful bounded empty, not-run, partial, unavailable and invalid input using existing result contracts plus an explicit reason; a risk-register, scoring, configuration, ledger or lineage failure never renders as no finding, green or disabled-by-choice. Missing required evidence cannot lower risk or upgrade completion; known high risk stays visible when other inputs are missing; evidence confidence and business health remain separate. Each failure surfaces source/operation, affected scope, reason, retryability and a safe next action. Optional-source degradation does not block unrelated facts; a mandatory-evidence failure blocks the affected assertion under the existing gate policy (§14). Catch-all handling must not change authority or erase findings.

| Input condition | Required assessment / release behavior |
|---|---|
| Successful bounded empty register | Empty is known; program health still depends on other required inputs |
| Unreadable register or failed individual score | Unknown/degraded for the affected scope; known high risk retained; invalid item surfaced |
| ADO item closed, required validation missing | Native work state stays closed; program completion is pending/disputed, never inferred Done |
| Zero traffic, rollout claimed complete | Compare the declared success predicate, population, time and exit criteria; zero traffic alone neither overrides judgment nor proves failure |
| Conflicting evidence for one predicate | Preserve both sides, truth level, time and proposed resolution in attention/explain; only approved authority resolves judgment |
| Human override expired or contradicted | Show reason, owner, evidence and expiry; re-review the material conflict; never silently renew or overwrite |

Lower-trust evidence cannot silently reduce higher-trust risk; rules apply to shared entities before rollup, and losing evidence can never improve confidence or risk. (open: RELO-W4.2 consistent behavior across every enabled consumer)

**RVX-FR-04 — Complete, consistent recovery.** Backup declares workspace or program scope. A workspace backup covers all authoritative workspace state; a program backup covers everything needed to recover that program, including authorized, versioned shared prerequisites, but not unrelated programs: fact/reality databases, ledger, approvals, outbox intents/receipts, publications, authored configuration/context, private decision/evidence records and other non-rebuildable state. The manifest records included stores, consistency boundary, schema versions, hashes, policy/config versions, external prerequisites and excluded rebuildable artifacts with reasons. Verification proves file integrity and declared-scope completeness; a backup omitting an authoritative store is not a complete program backup. Restore runs first into an isolated destination with external dispatch disabled and never silently overwrites a live shared registry or another program. Current repository-subset capture: Tech §9.17 (`vertex backup`); protocol: Tech §9 "Run evidence release and recovery contracts"; objectives: §16.2. (open: RELO-W6.10)

**RVX-FR-05 — Honest source identity, time and coverage.** Retain native IDs and version tokens where available, actual source-event time where known and retrieval time separately, with explicit temporal confidence; missing source time stays unknown across WorkIQ, Kusto and ADO analytics. An internal content key may deduplicate but is never presented as a native provider ID; position, prompt text and retrieval time are not identity; conversation IDs are not message IDs and meeting series are not occurrences, transcripts or fragments. ID-less or summary-only results are bounded provisional candidates and cannot establish completeness, independent corroboration, authoritative chronology or action identity. Coverage records configured and attempted scope, authorization, paging/limits, discovered/hydrated/quarantined counts, checkpoints, source times and limitations; an unknown expected population yields unknown coverage, not 100%. Not-returned is not deleted. Drift in schema, identity, paging, access or rate limits makes the affected capability visibly unqualified until revalidated. WorkIQ roles remain `DEGRADED` regardless of API success; a source waiver records owner, reason and expiry but never upgrades a role to full coverage, and a launch that relies on a waiver is an advisory disposition, not a complete source profile. Contracts: Tech §10.2 (WorkIQ observation integrity, native parent attribution), Tech §13.1.1. (open: RELO-W2.3, RELO-W2.4, RELO-W2.5, RELO-W2.9, RELO-W3.1–RELO-W3.4)

Direct WorkIQ mail and calendar reads preserve native IDs and zoned source times, discard restricted evidence and report failed or incomplete reads without claiming empty success. Mail search terms are candidates, never proof of mailbox completeness; occurrence IDs never substitute for missing series IDs. Cached results count as direct evidence only when receipts record a direct read and no moved lane failed. These reads do not authorize mutations or change the pending-review gate.

**RVX-FR-06 — Contracted metric interpretation.** Every material quantitative claim (KPI, chart or prose value) resolves to a versioned definition, binding and observation with unit, dimensional grain/uniqueness, measurement window and timezone, null/empty/denominator meaning, precision, query/parameter version, quality and source evidence. First-row extraction is valid only under an explicit scalar/cardinality or deterministic-selection contract; row-count previews are diagnostics, not metric semantics. Ratios keep numerator and denominator; averages carry weights where required; percentiles are never averaged; cross-workstream overlap is deduplicated or intentionally attributed. Zero, empty, stale, partial, failed, fallback and corrected results stay distinguishable; schema/type/cardinality violations fail visibly. A definition or binding change either establishes comparability or breaks the trend visibly; a newly bound KPI never inherits an unrelated series by display name. Historical publications stay immutable; late corrections create linked restatements. Where a query declares delta evidence, a change figure requires explicit current and previous windows matching the declared window. With a declared `source_time_column`, warn on stale, future or unknown source time on the selected result. Contracts: Tech §3.6, §10.2 (bound-metric row cardinality, scalar validity, measurement windows). (open: RELO-W3.5, RELO-W3.6)

**RVX-FR-07 — One snapshot-bound program assessment.** The same authorized evidence snapshot and policy produce one deterministic `ProgramVerdict` (`src/core/program_verdict.py`) reused by every enabled report, cockpit, brief, review and escalation consumer. The assessment carries health, evidence confidence/coverage, schedule risk, completion phase, reasons, conflicts, affected milestones, owner/action asks and source references. An audience projection may omit restricted material but never recomputes a conflicting verdict; if the shared verdict itself would disclose restricted information it is withheld, and a separately authorized subset assessment carries a distinct scope/snapshot identity. Publication carries an explicit assessment/snapshot identity and data-as-of; a new gather never mutates an in-review assessment, and material changes invalidate affected approvals or require versioned re-review. (open: RELO-W2.8, RELO-W4.1, RELO-W4.2)

`vertex health explain --program <id>` is a read-only diagnostic: today's saved rating appears beside a separate proposed rating and plain reasons. Missing, disputed and unreadable evidence stays unknown; known adverse evidence is never erased by unknown evidence or a lower recorded area override. Active overrides are named only by area count and expiry; private override and note text are not displayed. The command performs no startup maintenance or writes. `--surfaces` compares the report's retained value with the shared saved rating; cockpit, brief, escalate and review are labelled as expected from that shared rating, not directly read. Status absence is a note, not a difference. This surface comparison is partial and changes no publication, gate or default rating (RELO-W4.1/W4.2).

**RVX-FR-08 — Program and milestone launch profile.** Onboarding validates objective, success criteria, accountable owners/aliases, deliverable membership, milestone exit criteria, cross-workstream dependencies, metrics, source bindings, audience and cadence through existing configuration validation (Tech §10.2 bounded config content/reference validation). Dependencies retain provider/consumer acknowledgment, required-by date, readiness evidence and breach/escalation/resolution state; date margins follow §9.16. Baseline date, current commitment, forecast and actual completion are distinct concepts; changes record evidence, actor, reason and affected dependency obligations, and re-baselining requires approval rather than rewriting history. Workstream split/merge/retirement, approved re-baselining and program closure preserve stable identity, membership validity and history; earlier rollups are not rewritten. Unknown ownership, unsupported dependency types and unresolved exit criteria stay visible; completion requires the declared exit evidence. (open: RELO-W4.9, RELO-W4.10)

**RVX-FR-09 — Consolidated review and meeting-action closure.** One logical inbox is projected from `ProgramReality.attention()` and existing triage/review records (`cockpit exceptions`, §9.28); no second writable approval store. Each item names severity/business impact, evidence-quality state, program/workstream/entity, source evidence and as-of, proposed revision, accountable reviewer, due time, current state and next safe action; unknown is labeled, never shown as green. Owner packets and draft EML requests are reused and sending stays manual. Replies are imported through approved local/export acquisition into the existing candidate review store with packet/revision binding and deduplication; a sender label is not authentication, origin-unverified replies stage as unverified proposals only, stale or ambiguous replies cannot approve, and a reply never supplies action authority. Meeting-derived actions progress source statement → proposal → owner/date review → approved intent → verified remote effect → completion evidence; repeat transcript acquisition never duplicates an action, and remote-effect verification, owner acknowledgment and business completion are distinct outcomes. Approval binds the exact revision, target and authorized actor; a changed payload or target invalidates it, and delegation must be explicit. (open: RELO-W4.5, RELO-W4.9, RELO-W4.11, RELO-W4.12; reply-trust contract RVX-D05)

**RVX-FR-10: Effectively-once approved effects.** A SharePoint magazine draft save is a draft/manual, human-run effect: one durable intent binds the confirmed human identity, target page, pin epoch, expected version, layout and exact approved payload to a short expiry, and a matching independent observation closes it. The agent may read, summarize and record; the human runs every issued write script. A failed or ambiguous save is reconciled by a fresh pin read or an explicit `approve --abandon-save`, never automatically discarded. `approve --stage release` is the only release path. An issued or downloaded script never proves execution or success. Each candidate operation is individually enabled, draft/manual or disabled; generic outbox code does not enable an operation. Only `create_task.v1` is dispatchable (`src/core/operation_capabilities.py` `OPERATION_CAPABILITIES`); ADO comment/tag/field writes and Teams/email remain draft/manual until each has a qualified receipt and reconciliation contract. An enabled external write uses the durable outbox with target identity, revision preconditions, exact approved payload/audience, expiry/revocation, deduplication scope, bounded retries, provider receipt meaning and reconciliation method (Tech §9.17.1). After an ambiguous remote outcome, reconcile or escalate; never retry blindly. An already-created work item is never recreated after local recovery. Compensation is a new approved effect, not an assumed reversal. Local effect completion means the contracted remote outcome is verified; business-obligation completion needs its own exit evidence; multi-effect workflows preserve partial outcomes. (open: RELO-W5.1–RELO-W5.10; magazine live qualification: `TODO-VERIFY`)

The W5 outbox hardening fences stale reconciliation and concurrent same-effect submissions; disabled operations refuse before provider lookup. Approval identity, evidence time, scope and workspace fencing remain distinct from recorded approver and recorder provenance. Supplied-only outbound reconciliation and compensation intent are offline: `vertex actuate reconcile-outbound --evidence <file>` never invokes a provider; Teams/email dispatch and inverse provider writes remain disabled. Live recipient and compensation qualification, and parent/child workflow wiring, remain open.

**RVX-FR-11 — Complete AI runner integration.** Structured AI features migrate through `StructuredFeatureRunner`, `DeterministicContextCompiler`, schema/semantic validation, budget reservation and release audit, one caller at a time behind the default-off `--structured-runner` flag until qualified (Tech §8, §12). A migration includes the real CLI caller, cache identity, failure handling, cost attribution and output consumer; a helper without a production caller is not completion. Context binds the approved snapshot, principal/classification and prompt/model/policy/schema versions; each feature declares its task scope, mandatory evidence and omission contract, and abstains or blocks with an evidence packet and next action when sufficient context cannot fit. Deterministic fallback keeps distinct provenance; budget exhaustion, provider outage and validation failure never return success-shaped content. Model, provider, prompt or schema changes invalidate affected qualification and cache entries; omission, abstention and correction are measured on the actual caller. The dependency proposal caller separately offers default-off model pin and owner recertification observation; these do not block dispatch. Serving model remains unknown without an explicit provider response. Local routing observation is separately gated and never supplies a response. Live holdout/outage and model qualification remain open. (open: RELO-W1.6, RELO-W1.12, RELO-W1.14)

**RVX-FR-12 — Truthful communications and history.** All output surfaces use the same assessment and metric observations; layout and wording may differ by audience, facts and limitations may not. Trend labels require actual dated observations: two publications support "since previous publication", and observation count is never elapsed weeks. Report and escalation share one dated trend calculation. Blocked drafts stay reviewable with explicit reasons but are not send-ready; recipient suppression and confirmation controls are unchanged and no automatic send exists. Published corrections reference the original publication and affected claims. Restricted source content is never copied into a broader-audience artifact because the operator can read it. (open: RELO-W4.2, RELO-W4.8)

**RVX-FR-13 — Smaller operator surface and reproducible packaging.** One documented ordinary loop uses existing command families:

| Step | Existing surface | Expected outcome |
|---|---|---|
| Initialize | `setup` / program templates | Valid program profile; unresolved bindings visible |
| Refresh | `gather`, approved `enrich` | Coverage-aware evidence batch; no silent partial success |
| Inspect | `next`, `triage`, `cockpit`, `doctor` | Prioritized exceptions with owners and safe next commands |
| Review | Section/proposal/action review | Decision bound to evidence and current revision |
| Draft | `report --dry-run`, brief/deck projections | Same assessment; explicit blocked/partial state |
| Confirm | `confirm` | Existing hard gates; single confirmed write path |
| Follow through | Action/ADO/outbox operations | Verified outcome, unresolved ambiguity or owner escalation |

Operator documentation separates edit (config, narratives, overrides), review/use (evidence, exceptions, artifacts) and managed (stores, checkpoints, history) surfaces. Administrative, migration and pilot commands are grouped away from primary help without breaking scripts; command names stay until a documented deprecation interval with compatibility delegates and usage counters (RVX-D06); overlapping setup paths resolve to one supported entry. Package resources stay separate from mutable workspace data. Editable install is the only supported installation mode; a non-editable distribution is not claimed until templates, policies and schemas are packaged and exercised. (open: RVX-D06 deprecation interval and release/schema upgrade matrix)

**RVX-FR-14 — Reproducible functional and operational evidence.** Mandatory source-to-publication workflows run from tracked synthetic fixtures in a fresh clone; private/live qualification is separate, and neither its inputs nor its results are GitHub CI artifacts. CI accepts only documented semantic warning/block exit codes, rejects traceback/import/schema crashes even when they share an exit code, tests the isolated program it creates, and reports skipped/failed counts with reasons. Performance, live-provider and fault/restore evidence have separate lanes and budgets; excluding performance tests by default requires an explicit qualified lane. (open: RELO-W0.12, RELO-W6.12)

**RVX-FR-15 — Architectural retirement with ownership.** Every touched compatibility path or duplicate implementation has a keep/extend/replace/retire disposition with callers, migration evidence and removal condition; a replacement does not close until its real caller is switched and the former path has a recorded retirement. Consolidation preserves contracts and measured behavior except explicitly approved corrections; net line reduction is not required for a justified safety fix. Existing contract-test ratchets cover semantically reviewed catch-to-default sites, fabricated event-time fallbacks, independent roots/health calculators, unmigrated AI callers, outbox bypasses and raw DB opens; baseline exceptions name symbol, reason, owner and expiry, and touched slices cannot add unsafe paths. Provenance, confirmation gates, source contracts, locks/fencing, audit, privacy, idempotency, restore tooling and meaningful regression cases stay protected until an equivalent mechanism is qualified. A module with no demonstrated production caller is wired, retained as a justified tool/contract or retired — never deleted on an import count alone. The ratchet also covers private instance constants and program-bearing module/command/credential names: behavior moves to private configuration and generic identifiers; any private denylist used to find them is never published. (open: RELO-W6.5, RELO-W6.11)

**RVX-FR-16 — Qualified recurring operations (extension; deferred).** Manual operation is the launch mode; scheduling is outside the launch profile. A future scheduled refresh requires an approved host, principal, operation scope, cadence, lease, resume semantics, off-host observer and alert owner; it never impersonates an interactive principal or widens source scope. A local heartbeat does not prove host liveness; the off-host observer and a failure-route canary precede unattended qualification. Manual cadence must still meet the decision-latency objective. (open: RELO-W3.9; RVX-D10)

**RVX-FR-17 — Authorized stakeholder self-service (extension; deferred, not started; RVX-D11 open).** A future Teams/Copilot surface may expose only existing read-only ask/explain/export operations with snapshot identity, source evidence and limitations. Authorization is enforced at request and output time; revocation invalidates cached disclosure; counts, explanations and citations must not reveal excluded material; no shared service credential bypasses the requester's scope. This extension grants no collaborative writes or automatic external actions.

**RVX-FR-18 — GitHub disclosure boundary.** Only approved generic product code, contracts, policies, schemas and deliberately synthetic examples are GitHub-eligible. PII, internal content, actual program configuration, real source/project identifiers or endpoints, operational values and decisions, source records, credentials and sensitive derivatives are forbidden on every GitHub surface — private repositories, Secrets, commit/tag metadata, branches, PRs, issues, comments, attachments, Actions logs/caches/artifacts, Pages, releases and packages. Redaction or a passing scan never grants eligibility; unknown content is private. The mandatory prevention point is before upload: outgoing commits/blobs, paths, commit/tag messages, author/committer identity, generated PR/issue text, screenshots/diagnostic bundles and package contents; ambiguity stops publication, and CI after push only detects. Candidates use explicitly approved paths, never blanket staging. Program confirm/send authority is separate from publication authority, and agent authorship grants no eligibility. Exposure response (RVX-D13, in force): contain further disclosure and replace or generalize current material; published history is not rewritten, and any history rewrite, force-push, visibility change or deletion needs separate explicit owner authorization; private findings are never quoted in a public issue or PR. Existing checker: `scripts/verify_disclosure_candidate.py` (Tech §10.2 disclosure candidate verification); classification rules: §17. (open: checker integration into local publication entry points and public CI; exact-candidate publication approval)

**RVX-FR-19 — Program homes and fleet isolation.** Each program has one home, one resolved store map and explicit edit/review/managed categories; homes follow RVX-FR-02, and shared registry/policy dependencies are declared, not described as self-contained. Program, edition, database, cache, ledger, approval, outbox/deduplication, credential-reference and artifact keys include the workspace/program/source/authorization/snapshot scope, so same-named programs in different workspaces share no state or effects. Production discovery excludes templates, sandboxes and archived programs by default; fleet and diagnostic views never disclose unauthorized names or counts. Fleet listing derives from validated `program.yaml` with no second editable registry, opening one program does not hydrate the fleet, and a failing or throttled program cannot block unrelated programs. Program-specific behavior lives in validated configuration: onboarding needs no new code, codename-bearing module or ignore entry. Multi-program readiness is claimed only after the measured operating envelope (§16) passes. (open: RELO-W6.10)

**RVX-FR-20 — Complete and correct the context-maintenance loop.** Launch reuses the existing maturity, gap, candidate, solicitation, reply and review mechanisms (§9.29; Tech §10.2 W4.11 contracts); no new stewardship store, health score or service. The launch manifest names the knowledge enabled consumers need — charter/objectives/success criteria/constraints, glossary/entities/aliases, people/roles/audiences, workstream purpose/interfaces, milestone assumptions/decisions, metric/query/source bindings and approved references/prior outcomes — each with a canonical home, steward/delegate and review/expiry/failure policy. Missing or invalid review metadata is unknown/unreviewed, never fresh; review binds actor, reviewed value/revision, evidence, time and next-due rule, and retrieval, file mtime, `doctor`, report generation or unrelated edits never renew it. Source recency stays distinct from context review; earlier maturity blockers cannot be overwritten by later stages, and changelog/snapshot files prove neither currency nor meaning. Coverage derives from the authored-state inventory plus existing schema/taxonomy; each entry has a review rule or a justified not-applicable disposition. Versioned thresholds and per-program overrides extend `freshness_policy.yaml`; malformed rules fail visibly. Templates declare required owner/review fields as unreviewed, never fake dates. The loop is detect → deduplicate/assign → solicit → review → revision-checked apply → verify resolution; draft, reply or approval alone never resolves a gap, contradiction or expiry reopens one logical gap, and controlled writes check the expected prior revision while direct editor changes are detected, validated and audited before acceptance into a pin or release. Authored config/context/policy history supports attributable diff, prior-value inspection and safe restore; a revert is a new audited revision that never restores obsolete approval or permission. (open: RELO-W4.11, RELO-W6.11)


### 9.31 SharePoint editorial-newsletter requirements

The SharePoint editorial-newsletter capability is a separate, opt-in output family. A program adopts it by supplying `edition.yaml`, item YAML and issue `plan.yaml` under `programs/<program>/magazine/`; no code or status-edition literal is required for a second configured program.

**Identity and content contract:**
- Item kinds are `story`, `practice` and `update`. `update` may carry the same optional typed `facts[]` as `story`; its `summary` renders `{{fact:<id>}}` as inline evidence and remains subject to MG-1, MG-3 and MG-4. New kinds require a typed model and tests.
- Reader-visible wording comes from item, plan and edition records. Program-specific people, URLs, palettes and labels do not enter the kernel.
- People are stored as registry entity references and must resolve; copied display names are not authoritative.
- Facts carry a typed ADO, Kusto or operator source and a locator. An operator-only fact is `reported`; `measured` requires ADO or Kusto evidence.
- The walk over reader-visible text preserves span origin: `authored`, `fact`, `reference` or `generated`.
- The title web part retains its configured topic and banner URL/alt; its banner identity also requires the site, web, list and unique GUIDs. The page itself does not require a banner, topic or custom description; SharePoint supplies its own description. Evidence labels remain gated data but are not printed, and there is no evidence footer.

**Collaboration and approval:**
- `vertex magazine packets` emits one current packet per owner and item. Packet identity binds the exact item revision, issue, placement and resolved render model.
- `vertex magazine replies add` records one reply for each code with the sender, received time, verdict and required excerpt. A stale or superseded packet cannot approve the item.
- `approve --stage save` shows the current replies to the Owner. Confirmed `yes` rows are appended to `approvals.jsonl`; rejected rows do not authorize the item. `attest` is removed.
- `about_latest` may select an update item that appears only in that group's About card. Resolution gives it an `about:<group>` placement; it is not counted in a section or the scope bar, but it still requires a current packet, reply and Owner approval through MG-2.
- A release is blocked when a placed item has no current Owner approval, contains unresolved references or violates the editorial, sensitivity, layout or evidence contract. A preview remains available with a visible blocking banner.
- Draft visibility, page access and the final audience are operator decisions. The exact typed statement `A draft on this page is visible only to its editors.` authorizes one save bundle for one pin, page version and render digest; it does not authorize publish or send.
- `approve`, `withdraw`, `intake vet` in decision mode and `send` are human-only decision commands. Agents may prepare proposals, previews and readbacks but cannot run those decisions, execute provider JavaScript, publish, send or write external state. Intake is enabled, and all intake text is untrusted data.
- `confirm` and `attest` are removed. `approve --stage release` is the only path to a newsletter archive revision and includes the cited ADO revision verification.
- Publish and send authority remain manual and separate from draft saving. The script may discard once after its own checkout and before sending or having a save request rejected, only if the last pre-save check still matches; after a save is sent or rejected it never discards. Recording a failed download closes the intent; an unrecorded failure stays open until a fresh pin read or `approve --abandon-save` reconciles it. An unchanged version label alone does not justify discard.

**Display and configuration:** Group links and static-line URLs are optional. When present, authored links remain HTTPS and may select either no text decoration or the configured SharePoint default; in-page anchors are allowed. The palette accepts optional primary text, secondary text and surface values; current secondary-text and surface rendering falls back to the established gray status pair when absent. Resolved person display names omit one trailing parenthesized qualifier; the canonical entity reference and matching registry identity remain unchanged. Fact `label_date` values render as an abbreviated month and day, for example `Oct 1`; their stored form remains an ISO date. Configured card fields, section copy and closing copy are edition data; there is no profile switch for the former generic layout.

**Feedback and health:** `editions/<id>/feedback.md` is a fixed Markdown table with date, source, request, disposition and notes. Supported dispositions are `Configuration change`, `Design change`, `Content correction` and `Declined`; declined records require a reason. The approved N6 route `vertex magazine feedback record` appends an exact record idempotently under the program lease, and `feedback list` renders the retained order. Its `vertex doctor --edition <magazine-edition> --magazine` route verifies current references, replies and Owner approvals, archive integrity, delivery receipts, metrics state and magazine/status edition-ID isolation. Exact CLI options and current availability remain owned by the generated command reference.

**Magazine gates MG-1 through MG-6:** MG-1 validates schema and references; MG-2 validates the current `yes` reply and matching Owner approval for section and `about:<group>` placements; MG-3 rejects placeholders and missing referenced facts; MG-4 validates unreferenced digits and evidence labels in authored spans; MG-5 blocks restricted items; MG-6 validates layout, section cardinality, About placement consistency, required fields, primitive compatibility and style literals. These gates are additive to the program's existing QG-4 ban-list and cannot be disabled by edition configuration. Exact evaluators and payloads are in Tech Spec §14.1a.


### 9.32 Program Context refresh exchange (`vertex context refresh`)

A requester leaves questions as files in a local synced folder, and a Program Context refresh answers them. The exchange is off until the owner turns it on in private settings.

- A refresh is complete only when every valid open request in its run has a verified complete answer. Requests that arrive later are named for the next run.
- Request text is untrusted data. It never chooses a path, command or request type, and grants no authority.
- Agents write and independently review the drafts; Vertex checks and publishes them.
- Operators can list checked, program-scoped facts and review draft citations without changing files. Citation review shows the draft text around the marker beside the checked fact's claim, date, label and source; it does not retrieve the original source passage. Missing, changed and other-program facts are visibly refused. This is not a gate or a truth endorsement, and does not match the draft wording to the claim.
- Non-goals: sending messages, changing ADO, performing actions a request asks for, AI calls inside Vertex, a scheduler or watcher, proving cloud delivery, and judging whether an answer is true.

### 9.33 Behaviour shipped on 2026-12-23

Merged and tested behaviour. Live qualification is separate.

- **Completeness:** an unknown source population is never zero and never produces a percentage or fetched-item ratio. Missing completeness records produce no report notice, but diagnostic output can show that completeness was not recorded. Diagnostics distinguish permission, target, checkpoint and quarantine; the report notice summarizes affected sources and omits checkpoint-only warnings for proven reads.
- **Search budget:** gather, REV and per-thread retrieval share one call and time budget when they run together. Unfinished queries keep partial evidence and do not count as empty results.
- **M365 path:** typed REV needs connector and WorkIQ access. Only the deprecated natural-language REV route may use its explicit CLI fallback. File hydration stays on fixtures; live reading is refused.
- **ADO:** items, revisions, comments, relations and attachment metadata have separate watermarks. Attachment content is not read.
- **Kusto:** a query can opt in to declared evidence. Local row and byte limits then apply. Missing or invalid declared source timestamps leave freshness unknown and preserve the previous watermark. Declared entity identities warn when missing or duplicated. Delta calculation requires a declared window and a matching metric and unit, but does not verify that the two values cover the same window. Undeclared queries keep their earlier behaviour.
- **Sources and health:** `vertex sources explain` reads saved runs only. `vertex health explain` never changes a published rating. Observed capture across all sources and use by every surface remain open.
- **Risk and feedback:** risk merge is a proposal and carries no merge authority. Feedback review is read-only, and evidence supplied by a caller cannot activate a policy.
- **Outbox:** a result reported absent after dispatch stays uncertain and is not a new attempt. Unknown idempotency, consistency, retry safety or rate limits never permit an automatic retry. Teams and email markers bind content, target and audience. Outbound reconciliation needs at least one intended recipient and refuses malformed evidence.
- **Compensation:** an ADO rollback may record an offline intent only when proposal, target, effect and workspace match. Inverse provider writes stay disabled.
- **Measurement:** the rolling window uses the latest eight distinct verified confirmations and reports `not_enough_data` below four. Its thresholds are proposals, not gates.
- **Requirement mapping:** an orphan work item gives an advisory warning without changing the lint result. A missing requirement traceability row or a requirement mapping without a work-item reference fails lint.

## §10 CLI Reference

### 10.1 Entry Point

```
vertex <command> [options]
```

Installed entry points: `vertex = "cli:app"` and `vx = "cli:app"` in `pyproject.toml`. Built with Typer.

The generated operator reference lives at [tests/contracts/cli_reference_snapshot.md](../tests/contracts/cli_reference_snapshot.md) and is refreshed from the live Typer command tree via `scripts/generate_cli_reference.py`. CI checks the committed reference with `--check` without rewriting it.

### 10.2 Command Summary

| Command | Purpose | Key Flags |
|---------|---------|-----------|
| `catchup` | Session-start or on-demand change sweep | `--program`, `--since`, `--no-scan` |
| `brief` | Private operator brief with staged interventions | `--program`, `--today`, `--approve`, `--dismiss` |
| `next` | Ranked next-step guidance or config-authored goal recipe | `--edition`, `--goal`, `--program` |
| `report` / `draft` | Render newsletter draft | `--edition`, `--dry-run`, `--offline`, `--reseed`, `--no-seed`, `--diff`, `--ai-review`, `--no-ai`, `--as-of`, `--format` |
| `confirm` | Archive confirmed issue | `--edition`, `--issue`, `--version`, `--choice`, `--dry-run`, `--force-gate`, `--ack-forecast`, `--untrusted`, `--reason` |
| `confirm-ready` / `confirm-preview` | Read blocker readiness / write a versioned preview | `--edition`, `--issue`, `--format`, `--force-gate` |
| `gather` | Fetch evidence from sources | `--program`, `--cadence`, `--workiq`, `--kusto`, `--icm`, `--analytics`, `--sprints`, `--pipelines`, `--dependency-scout` |
| `context refresh` | Start, check, finish or inspect a private exchange refresh; repair a damaged receipt, drop a missing request or review checked fact citations | `begin`, `check`, `finish`, `status`, `repair`, `drop`, `facts --program <id> [--check <file>...]` |
| `calibration` | Forecast and claim-extraction calibration reporting | `report`, `--program`, `--since`, `--format` |
| `reconcile` | Contradiction review across sources | `--edition`, `--refresh`, `--format`, `--dry-run` |
| `freshness` | Freshness report | `--edition`, `--since`, `--teams-format`, `--notify` |
| `triage` | Readiness checklist | `--edition` |
| `readiness` | Program readiness snapshot and offline matched-cycle evaluation | `show`, `fetch`, `study --evidence <file>` |
| `vitality` | ADO vitality scores | `--program`, `--owner`, `--workstream` |
| `diff` | Semantic diff | `--edition`, `--since` |
| `override` | Interactive risk editor | `--edition`, `--dimension` |
| `edit` | Open narrative in editor | `--edition`, `--section` |
| `evidence` | Show attribution lineage | `--edition`, `--section`, `--claim`, `--ado` |
| `doctor` | System health check | `--edition`, `--fix`, `--channels`, `--kb`, `--analytics-parity`, `--recover-confirm`, `--context`, `--fix-hints`, `--ids`, `--source-waivers` |
| `history` | Browse archive | `--edition`, `--last`, `--issue`, `--diff`, `--search`, `--semantic` |
| `index` | Local semantic index maintenance | `rebuild`, `optimize`, `--edition`, `--if-needed` |
| `review-full` | Leadership review pane | `--edition`, `--open/--no-open` |
| `review-sections show/set/clear/export` | Per-section review | `--edition`, `--section`, `--state` |
| `publish-gate` | Validate gates only | `--edition`, `--force` |
| `manifest` | Show run manifest | `--edition`, `--issue` |
| `deck-companion` | Markdown deck output | `--edition`, `--issue` |
| `meeting-close` | Transcript-to-action closure packet with local review/apply handoff; ADO provider dispatch fail-closed | `--program`, `--transcript`, `--meeting-id`, `--html`, `--teams`, `--promote-actions`, `--apply-ado` |
| `notify` | DRI freshness notification drafts; provider send fail-closed | `--edition`, `--issue`, `--channel`, `--dry-run` |
| `ask` | Program-scoped named-intent answers or advisory natural-language routing | freeform request and at least one of `--program`, `--edition` |
| `list editions/workstreams/dris` | List configured resources | `--edition` |
| `setup` | Conversational AI-assisted onboarding concierge | `--from-description`, `--demo`, `--preview`, `--auto`, `--manual`, `--resume`, `--update`, `--dry-run` |
| `onboard` | Interactive form wizard (power-user path) | `--edition`, `--update`, `--ai` |
| `backfill` | Historical newsletter extraction | `--edition`, `--source`, `--since` |
| `summarize` | Rolling AI summaries | `--program`, `--reset`, `--workstream` |
| `prep` | Meeting prep brief | `--edition` |
| `owner-pack` | Per-owner remediation packet | `--program`, `--owner` |
| `salience` | Inspect or reset author salience state | `show`, `reset`, `--program` |
| `trust` | Trust and autonomy calibration reporting | `--program`, `--slice`, `--action`, `--format` |
| `archive-journals` | Archive old journal files | `--program`, `--before` |
| `audit` | Journal and workflow audit reporting | `--program`, `--from`, `--to`, `--format` |
| `backup` | Backup snapshot creation and verification | `--to`, `--verify`, `--format` |
| `fleet` | Cross-program fleet health and dependency status; includes context health columns: `context_maturity_level` (L0–L4), `context_invariant_errors` (error count), `context_stale_file_count` | `--format` |
| `status` | Current edition or program status surface | `--edition`, `--format` |
| `escalate` | Rule-based escalation draft generation; provider send fail-closed | `--edition`, `--decision-ask`, `--dry-run`, `--channel`, `--format` |
| `nudge` | Full-hygiene heat-map EML **draft** dispatch (`X-Unsent: 1`, never sent) — generates one audience-governed nudge draft from per-edition `full_hygiene` config; EML written to `programs/<prog>/nudge/drafts/{run_id}.eml`; `FullHygieneRow` covers QG-1 (stale_business_days), QG-9 (is_overdue), and QG-24 (has_risk_assessment) natively; milestone-backed deadlines and `[Action DUE …]` subject context resolve via `ProgramReality`; audience policy is enforced before draft creation; `--approve-draft` persists operator approval for approval-gated recipient changes; cooldown is anchored to the attested/imported send record created by `--mark-sent` / `--import-sent`, not to draft generation; nudge state is schema 1.2 and publication index is schema 1.1; run audited to `nudge/nudge_audit.jsonl`; M365/DPA approval is NOT required (nudge is ADO hygiene outreach, not M365 content extraction) | `--program`, `--dry-run`, `--approve-draft`, `--mark-sent`, `--import-sent`, `--sent-at`, `--list-drafts`, `--stale-a`, `--stale-b`, `--stale-c` (deprecated shim) |
| `dependencies` | Infer and review dependency proposals | `--program`, `accept`, `dismiss`, `--format` |
| `watch` | Poll ready signal sources in a foreground monitoring loop | `--program`, `--interval`, `--source`, `--cadence` |
| `synthesize` | Edition-scoped AI synthesis and proposal generation | `--edition`, `--issue`, `--dry-run` |
| `propose` | Generate section revision proposals from current narrative context and fresh evidence; prior narrative text is seeded only for editions that opt in | `--edition`, `--issue`, `--dry-run`, `--offline`, `--ai`, `--no-ai` |
| `review-proposals` | Render read-only proposal review HTML for pending section revisions or resolved proposal history | `--edition`, `--issue`, `--section`, `--resolved-only`, `--open/--no-open` |
| `apply-proposals` | Accept, reject, bulk-accept, undo, or interactively modify/apply section revision proposals | `--edition`, `--issue`, `--accept`, `--accept-modified`, `--reject`, `--accept-all`, `--interactive`, `--undo`, `--yes`, `--dry-run` |
| `actions` | Action register management with grouped meeting-close summaries and reviewed-batch handoff; ADO provider dispatch fail-closed | `list`, `review`, `add`, `resolve`, `--program`, `--format`, `--apply-ado` |
| `risks` | Risk register management | `list`, `add`, `review`, `resolve`, `--program`, `--format` |
| `milestones` | Milestone health and authoring workflows | `list`, `assess`, `update`, `--program`, `--format` |
| `decisions` | Decision register management | `list`, `add`, `resolve`, `aging`, `nudge`, `governance show`, `governance edit`, `--program`, `--format` |
| `assumptions` | Assumption register management | `list`, `add`, `validate`, `--program`, `--format` |
| `bridge-status` | Continuation bridge graduation metrics | `--edition`, `--graduate`, `--format` |
| `maturity-check` | L0-L4 maturity precondition reporting | `--edition`, `--format` |
| `config` | Governed program-config inspection, schema validation, migration, and mutation | `get`, `set`, `validate`, `migrate`, `--program`, `--edition`, `--format`, `--dry-run` |
| `policy` | Promote learned local approval policy into active rules | `promote`, `--program`, `--rule`, `--dry-run` |
| `audit archive` | Archive autonomy-audit history by explicit cutoff date or configured retention window | `--program`, `--before`, `--retention`, `--format` |
| `migrate` | Storage migration preview or execution; analytics rebuild cannot be combined with `--dry-run` | `--program`, `--to`, `--rebuild-analytics`, `--dry-run` |
| `probe-ado` | ADO connectivity probe | |
| `ado status` | ADO coverage report | `--program` |
| `ado propose` | Internal/test-only ADO proposal generation; not operator-advertised while apply is unqualified | `--program`, `--type`, `--edition`, `--issue` |
| `ado apply` | Fail-closed qualification/refusal seam; no provider call | `--proposal`, `--yes` |
| `ado reconcile` | Vertex vs. ADO state comparison | `--program` |
| `signals` | List pending signals with review-state and confidence visibility | `--program`, `--format` |
| `signals review` | Interactive signal review with confidence-preserving prompts | `--program`, `--reviewer` |
| `signals add` | Manual signal entry | `--program`, `--workstream`, `--ref` |
| `signals link` | Link correlated signals | `--signal`, `--thread` |
| `registry list` | List M365 registry artifacts (bridges to UIL when `channel_registry.sqlite3` present); emits deprecation warning when routing to UIL | `--program`, `--source auto|yaml|uil`, `--format` |
| `registry confirm/reject/promote/reassign` | Governance operations on M365 registry; dual-writes to UIL when `channel_registry.sqlite3` present; emits deprecation warning | `--program`, `--series-id`, `--thread-id` |
| `integration show` | UIL channel registry status | `--program`, `--channel`, `--provider-instance-id` |
| `integration discover` | Run UIL discovery, write registry, update gather_state | `--program`, `--channel`, `--dry-run` |
| `integration list` | List UIL registrations with status/workstream/channel filters | `--program`, `--channel`, `--status`, `--workstream`, `--format` |
| `integration confirm/suppress/promote/reassign/signal-yield` | UIL governance operations | `--program`, `--channel`, `--ref-id`, `--alias`, `--note` |
| `integration candidates` | Review persisted source-discovery candidates with queue filters | `--program`, `--requires-decision`, `--status`, `--workstream`, `--source-type`, `--json` |
| `integration candidate-accept/reject/reassign/candidate-clear-rejection` | Govern source-candidate lifecycle and reversible rejection windows | `--program`, `--pm-alias`, `--reason`, `--workstream`, `--intent-id` |
| `integration intent-suppress/retire/intent-clear-suppression/intent-reopen` | Govern declared source intents without silently editing authored config | `--program`, `--workstream`, `--kind`, `--name`, `--pm-alias`, `--reason` |
| `integration seed-id` | Manually attach a durable meeting/chat/email ID when autonomous discovery is exhausted | `--program`, `--intent-id`, `--ref-id`, `--pm-alias`, `--reason` |
| `integration explain-source` | Explain one source end to end: intent status, attempts, candidates, decisions, and next action | `--program`, `--intent-id`, `--ref-id`, `--ref-kind` |
| `integration schema-migrate` | Idempotent UIL schema migration | `--program`, `--force` |
| `integration prune` | Prune retired/suppressed/expired UIL registrations | `--program`, `--channel`, `--before`, `--dry-run` |
| `integration migrate` | Migrate `m365_registry.yaml` into UIL Teams channel | `--program`, `--dry-run` |
| `integration report` | UIL channel health report with delta history | `--program`, `--channel` |
| `integration feedback` | Show UIL registry feedback event history | `--program`, `--channel` |
| `integration health` | UIL channel health summary across all channels | `--program` |
| `claims` | List open claims/asks | `--program` |
| `claims resolve` | Resolve a claim | `--id`, `--status`, `--note` |
| `kb changelog` | KB change history | `--program`, `--since` |
| `kb update` | AI-assisted KB correction | `--program`, `--apply` |
| `hints` | Narrative delta hints — review, accept, reject, or modify proposed workstream narrative improvements | `--edition`, `--issue`, `--workstream`, `--accept`, `--reject`, `--modify`, `--dry-run` |
| `facts export/import/rebuild` | Program Fact Store backup, export, and rebuild — serialize the fact store to JSON, ingest a JSON dump, or re-persist canonical authored-state from program YAML/JSONL | `--program`, `--path` |
| `facts parity-check` | Compare fact-store families against legacy YAML/JSONL sidecars and report parity ratio per family | `--program` |
| `facts dual-read-log` | Run N parity-check cycles and append one JSONL record per cycle to `fact_store_parity_log.jsonl`; exit 0 only when every cycle passes | `--program`, `--cycles`, `--interval`, `--quarantine/--no-quarantine` |
| `facts pin-snapshot` | Pin the current fact snapshot to a confirmed issue; returns a `pin_id` | `--program`, `--issue-number` |
| `facts detect-drift` | List fact revisions recorded after a pinned snapshot; exit 0 on no drift, exit 2 on drift | `--program`, `--snapshot-id` |
| `connectors poll` | Poll read-only non-ADO external dependency connectors (SharePoint Lists, GitHub Issues) and persist `ExternalDependency` snapshots | `--program`, `--dry-run` |
| `ledger write` | Write a single typed ledger event to the program event log | `--program`, `--event-type`, `--occurred-at`, `--payload`, `--actor` |
| `ledger correct` | Append a correction supersession event for a previously written event | `--program`, `--event-id`, `--field`, `--value`, `--actor` |
| `ledger triage list/approve/edit/reject/skip` | Govern staged discovery candidates through the a/e/r/s lifecycle | `--program`, `--status`, `--batch-id`, `--actor` |
| `ledger status` | Operator dashboard: event counts by type/confidence, pending/active queue sizes, triage metrics, field-lock counts, batch progress, verify status | `--program`, `--format` |
| `ledger history` | Browse ledger event history with filters by type, date, entity, or confidence | `--program`, `--event-type`, `--entity`, `--since`, `--until`, `--format` |
| `ledger replay` | Rebuild the current projection from the authoritative event log | `--program`, `--as-of`, `--dry-run` |
| `ledger verify` | Hash-chain and projection integrity check; redaction-aware | `--program`, `--deep`, `--persist` |
| `ledger export/import` | JSONL export/import for archival, migration, or cross-program replication | `--program`, `--since`, `--output` |
| `ledger gaps` | Surface acknowledged/unacknowledged coverage gaps from discovery runs | `--program`, `--unacknowledged`, `--format` |
| `ledger backfill` | Staged batch ingest from historical artifacts (LT decks, newsletters, Artha KB); enforces QG-DM-9 acceptance criteria | `--program`, `--source`, `--batch-id`, `--dry-run`, `--quarantine-batch` |
| `ledger redact` | Compliance redaction: scrub a specific event payload and register the redaction in `.redactions.jsonl` | `--program`, `--event-id`, `--reason`, `--actor`, `--scrub-field` |
| `ledger redact-vault` | Cascade-redact: delete an evidence vault entry and redact all referencing events | `--program`, `--vault-hash`, `--reason`, `--actor` |
| `discover candidates` | Run discovery pipelines (AI extractors + M365 connectors) and stage output as ledger candidates; `--source prose_extract` targets EML/HTML/PDF newsletters and PPTX LT decks using 4-wave prose extraction (W1=phase/scope/workstream, W2=same, W3=commitment/assumption/dependency/incident, W4=KPI/knowledge) | `--program`, `--source`, `--since`, `--dry-run`, `--connector`, `--source-dir <dir>`, `--wave 1|2|3|4` |
| `knowledge ingest` | Ingest knowledge documents into the content-addressed vault and extract claim candidates | `--program`, `--path`, `--dry-run` |
| `knowledge extract` | AI-assisted extraction of KnowledgeClaims from a vault document | `--program`, `--vault-hash`, `--dry-run` |
| `knowledge triage list/review/renew/approve/edit/reject/skip/verify-resolution/history` | Govern extracted knowledge claims through review, a/e/r/s decision, verified resolution and retained history; review-gated candidates require explicit program authority and review expiry | `--program`, `--candidate`, `--actor`, `--valid-until`, `--reason`, `--format` |
| `knowledge context` | Show the resolved knowledge context for a program at a given time | `--program`, `--as-of`, `--scope`, `--format` |
| `rollback` | Restore program stores from a checkpoint snapshot taken before a fact-layer promotion; `--drill` runs a side-effect-free sandbox simulation and records an `s7a_rollback_drill` proof entry | `--edition`, `--to`, `--drill`, `--archetype`, `--notes`, `--dry-run` |

### 10.3 Top-Level Flags

- **`--skip-issue --reason <text>`** — record next issue as intentionally skipped in the archive index. No draft generated; skip reason archived.

### 10.4 Output Conventions

- **Exit codes:** 0 = clean, 2 = warnings, 3 = blocks, 4 = corruption
- **`--dry-run`** = produce output artifacts but no archive writes, no external sends
- **Terminal output:** one line per stage, quiet by default (`--verbose`/`--debug`)
- **Color:** terminal only; stripped when piped
- **Browser open:** `--dry-run` auto-opens HTML in browser; `--no-open` suppresses

---

## §11 AI Layer

### 11.1 Architecture

Zone B (`src/ai/`) — 16 content modules, 3 safety modules, 9 prompt templates. All AI features are opt-in (`ai.enabled: true` in program config). When disabled, the pipeline produces deterministic output with no AI calls.

### 11.2 Safety Pipeline (`src/ai/_pipeline.py`)

All AI-generated text passes through a mandatory 4-stage pipeline (`process_generated_text`) before reaching any output surface. **Enforcement is mandatory:** every generation path in `src/ai/` must call `process_generated_text`; direct inline safety checks (`scan_text` + `InjectionDetector`) outside this wrapper are forbidden and enforced by contract test.

1. **PII scrubbing** — strip emails (non-MS filtered), phones, SSNs
2. **Injection detection** — regex patterns for prompt injection phrases, delimiters, base64, data URIs, webhooks
3. **Causality sanitization** — rewrite causal claims ("caused by" → "observed with")
4. **Grounding** — every sentence must cite an allowed work item; uncitable sentences removed

### 11.3 Content Generation

| Module | Purpose | Output |
|--------|---------|--------|
| `blurb_generator.py` | Per-workstream newsletter blurbs from deltas/evidence | ≤4 sentences, ≤90 words, delta-first |
| `exec_summary_drafter.py` | Executive summary from ranked changes | ≤150 words (Archetype A) |
| `summary_generator.py` | Rolling workstream summaries from approved signals | <500 words per workstream |
| `anticipation_engine.py` | Predicted leadership questions per reader persona | ≤5 questions with suggested responses |

### 11.4 Review & Learning

| Module | Purpose |
|--------|---------|
| `draft_reviewer.py` | Pre-publish advisory: data gaps, cross-issue flags, structural issues |
| `governed_feedback_lifecycle.py` | Stores approved typed feedback and versioned offline proposal/evaluation/approval/rollback state; legacy edit-pattern readers are forensic compatibility only |

### 11.5 Routing & Onboarding

| Module | Purpose |
|--------|---------|
| `intent_router.py` | Natural-language → CLI command mapping |
| `onboard_assistant.py` | AI-suggested scorecards, dimensions, writing style during onboard |
| `backfill_extractor.py` | Structured extraction from historical newsletters |

### 11.6 Cost Management

- **Budgets:** `ai.budget_usd_per_run` bounds the run and
  `ai.budget_usd_per_feature` bounds each feature; the feature value inherits the
  run value when omitted and admission enforces the stricter bound
- **Cost guard:** `CostGuard` tracks spend per edition, enforces ceiling
- **Context budget:** Token-budget management truncates dated updates/comments to fit LLM windows
- **LLM trace:** Every AI call logged to JSONL with tokens, latency, cost

### 11.7 Feature Policy (`ai_policy.yaml`)

`vertex/policies/ai_policy.yaml` carries per-feature configuration for all named AI features:
- **`max_tokens`, `temperature`, `model_tier`** — per-feature generation parameters
- **`frontier_eligible`** — **real operator kill switch** enforced at deployment-resolution time
  (`deployment_fallback.py::resolve_ai_deployments_for_feature`). When `False`, the function
  returns `()` regardless of configured deployments, forcing the feature onto its deterministic
  fallback path before any client is constructed or any token is spent.
- **AI proposal TTL:** `AI_PROPOSAL_TTL_DAYS = 14` constant in `src/core/ai_proposal_store.py`
  governs proposal expiry (GC sets status → `EXPIRED`) and `doctor --ai-proposals` reporting.
  The synthesize call site defaults to this constant; changing to 7d or 21d is a one-line change.

---

## §12 M365 Integration Layer

### 12.1 Architecture

Zone C (`src/m365/`) — 52 modules. External I/O only: writes to journal (via gather), reads from M365 services.

**UIL Migration (Teams channel):** The M365 registry (`m365_registry.yaml`) is being migrated to the UIL `teams` channel. `vertex integration migrate` performs a dry-run or live migration of all `M365RegistryArtifact` entries (preserving confidence, pm_confirmed, promoted, signal_yield, display_name, workstream bindings, and all `M365RoutingFeedbackEvent` history). Phase 6a ran successfully (4 artifacts migrated for Acme). Once a Teams-channel parity gate is passed, `m365_registry.yaml` becomes a read-only backup and Zone C Teams lookup is replaced by UIL registry reads. The migration design is archived at `.archive/specs/unify.md`.

### 12.2 Agency Bridge

`AgencyBridge` wraps a subprocess CLI for MCP tool invocation. Supports:
- ADO tools: `get_work_items`, `get_revisions`
- WorkIQ tools: `ask_work_iq` (NL reasoning); `search_emails`, `search_teams`, `get_meetings`, `get_transcript` (typed fallbacks - uncertain availability, fail-silently if absent); direct `fetch` for gather mail and calendar evidence (§12.5.1).
- Probe: validates CLI availability and capabilities

For Acme maturity workflows, WorkIQ queries are now generated per workstream from `workstreams.yaml -> signal_sources.workiq_keywords` and `workiq_exclude_keywords`, with program-level M365 prompt defaults retained as a compatibility fallback.

### 12.3 Service Clients

| Client | Service | Via |
|--------|---------|-----|
| `GraphMailClient` | Email search | Legacy WorkIQ NL/typed fallback; gather uses direct `fetch` |
| `GraphCalendarClient` | Calendar search | Legacy WorkIQ NL/typed fallback; gather uses direct `fetch` |
| `TeamsReader` | Teams message search | WorkIQ `ask_work_iq` NL only (no typed fallback) |
| `TranscriptReader` | Meeting transcripts | WorkIQ `ask_work_iq` NL primary + `get_transcript` typed fallback |
| `GraphSendClient` | Unqualified outbound adapter shape | Graph email send fails closed before provider access; local EML is operational |

Note: `bluebird` (`agency mcp bluebird`) is an ADO/code-search MCP only — it has no access to personal M365 data. All personal data tools (email, calendar, Teams, transcripts) route through `workiq`. In the Microsoft corp tenant, direct Graph API access (`Mail.Read`, `Calendars.Read`, `ChatMessage.Read`) requires tenant-admin pre-consent and is blocked for delegated-auth flows; `workiq.exe` is the sanctioned pre-approved path.

### 12.4 ADO Writer

`ADOWriter` retains proposal/admission evidence and the single-writer boundary for future qualified ADO operations. Current comment, tag and field apply paths make zero provider calls:
- Reads proposal manifest → locks manifest file → re-fetches live work item state before each write
- Validates the requested operation and refuses every comment/tag/field action as unqualified
- Future qualified comment paths retain duplicate-comment detection
- Records `refused_unqualified` locally and updates per-entry evidence without inventing a provider effect
- A genuinely applied qualified write is logged as a `vertex/ado_update` journal signal

After an operation is separately qualified, its manifest binding, revision check, provider effect, receipt and journal signal must all pass RVX-FR-10 before this wording may describe an applied live write.

### 12.5 Enricher

`M365Enricher` orchestrates mail/calendar/Teams/transcript metadata collection per workstream, mapping findings onto work items as non-ADO evidence for the reviewer pane.

### 12.5.1 WorkIQ Retrieval Requirements

- **FR-WIQ-1 - Safe default:** broad mailbox discovery defaults to `legacy_nl`; structured enumeration is an explicit program or workstream policy and can be rolled back without migration. Gather's moved mail and calendar lanes use direct read-only fetch instead of question-route fallback.
- **FR-WIQ-2 — Deterministic requests:** structured discovery uses an absolute date window, a bounded result count, and byte-identical prompts across configured union repetitions.
- **FR-WIQ-3 — Fail-closed intake:** Vertex accepts only bounded records with a usable durable or deterministic preview identity, an ISO-8601 timestamp inside the requested window, no terminal-control content, and either no URL or an allowlisted Outlook URL. Invalid records never become signals.
- **FR-WIQ-4 — Resilient recall:** qualified programs may union one to five uncached repetitions; semantic deduplication prevents repeated messages from multiplying review debt.
- **FR-WIQ-5 - Governed evidence:** structured enumeration creates scrubbed, preview-only Stage-A signals. Body extraction remains review-gated and must not persist rich M365 content without credential scanning, privacy enforcement, source-specific approval, and grounding provenance. Mail with an unverified label remains pending and is excluded from action and decision extraction, with or without AI, unless a person has approved it; a later approval does not rerun extraction. An extraction warning names `not configured` for setup failures or `failed` for extraction failures without provider text.
- **FR-WIQ-6 — Promotion gate:** structured discovery becomes a platform default only after representative multi-program yield and relevance validation, an evidence-aging or auto-review policy for pending signals, and completion of the governed body-evidence safeguards.
- **FR-WIQ-7 — Private qualification:** live subjects, senders, permalinks, quotes, mailbox identity, and row-level relevance judgments remain in ignored/restricted operator storage. Repository fixtures must be synthetic or irreversibly sanitized.

### 12.6 M365 Route Promotion & Autonomous Discovery

Vertex treats discovered M365 routes as governed candidates, not auto-trusted configuration.

- `workstreams.yaml -> signal_sources` is discovery intent, not durable source truth. Resolved bindings, candidate evidence, and negative discovery results live in UIL state (`source_intents`, `source_candidates`, `candidate_intent_matches`, `discovery_attempts`) inside `channel_registry.sqlite3`.
- `vertex gather --workiq` continuously attempts durable-ID resolution for declared meeting/chat/email intents through WorkIQ-backed Teams, mail, calendar, and transcript discovery. Unique high-confidence single matches are auto-resolved into UIL registrations immediately; ambiguous or lower-confidence matches remain pending for PM review.
- Auto-resolution is bounded and auditable. Gather suppresses recently rejected candidates for 60 days and records `stale_plan` instead of writing when a PM/operator decision changes an intent's `decision_version` mid-plan.
- `vertex integration candidates`, `candidate-*`, `intent-*`, `seed-id`, and `explain-source` form the governed operator loop for the remainder, so PMs only need to copy opaque IDs when autonomous discovery is exhausted.
- `vertex doctor --operator-gates` classifies remaining discovery debt into six actionable categories: `auto-resolvable`, `pm-decision-required`, `operator-seed-required`, `auth-admin-required`, `source-absent`, and `config-mismatch`.
- `vertex gather --workiq` refreshes `m365_registry.yaml`, updates rolling `signal_yield_last_3`, and surfaces promotion-ready or promotion-blocked artifacts in terminal output and `gather_state.json`.
- `vertex doctor` exposes the same state through `M365 Registry Review` and `M365 Registry Promotion` checks so operators can see whether artifacts are ready for current promotion, blocked by recent rejection, blocked by missing `series_id` / `thread_id`, or blocked by insufficient recent signal yield.
- `vertex registry promote <artifact_id> --program <id>` is the governed promotion path into `workstreams.yaml` signal sources. Promotion is allowed only when the artifact has the required durable identifier, enough recent signal yield, and either PM confirmation or earned high-confidence auto-promotion eligibility.
- High-confidence auto-promotion eligibility is bounded: email threads and chat/channel artifacts must sustain a confidence streak plus sufficient recent signal yield before promotion can proceed without a prior PM confirm event.
- Promotion is auditable and reversible. Feedback actions such as confirm, reject, rename, reassign, and ID attachment are persisted in routing-feedback history and are respected by later promotion decisions.

### 12.7 REV — Program-Context Intelligence Pipeline

REV is Vertex's **M365 collaboration arm of program-context intelligence**. It converts the standing "gather --workiq refresh is ineffective / newsletters need dozens of manual iterations" problem into a governed, measurable pipeline: **Plan → Enumerate → Resolve identity → Hydrate → Vault → Extract → Verify → PENDING triage**.

#### 12.7.1 Purpose and scope

REV re-bases M365 discovery on delegated, deterministic Graph API surfaces so that each refresh enumerates relevant and changed items, hydrates and vaults full content, extracts schema-valid grounded facts, and surfaces a small, high-confidence review queue — while honestly reporting what it could not see. Every fact enters PENDING, carries vault-backed evidence, and only accepted, verified facts reach drafting. The existing approval gate, single-write path, zone boundary, and PII scrubber are unchanged.

**Phase 1 walking skeleton (implemented):** mail only — local `.eml` export import (`EmlEnumerator` enumeration + `EmlHydrator` MIME hydration; 3-directory inbox→claimed→processed atomicity) + prose extraction + two-stage vault + PENDING staging + verification-at-intake + triage → projection. **Graph API delegated scopes (`Mail.Read` etc.) are permanently blocked by Microsoft IT policy** (ADR-008) — there is no consent path; local desktop export is the production ingestion path.

**Phase 2 (implemented):** LLM extractor (`LLMRevExtractor`, `--extractor llm`) + judge harness (`judge_extractions()`); quality-floor gate (G-xtract-prec ≥80%, G-accept-prec ≥85%, per-type recall ≥50%, Cohen's kappa ≥0.70); corpus export (PII-scrubbed backup bundle); extraction + judge caches (90d TTL + LRU-500); pre-commit hook; gap-fill loop driver (`_drive_gap_lifecycle`); processed-dir rotation; local-import health telemetry in `doctor --rev-health`.

**Phase 3 multi-surface (implemented, 2026-06-24):** calendar `.ics` events via `IcsEnumerator`+`IcsHydrator` (`icalendar>=5.0`; SEQUENCE-highest VEVENT wins; RRULE expansion ≤52; cancellation; organizer CN only — no `mailto:` per OA-9 privacy); SharePoint/local docs via `LocalFileEnumerator`+`LocalFileHydrator` (`python-docx>=1.1`; VBA macro denial; `pypdf` PDF text extraction; `pdf_no_text` quarantine). Teams export **BLOCKED** pending enterprise ZIP format feasibility spike (P3-2a).

**RELO W2/W3 local acceptance:** `vertex rev run` now keeps exact native/cursor/tombstone/occurrence semantics through bounded restarts. Records rejected for identity or source time remain diagnostics only; a successful valid empty response is not mailbox completeness, and nullable chronology is retained only for independently admitted evidence. SharePoint fixture acquisition records ACL/deletion state plus version/offset provenance and is restart-safe. These mechanisms do not grant live provider access or certify population coverage.

#### 12.7.2 Functional requirements (FR-PCI-1..13)

| ID | Requirement | Status |
|---|---|---|
| **FR-PCI-1** | Entity-specific Query Planner: context-derived KQL compilers for Message/Event/Teams/SharePoint/NL | ✅ Implemented (`src/core/rev/query_planner.py`) |
| **FR-PCI-2** | CandidateEnumerator: `CollectionSearchEnumerator` (Phase-1 mail default) + `SearchApiEnumerator`/`SearchHitLocator` (secondary) | ✅ Implemented (`src/m365/rev/enumerators.py`) |
| **FR-PCI-3** | Canonical Identity: three-stage `HydrationLocator → CanonicalItemIdentity → SourceRouteIdentity` via `ItemToRouteBinder`; ImmutableId at hydration GET | ✅ Implemented (`src/core/rev/identity.py`) |
| **FR-PCI-4** | ChangeFeed/delta: folder-scoped mail delta, calendarView delta, SharePoint driveItem delta; sync-state TTL/LRU eviction | ✅ Implemented as operator-gated stubs (`src/m365/rev/change_feeds.py`, `src/core/rev/sync_state.py`) |
| **FR-PCI-5** | ContentHydrator + normalize + chunk + cache: mail hydration ladder (`uniqueBody → body → conversation → attachment`); 500-char overlap; stable chunk IDs | ✅ Implemented (`src/m365/rev/hydrator.py`, `src/core/rev/normalizer.py`) |
| **FR-PCI-6** | Two-stage evidence lifecycle: Stage 1 ephemeral (retrieve → Prompt-Shield-scan → privacy gate) → Stage 2 persist (vault admitted excerpts only, `EvidenceRef` tuple) | ✅ Implemented (`src/core/ledger/rev_evidence.py`, `src/core/rev/privacy.py`, `src/core/rev/prompt_shields.py`) |
| **FR-PCI-7** | Chunked Structured Extraction: `DeterministicRevExtractor` (regex event markers + `EvidenceSpan` codepoint spans); LLM probe + `json_object` fallback deferred to live P0 | ✅ Implemented (`src/ai/rev/extractor.py`) |
| **FR-PCI-8** | Layered Verification + append-only `VerificationAssertion`: quote/span + entity/date/value deterministic checks; `triage approve` rejects unless `source_verified` / `human_verified`; effective state derived from assertions (QG-DM-2 preserved) | ✅ Implemented (`src/ai/rev/verification.py`, `src/core/ledger/verification_assertions.py`, `src/commands/ledger.py`) |
| **FR-PCI-9** | Capability-port framework + multi-budget governor + durable run-state machine: per-dimension budgets (search/bytes/chunks/tokens/spend/wall-clock); `enumerated → hydration_required → excerpts_vaulted → candidate_staged → candidate_verified → accepted`; quiet-lane early exit | ✅ Implemented (`src/core/rev/governor.py`, `src/core/rev/run_state.py`, `src/core/rev/pipeline.py`) |
| **FR-PCI-10** | Copilot Retrieval semantic chunks (license-gated) | ⏳ Deferred to RV-S1(f) |
| **FR-PCI-11** | NL/A2A fuzzy fallback: existing `AgencyBridge.ask_workiq` is NL fallback; A2A spike-gated (RV-S1-A2A) | ⏳ A2A deferred; NL fallback active |
| **FR-PCI-12** | Split measurement: `doctor --rev-health` reports G-enum (categorical), G-schema, G-processed, verification distribution, legacy_unverified count, hydration fallback rate, pending queue age | ✅ Implemented (`src/core/rev/health.py`, `src/commands/doctor.py`) |
| **FR-PCI-13** | Coverage maturity + gap lifecycle: `GapStatus` (open/filling/resolved/reopened), `ContextGapRecord` with transition log, `CoverageMaturity`; active gap-fill loop deferred (OS-7) | ✅ Implemented (`src/core/ledger/gap_lifecycle.py`) |

#### 12.7.3 Config — capability profiles

```yaml
m365:
  retrieval:
    profile: legacy_nl | search_hydrate | rev_verified   # default: legacy_nl (backward-compat)
    auth_scope_tier: personal_comms_mail                  # Phase 1: Mail.Read only
    fallback_policy: fail_visible                         # no silent NL degrade
    evidence_policy: excerpt_vaulted                      # required for rev_verified
    budgets:
      max_search_requests_total_per_cycle: 60
      max_hydrated_bytes_per_cycle: 10_485_760
      max_wall_clock_seconds: 600
```

Config rejects unsupported combinations (e.g. `rev_verified + metadata_only`) and surfaces degraded operation prominently. **Default is `legacy_nl`** (no change for existing programs).

#### 12.7.4 CLI surfaces

- **`vertex rev run --program <id> --mailbox <upn> [--eml-inbox <local-path> | --mock-fixture <path>]`** — runs one REV retrieval cycle and stages candidates in PENDING. The production ingestion path is local export import (`--eml-inbox` processes `.eml`/`.ics`/`.docx`/`.pdf` files via the respective Zone C enumerators; 3-dir atomicity inbox→claimed→processed); Graph consent is **permanently blocked by Microsoft IT policy** (ADR-008). `--mock-fixture` exercises the full pipeline with no live data.
- **`vertex doctor --rev-health [--rev-program <id>]`** — reports REV subsystem health: enumeration-completion distribution, run-state counts, verification-assertion distribution, evidence-vault retention state, Prompt-Shields mode, hydration fallback rate, `legacy_unverified` count, inbox staleness, and quarantine telemetry.
- **`vertex rev rotate-processed --program <id>`** — housekeeping: moves stale/surplus files from `processed/` → `processed/archive/` (>90 days mtime or >500 files). Auto-fires best-effort at cycle end.
- **`vertex rev export-corpus --program <id> --output <path> [--include-vault]`** — exports a PII-scrubbed backup bundle (candidates, triage decisions, labeled corpus, optional vault excerpts). Direct identifiers are hash-redacted; display names preserved.

#### 12.7.5 Evidence and verification contracts

- **RV-E1** (no M365 candidate without evidence): every M365+AI-extracted `CandidateEvent` must carry `evidence_refs: tuple[EvidenceRef, ...]` (≥1) and each ref must have a `vault_hash` (QG-DM-8). Backward-compatible readers parse old records without `evidence_refs` as `evidence_refs=()`.
- **RV-VP1** (verification at intake): `triage approve` rejects unless the effective verification state is `source_verified` (non-material) or `human_verified` (material). `project_program_events()` never projects an unverified event (QG-DM-2 preserved). Verification is recorded as append-only `VerificationAssertion` ledger records; effective state is derived, never mutated.
- **RV-V1** (quote/span verifier): `check_quote_span` verifies `canonical_text[start:end] == excerpt_text`; a seeded fabricated fact is blocked before `triage approve`.
- **RV-A1** (PENDING never drafts): existing drafting invariant — candidates pending triage are not projected; `project_program_events()` projects only accepted events.

#### 12.7.6 Three-workflow separation (no shared state)

| Workflow | State type | Store | Promotion gate |
|---|---|---|---|
| **A — Source discovery** | `SourceCandidateStatus` | `m365_registry_store.py` | §13.5 (durable id + yield ≥3 + no rejection) |
| **B — Signal discovery** | `SignalReviewStatus` | `signal_review.py` | FR-SG-38 auto-approval |
| **C — Fact discovery (REV)** | `CandidateDecisionRecord` | `candidate_store.py` + `ledger.py` | `triage approve` (verification precondition) |

FR-SG-38 governs Workflow B only. Workflow C uses ledger triage exclusively. Shared identity (from Workflow A `SourceRouteIdentity`) is read-only input to Workflow C; state machines never merge.

**Context reply origin:** A locally imported context-gap reply remains unverified until an explicitly authorized operator independently verifies its origin. Retain exact source/proposal binding and an append-only attestation; source/payload drift or revoked verifier authority prevents subsequent acceptance. Origin verification does not approve the proposed change, authenticate the sender through the mail provider, renew context review, resolve the gap or authorize a registry write/send. Hashless legacy replies remain unverified. See Technical Specification's explicit reply-origin verification contract.

#### 12.7.7 Operator-gated items

- **P0 / RV-S1**: ~~live consent (`Mail.Read` minimum; per-capability gates for Calendar/Teams-Chat/Teams-Channel/SharePoint/Content-Safety/A2A)~~ — **WITHDRAWN (permanently).** All delegated Microsoft Graph API scopes are permanently blocked by Microsoft IT policy for custom Entra app registrations (ADR-008); there is no consent path. The production ingestion path is **local desktop export import** (`.eml` mail via `--eml-inbox`; `.ics` calendar, Teams export, SharePoint docs via local-export Zone C ports in Phase 3). Without an inbox, `vertex rev run` without `--mock-fixture`/`--eml-inbox` prints the local-export reference and exits 2. Azure Content Safety (Prompt Shields) is a separate, non-Graph resource and remains operator-provisionable (OA-2).
- **RV-S2**: 3 live mail-only cycles (G-enum `complete`, G-schema 100%, G-processed ≥95%) — operator-gated (operator drops real `.eml` exports into a local inbox).
- **RV-Q1**: P1 quality floor (labeled mail corpus, G-xtract-prec ≥80%, G-accept-prec ≥85%) — human/operator-gated.

#### 12.7.8 Activation — the activation sentence has fired on real data (2026-07-07)

The operator-felt promise of REV is not "the pipeline runs" — it is **the activation sentence**: *a fact Vertex detects from a real source EML, after a human approves it, appears — cited and reverse-linkable to that EML — in the next real render, and demonstrably changes what it says.* As of 2026-07-07, this is proven true for the first time on a real pilot program's data (see [tech-spec §13.6.7](vertex-tech-spec.md#1367-activation--real-data-proof-hardening-contracts-and-self-verification-2026-07-07) for the exact mechanism and the five previously-undetected engineering gaps this exposed and closed on first real contact).

**The four operator benefits this proves the substrate can deliver:**
1. **Reports assemble themselves from live, validated facts** — the draft cites its sources; "what changed" is computed, not remembered.
2. **Vertex surfaces source disagreement** before the operator finds out in a meeting (cross-source conflict detection is wired into the REV cycle finalize path).
3. **Routine review shrinks over time** — consistently-approved signals flow automatically (tracked longitudinally as fleet scale grows in the ADR-0021 ledger).
4. **The governance loop closes** — confirmed truth writes back into the Plane-1 stores that compile `ProgramContext` (NCFL apply, §12.9 [if present] / `.archive/specs/activation.md` §6.6).

**What remains** is not engineering — it is external provisioning (an Azure Content Safety resource, for the non-degraded clean-cycle authority ladder) and human annotation labor (a dual-labeled, κ-certified corpus for the keystone family). Both are tracked in the private ADR-0021 work ledger; `scripts/derive_relo_progress.py` is the read surface for current status (re-run `scripts/verify_activation.py --program <id>` for a live snapshot).

---

## §13 Visual Design & Rendering

The UX Spec ([vertex-ux-spec.md](vertex-ux-spec.md)) is binding for visual design. Key constraints summarized here.

### 13.1 Email Constraints

- **Max width:** 680px outer table, 640px content area
- **Font stack:** `Segoe UI, -apple-system, Roboto, Helvetica, Arial, sans-serif`
- **Inline CSS only** — no `<style>` blocks, no JavaScript, no media queries
- **`<table>` layout** — `cellpadding="0" cellspacing="0"`, no `<div>`
- **Hex colors only** — no CSS variables, rgb(), hsl()
- **Images:** CID or base64 ≤100KB; prefer Unicode emoji

### 13.2 Color System

**Color = Risk. Always. Only.** Color is never decorative. All non-risk elements are monochrome.

| Risk Level | Background | Foreground | Icon |
|-----------|-----------|-----------|------|
| High | `#FEE2E2` | `#991B1B` | 🔴 |
| Medium | `#FEF3C7` | `#92400E` | 🟡 |
| Low | `#D1FAE5` | `#065F46` | 🟢 |
| Done | `#DBEAFE` | `#1E40AF` | ✅ |
| Unknown | `#F3F4F6` | `#4B5563` | ⚪ |

### 13.3 Typography Scale

| Element | Size | Weight | Color |
|---------|------|--------|-------|
| Title | 20px | 600 | `#111827` |
| Section header (H2) | 16px | 600 | `#111827` |
| Body text | 14px | 400 | `#374151` |
| Table header | 11px | 600 | `#6B7280` |
| Table cell | 13px | 400 | `#111827` |
| Caption/metadata | 11px | 400 | `#9CA3AF` |

**Spacing rhythm:** 8px base unit (32/16/12/8px).

### 13.4 Three-Speed Reading Model

1. **Glance (≤10s):** Health Banner + Nav Bar
2. **Scan (≤60s):** Top 3 Now + What Changed + Scorecards
3. **Deep dive (2–8 min):** Exec Summary + Workstream sections

### 13.5 Assembly Order (Detailed Archetype)

Navigation Bar → Health Banner → Top 3 Now → What Changed → Scorecards → Executive Summary → Workstream Deep Dives → Provenance Footer

### 13.6 Archetype Templates

| Archetype | Template | Layout |
|-----------|---------|--------|
| Detailed weekly | `detailed.j2` or `continuity.j2` | Full assembly with scorecards and deep dives |
| Condensed daily | `condensed.j2` | Compact health + change summary |
| Narrative | `narrative.j2` | Narrative-driven, no scorecards |
| Deck | `deck.j2` | Plain Markdown for slide paste |
| Lookback | `lookback.j2` | Quarterly retrospective with aggregate metrics |

### 13.7 Rendering Pipeline

1. **`html_renderer.py`** — builds `RenderContext` from `ReportData`, dispatches to archetype template
2. **`deck_renderer.py`** — builds `DeckRenderContext`, renders via deck template
3. **`teams_renderer.py`** — builds Teams/Adaptive Card Markdown
4. **`reviewer_renderer.py`** — builds reviewer-pane HTML with evidence/context panels
5. **`eml_writer.py`** — wraps HTML in RFC 2822 .eml file

### 13.8 Key Rendering Rules

- **Delta-first posture:** What Changed before Scorecards; blurbs lead with delta
- **Show-by-exception:** Unchanged dimensions get muted "— no change" badge
- **Dates over issue numbers** in all reader-facing surfaces
- **Top 3 Now is never auto-generated** — author-curated only
- **Verbosity enforcement:** 150 words exec summary (detailed/focused editions), 90 words blurbs
- **Attribution:** Three-tier (inline `🔗`, section-level `Sources:`, reviewer-level full lineage)
- **`❓ Needs Input`:** Gray chip, hard publish-block
- **`⚡ Verify`:** Amber chip for medium-confidence evidence

### 13.9 Jinja2 Template System

**Base templates (4):** `base.email.j2`, `base.deck.j2`, `base.reviewer.j2`, `base.teams.j2`

**Archetypes (7):** Extend base templates, dispatch to partials by section kind.

**Partials (25):** Reusable components — `health_banner.j2`, `scorecard.j2`, `what_changed.j2`, `exec_summary.j2`, `workstream.j2`, `nav_bar.j2`, `risk_chip.j2`, `delta_badge.j2`, `ado_vitality.j2`, `vitality_reviewer.j2`, `reviewer_anticipated_questions.j2`, `provenance_footer.j2`, etc.

**Custom filters:** `risk_label`, `delta_label`, `build_anchor` — provided via `jinja_filters.py`.

---

## §14 Quality Gates & Editorial Contract

This section defines product-level quality-gate intent and publish semantics. Exact gate registry functions and evaluator contracts live in [vertex-tech-spec.md](vertex-tech-spec.md).

### 14.1 Quality Gate Framework

Quality gates are evaluated during `vertex confirm`. Gate phases:

| Phase | Gates | Blocking? |
|-------|-------|-----------|
| Phase 1a | Ban-list violations, verbosity violations, manifest integrity, risk input completeness | Hard block on `❓ Needs Input` (QG-8); warnings on others |
| Phase 1b | Freshness violations, overdue targets, material-change narrative coverage, claim contradictions, chronic high-risk escalation, contradiction-narrative acknowledgment (QG-17), and high-risk signal coverage (QG-13 hard block) | Configurable (QG-11 and QG-13 are never overridable) |
| Phase 1c | Review status, HTML leak detection, and Outlook/email compatibility checks (QG-18) | Configurable |
| Phase 1d | High-risk next-best-action coverage, open actions with owner/due-date coverage, milestone risk-link coverage, and cross-program dependency cascade resolution planning (QG-19) | Advisory (forceable) |
| Chart gates | QG-20 chart freshness advisory, QG-21 decoded PNG size hard gate (100 KiB), QG-22 publish-blocking chart staleness | QG-21/22 are hard blocks; QG-20 is advisory (forceable) |
| Bridge | Prior section roster preserved, scorecard composition preserved, seeded narrative updated (where the edition carries prose forward) | Forceable during bridge period; retire after bridge graduation |
| Continuity | 9 HTML structural checks (CG-01–09) for continuity layout | Forceable |

**Exit codes:** `0` = all passing, `2` = warnings (forceable), `3` = hard blocks (unforceable), `4` = corruption

### 14.7 Quality Gate Registry

| Gate | Check | Hard Block? | Forceable |
|------|-------|-------------|----------|
| QG-4 | Ban-list violations = 0 | Yes | No |
| QG-5 | Verbosity violations = 0 | Yes | No |
| QG-6 | Manifest exists AND snapshot_hash matches | Yes | No |
| QG-8 | No dimensions with `❓ Needs Input` (unknown risk level) | Yes | No |
| QG-13 | All active High-risk items have signal or narrative coverage | Yes | No |
| QG-1 | `freshness_report.blocks == 0` | No | Yes |
| QG-2 | Hygiene warnings = 0 | No | Yes |
| QG-3 | All review sections approved (when `review_required: true`) | No | Yes |
| QG-7 | Archive index consistent | No | Yes |
| QG-9 | No overdue target dates on non-terminal items | No | Yes |
| QG-10 | High-risk/closed items since last issue have authored narrative coverage | No | Yes |
| QG-11 | No contradictions between current ADO state and prior-issue claims | Yes | No |
| QG-12 | No scorecard dimension at High risk for ≥3 consecutive issues without escalation | No | Yes |
| QG-17 | Workstreams with multiple contradiction packets must acknowledge at least one contradicted work item in their authored narrative | No | Yes |
| QG-18 | Rendered email HTML must remain Outlook-safe: no `<style>` blocks, no flex/grid inline layout, table styling stays inline, and inline hex colors stay within the canonical palette | No | Yes |
| QG-14 | High-risk dimensions have a next-best-action item or explicit override note | No | Yes |
| QG-15 | Open actions have both an owner and a due date; an `unknown` owner counts as missing. Owner inference does not fall back to sender metadata | No | Yes |
| QG-16 | Milestone risk-linked items have a trajectory entry in the last 14 days | No | Yes |
| QG-19 | Cross-program dependency cascades detected from unresolved dependencies must carry an explicit resolution plan | No | Yes |
| QG-B1 | Prior trusted section roster preserved or explicitly retired via `removed_sections` | No (bridge hard block) | Yes (with `--force`, recorded in manifest) |
| QG-B2 | Prior trusted scorecard composition preserved or explicitly revised via `removed_dimensions` | No (bridge hard block) | Yes (with `--force`, recorded in manifest) |
| QG-B3 | Seeded narrative files differ from trusted-baseline source OR section is explicitly approved via `review-sections set`; applies only where narratives were seeded | No | Yes |
| QG-20 | Chart freshness: TTL not yet exceeded (advisory) | No | Yes |
| QG-21 | Decoded PNG size ≤ 100 KiB per chart section | Yes | No |
| QG-22 | Chart freshness: data is too stale to publish (blocking TTL threshold) | Yes | No |
| QG-23 | Exec summary semantic similarity to ADO evidence below 0.82 threshold (soft warn) | No | Yes |
| QG-24 | Metric injection failure — one or more KPI sections failed to render data (soft warn) | No | Yes |
| QG-25 | Email signal yield zero across 3+ consecutive gather cycles for active workstreams (circuit breaker) | No | Yes |
| QG-26 | External dependency state: critical/blocker dep not in a terminal state ("closed", "fulfilled", "merged") and not fulfilled blocks confirm; vacuous pass when no `external_dependencies.jsonl` (WS-2) | No | Yes |
| QG-27 | Truth-level gate — dual mode: (a) hard block if any material-disputed `fact.conflict` is unresolved; (b) advisory if any fact's truth level is below `SOURCE_VALIDATED` (WI-3.9) | Yes (a: material disputes) / No (b: advisory) | No (a) / Yes (b) |
| QG-28 | KPI query degradation: one or more Kusto/telemetry query is degraded (`is_degraded=True`) in last gather cycle — advisory circuit breaker before publish (WS-1 PB-4) | No | Yes |
| QG-SG-01 | Source-health gate: a required slice-derived ADO/telemetry/decision source role that is unhealthy, stale, or zero-yield blocks confirm unless waived with owner/date/reason | No | Yes |
| QG-SG-09 | Contradiction gate: unresolved cross-source contradictions on an entity's state/risk/ETA must be acknowledged before confirm | No | Yes |
| QG-SG-20 | State Drift Warning: live Program Fact Store materially diverged from the snapshot pinned to the draft at `report` time | Yes | No |
| QG-DM-1 | Ledger hash-chain integrity: `vertex ledger verify` passes (no content-hash mismatches, no broken prev-hash links) | Yes | No |
| QG-DM-2 | Projection determinism: replaying the same event log from any ordering of events produces identical projection output | Yes | No |
| QG-DM-3 | Operator-correction coverage: all supported field types have at least one registered correction event type and supersession logic | No | Yes |
| QG-DM-4 | Hardlock immutability: a projection snapshot locked at confirm time cannot be overwritten or deleted without an explicit `ledger redact` with compliance reason | Yes | No |
| QG-DM-5 | Gap-detection SLA: unacknowledged coverage gaps older than 30 days surface as an advisory | No | Yes |
| QG-DM-6 | Candidate triage latency: candidates in the active queue older than 14 days or with >100 pending items surface as an advisory | No | Yes |
| QG-DM-7 | Conflict budget: open field-lock conflicts exceeding the per-program threshold surface as an advisory listing | No | Yes |
| QG-DM-8 | Source-ref completeness: all ledger events with `external_origin` source refs must carry a `vault_hash` at write time | Yes | No |
| QG-DM-9 | Backfill batch acceptance: a batch may be promoted only if entity-resolution ≥ 90%, spot-check sample is approved, and no unresolved lock conflicts exist | No | Yes |
| QG-DM-10 | Projection freshness: the current projection watermark must be within one gather cycle of the ledger head | No | Yes |
| QG-DM-11 | Knowledge-context determinism: replaying the same claim set produces identical `knowledge_context()` output (golden checkpoint) | Yes | No |
| QG-DM-12 | Self-containment: all external-origin claims and events must have vault-backed evidence; bare external URLs without a vault hash are rejected at write time | Yes | No |
| QG-DM-13 | Claim freshness: knowledge claims older than the configured staleness window surface as an advisory listing | No | Yes |

#### Editorial-newsletter gates (MG-1 through MG-6)

The magazine path uses its own fixed additive gate family. MG-6 runs during edition load and render; MG-3 through MG-5 run at render; MG-1 and MG-2 run at render and confirm.

| Gate | Release condition |
|---|---|
| MG-1 | Records, IDs, kinds, major versions, people, workstreams, groups, audiences, facts, locators, CTA shapes and authored links are valid. |
| MG-2 | Every section-placed or `about:<group>`-placed item has a current `yes` reply and matching Owner approval for the issue, item revision and exact packet digest. |
| MG-3 | No `[TBD]`, `TBD`, `TODO` or missing referenced fact is present. |
| MG-4 | Authored prose contains no unreferenced digit-bearing number, percentage, duration or date and no typed evidence label outside a rendered fact, except the fixed identifier and status-date allowances. |
| MG-5 | No placed item is `restricted`. |
| MG-6 | Section counts, `requires` fields, headline limits, primitive/kind compatibility, group membership and configured style literals are valid. |

No MG gate is forceable. QG-4 still runs over the complete magazine render using the program's `EditorialRules`.

**Bridge gate behavior:** QG-B1 and QG-B2 are enabled only when `trusted_baseline.yaml` exists. They act as forceable hard blocks during the bridge period (before `bridge_graduated: true` in `trusted_baseline.yaml`) and automatically downgrade to advisory warnings after bridge graduation. QG-B3 is retired after bridge graduation.

**Prose carry-forward:** Prior prose carries into a new issue only for an edition that sets `carry_forward_prose`; the default is `false` for every edition. Without it, narratives, notes, summaries, ETAs, footnotes, intro and forwarding text, chapter subtitles, decisions and the LT commitment start empty, while risk levels and section and scorecard composition still carry. The operator gets a `check before publishing` list in draft and confirm preview: still-active decisions, the LT commitment, cleared ETAs and current text identical to the prior issue; it is never rendered. Existing current text is preserved, including inactive authored files; scaffold-only inactive files retain the removed marker. Without carry-forward, an empty workstream narrative shows the gap line, except that Medium uses its missing-narrative warning and Low or Done uses the item-count line. Editions that opt in keep the existing seeding and bridge rules. Both AI prompt consumers omit earlier rolling summaries unless carry-forward is enabled; live evidence remains available.

#### Remediation release gates (RELO-QG)

The `RELO-QG-` series is distinct from the `QG-` series above; `RELO-QG-11` is unrelated to `QG-11`.

| Gate | Enforcement point | Pass condition | Forceable | Failure action | Status |
|---|---|---|---|---|---|
| RELO-QG-01 AI boundary | Architecture test and runtime | Every production provider-bound AI call uses the structured runner and has a complete tier decision | No | Block merge or provider dispatch | (open: RELO-W1.6) |
| RELO-QG-02 Context safety | Context compile | No hard-excluded span survives; every required span is present or represented as an evidence gap | No | Block provider dispatch | Implemented: `src/core/context_compiler.py` `DeterministicContextCompiler.compile` rejects a hard-excluded required span |
| RELO-QG-03 Source disposition | Gather completion | Every required source role is healthy, explicitly degraded or approved-waived; no unknown state | Unknown state never; waiver needs named authority | Block material output | (open: RELO-W2.4) |
| RELO-QG-04 Dependency integrity | Dependency graph build | Accepted edges have supported relation semantics, direction, endpoints, evidence and stable identity | No | Quarantine edge; block completeness claim | (open: RELO-W6.1) |
| RELO-QG-05 Truth consistency | ProgramVerdict and release | No unsupported material claim or cross-surface risk/forecast/status contradiction | No | Block confirmation/send; halt on released regression | Partial: claim-evidence stage in `src/commands/confirm_stages/claim_resolution.py`; shared verdict (open: RELO-W4.2) |
| RELO-QG-06 Artifact and operator readiness | Render, send, remediate | Blocking artifacts are mechanically unsendable; decision/status contracts complete; critical exception/diff flows pass the UX accessibility contract; operator passed the applicable proficiency scenario | Never for truth, privacy, identity, approval, safety or inaccessible critical remediation; editorial/freshness only with a recorded reason where policy allows | Return draft/blocked state with accessible exact remediation | Partial: `[BLOCKED DRAFT]` marking in `src/commands/report_email.py` `_build_preview_eml_bytes`; proficiency (open: RELO-W4.12) |
| RELO-QG-07 Budget reservation | Immediately before provider call | Worst-case call and cost reservations fit both feature and run budgets | No | Abstain, use lower tier/fallback, or defer | Implemented: `src/ai/cost_guard.py` `CostGuard.reserve_call` |
| RELO-QG-08 Actuation safety | Claim, dispatch, reconcile, receipt | Durable intent, approval, operation precondition, provider marker, reconciliation result and receipt are consistent | No | Stop retries; reconcile or require human resolution | (open: RELO-W5.1) |
| RELO-QG-09 Accuracy certification | Autonomy promotion | Required Wilson lower bounds, recall, corpus quality and label agreement pass on frozen held-out data | No for autonomous promotion | Capability stays advisory | (open: RELO-W6.1) |
| RELO-QG-10 Efficiency certification | Phase exit and monthly audit | Remote-provider avoidance ≥60% with ≥99% eligible-task telemetry; deterministic/local coverage at or above its ratified floor, reported separately from cache reuse; routine-task completion at or above its floor; separate frontier-model accounting; unit economics pass; no quality regression | No for efficiency graduation | Remain below target; open routing/caching/model remediation | (open: RELO-W6.3) |
| RELO-QG-11 Reliability certification | Pre-enforce fault matrix and live audit | Zero duplicate, wrong-target, wrong-value, wrong-principal, wrong-recipient or stale provider effects across the defined fault matrix | No | Disable operation class, open incident, reconcile outstanding intents | (open: RELO-W5.7) |
| RELO-QG-12 Human impact | Closure | >80% net administrative time reduction over the minimum matched cohort, including onboarding, training, support, review, correction, exceptions and displaced work | No for impact claim or closure | Extend observation; remediate the largest residual-work category | (open: RELO-W6.2) |
| RELO-QG-13 Privacy and instruction integrity | Ingest, compile, release, actuation | Classification, redaction, retention, authorization, prompt-injection isolation and target binding pass; tamper-evident audit verification passes; remote-provider no-training/retention/residency terms are recorded; derived caches and indexes are invalidated after revocation | No | Quarantine input/output; disable affected path | (open: RELO-W3.7) |
| RELO-QG-14 Performance | CI and live SLO audit | Ratified functional-test, source, local-routing, compile and reconciliation budgets pass | Only designated non-safety latency warnings, with a recorded reason | Block merge/promotion or degrade optional source | Partial: bounded `perf` lane excluded by default in `pyproject.toml`; live SLO audit (open: RELO-W6.10) |
| RELO-QG-15 Source scope and vision closure | Gather and terminal-state verification | Every completeness claim has a scope contract; mandatory vision sources run without waiver for full closure | Unknown scope never; a waiver cannot yield `RELO_PROFILE_COMPLETE` | Block output or constrain terminal state | (open: RELO-W2.8) |
| RELO-QG-16 Binding and snapshot integrity | Ingest, release, approval, actuation | Binding quality passes; every artifact/intent uses one reproducible immutable snapshot | No | Quarantine evidence; block release/effect | (open: RELO-W2.8) |
| RELO-QG-17 Risk recall and coverage | Accuracy certification and live audit | Material/overall recall, coverage, denominator, grounding and miss-rate targets pass | No for autonomous promotion | Keep risk automation advisory/demote | (open: RELO-W6.9) |
| RELO-QG-18 Execution identity and audience | Source admission, render, send | Principal/scopes and per-recipient disclosure authorization pass for every material claim | No | Block source/artifact/send; incident on released breach | Partial: authority matrix contract `tests/contracts/test_relo_authority_matrix.py`; recipient authorization (open: RELO-W5.9) |
| RELO-QG-19 Runtime and recovery | Scheduled run, storage, phase exit | Scheduler, lease, checkpoint, alert, queue/fairness, RPO/RTO, restore, backlog and storage-retention SLOs pass; the no-failover limitation and replacement-host runbook are explicit | No for unattended/enforce promotion | Demote to on-demand/advisory or constrain profile | (open: RELO-W3.9) |
| RELO-QG-20 Governed improvement | Feedback proposal promotion | Provenance, privacy, corpus separation, holdout, shadow, approval and rollback pass | No | Reject or retain proposal in review | (open: RELO-W6.8) |
| RELO-QG-21 Program knowledge | Knowledge acceptance and consumption | Evidence, binding, conflict, staleness, sensitivity, approval and supersession pass | No for authoritative knowledge | Keep candidate review-only | (open: RELO-W4.11) |
| RELO-QG-22 Incremental parity and scale | CI, scheduled anti-entropy, phase exit | Incremental and full outputs agree; compiler, resource, queue, storage-growth and end-to-end budgets pass at the target and declared maximum profile; next-program admission tripwire enforced | No for profile promotion | Demote incremental path, block admission or open a separate architecture decision | (open: RELO-W2.10) |
| RELO-QG-23 Architecture convergence | Before any new module or persistent store, and at each phase exit | Each proposed capability resolves to extend, reuse, or build-with-ADR naming the substrate it cannot extend; gross-addition ratchets pass | No | Block the new module; require extension or an approved ADR | (open: RELO-W6.6) |
| RELO-QG-24 Snapshot temporal coherence | Artifact release | Inter-source skew and per-materiality evidence age are inside the artifact class's ratified envelope; `as_of` and `valid_at` present and consistent | No | Block release or mark the artifact `partial`, naming the offending source and its age | (open: RELO-W2.8) |

**Forceability boundary:** truth, privacy, unsupported-claim, actuation and evidence-identity failures are never forceable. Freshness and editorial warnings may be overridden only with a recorded reason. A force carries a named actor, approved reason code, expiry and audit record and is accepted only by a gate whose policy permits it. A failed non-forceable gate has no override path through CLI, configuration or direct adapter use.

**Implementation status:** gate forceability is enforced, and real confirmation records named gate reasons, the chat-recorded actor, candidate hash and expiry in `operator_force`; failed gate flags remain false. `confirm --force` alone is refused; named `--force-gate` entries and matching edition, issue and candidate version are required.


### 14.2 Ban-List Enforcement

The editorial ban-list runs on ALL rendered content — Zone A output AND Zone B (AI-generated) output:

**Default banned phrases:** "due to", "caused by", "led to", "resulted in", "because of", "delve", "tapestry", "furthermore", "crucial", "testament", "in conclusion", "leverage"

**Default banned openings:** "This week", "As mentioned", "It should be noted"

Programs can extend via `editorial_rules.yaml`.

### 14.3 Verbosity Enforcement

| Surface | Limit |
|---------|-------|
| Workstream blurb | ≤4 sentences, ≤90 words |
| Exec summary | ≤150 words |
| Exec bullet | ≤25 words |
| Subject line | ≤80 characters |
| Scorecard summary | ≤3 sentences |

### 14.4 Quality Matrix

The `quality_matrix_engine.py` builds per-slice quality checks covering:
- Health checks (data completeness, freshness SLA compliance)
- Continuity assessment (vs. prior issue)
- Kusto telemetry cross-validation (when enabled)

The `remediation_engine.py` generates actionable fix instructions from the quality matrix.

### 14.5 Source Attribution

Every published fact must be source-traceable (INV-8). Status-edition facts retain the ADO-traceable three-tier model below. Editorial-newsletter facts use the same traceability intent with typed ADO revision, Kusto query or operator-assertion references; their evidence label does not replace the source and locator. A note-only fact is labeled `reported`. The status-edition tiers are:

| Tier | Mechanism | Surface |
|------|-----------|---------|
| Tier 1 | Workstream item attribution uses ADO links on the citation line or, when citations do not already link section items, on a separate `Details:` line | Newsletter |
| Tier 2 | Section-level `Sources: #a #b #c` trailer | Newsletter |
| Tier 3 | Full evidence packet with revisions, comments, enrichments | Reviewer pane |

### 14.6 Lineage System

`lineage.py` traces every published statement to source data:
- Per-claim lineage entries with source references
- Lookup by work item ID, section, or claim key
- Accessed via `vertex evidence`

---

## §15 Testing Strategy

### 15.1 Test Suite Structure

The test-file and collected-case counts are derived by
`scripts/derive_spec_counts.py`; they must not be hard-coded. The suite is
partitioned by measured test-file duration in CI and remains one deterministic
functional selection.

| Category | Location | Purpose |
|----------|---------|---------|
| Unit tests | `tests/unit/` | Per-module correctness — engines, stores, renderers, commands |
| Contract tests | `tests/contracts/` | Zone boundaries, source authority, workflow integrity, publish and effect contracts |
| Golden file tests | `tests/golden/` | Byte-level output comparison against checked-in reference files |
| Deterministic integration tests | `tests/integration/` | Local provider cassettes and synthetic end-to-end workflows |
| Live integration markers | `@pytest.mark.integration` | Authorized provider qualification (`--run-integration`) |
| Performance lane | `@pytest.mark.perf` | Bounded latency, replay, and scale checks |
| Operator qualification | `@pytest.mark.operator` | Private-data or operator-only checks excluded from public CI |

### 15.2 Test Infrastructure

- **Fixtures:** `tests/data/` — tracked synthetic journal, provider, evaluation, and edition data
- **Shared helpers:** `tests/support/report_test_setup.py` — stages V2 temp workspace
- **Golden update:** `--update-golden` flag to refresh golden files after reviewed changes
- **Selection policy:** `governance/test-policy.json` — mandatory lanes, critical nodes, and coverage policy
- **Partitioning:** `scripts/partition_tests.py` plus `governance/test-file-timings.json` produce disjoint CI shards
- **Evidence:** `scripts/check_test_evidence.py` validates all required JUnit and combined coverage inputs before `Vertex required` can pass

### 15.3 Key Test Contracts

| Contract | Assertion |
|----------|-----------|
| Zone boundary | `src/core/` has zero imports from `src/ai/` or `src/m365/` |
| Journal immutability | Journal files never modified after write; review state in separate sidecar |
| Single write path | Only `snapshot_store.write_confirmed()` writes confirmed snapshots |
| Signal dedup | Same fingerprint → deduplicated; different sources → both kept |
| Altitude guard | Satellite strips low-severity; helicopter includes all approved |

### 15.4 Test Execution

```bash
pytest tests/ -q -m "not perf and not integration and not operator"  # Public deterministic suite
pytest tests/ -q -n 4 -m "not perf and not integration and not operator"
pytest tests/ -q -m perf                    # Explicit bounded/scheduled performance lane
pytest tests/ --run-integration             # Authorized live qualification only
```

---

## §16 Non-Functional Requirements

### 16.1 Performance

| Operation | Target | Mechanism |
|-----------|--------|-----------|
| ADO fetch (50 items) | <30 seconds | OData batch + REST batch hydration, configurable timeout |
| Draft render | <5 seconds (cached data) | Jinja2 template rendering, deterministic pipeline |
| Gather (ADO-only) | <60 seconds (100 items) | Batched revision fetching, trajectory dedup |
| Full deterministic functional lane | <120 seconds | 12 measured disjoint shards, explicit workers, no live network; cassette replay included |

### 16.2 Reliability

- **Retry:** Exponential backoff with jitter on 429/500/502/503/504 responses
- **Circuit breaker:** File-backed (CLOSED → OPEN → HALF_OPEN) for external service calls
- **Locked writes:** Journal and trajectory writes use `portalocker` for atomic append
- **Graceful degradation:** WorkIQ/Kusto/IcM unavailability → warning, not failure
- **Gather-run manifests (see Tech Spec §11.3):** an optional `gather-run.v1` state machine (staged → committed/failed/quarantined, atomic `latest.json`/`latest_full.json` pointers, canonical content hashing, run-scoped idempotency/replay/quarantine) gives run-aware readers a trust boundary — no reader sees a run until it is atomically committed. Retention purges expired non-current committed/failed/quarantined runs (90-day default) while always preserving pointer-named and confirm-bound runs; default RPO/RTO is 24h/4h. Freshness and missed-attempt alerts are persisted, cockpit/doctor-visible, and evaluated independently of data staleness. A gather-wide lease/fencing mechanism serializes concurrent gather attempts.

- **Program-home recovery objectives:** Recovery point objective 24 hours and recovery time objective 4 hours apply to complete program-home recovery, not only gather-run manifests. Protection is an encrypted, versioned off-host copy at an owner-approved destination with recorded included scope and verified retrieval, proven by at least one isolated restore drill. Copying private data to any destination needs its own explicit authorization. Until verified off-host protection exists, local-only operation accepts single-host loss risk; destructive cleanup, private-state relocation/migration and recovery qualification stay blocked. (open: RELO-W6.10)
- **Failure domains:** Recovery claims name their failure domain (process crash, machine restart, disk loss, host loss, remote-provider uncertainty). A same-host backup cannot prove zero loss under host or disk destruction; ratified zero-loss requirements for committed authorization/execution records stand, and an unsupported required domain blocks that qualification claim rather than silently lowering the objective (RVX-D07).
- **Safe resumption:** Restore time ends at safely usable operation: current privacy/revocation state applied, replay complete, authorization rechecked and remote effects reconciled, with dispatch fenced until then. Contract: Tech §9 "Run evidence release and recovery contracts".


### 16.3 Observability

- **Structured logging:** JSON + human-readable with run_id correlation
- **Run manifest:** Per-issue audit record with content hashes, duration, AI costs, QG results
- **LLM trace:** Every AI call logged to JSONL (tokens, latency, cost, model)
- **Cost guard:** Per-edition AI spend tracking with budget ceiling
- **Operational evidence honesty:** RELO closeout tooling may verify traceability and packet shape, but current staffing/economics evidence, NFR measurements, accountable-owner approval, qualification and terminal certification remain separate operator-supplied evidence; public templates do not satisfy those gates

### 16.4 Security

- **ADO read auth:** capability-limited client using a read PAT or Azure CLI (`az account get-access-token`); read POST is limited to WIQL and batch shapes
- **ADO write auth:** one interactive Owner challenge per operation, one-use write PAT entered with a hidden prompt, never read from environment, file, keyring or arguments; exact request bytes are consumed and audited before one non-retrying send
- **Graph auth:** Any future `Mail.Send` requires an admin-consented service principal and separate operation/recipient qualification. Current delegated or service-principal send paths fail closed before provider access. `Mail.Read`, `Calendars.Read` and `ChatMessage.Read` remain unavailable without tenant-admin pre-consent; `workiq.exe` is the sanctioned path for M365 data reads.
- **PII scrubbing:** Gather-time filter on all signal text; journal privacy contract test
- **Injection detection:** Regex-based prompt injection scanner on all AI inputs
- **No secrets in code:** All credentials via environment variables or Azure Identity
- **Supply-chain hardening:** `pip-audit --strict` runs in CI on every push (WS-7); HMAC archive-signing primitive (QG-26) guards the confirmed-issue archive against tampering
- **No unbounded/unaudited AI context:** every structured AI feature's prompt context is assembled through the mandatory `ContextCompiler` (§12.1b, `vertex-tech-spec.md`) — no AI generator may assemble context ad hoc. Every structured AI output passes through the fail-closed AI Safety Boundary (§12.1a) before any consumer may read it; nothing bypasses the QG-29 release-audit gate to force-consume an unreleased result.
- **Full-chain observability:** every pipeline run (report, gather, rev) carries one internal correlation id (`OperationTrace`, §12.2a) linking source acquisition through fact write, context compile, AI release decision, rendered output, and actuation receipt — enabling end-to-end traceability of any published claim back to its originating evidence.
- **Threat model:** See `governance/threat-model.md` for the STRIDE analysis, trust boundaries, mitigations, and residual risks. See `governance/model-cards.md` for AI model version lifecycle and recertification policy.

### 16.5 Maintainability

- **Python 3.11.5+** with type hints on all public functions
- **Frozen dataclasses** for all value objects
- **Zone boundary** enforced by AST-level contract test
- **Schema versioning** on all YAML config files (major version = hard failure, minor = warning)
- **19 repo-managed dependencies** in the current root requirements file, covering deterministic core, validation tooling, AI, Kusto, and M365 integrations in a single repo-managed set

---

### 16.6 Launch operating envelope and continuing qualification

Before launch qualification, RVX-D08 freezes an operating envelope; budget values and measurements are private operator evidence, and public specs carry only fields and methods. Missing budgets block the affected claim, not bounded containment or measurement.

| Envelope dimension | Declared values |
|---|---|
| Fleet shape | Total/active/paused/archived program counts; program/workstream/milestone/dependency counts; cross-program overlap |
| Source volume | ADO item/revision/comment counts and paging; weekly meetings, transcript lengths, message/document counts and retention horizon; KPI/query counts, result sizes, refresh frequency, correction rates and inter-source skew |
| Review demand | Stakeholders, reviewers, queue arrivals by class, concurrency, audience partitions, operator/DRI time |
| Platform | Host/OS/Python/storage class, capacity allocation, supported filesystem |
| Objectives | Publication deadlines, operator time budget, source budgets, cost ceilings, recovery objectives |

| Acceptance dimension | Required measurement / behavior |
|---|---|
| Acquisition | Latency and requests by source; exact limits and incomplete scopes surfaced |
| Cycle | Refresh-to-reviewable-draft distribution, including failures and retries |
| Review | Arrival rate, queue age, operator/DRI time, rejection/edit rate, overdue decisions |
| Economics | Retrieval/model/compute/storage cost per attempted and accepted cycle; unattributed spend |
| Correctness | Wrong-entity binding, unsupported claims, metric mismatch, false healthy, duplicate effects |
| Growth | Evidence/DB/archive bytes per program over the retention horizon; capacity tripwire |
| Recovery | Restore time, declared failure domain, retained approvals/receipts, external-state reconciliation |
| Maintainability | Active alternate paths, compatibility use, operator steps, caller retirement, fresh-clone coverage |

- Fleet claims require synthetic expected/stress data at the declared program count; two-program evidence cannot certify a larger fleet. Selected-program startup, fleet enumeration, shared-registry contention, concurrent heavy programs and one-program failure isolation are separate performance cases.
- Execution bounds calls, pages, rows, bytes, tokens, memory, wall time, lock/quiescence duration and backlog; retries are provider-aware with backoff, jitter, cancellation and checkpointed resume. Run and snapshot correlation IDs flow through gather, draft, confirm and action with redacted structured outcomes.
- Provider, model, schema, permission, policy or pricing drift, an envelope breach or a material correctness incident invalidates the affected qualification and triggers halt, demotion or review; reinstatement needs fresh evidence. Tail-latency claims need adequate samples; eight matched cycles alone do not certify p99.
- Every required maintenance check (context review, source/binding health, backup/restore, capacity, dependency/release support, credentials, agent-instruction reconciliation) has an owner/delegate, trigger or maximum interval, last successful evidence and next-due state. Old green results age visibly, absent checks are unknown, and missed material upkeep constrains only dependent claims. Read-only checks never initialize stores, repair data or renew review validity. Manual execution is supported; no scheduler or maintenance dashboard is implied.
- If review demand exceeds operator capacity, constrain optional automation, reduce explicitly approved scope or authorize another operating model; material exceptions are never hidden (RVX-D12).

### 16.7 Remediation non-functional requirements

Optimization priority is LLM cost/OpEx, then output accuracy, then execution speed, then general compute. Safety and privacy are release constraints, not ranked variables: a cheaper path may not be less safe, and a more accurate model may not bypass approval, privacy or actuation invariants. Evidence-class privacy (RELO-NFR-06) is specified in §17.

| ID | Requirement | Status |
|---|---|---|
| RELO-NFR-01 Cost | No remote provider call, economy or frontier, may begin when its worst-case call and cost reservation exceeds the applicable run or feature budget | Implemented: `src/ai/cost_guard.py` `CostGuard.reserve_call` |
| RELO-NFR-02 Accuracy | Material released claims are grounded and free of deterministic truth conflicts | (open: RELO-W4.1) |
| RELO-NFR-03 Latency | Optional providers degrade independently and cannot delay required-source readiness beyond their ratified budget | (open: RELO-W3.4) |
| RELO-NFR-04 / RELO-NFR-17 Effect correctness | The defined mutation fault matrix (§19) produces zero duplicate, wrong-target, wrong-value, unauthorized or stale provider effects | (open: RELO-W5.7) |
| RELO-NFR-05 Determinism | Fixed input, policy, model/index version and clock produce byte-stable deterministic-tier outputs and stable identities | (open: RELO-W6.9) |
| RELO-NFR-07 Security | Untrusted source text cannot alter system instructions, tool selection, policy, approval or mutation targets | Partial: context-compiler injection screening (§16.4); approval/target isolation (open: RELO-W5.9) |
| RELO-NFR-08 Observability | At least 99% of eligible production task attempts have complete tier, context, cost, latency and release records; a failed measurement sink invalidates the affected window and surfaces as a run-health defect even when routing continues | Partial: sink-failure counting in `src/ai/tiered_router.py` `sink_failure_count` and the durable sink factory `src/core/measurement_store.py` `make_tier_decision_sink`; production registration and coverage measurement (open: RELO-W6.3) |
| RELO-NFR-09 Maintainability | Superseded paths are deleted after certification; architecture ratchets prevent duplicate boundaries and track gross additions as well as net deletion; temporary remediation tracking collapses into permanent invariants, tests, runbooks and ADRs | (open: RELO-W6.6) |
| RELO-NFR-10 Reversibility | Every enforce-mode promotion has a tested halt and rollback that preserves evidence and unresolved intents | (open: RELO-W6.7) |
| RELO-NFR-11 Compatibility | Additive schemas and dual-read migrations preserve existing program state until the observation window closes | (open: RELO-W2.8) |
| RELO-NFR-12 Testability | Functional tests and performance benchmarks run in separate bounded lanes; an unbounded benchmark cannot block collection or hide the functional result | Implemented: `perf` marker excluded by default in `pyproject.toml` |
| RELO-NFR-13 Scale | Compiler, queue/fairness, storage-growth, resource and latency budgets pass at the two-program target and the declared maximum envelope, with enforced next-program admission tripwires | (open: RELO-W6.10) |
| RELO-NFR-14 Recovery | Fact, checkpoint, snapshot, feedback and outbox stores meet ratified RPO/RTO and pass destruction/replacement-host backup, restore and rebuild drills; there is no automatic failover | (open: RELO-W6.10) |
| RELO-NFR-15 End-to-end latency | Required-source cycle start to publishable draft meets ratified p95/p99; component speed alone is insufficient | (open: RELO-W3.9) |
| RELO-NFR-16 Unit economics | Cost per certified artifact, completed cycle and active program-month stays within ratified ceilings, including unattributed or uncertain provider cost | Ceilings ratified for the selected two-program advisory profile; measured compliance (open: RELO-W6.10) |
| RELO-NFR-18 Live operations | Source staleness, provider outage or rate-limit storm, telemetry loss, leaked reservations, checkpoint failure, reconciliation backlog and scheduled-run failure degrade boundedly and alert within their ratified detection budget | (open: RELO-W3.9) |
| RELO-NFR-19 Incrementality | Unchanged cycles avoid full-history scans; incremental and full rebuilds are semantically equivalent for a fixed snapshot | (open: RELO-W2.10) |

### 16.8 Single-host operating envelope

- Vertex runs as scheduled single-host operation: the CLI is the control surface and an approved OS scheduler may invoke bounded read-only acquisition, projection, shadow synthesis, verification and alert jobs. Each scheduled job has a stable run ID, lease, immutable configuration snapshot, bounded retries, timeout, checkpoint/resume and alert owner. Scheduled operation cannot widen interactive authority; external writes and sends still require their operation class's approval policy and the outbox (open: RELO-W3.9).
- Per-program serialization is preserved where the lease model requires it. Independent programs and independent source-DAG nodes may run concurrently only within a measured concurrency budget and provider rate limits. The initial ratified profile is two active programs with one executing run; raising concurrency requires a re-measured budget (one versus two concurrent runs: throttling, database contention, memory/disk pressure, queue latency, fairness).
- Program admission is by measured capacity, not program count: a further program is admitted only when queue wait plus execution stays inside the required-path budget.
- The scheduler orders reconciliation and required-source acquisition ahead of publishable-draft work, then shadow and optional work, and exposes per-program fairness and starvation metrics.
- The profile is constrained, or a separately approved multi-host/service architecture decision is opened, before any of these persists for three measurement windows: projected p95 queue wait plus execution above 80% of the schedule interval or required-path budget; oldest runnable backlog older than one program cadence; twelve-month projected retained storage above 70% of usable disk after backup headroom; p95 CPU, memory or disk above 80% of its ratified envelope; the next program would violate isolation, recovery or alert-response SLOs; named-approver decision latency for source-scope, exemption or audience-authorization requests above its ratified budget (open: RELO-W6.10).
- There is no automatic host failover. Single-host destruction is survived only by restore/reseed onto replacement capacity within ratified RPO/RTO; unattended operation cannot graduate until that drill passes. Without approved scheduled credentials or scheduler, operation is on-demand within the latency budget and cannot claim unattended operation.



## §17 Privacy & Data Sensitivity

### 17.1 Data Classification

| Data | Classification | Git-tracked |
|------|---------------|------------|
| `people_directory.yaml` (template) | Internal | Yes (example template only; `knowledge/people_directory.yaml` is `.gitignore`'d) |
| `people_profiles.yaml` | Confidential | No (`.gitignore`'d) |
| Signal journal (JSONL) | Internal | Yes (PII-scrubbed) |
| WorkIQ summaries | Confidential → Internal | Journal `text` only (never raw content) |
| Vitality scores | Internal | Aggregate in archive; per-person ephemeral |
| ADO comment content | Internal | Follows ADO access controls |

### 17.2 Privacy Rules

1. **No raw content in journal.** Signal `text` is always a structured summary, never raw email/message body.
2. **PII redaction at gather-time.** Alias references normalized to `P:<alias>`. Phones/addresses stripped.
3. **Signal text max 500 characters.** Schema-enforced via `signal.schema.json`.
4. **Ban-list on all content.** Editorial ban-list runs on signal text, AI output, and rendered output.
5. **No WorkIQ content in ADO comments.** Nudge comments use neutral language only.
6. **Sensitive profiles are local-only.** `people_profiles.yaml` is `.gitignore`'d.
7. **Per-person vitality is ephemeral.** Archived only if explicitly enabled via `vitality_archive_per_person: true`.
8. **Classification travels with content.** Content classification and permitted-use metadata propagate into compiled context, caches, traces and retention. (open: RELO-W2.8)
9. **No confidential prompt/response logging by default.** Full AI I/O capture requires the explicit governed trace mode and stores only sanitized excerpts.
10. **Hashes over raw text.** Context manifests record evidence IDs and hashes, not raw evidence text; caches and other manifests follow the same rule wherever raw text is unnecessary.
11. **Least-privilege credentials.** Source-read and write credentials are separate and least-privilege; intent payloads, receipts and logs never contain bearer tokens or PATs. (open: RELO-W5.2)

### 17.3 Privacy Enforcement

- `vertex doctor --privacy` — scans journal files for PII violations
- `tests/contracts/test_journal_privacy.py` — validates gather pipeline cannot produce signals with raw content
- `signal.schema.json` — `maxLength: 500` on `text` field
- `governance/privacy-matrix.md` — data-classification matrix, GDPR/CCPA applicability, retention policies, and DPA review checklist (WS-15; DPA review is a `[HUMAN GATE]` in the private ADR-0021 work ledger)
### 17.4 Trust boundaries and abuse resistance

**Untrusted inputs.** Until validated, the following are untrusted data: ADO titles, descriptions, comments, links and attachments; email, calendar, Teams, transcript and document content; Kusto string fields and URLs; model output; local router/model artifacts not produced by the approved build; provider callbacks, request IDs and error text; human-supplied override reason text. Untrusted content cannot select tools, change policy, alter target identity, grant approval, raise budgets or become system instructions.

**Prompt-injection requirements.**

- Privacy/classification and injection screening run before content is admitted to AI context.
- Hard findings (webhook-, base64- and data-URI-shaped payloads) exclude the content even when it is required evidence; required evidence with a hard finding blocks the feature as an evidence gap.
- Soft imperative/override language is downgraded and labeled unverified.
- Source content is delimited and placed after immutable system/schema instructions.
- Synthesis features have no provider tools. Target IDs and operation parameters come only from typed deterministic request fields, never model prose.
- Every excluded or flagged span appears in the context manifest without persisting prohibited raw content.

**Actuation authorization.**

- Model output cannot approve an intent. Approval identity and payload hash are bound before enqueue.
- Credentials are resolved only inside the provider adapter after preflight. (open: RELO-W5.2)
- A mutation target must match an allowed provider/project/channel/audience policy.
- Rate limits and blast-radius caps are checked under the same durable lease as dispatch eligibility.
- `--dry-run` cannot enqueue, lease, reconcile, send or write a provider marker. (open: RELO-W5.2)

**Execution principal and audience authorization.** Every source and operation declares one principal mode:

| Mode | Permitted when |
|---|---|
| Delegated / on-behalf-of | Vertex must inherit the operating user's exact access |
| Approved application identity (read) | Scheduled read-only acquisition whose scopes and information boundary are no broader than the program's approved source scope |
| Separately approved application identity (write) | An external effect the canonical authority model explicitly permits |

- Principal ID, tenant, scopes/roles, consent record, credential version and rotation expiry are recorded in the source contract, snapshot, actuation intent and receipt. (open: RELO-W2.8; effect-level principal is bound today)
- Vertex never combines data merely because one broad principal can read it.
- Every fact/evidence record carries tenant, ACL/classification and permitted-use metadata. Before rendering and again before sending, the audience gate verifies that every material claim may be disclosed to every recipient. Cross-program, private-chat, secure-project, legal-hold, residency-limited or purpose-limited data must not leak through synthesis, cache reuse, drill-down links, feedback corpora or standing policy. (open: RELO-W4.7, RELO-W5.9)

**Local routing supply chain.** A local model or embedding index is admitted only with: artifact hash and signature; model card and license review; deterministic build/rebuild instructions; corpus provenance; offline evaluation; privacy review; versioned rollback; a kill switch; and no network retrieval at inference time unless separately approved. FTS/BM25/rapidfuzz matching remains the default until an artifact clears these gates. Explicit observe-only routing may record bounded diagnostics; it never changes dispatch or supplies a response. (open: RELO-W1.7)

**Threat-model coverage.** Before any actuation class is promoted to enforce mode, `governance/threat-model.md` must cover: source-content prompt injection; poisoned local routing index; cache poisoning; cost-reservation exhaustion; replayed or substituted approvals; target-identity confusion; outbox lease theft/stale fencing; provider response spoofing; duplicate effect under response loss; sensitive content in telemetry/manifests; blocked-draft bypass; privilege expansion between delegated and application identities; cross-tenant/program cache or evidence reuse; source-authorized but recipient-unauthorized disclosure; poisoned correction/knowledge feedback; scheduled credential theft or stale consent; document/attachment malware, DLP and hidden-content attacks; backup, export and alert-channel disclosure. (open: RELO-W6.7)

---

## §18 Invariants

These are properties that must hold at all times. Violations are bugs.

| ID | Invariant | Enforcement |
|----|-----------|-------------|
| INV-1 | **Zone boundary:** `src/core/` never imports from `src/ai/` or `src/m365/` | `tests/contracts/test_import_boundaries.py` |
| INV-2 | **Disjoint single write paths:** Only `snapshot_store.write_confirmed()` writes confirmed status snapshots, called only from `commands/confirm.py`; only `magazine/archive.py` writes newsletter releases and tombstones | status write-path architecture contract plus magazine archive single-writer contract |
| INV-3 | **Journal immutability:** Journal files never modified after write. Review decisions in separate sidecar. | `tests/contracts/test_architecture_fitness.py::test_inv3_journal_append_only_no_write_mode` |
| INV-4 | **Trajectory append-only:** Trajectory points only appended, never overwritten | `tests/contracts/test_architecture_fitness.py::test_inv4_trajectory_append_only_no_write_mode` |
| INV-5 | **Signal review gate:** Published output only includes signals with `approved` decision in `reviews.jsonl` | `tests/contracts/test_signal_review_gate_contract.py` |
| INV-6 | **`❓ Needs Input` = hard publish-block (QG-8)** | `tests/contracts/test_architecture_fitness.py::test_inv6_qg8_needs_input_is_hard_block` |
| INV-7 | **`--dry-run` = no archive writes, no external sends** | `tests/contracts/test_architecture_fitness.py::test_inv7_dry_run_never_writes_to_archive` |
| INV-8 | **Source traceability:** Every published fact cites its origin | `tests/contracts/test_entity_ref_contracts.py` + `tests/unit/test_attribution_engine.py` |
| INV-9 | **Ban-list on ALL rendered content** | `tests/contracts/test_architecture_fitness.py::test_inv9_ban_list_filtering_applied_on_all_rendered_content` |
| INV-10 | **Email max width: 680px outer, 640px content** | `tests/contracts/test_architecture_fitness.py::test_inv10_email_template_width_constraints` |
| INV-11 | **Edition isolation:** An edition config change cannot affect another edition's output | `tests/contracts/test_architecture_fitness.py::test_inv11_edition_resolver_has_no_shared_mutable_state` |
| INV-12 | **ADO write-back is approval- and qualification-gated.** Comment, tag and field effects require explicit approval plus a qualified operation; current paths make zero provider calls. | `tests/contracts/test_architecture_fitness.py::test_inv12_no_raw_ado_write_calls_outside_writer` |
| INV-13 | **Echo-chamber guard:** Gather never creates signals for Vertex's own ADO revisions | `tests/contracts/test_architecture_fitness.py::test_inv13_echo_chamber_guards_exist_and_are_called` |
| INV-14 | **Vitality nudge cooldown:** Max 1 nudge per item per 14 days | `tests/contracts/test_architecture_fitness.py::test_inv14_nudge_cooldown_default_is_14_days` |
| INV-15 | **Uniform confidence field:** All Zone A advisory outputs (`ContradictionPacket`, `CatchupEvent`, `ForecastCalibrationModifier`, `InterventionProposal`, `SectionEvidenceBrief`, etc.) carry a `confidence` field from the standard four-level enum (`high/medium/low/none`). | Cross-cutting; enforced by focused advisory-model parity coverage in `tests/unit/test_confidence_parity.py` plus command/store coverage for proposal and brief flows |

**Program Event Ledger invariants (INV-DM):** the event-sourced ledger subsystem carries its own invariant family, enforced by `tests/contracts/test_import_boundaries.py` (AST scan), `tests/golden/test_ledger_projection.py` (determinism), and `tests/unit/test_ledger_*.py` (functional).

| INV-DM-1 | **Ledger append-only:** Event JSONL files are never modified after write, except for the §10.8 compliance redaction path (`ledger redact`) which atomically rewrites a payload with `{"redacted": true}` and registers the original hash in `.redactions.jsonl` | Code review + `verify_event_log` redaction-awareness; `redaction.py` is the sole registered exception in `test_state_reader_authority.py` |
| INV-DM-2 | **ULID monotonicity:** Every `event_id` ULID is strictly greater than the previous within a program | Enforced at write time in `ulid.py`; `verify_event_log` detects ordering violations |
| INV-DM-3 | **Hash chain integrity:** Every event's `prev_event_hash` must equal the envelope hash of the preceding event (genesis sentinel for the first); redacted events use their `original_envelope_hash` from the registry | `verify_event_log` in `event_log.py`; `tests/unit/test_ledger_event_log.py` |
| INV-DM-4 | **Projection determinism:** Replaying the same event log must always produce the same projection, regardless of ingestion order | Golden fixture test `test_qg_dm_2_projection_golden`; shuffle-property test |
| INV-DM-5 | **No wall-clock reads in projection:** `project_program_events()` is a pure function over the event log; no `datetime.now()` calls allowed inside the projection engine | `test_no_wall_clock_in_projection` in `tests/golden/test_ledger_projection.py` |
| INV-DM-6 | **Zone B/C discovery never writes events:** Zone B AI extractors (`src/ai/discovery/`) and Zone C M365 connectors (`src/m365/discovery/`) must never import or call the event write API (`write_event`, `write_events_atomic`, `index_event`, `append_jsonl_line`); only Zone A `discovery_run_recorder.py` writes ledger events | AST scan in `tests/contracts/test_import_boundaries.py::test_inv_dm_6_zone_b_c_discovery_never_calls_event_write_api` |

**Unqualified draft capture (RELO-W2.8o):** Resolved ordinary drafts bind their original retained fact pin, selected gather reference, query declarations, unevaluated fact entity refs and rendered item population in one integrity-checked capture. The draft checksum and captured manifest must agree before confirmation artifact construction. This does not certify source completeness, entity resolution, effective policy closure, principal/audience authority or all assessment inputs; those limitations are explicit and checksum-bound. Existing absent-capture compatibility and release gates remain unchanged.

**Program Fact Store invariants (INV-SG):** the signal-fidelity / fact-layer subsystem carries its own invariant family (INV-SG-1…13), enforced by `tests/contracts/test_signal_invariants.py`. The actively enforced set: INV-SG-1 (a fact promoted with no entity ref is rejected; program-level facts bind a `PROGRAM:` sentinel), INV-SG-3 (the Program Fact layer carries no `src.ai`/`src.m365` imports — Zone A placement), INV-SG-9 (program-scoped identity — no `issue_number`/`edition_id` as a primary key), INV-SG-10 (per-module fact-read allow-list — migrated current-state reads route through `load_program_facts()`), INV-SG-11 (a lower-precedence write contradicting a higher-precedence accepted fact is queued as a Proposed Revision, never a silent overwrite), INV-SG-12 (snapshot-pin drift detection), and INV-SG-13 (bitemporal append-only with real `as_of` time-travel). INV-SG-2/4/5/6/7/8 are forward-declared placeholders tied to gated phases (extraction depth, source-health enforcement breadth, AI drafting, learning loops) and activate when their owning feature lands.

**Context health invariants (INV-C):** `src/core/program_context.py` enforces 21 cross-file invariants across the 20 Plane 1 program files (workstream coverage, milestone completeness, role ownership, ADO binding, KB coverage, etc.), categorized into codes WS-01…KB-03. Violations are classified as `error` (L0–L2 impact) or `warning` (L3 impact). Context maturity level L4 = zero errors and zero critical warnings. Enforced programmatically at `load_program_context()` call time; surfaced by `vertex doctor --context` and projected into the fleet health report.

**Diagnostic compatibility boundary (RELO-W0.30c):** Doctor and fleet expose the current compiler's evaluation time and material context limitations. Failed evaluation is unavailable, not a measured L0 with zero errors; legitimate evaluated L0 and zero counts remain distinct. The current staged capability ladder is not reconciled with the canonical health meanings above, so diagnostic surfaces disclose that compatibility limitation rather than certify canonical health or a comparable context trend. This projection does not alter thresholds, source availability, review validity, business health or autonomy.

**Feature binding invariant:** No feature script may contain a hardcoded Microsoft email, `date(20XX,…)` constructor, ADO area path literal, or stub WI ID (9xxxxx range) that appears verbatim in a program file. Sole exception: the program file path itself. Enforced by `tests/contracts/test_feature_binding.py`.
**Design principles for AI, source, actuation and measurement work:** these bind every change to those planes (Tech Spec §1).

| Decision class | Required mechanism |
|---|---|
| Routine closed-set classification | Deterministic, or certified local with abstention |
| Structured provider data | Deterministic parsing and typed validation |
| Semantic extraction from bounded residual text | Certified economy model first |
| Cross-source causal synthesis and executive narrative | Frontier model, once, over bounded compiled context |
| External mutation | Deterministic state machine only |
| Output scoring and truth invariants | Deterministic |
| Semantic prose quality | The same synthesis call or a certified local judge; no default second frontier critic |

- **Reuse before build.** New capability extends `ProgramReality` and the Program Fact Store, the UIL/REV source ports, `DeterministicContextCompiler`, `route_through_tiers`, `AISchemaGateway` and the AI release audit, the durable outbox, the cockpit measurement and trust models, and the L0–L4 ladder (§18.1). It must not introduce a parallel truth store, connector registry, release ledger or mutation handler.
- **Honest degradation.** Every degraded path states what failed, which records or targets are affected, whether the result is complete, the last confirmed data time, the fallback used, whether the output is blocked, advisory or safe, and the exact next operator action. Empty output is not success. Disabled AI is neither remote-provider nor frontier-model avoidance. A configured source is not a complete source.
- **Deterministic authority, probabilistic proposal.** Models may propose causal explanations, risk hypotheses, inferred dependency candidates, decision tradeoffs, audience-tailored prose and ambiguous action/decision extraction. Models may not establish source completeness, explicit ADO relation direction, target revision or current state, schedule arithmetic, approval validity, budget availability, idempotency or receipt state, or a quality-gate outcome.

**Invariant effectivity:** An invariant below whose enforcement is tagged `open:` is a target-state requirement owned by that work package. Until the package closes, the architecture-fitness suite asserts only the invariant's containment form — no new violation is introduced (for INV-RELO-1: no new provider-bound call site bypasses the runner) — and never the unreachable full form, which would stay permanently red. While the system is partially migrated, every surface must disclose which guarantees currently hold and which do not, label mixed-mode artifacts as such, and keep each path still on legacy behavior behind a kill switch.

**Operational reliability invariants (INV-RELO):** AI economy, source truth, actuation, measurement and runtime invariants. IDs are stable and are cited by `scripts/verify_relo.py`.

| ID | Invariant | Enforcement |
|----|-----------|-------------|
| INV-RELO-1 | Every provider-bound AI request passes through `StructuredFeatureRunner` (`src/ai/structured_feature_runner.py`) | Containment: `tests/contracts/test_ai_call_site_ratchet.py::test_provider_invocations_match_function_inventory` (syntactic ratchet against `governance/ai-call-inventory.md`) and `tests/contracts/test_ai_router_is_only_path.py::test_ai_router_is_only_frontier_sdk_path`. Full form: AST contract plus runtime trace assertion (open: RELO-W1.6) |
| INV-RELO-2 | Every provider-bound request has a persisted, bounded V2 context manifest (Tech Spec §2) | Current: `src/core/context_compiler.py` `_persist_manifest_best_effort` persists content-addressed v1 manifests best-effort. Full form: release gate and cockpit check fail on a missing or unpersisted V2 manifest (open: RELO-W1.6) |
| INV-RELO-3 | A hard injection or privacy exclusion cannot be overridden by `required=True` | Injection: `tests/unit/test_context_compiler.py::test_hard_injection_signal_on_required_span_rejects_compilation`. Privacy-exclusion precedence contract test (open: RELO-W1.6) |
| INV-RELO-4 | Model output is schema- and semantic-validated before cache persistence | `tests/unit/test_structured_feature_runner.py::test_runner_validates_serialized_released_cache_payload_before_recording`, `::test_double_provider_outage_never_becomes_success_or_enters_release_cache`. Remaining non-runner call sites (open: RELO-W1.6) |
| INV-RELO-5 | No remote provider call — economy or frontier — starts without an atomic call-slot and worst-case-cost reservation | `tests/unit/test_ai_cost_guard.py::test_call_reservations_are_atomic_across_concurrent_clients_and_settle_once`; `tests/unit/test_fallback_budget.py::test_fallback_chain_reserves_worst_case_once_before_first_dispatch`. Separate remote and frontier ceilings (open: RELO-W1.10) |
| INV-RELO-6 | Routine routing/classification cannot be frontier-only; a temporary opt-out is a non-certifying `PolicyExemption` (Tech Spec §2) that expires to the compliant fallback or typed unavailable | Containment: `tests/contracts/test_phase4_frontier_eligible_enforcement.py::test_resolve_ai_deployments_for_feature_empty_when_disabled`. Exemption lifecycle and call-site test (open: RELO-W1.10) |
| INV-RELO-7 | A source result is `FULL` only when permission-probed, fully enumerated, exact targets hydrated and its checkpoint persisted | Containment: partial or unverified ADO discovery cannot advance latest-FULL (`tests/unit/test_ado_discovery.py::test_malformed_wiql_preserves_observations_and_registry`). Source coverage contract for every source (open: RELO-W2.5) |
| INV-RELO-8 | Missing source IDs or timestamps are quarantined, never fabricated | `tests/unit/test_workiq_evidence_bundle.py::test_missing_workiq_identity_is_quarantined`; `tests/integration/test_rev_e2e.py::test_invalid_source_time_is_quarantined_before_staging`. Remaining M365 providers (open: RELO-W3.3) |
| INV-RELO-9 | Every authoritative dependency edge uses a supported provider relation contract and hydrated endpoints | `src/core/ado_relations.py` `KNOWN_RELATION_TYPES` and `relation_quarantine_errors`; `tests/unit/test_ado_relations.py::test_unknown_relation_is_quarantined_without_traversal_or_dependency_guessing` |
| INV-RELO-10 | A status surface cannot contradict deterministic risk, schedule, completion or evidence invariants | Containment: `tests/unit/test_w4_verdict_authority_cutover.py::test_w41_verdict_oracle_negative_paths_and_parity_conflicts`. Every surface on the shared `ProgramVerdict` (open: RELO-W4.2) |
| INV-RELO-11 | Every external effect is initiated by one durable intent and ends with a durable reconciled receipt | `tests/contracts/test_relo_actuation_single_path.py::test_direct_dispatch_is_blocked_by_default`, `::test_retired_direct_provider_calls_are_absent_from_command_paths`; the editorial-newsletter journal binds a human-run save intent to one matching observation, while agent reads never carry write authority. Failed or ambiguous saves remain open for explicit reconciliation. Magazine route reachability is contract-tested. Authoritative live terminal receipt for every operation remains open (RELO-W5.5; D/Q evidence `TODO-VERIFY`) |
| INV-RELO-12 | An uncertain mutation is reconciled before any retry | `tests/contracts/test_outbox_create_fault_matrix.py::test_item3_ambiguous_exception_after_dispatch_goes_uncertain_not_retried`; `tests/contracts/test_w5_fault_replay.py::test_fault_replay_is_deterministic_and_contains_provider_effects`. Non-create operations (open: RELO-W5.4) |
| INV-RELO-13 | Accuracy metrics never mix import, synthetic, replay, shadow and live-extraction populations | Metric population contract (open: RELO-W6.1) |
| INV-RELO-14 | Remote-provider and frontier avoidance exclude disabled, blocked, skipped and non-routine invocations | Containment: `tests/unit/test_cockpit_view_models.py::test_frontier_avoidance_requires_qualified_measurement`; `tests/unit/test_relo_w6_qualification.py::test_routing_evidence_counts_cache_separately_and_preserves_missing_population`. Certified economics contract (open: RELO-W6.3) |
| INV-RELO-15 | No artifact with a blocking quality-gate failure is send-ready or recipient-addressed (generalizes INV-6 beyond QG-8) | `tests/contracts/test_relo_output_release.py::test_blocked_draft_has_no_recipients_and_visible_gate_reason` |
| INV-RELO-16 | Code deletion follows passing characterization, shadow and rollback gates | Work-package `retirement` and `rollback` fields in `governance/relo-work-packages.yaml`; CI ratchet (open: RELO-W6.5) |
| INV-RELO-17 | Every operational claim names its denominator, measurement window and confidence/evidence class | Cockpit and spec-drift checks (open: RELO-W0.12) |
| INV-RELO-18 | Every `FULL` source result is relative to one immutable, versioned `SourceScopeContract` | Source contract and verifier (open: RELO-W2.8) |
| INV-RELO-19 | Every released artifact and actuation intent references one immutable `RunEvidenceSnapshot` | Containment: ordinary report output captures an `unqualified_capture` snapshot and confirm rejects malformed or mismatched captures (`tests/unit/test_run_evidence_contracts.py::test_invalid_declared_capture_fails`). Qualified capture and outbox binding (open: RELO-W2.8) |
| INV-RELO-20 | Material evidence cannot silently bind to an entity below the certified binding threshold | `src/core/rev/entity_binding_gate.py` `evaluate_binding` (`PRECISION_FLOOR`, `COVERAGE_FLOOR`); `tests/contracts/test_s6_entity_binding_gate.py`. Certified threshold and candidate queue (open: RELO-W6.9) |
| INV-RELO-21 | Risk precision cannot certify without material-risk recall, coverage and minimum-denominator gates | Quality metric contract (open: RELO-W6.9) |
| INV-RELO-22 | A semantic effect is unique across intents; retry is permitted only by the operation's capability contract | `src/core/operation_capabilities.py` `OPERATION_CAPABILITIES` and `lookup_capability` (unregistered operations refuse with `unknown_capability`); `tests/contracts/test_create_intent_idempotency.py::test_distinct_intent_adopts_completed_semantic_effect_owner`. Approved per-operation retry contracts (open: RELO-W5.8) |
| INV-RELO-23 | Source authorization and classification cannot be widened by synthesis, caching, audience resolution or standing policy | Containment: classification ceiling in `src/core/privacy_filter.py` `is_fact_visible`. ACL propagation and recipient gate (open: RELO-W5.9) |
| INV-RELO-24 | Feedback never changes production behavior without a versioned proposal, offline evaluation, approval and rollback | `src/core/governed_feedback_lifecycle.py`; `tests/unit/test_governed_feedback_lifecycle.py::test_lifecycle_requires_all_governance_gates_and_rolls_back`. Legacy learning paths (open: RELO-W6.11) |
| INV-RELO-25 | Incremental projections and deterministic full rebuilds agree for the same snapshot | `tests/contracts/test_incremental_projection_write_hook.py::test_competing_incremental_hooks_match_full_projection`; `::test_four_writers_scale_matches_full_rebuild_after_incremental_folds` adds 600 events on 200 entities; `::test_four_writers_hook_overlap_smoke` adds 12 events on 4 entities and asserts hook overlap. Live scale, verdict and dependency projections (open: RELO-W2.10) |
| INV-RELO-26 | Production tier decisions stream durably; buffer truncation or sink failure is visible and invalidates certified telemetry coverage | `tests/contracts/test_tier_decision_persistence.py::test_streaming_beyond_ring_capacity_persists_every_decision`, `::test_durable_sink_failure_is_counted_without_breaking_routing` |
| INV-RELO-27 | A required-source waiver may allow a disclosed degraded artifact but cannot satisfy full-vision closure | `scripts/verify_relo.py` `assess_terminal_state`. Terminal-state verifier (open: RELO-W6.12) |
| INV-RELO-28 | A scheduled job cannot exceed the source, model, publication, approval or mutation authority of the same interactive command | Scheduler/CLI authority test (open: RELO-W3.9) |
| INV-RELO-29 | No remediation terminal state is reported as completion of the product vision | `scripts/verify_relo.py` closeout disclosure; `tests/unit/test_verify_relo_terminal_state.py::test_valid_inputs_report_observable_counts_without_terminal_state` |

### 18.1 Maturity Levels

`program.yaml -> maturity_level` is the product-level switch that expresses which operating envelope Vertex has earned for a given program. It does not waive deterministic validation, archival, audit, or rollback requirements.

| Level | Meaning | System authority | Human role | Promotion evidence |
|------|---------|------------------|------------|--------------------|
| **L0** | Deterministic compiler | Gather, render, validate, and archive only through deterministic handlers | Drives every step | Baseline mode; `maturity_level` must remain within the governed L0-L4 range |
| **L1** | Advisory detection / reality engine | Surface anomalies, contradictions, and other advisory detections | Review, ignore, or act | Advisory false-positive proxy remains acceptable across 5 scoped sessions |
| **L2** | AI-assisted proposal staging | Draft comments, nudges, briefs, and similar proposals without writing externally | Explicitly approve or reject each proposal | Proposal acceptance rate stays at or above the earned threshold, governance plane is live, and quality gates remain enforced |
| **L3** | Governed bounded automation | Apply explicitly approved writes within a bounded blast radius | Approve bounded batches and retain halt/rollback control | Persisted prior acceptance stays high, every audited write records blast radius, and rollback path is documented |
| **L4** | Scheduled low-risk autonomy | Run specific low-risk action types on schedule under standing policy | Receive audit trail and halt if needed | One action type proves a sustained L3 history and remains contradiction-free across the validation window |

**Operationalization in `vertex maturity-check`:**

- L1 is currently operationalized as a false-positive proxy of `rejected / (accepted + rejected)` over the latest 5 issue-scoped sessions, with `<= 20%` treated as acceptable until a dedicated PM-review ledger exists.
- L2 proposal-staging readiness is operationalized as `>= 70%` accepted outcomes across the latest 10 issue-scoped proposal windows, plus governance-plane and quality-gate checks.
- L3 bounded-write readiness is operationalized from `journal/autonomy_audit.jsonl`: one accepted `l3`/`l4` action type must carry `prior_acceptance_rate >= 90%` plus non-empty `blast_radius` and `rollback_mechanism` metadata.
- L4 scheduled autonomy is operationalized from autonomy-audit history plus contradiction state: one accepted `l3`/`l4` action type must show at least 10 recorded cycles, and current contradiction state must be empty before the standing-policy window is considered earned.

**Approval contract:** L2 and L3 remain author-approved modes. L4 is the first standing-policy mode, but all external writes still flow through deterministic command handlers, emit autonomy-audit entries first, and preserve a documented rollback path.

**Context maturity vs. autonomy maturity:** The `program.yaml → maturity_level` autonomy ladder (L0–L4 above) is distinct from the context maturity level (also L0–L4) computed by `load_program_context()` from Plane 1 file quality. Context maturity measures *how well the program files are authored*; autonomy maturity measures *how much authority Vertex has earned to act*. `vertex doctor --context` reports context maturity; `vertex maturity-check` reports autonomy maturity. Confirm warns if context maturity has regressed since the prior confirmed issue.

**Two-lane evaluation harness:** promotion/demotion evidence is gathered through two separated lanes, per `(program_id, proposal_class)`. A **CI regression lane** gates every code/prompt merge against a synthetic fixture corpus — fast, deterministic, always-on. A **human-holdout lane** gates enforce-mode promotion itself — real labeled outcomes from a human reviewer, never a synthetic fixture. An LLM-as-judge may assist the holdout lane's diagnostics (surfacing likely-mislabeled cases for human review) but is never treated as sole ground truth for a promotion decision — only a human holdout label counts. `vertex cockpit`'s trust view (§9.28) surfaces current level, precision, acceptance rate, and promotion evidence per proposal class.

**RELO-W6 qualification evidence:** `scripts/verify_relo_w6.py` creates value-free enrollment packets and mechanically verifies RELO-W6.1-W6.12 without collecting or authenticating private evidence. Study enrollment requires frozen dual-label/model-assisted labeling, explicit human adjudication, risk and dependency strata and post-RELO source diversity. The former eight-cycle/49-day fixed study is retired: each eligible program cycle records the L-15 measures against that program's pre-registered manual baseline, and the frozen rolling window and thresholds determine T3 evidence. Routing enrollment keeps deterministic/local coverage separate from cache reuse and reports the unavailable or below-floor case rather than claiming avoidance. Blind output UAT records only artifact identity and checklist state locally; live Outlook/projector observations and reviewer decisions remain owner evidence.

Retirement packets must name replacement paths, caller inventories, shadow/tests, dependency readiness and rollback evidence. Maturity transitions are append-only per proposal/action class; governed feedback remains typed and cannot self-update. Continuity, scale/restore and terminal-state packets fail closed on missing frozen profiles, hash parity, owner decisions or operator proficiency. A mechanically complete packet is `owner_review`, not production qualification; synthetic tests never satisfy a live evidence gate.

---

## §19 Success Criteria

### 19.1 Functional Completeness

Evidence refresh: full execution evidence is recorded in `governance/test-evidence.md` (the canonical evidence log); `output/__green_run.txt` is a stale local artifact and the count there must not be cited — see `scripts/check_spec_drift.py` `p9-dead-green-run`. The current suite shape is computed at CI time by `scripts/derive_spec_counts.py` (WS-9 step 2 deliverable). Command-level and operational-proof criteria below still require their own targeted verification.

Automated criteria below use an isolated copy of the tracked `programs/_templates/example_tpm/` synthetic fixture, not a live program. Private per-program operational qualification is separate acceptance evidence and never becomes a GitHub fixture.

| Criterion | Verification |
|-----------|-------------|
| `vertex report --edition example_tpm_weekly --dry-run` produces a synthetic issue from V2 paths | Run command in the isolated fixture root and inspect HTML output |
| Tracked daily-profile fixture produces condensed output | Run its synthetic contract/golden test and verify street-altitude rendering |
| Tracked deck-profile fixture produces deck Markdown | Run its synthetic contract/golden test and verify satellite-altitude filtering |
| Tracked quarterly-profile fixture produces a lookback | Run its synthetic archive contract and verify aggregation |
| `vertex gather --program example_tpm` writes fixture signals + trajectories | Inspect only the isolated fixture `journal/` and `trajectories/` |
| `vertex gather --program example_tpm --extract-evidence` populates fixture `evidence_store.jsonl` | Inspect the isolated fixture file; entries have `confidence > 0` |
| `vertex enrich --edition example_tpm_weekly --dry-run` prints lane evidence without writing | Run command, verify no fixture `evidence_store.jsonl` was written; output contains lane names |
| Trajectory analysis detects ≥2 ETA slips as `eta_drift` | Unit test with fixture data |
| `vertex triage` produces readiness checklist with readiness score | Run command, verify all data sources aggregated |
| `vertex confirm` archives snapshot and extracts claims | Run command, verify archive + `claims.jsonl` |
| `vertex nudge --program example_tpm --dry-run` writes a full-hygiene EML draft | Run command, inspect only the isolated fixture `nudge/drafts/` |
| `vertex propose --edition example_tpm_weekly` writes `proposals.jsonl` with pending section revisions | Run command, inspect the isolated fixture proposal store |
| `vertex review-proposals --edition example_tpm_weekly --resolved-only` renders proposal history after decisions are recorded | Run after resolving synthetic proposals and inspect the fixture review HTML |
| `vertex apply-proposals --edition example_tpm_weekly --accept-modified <section_id>=<text>` writes reviewed narrative text and preserves accepted proposal history | Apply the synthetic proposal and inspect narrative plus proposal history |
| `vertex doctor --edition example_tpm_weekly --check-auth` surfaces optional-integration readiness and persisted capability state | Run command, verify fixture readiness plus capability warnings |
| ADO comment/tag/field proposal fixture preserves exact local intent and binding | Inspect synthetic proposal evidence; no provider call is permitted |
| ADO comment/tag/field apply fixture refuses before provider access | Assert the operation is `refused_unqualified` and the provider mock saw zero calls |
| `vertex vitality` produces per-owner composite scores | Run command, verify freshness/richness/leakage |
| Shared knowledge changes reflected in two isolated synthetic programs | Edit the fixture shared-knowledge root and verify both fixture programs |
| `vertex hints --edition example_tpm_weekly --issue N` surfaces narrative delta hints and author accept/reject/modify flow | Run command, verify fixture `hints.jsonl` |
| `vertex decisions governance show --program example_tpm` renders DFD date, escalation state, and LT commitment | Run command, verify fixture governance YAML |

### 19.2 Quality Assurance

| Criterion | Verification |
|-----------|-------------|
| Full test suite passes | Latest full execution evidence: see `governance/test-evidence.md`; current suite collection count is computed at CI time by `scripts/derive_spec_counts.py` (do not hardcode) |
| Zone boundary enforced | `tests/contracts/test_import_boundaries.py` passes |
| `vertex doctor --kb` validates knowledge integrity | No structural errors |
| Synthetic dry-run smoke completes | `vertex report --edition example_tpm_weekly --dry-run` succeeds in an isolated copy of the tracked template; live-program qualification remains private |
| V-11 production readiness | All coding-implementable workstreams (WS-1…WS-25) code-complete; contract tests + unit tests passing (exact counts derived at CI time by `scripts/derive_spec_counts.py`; as of 2026-06-16: ~1,259 contracts + ~4,700+ unit); remaining items are OPERATOR/HUMAN GATE/CALENDAR gates in the private ADR-0021 work ledger |
| RELO-W6 local qualification enrollment | Every W6.1-W6.12 packet has a strict template/verifier; nonlocal owner/live/provider/UAT/restore evidence remains explicitly unassessed |

**Effectiveness goals:** (1) true and proven: what leaders are told is right and can be shown to be; (2) nothing important missed; (3) early: leaders hear in time to act; (4) worth the effort it takes. Results for these goals are never combined into one score. Vertex does not compute them.

### 19.3 Phase Scope Boundaries

**Phase-1 deliverables:**

- Support explicitly configured KPI bindings, ADO-anchored slices, per-DRI hygiene nudges, bounded ADO fetches and an operator-driven cadence.
- Validate source access and query readiness for each deployment. Keep actual query identifiers, endpoints, databases, source counts, probe results and access limitations in private configuration and qualification evidence; public examples do not certify a live deployment.

**Phase-2 deferrals:**

- Unattended automation, AOAI narrative generation as default, Graph app-only send, headless/SPN auth, inline rendering of the 2 remaining `render_as: table` KPIs, row-returning Active-Incidents siblings, 4 Repair-Team-SLI-SLO queries, and the dashboard-catalog production tooling (`dashboard_catalog.py`, promotion script) are deferred to later phases tracked in the private ADR-0021 work ledger.

---

### 19.4 Launch acceptance

Launch acceptance qualifies the launch profile defined in §9 "Launch-profile requirements". `RVX-G1`..`RVX-G8` are feature acceptance gates: they supplement, and never replace, runtime `QG-*` gates and RELO certification, and they are not runtime gate identifiers. No new gate registry, state machine or runtime "READY" value is introduced. Gate progress is tracked in the work ledger (one parent per gate), not in this spec.

**Readiness tiers.** Tier qualification is per program; a tier is never a claim about an unqualified program or profile.

| Tier | Name | Meaning |
|---|---|---|
| T1 | Operational (production ready) | One live weekly cycle runs end to end on fresh data from a frozen, CI-verified candidate: the output is reviewed, confirmed, backed by a trusted baseline, rendered, delivered by the TPM and restorable from an off-host copy. The platform and cycle are safe, green and private |
| T2 | Advisory operational | All launch obligations that do not require elapsed observation pass. Calendar-bound evidence is collecting or blocked. Safe advisory use is permitted; no full-launch, full-autonomy or efficiency claim is made |
| T3 | Launch qualified and vision closure | Gates and goals requiring matched cohorts, recurring evidence or observation windows pass; the supported profile reaches `RELO_PROFILE_COMPLETE`, and the separate product-vision gate reaches its own explicit owner decision |

Each tier claim uses one approved private acceptance record under the approved evidence home. The record binds the candidate commit SHA, configuration and policy file hashes, issue and source snapshot where relevant, evidence-file hashes, approver, approval date and approval reference. A pending or rejected owner disposition cannot support a terminal-state claim. T1/T2/T3 are qualification tiers, not new runtime states: T2 projects to `ADVISORY_OPERATIONAL`; T3's profile and product-vision decisions remain separate.

For the RELO terminal-state projection, the acceptance record also declares `record_id`, `program_id`, `candidate_sha`, `requested_terminal_state`, `captured_at`, owner disposition, digest-addressed artifacts and the exact W6.12 evidence predicates. The packet builder and verifier use a separately supplied reviewed binding for the program, candidate, acceptance-record ID, full acceptance-record digest, projected-packet digest and accepted L-12 decision identity. Missing, partial or mismatching binding is `not_assessed`; a packet cannot qualify itself by changing binding fields. `ADVISORY_OPERATIONAL` lists every unavailable metric or capability, including explicit acceptance-record limitations and every failed or unavailable advisory predicate, rather than converting any gap to a pass. The verifier never authenticates the approver or private evidence.

**Outcome measures.** RVX-D08 freezes baselines, numeric targets and windows before each comparison; unknown values stay unknown, and failed or abstained cycles remain in denominators.

| Goal | Measure | Pass condition |
|---|---|---|
| RVX-GOAL-EFFICIENT | Per-program operator/DRI minutes, queue age and total cost against that program's frozen manual baseline | L-15's pre-registered rolling window and workflow population; 95% lower confidence bound above 80% quality-adjusted admin-time saving |
| RVX-GOAL-EFFECTIVE | Decision latency, warning lead time, overdue commitments, verified business closure, false-escalation/correction burden | Frozen improvement thresholds met; a created task is not a completed obligation |
| RVX-GOAL-ACCURATE | Source/claim reconciliation, omissions, wrong-entity binding, metric parity, conflict visibility | Zero unsupported material released claims or cross-surface conflicts; applicable confidence-bound/recall/coverage gates pass |
| RVX-GOAL-ROBUST | Recovery, duplicate/wrong/stale effects, queue/resource bounds at the frozen envelope | Zero forbidden effects; complete restore within declared RPO/RTO; approved operating budgets pass |

**L-15 rolling-window authority.** L-15 is the canonical T3 measurement protocol: it pre-registers each program's eligible workflow population, manual baseline, measure definitions, rolling-window size, thresholds, exclusions and recertification triggers before eligible observations. The selected window is the only admissible T3 efficiency window; retrospective cycle counts, a different cohort, or an alternative window cannot substitute for or silently rewrite it.

**Gates.**

| Gate | Pass condition | Blocking result |
|---|---|---|
| RVX-G1 — Authority and durability | Durable private decisions, independence, ledger and manifest; RVX-FR-18 disclosure disposition | No activation beyond separately authorized containment; no GitHub upload with prohibited or unknown eligibility |
| RVX-G2 — Workspace and recovery | Every program home resolved under the approved layout (repository-backed operating homes or validated external homes; no new home inside a checkout without an owner decision); unambiguous identity/edition; scoped shared dependencies; coherent recovery proven | No production workspace cutover |
| RVX-G3 — Evidence and metrics | Honest identity/time/coverage; contract-valid metrics; explicit unresolved gaps | No unqualified source or metric correctness claim |
| RVX-G4 — Cross-surface truth | Every enabled launch-manifest consumer uses one reproducible pin/verdict, the RVX-FR-03 policy table, atomic review binding and safe output gates | No launch-profile publication qualification |
| RVX-G5 — Review and outcomes | Accountable packet/reply review within ratified capacity; enabled-operation fault contracts and business closure proven | Unqualified operations remain draft/manual/disabled |
| RVX-G6 — Quality and economics | Actual AI callers qualified; matched operating cohort meets frozen quality/time/cost budgets | No AI-feature or launch-efficiency graduation |
| RVX-G7 — Maintainability | Synthetic clean-clone/onboarding, program-neutral publication candidate, pre-upload/package guards, layout usability, caller retirement, RVX-FR-20 loop, supported environment, current touched-area governance/runbook evidence | Ineligible candidates cannot upload; failing scope cannot claim completed convergence or launch |
| RVX-G8 — Extensions | Scheduled or self-service authority plus fault/privacy gates pass independently | Base qualification does not authorize an extension |

**Gate rules.**
- The acceptance record declares applicability separately for local edits/preservation, exact publication candidates, production cutover, feature qualification and launch qualification. A gate is not applicable only under a documented scope decision that removes no mandatory launch obligation.
- Local design or containment approval is not GitHub publication approval; publication approval never grants live-operation authority or closes failed qualification.
- External-effect qualification is per enabled entry point and operation. A denied, missing, expired, mismatched or revoked approval must resolve to zero provider calls; a qualified approved path must succeed only for the exact operation and matching retained/promoted admission. Proof for one command, adapter or batch rule cannot qualify a different entry point.
- RVX-G7 checks semantic currency: touched threat/privacy, evidence, runbook, instruction and compatibility contracts name the evaluated version and are updated or carry an approved no-impact rationale. No operation passes on a stale green check when its material maintenance is overdue.
- A qualification expires or is constrained by the recertification triggers in §16 "Launch operating envelope and continuing qualification"; restoring it requires evidence for the affected contracts.
- The private acceptance record states the qualified profile and program, features that remain advisory/disabled/manual, mandatory source limitations and valid waivers, and whether broader RELO criteria are met. While a WorkIQ waiver applies, `RELO_PROFILE_COMPLETE` is not claimed; advisory operation is never relabeled full readiness (RVX-D03).

**Traceability.**

| Requirement | Acceptance scenarios | Gates |
|---|---|---|
| RVX-FR-01 | T05, T20, T26 | G2, G7 |
| RVX-FR-02 | T02, T03, T27, T35 | G2 |
| RVX-FR-03 | T01, T03, T10, T28 | G3, G4 |
| RVX-FR-04 | T04, T05, T22 | G2 |
| RVX-FR-05 | T06, T07 | G3 |
| RVX-FR-06 | T08, T09 | G3, G4 |
| RVX-FR-07 | T10, T11 | G4 |
| RVX-FR-08 | T12, T13, T29 | G4 |
| RVX-FR-09 | T11, T14, T29 | G5 |
| RVX-FR-10 | T15, T22 | G5 |
| RVX-FR-11 | T16, T21 | G6 |
| RVX-FR-12 | T09, T10, T12, T17 | G4 |
| RVX-FR-13 | T19, T20, T36 | G7 |
| RVX-FR-14 | T18, T21, T22, T30, T31, T32 | G6, G7 |
| RVX-FR-15 | T25 | G7 |
| RVX-FR-16 (extension) | T23 | G8 |
| RVX-FR-17 (extension, deferred) | T24 | G8 |
| RVX-FR-18 | T19, T20, T25, T33, T34, T38 | G1, G7 |
| RVX-FR-19 | T02, T17, T21, T22, T35, T36, T37 | G2, G5, G6, G7 |
| RVX-FR-20 | T11, T13, T36, T39–T44 | G4, G5, G6, G7 |

T24 applies only to the RVX-FR-17 extension. T39–T44 also cover the maintained-state obligations of RVX-FR-04/08/09/13/14/15.

**Acceptance scenarios.** `RVX-T*` are evidence specifications, not test-function names; ledger cards bind each to exact executable tests or private operational records. Overlapping assertions reuse existing tests.

| ID | Scenario and required assertion |
|---|---|
| RVX-T01 | Failed risk read, individual score, config or ledger input → affected outcome unknown/degraded; no silent omission or default success; bounded empty stays distinct |
| RVX-T02 | Selected workspace with every supported command → scoped reads/writes, no cwd/repo/package fallback; conflicting roots or duplicate bare editions fail before access |
| RVX-T03 | Primary authority resolution fails → no file-backend fallback; declared legacy mode still works |
| RVX-T04 | Backup with stores outside `programs/` → manifest includes them; omitting a required store fails scope verification; program A backup includes required shared versions, excludes program B |
| RVX-T05 | Interrupt backup/migration/restore at each boundary → idempotent resume, source preserved, no dual writer or torn cross-store snapshot |
| RVX-T06 | WorkIQ/Kusto/ADO date defaults, replay, same-conversation messages, meeting occurrences, aliases, native-ID discovery → honest time/granularity; no false corroboration, merge or duplicate obligation |
| RVX-T07 | Each adapter: empty vs not-run, truncation, expired cursor, throttling, schema/capability drift, revoked/deleted/moved records, partial hydration → checkpoint/replay/anti-entropy preserve evidence and explicit coverage |
| RVX-T08 | Multi-row, weighted-ratio, percentile, empty and stale KPI fixtures → exact contracted values and quality across all consumers |
| RVX-T09 | Metric definition change and late correction → incompatible trend breaks visibly; old publication unchanged; correction linked |
| RVX-T10 | Same pin/policy across report, brief, cockpit and review → identical visible facts/status; missing/conflicting evidence not omitted |
| RVX-T11 | Evidence/override/config/policy/audience change or approval revocation before commit/dispatch → stale material approval rejected atomically; equivalent presentation changes proven; conservative program-scoped invalidation without fleet-wide re-review |
| RVX-T12 | Irregular dated observations in both trend callers → no fabricated weeks; date margins handle calendars, unknowns and overdue forecasts without criticality or total-float claims |
| RVX-T13 | Shared deliverable, re-baseline, workstream split/merge/closure, owner change → stable lineage, correct dated rollup, acknowledged/overdue dependency obligations |
| RVX-T14 | Meeting/DRI packet/reply replay; stale, spoofed or ambiguous reply; correction, cancellation, reopening → one obligation; distinct remote-effect and business-completion evidence; legitimate recurring occurrences stay distinct |
| RVX-T15 | Each enabled operation: response loss, crash, revision/approval expiry, wrong target/audience, partial multi-effect success, manual reconciliation → no duplicate, unauthorized or stale effect; a returning original host cannot dispatch |
| RVX-T16 | Each migrated AI caller: budget/context overflow, insufficient/injected evidence, invalid output, outage, cache, model/prompt drift → typed fallback/abstention; omission, quality and cost gates hold |
| RVX-T17 | Blocked/partial output and restricted audience → clear reason, safe draft recipients, confirm block, no forbidden disclosure |
| RVX-T18 | Fresh clone without private data → mandatory fixture workflows run; expected warnings distinguishable from traceback/import crash |
| RVX-T19 | Supported install from another cwd → sealed resources resolve, no mutable install writes; built package passes RVX-FR-18 before any upload |
| RVX-T20 | Commands/tests, child scripts and redirection under write guards → no private output in checkout/install/cwd; only declared private/temp roots; no tests on live data |
| RVX-T21 | Expected/stress single and fleet shapes → latency, memory/locks, cost, storage/restore growth and combined operator time within ratified budgets |
| RVX-T22 | Restore with pending effects and old privacy state → coherent shared prerequisites, no resurrected disclosure/approval, reconciliation, RPO/RTO proof; test clone never dispatches; no overwrite of live shared authority; old-host exclusion before replacement dispatch |
| RVX-T23 | Scheduled host stops or credentials expire → independent observer alerts the owner; no fallback identity |
| RVX-T24 | Self-service authorization revoked between cache and response → denied/redacted without leaking counts, citations or evidence |
| RVX-T25 | Caller/alias/credential migration ratchets → private constants/codenames absent from the publication candidate without publishing a denylist; retired paths unreachable |
| RVX-T26 | Cleanup inventory → unknown/held/authoritative data preserved; hash or concurrent-edit mismatch invalidates the plan; no broad-path deletion |
| RVX-T27 | Read-only commands against absent/corrupt stores → no DB or schema creation; supported connection/journal/backup policy and install/schema matrix pass |
| RVX-T28 | Stale/missing/conflicting/shared-entity inputs, expired override, failed score → RVX-FR-03 policy table; explain keeps both sides; evidence loss never improves confidence or risk |
| RVX-T29 | Ordinary loop on isolated fixtures including DRI feedback, decision/intervention and verified outcome; stress queue/absence → capacity triggers fire without hiding material work |
| RVX-T30 | Existing-cohort parity, publication freeze and hardlocks (private) → locked history unchanged; no shadow effects; private comparisons never become public fixtures |
| RVX-T31 | Required assertion disabled or gate bypassed → qualification fails; no orphaned or duplicate closure; launch manifest and goals resolve to evidence |
| RVX-T32 | Provider/policy/workload drift or operator absence → affected qualification constrained; redacted correlated diagnosis; handover/reinstatement evidence verified |
| RVX-T33 | Synthetic private values seeded in code, comments, templates, governance, metadata, an earlier outgoing commit, renamed/forced-added files, PR text and a package → blocked before upload; scanner failure or unknown also blocks; manual and agent publication obey the same boundary |
| RVX-T34 | Private workspace beside a synthetic checkout → init/run/build/test and broad-staging simulation cannot publish private files; no private denylist or real evidence in public CI; agent/tool state cannot enter staging |
| RVX-T35 | Same program ID in two workspaces, same edition name in two programs, invalid/case-colliding ID, junction escape → exact context or pre-I/O error; no shared facts, cache, credentials, approvals or effects |
| RVX-T36 | New operator: sealed template → isolated sandbox → first issue; finds edit/review/managed paths and recovery scope; pauses/archives/renames safely; no code or ignore-rule changes |
| RVX-T37 | Declared multi-program profile with heavy/archived programs and one failing/throttled program → fair bounded progress; isolated costs, locks and credentials; lazy fleet lookup; sustainable backlog |
| RVX-T38 | Exposure rehearsal → current/history/identity/artifact disposition with owner-approved remediation; sensitive values never repeated on GitHub; removing HEAD or changing visibility alone cannot pass |
| RVX-T39 | Missing/invalid review dates, date-only edits, bogus changelog/snapshot artifacts, malformed WorkIQ metadata, literal threshold boundaries → explicit unknown/gap; no maturity/freshness promotion; earlier blockers kept; source health not conflated with context review |
| RVX-T40 | Solicitation → attributed reply → exact-revision review/apply → verified resolution; stale, spoofed or conflicting replies and intervening edits rejected; reopen yields one logical gap; origin-unverified replies stage only |
| RVX-T41 | New authored file/context class, shared knowledge, people/audience/query bindings, policy overrides → review coverage or explicit unclassified/N/A; content/cross-file invalidity fails despite a valid schema version; malformed policy never defaults |
| RVX-T42 | Authored change/revert and goal/owner/source transition → attributable history, preserved editorial content, safe restore, scoped approval invalidation; controlled compare-and-set precedes write; direct edits detected before pin or release |
| RVX-T43 | Repeated high-churn cycles, aging/compaction, operator absence → context/queue/maintenance budgets pass; missing evidence stays unavailable; full and incremental rebuilds agree; doctor/maturity cost measured at declared size |
| RVX-T44 | Supported release/interpreter/lock environment and replacement-host rebuild → reproducible code/assets/dependencies; expired support/credentials explicit; safe upgrade/rollback/restore; auxiliary agent state cannot resurrect approval or canonical truth |

**Verification and evidence.**
- Layers: unit/property (pure rules, identity, time, aggregation, authority, transitions); contract (boundaries, root isolation, outcome shapes, release, caller-wiring ratchets); golden (actual output and factual parity); integration (temp-workspace gather/review/report/confirm/action with deterministic provider doubles); fault (interrupted writes, lease expiry, ambiguous effects, malformed results, recovery); performance (frozen shapes with hardware/storage metadata); live qualification (approved sources, private evidence).
- Public fixtures are constructed synthetic data in one eligible fixture home and are sufficient for mandatory CI; a claimed contract is never exercised only by private data. Test files above 5,000 lines do not grow without an owner-approved bounded exception.
- Reviewed semantic reference outcomes are frozen before assessment rules or model changes are evaluated; agreement with a defective old path is not a correctness oracle. Measure precision and recall/coverage, not acceptance rate alone; model-assisted agreement is not independent human agreement.
- Parity compares canonical facts, metric values, risks/asks, omissions, limitations and audience disclosure from identical pins, config and clock; tolerances, cycle count, owner and exit threshold are frozen before comparison, and a screenshot or one polished draft cannot close parity. Faults are injected at persistence, checkpoint, approval and dispatch boundaries; disabling a critical gate must fail qualification.
- Each qualification result records code/spec/config/policy/model versions, dirty-tree disposition, scope/authority, frozen profile, input checksums, run IDs, cohort, outcomes, cost, human time, limitations, recovery result, reviewer and approval. Results are durable in the private governance home; public CI receives only synthetic proof.

### 19.5 Remediation acceptance and terminal states

Code completion, interfaces, prompts, synthetic-fixture tests, disabled-provider zero-call runs and generated drafts are not operational success. A remediation outcome closes only when its stated production or representative-shadow evidence passes. Gate definitions are in §14.7 (RELO-QG); this subsection defines rollout, targets, evidence rules and terminal states.

#### Rollout modes and promotion

| Mode | Behavior |
|---|---|
| Observe | Collect inventories and telemetry; no behavior change; no external writes; compare current calculations with proposed invariants |
| Shadow | Run new source/AI/verdict/reconciliation paths; persist separate comparison artifacts; no effect on confirmed output or external systems; collect labels and timing |
| Enforce | New path authoritative for a bounded unit; rollback flag and prior reader retained through the compatibility window |

- Promotion and demotion are independent per source role, AI feature/task class, output artifact, proposal class and actuation operation type. Passing one unit never promotes another (open: RELO-W6.7).
- Each promotion requires: implementation and migration tests; representative shadow evidence; the unit's quality, cost and latency target; no privacy/security regression; cockpit observability; tested halt and rollback; a named approver; a canonical spec update; source-scope, execution-principal, snapshot and audience-authorization evidence; runtime alert/recovery and unit-economics evidence at the unit's scale profile.
- Before an operation class leaves shadow, its operators meet the readiness contract in UX §12; failed proficiency keeps the workflow advisory even when technical tests pass.

#### Demotion and rollback

Automatic demotion or halt on: a duplicate external effect; a wrong-target, wrong-value, wrong-principal or wrong-recipient effect; a material unsupported claim; an accuracy lower bound below threshold; material-risk recall, coverage or evidence-binding regression; telemetry coverage below 99%; a budget or call-cap breach; source-completeness regression; privacy or injection release failure; an unresolved contradiction in a confirmed artifact; scheduled-run, backup/restore, checkpoint or snapshot integrity failure; prompt/model/provider capability drift without passing re-certification; a feedback-derived change promoted without approved holdout/shadow evidence.

Rollback rules:

- Feature flags restore prior readers and routing without deleting new evidence; migrations stay additive until the observation window closes; old outbox rows stay readable until terminal; new source checkpoints are retained even when promotion rolls back; caches are purgeable by schema/policy version.
- Superseded code is removed only after the rollback window; until then the prior path stays available behind an explicit comparison flag.
- No rollback may re-enable direct non-idempotent mutation.
- Scheduled jobs are disabled before storage/checkpoint semantics roll back, and outstanding run and intent leases are reconciled.
- A model/provider deprecation rollback selects only a pre-certified deployment; otherwise the feature becomes unavailable or falls back.
- Knowledge, feedback and long-horizon evidence survive rollback and are never silently applied to an older incompatible reader.

#### Outcome target classes

- `FIXED` targets are the mission and safety bar. Measurement may show a target is infeasible; it cannot lower it. An infeasible fixed target leaves the capability constrained or advisory. Changing a fixed value requires the platform owner, the accountable DRI and the relevant independent quality or security approver, a versioned major spec amendment with evidence and impact analysis, and a new certification window; it never applies retroactively to a failed window.
- `RATIFIED_BUDGET` targets have a fixed measurement mechanism, denominator and consequence; the numeric value is measured and then ratified in the budget registry. A later change requires the platform owner and the accountable domain owner, versioned evidence and a new measurement window. Scale-profile or task reclassification cannot rewrite a denominator after observation begins.
- A false planning assumption changes the plan through a recorded decision; it never silently weakens an acceptance criterion.

| Fixed target | Value | Window | Consequence if unmet |
|---|---|---|---|
| Risk extraction precision | Wilson 95% lower bound >0.95 | Frozen eligible holdout | Advisory only |
| Material-risk recall | Wilson 95% lower bound ≥0.95 | Frozen material holdout; severity/materiality preregistered | Advisory; no complete-risk-view claim |
| Overall eligible-risk recall | Wilson 95% lower bound ≥0.90 | Frozen eligible holdout | Advisory only |
| Released material-risk miss rate | <0.01 | Released-output production audit, disjoint from holdouts | Immediate demotion/halt |
| Per-function output certification | Each certified TPM function meets its output contract | Frozen per-function holdout | Function advisory; no straight-through processing |
| Dependency edge precision and recall | Wilson 95% lower bound >0.95 each | Provider relations plus held-out edge set | No authoritative dependency automation or completeness claim |
| Evidence auto-binding precision | Wilson 95% lower bound >0.99 | Program/source-held-out binding set | Binding review-only |
| Label agreement | Kappa ≥0.70 before adjudication | Pre-adjudication labels | Corpus not certifying |
| Remote-provider avoidance, routine tasks | ≥0.60 | 30 days or eight cycles | No efficiency graduation |
| Frontier-model calls for certified routing/classification | 0 | Same | Immediate policy regression |
| Tier telemetry coverage | ≥0.99 | Same | Avoidance reported unavailable |
| Duplicate, wrong-target/value/principal/recipient or stale effects | 0 | Full fault matrix and live window | Immediate halt/demotion and incident |
| Required source disposition | 100% healthy, degraded or waived | Every run | Output blocked if unknown |
| Mandatory vision sources without waiver | 100% | Certification window | No `RELO_PROFILE_COMPLETE` |
| Snapshot coverage and rebuild parity | 100% of released artifacts/intents; zero mismatch | Every release plus sampled rebuild | Block release; demote incremental path |
| Context budget compliance | 100% | Every provider call | Call blocked |
| Unsupported material claims | 0 | Released outputs | Immediate halt/demotion |
| Cross-surface truth conflicts | 0 | Every issue | Confirm blocked |
| Quality-adjusted human administrative time saved | 95% lower confidence bound >0.80 from continuous per-program measurement against the L-15 manual baseline | The pre-registered L-15 rolling window over eligible cycles in the frozen workflow population | Human-impact claim unavailable |
| Per-slice gate results | Every declared slice passes or reports `INSUFFICIENT_EVIDENCE` | Frozen holdout slices | Aggregate pass void |
| Backup/restore drill | 100% pass | Before enforce and quarterly | Enforce blocked |
| Incremental/full-rebuild equivalence | 100% canonical parity | CI plus periodic live sample | Incremental path demoted |

`RATIFIED_BUDGET` families (each must have a numeric value before its gate can pass): risk auto-decision coverage; deterministic/local execution coverage floor (>0, never satisfied by cache); exceptions per cycle by class and median exception time-to-resolution; inter-source snapshot skew; touchless completion rate; approvals/edits per artifact and operator touch time; risk-warning and dependency-breach lead time; false-escalation and post-send correction/retraction rate; probabilistic-output calibration (Brier or ECE); evidence auto-binding coverage floor; total cost of ownership versus quality-adjusted hours recovered per vertical slice; cost per certified artifact, cycle and program-month; unattributed/uncertain cost ceiling; required-path p95/p99; scheduled-run success and alert latency; RPO/RTO; time-to-first-certified-issue; functional-suite wall time; named-approver decision latency; deterministic/local routing, verdict/graph traversal and ContextCompiler latency per scale profile; remote synthesis calls per artifact; WorkIQ semantic calls per changed acquisition cycle; reconciliation alert and manual-escalation ceilings; GB/program/year, retention horizons, compaction throughput and disk headroom.

#### Evidence rules

- A gate passes on the lower confidence bound, never on the point estimate. Precision cannot pass without recall, coverage, minimum denominator and material-miss gates. When data cannot support the denominator, report `INSUFFICIENT_EVIDENCE` and remain advisory; never lower the bar.
- Remote-provider avoidance is `INSUFFICIENT_EVIDENCE`, never a pass, unless the eligible-task denominator is non-trivial and drawn from features enabled and reachable for the whole window; capability canaries prove the configured economy/frontier lanes reachable outside the production denominator; telemetry coverage is ≥0.99; and an equivalent-quality check shows no regression against the registered reference. Near-zero spend because nothing ran is not an economy result. Routine-task classification is frozen before the window.
- Human time savings include onboarding/configuration, training, first-cycle support, knowledge maintenance, review, correction, source follow-up, failed or abandoned workflows, recovery, work displaced to DRIs/reviewers/support staff, and uncertain-state resolution.
- No implementer may self-certify a gate using only tests or labels they authored. Each critical role (accountable DRI, AI safety approver, security/privacy owner, runtime owner, each annotator) records a named backup or an explicitly accepted single point of failure.

#### Evaluation protocol

1. Freeze annotation guidelines before labelling; hash and freeze train, development and holdout splits; keep the holdout inaccessible to prompt and router authors.
2. Dual-label independently; record kappa before adjudication; adjudicate disagreements.
3. Report observed metric, numerator, denominator, Wilson interval, coverage, abstention and material errors, with program-held-out and time-held-out slices.
4. Pre-register minimum positives, eligible coverage, materiality/severity slices, matching rules and non-inferiority margins.
5. Keep factual gold, editorial reference, adversarial, development and immutable holdout populations separate; imported-corpus rows never share per-type or headline gates with automated extraction.
6. Re-run after any model, prompt, schema, policy, relation or material source change.
7. An LLM judge is never sole ground truth. Model-assisted dual annotation is permitted: the operator is annotator 1, a model of a different family from any model used by the feature under evaluation is annotator 2, and the operator adjudicates every disagreement. The annotator model, version and prompt are frozen with the holdout and have no holdout exposure. Agreement is reported as `human_model_kappa`, never `inter_annotator_kappa`, and every resulting claim carries the disclosure "model-assisted annotation; single human adjudicator". A human-only audit sample (size ratified before certification) is re-labelled each window without model input; material divergence reopens certification, and unresolved divergence caps extraction at advisory.
8. Output quality is scored blind with randomized pairwise ordering on factual correctness, evidence traceability, risk prioritization, hidden-risk usefulness, dependency correctness, decision/action specificity, internal consistency, audience fit, concision and human correction required. A new output path must be non-inferior on material correctness and better on human time, actionability or cost.
9. Published human narratives are an initial reference slice only; final certification adds post-remediation multi-source references and reports quality by program and source-diversity slice.

#### Verification layers

Every acceptance behavior has a discoverable test in one of: unit, contract, golden, fault-injection, performance, or provider-conformance layers. Performance tests declare dataset size, scale profile dimensions, wall-clock ceiling, CPU/memory envelope, timeout, incremental-change percentage, p50/p95/p99 required-path latency, storage growth and backlog recovery, and save a result artifact.

The actuation fault matrix runs through a deterministic provider fault harness in CI (open: RELO-W5.7). The synthetic harness uses a virtual clock, ordered worker/provider events, hash-only effect identities, stable same-tick occurrence IDs and deterministic record/replay; provider doubles drive real dispatch and reconciliation, and receipt events reflect persisted rows only. It does not enable a provider or change actuation. Required scenarios: crash after enqueue before lease; lease expiry and takeover; crash after preflight; provider success before local response; response loss after provider success; crash after response before receipt; 401/403 definite rejection; 429 with retry-after; timeout before and after the provider receives the request; two concurrent workers; stale approval or revision; provider eventual-consistency delay; receipt-store failure; reconciliation finding conflicting effects; cost reservation committed before crash with definite and uncertain outcome; source crash before/after evidence commit and checkpoint advance; provider schema/capability/relation-type drift; fact/checkpoint/snapshot corruption followed by restore or full rebuild; one semantic effect under two intent IDs; source-authorized but recipient-unauthorized send; scheduled-job overlap, lease expiry, host restart and backlog recovery; disk full or read-only store during measurement, source commit, snapshot and receipt persistence; credential rotation/expiry and principal-scope reduction mid-run; remote model provider unavailable, rate-limited or regionally degraded before and during a run. Live probes validate capability assumptions but never substitute for replayable CI interleavings.

Every source and actuation provider passes one shared provider-neutral conformance kit before its source role may be `required` or its operation class may leave shadow (open: RELO-W5.7):

| Area | Must demonstrate |
|---|---|
| Pagination | Full continuation traversal; restart mid-page; truncation reported |
| Delta / incremental | Watermark advance; unchanged-window replay; gap detection |
| Deletion / tombstones | Deleted and edited records reflected; tombstone loss detected |
| Rate limits | Throttle honored once; no automatic mutation retry; degradation reported |
| ACLs | Permission-denied distinguished from empty; no silent partial enumeration |
| Schema and capability drift | Unknown field, type or relation quarantined, never guessed |
| Stable identity | Provider ID stable across runs; no fabricated ID or timestamp |
| Fixture replay | Recorded payloads replay deterministically in CI without live access |

#### Terminal states

The verifier reports exactly one of `PROPOSED`, `CONTAINED`, `ADVISORY_OPERATIONAL`, `RELO_PROFILE_COMPLETE`, `HALTED` (see Tech Spec `verify_relo.py --terminal-state`), and always reports `product_vision_complete=false`.

- `ADVISORY_OPERATIONAL` applies when engineering, safety, sourcing and operator workflows pass but independent labelling, mandatory vision sources, scheduled identity or autonomy evidence is unavailable. It permits safe advisory use; it cannot satisfy RELO-QG-09, RELO-QG-12, full source closure or any full-autonomy claim. Implementation may close here only when every architecture, safety, privacy, source-truth, recovery, documentation and operator-remediation item not dependent on missing external evidence passes; the verifier lists each withheld metric or capability and the claims it prohibits.
- `RELO_PROFILE_COMPLETE` requires every fixed target and ratified budget, every non-forceable gate, mandatory sources without waiver, scheduled and recoverable operation at the declared profile, trained and proficient operators, certified closed-loop functions and the >80% quality-adjusted human-impact result. It certifies one supported profile identified by an immutable profile ID frozen at certification, which fixes hardware/storage profile, minimum and maximum admitted programs, per-program entity/item/relation/revision/document counts, change rate, source concurrency, provider budgets, scheduler interval, retention profile and the measured p95/p99. Work outside the frozen dimensions is outside the certification. The report enumerates what remains unproven: automatic host failover, fleet scale beyond the profile, non-Microsoft sources, any operation class still draft/manual (including email and Teams auto-send unless separately promoted), and earned autonomy for classes still in shadow or advisory.
- No remediation terminal state may be reported, summarized or escalated as completion of the product vision. Product-vision closure is a separate gate owned by this PRD and requires proven fleet scale, all required closed-loop TPM workflows, earned scheduled autonomy, monitoring independent of the execution host, all mandatory source roles, and an explicit platform-general or Microsoft-only scope declaration (open decision: RELO-D16). Widening communication or actuation authority requires a PRD and threat-model amendment before the capability ships.
- `HALTED` is a decision by the platform owner and accountable DRI to stop remediation for economic, capacity, authority or evidence reasons. Its required disposition: containment (direct-write kill switch, blocked-draft marking, cost reservation, telemetry integrity, synthetic-record quarantine) is retained permanently and removed unsafe authority is never restored; partially migrated code is resolved per subsystem as completed and retained, reverted behind its kill switch, or left dual-path with a named owner and removal deadline; outbox intents reach a terminal receipt or explicit manual resolution; half-populated stores are completed, marked non-authoritative or removed; corpora, holdouts, baselines and measurement history are preserved. The verifier reports `HALTED` with the surviving containment set, the retained/reverted/dual-path inventory and the reason.

#### Definition of done

`RELO_PROFILE_COMPLETE` additionally requires:

- **Architecture:** every production provider-bound AI call uses the structured runner with a persisted context manifest; no hard-excluded evidence reaches a provider; no remote call starts without atomic call and cost reservation; all external mutations and sends use one durable outbox and direct dispatch paths are removed; source completeness extends the existing completeness model; no parallel truth, connector, release or approval store exists; every released artifact/intent pins one immutable snapshot and an authorized principal/audience profile.
- **Inputs:** ADO relation semantics pass captured provider fixtures; linked targets are hydrated or explicitly unresolved; required M365 roles are complete, explicitly degraded or unavailable under an approved waiver; no missing ID or timestamp is fabricated; Kusto queries have typed result contracts and bounded execution; every coverage result references a source-scope contract; checkpoint commit, reseed, anti-entropy and restore pass.
- **Outputs:** shared verdict invariants govern every surface; risk and dependency records have stable identity, direction, ownership and evidence; decision briefs contain all required fields; blocking artifacts are unmistakably unsendable; risks, dependencies, decisions, actions, claims and interventions have typed follow-through and outcome state; program knowledge has a governed candidate, staleness and supersession lifecycle; the exception inbox provides evidence, diff, authority and exact safe next actions and passes the UX accessibility checks.
- **Governance:** the verifier passes read-only without regenerating evidence; canonical specs, runbooks, ADRs, model cards, budgets and backlog are reconciled; no binding decision exists only in an ignored file; every model, router and provider has version, owner, evaluation, kill switch and rollback; the deletion ledger and net production LOC change are recorded; no open item is labelled complete and external blockers are explicit; the terminal state and its allowed claims match this subsection.



## §20 Dependencies & Infrastructure

**BL-C5 (2026-07-22): `pyproject.toml` is now the sole packaging authority.** The
former flat `requirements.txt` (a single list mixing base, dev, and every
optional integration) is retired; base install requirements and each optional
integration's dependencies are declared separately, below.

### 20.1 Core Dependencies (`pyproject.toml` — `[project.dependencies]`)

Installed unconditionally by `pip install -e .`:
```
azure-identity>=1.17.1  # Azure auth (CLI + managed identity)
cryptography>=43.0.0    # Encrypted profile storage
Jinja2>=3.1.4           # Template rendering
jsonschema>=4.23.0      # Config schema validation
keyring>=25.3.0         # OS-backed secret storage for encrypted profiles
beautifulsoup4>=4.12    # HTML parsing (EML/report content extraction)
icalendar>=5.0          # Calendar (.ics) parsing
portalocker>=3.1.1      # Cross-platform file locking for journal/trajectory writes
pypdf>=7.2.0            # PDF text extraction
python-docx>=1.1        # Word document generation
PyYAML>=6.0.2           # YAML config parsing
requests>=2.32.3        # HTTP client for ADO REST API
rich>=13.7.1            # CLI output formatting
python-dotenv>=1.0.0    # .env file loading
typer>=0.12.3,<0.26     # CLI framework (upper-bounded, see pyproject.toml's own comment)
click>=8.1.7,<8.4       # typer's dependency (same upper-bound reasoning)
```

### 20.2 Optional Dependencies (`pyproject.toml` — `[project.optional-dependencies]`)

Six named extras, each installed on demand (e.g. `pip install -e ".[ai]"`);
every package is imported lazily/defensively at its call site so a base
install never needs any of them:
```
dev       = pip-audit, pytest, pytest-cov, pytest-xdist, pytest-mock, mypy
ai        = openai, tiktoken               # Azure OpenAI client + tokenizer (AI layer)
ai-local  = rapidfuzz                      # Tier-1 local fuzzy-match seam
m365      = msgraph-sdk                    # Microsoft Graph client (declared, not yet imported — see WO-8)
kusto     = azure-kusto-data                # Azure Data Explorer client (Kusto layer)
render    = matplotlib                      # Chart generation (Kusto layer)
```

### 20.3 External Services

| Service | Auth | Usage |
|---------|------|-------|
| Azure DevOps (ADO) | PAT or Azure CLI | OData queries, REST work item hydration, revision history |
| Azure OpenAI | Azure Identity | Blurb generation, exec summary, anticipation, summaries |
| Azure Data Explorer (Kusto) | Azure Identity | Telemetry queries (golden_queries.yaml) |
| Microsoft Graph | Qualified delegation required; current send unavailable | M365 enrichment evidence and future outbound qualification; production provider send fail-closed |
| Agency CLI (MCP) | Subprocess | WorkIQ, IcM, Bluebird tools |

### 20.4 Runtime Requirements

- **Python:** ≥3.11.5
- **OS:** Windows (primary), macOS/Linux (supported via portalocker cross-platform locking)
- **Git:** Required for `vertex kb changelog` (reads commit history)
- **Editor:** `$EDITOR` or system default for `vertex edit`
- **Browser:** For `--dry-run` auto-open and `vertex review-full`

---

*End of PRD.*
