"""RELO-W3.1 — WorkIQ acquisition behind the REV ports (Tech Spec §8.3.4)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
from typing import Any

import pytest

from src.core.rev.entity_types import EntityType
from src.core.rev.ports import CandidateEnumerator, ContentHydrator, EnumeratedCandidate
from src.core.rev.privacy import LocalCheckResult
from src.core.rev.query_planner import RetrievalIntent
from src.core.rev.result import Forbidden, Incomplete, Success, Unsupported
from src.m365.rev.hydrator import RUNG_METADATA_ONLY
from src.m365.workiq_retriever import WorkIQRunBudget
from src.m365.rev.workiq_enumerator import (
    WorkIQContext,
    WorkIQEnumerator,
    WorkIQHydrator,
    WorkIQPage,
    WorkIQQueryPage,
    WorkIQQueryPage,
)

CTX = WorkIQContext(tenant_id="tenant-1", principal_mailbox="pm@contoso.com")


def _intent(
    limit: int = 25,
    entity_type: EntityType = EntityType.MESSAGE,
    *,
    from_date: date | None = None,
    to_date: date | None = None,
) -> RetrievalIntent:
    return RetrievalIntent(
        entity_type=entity_type,
        subject_terms=("Atlas",),
        limit=limit,
        from_date=from_date,
        to_date=to_date,
    )


def _enumerator(records: list[dict[str, Any]], calls: list[RetrievalIntent] | None = None) -> WorkIQEnumerator:
    def query(intent: RetrievalIntent) -> list[dict[str, Any]]:
        if calls is not None:
            calls.append(intent)
        return records

    return WorkIQEnumerator(query, CTX)


def _ids(result: Any) -> list[str]:
    return [c.locator.resource_id for c in result.value]


def test_adapters_satisfy_rev_port_protocols() -> None:
    enumerator: CandidateEnumerator = _enumerator([])
    hydrator: ContentHydrator = WorkIQHydrator()
    assert enumerator.entity_type is EntityType.MESSAGE
    assert callable(hydrator.hydrate)


def test_enumerate_maps_record_metadata_and_preserves_source_ids_in_utc() -> None:
    calls: list[RetrievalIntent] = []
    record = {
        "id": "AAMkAD-msg-1",
        "conversationId": "AAQkAD-conv-1",
        "subject": "Atlas status",
        "from": "lead@contoso.com",
        "preview": "Atlas is on track.",
        "receivedDateTime": "2026-11-10T09:30:00-08:00",
        "webLink": "https://outlook.office.com/mail/x",
    }
    intent = _intent()
    result = _enumerator([record], calls).enumerate(intent, correlation_id="cid-1")

    assert calls == [intent]
    assert isinstance(result, Success)
    (candidate,) = result.value
    assert candidate.locator.resource_id == "AAMkAD-msg-1"
    assert candidate.locator.source_type is EntityType.MESSAGE
    assert candidate.locator.tenant_id == "tenant-1"
    assert candidate.locator.principal_mailbox == "pm@contoso.com"
    assert candidate.received_at == datetime(2026, 11, 10, 17, 30, tzinfo=timezone.utc)
    assert candidate.enumerator == "workiq"
    assert candidate.correlation_id == "cid-1"
    meta = candidate.partial_metadata
    assert meta["subject"] == "Atlas status"
    assert meta["sender"] == "lead@contoso.com"
    assert meta["preview"] == "Atlas is on track."
    assert meta["conversation_id"] == "AAQkAD-conv-1"
    assert meta["received_at"] == "2026-11-10T17:30:00+00:00"
    assert meta["identity_kind"] == "native_message"
    assert meta["web_link"] == "https://outlook.office.com/mail/x"


def test_enumerate_orders_deterministically_newest_first_then_id() -> None:
    records = [
        {"id": "b", "receivedDateTime": "2026-11-01T00:00:00Z"},
        {"id": "c"},
        {"id": "a", "receivedDateTime": "2026-11-01T00:00:00Z"},
        {"id": "d", "receivedDateTime": "2026-11-05T00:00:00Z"},
    ]
    first = _enumerator(records).enumerate(_intent(), correlation_id="x")
    second = _enumerator(list(reversed(records))).enumerate(_intent(), correlation_id="x")
    assert _ids(first) == ["d", "a", "b", "c"]
    assert _ids(second) == _ids(first)


def test_enumerate_dedupes_by_resource_id() -> None:
    records = [
        {"id": "m1", "subject": "one", "receivedDateTime": "2026-11-01T00:00:00Z"},
        {"id": "m1", "subject": "one dup", "receivedDateTime": "2026-11-01T00:00:00Z"},
    ]
    result = _enumerator(records).enumerate(_intent(), correlation_id="x")
    assert _ids(result) == ["m1"]


def test_enumerate_tombstone_removes_prior_edit_in_same_page() -> None:
    result = _enumerator([
        {"id": "deleted", "receivedDateTime": "2026-11-01T00:00:00Z"},
        {"id": "kept", "receivedDateTime": "2026-11-02T00:00:00Z"},
        {"id": "deleted", "@removed": {"reason": "deleted"}},
        {"@removed": {"reason": "deleted"}},
    ]).enumerate(_intent(), correlation_id="x")

    assert isinstance(result, Success)
    assert _ids(result) == ["kept", "deleted"]
    assert result.value[1].partial_metadata["deleted"] is True


def test_enumerate_empty_noncheckpoint_page_is_not_verified() -> None:
    result = _enumerator([]).enumerate(_intent(), correlation_id="x")

    assert isinstance(result, Incomplete)
    assert result.reason == "coverage_unverified:empty"


def test_noncheckpoint_typed_cursor_remains_incomplete() -> None:
    result = WorkIQEnumerator(
        lambda intent: WorkIQPage(
            ({"id": "native-1", "receivedDateTime": "2026-11-01T00:00:00Z"},), "next"
        ), CTX,
    ).enumerate(_intent(), correlation_id="cursor")
    assert isinstance(result, Incomplete)
    assert result.reason == "page_cut"
    assert _ids(result) == ["native-1"]


def test_windowed_typed_cursor_resumes_each_window() -> None:
    calls = []
    def query(intent, *, cursor):
        calls.append((intent.from_date, cursor))
        if cursor is None:
            return WorkIQPage(({"id": "first", "receivedDateTime": "2026-11-07T10:00:00Z"},), "next")
        assert cursor == "next"
        return WorkIQPage(({"id": "second", "receivedDateTime": "2026-11-06T10:00:00Z"},), None)
    enumerator = WorkIQEnumerator(query, CTX, window_days=7, max_windows=2)
    intent = _intent(from_date=date(2026, 11, 1), to_date=date(2026, 11, 7))
    first = enumerator.enumerate(intent, correlation_id="first")
    assert isinstance(first, Success)
    second = enumerator.enumerate(intent, correlation_id="second")
    assert isinstance(second, Success)
    assert calls == [(date(2026, 11, 1), None), (date(2026, 11, 1), "next")] * 2
    assert _ids(second) == ["first", "second"]


def test_windowed_tombstone_in_newer_window_keeps_evidence_and_suppresses_older_live_copy(tmp_path) -> None:
    from src.core.ledger.rev_evidence import (
        RevEvidenceMetadata, load_rev_evidence_metadata, read_excerpt_text, store_admitted_excerpt,
    )
    from src.core.rev.pipeline import RevPipelineDeps, run_rev_cycle
    from src.core.rev.prompt_shields import LocalOnlyPromptShields

    calls = []

    def query(intent, *, cursor):
        calls.append((intent.from_date, cursor))
        if intent.to_date == date(2026, 11, 14):
            if cursor is None:
                return WorkIQPage(({"id": "new", "receivedDateTime": "2026-11-14T10:00:00Z"},), "next")
            return WorkIQPage(({"id": "deleted", "@removed": {"reason": "deleted"}},), None)
        assert cursor is None
        return WorkIQPage(({"id": "deleted", "receivedDateTime": "2026-11-01T10:00:00Z"},), None)

    enumerator = WorkIQEnumerator(query, CTX, window_days=7, max_windows=2)
    intent = _intent(from_date=date(2026, 11, 1), to_date=date(2026, 11, 14))
    result = enumerator.enumerate(intent, correlation_id="windowed")
    assert isinstance(result, Success)
    assert _ids(result) == ["new", "deleted"]
    assert result.value[1].partial_metadata["deleted"] is True
    assert calls == [(date(2026, 11, 8), None), (date(2026, 11, 8), "next"), (date(2026, 11, 1), None)]

    calls.clear()
    evidence = store_admitted_excerpt(
        program_id="synthetic", excerpt_text="retained evidence", normalized_source_text="retained evidence",
        metadata=RevEvidenceMetadata(canonical_item_id="deleted"), programs_root=tmp_path,
    )
    class NoExtraction:
        def extract(self, *args, **kwargs):
            pytest.fail("a deletion must not extract evidence")
    deps = RevPipelineDeps(
        enumerator=enumerator, hydrator=WorkIQHydrator(),
        shields=LocalOnlyPromptShields(), extractor=NoExtraction(), verifier=lambda **kwargs: "verified",
    )
    report = run_rev_cycle(program_id="synthetic", intent=intent, deps=deps, profile=None,
                           mailbox_tenant_id=CTX.tenant_id, mailbox_principal=CTX.principal_mailbox,
                           mailbox_container=CTX.container, correlation_id="windowed", programs_root=tmp_path)
    assert report.stop_category == "complete"
    assert report.deletions_recorded == 1
    assert report.quarantined == 0
    assert read_excerpt_text(program_id="synthetic", vault_hash=evidence.vault_hash, programs_root=tmp_path) == "retained evidence"
    metadata = load_rev_evidence_metadata(program_id="synthetic", vault_hash=evidence.vault_hash, programs_root=tmp_path)
    assert metadata is not None and metadata.canonical_item_id == "deleted"
    assert calls == [(date(2026, 11, 8), None), (date(2026, 11, 8), "next"), (date(2026, 11, 1), None)]


def test_windowed_full_typed_final_page_succeeds_but_legacy_cap_and_continuation_stay_incomplete() -> None:
    records = tuple({"id": f"m-{i}"} for i in range(25))
    intent = _intent(limit=25, from_date=date(2026, 11, 1), to_date=date(2026, 11, 7))
    for page in (WorkIQPage(records, None), WorkIQPage(({"id": "m-0"},), "next")):
        def query(_intent, *, cursor):
            if cursor is not None:
                return WorkIQPage(records, None)
            return page
        result = WorkIQEnumerator(query, CTX).enumerate(intent, correlation_id="full")
        assert isinstance(result, Success)
    for page in (list(records), WorkIQQueryPage(records, continuation=True)):
        result = WorkIQEnumerator(lambda _intent: page, CTX).enumerate(intent, correlation_id="legacy")
        assert isinstance(result, Incomplete)
        assert result.reason == ("page_cut:window" if isinstance(page, list) else "incomplete_coverage:continuation")


def test_windowed_cursor_page_cap_and_non_adjacent_cycle_stay_incomplete() -> None:
    intent = _intent(from_date=date(2026, 11, 1), to_date=date(2026, 11, 7))
    for cursor_map, expected in (
        ({None: "a", "a": "b", "b": "c", "c": "d", "d": "e"}, "page_cut"),
        ({None: "a", "a": "b", "b": "a"}, "provider_error:cursor_cycle"),
    ):
        calls = []
        def query(_intent, *, cursor):
            calls.append(cursor)
            return WorkIQPage(({"id": f"id-{len(calls)}"},), cursor_map[cursor])
        result = WorkIQEnumerator(query, CTX).enumerate(intent, correlation_id="bounded")
        assert isinstance(result, Incomplete)
        assert result.reason == expected
        assert len(calls) == (4 if expected == "page_cut" else 3)
        assert len(result.value) == len(calls)


def test_windowed_cursors_are_independent_and_page_cap_does_not_skip_older_windows() -> None:
    calls = []

    def query(intent, *, cursor):
        calls.append((intent.from_date, cursor))
        if intent.from_date == date(2026, 11, 8):
            return WorkIQPage(({"id": f"new-{len(calls)}"},), "shared" if cursor is None else None)
        if cursor is None:
            return WorkIQPage(({"id": "old-1"},), "shared")
        return WorkIQPage(({"id": "old-2"},), None)

    enumerator = WorkIQEnumerator(query, CTX, window_days=7, max_windows=2)
    intent = _intent(from_date=date(2026, 11, 1), to_date=date(2026, 11, 14))
    result = enumerator.enumerate(intent, correlation_id="windows")
    assert isinstance(result, Success)
    assert calls == [(date(2026, 11, 8), None), (date(2026, 11, 8), "shared"),
                     (date(2026, 11, 1), None), (date(2026, 11, 1), "shared")]

    calls.clear()
    def capped(intent, *, cursor):
        calls.append((intent.from_date, cursor))
        if intent.from_date == date(2026, 11, 8):
            return WorkIQPage(({"id": f"new-{len(calls)}"},), str(len(calls)))
        return WorkIQPage(({"id": "old"},), None)

    result = WorkIQEnumerator(capped, CTX, window_days=7, max_windows=2).enumerate(
        intent, correlation_id="capped",
    )
    assert isinstance(result, Incomplete)
    assert result.reason == "page_cut"
    assert calls[-1] == (date(2026, 11, 1), None)
    assert "old" in _ids(result)


def test_windowed_cursor_cycle_is_a_provider_error_even_if_another_window_hits_its_cap() -> None:
    cursors = {None: "a", "a": "b", "b": "c", "c": "d", "d": "e"}
    def query(intent, *, cursor):
        if intent.from_date == date(2026, 11, 8):
            return WorkIQPage((), cursors[cursor])
        return WorkIQPage((), "a" if cursor is None or cursor == "b" else "b")

    intent = _intent(from_date=date(2026, 11, 1), to_date=date(2026, 11, 14))
    result = WorkIQEnumerator(query, CTX, window_days=7, max_windows=2).enumerate(intent, correlation_id="cycle")
    assert isinstance(result, Incomplete)
    assert result.reason == "provider_error:cursor_cycle"


def test_windowed_cycle_hashes_raw_twelve_digit_hex_cursor_in_query_names() -> None:
    import hashlib

    raw = "abcdef123456"
    other = "opaque-other"
    calls = []

    def query(intent, *, cursor):
        calls.append(cursor)
        return WorkIQPage((), other if cursor is None or cursor == raw else raw)

    budget = WorkIQRunBudget(max_calls=4, max_wall_clock_seconds=30)
    intent = _intent(from_date=date(2026, 11, 1), to_date=date(2026, 11, 7))
    result = WorkIQEnumerator(query, CTX, run_budget=budget).enumerate(intent, correlation_id="cycle")
    assert isinstance(result, Incomplete)
    assert result.reason == "provider_error:cursor_cycle"
    assert calls == [None, other, raw]
    assert raw not in repr(result)
    assert raw not in repr(budget.incomplete_queries)
    assert result.query_names == (f"window:2026-11-01:2026-11-07:cursor:{hashlib.sha256(raw.encode()).hexdigest()[:12]}",)


@pytest.mark.parametrize("token", [
    pytest.param("invalid\ncursor", id="control"),
    pytest.param("invalid\ud800cursor", id="high-surrogate"),
    pytest.param("invalid\udfffcursor", id="low-surrogate"),
])
@pytest.mark.parametrize("use_budget", [False, True])
def test_windowed_invalid_cursor_keeps_tombstone_and_older_live_copy_stays_suppressed(
    token: str, use_budget: bool,
) -> None:
    calls = []

    def query(intent, *, cursor):
        calls.append((intent.from_date, cursor))
        if intent.from_date == date(2026, 11, 8):
            return WorkIQPage((
                {"id": "deleted", "@removed": {"reason": "deleted"}},
                {"id": "other"},
            ), token)
        return WorkIQPage(({"id": "deleted", "receivedDateTime": "2026-11-01T10:00:00Z"},), None)

    intent = _intent(from_date=date(2026, 11, 1), to_date=date(2026, 11, 14))
    budget = WorkIQRunBudget(max_calls=4, max_wall_clock_seconds=30) if use_budget else None
    result = WorkIQEnumerator(query, CTX, window_days=7, max_windows=2, run_budget=budget).enumerate(
        intent, correlation_id="invalid",
    )
    assert isinstance(result, Incomplete)
    assert result.reason == "provider_error:cursor_invalid"
    assert set(_ids(result)) == {"deleted", "other"}
    deleted = next(item for item in result.value if item.locator.resource_id == "deleted")
    assert deleted.partial_metadata["deleted"] is True
    assert calls == [(date(2026, 11, 8), None), (date(2026, 11, 1), None)]
    assert token not in repr(result)


def test_windowed_spent_budget_preserves_received_pages_and_marks_remaining_windows() -> None:
    calls = []
    def query(intent, *, cursor, timeout_seconds):
        calls.append((intent.from_date, cursor))
        return WorkIQPage(({"id": str(intent.from_date)},), f"next-{len(calls)}")
    budget = WorkIQRunBudget(max_calls=2, max_wall_clock_seconds=30)
    enumerator = WorkIQEnumerator(query, CTX, window_days=1, max_windows=3, run_budget=budget)
    intent = _intent(from_date=date(2026, 11, 1), to_date=date(2026, 11, 3))
    result = enumerator.enumerate(intent, correlation_id="budget")
    assert isinstance(result, Incomplete)
    assert result.reason == "budget_stop:workiq_calls"
    assert calls == [(date(2026, 11, 3), None), (date(2026, 11, 3), "next-1")]
    assert _ids(result) == ["2026-11-03"]
    assert set(budget.incomplete_queries.values()) == {"not_started"}


@pytest.mark.parametrize("use_budget", [False, True])
def test_windowed_invalid_cursor_is_bounded_and_never_printed(use_budget: bool) -> None:
    token = "private-token\nbad"
    budget = WorkIQRunBudget(max_calls=4, max_wall_clock_seconds=30) if use_budget else None
    intent = _intent(from_date=date(2026, 11, 1), to_date=date(2026, 11, 7))
    result = WorkIQEnumerator(lambda _intent, *, cursor: WorkIQPage((), token), CTX,
                               run_budget=budget).enumerate(intent, correlation_id="invalid")
    assert isinstance(result, Incomplete)
    assert result.reason == "provider_error:cursor_invalid"
    assert token not in repr(result)
    if budget is not None:
        assert list(budget.incomplete_queries.values()) == ["provider_error"]


def test_windowed_provider_errors_are_incomplete_with_budget() -> None:
    intent = _intent(from_date=date(2026, 11, 1), to_date=date(2026, 11, 7))
    for outcome in ("exception", "unusable", "cycle"):
        budget = WorkIQRunBudget(max_calls=4, max_wall_clock_seconds=30)
        calls = []
        def query(_intent, *, cursor):
            calls.append(cursor)
            if outcome == "exception":
                raise RuntimeError("private provider details")
            if outcome == "unusable":
                return WorkIQPage((), None, response_usable=False)
            return WorkIQPage(({"id": f"m-{len(calls)}"},), "private-token")
        result = WorkIQEnumerator(query, CTX, run_budget=budget).enumerate(intent, correlation_id=outcome)
        assert isinstance(result, Incomplete)
        assert result.reason == {
            "exception": "provider_error:RuntimeError",
            "unusable": "provider_error:structured_response_unusable",
            "cycle": "provider_error:cursor_cycle",
        }[outcome]
        assert "private" not in repr(result)
        assert list(budget.incomplete_queries.values()) == ["provider_error"]


def test_checkpoint_tombstone_reaches_hydrator_and_survives_replay(tmp_path) -> None:
    def query(_intent, *, cursor):
        if cursor is None:
            return WorkIQPage(({"id": "native-1", "receivedDateTime": "2026-11-01T00:00:00Z"},), "next")
        return WorkIQPage(({"id": "native-1", "@removed": {"reason": "deleted"}},), None)

    first = WorkIQEnumerator(query, CTX, program_id="acme", programs_root=tmp_path)
    assert _ids(first.enumerate(_intent(), correlation_id="first")) == ["native-1"]
    first.commit_enumeration_checkpoint()
    second = WorkIQEnumerator(query, CTX, program_id="acme", programs_root=tmp_path)
    result = second.enumerate(_intent(), correlation_id="second")
    assert _ids(result) == ["native-1"]
    assert result.value[0].partial_metadata["deleted"] is True
    hydrated = WorkIQHydrator().hydrate(result.value[0], correlation_id="second")
    assert isinstance(hydrated, Success)
    assert hydrated.value.metadata_only
    assert hydrated.value.route_metadata["deleted"] is True
    assert hydrated.value.canonical_text == ""


def test_windowed_tombstone_is_visible_to_consumers() -> None:
    result = _enumerator([{"id": "native-1", "status": "cancelled"}]).enumerate(_intent(), correlation_id="x")
    assert isinstance(result, Success)
    assert result.value[0].partial_metadata["deleted"] is True
    assert isinstance(WorkIQHydrator().hydrate(result.value[0], correlation_id="x"), Success)


@pytest.mark.parametrize(
    ("page", "reason"),
    [
        (WorkIQPage((), None, response_usable=False), "provider_error:structured_response_unusable"),
        (
            WorkIQPage(
                ({"id": "m1", "receivedDateTime": "invalid"},),
                None,
                rejected_source_time_count=1,
                rejected_invalid_record_count=1,
            ),
            "admission_rejected:unqualified_source_time=2,invalid_records=1",
        ),
        (WorkIQPage((), None, rejected_invalid_record_count=1), "invalid_records:1"),
    ],
)
def test_checkpoint_page_preserves_rejected_admission_reasons(page, reason: str) -> None:
    result = WorkIQEnumerator(lambda _intent: page, CTX).enumerate(
        _intent(), correlation_id="cid"
    )
    assert isinstance(result, Incomplete)
    assert result.reason == reason


def test_query_page_preserves_typed_response_counts() -> None:
    page = WorkIQQueryPage(
        records=({"id": "m1", "receivedDateTime": "2026-11-01T00:00:00Z"},),
        response_usable=True,
    )
    result = WorkIQEnumerator(lambda _intent: page, CTX).enumerate(
        _intent(), correlation_id="cid"
    )
    assert isinstance(result, Success)
    assert _ids(result) == ["m1"]


def test_query_without_signature_preserves_direct_callable_result(monkeypatch) -> None:
    import src.m365.rev.workiq_enumerator as adapter

    monkeypatch.setattr(
        adapter.inspect,
        "signature",
        lambda _query: (_ for _ in ()).throw(ValueError("no signature")),
    )
    enumerator = WorkIQEnumerator(lambda _intent: 3, CTX)
    assert enumerator._query_with_budget(_intent()) == 3


def test_run_budget_exhaustion_is_visible() -> None:
    calls = 0

    def query(_intent):
        nonlocal calls
        calls += 1
        return ()

    budget = WorkIQRunBudget(max_calls=1, max_wall_clock_seconds=30)
    enumerator = WorkIQEnumerator(query, CTX, run_budget=budget)
    assert isinstance(
        enumerator.enumerate(_intent(), correlation_id="first"),
        Incomplete,
    )
    exhausted = enumerator.enumerate(_intent(), correlation_id="second")
    assert isinstance(exhausted, Incomplete)
    assert exhausted.reason == "budget_stop:workiq_calls"


@pytest.mark.parametrize(
    ("page", "reason"),
    [
        (WorkIQPage((), None, response_usable=False), "provider_error:structured_response_unusable"),
        (
            WorkIQPage(
                ({"id": "m1", "receivedDateTime": "invalid"},),
                None,
                rejected_source_time_count=1,
                rejected_invalid_record_count=1,
            ),
            "admission_rejected:unqualified_source_time=2,invalid_records=1",
        ),
        (
            WorkIQPage((), None, rejected_invalid_record_count=1),
            "invalid_records:1",
        ),
    ],
)
def test_checkpoint_page_preserves_rejected_admission_reasons(page, reason: str) -> None:
    result = WorkIQEnumerator(lambda _intent: page, CTX).enumerate(
        _intent(), correlation_id="cid"
    )

    assert isinstance(result, Incomplete)
    assert result.reason == reason


def test_query_page_preserves_typed_response_counts() -> None:
    page = WorkIQQueryPage(
        records=({"id": "m1", "receivedDateTime": "2026-11-01T00:00:00Z"},),
        rejected_identity_count=0,
        rejected_source_time_count=0,
        rejected_invalid_record_count=0,
        rejected_outside_window_count=0,
        response_usable=True,
    )
    result = WorkIQEnumerator(lambda _intent: page, CTX).enumerate(
        _intent(), correlation_id="cid"
    )

    assert isinstance(result, Success)
    assert _ids(result) == ["m1"]


def test_query_without_signature_preserves_direct_callable_result(monkeypatch) -> None:
    import src.m365.rev.workiq_enumerator as adapter

    monkeypatch.setattr(adapter.inspect, "signature", lambda _query: (_ for _ in ()).throw(ValueError("no signature")))
    enumerator = WorkIQEnumerator(lambda _intent: 3, CTX)
    result = enumerator._query_with_budget(_intent())
    assert result == 3


def test_run_budget_exhaustion_and_checkpoint_cursor_refusal(tmp_path) -> None:
    calls = 0

    def query(_intent, *, cursor=None, timeout_seconds=None):
        nonlocal calls
        calls += 1
        return WorkIQPage((), cursor)

    budget = WorkIQRunBudget(max_calls=1, max_wall_clock_seconds=30)
    enumerator = WorkIQEnumerator(query, CTX, run_budget=budget)
    first = enumerator.enumerate(_intent(), correlation_id="first")
    assert isinstance(first, Incomplete)
    second = enumerator.enumerate(_intent(), correlation_id="second")
    assert isinstance(second, Incomplete)
    assert second.reason == "budget_stop:workiq_calls"


def test_checkpoint_page_preserves_latest_edit_and_keeps_tombstone() -> None:
    records = (
        {"id": "edited", "subject": "old", "receivedDateTime": "2026-11-01T00:00:00Z"},
        {"id": "deleted", "receivedDateTime": "2026-11-01T00:00:00Z"},
        {"id": "edited", "subject": "new", "receivedDateTime": "2026-11-02T00:00:00Z"},
        {"id": "deleted", "@removed": {"reason": "deleted"}},
    )
    enumerator = WorkIQEnumerator(
        lambda _intent, *, cursor: WorkIQPage(records, None),
        CTX,
        program_id="synthetic",
    )

    result = enumerator.enumerate(_intent(), correlation_id="x")

    assert isinstance(result, Success)
    assert [candidate.locator.resource_id for candidate in result.value] == ["edited", "deleted"]
    assert result.value[0].partial_metadata["subject"] == "new"
    assert result.value[1].partial_metadata["deleted"] is True


def test_occurrence_ids_are_not_collapsed_by_series_identity() -> None:
    records = [
        {
            "id": "occurrence-1",
            "seriesMasterId": "series-1",
            "startDateTime": "2026-11-01T09:00:00Z",
        },
        {
            "id": "occurrence-2",
            "seriesMasterId": "series-1",
            "startDateTime": "2026-11-08T09:00:00Z",
        },
    ]

    result = WorkIQEnumerator(
        lambda _intent: records, CTX, entity_type=EntityType.EVENT,
    ).enumerate(_intent(entity_type=EntityType.EVENT), correlation_id="x")

    assert _ids(result) == ["occurrence-2", "occurrence-1"]


def test_checkpoint_replays_uncommitted_page_and_resumes_after_restart(tmp_path) -> None:
    calls: list[str | None] = []

    def query(_intent: RetrievalIntent, *, cursor: str | None) -> WorkIQPage:
        calls.append(cursor)
        if cursor is None:
            return WorkIQPage(
                ({"id": "page-1", "receivedDateTime": "2026-11-01T00:00:00Z"},),
                "cursor-2",
            )
        assert cursor == "cursor-2"
        return WorkIQPage((), None)

    first = WorkIQEnumerator(
        query, CTX, program_id="synthetic", programs_root=tmp_path,
    )
    first_result = first.enumerate(_intent(), correlation_id="first")
    assert first_result.value[0].locator.resource_id == "page-1"

    restarted = WorkIQEnumerator(
        query, CTX, program_id="synthetic", programs_root=tmp_path,
    )
    restarted_result = restarted.enumerate(_intent(), correlation_id="restart")
    assert restarted_result.value[0].locator.resource_id == "page-1"
    restarted.commit_enumeration_checkpoint()

    resumed = WorkIQEnumerator(
        query, CTX, program_id="synthetic", programs_root=tmp_path,
    )
    assert resumed.enumerate(_intent(), correlation_id="resume").value == ()
    resumed.commit_enumeration_checkpoint()

    completed = WorkIQEnumerator(
        query, CTX, program_id="synthetic", programs_root=tmp_path,
    )
    assert completed.enumerate(_intent(), correlation_id="complete").value == ()
    assert calls == [None, None, "cursor-2"]


def test_checkpoint_does_not_commit_complete_after_identity_rejection(tmp_path) -> None:
    calls = 0

    def query(_intent: RetrievalIntent, *, cursor: str | None) -> WorkIQPage:
        nonlocal calls
        calls += 1
        return WorkIQPage(({"subject": "missing native identity"},), None)

    first = WorkIQEnumerator(
        query,
        CTX,
        program_id="synthetic",
        programs_root=tmp_path,
        checkpoint_namespace="synthetic-ramp",
    )
    first_result = first.enumerate(_intent(), correlation_id="first")
    assert isinstance(first_result, Incomplete)
    assert first_result.reason == "unidentified_records:1"
    first.commit_enumeration_checkpoint()

    restarted = WorkIQEnumerator(
        query,
        CTX,
        program_id="synthetic",
        programs_root=tmp_path,
        checkpoint_namespace="synthetic-ramp",
    )
    restarted_result = restarted.enumerate(_intent(), correlation_id="restart")
    assert isinstance(restarted_result, Incomplete)
    assert restarted_result.reason == "unidentified_records:1"
    assert calls == 2


def test_checkpoint_quarantines_mismatched_exact_identity(tmp_path) -> None:
    enumerator = WorkIQEnumerator(
        lambda _intent, *, cursor: WorkIQPage(
            ({"id": "different", "receivedDateTime": "2026-11-01T00:00:00Z"},),
            None,
        ),
        CTX,
        program_id="synthetic",
        programs_root=tmp_path,
    )
    intent = replace(_intent(), entity_ids=("requested",))

    result = enumerator.enumerate(intent, correlation_id="x")

    assert isinstance(result, Incomplete)
    assert result.reason == "mismatched_identity:1"
    assert result.value == ()


def test_checkpoint_quarantines_out_of_window_time(tmp_path) -> None:
    enumerator = WorkIQEnumerator(
        lambda _intent, *, cursor: WorkIQPage(
            ({"id": "outside", "receivedDateTime": "2026-10-31T00:00:00Z"},),
            None,
        ),
        CTX,
        program_id="synthetic",
        programs_root=tmp_path,
    )
    intent = replace(
        _intent(),
        from_date=date(2026, 11, 1),
        to_date=date(2026, 11, 2),
    )

    result = enumerator.enumerate(intent, correlation_id="x")

    assert isinstance(result, Incomplete)
    assert result.reason == "outside_window:1"
    assert result.value == ()


def test_checkpoint_discards_uncursored_over_limit_page_before_commit(tmp_path) -> None:
    calls = 0

    def query(_intent: RetrievalIntent, *, cursor: str | None) -> WorkIQPage:
        nonlocal calls
        calls += 1
        assert cursor is None
        return WorkIQPage(
            (
                {"id": "newer", "receivedDateTime": "2026-11-02T00:00:00Z"},
                {"id": "older", "receivedDateTime": "2026-11-01T00:00:00Z"},
            ),
            None,
        )

    enumerator = WorkIQEnumerator(
        query,
        CTX,
        program_id="synthetic",
        programs_root=tmp_path,
    )
    first = enumerator.enumerate(_intent(limit=1), correlation_id="first")
    assert isinstance(first, Incomplete)
    assert first.reason == "page_limit_mismatch:limit=1,candidates=2"
    assert first.value == ()
    enumerator.commit_enumeration_checkpoint()

    second = enumerator.enumerate(_intent(limit=1), correlation_id="second")
    assert isinstance(second, Incomplete)
    assert second.reason == "page_limit_mismatch:limit=1,candidates=2"
    assert second.value == ()
    assert calls == 2


def test_checkpoint_does_not_save_cursor_when_page_has_unconsumed_candidates(tmp_path) -> None:
    calls = []

    def query(_intent, *, cursor):
        calls.append(cursor)
        return WorkIQPage(
            ({"id": "first"}, {"id": "second"}),
            "next",
        )

    enumerator = WorkIQEnumerator(query, CTX, program_id="synthetic", programs_root=tmp_path)
    first = enumerator.enumerate(_intent(limit=1), correlation_id="first")
    assert isinstance(first, Incomplete)
    assert first.reason == "page_limit_mismatch:limit=1,candidates=2"
    assert first.value == ()
    enumerator.commit_enumeration_checkpoint()

    restarted = WorkIQEnumerator(query, CTX, program_id="synthetic", programs_root=tmp_path)
    second = restarted.enumerate(_intent(limit=1), correlation_id="second")
    assert isinstance(second, Incomplete)
    assert second.reason == "page_limit_mismatch:limit=1,candidates=2"
    assert second.value == ()
    assert calls == [None, None]


def test_checkpoint_limit_counts_distinct_candidates_not_duplicate_edits(tmp_path) -> None:
    def query(_intent, *, cursor):
        return WorkIQPage((
            {"id": "same", "subject": "old", "receivedDateTime": "2026-11-01T10:00:00Z"},
            {"id": "same", "subject": "new", "receivedDateTime": "2026-11-02T10:00:00Z"},
        ), None)

    result = WorkIQEnumerator(query, CTX, program_id="synthetic", programs_root=tmp_path).enumerate(
        _intent(limit=1), correlation_id="duplicates",
    )
    assert isinstance(result, Success)
    assert _ids(result) == ["same"]
    assert result.value[0].partial_metadata["subject"] == "new"


def test_checkpoint_persists_empty_initial_window_as_unverified(tmp_path) -> None:
    calls = 0

    def query(_intent: RetrievalIntent, *, cursor: str | None) -> WorkIQPage:
        nonlocal calls
        calls += 1
        assert cursor is None
        return WorkIQPage((), None)

    first = WorkIQEnumerator(
        query, CTX, program_id="synthetic", programs_root=tmp_path,
    )
    result = first.enumerate(_intent(), correlation_id="first")
    assert isinstance(result, Incomplete)
    assert result.reason == "coverage_unverified:empty"
    first.commit_enumeration_checkpoint()

    restarted = WorkIQEnumerator(
        query, CTX, program_id="synthetic", programs_root=tmp_path,
    )
    replay = restarted.enumerate(_intent(), correlation_id="restart")
    assert isinstance(replay, Incomplete)
    assert replay.reason == "coverage_unverified:empty"
    assert calls == 1


def test_enumerate_falls_back_to_thread_identity() -> None:
    result = _enumerator([{"conversationId": "AAQk-thread"}]).enumerate(_intent(), correlation_id="x")
    assert isinstance(result, Success)
    (candidate,) = result.value
    assert candidate.partial_metadata["identity_kind"] == "native_thread"
    assert candidate.locator.resource_id


def test_enumerate_validates_each_native_identity_candidate_independently() -> None:
    result = _enumerator([{
        "id": "turn1search2",
        "messageId": "native-message",
        "conversationId": "semantic:preview",
        "threadId": "native-thread",
    }]).enumerate(_intent(), correlation_id="x")

    assert isinstance(result, Success)
    (candidate,) = result.value
    assert candidate.locator.resource_id == "native-message"
    assert candidate.partial_metadata["conversation_id"] == "native-thread"


def test_enumerate_drops_unidentifiable_records_as_incomplete() -> None:
    records = [
        {"id": "good"},
        {"id": "https://outlook.office.com/mail/deeplink"},
        {"id": "turn1search2"},
        {"subject": "no id"},
    ]
    result = _enumerator(records).enumerate(_intent(), correlation_id="x")
    assert isinstance(result, Incomplete)
    assert result.reason == "unidentified_records:3"
    assert _ids(result) == ["good"]


def test_enumerate_quarantines_exact_id_mismatch() -> None:
    intent = _intent()
    intent = replace(intent, entity_ids=("requested-message",))

    result = _enumerator([{"id": "different-message"}]).enumerate(
        intent, correlation_id="x",
    )

    assert isinstance(result, Incomplete)
    assert result.reason == "mismatched_identity:1"
    assert result.value == ()


def test_enumerate_naive_timestamp_is_not_trusted() -> None:
    result = _enumerator([{"id": "m1", "receivedDateTime": "2026-11-01T00:00:00"}]).enumerate(
        _intent(), correlation_id="x"
    )
    (candidate,) = result.value
    assert candidate.received_at is None
    assert candidate.partial_metadata["received_at"] is None


def test_enumerate_invalid_timestamp_is_reported_incomplete() -> None:
    result = _enumerator(
        [{"id": "m1", "receivedDateTime": "not-a-timestamp"}],
    ).enumerate(_intent(), correlation_id="x")

    assert isinstance(result, Incomplete)
    assert result.reason == "unqualified_source_time:1"
    (candidate,) = result.value
    assert candidate.received_at is None
    assert candidate.partial_metadata["received_at"] is None


@pytest.mark.parametrize(
    ("sender", "expected"),
    [
        ({"emailAddress": {"address": "lead@contoso.com"}}, "lead@contoso.com"),
        ({"emailAddress": {"name": "Program Lead"}}, "Program Lead"),
        ({"emailAddress": "opaque"}, ""),
        ({"name": "Envelope Sender"}, "Envelope Sender"),
    ],
)
def test_enumerate_preserves_supported_sender_shapes(
    sender: object,
    expected: str,
) -> None:
    result = _enumerator([{"id": "m1", "from": sender}]).enumerate(
        _intent(),
        correlation_id="x",
    )

    assert result.value[0].partial_metadata["sender"] == expected


def test_enumerate_reports_non_mapping_provider_records_as_incomplete() -> None:
    enumerator = WorkIQEnumerator(
        lambda _intent: [None],  # type: ignore[list-item]
        CTX,
    )

    result = enumerator.enumerate(_intent(), correlation_id="x")

    assert isinstance(result, Incomplete)
    assert result.reason == "unidentified_records:1"
    assert result.value == ()


def test_enumerate_applies_intent_limit_as_page_cut() -> None:
    records = [{"id": f"m{i}", "receivedDateTime": f"2026-11-0{i}T00:00:00Z"} for i in range(1, 4)]
    result = _enumerator(records).enumerate(_intent(limit=2), correlation_id="x")
    assert isinstance(result, Incomplete)
    assert result.reason == "page_cut"
    assert _ids(result) == ["m3", "m2"]


def test_enumerate_requeries_bounded_weekly_windows() -> None:
    calls: list[RetrievalIntent] = []

    def query(intent: RetrievalIntent) -> list[dict[str, Any]]:
        calls.append(intent)
        assert intent.from_date is not None and intent.to_date is not None
        return [{
            "id": intent.to_date.isoformat(),
            "receivedDateTime": f"{intent.to_date.isoformat()}T12:00:00+00:00",
        }]

    enumerator = WorkIQEnumerator(query, CTX, window_days=7, max_windows=4)
    intent = RetrievalIntent(
        entity_type=EntityType.MESSAGE,
        subject_terms=("Atlas",),
        from_date=date(2026, 10, 15),
        to_date=date(2026, 11, 11),
        limit=25,
    )

    result = enumerator.enumerate(intent, correlation_id="windowed")

    assert isinstance(result, Success)
    assert len(result.value) == 4
    assert len(calls) == 4
    assert [(window.from_date, window.to_date) for window in calls] == [
        (date(2026, 11, 5), date(2026, 11, 11)),
        (date(2026, 10, 29), date(2026, 11, 4)),
        (date(2026, 10, 22), date(2026, 10, 28)),
        (date(2026, 10, 15), date(2026, 10, 21)),
    ]


def test_enumerate_discloses_window_budget_stop() -> None:
    calls: list[RetrievalIntent] = []

    def query(intent: RetrievalIntent) -> list[dict[str, Any]]:
        calls.append(intent)
        return [{"id": f"m-{intent.to_date}", "receivedDateTime": f"{intent.to_date}T12:00:00Z"}]

    enumerator = WorkIQEnumerator(query, CTX, window_days=7, max_windows=2)
    intent = RetrievalIntent(
        entity_type=EntityType.MESSAGE,
        from_date=date(2026, 10, 1),
        to_date=date(2026, 10, 31),
        limit=25,
    )

    result = enumerator.enumerate(intent, correlation_id="windowed")

    assert isinstance(result, Incomplete)
    assert result.reason == "budget_stop:max_windows"
    assert len(calls) == 2
    assert len(result.value) == 2


def test_enumerate_preserves_governed_call_budget_across_windows() -> None:
    calls: list[RetrievalIntent] = []

    def query(intent: RetrievalIntent, *, timeout_seconds: int) -> list[dict[str, Any]]:
        calls.append(intent)
        assert timeout_seconds > 0
        return [{"id": f"m-{intent.to_date}", "receivedDateTime": f"{intent.to_date}T12:00:00Z"}]

    enumerator = WorkIQEnumerator(
        query,
        CTX,
        window_days=7,
        max_windows=4,
        run_budget=WorkIQRunBudget(max_calls=2, max_wall_clock_seconds=30),
    )
    intent = RetrievalIntent(
        entity_type=EntityType.MESSAGE,
        from_date=date(2026, 10, 1),
        to_date=date(2026, 10, 31),
        limit=25,
    )

    result = enumerator.enumerate(intent, correlation_id="windowed-budget")

    assert isinstance(result, Incomplete)
    assert result.reason == "budget_stop:workiq_calls"
    assert len(calls) == 2
    assert len(result.value) == 2


@pytest.mark.parametrize("window_days,max_windows", [(0, 1), (1, 0), (True, 1), (1, False)])
def test_enumerate_rejects_invalid_window_bounds(window_days: int, max_windows: int) -> None:
    with pytest.raises(ValueError, match="positive integers"):
        WorkIQEnumerator(lambda _: [], CTX, window_days=window_days, max_windows=max_windows)


def test_enumerate_rejects_reversed_window_without_querying() -> None:
    calls: list[RetrievalIntent] = []
    intent = RetrievalIntent(
        entity_type=EntityType.MESSAGE,
        from_date=date(2026, 11, 2),
        to_date=date(2026, 11, 1),
    )

    result = WorkIQEnumerator(lambda value: calls.append(value) or [], CTX).enumerate(
        intent, correlation_id="x"
    )

    assert isinstance(result, Incomplete)
    assert result.reason == "invalid_window"
    assert result.value == ()
    assert calls == []


def test_enumerate_keeps_unknown_source_time_without_fabrication() -> None:
    result = _enumerator([{"id": "m1", "receivedDateTime": "0001-01-01T00:00:00+14:00"}]).enumerate(
        _intent(), correlation_id="x"
    )

    assert isinstance(result, Incomplete)
    assert result.reason == "unqualified_source_time:1"
    (candidate,) = result.value
    assert candidate.received_at is None
    assert candidate.partial_metadata["received_at"] is None
    assert candidate.partial_metadata["source_time_qualified"] is False


def test_enumerate_rejects_mismatched_entity_type_without_querying() -> None:
    calls: list[RetrievalIntent] = []
    result = _enumerator([{"id": "m1"}], calls).enumerate(
        _intent(entity_type=EntityType.DRIVE_ITEM), correlation_id="x"
    )
    assert isinstance(result, Unsupported)
    assert calls == []


def test_enumerate_contains_query_failures() -> None:
    def failing(intent: RetrievalIntent) -> list[dict[str, Any]]:
        raise RuntimeError("workiq down")

    result = WorkIQEnumerator(failing, CTX).enumerate(_intent(), correlation_id="x")
    assert isinstance(result, Incomplete)
    assert result.value == ()
    assert result.reason == "provider_error:RuntimeError"


def _candidate(**meta: Any) -> EnumeratedCandidate:
    result = _enumerator([{"id": "m1", "conversationId": "AAQk-c1", **meta}]).enumerate(
        _intent(), correlation_id="cid"
    )
    return result.value[0]


def test_hydrate_builds_canonical_content_from_preview() -> None:
    candidate = _candidate(subject="Atlas status", preview="Atlas ships Friday.")
    result = WorkIQHydrator().hydrate(candidate, correlation_id="cid")
    assert isinstance(result, Success)
    hydrated = result.value
    assert hydrated.identity.resource_id == "m1"
    assert hydrated.identity.tenant_id == "tenant-1"
    assert hydrated.metadata_only is False
    assert hydrated.hydration_rung == "workiq_preview"
    assert "Atlas ships Friday." in hydrated.canonical_text
    assert hydrated.chunks
    assert hydrated.normalized_source_hash.startswith("sha256:")
    assert hydrated.route_metadata["conversation_id"] == "AAQk-c1"
    assert hydrated.route_metadata["route"] == "workiq"
    assert hydrated.route_metadata["subject"] == "Atlas status"
    assert hydrated.route_metadata["sender"] == ""
    assert hydrated.route_metadata["source_time_qualified"] is False
    assert hydrated.route_metadata["source_time_state"] == "missing"
    assert hydrated.correlation_id == "cid"


def test_hydrate_without_preview_is_metadata_only() -> None:
    result = WorkIQHydrator().hydrate(_candidate(subject="Atlas status"), correlation_id="cid")
    assert isinstance(result, Success)
    assert result.value.metadata_only is True
    assert result.value.hydration_rung == RUNG_METADATA_ONLY
    assert result.value.canonical_text == "Atlas status"


def test_hydrate_does_not_restore_unqualified_source_time() -> None:
    candidate = replace(
        _candidate(
            subject="Atlas status",
            preview="Atlas ships Friday.",
            receivedDateTime="2026-11-01T00:00:00Z",
        ),
        partial_metadata={
            **_candidate(
                subject="Atlas status",
                preview="Atlas ships Friday.",
                receivedDateTime="2026-11-01T00:00:00Z",
            ).partial_metadata,
            "source_time_qualified": False,
            "source_time_state": "invalid",
        },
    )

    result = WorkIQHydrator().hydrate(candidate, correlation_id="cid")

    assert isinstance(result, Success)
    assert result.value.route_metadata["received_at"] is None
    assert result.value.retrieved_at is None


def test_hydrate_is_deterministic() -> None:
    candidate = _candidate(subject="s", preview="body text")
    first = WorkIQHydrator().hydrate(candidate, correlation_id="cid")
    second = WorkIQHydrator().hydrate(candidate, correlation_id="cid")
    assert first == second


def test_hydrate_quarantines_credentials() -> None:
    candidate = _candidate(subject="keys", preview="password=hunter2SuperSecret123")
    result = WorkIQHydrator().hydrate(candidate, correlation_id="cid")
    assert isinstance(result, Forbidden)
    assert result.scope == "content"


def test_hydrate_refuses_sensitivity_denial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "src.m365.rev.workiq_enumerator.run_local_checks",
        lambda *_args, **_kwargs: LocalCheckResult(
            passed=False,
            sensitivity_denied=True,
            reason="sensitivity_denied:restricted",
        ),
    )

    result = WorkIQHydrator().hydrate(
        _candidate(subject="status"),
        correlation_id="cid",
    )

    assert isinstance(result, Forbidden)
    assert result.scope == "sensitivity"
    assert result.reason == "sensitivity_denied:restricted"


def test_hydrate_refuses_content_over_configured_size_limit() -> None:
    result = WorkIQHydrator(max_body_bytes=4).hydrate(
        _candidate(subject="Atlas", preview="later"),
        correlation_id="cid",
    )

    assert isinstance(result, Unsupported)
    assert result.entity_type == EntityType.MESSAGE.value
    assert result.reason.startswith("size_exceeded:")


@pytest.mark.parametrize("source_type", [EntityType.MESSAGE, EntityType.CHAT_MESSAGE, EntityType.EVENT])
def test_entity_type_is_configurable(source_type: EntityType) -> None:
    enumerator = WorkIQEnumerator(lambda intent: [{"id": "x1"}], CTX, entity_type=source_type)
    result = enumerator.enumerate(_intent(entity_type=source_type), correlation_id="x")
    assert result.value[0].locator.source_type is source_type
