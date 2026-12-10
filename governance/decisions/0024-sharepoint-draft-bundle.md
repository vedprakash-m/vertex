# ADR-0024: SharePoint Drafts Through an Operator-Run Bundle

**Date:** 2026-12-10
**Status:** Accepted
**Workstream:** AI Wins newsletter
**Author(s):** Vertex engineering
**Approver(s):** Owner (approval recorded in the private feature record)

## Context

Delegated Graph API writes are not an available production path in Vertex. The
newsletter still needs a repeatable draft save with a target precondition,
an exact payload and a readback receipt. Returning HTTP 200 from a save call is
insufficient because a request can succeed without changing the intended page.

RVX-FR-10 also requires external effects to bind target identity, revision,
approved payload and reconciliation. For this feature the effect is manual:
Vertex issues a JavaScript bundle, and the signed-in operator runs it in a tab.

## Decision

1. `read.js` is static per edition and read-only. It records page identity,
   version, checkout, publication evidence, page payload and analytics into a
   downloaded observation. It never edits the page.
2. `save.js` is generated only by a successful `render` with:
   - a current pin matching the page site, list, item ID and file name;
   - no hard gate failures; and
   - a current typed draft-visibility approval bound to the pin and render
     digest.
3. The typed affirmative is the exact sentence:
   `A draft on this page is visible only to its editors.`
   The command records that string, pin identity, payload render digest,
   timestamp and `OperatorAssertionRef` in an append-only approval record.
   `yes`, an unbound default and a previously recorded answer for another pin or
   render do not authorize issuance.
4. The recorded answer authorizes only one exact save bundle for one exact pin,
   expected page version and render digest. It does not prove the real page
   audience, authenticate the operator beyond captured identity metadata, or
   authorize publish or send. Page access is checked separately before publish
   and send.
5. The bundle first checks tab origin, page identity, expected version and
   checkout state. It makes POST requests only to SharePoint's
   `contextinfo`, `checkoutpage` and `savepageasdraft` endpoints. After checkout,
   it rechecks identity, checkout owner and version before saving the complete
   payload. A mismatch stops without a write.
6. The bundle reads the page back and downloads the observation with the render
   digest. It does not retry a save after an ambiguous outcome. The operator runs
   `record --draft`; a mismatched or failed readback requires a new pin.
7. Vertex never executes `save.js`, opens a provider connection for it or claims
   a remote effect from bundle issuance. `record` is the only path that derives a
   verified draft from the readback.
8. A manual save is the same workflow with step 2 performed in SharePoint. It
   still requires the visibility check, exact content and successful readback
   receipt. A failed draft-visibility spike cannot be bypassed for a bundle
   issuance.
9. Normalization compares the semantic projection, not SharePoint-generated
   IDs or raw bytes. It resolves same-site `/...` links and images against the
   edition site before comparison. JSON and server-rendered HTML feed the same
   projection contract.

## Consequences

The workflow is deterministic and auditable without adding a new Graph provider
permission. Operator action, target preconditions and a readback receipt remain
separate facts.

The operator must run the issued bundle and record the download. A stale
downloaded bundle is refused by pin, version and render-digest checks. Loss of
the save response is not a reason to retry automatically; it is reconciled by a
fresh pin and readback.

## References

- Approved AI Wins newsletter feature spec v7, sections 5 and 8 (private
  implementation record)
- `specs/vertex-prd.md` RVX-FR-10
- Graph API pivot ADR (title only)

## Interfaces

`A draft on this page is visible only to its editors.` is the protocol value,
not reader-visible newsletter configuration.

| Owner | Contract |
|---|---|
| N4 | `normalize.py`: `normalize_observation(observation: Mapping[str, object]) -> PageObservation`; `project_expected(artifacts: RenderArtifacts) -> Projection`; `compare_projection(expected: Projection, observed: Projection) -> ComparisonResult`. Unknown page or canvas forms fail explicitly. |
| N4 | `receipts.py`: frozen/slotted `PageObservation(observation_id, observed_at, page, page_version, has_newer_draft, publication, canvas, analytics)`, `Receipt(mode, observation_id, observed_at, page, result, render_digest, archive_digest, audience_id, publish_observation_id, active_minutes, recorded)` and `MetricObservation`; `record_pin(...)`, `record_draft(...)`, `record_publish(...)`, `record_sent(...)` each return `Receipt`. Results are append-only and duplicate `observation_id` values are no-ops. `latest_receipt(receipts, mode) -> Receipt \| None` orders by `observed_at` and event order. |
| N4 | `read.js` template exposes no write function. Its download shape contains `schema_version`, `observation_id`, `observed_at`, `page`, `page_version`, `has_newer_draft`, `publication`, `checkout`, `payload` and `analytics`. |
| N5 | `bundle.py`: frozen/slotted `DraftVisibilityApproval(approval_id, page_pin, expected_version, render_digest, answer, recorded_at, recorded)`; `append_approval(path: Path, approval: DraftVisibilityApproval) -> bool`; `current_approval(..., page_pin, expected_version, render_digest) -> DraftVisibilityApproval \| None`. `answer` must equal the exact protocol sentence above. |
| N5 | `bundle.py`: `issue_save_bundle(artifacts: RenderArtifacts, pin: PagePin, expected_version: str, render_digest: str, approval: DraftVisibilityApproval) -> bytes`. The function raises if approval identity or the exact affirmative does not match. |
| N5 | `save.js` template embeds the pin, expected version, render digest and complete JSON payload. Its only POST operations end in `/contextinfo`, `/checkoutpage` and `/savepageasdraft`; it adds render digest to the downloaded readback. |
| N5 | `src/commands/magazine.py`: `render` emits the bundle only through `issue_save_bundle`; `confirm`, `record --publish` and `record --sent` consume verified observations but never execute bundle code. |
| N6 | `src/commands/magazine.py`: doctor and `record --metrics` report missing pin, stale approval, failed verification or provider-state uncertainty. They never manufacture a successful approval or receipt. |
| Cross-lane | All functions above consume the same `ResolvedIssue`, `RenderArtifacts`, `Projection` and release identity used for private parity comparison. A production save cannot accept `RenderMode.reference_comparison`. |
