# ADR-0022: Newsletter Editorial Store and Kernel

**Date:** 2026-12-10
**Status:** Accepted
**Workstream:** AI Wins newsletter
**Author(s):** Vertex engineering
**Approver(s):** Owner (approval recorded in the private feature record)

## Context

Status editions publish ADO-bound assessments from the status snapshot and archive
pipeline. A newsletter issue is different: its item is an editorial claim selected
for one issue, approved by its owner, and rendered from configuration. Treating it
as a program fact would make editorial judgments look like governed program
measurements. Treating it as a new `EditionType` or as a `narrative` would couple
its SharePoint layout, attestation lifecycle and separate archive to the Outlook
status pipeline.

The newsletter needs a deterministic Zone A kernel, while every reader-visible
string remains in content or edition configuration. Evidence labels are display
text for a typed source policy. They are not truth levels and do not turn an
editorial claim into a `ProgramFact`.

The owner’s north star is parity with the approved POC page, then repeated
automation, scale and sustainability without material operator overhead. The
same content pipeline must also support systematic collaboration, owner
attestation, publisher approval, corrections and feedback governance. New
mechanisms are allowed only when they preserve that complete workflow.

## Decision

1. Keep newsletter authoring under
   `programs/<program>/magazine/`. Status `editions/`, `narratives/`,
   `overrides/`, snapshots and archives remain disjoint. Newsletter paths are
   derived from validated IDs and must stay below that program magazine root.
2. Model newsletter items as editorial claims with one of three typed kinds:
   `story`, `practice` or `update`. New kinds require a code change, a new typed
   model and tests. Reader-visible wording comes from `edition.yaml`, item YAML
   and `plan.yaml`.
3. Put all kernel mechanics in `src/core/magazine/`. The modules contain no
   program IDs, people, sites, palette values or configurable label text. Zone A
   imports neither `src.ai` nor `src.m365`; the command layer passes resolved
   provider results into the kernel.
4. Register the five layout primitives in one typed registry:
   `featured_single`, `grid_2`, `steps`, `rows` and `about`. Edition loading
   validates section kind, required-field and primitive compatibility.
5. Walk reader-visible spans once and tag each origin as `authored`, `fact`,
   `reference` or `generated`. Accuracy rules consume the origin they govern.
   Fact displays are not authored prose, but facts still require a typed source
   and locator.
6. Evidence label configuration maps the invariant meanings `measured`,
   `reported` and `estimated` to display text. A label change changes wording
   only. It cannot weaken source requirements: `measured` needs ADO or Kusto
   evidence and an operator-only fact is `reported`.
7. Packet digests cover the resolved item model: reader-visible strings, resolved
   names, links, labels, placement, owner entity ID, fact sources and locators.
   Section-local reordering is not part of the digest. A source edit, a move to
   another section or use in another issue invalidates the packet.
8. All value objects are frozen, slotted dataclasses. Persisted records carry
   `schema_version`; readers reject unknown major versions.
9. The private AC-16 baseline is an input fixture, not a second rendering path.
   Its approved differences are compared on the same normalized projection
   produced by the newsletter renderer. Normal issues run gates; the private
   reference fixture uses an explicit comparison-only entry point so it cannot
   authorize a send.
10. Content governance remains on the same item, plan, attestation and
    configuration records. Feedback is hand classified: configuration changes
    edit `edition.yaml`, design changes require a renderer version and
    re-baseline, and corrections create a new release. No separate feedback
    database or approval engine is introduced.

### Convergence matrix

| Proposed capability | Existing substrate | Decision | Migration and retirement evidence |
|---|---|---|---|
| Editorial items and plans | `editions/` plus narrative YAML | **Build with ADR** in `programs/<program>/magazine/`; status models cannot represent per-item attestation and editorial placement | No migration in v1. Contract tests prove disjoint paths and unchanged status output. |
| Person resolution | People registry bridge and resolved entity IDs | Reuse; tombstoned or unresolved references fail | Store entity IDs, never copied display names. Registry rename invalidates current packets through digest. |
| Evidence references | `ledger/source_refs.py` | Reuse typed references; reject missing newsletter-required ADO revisions | Reuse serializers; newsletter gate adds its stricter revision rule. |
| Editorial policy | Program `EditorialRules` and ban-list validator | Reuse QG-4 read-only | `MG-*` is additive. No program ban-list edits. |
| Rendering | Email Jinja archetypes | **Build with ADR** because SharePoint canvas and projection semantics differ | No status-template migration; AC-2 proves status isolation. |
| Newsletter archive | Status snapshot and archive stores | Build a thin single-writer service over shared locking and atomic mechanics, not status snapshot semantics | ADR-0023 fixes release identity and write ownership. |
| External draft write | Durable outbox and provider clients | Draft/manual operator bundle; Vertex does not execute it | ADR-0024 fixes approval and reconciliation. |

## Consequences

The kernel is offline-testable and a second program can configure different
sections, primitives, labels, groups and palettes without code changes. Editorial
claims are explicit about evidence without becoming program facts.

The tradeoff is a second model and rendering pipeline. That separation is
intentional because changing the status pipeline would add regression risk
without simplifying the newsletter. Configuration cannot disable `MG-*`,
SharePoint constraints or source-label meaning.

## References

- Approved AI Wins newsletter feature spec v7, sections 4, 4a, 6 and 10
  (private implementation record)
- `specs/vertex-tech-spec.md` sections 1.1 and 1.3
- `src/core/people_namespace_bridge.py`
- `src/core/ledger/source_refs.py`

## Interfaces

All arguments and returns below are public contracts. Lane ownership applies to
the named symbol, not only the file.

| Owner | Module and contract |
|---|---|
| N1 | `models.py`: `EvidenceLabel(str, Enum)`, `TextOrigin(str, Enum)`, `RenderMode(str, Enum)` and frozen/slotted `AudienceConfig`, `SectionConfig`, `GroupConfig`, `EditionConfig`, `ItemFact`, `StoryItem`, `PracticeItem`, `UpdateItem`, `IssuePlan`, `ResolvedItem`, `ResolvedIssue`, `TextSpan`, `PageIdentity`, `PagePin`, `RenderManifest`, `RenderArtifacts`, `GateResult(gate_id, passed, diagnostics)`. `RenderMode` has `issue` and `reference_comparison`; comparison mode is not accepted by confirm. |
| N1 | `store.py`: `load_edition(program_root: Path, edition_id: str) -> EditionConfig`; `load_item(program_root: Path, item_id: str) -> MagazineItem`; `load_plan(program_root: Path, edition_id: str, issue: int) -> IssuePlan`; `resolve_issue(program_root: Path, edition: EditionConfig, plan: IssuePlan) -> ResolvedIssue`; `write_item(program_root: Path, item: MagazineItem) -> Path`. Every path is validated and contained before I/O. |
| N1 | `traversal.py`: `iter_text_spans(edition: EditionConfig, plan: IssuePlan, items: tuple[ResolvedItem, ...]) -> Iterator[TextSpan]`; each span has `origin`, `path` and `text`. Placeholder resolution occurs before `reference` spans are emitted. |
| N1 | `digest.py`: `packet_digest(resolved: ResolvedItem, placement: Placement) -> str`; `input_digest(issue: ResolvedIssue) -> str`; `render_digest(manifest: RenderManifest) -> str`. Digests use canonical JSON with UTF-8 bytes and lowercase SHA-256. |
| N2 | `packets.py`: frozen/slotted `Packet(packet_id, program_id, edition_id, issue, item_id, item_revision, owner_entity_id, digest, resolved_item, created_at)` and `Attestation(packet_id, item_id, digest, attester_entity_id, verdict, recorded)`; `latest_packet(..., item_id: str) -> Packet \| None`; `append_packet(path: Path, packet: Packet) -> bool`; `append_attestation(path: Path, attestation: Attestation) -> bool`; `current_attestation(..., packet: Packet) -> Attestation \| None`. Exact duplicate event keys are no-ops. |
| N2 | `gates.py`: `GateContext`, `evaluate_mg1` through `evaluate_mg6`, and `evaluate_all(context: GateContext) -> tuple[GateResult, ...]`; identifiers are fixed `MG-1` through `MG-6`. `GateResult` is defined by N1. |
| N3 | `primitives.py`: `render_featured_single`, `render_grid_2`, `render_steps`, `render_rows`, `render_about`, each accepting `ResolvedIssue` plus the section and placement and returning a typed block. `validate_primitive_compatibility(section: SectionConfig) -> None` fails on incompatible kind or required field. |
| N3 | `renderer.py`: `render_issue(issue: ResolvedIssue, gate_results: tuple[GateResult, ...], renderer_version: str) -> RenderArtifacts`; `render_reference_fixture(issue: ResolvedIssue, renderer_version: str) -> RenderArtifacts`; `render_payload(artifacts: RenderArtifacts) -> bytes`. Reference rendering marks `RenderMode.reference_comparison` and cannot produce an archive release. Equal inputs and renderer version produce byte-identical `canvas.json` and `payload.json`. |
| N4 | `normalize.py`: frozen/slotted `Projection` and `ComparisonResult`; `normalize_canvas_json(payload: Mapping[str, object], site: str) -> Projection`; `normalize_canvas_html(html: str, site: str) -> Projection`; both return the same projection shape. |
| N4 | `receipts.py`: frozen/slotted `PageObservation`, `Receipt`, `MetricObservation`; receipt and state contracts continue in ADR-0024. |
| N5 | `archive.py`: release, replay and withdrawal contracts in ADR-0023. |
| N6 | `src/commands/magazine.py`: Typer group and read-only doctor/metrics presentation only; no module may bypass the interfaces above. |
