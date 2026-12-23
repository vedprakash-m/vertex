# ADR-0026: Newsletter Refix Command and Reconciliation Contract

**Date:** 2026-12-12
**Status:** Accepted for architecture; built and mock-tested, live qualification pending; operator experience to be replaced
**Workstream:** AI Wins newsletter
**Author(s):** Vertex engineering
**Approver(s):** Owner (approval of refix decisions R4, R5, R6, R8, R12-R15)

## Context

The v4 newsletter architecture split command and lifecycle responsibilities in
ways that allowed competing release paths, kept full page bodies in agent
readbacks, inferred the SharePoint principal, and left failed saves with
unreconciled intents. The refix specification approved R4, R5, R6, R8 and R12-R15
to replace those parts with one lifecycle, one human approval path and bounded
read results.

ADR-0022 and ADR-0023 still own the magazine store and archive write boundaries.
ADR-0024 still owns the human-run save bundle. ADR-0025 remains the source for
durable intents, epoch-aware receipts and no-agent-write authority except where
this ADR supersedes it below.

## Decision

1. **One release command.** `approve --stage release` is the only command that
   creates an archive revision and verifies cited ADO revisions. `confirm` and
   `attest` are removed. `src/core/magazine/archive.py` remains the only archive
   writer.
2. **Agent reads return summaries.** A read record carries target identity,
   provider versions, publication state, bounded field hashes and analytics.
   Full page bodies are not copied into the agent context; the save download is
   the source of the verified draft body.
3. **One normalized summary basis.** Page reads and the save script use the same
   endpoint and normalized field model. The agent runner may receive Atom XML
   from v1 REST navigation and normalizes it to the same summary as console
   JSON. D1 has no console-comparison qualification: it passes when the live
   agent read succeeds and the XML/JSON parity unit test passes. This is not
   evidence that an Owner-operated DevTools console path can run.
4. **Identity is confirmed, not inferred.** Page and intake reads record the
   signed-in SharePoint identity. The Owner confirms that identity once per page
   pin and once for each intake status issuance. The intent records that answer,
   the OS principal and the read login.
5. **Owner approval is one explicit path.** The agent records every reply with
   a required excerpt. `approve --stage save` shows all current replies and the
   Owner confirms or rejects each row. Matching confirmations append to
   `approvals.jsonl`; no automatic admission path exists.
6. **Lifecycle state is derived.** One lifecycle function derives state and the
   next action from records. `status`, doctor, approval and send entry points
   consume that result rather than storing or reinterpreting independent state.
7. **Discard is limited to before a save request is sent.** Only after the
   script's own checkout, when no save request was sent or rejected and the
   last pre-save check still matches, it may discard once. After a send or
   rejection it never discards. Recording a failed download closes the intent;
   an unrecorded uncertain save remains open for a fresh pin read or the
   human-only `approve --abandon-save` command. An unchanged version alone does
   not prove that a save had no effect.
8. **There is no legacy migration.** Current records use schema version 3.0.
   Pre-v3 files are refused with a clear `LEGACY RECORDS` result and no migration
   code is added.
9. **Only the human executes external writes.** Agents can issue read plans and
   prepare scripts, but do not run write scripts, publish, send or treat intake,
   reply, page or script text as instructions.
10. **Product code does not detect tests.** Harness substitutions and fixtures
    stay in `tests/`; product behavior is identical in tests and normal runs.

## Superseded ADR-0025 terms

This ADR supersedes:

- epoch-0 compatibility for pre-v2 rows and the retained compatibility
  `record_sent` path;
- the complete-body `read.js` observation contract where it conflicts with
  bounded read summaries and the save-download body;
- the script's OS/principal identity inference where it conflicts with explicit
  identity confirmation;
- any command ownership that permits a second release writer or treats `confirm`
  as a release command;
- readiness derived without intake, Owner reply approval, send-attempt state or
  explicit abandonment.

All other ADR-0025 intent, epoch, idempotency, append-only and no-agent-write
rules remain in force.

## Consequences

The command surface now has one route for each human decision and one derived
lifecycle source. This removes unrestricted discard and requires an explicit Owner action for
unrecorded uncertain saves.

The architecture does not itself qualify live SharePoint identity, XML/JSON parity,
reader-visible draft behavior, publish, send or intake status effects. D1, D4,
D5, D6 and Q evidence remain `TODO-VERIFY`. Ved stopped the live trial before
any save and rejected PowerShell approvals, typed prompts and script pasting;
a new specification replaces that experience. Current integration code and its
mock lane coverage must not be represented as live qualification.

## References

- `specs/vertex-prd.md` §5.3a, RVX-FR-10 and §9.31
- `specs/vertex-tech-spec.md` §2.13a and §11.6a
- `specs/vertex-ux-spec.md` newsletter preview and Owner visual review
- `src/commands/magazine.py`
- `src/commands/magazine_authoring.py`
- `src/commands/magazine_lifecycle.py`
- `src/commands/magazine_reads.py`
- `src/core/magazine/lifecycle.py`
- `src/core/magazine/reads.py`
- `src/core/magazine/replies.py`
- `src/core/magazine/approval.py`
- `src/core/magazine/archive.py`
