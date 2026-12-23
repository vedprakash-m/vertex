from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import typer
import yaml

from src.commands import magazine_intake, magazine_lifecycle
from src.core.jsonl_utils import append_jsonl_lines
from src.core.magazine.intake import (
    build_intake_vetting_proposals,
    decide_intake_rows,
    import_intake_read,
    import_intake_status_result,
    intake_item_binding_state,
)
from src.core.magazine.metrics import (
    build_engagement_issue_row,
    record_metric_summary,
    resolve_metric_anchor,
)
from src.core.magazine.records import load_issue
from src.core.magazine.trend import render_engagement_trend

ANCHOR = datetime(2027, 1, 1, 12, tzinfo=UTC)
PAGE = {
    "site": "https://example.invalid",
    "list_id": "pages",
    "item_id": "101",
    "file_name": "issue-001.aspx",
}

MANUAL_PIN = {"version": "7.0", "latest_published_version": "7.0"}


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode()


def _release(*, withdrawn: bool = False) -> dict[str, object]:
    return {
        "verified": True,
        "withdrawn": withdrawn,
        "published_at": ANCHOR.isoformat(),
        "page_pin": {"identity": PAGE},
        "items": [
            {"kind": "story", "owner_entity_id": "person-a"},
            {"kind": "practice", "owner_entity_id": "person-b"},
            {"kind": "update", "row_label": "Adoptions", "owner_entity_id": "person-c"},
        ],
    }


def _summary(
    *,
    read_id: str = "metrics-1",
    observed_at: datetime = ANCHOR + timedelta(days=8),
    daily: list[dict[str, object]] | str | None = None,
) -> dict[str, object]:
    fields: dict[str, object] = {
        "page": PAGE,
        "lifetime": {"views": 99, "unique_viewers": 12, "complete": True},
        "daily": daily
        if daily is not None
        else [
            {
                "date": (ANCHOR.date() + timedelta(days=day)).isoformat(),
                "views": day - 1,
                "unique_viewers": day,
                "complete": True,
            }
            for day in range(1, 8)
        ],
        "window_aggregates": {
            "7": {"views": 21, "unique_viewers": 6, "complete": True},
            "30": None,
        },
    }
    return {
        "schema_version": "3.0",
        "read_id": read_id,
        "purpose": "metrics",
        "observed_at": observed_at.isoformat(),
        "fields": fields,
    }


def _plan(**overrides: object) -> dict[str, object]:
    plan: dict[str, object] = {
        "publication": "vertex",
        "issue": 2,
        "adoption_row_labels": ["Adoptions"],
        "prior_owner_ids": ["person-a"],
    }
    plan.update(overrides)
    return plan


def test_metrics_record_accepts_release_without_render_digest_and_is_idempotent(
    tmp_path: Path,
) -> None:
    summary = _summary()

    first = record_metric_summary(
        tmp_path,
        summary,
        release=_release(),
        plan=_plan(),
    )
    second = record_metric_summary(
        tmp_path,
        summary,
        release=_release(),
        plan=_plan(),
    )

    assert first == second
    rows = [
        json.loads(line)
        for line in (tmp_path / "metrics.jsonl").read_text().splitlines()
    ]
    assert len(rows) == len(first)
    assert all(row["schema_version"] == "3.0" for row in rows)
    assert all("render_digest" not in row for row in rows)


def test_issue_records_accept_metrics_read_without_signed_in(tmp_path: Path) -> None:
    summary = {
        "schema_version": "3.0",
        "read_id": "metrics-1",
        "purpose": "metrics",
        "pin_epoch": 1,
        "observed_at": ANCHOR.isoformat(),
        "runner": "agent",
        "calls": [],
        "summary_digest": "a" * 64,
        **_summary()["fields"],
    }
    path = (
        tmp_path
        / "program_a"
        / "magazine"
        / "editions"
        / "edition_a"
        / "issues"
        / "issue_001"
        / "browser"
        / "metrics-1"
        / "summary.json"
    )
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(summary), encoding="utf-8")

    loaded = load_issue(tmp_path / "program_a", "edition_a", 1)

    assert loaded.reads == (summary,)


def test_metrics_record_refuses_withdrawn_release_or_wrong_page(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="withdrawn"):
        record_metric_summary(
            tmp_path,
            _summary(),
            release=_release(withdrawn=True),
            plan=_plan(),
        )
    wrong_page = _summary()
    wrong_page["fields"] = {**wrong_page["fields"], "page": {**PAGE, "item_id": "999"}}
    with pytest.raises(ValueError, match="page"):
        record_metric_summary(
            tmp_path,
            wrong_page,
            release=_release(),
            plan=_plan(),
        )


def test_manual_anchor_is_fixed_at_first_pin(tmp_path: Path) -> None:
    plan = _plan(publication="manual", issue=1)
    first = {**MANUAL_PIN, "published_at": ANCHOR.isoformat(), "page": PAGE}
    later = {
        "version": "8.0", "latest_published_version": "8.0",
        "published_at": (ANCHOR + timedelta(days=2)).isoformat(),
        "page": PAGE,
    }

    assert resolve_metric_anchor(
        tmp_path, plan=plan, release=None, pin=first
    ) == ANCHOR
    assert resolve_metric_anchor(
        tmp_path, plan=plan, release=None, pin=later
    ) == ANCHOR
    with pytest.raises(ValueError, match="another page"):
        resolve_metric_anchor(
            tmp_path,
            plan=plan,
            release=None,
            pin={**first, "page": {**PAGE, "item_id": "changed"}},
        )
    with pytest.raises(ValueError, match="missing published version"):
        resolve_metric_anchor(
            tmp_path, plan=plan, release=None,
            pin={**first, "version": "0.1", "latest_published_version": None},
        )
    with pytest.raises(ValueError, match="missing published version"):
        resolve_metric_anchor(
            tmp_path / "unpublished", plan=plan, release=None,
            pin={"version": "0.1", "latest_published_version": None, "published_at": ANCHOR.isoformat(), "page": PAGE},
        )


def test_engagement_uses_latest_daily_observation_and_preserves_zero(
    tmp_path: Path,
) -> None:
    record_metric_summary(
        tmp_path,
        _summary(read_id="metrics-1"),
        release=_release(),
        plan=_plan(),
    )
    correction = _summary(
        read_id="metrics-2",
        observed_at=ANCHOR + timedelta(days=9),
        daily=[
            {
                "date": "2027-01-02",
                "views": 0,
                "unique_viewers": 0,
                "complete": True,
            },
            {
                "date": "2027-01-03",
                "views": 1,
                "unique_viewers": 1,
                "complete": False,
            },
        ],
    )
    record_metric_summary(
        tmp_path,
        correction,
        release=_release(),
        plan=_plan(),
    )

    row = build_engagement_issue_row(
        tmp_path,
        release=_release(),
        plan=_plan(items=[{"kind": "story", "owner_entity_id": "changed"}]),
        sent=True,
        withdrawn=False,
    )

    assert row["views_t7"] is None
    assert row["unique_viewers_t7"] == 6
    assert row["wins_published"] == 2
    assert row["new_authors"] == 1
    assert row["adoptions_recorded"] == 1
    assert row["publication"] == "vertex"


def test_engagement_accepts_real_zero_and_manual_counts_are_not_applicable(
    tmp_path: Path,
) -> None:
    plan = _plan(publication="manual", issue=1)
    pin = {**MANUAL_PIN, "published_at": ANCHOR.isoformat(), "page": PAGE}
    summary = _summary(
        daily=[
            {
                "date": (ANCHOR.date() + timedelta(days=day)).isoformat(),
                "views": 0,
                "unique_viewers": 0,
                "complete": True,
            }
            for day in range(1, 31)
        ],
        observed_at=ANCHOR + timedelta(days=31),
    )
    resolve_metric_anchor(tmp_path, plan=plan, release=None, pin=pin)
    record_metric_summary(tmp_path, summary, release=None, plan=plan)

    row = build_engagement_issue_row(
        tmp_path,
        release=None,
        plan=plan,
        sent=True,
        withdrawn=False,
    )

    assert row["anchor"] == ANCHOR.isoformat()
    assert row["views_t7"] == 0
    assert row["views_t30"] == 0
    assert row["wins_published"] == "n/a"
    assert row["publication"] == "manual publish"
    assert resolve_metric_anchor(
        tmp_path, plan=plan, release=None, pin=pin
    ) == ANCHOR


def test_withdrawn_engagement_row_reuses_immutable_anchor(tmp_path: Path) -> None:
    release = _release()
    record_metric_summary(
        tmp_path,
        _summary(),
        release=release,
        plan=_plan(),
    )

    row = build_engagement_issue_row(
        tmp_path,
        release=_release(withdrawn=True),
        plan=_plan(),
        sent=True,
        withdrawn=True,
    )

    assert row["withdrawn"] is True
    assert row["views_t7"] is None


def test_engagement_uses_archived_adoption_labels(tmp_path: Path) -> None:
    release = _release()
    release["adoption_row_labels"] = ["Archived label"]
    record_metric_summary(
        tmp_path,
        _summary(),
        release=release,
        plan=_plan(),
    )

    row = build_engagement_issue_row(
        tmp_path,
        release=release,
        plan=_plan(adoption_row_labels=["Adoptions"]),
        sent=True,
        withdrawn=False,
    )

    assert row["adoptions_recorded"] == 0


def test_trend_renders_deltas_unknown_zero_and_withdrawn() -> None:
    base = {
        "issue": 1,
        "publication": "manual publish",
        "anchor": ANCHOR.isoformat(),
        "views_t7": 0,
        "views_t30": 10,
        "unique_viewers_t7": None,
        "unique_viewers_t30": 5,
        "unique_viewers_lifetime": 8,
        "wins_published": "n/a",
        "new_authors": "n/a",
        "adoptions_recorded": "n/a",
        "ved_minutes": None,
        "sent": True,
        "withdrawn": False,
    }
    second = {
        **base,
        "issue": 2,
        "publication": "vertex",
        "views_t7": 4,
        "views_t30": 20,
        "unique_viewers_t7": 2,
        "unique_viewers_t30": 7,
        "wins_published": 2,
        "new_authors": 1,
        "adoptions_recorded": 1,
    }
    withdrawn = {
        **second,
        "issue": 3,
        "withdrawn": True,
        "views_t7": None,
        "views_t30": None,
        "unique_viewers_t7": None,
        "unique_viewers_t30": None,
    }
    fourth = {**second, "issue": 4, "views_t7": 6}

    rendered = render_engagement_trend((fourth, withdrawn, second, base))

    assert "(page lifetime, includes reviewers)" in rendered
    assert "| 2 |" in rendered
    assert "| 3 | withdrawn |" in rendered
    assert "4 (+4, n/a)" in rendered
    assert "20 (+10, +100%)" in rendered
    assert "6 (unknown)" in rendered
    assert "manual publish" in rendered


def _index(
    rows: list[dict[str, object]],
    *,
    read_id: str = "index-1",
    complete: bool = True,
    observed_at: datetime = ANCHOR,
) -> dict[str, object]:
    return {
        "schema_version": "3.0",
        "read_id": read_id,
        "purpose": "intake-index",
        "list_id": "11111111-1111-1111-1111-111111111111",
        "observed_at": observed_at.isoformat(),
        "signed_in": {
            "id": "operator",
            "login": "operator@example.invalid",
            "email": "operator@example.invalid",
        },
        "complete": complete,
        "count": len(rows),
        "rows": rows,
    }


def _index_row(
    item_id: str = "1",
    fingerprint: str | None = None,
    *,
    etag: str = '"1"',
) -> dict[str, object]:
    return {
        "id": item_id,
        "etag": etag,
        "modified": ANCHOR.isoformat(),
        "content_sha256": fingerprint
        or str(_content_row(item_id)["content_sha256"]),
    }


def _content_row(
    item_id: str = "1",
    *,
    restricted: str = "no",
    fingerprint: str | None = None,
) -> dict[str, object]:
    content = {
        "Title": f"Submission {item_id}",
        "Owner": "person@example.invalid",
        "Team": "One",
        "Kind": "story",
        "Problem": "Problem",
        "What changed": "Change",
        "Before and after": "After",
        "Evidence": "Evidence",
        "Try it": "Try it",
        "Restricted content": restricted,
    }
    return {
        "id": item_id,
        "etag": '"1"',
        "content": content,
        "content_sha256": fingerprint
        or hashlib.sha256(_canonical(content)).hexdigest(),
        "status": "New",
        "status_note": "",
        "issue": "",
    }


def _content(
    rows: list[dict[str, object]], *, read_id: str = "content-1"
) -> dict[str, object]:
    return {
        "schema_version": "3.0",
        "read_id": read_id,
        "purpose": "intake-content",
        "list_id": "11111111-1111-1111-1111-111111111111",
        "observed_at": ANCHOR.isoformat(),
        "rows": rows,
    }


def _status_intent(
    intake_root: Path,
    rows: Sequence[Mapping[str, object]],
    *,
    intent_id: str = "status-1",
    payload_fingerprint: str = "f" * 64,
) -> dict[str, object]:
    now = datetime.now(UTC)
    intent = {
        "schema_version": "3.0",
        "record_type": "intent",
        "operation": "intake_status",
        "intent_id": intent_id,
        "login": "operator@example.invalid",
        "os_principal": "principal",
        "payload_fingerprint": payload_fingerprint,
        "rows": list(rows),
        "issued_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=4)).isoformat(),
        "outcome": "open",
    }
    append_jsonl_lines(
        intake_root / "receipts.jsonl",
        (json.dumps(intent, sort_keys=True, separators=(",", ":")) + "\n",),
    )
    return intent


def test_intake_reads_share_javascript_python_normalization_contract(
    tmp_path: Path,
) -> None:
    script = r"""
const fs = require("fs");
const vm = require("vm");
const sandbox = {console, URL};
vm.runInNewContext(
  fs.readFileSync(process.argv[1], "utf8"),
  sandbox,
  {filename: "read_core.js"}
);
const fields = {
  Title: "<b>Synthetic</b>  win",
  Owner: [{Email: "owner@example.invalid"}],
  Team: "  Team <span>One</span> ",
  Kind: "story",
  Problem: null,
  What_x0020_changed: "Changed&nbsp;once",
  Before_x0020_and_x0020_after: "<p>Before</p><p>After</p>",
  Evidence: "  Proof ",
  Try_x0020_it: "Try it",
  Restricted_x0020_content: "no",
  Status: "New",
  Status_x0020_note: "editor only",
  Issue: "77"
};
const currentUser = {
  url_key: "current-user",
  outcome: "ok",
  code: 200,
  body: {Id: "operator", LoginName: "operator@example.invalid", Email: "operator@example.invalid"}
};
const basePlan = {
  read_id: "index-1",
  purpose: "intake-index",
  pin_epoch: 0,
  runner: "agent",
  target: {
    list_id: "11111111-1111-1111-1111-111111111111",
    columns: {
      title: "Title",
      owner: "Owner",
      team: "Team",
      kind: "Kind",
      problem: "Problem",
      what_changed: "What_x0020_changed",
      before_and_after: "Before_x0020_and_x0020_after",
      evidence: "Evidence",
      try_it: "Try_x0020_it",
      restricted_content: "Restricted_x0020_content",
      status: "Status",
      status_note: "Status_x0020_note",
      issue: "Issue"
    }
  }
};
const index = sandbox.VERTEX_READ_CORE.summarize(
  "intake-index",
  basePlan,
  [
    {
      url_key: "intake-index",
      outcome: "ok",
      code: 200,
      body: {
        value: [{
          id: "1",
          eTag: '"1"',
          lastModifiedDateTime: "2027-01-01T12:00:00Z",
          fields
        }]
      }
    },
    currentUser
  ],
  "2027-01-01T12:00:00Z"
);
const statusOnly = sandbox.VERTEX_READ_CORE.summarize(
  "intake-index",
  {...basePlan, read_id: "index-2"},
  [
    {
      url_key: "intake-index",
      outcome: "ok",
      code: 200,
      body: {
        value: [{
          id: "1",
          eTag: '"2"',
          lastModifiedDateTime: "2027-01-01T12:01:00Z",
          fields: {...fields, Status: "Accepted"}
        }]
      }
    },
    currentUser
  ],
  "2027-01-01T12:01:00Z"
);
const content = sandbox.VERTEX_READ_CORE.summarize(
  "intake-content",
  {...basePlan, read_id: "content-1", purpose: "intake-content"},
  [{
    url_key: "intake-item:1",
    outcome: "ok",
    code: 200,
    body: {id: "1", eTag: '"1"', fields}
  }],
  "2027-01-01T12:00:00Z"
);
process.stdout.write(JSON.stringify({index, statusOnly, content, rawFields: fields}));
"""
    core = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "core"
        / "magazine"
        / "templates"
        / "read_core.js"
    )
    completed = subprocess.run(
        ["node", "-e", script, str(core)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    summaries = json.loads(completed.stdout)
    index = summaries["index"]
    content = summaries["content"]

    assert index["rows"][0] == {
        "id": "1",
        "etag": '"1"',
        "modified": "2027-01-01T12:00:00Z",
        "content_sha256": content["rows"][0]["content_sha256"],
    }
    assert summaries["statusOnly"]["rows"][0]["content_sha256"] == (
        index["rows"][0]["content_sha256"]
    )
    expected_content = {
        "Title": "Synthetic win",
        "Owner": "owner@example.invalid",
        "Team": "Team One",
        "Kind": "story",
        "Problem": "",
        "What changed": "Changed once",
        "Before and after": "Before After",
        "Evidence": "Proof",
        "Try it": "Try it",
        "Restricted content": "no",
    }
    assert content["rows"][0]["content"] == expected_content
    assert "content" not in index["rows"][0]

    import_intake_read(tmp_path, index)
    imported = import_intake_read(tmp_path, content)
    assert imported["accepted_ids"] == ("1",)
    assert import_intake_read(tmp_path, summaries["statusOnly"])["changed_ids"] == ()


def test_intake_repeat_import_is_noop_and_content_change_reopens(
    tmp_path: Path,
) -> None:
    content = _content([_content_row()])
    revision_one = import_intake_read(tmp_path, _index([_index_row()]))
    assert revision_one["imported"] is True
    assert import_intake_read(tmp_path, _index([_index_row()]))["imported"] is False
    import_intake_read(tmp_path, content)
    decide_intake_rows(
        tmp_path,
        ({"id": "1", "decision": "Accepted", "reasoning": "ok", "note": "accepted"},),
        login={"login": "operator@example.invalid", "id": "operator"},
        decided_at=ANCHOR + timedelta(minutes=1),
    )

    changed_row = _content_row()
    changed_row["content"] = {
        **changed_row["content"],
        "What changed": "A contributor edited this.",
    }
    changed_row["content_sha256"] = hashlib.sha256(
        _canonical(changed_row["content"])
    ).hexdigest()
    import_intake_read(
        tmp_path,
        _index(
            [_index_row(
                etag='"2"',
                fingerprint=changed_row["content_sha256"],
            )],
            read_id="index-2",
        ),
    )
    changed = _content([changed_row], read_id="content-2")

    import_intake_read(tmp_path, changed)

    proposals = build_intake_vetting_proposals(tmp_path)
    assert proposals[0]["reopened"] is True
    assert proposals[0]["id"] == "1"
    assert proposals[0]["etag"] == '"2"'
    assert intake_item_binding_state(tmp_path, "list", ("1",))["blocked"] is True


def test_intake_status_only_etag_change_does_not_reopen(tmp_path: Path) -> None:
    import_intake_read(tmp_path, _index([_index_row()]))
    import_intake_read(tmp_path, _content([_content_row()]))
    decide_intake_rows(
        tmp_path,
        ({"id": "1", "decision": "Accepted", "note": "accepted"},),
        login={"login": "operator@example.invalid", "id": "operator"},
        decided_at=ANCHOR,
    )
    state = import_intake_read(
        tmp_path,
        _index([_index_row(etag='"2"')], read_id="index-2"),
    )

    assert state["changed_ids"] == ()
    assert build_intake_vetting_proposals(tmp_path) == ()


def test_intake_binding_blocks_incomplete_over_cap_missing_and_lost_list(
    tmp_path: Path,
) -> None:
    import_intake_read(tmp_path, _index([_index_row()], complete=False))
    state = intake_item_binding_state(tmp_path, "list", ("1",))
    assert state["blocked"] is True
    assert "incomplete" in state["blockers"]

    with pytest.raises(ValueError, match="500"):
        import_intake_read(
            tmp_path,
            _index(
                [_index_row(str(i)) for i in range(501)],
                read_id="index-over-cap",
            ),
        )
    assert "refused" in intake_item_binding_state(
        tmp_path, "list", ("1",)
    )["blockers"]

    import_intake_read(
        tmp_path,
        _index([_index_row("1")], read_id="index-3", observed_at=ANCHOR + timedelta(hours=1)),
    )
    import_intake_read(tmp_path, _content([_content_row()], read_id="content-2"))
    missing = intake_item_binding_state(tmp_path, "list", ("2",))
    assert missing["blocked"] is True
    assert "missing" in missing["blockers"]
    assert intake_item_binding_state(tmp_path, "email", ("2",)) == {
        "blocked": False,
        "blockers": (),
        "complete": True,
        "fresh": True,
        "missing_ids": (),
        "changed_ids": (),
    }
    lost = intake_item_binding_state(tmp_path, "list", ("1",))
    assert "changed" in lost["blockers"]


@pytest.mark.parametrize("decision", ["Accepted", "Needs info", "Declined", "Published"])
def test_intake_restricted_rows_cannot_be_accepted(tmp_path: Path, decision: str) -> None:
    import_intake_read(tmp_path, _index([_index_row()]))
    import_intake_read(tmp_path, _content([_content_row(restricted="yes")]))
    if decision == "Accepted":
        with pytest.raises(ValueError, match="Restricted"):
            decide_intake_rows(
                tmp_path,
                ({"id": "1", "decision": decision},),
                login={"login": "operator@example.invalid"},
                decided_at=ANCHOR,
            )
    else:
        if decision == "Published":
            with pytest.raises(ValueError, match="decision"):
                decide_intake_rows(
                    tmp_path,
                    ({"id": "1", "decision": decision},),
                    login={"login": "operator@example.invalid"},
                    decided_at=ANCHOR,
                )
        else:
            decide_intake_rows(
                tmp_path,
                ({"id": "1", "decision": decision, "note": "safe"},),
                login={"login": "operator@example.invalid"},
                decided_at=ANCHOR,
            )


def test_intake_status_result_closes_only_successful_rows(tmp_path: Path) -> None:
    import_intake_read(tmp_path, _index([_index_row("1"), _index_row("2")]))
    import_intake_read(
        tmp_path,
        _content([_content_row("1"), _content_row("2")], read_id="content-1"),
    )
    decide_intake_rows(
        tmp_path,
        (
            {"id": "1", "decision": "Accepted", "note": "accepted"},
            {"id": "2", "decision": "Accepted", "note": "accepted"},
        ),
        login={"login": "operator@example.invalid"},
        decided_at=ANCHOR,
    )

    intent_rows = [
        {"id": "1", "etag": '"1"', "decision": "Accepted"},
        {"id": "2", "etag": '"1"', "decision": "Accepted"},
    ]
    _status_intent(tmp_path, intent_rows)
    closed = import_intake_status_result(
        tmp_path,
        {
            "schema_version": "3.0",
            "intent_id": "status-1",
            "payload_fingerprint": "f" * 64,
            "rows": [
                {"id": "1", "etag": '"1"', "outcome": "closed", "code": 204},
                {"id": "2", "etag": '"1"', "outcome": "pending", "code": 412},
            ],
        },
    )

    assert closed == ({"id": "1", "outcome": "closed"},)
    decision_one = yaml.safe_load(
        (tmp_path / "1" / "decision.yaml").read_text()
    )
    decision_two = yaml.safe_load(
        (tmp_path / "2" / "decision.yaml").read_text()
    )
    assert decision_one["status_applied_at"]
    assert "status_applied_at" not in decision_two

    duplicate = import_intake_status_result(
        tmp_path,
        {
            "schema_version": "3.0",
            "intent_id": "status-1",
            "payload_fingerprint": "f" * 64,
            "rows": [
                {"id": "1", "etag": '"1"', "outcome": "closed", "code": 204},
                {"id": "2", "etag": '"1"', "outcome": "pending", "code": 412},
            ],
        },
    )
    assert duplicate == closed
    retry = import_intake_status_result(
        tmp_path,
        {
            "schema_version": "3.0",
            "intent_id": "status-1",
            "payload_fingerprint": "f" * 64,
            "rows": [
                {"id": "1", "etag": '"1"', "outcome": "pending", "code": 412},
                {"id": "2", "etag": '"1"', "outcome": "closed", "code": 204},
            ],
        },
    )
    assert retry == ({"id": "2", "outcome": "closed"},)
    with pytest.raises(ValueError, match="does not match"):
        import_intake_status_result(
            tmp_path,
            {
                "schema_version": "3.0",
                "intent_id": "status-1",
                "payload_fingerprint": "e" * 64,
                "rows": [{"id": "2", "outcome": "closed", "code": 204, "etag": '"1"'}],
            },
        )


def test_sent_intake_status_uses_only_current_bound_accepted_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = tmp_path / "acme"
    edition_root = program_root / "magazine" / "editions" / "wins"
    edition_root.mkdir(parents=True)
    list_id = "11111111-1111-1111-1111-111111111111"
    config = {
        "enabled": True,
        "site": "https://example.invalid",
        "list_id": list_id,
        "columns": {
            "status": "Status",
            "status_note": "Status_x0020_note",
            "issue": "Issue",
        },
    }
    (edition_root / "edition.yaml").write_text(
        yaml.safe_dump({"intake": config}),
        encoding="utf-8",
    )
    intake_root = program_root / "magazine" / "intake" / list_id
    first = _content_row("1")
    unrelated = _content_row("2")
    import_intake_read(
        intake_root,
        _index([_index_row("1"), _index_row("2")]),
    )
    import_intake_read(intake_root, _content([first, unrelated]))
    decide_intake_rows(
        intake_root,
        (
            {"id": "1", "decision": "Accepted", "note": "included"},
            {"id": "2", "decision": "Accepted", "note": "unrelated"},
        ),
        login={"login": "operator@example.invalid"},
        decided_at=ANCHOR,
    )
    import_intake_read(
        intake_root,
        _index(
            [_index_row("1", etag='"2"'), _index_row("2")],
            read_id="index-status",
        ),
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "capture_operator_identity",
        lambda *_args, **_kwargs: SimpleNamespace(principal="operator"),
    )

    plan = {
        "intake": "list",
        "slots": {
            "featured": ["itm-intake-1"],
            "local": ["itm-editorial-9"],
        },
    }
    first_script = magazine_lifecycle._prepare_sent_intake_status(
        program_root,
        "wins",
        77,
        plan,
    )
    assert first_script is not None
    assert (
        magazine_lifecycle._prepare_sent_intake_status(
            program_root,
            "wins",
            77,
            plan,
        )
        == first_script
    )

    intents = [
        row
        for row in (
            json.loads(line)
            for line in (intake_root / "receipts.jsonl").read_text().splitlines()
        )
        if row.get("operation") == "intake_status"
    ]
    assert len(intents) == 1
    assert intents[0]["rows"] == [
        {
            "id": "1",
            "etag": '"2"',
            "decision": "Published",
            "status_note": "included",
            "issue": "77",
        }
    ]
    receipt_rows = [
        json.loads(line)
        for line in (intake_root / "receipts.jsonl").read_text().splitlines()
    ]
    receipt_rows[-1]["expires_at"] = "2000-01-01T00:00:00+00:00"
    (intake_root / "receipts.jsonl").write_text(
        "\n".join(json.dumps(row, sort_keys=True) for row in receipt_rows) + "\n",
        encoding="utf-8",
    )
    retry_script = magazine_lifecycle._prepare_sent_intake_status(
        program_root,
        "wins",
        77,
        plan,
    )
    assert retry_script is not None
    assert retry_script != first_script
    intents = [
        json.loads(line)
        for line in (intake_root / "receipts.jsonl").read_text().splitlines()
        if json.loads(line).get("operation") == "intake_status"
    ]
    assert len(intents) == 2
    import_intake_status_result(
        intake_root,
        {
            "schema_version": "3.0",
            "intent_id": intents[-1]["intent_id"],
            "payload_fingerprint": intents[-1]["payload_fingerprint"],
            "rows": [
                {
                    "id": "1",
                    "etag": '"2"',
                    "outcome": "closed",
                    "code": 204,
                }
            ],
        },
    )
    assert (
        magazine_lifecycle._prepare_sent_intake_status(
            program_root,
            "wins",
            77,
            plan,
        )
        is None
    )

    with pytest.raises(ValueError, match="slots"):
        magazine_lifecycle._prepare_sent_intake_status(
            program_root,
            "wins",
            77,
            {"intake": "list", "slots": []},
        )
    index_path = intake_root / "index.json"
    original_index = json.loads(index_path.read_text())
    index_path.write_text(
        json.dumps({**original_index, "rows": {}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="index rows"):
        magazine_lifecycle._prepare_sent_intake_status(
            program_root,
            "wins",
            77,
            plan,
        )
    index_path.write_text(json.dumps(original_index), encoding="utf-8")
    with pytest.raises(ValueError, match="no decision"):
        magazine_lifecycle._prepare_sent_intake_status(
            program_root,
            "wins",
            77,
            {"intake": "list", "slots": {"featured": ["itm-intake-missing"]}},
        )
    unrelated_decision_path = intake_root / "2" / "decision.yaml"
    unrelated_decision = yaml.safe_load(unrelated_decision_path.read_text())
    unrelated_decision["decision"] = "Needs info"
    unrelated_decision_path.write_text(
        yaml.safe_dump(unrelated_decision, sort_keys=False),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="not currently accepted"):
        magazine_lifecycle._prepare_sent_intake_status(
            program_root,
            "wins",
            77,
            {"intake": "list", "slots": {"featured": ["itm-intake-2"]}},
        )

    changed = _content_row("1")
    changed["content"] = {
        **changed["content"],
        "Evidence": "Contributor changed the proof.",
    }
    changed["content_sha256"] = hashlib.sha256(
        _canonical(changed["content"])
    ).hexdigest()
    import_intake_read(
        intake_root,
        _index(
            [
                _index_row(
                    "1",
                    fingerprint=str(changed["content_sha256"]),
                    etag='"2"',
                ),
                _index_row("2"),
            ],
            read_id="index-2",
        ),
    )
    import_intake_read(
        intake_root,
        _content([changed], read_id="content-2"),
    )
    with pytest.raises(ValueError, match="stale"):
        magazine_lifecycle._prepare_sent_intake_status(
            program_root,
            "wins",
            77,
            plan,
        )


def test_sent_intake_status_partial_result_retries_only_outstanding_row(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_root = tmp_path / "acme"
    edition_root = program_root / "magazine" / "editions" / "wins"
    edition_root.mkdir(parents=True)
    list_id = "11111111-1111-1111-1111-111111111111"
    config = {
        "enabled": True,
        "site": "https://example.invalid",
        "list_id": list_id,
        "columns": {
            "status": "Status",
            "status_note": "StatusNote",
            "issue": "Issue",
        },
    }
    (edition_root / "edition.yaml").write_text(
        yaml.safe_dump({"intake": config}),
        encoding="utf-8",
    )
    intake_root = program_root / "magazine" / "intake" / list_id
    first = _content_row("1")
    second = _content_row("2")
    import_intake_read(
        intake_root,
        _index([_index_row("1"), _index_row("2")]),
    )
    import_intake_read(intake_root, _content([first, second]))
    decide_intake_rows(
        intake_root,
        (
            {"id": "1", "decision": "Accepted", "note": "first"},
            {"id": "2", "decision": "Accepted", "note": "second"},
        ),
        login={"login": "operator@example.invalid"},
        decided_at=ANCHOR,
    )
    monkeypatch.setattr(
        magazine_lifecycle,
        "capture_operator_identity",
        lambda *_args, **_kwargs: SimpleNamespace(principal="operator"),
    )
    plan = {
        "intake": "list",
        "slots": {"featured": ["itm-intake-1", "itm-intake-2"]},
    }
    initial_script = magazine_lifecycle._prepare_sent_intake_status(
        program_root,
        "wins",
        77,
        plan,
    )
    initial_intent = next(
        json.loads(line)
        for line in (intake_root / "receipts.jsonl").read_text().splitlines()
        if json.loads(line).get("operation") == "intake_status"
    )
    import_intake_status_result(
        intake_root,
        {
            "schema_version": "3.0",
            "intent_id": initial_intent["intent_id"],
            "payload_fingerprint": initial_intent["payload_fingerprint"],
            "rows": [
                {
                    "id": "1",
                    "etag": '"1"',
                    "outcome": "closed",
                    "code": 204,
                },
                {
                    "id": "2",
                    "etag": '"1"',
                    "outcome": "pending",
                    "code": 412,
                },
            ],
        },
    )
    with pytest.raises(ValueError, match="fresh intake index"):
        magazine_lifecycle._prepare_sent_intake_status(
            program_root,
            "wins",
            77,
            plan,
        )
    import_intake_read(
        intake_root,
        _index(
            [
                _index_row("1", etag='"3"'),
                _index_row("2", etag='"3"'),
            ],
            read_id="index-after-412",
        ),
    )

    retry_script = magazine_lifecycle._prepare_sent_intake_status(
        program_root,
        "wins",
        77,
        plan,
    )
    assert retry_script is not None
    assert retry_script != initial_script
    intents = [
        json.loads(line)
        for line in (intake_root / "receipts.jsonl").read_text().splitlines()
        if json.loads(line).get("operation") == "intake_status"
    ]
    assert intents[-1]["rows"] == [
        {
            "id": "2",
            "etag": '"3"',
            "decision": "Published",
            "status_note": "second",
            "issue": "77",
        }
    ]
    assert (
        magazine_lifecycle._prepare_sent_intake_status(
            program_root,
            "wins",
            77,
            plan,
        )
        == retry_script
    )
    import_intake_status_result(
        intake_root,
        {
            "schema_version": "3.0",
            "intent_id": intents[-1]["intent_id"],
            "payload_fingerprint": intents[-1]["payload_fingerprint"],
            "rows": [
                {
                    "id": "2",
                    "etag": '"3"',
                    "outcome": "closed",
                    "code": 204,
                }
            ],
        },
    )
    assert (
        magazine_lifecycle._prepare_sent_intake_status(
            program_root,
            "wins",
            77,
            plan,
        )
        is None
    )


def test_intake_content_rejects_mismatch_only_refuses_large_reads_and_large_index_rows(
    tmp_path: Path,
) -> None:
    mismatched = _content_row(fingerprint="b" * 64)
    mismatched["id"] = "bad"
    valid = _content_row("2")
    result = import_intake_read(tmp_path, _content([mismatched, valid]))
    assert result["rejected_ids"] == ("bad",)
    assert (tmp_path / "2").is_dir()
    assert not (tmp_path / "bad").exists()

    with pytest.raises(ValueError, match="15"):
        import_intake_read(
            tmp_path,
            _content(
                [_content_row(str(i)) for i in range(16)],
                read_id="content-over-cap",
            ),
        )
    oversized = _index_row()
    oversized["etag"] = '"' + ("a" * 220) + '"'
    with pytest.raises(ValueError, match="200"):
        import_intake_read(
            tmp_path,
            _index([oversized], read_id="index-oversized"),
        )


@pytest.mark.parametrize(
    ("mutator", "message"),
    [
        (lambda summary: summary.update(schema_version="2.0"), "schema_version"),
        (lambda summary: summary.update(purpose="publish"), "purpose"),
        (
            lambda summary: summary["fields"].update(lifetime="invalid"),
            "Unsupported",
        ),
        (
            lambda summary: summary["fields"].update(lifetime=1),
            "lifetime",
        ),
        (
            lambda summary: summary["fields"].update(daily=[1]),
            "daily row",
        ),
        (
            lambda summary: summary["fields"].update(daily=1),
            "daily must",
        ),
        (
            lambda summary: summary["fields"].update(window_aggregates=1),
            "window_aggregates",
        ),
        (
            lambda summary: summary["fields"].update(
                lifetime={"views": -1, "unique_viewers": 1, "complete": True}
            ),
            "integer",
        ),
        (
            lambda summary: summary["fields"].update(
                lifetime={"views": 1, "unique_viewers": 1, "complete": "yes"}
            ),
            "boolean",
        ),
        (
            lambda summary: summary["fields"].update(
                lifetime={"views": 1.5, "unique_viewers": 1, "complete": True}
            ),
            "integer",
        ),
        (
            lambda summary: summary["fields"].update(
                lifetime={"views": 1, "unique_viewers": "2", "complete": True}
            ),
            "integer",
        ),
        (
            lambda summary: summary["fields"].update(
                lifetime={"views": True, "unique_viewers": 1, "complete": True}
            ),
            "integer",
        ),
    ],
)
def test_metrics_reject_invalid_summary_shapes(
    tmp_path: Path,
    mutator,
    message: str,
) -> None:
    summary = _summary()
    mutator(summary)
    with pytest.raises(ValueError, match=message):
        record_metric_summary(
            tmp_path,
            summary,
            release=_release(),
            plan=_plan(),
        )


def test_metrics_rejects_unpinned_manual_duplicate_mismatch_and_early_read(
    tmp_path: Path,
) -> None:
    manual = _plan(publication="manual", issue=1)
    with pytest.raises(ValueError, match="retained first pin"):
        record_metric_summary(tmp_path, _summary(), release=None, plan=manual)
    resolve_metric_anchor(
        tmp_path,
        plan=manual,
        release=None,
        pin={**MANUAL_PIN, "published_at": ANCHOR.isoformat(), "page": PAGE},
    )
    with pytest.raises(ValueError, match="precedes"):
        record_metric_summary(
            tmp_path,
            _summary(observed_at=ANCHOR - timedelta(minutes=1)),
            release=None,
            plan=manual,
        )
    path = tmp_path / "duplicate"
    first = _summary()
    record_metric_summary(path, first, release=_release(), plan=_plan())
    changed = _summary()
    changed["fields"]["daily"][0]["views"] = 999
    with pytest.raises(ValueError, match="different metrics"):
        record_metric_summary(
            path,
            changed,
            release=_release(),
            plan=_plan(),
        )


def test_metrics_refuses_invalid_bindings_release_items_and_legacy_rows(
    tmp_path: Path,
) -> None:
    for release, plan, message in (
        (None, _plan(), "verified release"),
        ({**_release(), "verified": False}, _plan(), "verified release"),
        (_release(), _plan(publication="other"), "manual or vertex"),
        (_release(), _plan(publication="manual"), "cannot bind"),
    ):
        with pytest.raises(ValueError, match=message):
            record_metric_summary(tmp_path, _summary(), release=release, plan=plan)
    unverified = _release()
    del unverified["verified"]
    with pytest.raises(ValueError, match="verified release"):
        record_metric_summary(
            tmp_path,
            _summary(),
            release=unverified,
            plan=_plan(),
        )
    no_pin = _release()
    del no_pin["page_pin"]
    with pytest.raises(ValueError, match="page pin"):
        record_metric_summary(
            tmp_path,
            _summary(),
            release=no_pin,
            plan=_plan(),
        )
    (tmp_path / "metric_anchor.json").write_text(
        json.dumps({
            "schema_version": "3.0",
            "published_at": ANCHOR.isoformat(),
        }),
        encoding="utf-8",
    )
    (tmp_path / "metrics.jsonl").write_text(
        '{"schema_version":"2.0","day":"2027-01-02"}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Pre-v3"):
        build_engagement_issue_row(
            tmp_path,
            release=_release(),
            plan=_plan(),
            sent=True,
            withdrawn=False,
        )

    release = _release()
    release["items"] = "invalid"
    items_root = tmp_path / "items"
    resolve_metric_anchor(
        items_root,
        plan=_plan(),
        release=release,
        pin={**_summary(), "page": PAGE},
    )
    with pytest.raises(ValueError, match="array"):
        build_engagement_issue_row(
            items_root,
            release=release,
            plan=_plan(),
            sent=True,
            withdrawn=False,
        )


def test_rewrite_engagement_trend_is_durable(tmp_path: Path) -> None:
    from src.core.magazine.trend import rewrite_engagement_trend

    rows = ({
        "issue": 1,
        "publication": "manual publish",
        "anchor": ANCHOR.isoformat(),
        "sent": True,
        "withdrawn": False,
    },)

    path = rewrite_engagement_trend(tmp_path / "engagement.md", rows)

    assert path.read_text() == render_engagement_trend(rows)


@pytest.mark.parametrize(
    ("summary", "message"),
    [
        ({"schema_version": "2.0"}, "schema_version"),
        ({"schema_version": "3.0", "read_id": "x", "purpose": "other"}, "purpose"),
        (
            {
                "schema_version": "3.0",
                "read_id": "x",
                "purpose": "intake-index",
                "list_id": "list",
                "observed_at": ANCHOR.isoformat(),
                "rows": "bad",
                "complete": True,
                "count": 0,
            },
            "array",
        ),
        (
            {
                **_index([], read_id="invalid-index"),
                "complete": "yes",
            },
            "boolean",
        ),
        (
            {
                **_index([], read_id="invalid-count"),
                "count": 1,
            },
            "count",
        ),
    ],
)
def test_intake_import_rejects_invalid_read_shapes(
    tmp_path: Path,
    summary: Mapping[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        import_intake_read(tmp_path, summary)


def test_intake_validates_duplicate_read_and_content_fields(tmp_path: Path) -> None:
    original = _index([_index_row()])
    import_intake_read(tmp_path, original)
    with pytest.raises(ValueError, match="different bytes"):
        import_intake_read(
            tmp_path,
            _index([_index_row(etag='"2"')]),
        )
    with pytest.raises(ValueError, match="array"):
        import_intake_read(
            tmp_path,
            {
                **_content([], read_id="bad-content"),
                "rows": "bad",
            },
        )


def test_intake_decision_and_status_validation(tmp_path: Path) -> None:
    def prepare(name: str) -> Path:
        root = tmp_path / name
        import_intake_read(root, _index([_index_row("1")]))
        import_intake_read(root, _content([_content_row("1")]))
        return root

    with pytest.raises(ValueError, match="no undecided"):
        decide_intake_rows(
            prepare("missing"),
            ({"id": "missing", "decision": "Accepted"},),
            login={"login": "operator@example.invalid"},
            decided_at=ANCHOR,
        )
    with pytest.raises(ValueError, match="Duplicate"):
        decide_intake_rows(
            prepare("duplicate"),
            (
                {"id": "1", "decision": "Accepted"},
                {"id": "1", "decision": "Accepted"},
            ),
            login={"login": "operator@example.invalid"},
            decided_at=ANCHOR,
        )
    with pytest.raises(ValueError, match="Invalid intake decision"):
        decide_intake_rows(
            prepare("outcome"),
            ({"id": "1", "decision": "Published"},),
            login={"login": "operator@example.invalid"},
            decided_at=ANCHOR,
        )
    with pytest.raises(ValueError, match="reasoning and note"):
        decide_intake_rows(
            prepare("note"),
            ({"id": "1", "decision": "Needs info", "note": 1},),
            login={"login": "operator@example.invalid"},
            decided_at=ANCHOR,
        )
    with pytest.raises(ValueError, match="schema_version"):
        import_intake_status_result(prepare("schema"), {"schema_version": "2.0"})
    with pytest.raises(ValueError, match="No intake-status intent"):
        import_intake_status_result(
            prepare("unissued"),
            {
                "schema_version": "3.0",
                "intent_id": "x",
                "payload_fingerprint": "f" * 64,
                "rows": [],
            },
        )
    with pytest.raises(ValueError, match="rows"):
        rows_root = prepare("rows")
        _status_intent(
            rows_root,
            [{"id": "1", "etag": '"1"'}],
            intent_id="x",
        )
        import_intake_status_result(
            rows_root,
            {
                "schema_version": "3.0",
                "intent_id": "x",
                "payload_fingerprint": "f" * 64,
                "rows": "bad",
            },
        )
    with pytest.raises(ValueError, match="outcome"):
        outcome_root = prepare("status-outcome")
        _status_intent(
            outcome_root,
            [{"id": "1", "etag": '"1"'}],
            intent_id="x",
        )
        import_intake_status_result(
            outcome_root,
            {
                "schema_version": "3.0",
                "intent_id": "x",
                "payload_fingerprint": "f" * 64,
                "rows": [{"id": "1", "etag": '"1"', "outcome": "failed"}],
            },
        )
    with pytest.raises(ValueError, match="code"):
        code_root = prepare("status-code")
        _status_intent(
            code_root,
            [{"id": "1", "etag": '"1"'}],
            intent_id="x",
        )
        import_intake_status_result(
            code_root,
            {
                "schema_version": "3.0",
                "intent_id": "x",
                "payload_fingerprint": "f" * 64,
                "rows": [{
                    "id": "1",
                    "etag": '"1"',
                    "outcome": "closed",
                    "code": True,
                }],
            },
        )
    with pytest.raises(ValueError, match="no intake decision"):
        no_decision_root = prepare("no-decision")
        _status_intent(
            no_decision_root,
            [{"id": "1", "etag": '"1"'}],
            intent_id="x",
        )
        import_intake_status_result(
            no_decision_root,
            {
                "schema_version": "3.0",
                "intent_id": "x",
                "payload_fingerprint": "f" * 64,
                "rows": [{
                    "id": "1",
                    "etag": '"1"',
                    "outcome": "closed",
                    "code": 204,
                }],
            },
        )


def test_intake_binding_state_rejects_unknown_mode_and_stale_index(
    tmp_path: Path,
) -> None:
    assert build_intake_vetting_proposals(tmp_path / "missing") == ()
    assert intake_item_binding_state(tmp_path, "list", ("1",))["blockers"] == (
        "unavailable",
    )
    with pytest.raises(ValueError, match="list, email or none"):
        intake_item_binding_state(tmp_path, "unknown", ())
    import_intake_read(
        tmp_path,
        _index(
            [_index_row()],
            read_id="stale-index",
            observed_at=datetime(2020, 1, 1, tzinfo=UTC),
        ),
    )
    assert "stale" in intake_item_binding_state(
        tmp_path, "list", ("1",)
    )["blockers"]
    index_path = tmp_path / "index.json"
    index = json.loads(index_path.read_text())
    index["rows"] = "bad"
    index_path.write_text(json.dumps(index), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid"):
        intake_item_binding_state(tmp_path, "list", ("1",))


def _program_context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Path, str]:
    programs_root = tmp_path / "programs"
    monkeypatch.setattr(magazine_intake, "PROGRAMS_ROOT", programs_root)
    list_id = "11111111-1111-1111-1111-111111111111"
    edition_root = (
        programs_root / "acme" / "magazine" / "editions" / "acme_wins"
    )
    edition_root.mkdir(parents=True)
    payload = yaml.safe_load(
        (
            Path(__file__).resolve().parents[1]
            / "fixtures"
            / "magazine"
            / "acme"
            / "magazine"
            / "editions"
            / "acme_wins"
            / "edition.yaml"
        ).read_text(encoding="utf-8")
    )
    payload["intake"] = {
        "enabled": True,
        "site": "https://example.invalid",
        "list_id": list_id,
        "columns": {
            "status": "Status",
            "status_note": "StatusNote",
            "issue": "Issue",
        },
    }
    payload["magazine"] = {
        "downloads_dir": str(tmp_path / "downloads"),
    }
    (edition_root / "edition.yaml").write_text(
        yaml.safe_dump(payload, sort_keys=False),
        encoding="utf-8",
    )
    return programs_root / "acme" / "magazine" / "intake" / list_id, list_id


def test_intake_command_imports_read_and_status_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    intake_root, _list_id = _program_context(tmp_path, monkeypatch)
    summary_dir = intake_root / "reads" / "read-1"
    summary_dir.mkdir(parents=True)
    (summary_dir / "summary.json").write_text(
        json.dumps(_index([_index_row()], read_id="read-1")),
        encoding="utf-8",
    )

    magazine_intake.intake_import(
        "acme", "acme_wins", read_id="read-1"
    )

    import_intake_read(intake_root, _content([_content_row()]))
    status_rows = decide_intake_rows(
        intake_root,
        ({"id": "1", "decision": "Accepted", "note": "accepted"},),
        login={"login": "operator@example.invalid"},
        decided_at=ANCHOR,
    )
    magazine_intake.write_intake_status_script(
        intake_root,
        config={
            "site": "https://example.invalid",
            "list_id": "11111111-1111-1111-1111-111111111111",
            "columns": {
                "status": "Status",
                "status_note": "StatusNote",
                "issue": "Issue",
            },
        },
        rows=status_rows,
        intent_id="status-1",
        login="operator@example.invalid",
        os_principal="principal",
    )
    receipts = [
        json.loads(line)
        for line in (intake_root / "receipts.jsonl").read_text().splitlines()
    ]
    status_intent = next(
        row
        for row in receipts
        if row.get("operation") == "intake_status"
    )
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    result_path = downloads / "vertex-intake-status-1.json"
    result_path.write_text(
        json.dumps({
            "schema_version": "3.0",
            "intent_id": "status-1",
            "payload_fingerprint": status_intent["payload_fingerprint"],
            "rows": [{
                "id": "1",
                "etag": '"1"',
                "outcome": "closed",
                "code": 204,
            }],
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "src.core.magazine.reads.find_download",
        lambda **_kwargs: result_path,
    )
    magazine_intake.intake_import(
        "acme",
        "acme_wins",
        status_result=True,
        intent_id="status-1",
    )
    assert not result_path.exists()
    with pytest.raises(typer.BadParameter, match="--intent"):
        magazine_intake.intake_import(
            "acme",
            "acme_wins",
            status_result=True,
            read_id="read-1",
        )


def test_metrics_command_records_summary_and_refuses_invalid_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _program_context(tmp_path, monkeypatch)
    with pytest.raises(typer.BadParameter, match="requires --file"):
        magazine_intake.metrics_command("acme", "acme_wins", 2)

    invalid_path = tmp_path / "invalid-metrics.json"
    invalid_path.write_text(json.dumps(_summary()), encoding="utf-8")
    with pytest.raises(typer.BadParameter, match="plan and release"):
        magazine_intake.metrics_command(
            "acme",
            "acme_wins",
            2,
            file=invalid_path,
        )

    summary_path = tmp_path / "metrics.json"
    summary_path.write_text(
        json.dumps({
            **_summary(),
            "plan": _plan(),
            "release": _release(),
        }),
        encoding="utf-8",
    )
    magazine_intake.metrics_command(
        "acme",
        "acme_wins",
        2,
        file=summary_path,
    )

    assert capsys.readouterr().out == "metrics rows=9 issue=2\n"
    issue_root = (
        magazine_intake.PROGRAMS_ROOT
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_002"
    )
    assert (issue_root / "metrics.jsonl").is_file()
    assert (issue_root / "engagement.json").is_file()
    magazine_intake.trend_command("acme", "acme_wins", 2)
    engagement = (
        issue_root.parents[1] / "engagement.md"
    )
    assert "| 2 |" in engagement.read_text(encoding="utf-8")


def test_intake_command_validation_helpers(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(typer.BadParameter, match="invalid"):
        magazine_intake._artifact_id("invalid/")
    with pytest.raises(ValueError, match="non-empty"):
        magazine_intake._text(None, "field")
    with pytest.raises(ValueError, match="object"):
        magazine_intake._mapping([], "field")
    with pytest.raises(ValueError, match="sequence"):
        magazine_intake._sequence("invalid")

    monkeypatch.setattr(
        sys,
        "stdin",
        SimpleNamespace(isatty=lambda: True),
    )
    monkeypatch.setattr(
        sys,
        "stdout",
        SimpleNamespace(isatty=lambda: True),
    )
    assert magazine_intake._process_is_tty()


def test_trend_command_requires_recorded_metrics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _program_context(tmp_path, monkeypatch)
    with pytest.raises(typer.BadParameter, match="previously recorded metrics"):
        magazine_intake.trend_command("acme", "acme_wins", 2)


def test_intake_command_proposes_and_generates_human_status_script(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    intake_root, _list_id = _program_context(tmp_path, monkeypatch)
    import_intake_read(intake_root, _index([_index_row()]))
    import_intake_read(intake_root, _content([_content_row()]))

    magazine_intake.intake_vet("acme", "acme_wins", propose=True)

    monkeypatch.setattr(magazine_intake, "_process_is_tty", lambda: True)
    monkeypatch.setattr(
        magazine_intake,
        "capture_operator_identity",
        lambda *args, **kwargs: SimpleNamespace(principal="principal"),
    )
    monkeypatch.setattr(magazine_intake.typer, "confirm", lambda *args, **kwargs: True)
    answers = iter(["Accepted", "private", "accepted"])
    monkeypatch.setattr(
        magazine_intake.typer,
        "prompt",
        lambda *args, **kwargs: next(answers),
    )
    magazine_intake.intake_vet("acme", "acme_wins", propose=False)

    scripts = tuple((intake_root / "scripts").glob("intake-status-*.js"))
    assert len(scripts) == 1
    assert "__VERTEX_INTAKE_STATUS_PLAN__" not in scripts[0].read_text()
    intent = next(
        json.loads(line)
        for line in (intake_root / "receipts.jsonl").read_text().splitlines()
        if json.loads(line).get("operation") == "intake_status"
    )
    assert datetime.fromisoformat(intent["expires_at"]) > datetime.fromisoformat(
        intent["issued_at"]
    )
    with pytest.raises(typer.BadParameter, match="interactive"):
        monkeypatch.setattr(magazine_intake, "_process_is_tty", lambda: False)
        magazine_intake.intake_vet("acme", "acme_wins", propose=False)


def test_intake_command_refuses_invalid_inputs_and_missing_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    intake_root, _list_id = _program_context(tmp_path, monkeypatch)
    with pytest.raises(typer.BadParameter, match="No issued"):
        magazine_intake.intake_import(
            "acme",
            "acme_wins",
            status_result=True,
            intent_id="status-1",
        )
    status = tmp_path / "status.json"
    status.write_text(
        json.dumps({
            "schema_version": "3.0",
            "intent_id": "other",
            "rows": [],
        }),
        encoding="utf-8",
    )
    with pytest.raises(typer.BadParameter, match="does not match"):
        magazine_intake.intake_import(
            "acme",
            "acme_wins",
            status_result=True,
            intent_id="status-1",
            file=status,
        )
    with pytest.raises(typer.BadParameter, match="requires --read"):
        magazine_intake.intake_import("acme", "acme_wins")
    with pytest.raises(typer.BadParameter, match="not ingested"):
        magazine_intake.intake_import(
            "acme",
            "acme_wins",
            read_id="missing",
        )
    with pytest.raises(typer.BadParameter, match="invalid format"):
        magazine_intake._identifier("../escape", "program")
    malformed = tmp_path / "malformed.json"
    malformed.write_text("{", encoding="utf-8")
    with pytest.raises(typer.BadParameter, match="malformed"):
        magazine_intake._load_json_object(malformed)
    with pytest.raises(typer.BadParameter, match="complete intake index"):
        magazine_intake._signed_in_login(intake_root)

    edition_path = (
        magazine_intake.PROGRAMS_ROOT
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    edition_path.unlink()
    with pytest.raises(typer.BadParameter, match="does not exist"):
        magazine_intake._intake_context("acme", "acme_wins")


def test_intake_command_refuses_disabled_config_and_unconfirmed_login(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _intake_root, list_id = _program_context(tmp_path, monkeypatch)
    edition_path = (
        magazine_intake.PROGRAMS_ROOT
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    edition_path.write_text(
        yaml.safe_dump({
            "intake": {
                "enabled": False,
                "list_id": list_id,
                "site": "https://example.invalid",
            }
        }),
        encoding="utf-8",
    )
    with pytest.raises(typer.BadParameter, match="not enabled"):
        magazine_intake._intake_context("acme", "acme_wins")

    _program_context(tmp_path / "enabled", monkeypatch)
    enabled_root = (
        magazine_intake.PROGRAMS_ROOT / "acme" / "magazine" / "intake" / list_id
    )
    import_intake_read(enabled_root, _index([_index_row()]))
    import_intake_read(enabled_root, _content([_content_row()]))
    monkeypatch.setattr(magazine_intake, "_process_is_tty", lambda: True)
    monkeypatch.setattr(
        magazine_intake,
        "capture_operator_identity",
        lambda *args, **kwargs: SimpleNamespace(principal="principal"),
    )
    monkeypatch.setattr(
        magazine_intake.typer,
        "confirm",
        lambda *args, **kwargs: False,
    )
    with pytest.raises(typer.Abort):
        magazine_intake.intake_vet("acme", "acme_wins")


def test_metric_anchor_supports_pin_time_variants_and_nested_release_shape(
    tmp_path: Path,
) -> None:
    manual = _plan(publication="manual", issue=1)
    latest = resolve_metric_anchor(
        tmp_path / "latest",
        plan=manual,
        release=None,
        pin={**MANUAL_PIN, "latest_published_version_at": ANCHOR.isoformat(), "page": PAGE},
    )
    assert latest == ANCHOR
    with pytest.raises(ValueError, match="missing published_at"):
        resolve_metric_anchor(
            tmp_path / "observed",
            plan=manual,
            release=None,
            pin={**MANUAL_PIN, "observed_at": ANCHOR.isoformat(), "page": PAGE},
        )
    with pytest.raises(ValueError, match="missing published_at"):
        resolve_metric_anchor(
            tmp_path / "missing",
            plan=manual,
            release=None,
            pin={"page": PAGE},
        )
    nested = {
        "verified": True,
        "manifest": {"published_at": ANCHOR.isoformat()},
        "binding": {"page_pin": {"identity": PAGE}},
        "artifacts": {"items": _release()["items"]},
    }
    assert resolve_metric_anchor(
        tmp_path / "nested",
        plan=_plan(),
        release=nested,
        pin={"page": PAGE},
    ) == ANCHOR

    row = build_engagement_issue_row(
        tmp_path / "nested",
        release=nested,
        plan=_plan(),
        sent=True,
        withdrawn=False,
    )
    assert row["wins_published"] == 2


def test_metrics_bindings_reject_naive_time_invalid_page_pin_and_unknown_counts(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="UTC offset"):
        resolve_metric_anchor(
            tmp_path / "naive",
            plan=_plan(publication="manual", issue=1),
            release=None,
            pin={**MANUAL_PIN, "published_at": "2027-01-01T12:00:00", "page": PAGE},
        )
    with pytest.raises(ValueError, match="another page"):
        resolve_metric_anchor(
            tmp_path / "page",
            plan=_plan(),
            release=_release(),
            pin={"page": {**PAGE, "item_id": "wrong"}},
        )
    root = tmp_path / "counts"
    resolve_metric_anchor(
        root,
        plan=_plan(),
        release=_release(),
        pin=_summary(),
    )
    (root / "metrics.jsonl").write_text(
        json.dumps({
            "schema_version": "3.0",
            "read_id": "metrics-x",
            "observed_at": ANCHOR.isoformat(),
            "other": "ignored",
            "views": 1,
            "unique_viewers": 1,
            "complete": True,
        }) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="array"):
        build_engagement_issue_row(
            root,
            release=_release(),
            plan=_plan(prior_owner_ids="bad"),
            sent=True,
            withdrawn=False,
        )
    with pytest.raises(ValueError, match="integer"):
        build_engagement_issue_row(
            root,
            release=_release(),
            plan=_plan(ved_minutes=-1),
            sent=True,
            withdrawn=False,
        )
    row = build_engagement_issue_row(
        root,
        release=_release(),
        plan=_plan(),
        sent=True,
        withdrawn=False,
    )
    assert row["views_t7"] is None


def test_intake_decision_history_decline_and_status_recorded_time(
    tmp_path: Path,
) -> None:
    import_intake_read(tmp_path, _index([_index_row()]))
    import_intake_read(tmp_path, _content([_content_row()]))
    with pytest.raises(ValueError, match="contributor-safe"):
        decide_intake_rows(
            tmp_path,
            ({"id": "1", "decision": "Declined", "note": ""},),
            login={"login": "operator@example.invalid"},
            decided_at=ANCHOR,
        )
    decide_intake_rows(
        tmp_path,
        ({"id": "1", "decision": "Accepted", "note": "accepted"},),
        login={"login": "operator@example.invalid"},
        decided_at=ANCHOR,
    )
    _status_intent(
        tmp_path,
        [{"id": "1", "etag": '"1"', "decision": "Accepted"}],
    )
    first_status = import_intake_status_result(
        tmp_path,
        {
            "schema_version": "3.0",
            "intent_id": "status-1",
            "payload_fingerprint": "f" * 64,
            "recorded_at": ANCHOR.isoformat(),
            "rows": [{
                "id": "1",
                "etag": '"1"',
                "outcome": "closed",
                "code": 204,
            }],
        },
    )
    assert first_status[0]["outcome"] == "closed"
    changed = _content_row()
    changed["content"] = {**changed["content"], "Evidence": "new"}
    changed["content_sha256"] = hashlib.sha256(
        _canonical(changed["content"])
    ).hexdigest()
    import_intake_read(
        tmp_path,
        _content([changed], read_id="content-changed"),
    )
    decide_intake_rows(
        tmp_path,
        ({"id": "1", "decision": "Needs info", "note": "safe"},),
        login={"login": "operator@example.invalid"},
        decided_at=ANCHOR + timedelta(minutes=1),
    )
    decision = yaml.safe_load((tmp_path / "1" / "decision.yaml").read_text())
    assert len(decision["history"]) == 1
