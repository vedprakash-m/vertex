# Vertex

[![CI](https://github.com/vedprakash-m/vertex/actions/workflows/ci.yml/badge.svg)](https://github.com/vedprakash-m/vertex/actions/workflows/ci.yml)

Vertex is a governed intelligence platform for Technical Program Managers and Engineering Managers. It ingests multi-source evidence, computes deltas and judgments, and renders Outlook-compatible HTML newsletters and related delivery surfaces. The product is designed to reduce manual status assembly while keeping source traceability, editorial judgment, and publication controls explicit.

> **Project status**
>
> The deterministic workflow, report pipeline, review surfaces, governed stores,
> and optional integration/AI boundaries are implemented and covered by the
> repository's tests. Operational qualification for a real program, source set,
> and operator environment remains separate evidence. Passing tests or generating
> a synthetic report does not establish production readiness.

## Why Vertex exists

Program status is usually spread across work trackers, telemetry, documents, communications, and local editorial decisions. Manually reconciling those sources creates several recurring risks:

- published statements can lose their evidence;
- changes are harder to see than the current state;
- stale or incomplete inputs can look authoritative;
- report assembly becomes detached from structured program state;
- automated assistance can cross a boundary the operator has not approved.

Vertex addresses these problems with a shared, source-aware program model and a CLI workflow for gathering evidence, reviewing changes, drafting outputs, and confirming an approved snapshot. The report is a projection of the program model, not a separate source of truth.

## Design principles

### Deterministic core

Domain models, analytical engines, stores, renderers, and quality gates live in the deterministic core. Optional AI and external integrations are composed at the command boundary rather than imported into the core.

### Traceability by construction

Every published fact is expected to cite its origin. Attribution, provenance records, lineage, and retained source references are part of the data and rendering model rather than an afterthought.

### Human confirmation before publication

Vertex surfaces evidence and proposals; it does not silently replace author judgment. The normal cycle includes draft generation, author edits, explicit review, and a confirmation step. Supported report dry runs do not write confirmed archive state.

### Quality gates fail closed

Publication validation covers manifest integrity, source and risk completeness, editorial rules, review state, and other configured contracts. A missing risk level represented as `Needs Input` is a hard publication block. Forceable warnings remain distinct from non-forceable blocks.

### Privacy by default

Real programs, credentials, communications, generated publications, operational evidence, and program databases are local or ignored. The tracked repository contains generic source code, sealed synthetic fixtures, schemas, templates, canonical specifications, and public governance contracts.

## Architecture

Vertex uses a three-zone hybrid architecture:

```mermaid
flowchart LR
    C["Zone C: M365 and external adapters"] -->|"typed evidence and proposals"| O["CLI orchestration"]
    B["Zone B: optional AI"] -->|"validated drafts and analysis"| O
    O -->|"governed reads and workflows"| A["Zone A: deterministic core"]
    C -->|"normalized evidence"| A
    B -->|"validated outputs"| A
    A --> R["Reports, reviews, ledgers, and local state"]
    O --> G["Quality gates and confirmation"]
    G -->|"confirmed snapshot"| R
```

| Zone | Location | Responsibility |
|---|---|---|
| A — deterministic core | `src/core/` | Models, engines, stores, renderers, validators, quality gates, and program-state projections |
| B — AI | `src/ai/` | Opt-in drafting, synthesis, extraction, review assistance, routing, and safety processing |
| C — external integration | `src/m365/` | Microsoft 365 and supported external-source adapters, enrichment, and delivery integrations |
| Orchestration | `src/commands/` | CLI workflows that compose the zones and enforce command-level controls |

The import boundary is an architectural invariant: `src/core/` must not import from `src/ai/` or `src/m365/`. The rule is enforced by an AST-based contract test in `tests/contracts/test_import_boundaries.py`.

Azure DevOps and Kusto acquisition clients are allowed in the deterministic core. They provide typed external data acquisition; AI and Microsoft 365 concerns still remain outside the core.

### Confirmed snapshot write path

Confirmed snapshots have one canonical writer:

```text
vertex confirm
    -> validation and quality gates
    -> snapshot_store.write_confirmed()
    -> staged, guarded archive promotion
```

Only `src/commands/confirm.py` calls `snapshot_store.write_confirmed()`. Draft generation and review are separate paths. This single-write-path invariant is checked in CI.

## Capabilities and status

Vertex has a broad implementation surface, but implemented code and qualified operation are intentionally described separately.

### What works today

The repository contains capability areas for:

- source gathering and enrichment across configured tracker, telemetry, document, communication, and analytics adapters;
- a shared program model covering workstreams, risks, dependencies, milestones, decisions, actions, claims, and evidence;
- append-only journals, event ledgers, trajectory history, projections, retained snapshots, and program fact stores;
- delta, freshness, scorecard, vitality, trajectory, dependency, and coverage analysis;
- Outlook-compatible HTML, Markdown, EML, Teams-oriented output, reviewer panes, decks, briefs, and related local artifacts;
- explicit override, narrative, proposal, review, and confirmation workflows;
- optional AI drafting and synthesis behind safety, validation, policy, and release-audit boundaries;
- diagnostics, readiness checks, privacy checks, storage inspection, and operator-focused cockpits;
- synthetic programs, contract tests, golden render fixtures, and fresh-clone smoke paths.

The weekly newsletter remains the primary operating loop. The PRD defines a larger program-intelligence direction, but code presence is not a deployment approval.

### In progress or aspirational

The canonical product direction includes broader TPM and Engineering Manager adoption, additional source ecosystems, stronger multi-program operation, and more earned automation. The PRD also identifies later-phase work involving unattended operation, additional source authority, richer source completeness, production AI adoption, recovery qualification, and higher-autonomy actuation.

These areas may contain interfaces, policy, scaffolding, or shadow paths, but must be described as in qualification unless their required live evidence and owner approval exist. Current roadmap work has no public date commitment in this README.

## Quick start

### Prerequisites

- Python 3.11.5 or later;
- Git;
- a local Python virtual environment.

Vertex is developed and tested on Linux and Windows. Installable extras are split by optional capability.

### Install

```bash
git clone https://github.com/vedprakash-m/vertex.git
cd vertex

python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell
# .\.venv\Scripts\Activate.ps1

pip install -e ".[dev,ai,ai-local,m365,kusto,render]"
```

The base package has no runtime requirement for the optional AI, Microsoft 365, Kusto, rendering, or development extras. Install only the extras needed for a deployment if desired.

### Use the sealed synthetic example

The repository ships `programs/_templates/example_tpm/` and the edition `example_tpm_weekly`. To keep generated files out of the checkout, point `VERTEX_PROGRAMS_ROOT` at an external local directory and copy the sealed template tree there:

```bash
export VERTEX_PROGRAMS_ROOT="/path/outside/the/checkout/programs"
mkdir -p "$VERTEX_PROGRAMS_ROOT"
cp -R programs/_templates "$VERTEX_PROGRAMS_ROOT/"

vertex doctor --edition example_tpm_weekly
vertex report --edition example_tpm_weekly --dry-run --no-open
```

On Windows PowerShell, set the same variable with `$env:VERTEX_PROGRAMS_ROOT = "C:\path\outside\the\checkout\programs"` and use the corresponding directory copy command.

The report command produces draft artifacts. It does not establish that the example is suitable for a real program or that live providers are configured. Use `--dry-run` while learning the workflow.

For a no-write conversational preview of the bundled fictional setup, run:

```bash
vertex setup --demo
```

### Key commands

| Command | Purpose |
|---|---|
| `vertex report --edition <edition> --dry-run` | Generate report drafts without confirmed archive writes |
| `vertex confirm --edition <edition>` | Validate and confirm an issue through the governed archive path |
| `vertex freshness --edition <edition>` | Report stale work and grouped freshness findings |
| `vertex doctor --edition <edition>` | Validate configuration, references, state, and selected readiness checks |

The live CLI is the command contract. Run `vertex --help` and `vertex <command> --help` for current options. CI verifies the generated [`cli_reference_snapshot.md`](tests/contracts/cli_reference_snapshot.md).

## Typical workflow

A representative deterministic authoring loop is:

```text
gather
  -> enrich when configured
  -> triage and proposal review
  -> report --dry-run
  -> edit narratives and overrides
  -> review sections and supporting evidence
  -> confirm
```

Commands that can contact external systems are configuration- and credential-dependent. Use local fixtures or dry-run paths until the selected source contract, access, and privacy boundary are understood.

## Configuration

Vertex is configuration-driven. Program-owned inputs, edition definitions, and runtime state are deliberately separated:

- `programs/<program>/program.yaml` — program identity and source policy;
- `programs/<program>/editions/*.yaml` — output and workflow definitions;
- `programs/<program>/narratives/` — per-issue editorial Markdown;
- `programs/<program>/overrides/` — structured risk and metadata overrides;
- `programs/<program>/journal/` — append-only signals and decisions;
- `programs/<program>/runtime/` — managed runtime state;
- `programs/<program>/publications/` — generated local delivery artifacts;
- `vertex/policies/` — versioned platform policy;
- `reports/schemas/` — tracked report and artifact schemas.

The binding configuration contract is [Technical Specification §10, Configuration System](specs/vertex-tech-spec.md#10-configuration-system). The PRD configuration examples are illustrative, not a substitute for the technical schema and resolution rules.

Operating program homes are expected to be local and private. The repository `programs/`, `vertex-db/`, `knowledge/`, and generated report areas are gitignored except for explicitly tracked examples and schemas. A configured external `VERTEX_PROGRAMS_ROOT` must be absolute and pass workspace admission checks.

Keep local credentials in an ignored `.env` or an approved credential store. Never place them in command arguments, YAML, documentation, fixtures, or commit metadata.

## Outputs and rendering

The UX contract supports multiple reading speeds:

| Reading mode | Intended use | Typical content |
|---|---|---|
| Glance | Fast orientation | health and navigation |
| Scan | Change review | top items, deltas, and scorecards |
| Deep dive | Evidence and narrative review | workstream detail, executive context, and attribution |

Rendering principles are:

- lead with meaningful change instead of static state;
- omit or visibly mute unchanged detail when appropriate;
- use color for risk meaning rather than decoration;
- preserve source attribution in published output;
- treat the author as editor rather than assembler;
- render Outlook email with table-based HTML and inline styles;
- keep accessibility, client compatibility, and degradation explicit.

The email contract uses a 680px outer table and a 640px content area. The canonical font stack is `Segoe UI, -apple-system, Roboto, Helvetica, Arial, sans-serif`. Outlook constraints and the supported/best-effort client matrix are defined in the [UX specification](specs/vertex-ux-spec.md#14-outlook-html-constraints).

## Quality and governance

### Tests

Run the normal non-live functional selection with:

```bash
python -m pytest tests/ -q -m "not perf and not integration and not operator"
```

The CI workflow also runs performance nodes, ten functional shards, Windows smoke tests, a fresh-clone install and migration path, and a final fail-closed evidence check. `integration` and `operator` markers represent qualification that is not covered by the standard public selection.

Coverage policy is defined in [`governance/test-policy.json`](governance/test-policy.json). It includes:

- a 95.0 whole-source statement target;
- hash-bound whole-source baseline floors;
- branch coverage checks;
- a 93.0 changed-code statement floor for the current release policy;
- required architecture, dry-run, quality-gate, and zone-boundary tests.

Coverage policy values can change through governance. The policy file is the source of truth.

### CI quality gates

The [`CI` workflow](.github/workflows/ci.yml) contains:

- canonical spec drift, citation, and bulk-deletion checks;
- publication-content privacy and secret scanning;
- outgoing commit metadata review;
- CLI reference drift checks;
- type checking and frozen-install validation;
- functional shards with line and branch coverage;
- bounded performance checks;
- fresh-clone wheel-only install and synthetic-program smoke tests;
- selected Windows concurrency and encoding smoke tests;
- `pip-audit --strict`;
- a required aggregate that rejects incomplete or failed evidence.

Local publication and specification checks include:

```bash
python scripts/check_spec_drift.py
python scripts/verify_spec_citations.py
python scripts/check_publication_content.py README.md
```

These checks reduce common release and disclosure risks. They do not replace review of the exact content, destination, credentials, provider permissions, or operational evidence.

### Architecture decisions

Non-trivial architectural choices are recorded as Architecture Decision Records under [`governance/decisions/`](governance/decisions/). ADRs are dated, numbered, cross-referenced, and immutable once accepted. Use the tracked [ADR template](governance/decisions/0000-template.md) for a new decision.

Governance also tracks threat modeling, privacy classification, AI model lifecycles, non-functional policy, test evidence, role charters, and operator runbooks.

## Repository layout

| Path | Purpose |
|---|---|
| `.github/` | CI and repository automation |
| `governance/` | ADRs, policy, threat and privacy contracts, model records, and test policy |
| `programs/` | Ignored local program homes plus the tracked synthetic template |
| `reports/` | Generated local reports; tracked JSON schemas live under `reports/schemas/` |
| `scripts/` | Validation, migration, setup, evidence, and maintenance tools |
| `specs/` | The three canonical product, technical, and UX specifications |
| `src/core/` | Zone A deterministic models, engines, stores, and rendering |
| `src/ai/` | Zone B optional AI features and safety pipeline |
| `src/m365/` | Zone C external and Microsoft 365 integration adapters |
| `src/commands/` | CLI orchestration and command workflows |
| `templates/` | Jinja2 email, Markdown, Teams, review, and deck templates |
| `tests/` | Unit, contract, golden, synthetic, performance, and integration tests |
| `vertex/` | Policies, policy data, and intent-route metadata |

## Documentation

- [Product Requirements Document](specs/vertex-prd.md) — vision, goals, functional requirements, scope, phases, and success criteria;
- [Technical Specification](specs/vertex-tech-spec.md) — architecture, data models, CLI behavior, configuration, storage, and implementation contracts;
- [UX Specification](specs/vertex-ux-spec.md) — reading model, rendering contracts, accessibility, client constraints, and CLI experience;
- [Changelog](CHANGELOG.md) — recent implementation and verification changes;
- [Governance index](governance/README.md) — ADRs, policy, role, privacy, and threat-model entry points.

## Contributing

Vertex follows a spec-first lifecycle:

1. Define or update a feature specification with requirements, data model, alternatives, risks, assumptions, and acceptance criteria.
2. Obtain review and approval before non-trivial implementation.
3. Write focused failing tests, then implement the minimum sufficient change.
4. Run the relevant tests and coverage policy.
5. Run spec-drift, citation, parity, and publication-content checks.
6. For user-facing rendering, generate and review synthetic HTML for the relevant rendering profiles.
7. Backfill the three canonical specifications when the feature changes architecture or published contracts.
8. Update the changelog and audit the privacy boundary before any release action.

Do not include real program identifiers, communications, generated operational reports, credentials, or private design records. Keep changes scoped to the request, and record material architectural decisions as ADRs.

See [`.github/copilot-instructions.md`](.github/copilot-instructions.md) for the repository's detailed engineering rules.

## Security and privacy

Do not commit private operational data to this public repository. This includes:

- credentials and tokens;
- people or stakeholder details;
- private program names and identifiers;
- work-item details, source paths, query endpoints, or live cluster data;
- communication bodies or meeting content;
- generated publications and review evidence;
- private provider configuration and policy values.

The repository includes a publication scanner and CI privacy checks, but a passing scan is not authorization to publish. Review the exact outgoing content and metadata, the intended audience, and the applicable source permissions.

For security-sensitive findings, follow the repository owner's private disclosure channel rather than posting exploit details in a public issue.

## License

Vertex is licensed under the [GNU Affero General Public License v3.0](LICENSE).
