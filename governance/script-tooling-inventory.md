# Vertex Script Tooling Inventory

This inventory is the disposition record for top-level Python tools in `scripts/`.
It is intended to prevent historical one-off tooling from being mistaken for a
supported entrypoint.

## Status definitions

- **Active**: invoked by CI, a maintained command, or a canonical spec/workflow.
- **On-demand**: operator or maintainer invokes it explicitly; there is no implicit CI/command entrypoint.
- **Historical**: completed a migration, extraction, qualification, or one-time repair and is not a supported entrypoint.
- **Retired**: removed from the repository and retained only in this inventory if a retirement record is needed.

Historical and retired tooling must not be used as new production entrypoints.
Restore or extend tooling only through a current, reviewed feature or maintenance item.

## Top-level script inventory

| Path | Status | Purpose and disposition |
|---|---|---|
| `scripts/adf_baseline.py` | On-demand | Captures or verifies activation baselines for an explicit operator-selected program. |
| `scripts/adf_cpk_audit.py` | On-demand | Audits ADF CPK/SQLite migration prerequisites and regenerates its governance record. |
| `scripts/adf_evidence_drift_check.py` | On-demand | Compares activation evidence against the tracked baseline and is called by activation verification. |
| `scripts/adf_kusto_bench.py` | On-demand | Runs the operator-selected ADF Kusto benchmark. |
| `scripts/archive_obsolete_risks.py` | Historical | One-time archive repair; invoke only for the migration context captured in its tests. |
| `scripts/audit_consolidated_decision_gates.py` | On-demand | Builds a human-readable and JSON decision-gate approval packet. |
| `scripts/check_backlog_citations.py` | Active | CI guard for backlog/spec citation integrity. |
| `scripts/checkpoint_repository.py` | On-demand | Creates a mutex-protected, restore-verified recovery checkpoint at an explicit destination. |
| `scripts/check_coverage_baseline.py` | Historical | Coverage-baseline helper superseded by CI's current coverage aggregation policy. |
| `scripts/check_publication_content.py` | Active | CI/publication content guard; also used by disclosure verification. |
| `scripts/check_spec_bulk_deletion.py` | Active | CI guard for canonical spec bulk deletion. |
| `scripts/check_spec_drift.py` | Active | CI/spec-maintenance guard for canonical spec drift. |
| `scripts/check_test_evidence.py` | Active | CI guard for test evidence references and quality records. |
| `scripts/classify_workstream_id_consumers.py` | On-demand | Diagnostic inventory of workstream-ID call sites. |
| `scripts/compare_magazine_fidelity.py` | On-demand | Compares magazine render fidelity artifacts for an explicit operator-selected review. |
| `scripts/debt_baseline.py` | On-demand | Generates or checks debt-baseline evidence. |
| `scripts/derive_code_completion.py` | On-demand | Derives code-completion evidence for operator or governance review. |
| `scripts/derive_l2_traceability.py` | On-demand | Derives L-2 requirement and scenario traceability plus launch-manifest evidence. |
| `scripts/derive_operational_completion.py` | On-demand | Derives the operational-completion view used by governance tooling. |
| `scripts/derive_relo_progress.py` | On-demand | Derives RELO release-progress evidence. |
| `scripts/derive_spec_counts.py` | Active | Canonical live-tree count source referenced by canonical specs and spec checks. |
| `scripts/derive_test_file_timings.py` | On-demand | Rebuilds test-partition timing weights. |
| `scripts/evaluate_vertical_artifacts.py` | On-demand | Evaluates vertical-study artifacts outside the normal report path. |
| `scripts/extract_report_pipeline.py` | Historical | Applied the one-time report.py pipeline extraction and is not an entrypoint. |
| `scripts/ga_s1_spike.py` | On-demand | Operator qualification probe for WorkIQ retrieval; it does not enable production routing. |
| `scripts/generate_cli_reference.py` | Active | Generates the CLI reference snapshot checked by spec and CI guardrails. |
| `scripts/generate_spec_references.py` | Active | Generates the gate and typed-config reference snapshot checked by spec and CI guardrails. |
| `scripts/generate_intent_routes.py` | Active | Maintains the intent-route catalog used by CLI routing contracts. |
| `scripts/migrate_autonomy_audit.py` | Historical | Applied the autonomy-audit migration; keep only as migration evidence, not a live repair path. |
| `scripts/migrate_edition_output.py` | Historical | Completed the edition publication-layout migration; canonical code now owns the layout. |
| `scripts/migrate_nudge_layout.py` | Historical | Applied the nudge-layout migration and remains only as migration evidence. |
| `scripts/migrate_runtime_dir.py` | Historical | Applied the runtime-directory migration; canonical doctor/storage code owns current layout. |
| `scripts/nudge_state_compact.py` | On-demand | Compacts remaining legacy nudge state files during a scoped operator repair. |
| `scripts/nudge_state_migrate.py` | On-demand | Migrates nudge state schema while preserving governed state behavior. |
| `scripts/partition_tests.py` | Active | Maintainer-facing test partition tool used by partition and timing workflows. |
| `scripts/phase0_parity_check.py` | Historical | Applied the Phase 0 parity investigation and is not a maintained gate. |
| `scripts/phase4a_parity_check.py` | Historical | Applied the Phase 4A parity investigation and is not a maintained gate. |
| `scripts/phase5_gather_deletions.py` | Historical | Applied the old gather-path deletion and rewrites no live source today. |
| `scripts/phase5_test_migrations.py` | Historical | Applied the old gather-test migration and is not a live test-maintenance tool. |
| `scripts/prepare_relo_w6_uat.py` | On-demand | Prepares a scoped RELO-W6 UAT manifest for operator/human qualification. |
| `scripts/program_inventory.py` | On-demand | Reports repository-backed program inventory for maintainer review. |
| `scripts/proof_run.py` | On-demand | Records a single non-forced confirm proof artifact for a named edition. |
| `scripts/quarantine_synthetic_ai_telemetry.py` | On-demand | Repairs synthetic AI telemetry contamination in an explicitly supplied sidecar. |
| `scripts/reconcile_archive_index.py` | On-demand | Reconciles the archive index with local archive state. |
| `scripts/reconcile_stray_fact_stores.py` | On-demand | Reconciles explicitly identified stray fact stores. |
| `scripts/record_flake.py` | On-demand | Records a scoped pytest flake bucket. |
| `scripts/regen_source_contract_gap.py` | Historical | Generated one program source-contract gap report; current program/config tooling owns that surface. |
| `scripts/regenerate_activation_evidence.py` | On-demand | Regenerates activation evidence from an explicit release commit and operator inputs. |
| `scripts/relo_trusted_workflow_baseline.py` | On-demand | Builds a trusted RELO workflow baseline for comparison. |
| `scripts/rev_precommit_quality.py` | Active | Precommit-quality entrypoint for disclosure, REV, and repository evidence checks. |
| `scripts/rev_quality_check.py` | On-demand | Runs the REV corpus or quality check selected by its explicit flags. |
| `scripts/run_activation_judge.py` | On-demand | Runs the activation LLM judge for its build/QA qualification surface. |
| `scripts/run_pip_audit.py` | Active | CI dependency-audit entrypoint. |
| `scripts/run_relo_w6_shadow_harness.py` | On-demand | Runs the scoped RELO-W6 shadow/evaluation harness. |
| `scripts/run_rev_judge.py` | On-demand | Runs the REV judge/evaluation workflow. |
| `scripts/run_test_partition.py` | Active | CI test-partition runner. |
| `scripts/safety_sandbox.py` | On-demand | Runs the S-0 synthetic copy-and-compare harness for an explicit child command; it is not an OS sandbox or maintained production entrypoint. |
| `scripts/setup_test_program.py` | Active | Creates the synthetic test-program fixture used by CI and tests. |
| `scripts/triage_mypy_baseline.py` | Historical | Applied historical mypy-baseline triage; current mypy configuration does not invoke it. |
| `scripts/trust_census.py` | On-demand | Census of program signals, review decisions, and management fact families. |
| `scripts/update_tech_spec_wi81.py` | Historical | Applied one historical WI-8.1 tech-spec edit and is not a spec-maintenance entrypoint. |
| `scripts/verify_activation.py` | Active | Canonical activation self-test and operator verification entrypoint. |
| `scripts/verify_consolidated_claims.py` | Active | CI/spec claim-verification guard. |
| `scripts/verify_disclosure_candidate.py` | Active | CI disclosure-candidate and publication-safety guard. |
| `scripts/verify_gap_register.py` | Historical | Targets retired `specs/gaps.md`; with that default file absent, its default invocation exits 2, so it is not a maintained gate or entrypoint. |
| `scripts/verify_relo.py` | Active | Canonical RELO implementation/verifier entrypoint. |
| `scripts/verify_relo_qualification_packet.py` | Active | Maintained RELO qualification-packet verifier. |
| `scripts/verify_relo_w6.py` | Active | Canonical RELO-W6 verification entrypoint. |
| `scripts/verify_spec_citations.py` | Active | CI/spec citation-verification guard. |
| `scripts/vertex_onboard_scaffold.py` | On-demand | Generates a scoped Vertex onboarding scaffold. |
