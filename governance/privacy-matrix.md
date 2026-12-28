# Privacy & Data Governance Matrix

**Status:** v1.0 (WS-15, 2026-06-09). Approved-by: `[HUMAN GATE — DPO/Privacy review]`.
**Scope:** governs the data classification, retention, RBAC/consent posture, and export
boundaries for every channel Vertex reads from, every artifact it writes, and every
artifact it ships to a downstream system.

This matrix is the **canonical reference** for `vertex doctor --privacy` and
`vertex privacy show`. The Python source of truth lives in
`src/core/privacy_matrix.py` (driven by the constants in this file, and asserted
by contract tests in `tests/contracts/test_privacy_matrix_contract.py`).

---

## 1. Data classifications

Every field in every payload Vertex handles falls into exactly one of these classes.

| Class | Description | Examples | Default retention |
|-------|-------------|----------|-------------------|
| **PUBLIC** | Safe to publish; no confidentiality loss. | Public roadmap, public service status | indefinite |
| **INTERNAL** | Internal to the operating org; not for external distribution. | Engineering metrics, internal team names | 1 year |
| **CONFIDENTIAL** | Restricted to need-to-know; the leak is a real incident. | Work-item titles, narrative drafts, vital signs | 1 year |
| **PII** | Personally identifying data; subject to deletion rights. | Email addresses, person names, manager hierarchy | 1 year (subject to DPA) |
| **SECRET** | Credentials and tokens; leak is a security incident. | ADO PAT, Graph client secret, keyring material | ephemeral (rotated) |

## 2. Channel posture

| Channel | Default class for **read** payloads | Default class for **write** payloads | Retention | RBAC/consent |
|---------|-------------------------------------|---------------------------------------|-----------|--------------|
| `ado` (Azure DevOps) | CONFIDENTIAL (work-item titles, descriptions, PR titles) | CONFIDENTIAL (any PR/comment we add) | 1 year (matches Azure DevOps audit retention) | AAD user-context; the operator's own PAT (least-privilege `vso.work_write` for confirm) |
| `kusto` | CONFIDENTIAL (cluster metrics, fleet rollout) | n/a (Vertex does not write back to Kusto) | 1 year | AAD managed identity; cluster-scoped `Viewer` role (least-privilege); data-plane RBAC scoped to the program schema |
| `icm` | CONFIDENTIAL (incident metadata, severity) | n/a (Vertex does not write back to IcM) | 1 year (matches IcM retention) | AAD app-only; least-privilege `IcMIncidentRead` |
| `teams` | INTERNAL (channel messages, Adaptive Card payloads) | INTERNAL (any card we post) | 180 days (matches Teams message retention) | Graph application permissions `ChannelMessage.Send`, `Channel.ReadBasic.All`; tenant admin consent required |
| `workiq` (M365) | CONFIDENTIAL (calendar, mail subject, attendees) | n/a (read-only) | ephemeral; not persisted to disk beyond the live gather | Graph delegated `Calendars.Read`, `Mail.Read`; user-context only |
| `sharepoint` (M365 — LT deck / ref doc) | CONFIDENTIAL (slide content, program priorities, internal decisions) | n/a (read-only; local .pptx backfill files are operator-managed) | ephemeral for WorkIQ path; backfill .pptx files are at rest under `programs/<id>/backfill/sharepoint/` (operator-controlled) | Graph delegated `Sites.Read.All` or `Files.Read.All`; user-context; operator must hold share permissions on the target SharePoint site |
| `transcript` (M365 meetings) | CONFIDENTIAL (speech-to-text output) | n/a (read-only) | ephemeral; not persisted beyond the live gather | Graph `OnlineMeetings.Read`, `CallRecords.Read.All`; tenant admin consent |

## 3. Retention by sidecar / artifact

| Artifact / sidecar | Default class | Default retention | Excise / GDPR |
|-------------------|---------------|-------------------|----------------|
| `journal/signals.jsonl` | CONFIDENTIAL + PII (people mentions) | 1 year | `[EXCISED]` tombstone (WS-18) |
| `journal/reviews.jsonl` | CONFIDENTIAL + PII (reviewer) | 1 year | `[EXCISED]` tombstone (WS-18) |
| `journal/autonomy_audit.jsonl` | PII (operator who triggered the action) | 7 years (audit-of-record) | `[EXCISED]` tombstone (WS-18) |
| `journal/actions.jsonl` | CONFIDENTIAL | 1 year | `[EXCISED]` tombstone (WS-18) |
| `journal/ai_proposals.jsonl` | CONFIDENTIAL + PII (reviewer) | 7 years (audit-of-record) | `[EXCISED]` tombstone (WS-18) |
| `people_profiles.yaml` (encrypted) | PII | indefinite (subject to per-person deletion right) | full-record deletion on per-person request; keyring rotation on personnel change |
| `people_profiles.yaml` (plaintext) | **POLICY VIOLATION** | n/a — must be encrypted or deleted | immediate |
| `archive/<edition>/snapshots/issue_NNN.snapshot.json` | CONFIDENTIAL | indefinite (immutable audit-of-record) | `[EXCISED]` tombstone in metadata only (file is immutable) |
| `archive/<edition>/manifests/issue_NNN.json` | CONFIDENTIAL | indefinite | `[EXCISED]` tombstone in metadata only |
| `archive/<edition>/published/Issue_NNN.eml` | CONFIDENTIAL | indefinite | operator must redact + re-publish (no in-place edit) |
| `external_dependencies.jsonl` | CONFIDENTIAL | 1 year | n/a (no PII) |
| `narrative/*.md` | CONFIDENTIAL | 1 year | operator edit; no in-place automated scrub |
| `runtime/gather_state.json` | CONFIDENTIAL + PII (error messages with paths/identifiers) | 1 year | n/a (operator-side) |
| `runtime/gather_runs` | CONFIDENTIAL (immutable gather-run manifest/sidecar evidence) | 1 year | n/a (immutable evidence; `privacy_purge` removes only expired non-current committed/failed/quarantined run directories and preserves runs named by `latest.json`/`latest_full.json`) |
| `migration_log.jsonl` | INTERNAL (no PII) | indefinite | n/a (no PII) |
| `_feedback/*.jsonl` (edit_patterns, brief_interventions, context_gaps) | CONFIDENTIAL + PII (operator edits) | 1 year | `[EXCISED]` tombstone (WS-18) |
| `runtime/vertex_analytics.sqlite3` | CONFIDENTIAL | 1 year | rebuild from journal after `[EXCISED]` run (WS-18) |
| `keyring entries` | SECRET | ephemeral (rotated on personnel change) | immediate rotation |
| `ai/llm_trace_full_io.jsonl` (arch-fix.md Phase 0 corpus prerequisite; opt-in via `VERTEX_AI_TRACE_FULL_IO`, off by default) | CONFIDENTIAL (sanitized excerpts only — never raw prompt/response text) | 90 days | `[EXCISED]` tombstone (WS-18); exists only to bake the AF-1/AF-4 eval corpus, not as a long-term audit-of-record |
| `nudge/drafts/<solicitation_id>.eml` *(ADF-W0.16, ADR-0015)* | PII (recipient email/alias + gap text) | 1 year | `[EXCISED]` tombstone (WS-18) |
| `nudge/replies/<message_id>.eml` *(ADF-W0.16, ADR-0015)* | PII (raw, unfiltered stakeholder reply sender + body) | 1 year | `[EXCISED]` tombstone (WS-18) |
| `_feedback/context_gap_solicitations.jsonl` (cooldown log) *(ADF-W0.16, ADR-0015)* | INTERNAL (id/fingerprint/timestamp only, no PII) | 1 year | n/a (no PII) |
| `runtime/program_synthesis/<ai_run_id>.json` *(ADF-W0.16, ADR-0015)* | CONFIDENTIAL (aggregated business content, no PII) | 1 year | n/a (no PII) |
| `workstream_registry.yaml` *(ADF-W0.16, ADR-0015)* | PII (live config; `deep_context` fields can now carry verbatim stakeholder reply text via `context_gap_reply.py`) | indefinite | operator edits/redacts the field directly (overwrite-in-place config, not a rotating audit log) |
| `runtime/tier_decisions.jsonl` *(ADF-W5.9)* | INTERNAL (routing-decision telemetry, no PII) | 45 days | n/a (no PII) |
| `_state/ai_telemetry.jsonl` *(ADF-W5.9)* | INTERNAL (provider/latency/cost telemetry, no PII) | 90 days | n/a (no PII) |
| `runtime/run_telemetry.jsonl` *(ADF-W5.9)* | INTERNAL (per-gather channel performance telemetry, no PII) | 90 days | n/a (no PII) |
| `~/.vertex/usage/<date>-<process id>.jsonl` | INTERNAL (private to this Windows user; ADO search text may contain names) | 90 days | full-file deletion; never included in support bundles |
| `_alerts/alerts.jsonl` *(ADF-W5.9)* | INTERNAL (no PII) | open-forever; 90 days after `resolved_at` | n/a (no PII); eligibility keyed on `resolved_at`, not `created_at` |
| `runtime/context_manifests/` *(ADF-W5.9)* | INTERNAL (evidence ids/token counts/classification labels, no PII or raw content) | 90 days | n/a (no PII); content-addressed directory (one `<hash>.json` per compile), age-checked per-file via `compiled_at` inside each file, not filename |
| `magazine/intake/<list>/<item>/*.yaml` | PII (contributor revision, decision and reasoning) | life of program | removal procedure |
| `magazine/editions/<edition>/issues/<issue>/replies.jsonl` | PII (owner reply metadata) | life of program | n/a |
| `magazine/editions/<edition>/issues/<issue>/approvals.jsonl` | PII (owner approval decisions) | life of program | n/a |
| `magazine/editions/<edition>/issues/<issue>/receipts.jsonl` | CONFIDENTIAL (read, intent and delivery decisions) | life of program | n/a |
| `magazine/editions/<edition>/issues/<issue>/metrics.jsonl` | CONFIDENTIAL (engagement counts) | life of program | n/a |
| `magazine/archive/<edition>/<issue>/*` | CONFIDENTIAL (release evidence and tombstones) | life of program | n/a |
| `magazine/editions/<edition>/engagement.md` | INTERNAL (aggregate engagement results) | life of program | n/a |
| `magazine/editions/<edition>/issues/<issue>/reply_excerpts.jsonl` | PII (transient owner reply text) | 14 days, or deletion at draft match | full-file deletion |
| `magazine/editions/<edition>/issues/<issue>/packets/*.eml` | PII (recipient and item content) | 90 days after send; 90 days after creation if not sent | full-file deletion |
| `magazine/editions/<edition>/issues/<issue>/send/*.eml` | PII (recipient and full newsletter body) | 90 days after send; 90 days after creation if not sent | full-file deletion |
| `magazine/editions/<edition>/issues/<issue>/scripts/*.js` | CONFIDENTIAL (issued save script and content) | deleted on close, cancellation or abandonment; 90-day fallback | full-file deletion |
| `magazine/intake/<list>/scripts/*.js` | CONFIDENTIAL (issued status script) | deleted on close, cancellation or abandonment; 90-day fallback | full-file deletion |
| `magazine/editions/<edition>/issues/<issue>/browser/downloads/*.json` | CONFIDENTIAL (script download content) | 90 days after send; 90 days after creation if not sent | full-file deletion |
| `magazine/editions/<edition>/issues/<issue>/browser/*/plan.json` | CONFIDENTIAL (read identity and plan) | 90 days after send; 90 days after creation if not sent | full-file deletion |
| `magazine/editions/<edition>/issues/<issue>/browser/*/summary.json` | CONFIDENTIAL (page hashes and read summary) | 90 days after send; 90 days after creation if not sent | full-file deletion |
| `magazine/editions/<edition>/issues/<issue>/browser/*/*.js` | CONFIDENTIAL (generated read program) | 90 days after send; 90 days after creation if not sent | full-file deletion |
| `magazine/intake/<list>/reads/*/plan.json` | CONFIDENTIAL (intake read plan) | 90 days after creation | full-file deletion |
| `magazine/intake/<list>/reads/*/summary.json` | CONFIDENTIAL (intake read summary) | 90 days after creation | full-file deletion |
| `magazine/intake/<list>/reads/*/*.js` | CONFIDENTIAL (generated intake read program) | 90 days after creation | full-file deletion |
| `<workspace_root>/registry.yaml` *(specs/people.md PPL-W1.8)* | INTERNAL (workspace/customer identity, IDs only, no PII) | indefinite | n/a (no PII) |
| `<workspace_root>/registry_manifest.json` *(PPL-W1.8)* | INTERNAL (generation/fencing/hash metadata only) | indefinite | n/a (no PII) |
| `<workspace_root>/registry_capability_status.yaml` *(PPL-W1.8)* | INTERNAL (storage-class diagnostics only) | indefinite | n/a (no PII) |
| `<workspace_root>/.state/registry_lease_audit.jsonl` *(PPL-W1.8)* | PII (names the authenticated_principal who force-released a lease) | 7 years (audit-of-record) | `[EXCISED]` tombstone (WS-18) |
| `<workspace_root>/_journal/people_changes.jsonl` *(PPL-W1.8)* | PII (field-level person/team change events) | 7 years (audit-of-record) | `[EXCISED]` tombstone (WS-18) |
| `<workspace_root>/_journal/people_conflicts.jsonl` *(PPL-W1.8)* | PII (identity-conflict decision events) | 7 years (audit-of-record) | `[EXCISED]` tombstone (WS-18) |
| `<workspace_root>/_journal/people_refresh_telemetry.jsonl` *(PPL-W4.7)* | PII (per-run provider-refresh audit record, carries authenticated_principal) | 7 years (audit-of-record) | `[EXCISED]` tombstone (WS-18) |
| `<workspace_root>/_journal/archive/<year>/people_changes_<end_sequence>.jsonl` *(PPL-W1.8)* | PII (rotated, HMAC-signed segment; same class as the active stream) | 7 years (immutable audit-of-record) | `[EXCISED]` tombstone in metadata only (file is immutable) |
| `<workspace_root>/_journal/archive/<year>/people_conflicts_<end_sequence>.jsonl` *(PPL-W1.8)* | PII (rotated, HMAC-signed segment) | 7 years (immutable audit-of-record) | `[EXCISED]` tombstone in metadata only |
| `<workspace_root>/_journal/archive/<year>/people_refresh_telemetry_<end_sequence>.jsonl` *(PPL-W4.7)* | PII (rotated, HMAC-signed segment) | 7 years (immutable audit-of-record) | `[EXCISED]` tombstone in metadata only |
| `<workspace_root>/.transactions/` *(PPL-W1.8)* | PII (staged/checkpointed registry data, transient) | 90 days | n/a (no in-place excise); content-addressed by transaction_id, age-checked per-file |

## 4. RBAC / consent matrix

Vertex uses **AAD user-context** for all operator-driven actions (gather, report, confirm)
and **AAD managed-identity** for unattended cron-style data plane reads.

| Capability | AAD model | Least-privilege role / scope | Source of consent |
|------------|-----------|------------------------------|-------------------|
| ADO read (work items, queries) | user-context | `vso.work_read` at the project scope | operator PAT issued by ADO admin |
| ADO write (PR comments, vote) | user-context | `vso.work_write` (only for confirm) | operator PAT (same as read) |
| Kusto read | managed identity | cluster `Viewer` at the program schema | cluster admin role assignment |
| Kusto write | n/a | n/a | n/a |
| IcM read | app-only | `IcMIncidentRead.All` | tenant admin consent |
| Teams read | delegated | `Channel.ReadBasic.All` | user-context (operator) |
| Teams write (Adaptive Card) | application | `ChannelMessage.Send` | tenant admin consent |
| WorkIQ | user-context | `Calendars.Read`, `Mail.Read` | user-context (operator) |
| SharePoint (LT deck / ref doc) | user-context | `Sites.Read.All` or `Files.Read.All` (minimum: share permission on target site) | user-context (operator); tenant admin may need to consent if `Sites.Read.All` is app-only |
| Transcript | application | `OnlineMeetings.Read`, `CallRecords.Read.All` | tenant admin consent |

## 5. Export boundaries

| Export target | Allowed classes | Required redaction | Audit |
|---------------|-----------------|--------------------|-------|
| Email (`.eml`) | PUBLIC, INTERNAL, CONFIDENTIAL | `process_generated_text` (ban-list); person name pseudonymization in body | `journal/actions.jsonl` entry with `recipient_hash` |
| Teams Adaptive Card | PUBLIC, INTERNAL, CONFIDENTIAL | no PII unless `consent.acquired: true` in card metadata | `journal/actions.jsonl` entry |
| ADO PR comment | PUBLIC, INTERNAL, CONFIDENTIAL | operator pre-flight review | `journal/actions.jsonl` entry |
| Published HTML | PUBLIC, INTERNAL, CONFIDENTIAL | ban-list applied | `journal/actions.jsonl` entry |
| Local CLI output | all classes (operator machine) | none | shell history (operator-side) |
| Support bundle (`vertex observability bundle`) | INTERNAL only | PII redacted (regex scrubber: email, GUID, token patterns); gather-run diagnostics are bounded summaries only and exclude raw `ado_items.jsonl`/`query_results.json` membership sidecars | bundle manifest + checksum |

## 6. Per-channel PII regression coverage

The contract `tests/contracts/test_privacy_matrix_contract.py` MUST enforce that for every
external channel, the extracted signals/observations do not contain:

- Unredacted email addresses in titles (unless the field is documented as `email_of`)
- Raw GUIDs that map to person records
- Free-form person names outside the `entity_refs` discipline
- Credential patterns (already covered by `tests/contracts/test_journal_privacy_contract.py`)

The matrix above is the spec; the contract test is the ratchet.

---

## Document control
| Field | Value |
|-------|-------|
| Tracked? | **YES** — `governance/privacy-matrix.md` |
| Source of truth (runtime) | `src/core/privacy_matrix.py` |
| Contract ratchet | `tests/contracts/test_privacy_matrix_contract.py` |
| Owner | DPO / Privacy reviewer `[HUMAN GATE]` |
| Next review | on classification change OR new channel onboarded |
