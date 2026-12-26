from datetime import datetime, timezone

import pytest

from src.core.models import Confidence
from src.core.models_v2 import ReviewPolicy, Signal, SignalReviewDecision
from src.core.signal_review import compute_auto_approval_policies, signal_is_approved_for_evidence, signal_needs_review

NOW = datetime(2026, 12, 25, tzinfo=timezone.utc)


def _signal(name, unverified=False, policy=None):
    return Signal(id=name, timestamp=NOW, source="workiq/email", program_id="acme", workstream_id="acme",
                  entity_refs=(), text=name, raw_ref=None, confidence=Confidence.MEDIUM, review_policy=policy,
                  metadata={"label_unverified": True} if unverified else {})


@pytest.mark.parametrize("reviewer,usable", [("auto_enforcement", False), ("system", False), ("casey", True)])
def test_unreadable_label_counts_as_approved_only_by_a_person(reviewer, usable):
    states = {name: SignalReviewDecision(name, "approved", NOW, reviewer) for name in ("marked", "plain")}
    assert signal_is_approved_for_evidence(_signal("marked", True), states) is usable
    assert signal_needs_review(_signal("marked", True), states) is not usable
    assert signal_is_approved_for_evidence(_signal("plain"), states)


def test_unreadable_label_ignores_an_approving_policy():
    marked = _signal("marked", True, ReviewPolicy.AUTO_APPROVED)
    assert not signal_is_approved_for_evidence(marked, {})
    assert signal_needs_review(marked, {})


def test_person_dismissal_of_an_unreadable_label_is_final():
    states = {"marked": SignalReviewDecision("marked", "dismissed", NOW, "casey")}
    assert not signal_is_approved_for_evidence(_signal("marked", True), states)
    assert not signal_needs_review(_signal("marked", True), states)


def test_rule_approved_unreadable_label_is_not_a_vote():
    rows = [*(_signal(f"old{index}") for index in range(9)), _signal("marked", True)]
    states = {row.id: SignalReviewDecision(row.id, "approved", NOW, "casey") for row in rows[:9]}
    states["marked"] = SignalReviewDecision("marked", "approved", NOW, "auto_enforcement")
    assert compute_auto_approval_policies([*rows, _signal("plain")], states) == {}


def test_approval_rule_skips_unreadable_labels():
    reviewed = [_signal(f"old{index}") for index in range(10)]
    states = {row.id: SignalReviewDecision(row.id, "approved", NOW, "casey") for row in reviewed}
    changes = compute_auto_approval_policies([*reviewed, _signal("marked", True), _signal("plain")], states)
    assert changes["plain"] == ReviewPolicy.AUTO_APPROVED
    assert "marked" not in changes
