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
4. Review the HTML, EML, Markdown, and projector artifacts.
5. Confirm only after every hard gate passes:
   `vertex confirm --edition <edition> --issue <issue>`
6. Verify the publication manifest and lineage before manual delivery.
7. Deliver the EML manually and record the TPM attestation outside the repository.

Do not send, confirm, gather live, or write program state unless the current execution authorization explicitly allows that exact step.

## Backup and Restore

1. Run `vertex backup --program <program> --destination <destination>` only in an authorized environment.
2. Verify the manifest and hashes before rotating or deleting an older copy.
3. Restore first into an isolated root with external dispatch fenced:
   `vertex restore --program <program> --source <destination> --target <isolated-root> --external-dispatch fenced`
4. Reopen the fact databases and verify storage, readiness, and baseline reconstruction.
5. Do not overwrite live state or another program from a restore drill.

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
