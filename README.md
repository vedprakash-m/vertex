# Vertex

**Program status that writes itself from evidence, and proves every line.**

[![CI](https://github.com/vedprakash-m/vertex/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vedprakash-m/vertex/actions/workflows/ci.yml)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)

Vertex is a governed program-intelligence platform for **Technical Program Managers and
Engineering Managers**. It gathers evidence from the systems your program already lives in
(work tracking, telemetry, documents, email, meetings), works out what changed, and drafts
an Outlook-ready status newsletter that you edit, approve and send.

- **Every fact is traceable.** Each published statement links back to the work item, query or
  message it came from.
- **You stay the editor.** Vertex drafts and flags; nothing is published until you review it
  and run `vertex confirm`.
- **Bad status can't slip out.** Quality gates block publication when risk levels are missing,
  sources are stale or evidence is incomplete.

Vertex is not a dashboard and not an autonomous agent. It is the evidence and judgment layer
between your program's raw signals and the update your leadership reads.

## Where Vertex fits

| You already have | It answers | What's missing |
|---|---|---|
| A work tracker (Azure DevOps) | *What is the state of each item?* | What changed, what is stale, and what it means for the program |
| Dashboards and telemetry (Kusto) | *What do the numbers say?* | Which numbers matter this week, tied to the workstream they affect |
| Email, chat and meetings | *What did people say?* | Decisions and commitments captured as evidence, not lost in threads |
| A hand-assembled status email | *What do I tell leadership?* | Hours of copy-paste, unverifiable claims, silent staleness |
| **Vertex** | ***What changed, why it matters, and can every line be traced?*** | |

## What an issue looks like

Each issue is one Outlook-ready page, built in three layers so each reader goes only as deep as
they need:

| Layer | What the reader sees |
|---|---|
| **Glance** | Overall health, the number of items at each risk level, and what leadership must decide |
| **Scan** | A risk scorecard per workstream, what changed since the last issue, and the top items |
| **Deep dive** | One section per workstream, with the story, owners, dates and links to the evidence |

If a risk level is missing or a source could not be fully read, the page says so. A draft that has
not passed its quality gates carries a clear **BLOCKED DRAFT** banner.

## Quick start

You need **Python 3.11.5+** and **Git**.

```bash
git clone https://github.com/vedprakash-m/vertex.git
cd vertex
python -m venv .venv && source .venv/bin/activate   # Windows: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev,ai,ai-local,m365,kusto,render]"

vertex setup --demo   # preview what setup creates for a fictional program; writes nothing
vertex setup          # conversational setup for your own program
vertex doctor --edition <edition>   # check configuration, sources and readiness
```

Then run a weekly cycle:

```bash
vertex gather  --program <program>              # pull signals from configured sources
vertex report  --edition <edition> --dry-run    # draft the issue; no archive writes, nothing sent
# edit narratives/issue_NNN/*.md and overrides/issue_NNN.yaml
vertex confirm-ready --edition <edition>        # read blockers; use confirm-preview to write the preview
vertex confirm --edition <edition> --version <approved-hash> --choice <recorded-chat-choice> # archive after approval
```

Not sure what to do next? `vertex next --edition <edition>` ranks up to three next steps, and
`vertex ask "<request>"` turns a plain-language request into the right command.

Program data stays on your machine. Program homes (`programs/<id>/`), fact databases and
generated publications are gitignored; only the synthetic `programs/_templates/` example is
tracked.

## How it works

```mermaid
flowchart LR
    S[ADO · Kusto · M365 · documents] --> G[gather and enrich]
    G --> E[Evidence journal and fact store]
    E --> D[Deltas, freshness and judgments]
    D --> R[Draft issue]
    R --> Y[You edit and review]
    Y --> Q{Quality gates}
    Q -- blocked --> Y
    Q -- pass --> C[confirm: archived snapshot]
    C --> P[Outlook email · Teams · decks]
```

- **Deterministic core, optional AI.** Models, engines, stores, renderers and quality gates are
  plain, testable code. AI drafting and Microsoft 365 integration are opt-in layers that the core
  never imports, enforced by a contract test.
- **Evidence before prose.** Gathered signals become reviewable evidence first. Narrative, AI or
  human, is grounded in approved evidence and carries its attribution into the rendered issue.
- **One way to publish.** Exactly one code path writes a confirmed snapshot, and only
  `vertex confirm` calls it. Dry runs produce real artifacts with no archive writes and no sends.
- **Fail closed.** A missing risk level (`❓ Needs Input`) is a hard block that `--force` cannot
  override. An editorial ban-list runs on all rendered content.
- **Honest about freshness.** Stale work items, unreachable sources and missing instrumentation
  are surfaced in the issue, not hidden behind a green status.

## What you get

- **Multi-source gathering** from Azure DevOps saved queries and work items, Kusto metrics,
  SharePoint documents, and email and meeting content through Microsoft 365, each degrading
  gracefully when unavailable.
- **A shared program model** of workstreams, risks, dependencies, milestones, decisions, actions
  and claims, built on append-only journals and an event-sourced fact store.
- **Change intelligence:** deltas since the last issue, freshness and vitality scoring per owner,
  scorecards, trajectories and dependency analysis.
- **Newsletters that survive Outlook:** table-based, inline-styled HTML (680px outer, 640px
  content), plus Markdown, EML drafts, Teams output and leadership deck companions.
- **Governed editing:** per-section narratives, structured overrides for risk levels and
  top-three priorities, section reviews, proposals, and a confirm step with archived snapshots.
- **Optional AI assistance** for drafting, synthesis and extraction, behind grounding,
  injection-safety, validation and release-audit checks.
- **Operator tooling:** `doctor` diagnostics, readiness and freshness checks, hygiene nudge drafts
  (generated, never auto-sent), backups and migration scripts.

## Commands

| Command | What it does |
|---|---|
| `vertex setup` | Conversational setup for a new program; `--demo` previews it without writing files |
| `vertex doctor` | Validates configuration, sources, storage and readiness |
| `vertex gather` | Collects signals from the program's configured sources into its journal |
| `vertex enrich` | Extracts structured evidence from email and meeting transcripts for review |
| `vertex triage` | Shows what changed and builds a readiness checklist for the next issue |
| `vertex brief` | A prioritized local action view: catch-up, contradictions, claims and asks |
| `vertex report` | Renders the issue; `--dry-run` writes artifacts but no archive and sends nothing |
| `vertex publish-gate` | Evaluates the quality gates for a draft before you confirm |
| `vertex confirm` | Runs the gates and archives the confirmed snapshot through the single write path |
| `vertex freshness` | Lists stale work items, grouped by workstream and owner |
| `vertex health explain` | Shows how a program's risk rating was reached; never changes it |
| `vertex sources explain` | Shows what the last run read from each source, and what it could not |
| `vertex context refresh` | Tracks and publishes reviewed answers to questions left in a private folder; off by default |
| `vertex vitality` | Scores work-tracker hygiene per owner: freshness, richness and leakage |
| `vertex nudge` | Drafts hygiene reminder emails for owners; drafts are never sent automatically |
| `vertex next` · `vertex ask` | Suggests the next step, or routes a plain-language request to a command |

`vertex --help` and `vertex <command> --help` are the live contract. CI keeps a generated
[CLI reference](tests/contracts/cli_reference_snapshot.md) in sync with the code.

## Architecture

Vertex is a three-zone hybrid. The boundary between zones is enforced by an AST-based contract
test, so the deterministic core can be reasoned about and tested on its own.

| Zone | Path | Responsibility |
|---|---|---|
| **A · Deterministic core** | `src/core/` | Models, engines, stores, renderers, validators and quality gates |
| **B · AI** | `src/ai/` | Opt-in drafting, synthesis, extraction and safety processing |
| **C · Microsoft 365 and external** | `src/m365/` | Email, Teams, SharePoint and other external adapters |
| Orchestration | `src/commands/`, `cli.py` | Typer CLI workflows that compose the zones |

The full design is in the [Technical Specification](specs/vertex-tech-spec.md).

## Quality bar

Every change to `main` passes the same gates in CI:

- **More than 30,000 tests**, run across ten Linux shards with line and branch coverage, plus
  Windows smoke tests and a fresh-clone install from wheels.
- **Coverage policy** for the whole source tree and for changed code, defined in
  [`governance/test-policy.json`](governance/test-policy.json).
- **Privacy and disclosure scanning** of content and commit metadata, so private program data
  and identities cannot reach the public repository.
- **Spec drift and citation checks** that keep the three canonical specifications in step with
  the code.
- **Type checking, frozen-install verification and `pip-audit --strict`** for dependencies.

## Status and roadmap

**Today:** the full weekly loop (gather, analyze, draft, edit, gate, confirm, render) is
implemented and tested end to end on synthetic programs, and is being qualified on real
programs.

**Next:**

- **Operational qualification:** live source acquisition, confirmed issues and trusted
  baselines on real programs, with recorded evidence rather than test results alone.
- **Broader evidence:** richer Microsoft 365, telemetry and incident sources, with completeness
  that is measured and shown rather than assumed.
- **Earned automation:** AI drafting and governed actions (such as creating tracker tasks) that
  expand only as measured quality and owner approval allow.
- **Many programs, one operator:** fleet views and cross-program reasoning for leaders who run
  several programs at once.

Product direction and acceptance criteria are in the [PRD](specs/vertex-prd.md).

## Documentation

| Document | Covers |
|---|---|
| [Product Requirements](specs/vertex-prd.md) | Vision, users, requirements, phases and acceptance criteria |
| [Technical Specification](specs/vertex-tech-spec.md) | Architecture, data model, CLI and configuration contracts |
| [UX Specification](specs/vertex-ux-spec.md) | Reading model, layout tokens, rendering and Outlook constraints |
| [Governance](governance/README.md) | Architecture decision records, policies and test policy |
| [Changelog](CHANGELOG.md) | What changed, and when |

## Development

```bash
pip install -e ".[dev,ai,ai-local,m365,kusto,render]"
python -m pytest tests/ -q -n 4 -m "not perf and not integration and not operator"
python scripts/check_spec_drift.py
python scripts/verify_spec_citations.py
```

Vertex is spec-first: a feature starts as a written specification with requirements,
alternatives, risks and acceptance criteria, is approved, then built test-first. Significant
design choices are recorded as [architecture decision records](governance/decisions/). See
[`.github/copilot-instructions.md`](.github/copilot-instructions.md) for the full engineering
rules.

## Privacy

This repository is public and contains no real program data. Keep program homes, fact
databases, credentials, communications and generated publications in the gitignored locations
Vertex provides. A passing privacy scan reduces risk; it is not permission to publish.

## License

[AGPL v3](LICENSE). If you distribute a modified version, including as a hosted service, you
must release your modifications under AGPL v3.
