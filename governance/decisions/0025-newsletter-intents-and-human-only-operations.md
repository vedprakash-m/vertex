# ADR-0025: Newsletter Intents and Human-Only Operations

**Date:** 2026-12-12
**Status:** Accepted
**Workstream:** AI Wins newsletter
**Author(s):** Vertex engineering
**Approver(s):** Owner (approval recorded in the private feature record)

## Context

Newsletter save operations cross from deterministic Zone A into SharePoint.
Vertex does not execute the issued JavaScript. In the first delivery, Ved creates
the page in the SharePoint UI and runs the issued `save.js`; Vertex and the
agent use `read.js` only for readbacks.

An approved render is not enough to make a later browser effect safe. The effect
must bind the approved payload to one page, one principal, one expected version,
the pinned layout, and a short expiry. A response status alone does not prove
that SharePoint changed the intended draft, and a delayed readback must not
revive an older pin.

ADR-0022 keeps newsletter records in Zone A. ADR-0023 owns archive release
identity. ADR-0024 owns the operator-run bundle and its draft-visibility
approval. This ADR extends their contracts with durable intents, epoch-aware
observations, and readiness derived from the journal. It does not authorize any
agent-run SharePoint write.

## Decision

1. The issue `receipts.jsonl` is one append-only journal with two record types:
   `intent` and `observation`. Every new row carries `schema_version: "2.0"`
   and `record_type`. A row is never updated or deleted in place.
2. A pre-existing row without `record_type` is a legacy observation at
   `pin_epoch: 0`. It remains readable as history. An existing issue must
   acquire a new `pin` observation before another save intent is issued.
3. A matching `pin` starts a new epoch by incrementing the last observed pin
   epoch. Every subsequently observed row is assigned to that epoch. A delayed
   observation is retained as history but is not authoritative when its epoch
   is older than the latest pin epoch.
4. Only matching `pin` and `draft` observations set the expected page version.
   `check` and `publish` observations establish readiness only. A `fail` or
   `no_change` clears the relevant readiness state but never rewrites the
   expected version. A publish match does not authorize a later save; the next
   save requires a new pin and therefore a new epoch.
5. One `save` intent binds the exact operation and target. Before the first
   state-changing request, the issued script verifies the principal, target
   site, list GUID, item ID, file name, tab page context, expected version, raw
   layout fingerprint, payload fingerprint, intent identifier, and expiry. A
   mismatch stops with zero state-changing requests.
6. `contextinfo` is read-only for this protocol. Checkout and save are
   state-changing. The script performs at most one checkout and one save, never
   retries an ambiguous save, and emits an independent readback for reconciliation.
7. An observation closes an intent only when its `intent_id`, operation,
   principal, target identity, payload fingerprint, expected version, and pin
   epoch match the open intent. The close is represented by an appended
   `observation` row. Reusing an observation ID with different content is an
   error; an exact retry is a no-op.
8. `readiness` is a pure derivation over journal rows and the active release
   binding. It never treats script issuance, a stale success, or an open intent
   as a completed SharePoint effect.
9. Only the human-facing `approve --stage save` path may create a save intent
   and issue `save.js`. `save.js` is never run by Vertex or an agent. Publish,
   promote, delete, permissions, list creation, mail and Teams operations
   remain outside this protocol.

## Receipt schema v2

All timestamps are UTC ISO-8601 strings. GUID comparisons are lowercase and
without braces. SHA-256 fingerprints are lowercase 64-character hex strings.

### Intent row

| Field | Type | Rule |
|---|---|---|
| `record_type` | `"intent"` | Required discriminator. |
| `schema_version` | `"2.0"` | Required. |
| `intent_id` | string | Non-empty, globally unique for the issue journal. |
| `operation` | `"save"` | The only operation in this delivery. |
| `principal` | string | Captured human operator principal expected by the script. |
| `created_at` | datetime | Intent issue time in UTC. |
| `expires_at` | datetime | No more than 24 hours after `created_at`. |
| `page` | page object | `site`, `list_id`, `item_id`, `file_name`. |
| `pin_epoch` | integer | Positive epoch that authorizes this intent. |
| `expected_version` | string | Current version at the pin or last matching draft. |
| `layout_fingerprint` | sha256 | Fingerprint of the raw pinned layout string. |
| `payload_fingerprint` | sha256 | Fingerprint of the exact SharePoint request body. |
| `render_digest` | sha256 | Renderer digest for the approved payload. |
| `recorded` | operator assertion | Human approval identity captured by the command. |

The page's raw `LayoutWebpartsContent` remains in the pinned snapshot and is
embedded in the issued script. Only its fingerprint is persisted in the intent
row.

### Observation row

| Field | Type | Rule |
|---|---|---|
| `record_type` | `"observation"` | Required discriminator. |
| `schema_version` | `"2.0"` | Required. |
| `mode` | observation mode | `pin`, `draft`, `check`, `publish`, `send`, or `metrics`. |
| `outcome` | outcome | Valid outcome for the selected mode. |
| `observation_id` | string | Stable identity of the imported readback. |
| `intent_id` | string or null | Required when the observation closes a save intent. |
| `observed_at` | datetime | Provider readback time. |
| `pin_epoch` | integer | Assigned epoch, including legacy epoch 0. |
| `page` | page object | The independently observed target identity. |
| `page_version` | string or null | Independently observed page version. |
| `payload_fingerprint` | sha256 or null | Required for a save draft readback. |
| `layout_fingerprint` | sha256 or null | Required for a save draft readback. |
| `render_digest` | sha256 or null | Digest carried by `save.js` draft output. |
| `archive_digest` | sha256 or null | Release binding for publish and send. |
| `audience_id` | string or null | Audience binding for send. |
| `publish_observation_id` | string or null | Release publish observation for send. |
| `active_minutes` | integer or null | Non-negative operator time for send. |
| `recorded` | operator assertion | Identity that imported the readback. |

The compatibility reader exposes the legacy `result` field as the observation
outcome. New v2 rows use `outcome`; writers must not emit both.

## Protocol outcomes

```python
class ReceiptRecordType(str, Enum):
    INTENT = "intent"
    OBSERVATION = "observation"


class IntentOperation(str, Enum):
    SAVE = "save"


class ObservationMode(str, Enum):
    PIN = "pin"
    DRAFT = "draft"
    CHECK = "check"
    PUBLISH = "publish"
    SEND = "send"
    METRICS = "metrics"


class ObservationOutcome(str, Enum):
    MATCH = "match"
    FAIL = "fail"
    NO_CHANGE = "no_change"
    SENT = "sent"
    FAILED = "failed"
    UNKNOWN = "unknown"
```

`PIN`, `DRAFT`, `CHECK`, and `PUBLISH` use `MATCH` or `FAIL`. A draft whose
content and digest match but whose version did not advance is `NO_CHANGE`.
`SEND` uses `SENT`, `FAILED`, or `UNKNOWN`. `METRICS` uses `MATCH` or `FAIL`;
provider count and completeness details live in `metrics.jsonl`.

## Public Python interfaces

Lane owners may import these contracts. Implementations may add private
helpers, but callers do not depend on fields or functions outside this table.

| Owner | Contract |
|---|---|
| NA | Frozen/slotted `SaveIntent(schema_version, record_type, intent_id, operation, principal, created_at, expires_at, page, pin_epoch, expected_version, layout_fingerprint, payload_fingerprint, render_digest, recorded)`. |
| NA | `record_intent(path: Path, intent: SaveIntent) -> SaveIntent` appends under the caller's workspace lease. Exact duplicate intent IDs with equal rows are no-ops; an equal ID with different content fails. |
| NA | `close_intent(path: Path, *, intent_id: str, observation_id: str, outcome: ObservationOutcome, observed_at: datetime, page: PageIdentity, page_version: str, payload_fingerprint: str \| None, layout_fingerprint: str \| None, render_digest: str \| None, recorded: OperatorAssertionRef) -> Receipt` appends a matching draft observation, requires an open intent and rejects mismatched bindings. |
| NA | `latest_observation(receipts: Iterable[Receipt], mode: ObservationMode, *, pin_epoch: int \| None = None) -> Receipt \| None` orders by `observed_at` then append order and ignores older epochs when an epoch is selected. |
| NA | `issue_save_script(artifacts: RenderArtifacts, pin: PagePin, expected_version: str, render_digest: str, intent: SaveIntent, approval: DraftVisibilityApproval) -> bytes` verifies all bindings, requires issue render mode and the exact draft-visibility answer, and embeds the complete request body plus pre-write guard values. |
| NA | Frozen/slotted `Readiness(open_intents, pin_epoch, expected_version, latest_pin, latest_draft, latest_check, latest_publish, ready_for_save, ready_to_publish, ready_to_send, blocked_by)`. |
| NA | `readiness(receipts: Iterable[Receipt], *, now: datetime, release: ReleaseBinding \| None = None) -> Readiness` derives state only; it reports stale and expired intents as blockers. |
| NA | `record_pin`, `record_draft`, `record_publish`, and `record_metrics` remain compatibility entry points and emit v2 observations. `record_sent` is retained until ND and NE complete the interactive `send` transition. |
| NE/ND | Command modules pass human approvals and `ReleaseBinding` values into the NA interfaces. They do not write receipt rows directly. |
| NC | `status` and doctor consume `readiness`, `load_receipts`, and `latest_observation`; they do not reinterpret epochs or open-intent state. |

`record_intent`, `close_intent`, and issue recording are serialized by the
program workspace lease held by the command layer. The core functions do not
acquire or release that lease.

## Script contract

`read.js` is static, contains no state-changing method, and emits the complete
observation used by `record --pin`, `record --draft`, `record --check`,
`record --publish`, and `record --metrics`.

`save.js`:

1. compares the tab origin, the page context's web URL, list ID, item ID and
   file name with the embedded pin;
2. reads `CheckoutUser/Id,CheckoutUser/Title` with
   `$expand=CheckoutUser` and checks identity by principal ID;
3. compares the expected version and the raw pinned layout;
4. checks the intent's principal, payload fingerprint and 24-hour expiry before
   checkout;
5. checks the same target, checkout principal and version after checkout;
6. posts the exact SharePoint fields `Title`, `TopicHeader`, `BannerImageUrl`,
   `CanvasContent1`, `LayoutWebpartsContent`, and `Description` when the D3
   policy includes it;
7. reads back the page independently and reports `no_change` when the version
   did not advance;
8. emits one observation without retrying a save.

The analytics endpoints are the drive-item routes
`{site}/_api/v2.1/sites/root/lists/{list}/items/{id}/driveItem/analytics/allTime`
and `getActivitiesByInterval`. Provider errors remain explicit unknown values.
Analytics observations do not compare page content and still count when the
page has a newer draft, provided the verified release and page identity match.

## Consequences

The journal captures authorization and reconciliation without a separate
manifest file or a new provider credential. Epoch-aware state prevents a late
readback from reviving an old pin, and an exact retry remains idempotent.

This contract deliberately keeps the browser script as a human-run artifact.
It does not prove which bytes actually ran, who controlled the browser beyond
the captured principal, or whether a draft is visible to readers. Independent
readback, release approval, page-access checks and publish checks remain
separate decisions.

## References

- ADR-0022: Newsletter Editorial Store and Kernel
- ADR-0023: Newsletter Archive and Withdrawal
- ADR-0024: SharePoint Drafts Through an Operator-Run Bundle
- Approved `fix-ai-news-newsletter.md` v4 with Owner v5 amendments
- `specs/vertex-prd.md` RVX-FR-10

