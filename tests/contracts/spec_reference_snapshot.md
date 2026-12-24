# Vertex Generated Spec References

Generated from `src/core/quality_gates/gate_registry.py` and typed config models.
Do not edit manually. Regenerate with `python scripts/generate_spec_references.py`.

## CLI Exit-Code Authority

Numeric CLI command semantics are owned by `tests/contracts/cli_reference_snapshot.md`, generated from the live Typer command tree by `scripts/generate_cli_reference.py`. This snapshot does not duplicate command exits; canonical specs cite that generated authority instead.

## Runtime Quality Gates

| Gate | Check | Forceable | Failure exit |
|---|---|---|---|
| **QG-1** | Freshness report contains no blocking items | Yes | 2 |
| **QG-DM-1** | Hash-chain integrity | No | 3 |
| **QG-DM-4** | Hardlock immutability | No | 3 |
| **QG-DM-5** | Gap-detection SLA advisory | Yes | 1 |
| **QG-DM-6** | Candidate-triage latency advisory | Yes | 1 |
| **QG-DM-7** | Unresolved-conflict budget advisory | Yes | 1 |
| **QG-DM-13** | Claim freshness advisory | Yes | 1 |
| **QG-DM-10** | Projection freshness advisory | Yes | 1 |
| **QG-9** | No overdue target dates | Yes | 2 |
| **QG-10** | Material ADO changes have narrative coverage | Yes | 2 |
| **QG-11** | No ADO-state versus prior-claim contradictions | No | 3 |
| **QG-17** | Contradiction packets have narrative acknowledgment | Yes | 3 |
| **QG-12** | Chronic High dimensions have escalation coverage | Yes | 2 |
| **QG-13** | Active High items have signal or narrative coverage | No | 3 |
| **QG-14** | High dimensions have next-best-action coverage | Yes | 2 |
| **QG-15** | Open actions have owner and due date | Yes | 2 |
| **QG-16** | Risk-linked milestones have recent trajectory evidence | Yes | 2 |
| **QG-19** | Dependency cascades have explicit resolution plans | Yes | 2 |
| **QG-4** | Ban-list violations are absent | No | 3 |
| **QG-5** | Verbosity violations are absent | No | 3 |
| **QG-6** | Manifest exists and matches the expected snapshot hash | No | 3 |
| **QG-8** | No dimension risk is Unknown / Needs Input | No | 3 |
| **QG-2** | Hygiene warnings are absent | Yes | 2 |
| **QG-3** | Review status is fully approved | Yes | 2 |
| **QG-7** | Archive index is consistent | Yes | 2 |
| **QG-18** | Rendered email remains Outlook-safe | Yes | 2 |
| **CG-01** | Continuity health banner is absent above scorecards | No | 3 |
| **CG-02** | Continuity decision strip is not standalone | No | 3 |
| **CG-03** | Continuity What Changed feed is absent from published output | No | 3 |
| **CG-04** | Continuity navigation uses the approved jump structure | No | 3 |
| **CG-05** | Continuity scorecard and section order is preserved | No | 3 |
| **CG-06** | Continuity cadence note precedes scorecards | No | 3 |
| **CG-07** | Continuity output has no visible tool attribution | No | 3 |
| **CG-08** | Continuity snapshot ribbon is absent | No | 3 |
| **CG-09** | Continuity issue number appears only in the title line | No | 3 |
| **QG-B1** | Trusted section roster continuity | Yes | 0 (no failing call) |
| **QG-B2** | Trusted scorecard composition continuity | Yes | 0 (no failing call) |
| **QG-B3** | Seeded narratives changed or received section approval | Yes | 2 |
| **QG-CE1** | Claim-extraction calibration | Yes | 3 |
| **RELO-QG-05** | Claim evidence is release-blocking | No | 3 |
| **QG-P** | Persona signal compliance | No | 3 |
| **QG-CI-01** | Milestone WI IDs are not stub placeholders | Yes | 3 |
| **QG-CI-02** | Scorecard OData filters are valid | Yes | 3 |
| **QG-20** | Chart cache freshness | Yes | 2 |
| **QG-21** | Decoded chart PNG size is at most 100 KiB | No | 3 |
| **QG-22** | Blocking chart freshness | No | 3 |
| **QG-23** | Executive summary evidence similarity | Yes | 1 |
| **QG-24** | Metric injection and ADO field hygiene | Yes | 1 |
| **QG-25** | Email signal yield circuit breaker | Yes | 0 (no failing call) |
| **QG-SG-01** | Source health | Yes | 1 / 3 |
| **QG-SG-09** | High-confidence contradiction blocks | No | 3 |
| **QG-SG-20** | State-drift warning blocks | No | 3 |
| **QG-26** | External-dependency state | Yes | 3 |
| **QG-WS5B** | AI per-run budget | Yes | 0 (no failing call) |
| **QG-28** | KPI degraded-query advisory | Yes | 1 |
| **QG-WIQ-1** | Pending WorkIQ signal blocks confirmation | No | 3 |
| **QG-WIQ-2** | WorkIQ evidence presence advisory | Yes | 1 |
| **QG-WIQ-3** | Per-source WorkIQ freshness advisory | Yes | 1 |
| **QG-WIQ-4** | WorkIQ run-cost information | No | 0 (no failing call) |
| **QG-WIQ-5** | Transcript identifier doctor warning | No | 1 |
| **QG-WIQ-6** | M365 signal-recency doctor warning | No | 1 |
| **QG-WIQ-7** | Blurb provenance | Yes | 3 |
| **QG-WIQ-8** | Transcript-extraction doctor warning | No | 1 |
| **QG-WIQ-9** | workiq_latest divergence doctor warning | No | 1 |

## Contract-Only Quality Gates

| Gate | Contract | Forceable |
|---|---|---|
| **QG-DM-2** | CI-only data-model contract 2 | No |
| **QG-DM-3** | CI-only data-model contract 3 | No |
| **QG-DM-8** | CI-only data-model contract 8 | No |
| **QG-DM-9** | Backfill entity-resolution acceptance | No |
| **QG-DM-11** | CI-only data-model contract 11 | No |
| **QG-DM-12** | CI-only data-model contract 12 | No |

## Reserved and Policy Quality Gates

| Gate | Policy | Enforcement point | Behavior | Forceable | Activation | Delegate |
|---|---|---|---|---|---|---|
| **QG-29** | AI Release Audit | Before AI result consumption | Discard AI result and use deterministic fallback; state mutation remains blocked | No | Slice 2 per migrated feature |  |
| **QG-30** | Source Completeness | Gather and confirm | Required unbound/unknown source blocks; transient failures require explicit unexpired waiver through existing source_waiver_store.py | Only through waiver policy | Slice 2 |  |
| **QG-31** | Channel Budget | Channel runtime and report | Cancel/degrade over-budget optional channel; any inline-prohibited invocation blocks that path | No | Slice 1 |  |
| **QG-32** | Context Budget | Before provider invocation | Reject compile and use bounded fallback | No | Slice 2 |  |
| **QG-33** | AI Economics | Before and after provider invocation | Spend ceiling blocks additional frontier call; avoidance miss is cockpit/advisory until certification | Spend: no; avoidance: n/a | Phase 0 telemetry, Slice 5 enforcement | QG-WS5B |
| **QG-34** | Cross-Surface Consistency | Before artifact write and confirm | Material conflict blocks affected artifact; non-material conflict warns | Material: no | Slice 2 | QG-17 |
| **QG-35** | Actuation Intent | Before outbox enqueue and dispatch | Missing/stale intent, approval, preflight, or receipt blocks mutation | No | Slice 1 |  |
| **QG-36** | Value Evidence | Cockpit/value render | Unsupported metric is hidden and marked unavailable; never blocks program publication | n/a | Phase 0 |  |
| **QG-37** | State Authority | Startup of mutating command and doctor | Ambiguous authoritative path blocks mutation | No | Slice 1 |  |
| **QG-38** | Cockpit Freshness | Cockpit build/show | Stale snapshot displays age and warns; rebuild when safe | n/a | Phase 0 |  |
| **QG-39** | Source Semantic Integrity | Gather/report/confirm | Missing required relation/metric semantics blocks affected material section; optional source warns | Through existing source-waiver policy | Slice 2 |  |
| **QG-40** | Extraction Certification | Proposal authority promotion | Uncertified risk/inferred-dependency/entity-binding classes remain advisory and cannot earn automatic authority | No | Slice 4 pilot reporting; fleet certification in ADF-W6.2 |  |

## Typed Config Reference

### `Program`

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | Yes | `` |
| `id` | `str` | Yes | `` |
| `name` | `str` | Yes | `` |
| `chapter_namespace` | `str \| None` | No | `None` |
| `maturity_level` | `int` | No | `0` |
| `objective` | `str \| None` | No | `None` |
| `mission` | `str \| None` | No | `None` |
| `current_phase` | `str \| None` | No | `None` |
| `pillars` | `tuple[str, ...]` | No | `()` |
| `glossary` | `dict[str, str] \| None` | No | `None` |
| `leadership_readers` | `tuple[LeadershipReader, ...]` | No | `()` |
| `writing_style` | `WritingStyle \| None` | No | `None` |
| `tone_calibration` | `ToneCalibration \| None` | No | `None` |
| `key_dependencies` | `tuple[LegacyDependency, ...]` | No | `()` |
| `author_defaults` | `AuthorConfig \| None` | No | `None` |
| `distribution_defaults` | `DistributionConfig \| None` | No | `None` |
| `ado` | `ADOConfig \| None` | No | `None` |
| `ai` | `AIConfig \| None` | No | `None` |
| `kusto` | `KustoConfig \| None` | No | `None` |
| `m365` | `M365Config \| None` | No | `None` |
| `source_confidence_order` | `tuple[str, ...]` | No | `()` |
| `storage_backend` | `str` | No | `'file'` |
| `expected_gather_cadence_hours` | `float \| None` | No | `None` |
| `golden_queries` | `tuple[str, ...]` | No | `()` |
| `min_channel_completeness_pct` | `int` | No | `80` |
| `backfill_max_days` | `int` | No | `14` |
| `gather` | `GatherActivationConfig` | No | `<factory>` |
| `knowledge_scopes` | `tuple[str, ...]` | No | `()` |

### `EditionConfig`

| Field | Type | Required | Default |
|---|---|---|---|
| `schema_version` | `str` | Yes | `` |
| `id` | `str` | Yes | `` |
| `program_id` | `str` | Yes | `` |
| `name` | `str` | Yes | `` |
| `type` | `str` | Yes | `` |
| `altitude` | `str` | Yes | `` |
| `cadence` | `str` | Yes | `` |
| `send_day` | `str \| None` | No | `None` |
| `send_time_local` | `str \| None` | No | `None` |
| `timezone` | `str \| None` | No | `None` |
| `author` | `AuthorConfig \| None` | No | `None` |
| `distribution` | `DistributionConfig \| None` | No | `None` |
| `ado` | `dict[str, any] \| None` | No | `None` |
| `ai` | `dict[str, any] \| None` | No | `None` |
| `kusto` | `dict[str, any] \| None` | No | `None` |
| `m365` | `dict[str, any] \| None` | No | `None` |
| `workstream_filter` | `WorkstreamFilter \| None` | No | `None` |
| `brand_name` | `str \| None` | No | `None` |
| `brand_header_url` | `str \| None` | No | `None` |
| `scope_note` | `str \| None` | No | `None` |
| `scorecard_sort` | `str` | No | `'risk_desc'` |
| `scorecard_plain_text_only` | `bool` | No | `False` |
| `layout_mode` | `str` | No | `'dashboard'` |
| `cadence_note` | `dict[str, str] \| None` | No | `None` |
| `ado_fetch_timeout_seconds` | `int \| None` | No | `None` |
| `forecast_enabled` | `bool` | No | `False` |
| `mobile_safe_scorecards` | `str \| None` | No | `None` |
| `type_scale_v2` | `bool` | No | `False` |
| `executive_style` | `bool` | No | `False` |
| `calibration_pilot` | `bool` | No | `False` |
| `audience_scope_ids` | `tuple[str, ...]` | No | `()` |
| `carry_forward_prose` | `bool` | No | `False` |

### `ADOConfig`

| Field | Type | Required | Default |
|---|---|---|---|
| `organization` | `str` | Yes | `` |
| `project` | `str` | Yes | `` |
| `area_paths` | `tuple[str, ...]` | Yes | `` |
| `work_item_types` | `tuple[str, ...]` | Yes | `` |
| `excluded_states` | `tuple[str, ...]` | Yes | `` |
| `date_window_days` | `int` | Yes | `` |
| `api_timeout_seconds` | `int` | No | `30` |
| `proposal_ttl_hours` | `int` | No | `72` |
| `required_tags` | `tuple[str, ...]` | No | `()` |

### `AIConfig`

| Field | Type | Required | Default |
|---|---|---|---|
| `enabled` | `bool` | Yes | `` |
| `budget_usd_per_run` | `float` | Yes | `` |
| `budget_usd_per_feature` | `float \| None` | No | `None` |
| `blurb_deployment` | `str \| None` | No | `None` |
| `blurb_backup_deployment` | `str \| None` | No | `None` |
| `exec_summary_deployment` | `str \| None` | No | `None` |
| `exec_summary_backup_deployment` | `str \| None` | No | `None` |
| `temperature` | `float \| None` | No | `None` |
| `requests_per_minute` | `int \| None` | No | `None` |

### `KustoConfig`

| Field | Type | Required | Default |
|---|---|---|---|
| `enabled` | `bool` | Yes | `` |
| `queries` | `tuple[KustoQuery, ...]` | No | `()` |
| `max_concurrency` | `int` | No | `1` |

### `M365Config`

| Field | Type | Required | Default |
|---|---|---|---|
| `enabled` | `bool` | Yes | `` |
| `prefer_agency` | `bool` | No | `True` |
| `workiq_queries` | `dict[str, str] \| None` | No | `None` |
| `icm_incidents_url` | `str \| None` | No | `None` |
| `workiq_enrich_schedule` | `str \| None` | No | `None` |
| `retrieval` | `WorkIQRetrievalConfig \| None` | No | `None` |
| `rev` | `RevRetrievalProfile \| None` | No | `None` |

### `WorkIQRetrievalConfig`

| Field | Type | Required | Default |
|---|---|---|---|
| `discovery_mode` | `str` | No | `'legacy_nl'` |
| `discovery_union_runs` | `int` | No | `1` |
| `discovery_lookback_days` | `int` | No | `14` |
| `per_thread_extraction` | `bool` | No | `False` |
| `per_thread_top_k` | `int` | No | `3` |
| `per_thread_one_hop` | `bool` | No | `False` |
| `max_calls_per_cycle` | `int` | No | `40` |
| `max_wall_clock_seconds` | `int` | No | `600` |

### `GatherActivationConfig`

| Field | Type | Required | Default |
|---|---|---|---|
| `run_manifest_mode` | `Literal[off, shadow, enforce]` | No | `'shadow'` |
| `committed_scope_source` | `Literal[gather_run]` | No | `'gather_run'` |
| `full_discovery_cadence_hours` | `int` | No | `24` |
| `freshness_warn_hours` | `int` | No | `30` |
| `freshness_block_hours` | `int` | No | `48` |
