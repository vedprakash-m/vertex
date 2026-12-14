"""GAP-31: Unified privacy purge / retention execution."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import src.core.privacy_purge as privacy_purge
from src.core.privacy_matrix import (
    RETENTION_DAYS,
    SIDECAR_RETENTION,
    DataClassification,
    RetentionClass,
    SidecarRetentionRule,
)
from src.core.privacy_purge import (
    PurgeRecord,
    PurgeReport,
    _latest_sent_at,
    _parse_iso,
    _row_contains_pii,
    _row_timestamp,
    _tombstone_row,
    run_purge,
)


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")


def _now() -> datetime:
    return datetime(2026, 6, 17, tzinfo=timezone.utc)


def test_parse_iso_handles_z_suffix() -> None:
    parsed = _parse_iso("2026-01-01T00:00:00Z")
    assert parsed is not None
    assert parsed.tzinfo is not None
    assert parsed.year == 2026


def test_parse_iso_handles_naive() -> None:
    parsed = _parse_iso("2026-01-01T00:00:00")
    assert parsed is not None
    assert parsed.tzinfo == timezone.utc


def test_parse_iso_returns_none_for_garbage() -> None:
    assert _parse_iso(None) is None
    assert _parse_iso("") is None
    assert _parse_iso("not a date") is None


def test_row_timestamp_finds_known_fields() -> None:
    row = {"created_at": "2026-01-01T00:00:00Z"}
    ts = _row_timestamp(row)
    assert ts is not None
    assert ts.year == 2026


def test_row_timestamp_returns_none_when_missing() -> None:
    assert _row_timestamp({"id": "x"}) is None


def test_row_contains_pii_detects_known_markers() -> None:
    assert _row_contains_pii({"email": "fixture-user-05@group-02.fixture.example.net"}) is True
    assert _row_contains_pii({"person": "alice"}) is True
    assert _row_contains_pii({"recipient_emails": ["fixture-user-05@group-02.fixture.example.net"]}) is True
    assert _row_contains_pii({"id": "x"}) is False


def test_tombstone_row_redacts_pii_fields() -> None:
    redacted = _tombstone_row(
        {
            "id": "1",
            "email": "fixture-user-05@group-02.fixture.example.net",
            "body": "secret",
            "person": "alice",
            "created_at": "2026-01-01T00:00:00Z",
        }
    )
    assert redacted["[EXCISED]"] is True
    assert "email" not in redacted
    assert "body" not in redacted
    assert "person" not in redacted
    assert redacted["id"] == "1"
    assert redacted["created_at"] == "2026-01-01T00:00:00Z"


def test_run_purge_skips_indefinite_retention(tmp_path: Path) -> None:
    """INDEFINITE retention → skip, never purge."""
    now = _now()
    rule = SidecarRetentionRule(
        artifact_path="journal/signals.jsonl",
        classification=DataClassification.CONFIDENTIAL,
        retention=RetentionClass.INDEFINITE,
        supports_excise=False,
    )
    report = run_purge(
        "acme",
        programs_root=tmp_path,
        now=now,
        apply=True,
        rules=(rule,),
    )
    # INDEFINITE rules are skipped, so no records are produced for them.
    assert report.records == ()
    assert report.skipped == ("journal/signals.jsonl=indefinite",)


def test_run_purge_applies_magazine_send_and_excerpt_retention(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 12, tzinfo=timezone.utc)
    programs = tmp_path / "programs"
    issue = (
        programs
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    packet = issue / "packets" / "person_a.eml"
    send_draft = issue / "send" / "issue_001.eml"
    download = issue / "browser" / "downloads" / "save.json"
    summary = issue / "browser" / "read-1" / "summary.json"
    excerpt = issue / "reply_excerpts.jsonl"
    for path in (packet, send_draft, download, summary, excerpt):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"content")
    (issue / "receipts.jsonl").write_text(
        json.dumps(
            {
                "mode": "send",
                "result": "sent",
                "observed_at": "2026-09-01T12:00:00Z",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        privacy_purge,
        "_file_birth_time",
        lambda _path: now - timedelta(days=15),
    )

    dry_run = run_purge(
        "acme",
        programs_root=programs,
        now=now,
        apply=False,
        rules=tuple(
            rule
            for rule in SIDECAR_RETENTION
            if rule.artifact_path.startswith("magazine/")
        ),
    )

    assert all(
        path.exists()
        for path in (packet, send_draft, download, summary, excerpt)
    )
    assert dry_run.total_rows_purged == 4

    applied = run_purge(
        "acme",
        programs_root=programs,
        now=now,
        apply=True,
        rules=tuple(
            rule
            for rule in SIDECAR_RETENTION
            if rule.artifact_path.startswith("magazine/")
        ),
    )

    assert applied.total_rows_purged == 4
    assert send_draft.exists()


def test_magazine_unsent_files_use_creation_age(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 12, tzinfo=timezone.utc)
    programs = tmp_path / "programs"
    packet = (
        programs
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
        / "packets"
        / "person_a.eml"
    )
    send_draft = packet.parents[1] / "send" / "issue_001.eml"
    packet.parent.mkdir(parents=True, exist_ok=True)
    packet.write_bytes(b"content")
    send_draft.parent.mkdir(parents=True, exist_ok=True)
    send_draft.write_bytes(b"content")
    monkeypatch.setattr(
        privacy_purge,
        "_file_birth_time",
        lambda _path: now - timedelta(days=89),
    )

    report = run_purge(
        "acme",
        programs_root=programs,
        now=now,
        apply=True,
        rules=tuple(
            rule
            for rule in SIDECAR_RETENTION
            if rule.artifact_path.startswith("magazine/")
        ),
    )

    assert packet.exists()
    assert send_draft.exists()
    assert report.total_rows_purged == 0


def test_magazine_pending_attempt_draft_is_never_purged(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 12, tzinfo=timezone.utc)
    programs = tmp_path / "programs"
    issue = (
        programs
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    send_draft = issue / "send" / "issue_001.eml"
    send_draft.parent.mkdir(parents=True)
    send_draft.write_bytes(b"pending draft")
    (issue / "receipts.jsonl").write_text(
        json.dumps(
            {
                "record_type": "send_attempt",
                "attempt_id": "send-pending",
                "status": "pending",
                "draft_path": "send/issue_001.eml",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        privacy_purge,
        "_file_birth_time",
        lambda _path: now - timedelta(days=500),
    )

    rule = next(
        rule
        for rule in SIDECAR_RETENTION
        if rule.artifact_path == "magazine/editions/<edition>/issues/<issue>/send/*.eml"
    )
    report = run_purge(
        "acme",
        programs_root=programs,
        now=now,
        apply=True,
        rules=(rule,),
    )

    assert send_draft.exists()
    assert report.total_rows_purged == 0


def test_pending_send_draft_handles_missing_legacy_outside_and_invalid_records(
    tmp_path: Path,
) -> None:
    issue = tmp_path / "issue_001"
    send_draft = issue / "send" / "issue_001.eml"
    send_draft.parent.mkdir(parents=True)
    send_draft.write_bytes(b"draft")

    assert privacy_purge._pending_send_draft(issue, send_draft) is False

    (issue / "receipts.jsonl").write_text(
        json.dumps(
            {
                "record_type": "send_attempt",
                "status": "pending",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert (
        privacy_purge._pending_send_draft(issue, tmp_path / "outside.eml")
        is False
    )
    assert privacy_purge._pending_send_draft(issue, send_draft) is True

    _write_jsonl(
        issue / "receipts.jsonl",
        [
            {
                "record_type": "send_attempt",
                "attempt_id": "send-invalid-path",
                "status": "pending",
                "draft_path": 42,
            }
        ],
    )
    assert privacy_purge._pending_send_draft(issue, send_draft) is True

    _write_jsonl(
        issue / "receipts.jsonl",
        [
            {
                "record_type": "send_attempt",
                "attempt_id": "send-other",
                "status": "pending",
                "draft_path": "send/other.eml",
            }
        ],
    )
    assert privacy_purge._pending_send_draft(issue, send_draft) is False


@pytest.mark.parametrize(
    ("terminal_status", "resolved_at"),
    (
        ("sent", "2026-09-01T12:00:00Z"),
        ("failed", "2026-09-01T12:00:00Z"),
    ),
)
def test_magazine_resolved_append_only_attempt_draft_expires(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    terminal_status: str,
    resolved_at: str,
) -> None:
    now = datetime(2026, 12, 12, tzinfo=timezone.utc)
    programs = tmp_path / "programs"
    issue = (
        programs
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    send_draft = issue / "send" / "issue_001.eml"
    send_draft.parent.mkdir(parents=True)
    send_draft.write_bytes(b"resolved draft")
    _write_jsonl(
        issue / "receipts.jsonl",
        [
            {
                "record_type": "send_attempt",
                "attempt_id": "send-resolved",
                "status": "pending",
                "draft_path": "send/issue_001.eml",
            },
            {
                "record_type": "send_attempt",
                "attempt_id": "send-resolved",
                "status": terminal_status,
                "draft_path": "send/issue_001.eml",
                "resolved_at": resolved_at,
            },
        ],
    )
    monkeypatch.setattr(
        privacy_purge,
        "_file_birth_time",
        lambda _path: now - timedelta(days=500),
    )

    rule = next(
        rule
        for rule in SIDECAR_RETENTION
        if rule.artifact_path == "magazine/editions/<edition>/issues/<issue>/send/*.eml"
    )
    report = run_purge(
        "acme",
        programs_root=programs,
        now=now,
        apply=True,
        rules=(rule,),
    )

    assert not send_draft.exists()
    assert report.total_rows_purged == 1


def test_magazine_corrected_draft_after_old_send_uses_draft_age(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 12, tzinfo=timezone.utc)
    programs = tmp_path / "programs"
    issue = (
        programs
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    send_draft = issue / "send" / "issue_001.eml"
    send_draft.parent.mkdir(parents=True)
    send_draft.write_bytes(b"corrected draft")
    (issue / "receipts.jsonl").write_text(
        json.dumps(
            {
                "record_type": "send_attempt",
                "attempt_id": "send-old",
                "status": "sent",
                "resolved_at": "2026-09-01T12:00:00Z",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        privacy_purge,
        "_file_birth_time",
        lambda _path: now - timedelta(days=89),
    )

    rule = next(
        rule
        for rule in SIDECAR_RETENTION
        if rule.artifact_path == "magazine/editions/<edition>/issues/<issue>/send/*.eml"
    )
    report = run_purge(
        "acme",
        programs_root=programs,
        now=now,
        apply=True,
        rules=(rule,),
    )

    assert send_draft.exists()
    assert report.total_rows_purged == 0


def test_magazine_purge_honors_selected_retention_rules(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 12, tzinfo=timezone.utc)
    programs = tmp_path / "programs"
    issue = (
        programs
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    packet = issue / "packets" / "person_a.eml"
    excerpt = issue / "reply_excerpts.jsonl"
    packet.parent.mkdir(parents=True, exist_ok=True)
    packet.write_bytes(b"packet")
    excerpt.write_bytes(b"excerpt")
    monkeypatch.setattr(
        privacy_purge,
        "_file_birth_time",
        lambda _path: now - timedelta(days=91),
    )
    excerpt_rule = next(
        rule
        for rule in SIDECAR_RETENTION
        if rule.artifact_path.endswith("reply_excerpts.jsonl")
    )

    report = run_purge(
        "acme",
        programs_root=programs,
        now=now,
        apply=True,
        rules=(excerpt_rule,),
    )

    assert packet.exists()
    assert not excerpt.exists()
    assert report.total_rows_purged == 1


def test_latest_magazine_send_ignores_non_send_and_malformed_rows(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "missing.jsonl"
    assert _latest_sent_at(missing) is None
    receipts = tmp_path / "receipts.jsonl"
    receipts.write_text(
        "\n"
        "not-json\n"
        '{"mode":"send","result":"failed","observed_at":"2026-01-01T00:00:00Z"}\n'
        '{"mode":"pin","result":"match","observed_at":"2026-01-02T00:00:00Z"}\n'
        '{"mode":"send","result":"sent","observed_at":"invalid"}\n'
        '{"mode":"send","result":"sent","observed_at":"2026-01-03T00:00:00Z"}\n'
        '{"mode":"send","result":"unknown","observed_at":"2026-01-04T00:00:00Z"}\n',
        encoding="utf-8",
    )

    assert _latest_sent_at(receipts) == datetime(
        2026, 1, 3, tzinfo=timezone.utc
    )


def test_gather_run_purge_preserves_latest_pointer_and_removes_expired_run(tmp_path: Path) -> None:
    root = tmp_path / "acme" / "runtime" / "gather_runs"
    old = root / "committed" / "old"
    current = root / "committed" / "current"
    for directory, timestamp in ((old, "2020-01-01T00:00:00+00:00"), (current, "2020-01-01T00:00:00+00:00")):
        directory.mkdir(parents=True)
        (directory / "manifest.json").write_text(json.dumps({"run_id": directory.name, "finished_at": timestamp}), encoding="utf-8")
    (root / "latest.json").write_text(json.dumps({"run_id": "current"}), encoding="utf-8")
    rule = SidecarRetentionRule("runtime/gather_runs", DataClassification.CONFIDENTIAL, RetentionClass.ONE_YEAR, False)

    report = run_purge("acme", programs_root=tmp_path, now=_now(), apply=True, rules=(rule,))

    assert report.total_rows_purged == 1
    assert not old.exists()
    assert current.exists()


def test_run_purge_dry_run_does_not_modify_files(tmp_path: Path) -> None:
    """Dry-run reports counts but does not write."""
    now = _now()
    sidecar = tmp_path / "acme" / "journal" / "signals.jsonl"
    old_rows = [
        {"id": "1", "created_at": "2020-01-01T00:00:00Z"},
        {"id": "2", "created_at": "2026-06-01T00:00:00Z"},  # recent, keep
    ]
    _write_jsonl(sidecar, old_rows)
    original = sidecar.read_bytes()

    rule = SidecarRetentionRule(
        artifact_path="journal/signals.jsonl",
        classification=DataClassification.CONFIDENTIAL,
        retention=RetentionClass.ONE_YEAR,
        supports_excise=False,
    )
    report = run_purge(
        "acme",
        programs_root=tmp_path,
        now=now,
        apply=False,
        rules=(rule,),
    )
    assert report.dry_run is True
    assert report.total_rows_purged == 1
    assert sidecar.read_bytes() == original  # unchanged


def test_run_purge_apply_removes_expired_rows(tmp_path: Path) -> None:
    """Apply mode rewrites the sidecar to drop expired rows."""
    now = _now()
    sidecar = tmp_path / "acme" / "journal" / "signals.jsonl"
    old_rows = [
        {"id": "1", "created_at": "2020-01-01T00:00:00Z"},  # expired (5y old)
        {"id": "2", "created_at": "2026-06-01T00:00:00Z"},  # keep
        {"id": "3", "created_at": "2026-05-01T00:00:00Z"},  # keep
    ]
    _write_jsonl(sidecar, old_rows)

    rule = SidecarRetentionRule(
        artifact_path="journal/signals.jsonl",
        classification=DataClassification.CONFIDENTIAL,
        retention=RetentionClass.ONE_YEAR,
        supports_excise=False,
    )
    report = run_purge(
        "acme",
        programs_root=tmp_path,
        now=now,
        apply=True,
        rules=(rule,),
    )
    assert report.dry_run is False
    assert report.total_rows_purged == 1
    remaining = [json.loads(line) for line in sidecar.read_text().splitlines() if line]
    assert [r["id"] for r in remaining] == ["2", "3"]


def test_run_purge_tombstones_pii_rows(tmp_path: Path) -> None:
    """PII rows get tombstoned (not deleted) when supports_excise=True."""
    now = _now()
    sidecar = tmp_path / "acme" / "journal" / "autonomy_audit.jsonl"
    # 2010 is 16 years before 2026 — well past SEVEN_YEARS retention
    pii_rows = [
        {"id": "1", "created_at": "2010-01-01T00:00:00Z", "email": "fixture-user-05@group-02.fixture.example.net"},
        {"id": "2", "created_at": "2010-01-01T00:00:00Z", "note": "no PII"},
    ]
    _write_jsonl(sidecar, pii_rows)

    rule = SidecarRetentionRule(
        artifact_path="journal/autonomy_audit.jsonl",
        classification=DataClassification.PII,
        retention=RetentionClass.SEVEN_YEARS,
        supports_excise=True,
    )
    report = run_purge(
        "acme",
        programs_root=tmp_path,
        now=now,
        apply=True,
        rules=(rule,),
    )
    assert report.total_rows_tombstoned == 1
    assert report.total_rows_purged == 1  # non-PII row purged
    remaining = [json.loads(line) for line in sidecar.read_text().splitlines() if line]
    assert len(remaining) == 1  # only the tombstoned PII row remains
    assert remaining[0]["[EXCISED]"] is True
    assert "email" not in remaining[0]


def test_run_purge_idempotent(tmp_path: Path) -> None:
    """Running apply twice yields the same end state."""
    now = _now()
    sidecar = tmp_path / "acme" / "journal" / "signals.jsonl"
    _write_jsonl(
        sidecar,
        [
            {"id": "1", "created_at": "2020-01-01T00:00:00Z"},
            {"id": "2", "created_at": "2026-06-01T00:00:00Z"},
        ],
    )
    rule = SidecarRetentionRule(
        artifact_path="journal/signals.jsonl",
        classification=DataClassification.CONFIDENTIAL,
        retention=RetentionClass.ONE_YEAR,
        supports_excise=False,
    )
    first = run_purge("acme", programs_root=tmp_path, now=now, apply=True, rules=(rule,))
    second = run_purge("acme", programs_root=tmp_path, now=now, apply=True, rules=(rule,))
    assert first.total_rows_purged == 1
    assert second.total_rows_purged == 0
    remaining = [json.loads(line) for line in sidecar.read_text().splitlines() if line]
    assert [r["id"] for r in remaining] == ["2"]


def test_run_purge_handles_missing_sidecar(tmp_path: Path) -> None:
    """Missing sidecar is a no-op (0 rows examined, 0 purged)."""
    now = _now()
    rule = SidecarRetentionRule(
        artifact_path="journal/signals.jsonl",
        classification=DataClassification.CONFIDENTIAL,
        retention=RetentionClass.ONE_YEAR,
        supports_excise=False,
    )
    report = run_purge("acme", programs_root=tmp_path, now=now, apply=True, rules=(rule,))
    assert len(report.records) == 1
    assert report.records[0].rows_examined == 0


def test_run_purge_handles_unresolvable_artifact_path(tmp_path: Path) -> None:
    """Rules with unresolvable placeholders (e.g. <edition>) are skipped."""
    now = _now()
    rule = SidecarRetentionRule(
        artifact_path="archive/<edition>/snapshots/issue_NNN.snapshot.json",
        classification=DataClassification.CONFIDENTIAL,
        retention=RetentionClass.ONE_YEAR,
        supports_excise=True,
    )
    report = run_purge("acme", programs_root=tmp_path, now=now, apply=True, rules=(rule,))
    assert any("unresolved" in s for s in report.skipped)


def test_run_purge_uses_all_sidcar_rules_by_default(tmp_path: Path) -> None:
    """Default rules=SIDECAR_RETENTION covers the canonical set."""
    now = _now()
    report = run_purge("acme", programs_root=tmp_path, now=now, apply=True)
    # Indefinite rules → skipped; JSONL-with-<edition> → skipped
    # but the report should still be created with skip markers
    assert isinstance(report, PurgeReport)
    assert report.dry_run is False
    # At least 1 skipped (indefinite) + 1 skipped (unresolved edition) markers expected
    assert len(report.skipped) >= 1


def test_adf_w59_new_rules_are_registered_in_sidecar_retention() -> None:
    paths = {rule.artifact_path for rule in SIDECAR_RETENTION}
    assert "runtime/tier_decisions.jsonl" in paths
    assert "_state/ai_telemetry.jsonl" in paths
    assert "runtime/run_telemetry.jsonl" in paths
    assert "_alerts/alerts.jsonl" in paths


def test_tier_decisions_purges_rows_older_than_45_days(tmp_path: Path) -> None:
    now = _now()
    path = tmp_path / "samplealpha" / "runtime" / "tier_decisions.jsonl"
    _write_jsonl(path, [
        {"recorded_at": (now - timedelta(days=50)).isoformat()},
        {"recorded_at": (now - timedelta(days=10)).isoformat()},
    ])
    rule = next(r for r in SIDECAR_RETENTION if r.artifact_path == "runtime/tier_decisions.jsonl")
    assert rule.retention == RetentionClass.FORTY_FIVE_DAYS

    report = run_purge("samplealpha", programs_root=tmp_path, now=now, apply=True, rules=(rule,))
    assert report.total_rows_purged == 1
    remaining = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    assert len(remaining) == 1


def test_alerts_eligibility_field_keeps_open_alerts_regardless_of_age(tmp_path: Path) -> None:
    """An open alert (resolved_at=None) must never purge, even if created_at
    is ancient -- ADF-W5.9's 'open-forever/90d-resolved' policy."""
    now = _now()
    path = tmp_path / "samplealpha" / "_alerts" / "alerts.jsonl"
    _write_jsonl(path, [
        {"alert_id": "a1", "created_at": (now - timedelta(days=500)).isoformat(), "resolved_at": None},
        {"alert_id": "a2", "created_at": (now - timedelta(days=500)).isoformat(), "resolved_at": (now - timedelta(days=100)).isoformat()},
        {"alert_id": "a3", "created_at": (now - timedelta(days=500)).isoformat(), "resolved_at": (now - timedelta(days=10)).isoformat()},
    ])
    rule = next(r for r in SIDECAR_RETENTION if r.artifact_path == "_alerts/alerts.jsonl")
    assert rule.eligibility_field == "resolved_at"

    report = run_purge("samplealpha", programs_root=tmp_path, now=now, apply=True, rules=(rule,))
    assert report.total_rows_purged == 1  # only a2 (resolved 100 days ago > 90d floor)
    remaining_ids = {
        json.loads(line)["alert_id"] for line in path.read_text(encoding="utf-8").splitlines() if line
    }
    assert remaining_ids == {"a1", "a3"}


def test_eligibility_field_absent_means_never_purged(tmp_path: Path) -> None:
    """A row missing the eligibility_field entirely (not just null) is also
    treated as never-eligible, not as a fallback to another timestamp field."""
    now = _now()
    path = tmp_path / "samplealpha" / "_alerts" / "alerts.jsonl"
    _write_jsonl(path, [
        {"alert_id": "a1", "created_at": (now - timedelta(days=500)).isoformat()},
    ])
    rule = next(r for r in SIDECAR_RETENTION if r.artifact_path == "_alerts/alerts.jsonl")
    report = run_purge("samplealpha", programs_root=tmp_path, now=now, apply=True, rules=(rule,))
    assert report.total_rows_purged == 0


def test_context_manifests_rule_is_registered() -> None:
    rule = next(r for r in SIDECAR_RETENTION if r.artifact_path == "runtime/context_manifests")
    assert rule.directory_glob == "*.json"
    assert rule.eligibility_field == "compiled_at"
    assert rule.retention == RetentionClass.NINETY_DAYS


def _write_manifest(path: Path, *, compiled_at: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"compiled_at": compiled_at, "context_hash": path.stem}), encoding="utf-8")


def test_context_manifests_purges_old_files_by_internal_timestamp(tmp_path: Path) -> None:
    now = _now()
    manifests_dir = tmp_path / "samplealpha" / "runtime" / "context_manifests"
    _write_manifest(manifests_dir / "old.json", compiled_at=(now - timedelta(days=100)).isoformat())
    _write_manifest(manifests_dir / "recent.json", compiled_at=(now - timedelta(days=10)).isoformat())

    rule = next(r for r in SIDECAR_RETENTION if r.artifact_path == "runtime/context_manifests")
    report = run_purge("samplealpha", programs_root=tmp_path, now=now, apply=True, rules=(rule,))

    assert report.total_rows_purged == 1
    assert not (manifests_dir / "old.json").exists()
    assert (manifests_dir / "recent.json").exists()


def test_context_manifests_dry_run_does_not_delete(tmp_path: Path) -> None:
    now = _now()
    manifests_dir = tmp_path / "samplealpha" / "runtime" / "context_manifests"
    _write_manifest(manifests_dir / "old.json", compiled_at=(now - timedelta(days=100)).isoformat())

    rule = next(r for r in SIDECAR_RETENTION if r.artifact_path == "runtime/context_manifests")
    report = run_purge("samplealpha", programs_root=tmp_path, now=now, apply=False, rules=(rule,))

    assert report.total_rows_purged == 1  # would-purge count, reported honestly
    assert (manifests_dir / "old.json").exists()  # but nothing actually deleted


def test_context_manifests_missing_directory_is_a_clean_noop(tmp_path: Path) -> None:
    rule = next(r for r in SIDECAR_RETENTION if r.artifact_path == "runtime/context_manifests")
    report = run_purge("samplealpha", programs_root=tmp_path, now=_now(), apply=True, rules=(rule,))
    assert report.total_rows_purged == 0


def test_context_manifests_malformed_json_is_skipped_not_crashed_on(tmp_path: Path) -> None:
    now = _now()
    manifests_dir = tmp_path / "samplealpha" / "runtime" / "context_manifests"
    manifests_dir.mkdir(parents=True)
    (manifests_dir / "corrupt.json").write_text("not valid json{{{", encoding="utf-8")

    rule = next(r for r in SIDECAR_RETENTION if r.artifact_path == "runtime/context_manifests")
    report = run_purge("samplealpha", programs_root=tmp_path, now=now, apply=True, rules=(rule,))
    assert report.total_rows_purged == 0
    assert (manifests_dir / "corrupt.json").exists()  # left alone, not deleted


def test_workspace_root_rule_resolves_against_shared_knowledge_root_not_program_dir(tmp_path: Path) -> None:
    # specs/people.md PPL-W1.8: <workspace_root> rules resolve against
    # get_shared_knowledge_root(programs_root), NOT programs_root/<program_id>/
    # like every other placeholder here.
    now = _now()
    programs_root = tmp_path / "programs"
    knowledge_root = tmp_path / "knowledge"
    sidecar = knowledge_root / "_journal" / "people_changes.jsonl"
    _write_jsonl(
        sidecar,
        [
            {
                "sequence": 1,
                "recorded_at": "2010-01-01T00:00:00Z",
                "entity_id": "person:1",
                "authenticated_principal": "ACME\\operator",
                "user_principal_name": "operator@example.test",
                "upn": "operator@example.test",
                "people_profiles": [{"alias": "operator"}],
            },
            {"sequence": 2, "recorded_at": "2026-06-01T00:00:00Z", "entity_id": "person:2", "authenticated_principal": "ACME\\operator"},
        ],
    )
    rule = next(r for r in SIDECAR_RETENTION if r.artifact_path == "<workspace_root>/_journal/people_changes.jsonl")

    report = run_purge("acme", programs_root=programs_root, now=now, apply=True, rules=(rule,))

    assert report.total_rows_tombstoned == 1  # PII, supports_excise=True.
    remaining = [json.loads(line) for line in sidecar.read_text().splitlines() if line]
    assert len(remaining) == 2
    assert remaining[0]["[EXCISED]"] is True
    assert {
        "authenticated_principal",
        "user_principal_name",
        "upn",
        "people_profiles",
    }.isdisjoint(remaining[0])


def test_workspace_root_rule_with_year_placeholder_is_unresolvable(tmp_path: Path) -> None:
    rule = next(
        r for r in SIDECAR_RETENTION if r.artifact_path == "<workspace_root>/_journal/archive/<year>/people_changes_<end_sequence>.jsonl"
    )
    report = run_purge("acme", programs_root=tmp_path / "programs", now=_now(), apply=False, rules=(rule,))

    assert report.total_rows_purged == 0
    assert any("unresolved" in skipped for skipped in report.skipped)


def test_purge_report_serialization(tmp_path: Path) -> None:
    """PurgeReport.to_dict() returns audit-friendly JSON-serializable shape."""
    now = _now()
    report = run_purge("acme", programs_root=tmp_path, now=now, apply=False)
    payload = report.to_dict()
    assert payload["program_id"] == "acme"
    assert payload["dry_run"] is True
    assert "records" in payload
    assert "totals" in payload
    # Round-trip through json.dumps to confirm serializability
    import json as _json

    _json.dumps(payload, default=str)
