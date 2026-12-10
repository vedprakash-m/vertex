# ADR-0023: Newsletter Archive and Withdrawal

**Date:** 2026-12-10
**Status:** Accepted
**Workstream:** AI Wins newsletter
**Author(s):** Vertex engineering
**Approver(s):** Owner (approval recorded in the private feature record)

## Context

The status confirmation invariant says that only
`snapshot_store.write_confirmed()` writes confirmed status snapshots and that only
`commands/confirm.py` calls it. Newsletter releases do not contain
`Snapshot` objects, but they need reproducible immutable revisions, exact retry
handling and a privacy withdrawal operation. Routing them through the status
writer would couple unrelated formats and make the single-writer name misleading.

The newsletter archive must reuse proven locking, staging and atomic-promotion
mechanics without inheriting status archive paths, index records or status
snapshot semantics.

## Decision

1. `src/core/magazine/archive.py` is the only writer below
   `programs/<program>/magazine/archive/`. It exposes exactly two mutations:
   `confirm_release` and `withdraw_release`. Reads and replay are side-effect free.
2. The status invariant is narrowed in wording to apply to confirmed status
   snapshots. It remains unchanged operationally: only
   `snapshot_store.write_confirmed()` writes them and only `commands/confirm.py`
   calls it. Magazine code never calls `write_confirmed()` or
   `write_confirmed_issue()`.
3. N5 reuses the existing archive and workspace lease helpers as they are.
   The magazine service supplies its own paths, manifest schema and transition
   rules; it does not use status `Snapshot`, status index or status scoring
   behavior. A helper is extracted only if a test proves the existing helper
   cannot meet the contract, and that change reruns the status callers through
   regression tests.
4. A release binding is the exact tuple of render digest, page pin, matched draft
   observation and page version, audience ID and publisher approval. Exact whole
   tuple retries return the existing revision without writing. Any other tuple
   needs new approval and a new `arev_N` directory.
5. `arev_N` is immutable after confirm. It contains `canvas.json`, `payload.json`,
   `preview.html`, `expected.json`, archived `inputs/` and `manifest.json`.
   `manifest.json` names each file digest, binding, renderer version, ADO
   revisions, packet and attestation IDs, prior release and `archive_digest`.
6. A revision counts only when every manifest-referenced file is present and
   matches. Partial or corrupt revisions do not count as confirmed. Replay from
   `inputs/` must reproduce `canvas.json` and `payload.json` byte-for-byte.
7. `withdraw_release` stages a replacement and then removes the revision's
   complete retained content. The final `arev_N` directory contains exactly one
   file, `tombstone.json`. The tombstone is canonical UTF-8 JSON with a trailing
   newline and contains `schema_version`, `state: "withdrawn"`, `withdrawn_at`,
   operator `recorded`, `reason` and `removed_archive_digest`. No `inputs/`,
   payload, manifest, rendered page or copied registry bytes remain in that
   revision.
8. Withdrawn bytes may still exist in external backups or provider version
   history, but those are not claimed to be removed by this operation. Prior
   packet, attestation, receipt, metric and privacy-log records remain as
   history. A tombstone is valid archive state, not corruption; replay,
   re-confirm and send reject it.
9. Confirm and withdraw run under the program workspace lease. A failed promotion
   leaves no staged publication and either retains the prior revision contents
   or publishes the complete tombstone, never a mixed directory.

### Single-write-path amendment

There are two write paths for two deliberately disjoint stores:

- Status confirmed snapshots: `snapshot_store.write_confirmed()` only, called by
  `commands/confirm.py` only.
- Newsletter releases and tombstones: `magazine.archive` only, with
  `confirm_release()` and `withdraw_release()` as the public mutations.

No shared helper calls both stores' public mutation APIs.

## Consequences

The status archive remains compatible and independently testable. Newsletter
releases get exact retry, replay and withdrawal semantics without impersonating a
status issue.

The magazine archive cannot reuse status index, revalidation or scoring
behavior. Any future helper extraction must preserve existing status callers.
A contract test prevents magazine code from importing a status write function.

Withdrawal is a local, versioned privacy state change, not a claim of universal
erasure. Operators track remote copies and backups in the privacy log.

## References

- Approved AI Wins newsletter feature spec v7, sections 6.5, 6.8 and AC-12
  (private implementation record)
- `specs/vertex-tech-spec.md` section 1.3 and section 9.1
- `src/core/snapshot_store.py`
- `src/core/archive_store.py`

## Interfaces

| Owner | Contract |
|---|---|
| N5 | `archive.py`: frozen/slotted `ReleaseBinding(render_digest, page_pin, draft_observation_id, page_version, audience_id, approval_id)`; `ConfirmReleaseRequest(program_id, edition_id, issue, binding, artifacts, packets, attestations, publisher_approval, correction_of)`; `WithdrawReleaseRequest(program_id, edition_id, issue, arev, reason, recorded)`. |
| N5 | `archive.py`: frozen/slotted `ArchiveRevision(edition_id, issue, arev, path, archive_digest)`, `ArchiveConfirmation(created, revision, archive_digest)`, `ArchiveWithdrawal(arev, tombstone_path, removed_archive_digest)` and `ArchiveTombstone(schema_version, state, withdrawn_at, recorded, reason, removed_archive_digest)`. |
| N5 | `archive.py`: `confirm_release(request: ConfirmReleaseRequest, *, workspace_root: Path, programs_root: Path) -> ArchiveConfirmation`; `withdraw_release(request: WithdrawReleaseRequest, *, workspace_root: Path, programs_root: Path) -> ArchiveWithdrawal`. These are the only functions that create, replace or remove archive content. |
| N5 | `archive.py`: `load_release(program_root: Path, edition_id: str, issue: int, arev: int) -> ArchiveRevision \| None`; `verify_release(revision: ArchiveRevision) -> bool`; `replay_release(revision: ArchiveRevision) -> RenderArtifacts`. Reads validate all manifest hashes and never repair or rewrite. |
| N5 | `archive.py`: `is_confirmed(render_digest: str, *, edition_root: Path, issue: int) -> bool` counts only complete, verified, non-withdrawn revisions. |
| N5 | Shared lock and atomic helpers remain mechanism-level dependencies. `archive.py` owns its status-free path and manifest semantics; it may not call `write_confirmed`, `write_confirmed_issue` or a status index writer. |
| N6 | `src/commands/magazine.py` owns interactive confirm and withdraw prompts. It passes a fully captured `publisher_approval` or `OperatorAssertionRef`; it does not write archive files. |
