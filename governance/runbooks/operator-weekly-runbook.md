# Vertex Operator Weekly Runbook

## Scope

This runbook is program-neutral. Replace `<edition>`, `<issue>`, `<program>`, and `<destination>` with the active operator values. Do not copy private data or program names into this tracked file.

## Weekly Cycle

1. Validate configuration:
   `vertex config validate --edition <edition>`
2. Check the offline/operator-safe health rollup:
   `vertex doctor --edition <edition>`
3. Render a draft in the approved isolated workspace:
   `vertex report --edition <edition> --dry-run --projector-preview`
4. Prepare the finished issue and blocker summary for Copilot chat:
   `vertex confirm-ready --edition <edition> --issue <issue> --format json`.
   This read-only step writes nothing and invokes no AI. Run `vertex confirm-preview --edition <edition> --issue <issue>` as the separate named preview write. Show Ved the link only if its bytes match, plus the short blockers; otherwise say `The issue changed. A new preview is needed.` and offer no confirm. JSON includes the version, item IDs and dates. A gate that can be published openly needs a named reason; hard gates must be fixed. Section approval is never forced.
5. If Ved chooses an exception, rerun the named preview with `--force-gate GATE:REASON` (repeat per named gate) and show him that exact preview. A changed version or expired choice cannot be reused. The force expires in 24 hours or when the version changes, whichever is first.
6. Confirm only after Ved chooses `Yes, this is final` for that exact version in chat. The agent records who, when, question, option, edition, issue and version; the record is `owner choice recorded by agent in chat`, not identity proof. The command never prompts or asks for typed text. Do not use `--issue --force` alone.
7. Verify the publication manifest, failed-gate flags, force record and lineage. The EML path in JSON is for Ved to open in Outlook and send himself. The plain result says: `Issue 2 is final and saved. Nothing was sent. The email is ready to open in Outlook.` No Teams post is performed.

Do not send, confirm, gather live, or write program state unless the current execution authorization explicitly allows that exact step.

## Backup and Restore

1. Create a backup only in an authorized environment:
   `vertex backup --to <destination>`
2. Verify the snapshot and hashes:
   `vertex backup --verify <destination>`
3. Restore first into an isolated root. External dispatch must remain fenced by the operator:
   `vertex backup --restore <isolated-root> --from <destination>`
4. If the exact clean-machine restore drill authorizes it, use
   `vertex backup --restore <isolated-root> --from <destination> --skip-preflight`.
   The normal restore path verifies the backup before applying it.
5. Reopen the fact databases and verify storage, readiness, and baseline reconstruction.
6. Record the D-13 checkpoint evidence with `scripts/checkpoint_repository.py` when it is available, but do not infer that an absent helper proves recovery.
7. Do not overwrite live state or another program from a restore drill.

## Incident

1. Stop the active job or delivery path; prevent retries and external sends.
2. Preserve the run manifest, gate evidence, logs, and exact candidate SHA.
3. Triage with read-only commands:
   `vertex doctor --edition <edition>`
   `vertex freshness --edition <edition>`
   `vertex publish-gate --edition <edition> --issue <issue>`
4. Reconcile any uncertain provider effect before retrying.
5. Restore only from a verified backup and rerun the integrity checks.
6. Record the incident owner, affected scope, root cause, recovery action, and next review date in the private operator record.
