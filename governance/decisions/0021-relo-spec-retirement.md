# ADR-0021: Retire the RELO and Launch Specifications into the Canonical Specs

**Date:** 2026-11-30
**Status:** Accepted — owner decision 2026-11-30 (reverses plan decision P-2)
**Author(s):** Vertex engineering
**Approver(s):** Vertex platform owner / sole operator

## Context

Two untracked working specifications held binding requirements outside the
canonical specs: the RELO remediation specification and the launch-profile
specification. Their design content (invariants, data models, actuation,
source-truth, AI-economy, measurement and acceptance contracts) was absent from
the PRD, Tech Spec and UX Spec, while their status sections had gone stale.
The earlier decision to keep both until RELO-W6.6 left binding requirements only
in ignored files. The private RELO ratification record (ADR-0020) recorded
specification durability as "remains untracked; decisions recorded in the ADR".

## Decision

1. Durable requirements, contracts, invariants, data models, decisions in force
   and acceptance criteria from both specifications now live in the canonical
   specs:
   - PRD §3.1 non-goals NG-7..NG-19; §4.5–§4.6 roles and personas; §9.30
     launch-profile requirements `RVX-FR-01..20`; §14.7 `RELO-QG-01..24`;
     §16.6–§16.8 operating envelopes and remediation NFRs; §17.4 trust
     boundaries; §18 `INV-RELO-1..29`; §19.4 launch acceptance (`RVX-G1..G8`,
     `RVX-T01..T44`); §19.5 remediation acceptance and terminal states.
   - Tech Spec §1.5 planes; §2.12 run-evidence, verdict, actuation and
     governed-learning models; §3.4b, §5.4–§5.7 source truth; §4.7–§4.11 and
     §6.8–§6.15 program truth, knowledge and governed feedback; §9.17.1 unified
     effectively-once actuation; §9.18–§9.21 retention, migration and release;
     §10.8 program-home ownership; §11.7 scheduled runtime; §12.1c structured
     feature runner; §15.4 abuse resistance; §16.6 measurement contracts;
     §17.4 deletion ratchets.
   - UX Spec §12.13 exception inbox; §12.14 operator readiness messaging.
2. Both specifications are archived unchanged as history
   (`.archive/specs/relo-20261130.md`, `.archive/specs/re-vertex-20261130.md`).
   They are no longer authority for behavior; the canonical specs are.
3. The work ledger remains the sole card-status authority. Its `authority_ref`
   values are dated authorization records and keep pointing at the archived
   launch specification as provenance; other path mentions were rewritten to
   the archived paths.
4. Decisions recorded in force (state as of this ADR):

   | ID | Decision | State |
   |---|---|---|
   | RELO-D1 | Specification durability | Superseded by this ADR |
   | RELO-D2 | M365 acquisition through WorkIQ (interim); WorkIQ roles report `DEGRADED`, never `FULL` | Resolved (interim) |
   | RELO-D3 | Model-assisted dual annotation with a different model family; operator adjudicates | Resolved |
   | RELO-D4 | Local retrieval baseline FTS5/BM25 and rapidfuzz; embeddings need separate approval | Resolved |
   | RELO-D5 | ADO remote marker: custom field/tag where permitted, else hidden comment marker | Resolved (ADO only) |
   | RELO-D6a/b/c/f | Source, compute, storage and CI budgets | Open (candidates recorded) |
   | RELO-D6d/e | Unit-economics measurement; exception and decision-latency budgets | Accepted |
   | RELO-D7 | Representativeness of the pilot baseline | Open |
   | RELO-D8 | Truth, privacy, unsupported-claim, actuation and evidence-identity failures are never forceable | Resolved |
   | RELO-D9 | Initial quality reference from published narratives; final references multi-source | Resolved (initial) |
   | RELO-D10 | First AI enablement: one pilot program in shadow, one fully | Resolved |
   | RELO-D11 | Per-operation provider principal mode; scheduled principal never delegated | Resolved |
   | RELO-D12 | Mandatory vision-source set (IcM excluded) | Resolved |
   | RELO-D13 | Scale profile: two active programs, one executing run | Accepted |
   | RELO-D14 | Initial unit-economics ceilings (values in the private budget registry) | Resolved |
   | RELO-D15 | Terminal target `RELO_PROFILE_COMPLETE`, fallback `ADVISORY_OPERATIONAL` | Resolved |
   | RELO-D16 | Product-vision gate owner | Open |
   | RELO-D17 | Off-host observer is existing enterprise monitoring; ADR-0019 amended before scheduled operation | Resolved |
   | RELO-D18 | IcM is optional | Resolved |
   | RELO-D19 | Retain only typed, governed feedback | Resolved |
   | RVX-D13 | Publication: contain; no history rewrite | Resolved |

   `RELO-D13` (scale profile) and `RVX-D13` (publication) are distinct decisions.
   No open decision permits silently weakening a target; undecided capability
   stays observe-only, shadow or unavailable.

## Consequences

- Binding requirements no longer live only in ignored files.
- Backfilled contracts that are not yet implemented are tagged with their open
  ledger card; they are requirements, not implementation claims.
- Conflicts found during backfill between the archived specifications, the
  canonical specs and code were not resolved by this ADR; they are tracked for
  owner rulings in the active plan.
- `scripts/verify_relo.py` resolves an archived `--spec` path to the repository
  root; spec-derived RELO checks run against the archived RELO specification.

## References

- ADR-0019 (gather refresh), ADR-0020 (private RELO ratification record)
- TRACKED specs: PRD §9.30, §14.7, §16.6–§16.8, §17.4, §18, §19.4–§19.5;
  Tech §2.12, §9.17.1, §12.1c, §16.6; UX §12.13–§12.14
