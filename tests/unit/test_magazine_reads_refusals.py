from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from src.commands import magazine_reads
from src.core.ledger.source_refs import OperatorAssertionRef
from src.core.magazine import downloads as magazine_downloads
from src.core.magazine import reads
from src.core.magazine import records as magazine_records
from src.core.magazine.downloads import downloads_dir
from src.core.magazine.intake import (
    build_intake_vetting_proposals,
    import_intake_read,
)
from src.core.magazine.models import PageIdentity
from src.core.magazine.reads import (
    ReadPlan,
    ReadRequest,
    ReadSummary,
    load_read_plan,
    record_read_summary,
    resolve_read_plan,
    write_read_program,
)
from src.core.magazine.reads import (
    load_read_summary as _load_read_summary,
)
from src.core.magazine.reads import (
    record_save_observation as _record_save_observation,
)
from src.core.magazine.receipts import (
    IntentOperation,
    SaveIntent,
    load_intents,
    load_receipts,
    record_intent,
)
from src.core.magazine.store import load_edition

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "magazine"
NOW = datetime(2026, 12, 12, 22, tzinfo=timezone.utc)


def load_read_summary(
    plan: ReadPlan,
    source: Path | dict[str, object],
) -> ReadSummary:
    return _load_read_summary(plan, source, now=NOW + timedelta(minutes=1))


def record_save_observation(**kwargs: object) -> dict[str, object]:
    return _record_save_observation(**kwargs, now=NOW + timedelta(minutes=1))  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def fixed_magazine_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[no-untyped-def]
            value = NOW + timedelta(minutes=1)
            return value if tz is not None else value.replace(tzinfo=None)

    monkeypatch.setattr(magazine_reads, "datetime", FrozenDateTime)


def _programs(tmp_path: Path, *, intake: bool = False) -> Path:
    programs = tmp_path / "programs"
    target = programs / "acme" / "magazine" / "editions" / "acme_wins"
    target.mkdir(parents=True)
    config = yaml.safe_load(
        (
            FIXTURE_ROOT
            / "acme"
            / "magazine"
            / "editions"
            / "acme_wins"
            / "edition.yaml"
        ).read_text(encoding="utf-8")
    )
    if intake:
        config["intake"] = {
            "list_id": "00000000-0000-0000-0000-000000000002",
            "columns": _intake_columns(),
        }
    (target / "edition.yaml").write_text(
        yaml.safe_dump(config, sort_keys=False),
        encoding="utf-8",
    )
    return programs


def _pin_request() -> ReadRequest:
    return ReadRequest(
        "acme",
        "acme_wins",
        1,
        "pin",
        "https://acme.invalid/teams/example/SitePages/Example.aspx",
    )


def _plan() -> ReadPlan:
    return ReadPlan(
        read_id="read-1",
        purpose="check",
        pin_epoch=1,
        issued_at=NOW,
        expires_at=NOW + timedelta(hours=4),
        runner="agent",
        urls=(("item", "https://acme.invalid/item"),),
        program_id="acme",
        edition_id="acme_wins",
        issue=1,
        target={
            "site": "https://acme.invalid/teams/example",
            "list_id": "list",
            "item_id": "42",
            "file_name": "Example.aspx",
            "page_url": (
                "https://acme.invalid/teams/example/SitePages/Example.aspx"
            ),
        },
        root_relative=("issues", "issue_001", "browser", "read-1"),
    )


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()


def _summary(plan: ReadPlan) -> dict[str, object]:
    hashes = {
        key: hashlib.sha256(key.encode()).hexdigest()
        for key in ("title", "topic", "banner", "description", "canvas", "layout")
    }
    payload: dict[str, object] = {
        "schema_version": "3.0",
        "read_id": plan.read_id,
        "purpose": plan.purpose,
        "pin_epoch": plan.pin_epoch,
        "observed_at": "2026-12-12T22:01:00Z",
        "runner": plan.runner,
        "calls": [{"url_key": "item", "outcome": "ok", "code": None}],
        "page": dict(plan.target),
        "version": "7.1",
        "versions": [{"version": "7.1", "created": None}],
        "latest_published_version": "7.0",
        "published_at": "2026-12-12T21:00:00Z",
        "promoted_state": 0,
        "page_layout_type": "Article",
        "moderation": 0,
        "checked_out": False,
        "checkout_user_id": None,
        "signed_in": {
            "id": "17",
            "login": "i:0#.f|membership|account_a@example.com",
            "email": "account_a@example.com",
        },
        "hashes": hashes,
    }
    payload["summary_digest"] = hashlib.sha256(_canonical(payload)).hexdigest()
    return payload


@pytest.mark.parametrize(
    ("read_request", "now", "message"),
    [
        (
            ReadRequest("acme", "acme_wins", 1, "unknown"),  # type: ignore[arg-type]
            NOW,
            "purpose",
        ),
        (_pin_request(), datetime(2026, 12, 12), "UTC offset"),
        (
            replace(_pin_request(), issue=None),
            NOW,
            "issue is required",
        ),
        (
            ReadRequest("acme", "acme_wins", 1, "intake-index"),
            NOW,
            "omitted",
        ),
        (
            replace(_pin_request(), page_url=None),
            NOW,
            "page URL",
        ),
    ],
)
def test_read_plan_refuses_invalid_request_shapes(
    tmp_path: Path,
    read_request: ReadRequest,
    now: datetime,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        resolve_read_plan(read_request, programs_root=_programs(tmp_path), now=now)


@pytest.mark.parametrize(
    "change",
    [
        lambda config: config.pop("sharepoint"),
        lambda config: config["sharepoint"].__setitem__("site", "http://bad.invalid"),
        lambda config: config["sharepoint"].__setitem__(
            "page_read_runner", "browser"
        ),
    ],
)
def test_read_plan_refuses_invalid_sharepoint_config(
    tmp_path: Path,
    change,
) -> None:
    programs = _programs(tmp_path)
    path = (
        programs / "acme" / "magazine" / "editions" / "acme_wins" / "edition.yaml"
    )
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(config)
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError):
        resolve_read_plan(_pin_request(), programs_root=programs, now=NOW)


def test_intake_plans_validate_config_and_item_count(tmp_path: Path) -> None:
    programs = _programs(tmp_path, intake=True)
    index = resolve_read_plan(
        ReadRequest("acme", "acme_wins", None, "intake-index"),
        programs_root=programs,
        now=NOW,
    )
    assert index.runner == "agent"
    assert [key for key, _url in index.urls] == ["intake-index", "current-user"]
    assert "$expand=fields" in index.urls[0][1]
    content = resolve_read_plan(
        ReadRequest(
            "acme",
            "acme_wins",
            None,
            "intake-content",
            item_ids=("1", "2"),
        ),
        programs_root=programs,
        now=NOW,
    )
    assert len(content.urls) == 2
    with pytest.raises(ValueError, match="1 to 15"):
        resolve_read_plan(
            ReadRequest("acme", "acme_wins", None, "intake-content"),
            programs_root=programs,
            now=NOW,
        )
    edition_path = (
        programs
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    missing_columns = yaml.safe_load(
        edition_path.read_text(encoding="utf-8")
    )
    del missing_columns["intake"]["columns"]
    edition_path.write_text(yaml.safe_dump(missing_columns), encoding="utf-8")
    with pytest.raises(ValueError, match="intake.columns is missing"):
        resolve_read_plan(
            ReadRequest("acme", "acme_wins", None, "intake-index"),
            programs_root=programs,
            now=NOW,
        )


def _intake_columns() -> dict[str, str]:
    return {
        "title": "TitleInternal",
        "owner": "OwnerInternal",
        "team": "TeamInternal",
        "kind": "KindInternal",
        "problem": "ProblemInternal",
        "what_changed": "WhatChangedInternal",
        "before_and_after": "BeforeAfterInternal",
        "evidence": "EvidenceInternal",
        "try_it": "TryItInternal",
        "restricted_content": "RestrictedContent",
        "status": "Status",
        "status_note": "StatusNote",
        "issue": "IssueNumber",
    }


def _intake_fields() -> dict[str, object]:
    return {
        "TitleInternal": "<b>Synthetic</b> win",
        "OwnerInternal": [{"Email": "owner@example.invalid"}],
        "TeamInternal": " Team One ",
        "KindInternal": "story",
        "ProblemInternal": "&lt;example&gt; &copy;",
        "WhatChangedInternal": "<p>Changed</p>",
        "BeforeAfterInternal": "Before / After",
        "EvidenceInternal": "Proof",
        "TryItInternal": "Try it",
        "RestrictedContent": "Yes",
        "Status": "New",
        "StatusNote": "Needs operator review",
        "IssueNumber": "77",
    }


def _run_generated_intake_reader(
    wrapper: Path,
    responses: dict[str, str],
    tmp_path: Path,
) -> subprocess.CompletedProcess[str]:
    response_root = tmp_path / "responses"
    response_root.mkdir(parents=True, exist_ok=True)
    for name, body in responses.items():
        (response_root / f"{name}.json").write_text(body, encoding="utf-8")
    script = r"""
const fs = require("fs");
const vm = require("vm");
const root = process.argv[2];
let currentUrl = "";
const tab = {
  goto: async url => {
    currentUrl = String(url);
    return currentUrl;
  },
  locator: () => ({
    innerText: async () => {
      const name = currentUrl.includes("/items/1?")
        ? "content"
        : currentUrl.includes("/currentuser")
          ? "user"
          : "index";
      return fs.readFileSync(root + "/" + name + ".json", "utf8");
    }
  })
};
const result = vm.runInNewContext(
  "(async function() {" + fs.readFileSync(process.argv[1], "utf8") + "\n})()",
  {tab}
);
result.then(value => process.stdout.write(JSON.stringify(value)))
  .catch(error => {
    process.stderr.write(String(error));
    process.exitCode = 1;
  });
"""
    return subprocess.run(
        ["node", "-e", script, str(wrapper), str(response_root)],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def test_intake_index_plan_carries_configured_internal_columns(
    tmp_path: Path,
) -> None:
    programs = _programs(tmp_path, intake=True)
    edition_path = (
        programs
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    config = yaml.safe_load(edition_path.read_text(encoding="utf-8"))
    columns = _intake_columns()
    config["intake"]["columns"] = columns
    edition_path.write_text(yaml.safe_dump(config), encoding="utf-8")

    plan = resolve_read_plan(
        ReadRequest("acme", "acme_wins", None, "intake-index"),
        programs_root=programs,
        now=NOW,
    )
    assert plan.target["columns"] == columns
    _plan_path, wrapper = write_read_program(plan, programs_root=programs)
    generated = wrapper.read_text(encoding="utf-8")
    assert '"RestrictedContent"' in generated


def test_generated_intake_reader_requires_configured_fields_and_preserves_entities(
    tmp_path: Path,
) -> None:
    programs = _programs(tmp_path, intake=True)
    edition_path = (
        programs
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    config = yaml.safe_load(edition_path.read_text(encoding="utf-8"))
    config["intake"]["columns"] = _intake_columns()
    edition_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    index_plan = resolve_read_plan(
        ReadRequest("acme", "acme_wins", None, "intake-index"),
        programs_root=programs,
        now=NOW,
    )
    content_plan = resolve_read_plan(
        ReadRequest(
            "acme",
            "acme_wins",
            None,
            "intake-content",
            item_ids=("1",),
        ),
        programs_root=programs,
        now=NOW,
    )
    _index_path, index_wrapper = write_read_program(
        index_plan, programs_root=programs
    )
    _content_path, content_wrapper = write_read_program(
        content_plan, programs_root=programs
    )
    fields = _intake_fields()
    index = {
        "value": [
            {
                "id": "1",
                "eTag": '"1"',
                "lastModifiedDateTime": NOW.isoformat(),
                "fields": fields,
            }
        ]
    }
    content = {"id": "1", "eTag": '"1"', "fields": fields}
    user = {
        "Id": "operator",
        "LoginName": "operator@example.invalid",
        "Email": "operator@example.invalid",
    }
    index_run = _run_generated_intake_reader(
        index_wrapper,
        {"index": json.dumps(index), "user": json.dumps(user)},
        tmp_path / "index",
    )
    content_run = _run_generated_intake_reader(
        content_wrapper,
        {"content": json.dumps(content), "user": json.dumps(user)},
        tmp_path / "content",
    )
    assert index_run.returncode == 0, index_run.stderr
    assert content_run.returncode == 0, content_run.stderr
    index_summary = json.loads(index_run.stdout)
    content_summary = json.loads(content_run.stdout)
    assert index_summary["rows"][0]["content_sha256"] == (
        content_summary["rows"][0]["content_sha256"]
    )
    normalized = content_summary["rows"][0]["content"]
    assert normalized["Problem"] == "<example> ©"
    assert normalized["Owner"] == "owner@example.invalid"
    assert normalized["Restricted content"] == "Yes"
    assert content_summary["rows"][0]["status_note"] == "Needs operator review"
    assert content_summary["rows"][0]["issue"] == "77"
    intake_root = tmp_path / "generated-import"
    imported = import_intake_read(intake_root, content_summary)
    assert imported["accepted_ids"] == ("1",)
    proposals = build_intake_vetting_proposals(intake_root)
    assert proposals[0]["proposed_decision"] == "Declined"

    sparse_fields = {
        "TitleInternal": "Sparse submission",
        "RestrictedContent": "No",
    }
    sparse = _run_generated_intake_reader(
        content_wrapper,
        {
            "content": json.dumps(
                {"id": "1", "eTag": '"1"', "fields": sparse_fields}
            ),
            "user": json.dumps(user),
        },
        tmp_path / "sparse",
    )
    assert sparse.returncode == 0, sparse.stderr
    sparse_summary = json.loads(sparse.stdout)
    sparse_row = sparse_summary["rows"][0]
    assert sparse_row["content"] == {
        "Title": "Sparse submission",
        "Owner": "",
        "Team": "",
        "Kind": "",
        "Problem": "",
        "What changed": "",
        "Before and after": "",
        "Evidence": "",
        "Try it": "",
        "Restricted content": "No",
    }
    assert sparse_row["status"] is None
    assert sparse_row["status_note"] is None
    assert sparse_row["issue"] is None

    missing_fields = dict(fields)
    del missing_fields["RestrictedContent"]
    refused = _run_generated_intake_reader(
        content_wrapper,
        {
            "content": json.dumps(
                {"id": "1", "eTag": '"1"', "fields": missing_fields}
            ),
            "user": json.dumps(user),
        },
        tmp_path / "missing",
    )
    assert refused.returncode != 0
    for invalid_fields in (
        {**fields, "TitleInternal": ""},
        {**fields, "RestrictedContent": ""},
        {**fields, "RestrictedContent": "Maybe"},
    ):
        refused = _run_generated_intake_reader(
            content_wrapper,
            {
                "content": json.dumps(
                    {"id": "1", "eTag": '"1"', "fields": invalid_fields}
                ),
                "user": json.dumps(user),
            },
            tmp_path / f"invalid-{len(invalid_fields)}-{invalid_fields['RestrictedContent']}",
        )
        assert refused.returncode != 0
    missing_expansion = _run_generated_intake_reader(
        content_wrapper,
        {
            "content": json.dumps({"id": "1", "eTag": '"1"'}),
            "user": json.dumps(user),
        },
        tmp_path / "missing-expansion",
    )
    assert missing_expansion.returncode != 0


def test_intake_import_hashes_normalized_content_without_reinterpreting(
    tmp_path: Path,
) -> None:
    content = {
        "Title": "Synthetic win",
        "Owner": "owner@example.invalid",
        "Team": "Team One",
        "Kind": "story",
        "Problem": "<example> ©",
        "What changed": "Changed",
        "Before and after": "Before After",
        "Evidence": "Proof",
        "Try it": "Try it",
        "Restricted content": "Yes",
    }
    digest = hashlib.sha256(
        json.dumps(
            content,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    summary = {
        "schema_version": "3.0",
        "read_id": "content-normalized",
        "purpose": "intake-content",
        "list_id": "00000000-0000-0000-0000-000000000002",
        "observed_at": NOW.isoformat(),
        "rows": [
            {
                "id": "1",
                "etag": '"1"',
                "content": content,
                "content_sha256": digest,
                "status": "New",
                "status_note": "",
                "issue": "",
            }
        ],
    }

    result = import_intake_read(tmp_path / "intake", summary)
    assert result["rejected_ids"] == ()
    stored = yaml.safe_load(
        (tmp_path / "intake" / "1" / f"{digest}.yaml").read_text(
            encoding="utf-8"
        )
    )
    assert stored["content"] == content

    invalid_field_set = {
        **summary,
        "read_id": "content-missing-field",
        "rows": [
            {
                **summary["rows"][0],
                "content": {
                    key: value
                    for key, value in content.items()
                    if key != "Restricted content"
                },
            }
        ],
    }
    invalid_type = {
        **summary,
        "read_id": "content-invalid-type",
        "rows": [
            {
                **summary["rows"][0],
                "content": {**content, "Problem": 7},
            }
        ],
    }
    assert import_intake_read(
        tmp_path / "missing-field", invalid_field_set
    )["rejected_ids"] == ("1",)
    assert import_intake_read(
        tmp_path / "invalid-type", invalid_type
    )["rejected_ids"] == ("1",)
    for value in ("", "Maybe"):
        invalid_restriction = {
            **summary,
            "read_id": f"content-restriction-{value or 'blank'}",
            "rows": [
                {
                    **summary["rows"][0],
                    "content": {
                        **content,
                        "Restricted content": value,
                    },
                }
            ],
        }
        assert import_intake_read(
            tmp_path / f"restriction-{value or 'blank'}",
            invalid_restriction,
        )["rejected_ids"] == ("1",)


def test_non_pin_plans_require_and_reuse_latest_pin(tmp_path: Path) -> None:
    programs = _programs(tmp_path)
    issue = (
        programs
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "issues"
        / "issue_001"
    )
    issue.mkdir(parents=True)
    request = ReadRequest("acme", "acme_wins", 1, "check")
    with pytest.raises(ValueError, match="matching page pin"):
        resolve_read_plan(request, programs_root=programs, now=NOW)
    page = {
        "site": "https://acme.invalid/teams/example",
        "list_id": "list",
        "item_id": "42",
        "file_name": "Example.aspx",
    }
    (issue / "receipts.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "record_type": "observation",
                "read_id": "read-pin",
                "kind": "pin",
                "pin_epoch": 4,
                "observed_at": "2026-12-12T21:00:00Z",
                "result": "match",
                "reasons": [],
                "page": page,
            }
        ) + "\n",
        encoding="utf-8",
    )
    check = resolve_read_plan(request, programs_root=programs, now=NOW)
    metrics = resolve_read_plan(
        replace(request, purpose="metrics"),
        programs_root=programs,
        now=NOW,
    )
    assert check.pin_epoch == 4
    assert check.target["page_url"].endswith("/SitePages/Example.aspx")
    assert [key for key, _url in metrics.urls] == [
        "analytics-lifetime",
        "analytics-daily",
        "analytics-window-7",
    ]
    with (issue / "receipts.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "schema_version": "3.0",
                    "record_type": "observation",
                    "read_id": "read-draft",
                    "kind": "draft",
                    "intent_id": "intent-draft",
                    "pin_epoch": 4,
                    "observed_at": "2026-12-12T21:01:00Z",
                    "outcome": "match",
                    "result": "match",
                    "version": "7.2",
                    "field_hashes": {},
                    "projection_match": True,
                    "download_sha256": "0" * 64,
                }
            ) + "\n"
        )
    with pytest.raises(ValueError, match="confirmed release"):
        resolve_read_plan(replace(request, purpose="publish"), programs_root=programs, now=NOW)


def test_write_program_refuses_escape_and_missing_template_markers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs = _programs(tmp_path)
    plan = resolve_read_plan(_pin_request(), programs_root=programs, now=NOW)
    with pytest.raises(ValueError, match="escapes"):
        write_read_program(
            replace(plan, root_relative=("..", "outside")),
            programs_root=programs,
        )
    original = Path.read_text
    monkeypatch.setattr(
        Path,
        "read_text",
        lambda self, *args, **kwargs: (
            "no markers" if self.name == "read_console.js"
            else original(self, *args, **kwargs)
        ),
    )
    with pytest.raises(ValueError, match="missing required marker"):
        write_read_program(plan, programs_root=programs)


def test_load_plan_refuses_each_malformed_shape(tmp_path: Path) -> None:
    programs = _programs(tmp_path)
    plan = resolve_read_plan(_pin_request(), programs_root=programs, now=NOW)
    path, _wrapper = write_read_program(plan, programs_root=programs)
    original = json.loads(path.read_text(encoding="utf-8"))
    invalid = [
        b"{",
        json.dumps({**original, "schema_version": "2.0"}).encode(),
        json.dumps({**original, "urls": [{}]}).encode(),
        json.dumps({**original, "purpose": "unknown"}).encode(),
        json.dumps({**original, "runner": "browser"}).encode(),
        json.dumps({**original, "pin_epoch": True}).encode(),
    ]
    for raw in invalid:
        path.write_bytes(raw)
        with pytest.raises(ValueError):
            load_read_plan(path)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", "2.0"),
        ("purpose", "publish"),
        ("pin_epoch", 2),
        ("runner", "console"),
        ("calls", "bad"),
        ("summary_digest", None),
    ],
)
def test_summary_refuses_base_binding_errors(field: str, value: object) -> None:
    plan = _plan()
    payload = _summary(plan)
    payload[field] = value
    with pytest.raises(ValueError):
        load_read_summary(plan, payload)


def test_summary_refuses_failed_page_calls_before_digest() -> None:
    plan = _plan()
    payload = _summary(plan)
    payload["calls"] = [
        {
            "url_key": "item",
            "outcome": "provider_error",
            "code": "permission_denied",
        }
    ]
    with pytest.raises(ValueError, match="READ INCOMPLETE"):
        load_read_summary(plan, payload)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("hashes", {}),
        ("versions", list(range(21))),
        ("signed_in", {}),
    ],
)
def test_summary_refuses_invalid_page_fields(field: str, value: object) -> None:
    plan = _plan()
    payload = _summary(plan)
    payload[field] = value
    payload["summary_digest"] = hashlib.sha256(_canonical(payload)).hexdigest()
    with pytest.raises(ValueError):
        load_read_summary(plan, payload)


@pytest.mark.parametrize("hand_published", (False, True))
@pytest.mark.parametrize("out_of_order", (False, True))
def test_release_check_and_publish_commands_bind_exact_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    hand_published: bool, out_of_order: bool,
) -> None:
    programs = _programs(tmp_path)
    monkeypatch.setattr(magazine_reads, "_active_programs_root", lambda: programs)
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW if tz is None else NOW.astimezone(tz)
    monkeypatch.setattr(magazine_reads, "datetime", FixedDateTime)
    edition = programs / "acme/magazine/editions/acme_wins"
    issue = edition / "issues/issue_001"
    issue.mkdir(parents=True)
    page = dict(_plan().target)
    page["list_id"] = "00000000-0000-0000-0000-000000000001"
    hashes = {key: hashlib.sha256(key.encode()).hexdigest()
              for key in ("title", "topic", "banner", "description", "canvas", "layout")}
    pin = {
        "schema_version": "3.0", "record_type": "observation", "kind": "pin",
        "read_id": "pin-1", "pin_epoch": 1, "observed_at": "2026-12-12T21:50:00Z",
        "result": "match", "reasons": [], "page": page,
    }
    drafts = [
        {
            "schema_version": "3.0", "record_type": "observation", "kind": "draft",
            "intent_id": f"draft-{version}", "pin_epoch": 1,
            "observed_at": observed, "outcome": "match", "version": version,
            "field_hashes": {**hashes, "canvas": hashlib.sha256(version.encode()).hexdigest()},
            "projection_match": True, "download_sha256": "0" * 64,
        }
        for version, observed in (("7.1", "2026-12-12T21:55:00Z"),
                                  ("7.2", "2026-12-12T22:00:00Z"))
    ]
    receipts = issue / "receipts.jsonl"
    ordered = list(reversed(drafts)) if out_of_order else drafts
    receipts.write_text("".join(json.dumps(row) + "\n" for row in [pin, *ordered]), encoding="utf-8")
    archive = programs / "acme/magazine/archive/acme_wins/issue_001/arev_1"
    archive.mkdir(parents=True)
    preview = b"<html>release</html>"
    (archive / "preview.html").write_bytes(preview)
    manifest = {
        "schema_version": "3.0", "binding": {
            "pin_epoch": 1, "draft_observation_id": "draft-7.1", "page_version": "7.1",
            "render_digest": "a" * 64, "page_pin": {"identity": page},
        },
        "publisher_approval": {"asserted_at": "2026-12-12T21:58:00Z"},
        "files": {"preview.html": hashlib.sha256(preview).hexdigest()},
    }
    manifest["archive_digest"] = hashlib.sha256(
        (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode()
    ).hexdigest()
    (archive / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    for purpose in ("check", "publish"):
        magazine_reads.read_command("acme", "acme_wins", 1, purpose, None, None)
        read_id = next(line.split()[-1] for line in capsys.readouterr().out.splitlines()
                       if line.startswith("Read "))
        plan = load_read_plan(issue / "browser" / read_id / "plan.json")
        assert plan.target["expected_version"] == ("7.1" if purpose == "check" else "8.0")
        summary = _summary(plan)
        summary["calls"] = [{"url_key": key, "outcome": "ok", "code": None} for key, _ in plan.urls]
        summary.update(page=page, version="7.2" if purpose == "check" else "8.0",
                       latest_published_version="8.0" if hand_published else "7.0")
        summary["hashes"] = drafts[1]["field_hashes"]
        summary["summary_digest"] = hashlib.sha256(_canonical(
            {key: value for key, value in summary.items() if key != "summary_digest"}
        )).hexdigest()
        source = tmp_path / f"{purpose}.json"
        source.write_text(json.dumps(summary), encoding="utf-8")
        magazine_reads.record_read_command("acme", "acme_wins", read_id, source, now=NOW + timedelta(minutes=1))
        recorded = json.loads(receipts.read_text(encoding="utf-8").splitlines()[-1])
        assert recorded["result"] == "mismatch"
        assert "draft changed after approval; a new release approval is required" in recorded["reasons"]
        if purpose == "publish":
            assert recorded["draft_observation_id"] == "draft-7.1"
            assert recorded["release_revision"] == 1
            assert recorded["draft_version"] == "7.1"
            assert recorded["render_digest"] == "a" * 64
            assert recorded["archive_digest"] == manifest["archive_digest"]

    corrected = archive.parent / "arev_2"
    corrected.mkdir()
    (corrected / "preview.html").write_bytes(preview)
    manifest.pop("archive_digest")
    manifest["binding"] = {**manifest["binding"], "draft_observation_id": "draft-7.2",
                            "page_version": "7.2"}
    manifest["publisher_approval"] = {"asserted_at": "2026-12-12T22:01:00Z"}
    manifest["archive_digest"] = hashlib.sha256(
        (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode()
    ).hexdigest()
    (corrected / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for purpose in ("check", "publish"):
        magazine_reads.read_command("acme", "acme_wins", 1, purpose, None, None)
        read_id = next(line.split()[-1] for line in capsys.readouterr().out.splitlines()
                       if line.startswith("Read "))
        plan = load_read_plan(issue / "browser" / read_id / "plan.json")
        assert plan.target["expected_version"] == ("7.2" if purpose == "check" else "8.0")
        summary = _summary(plan)
        summary["calls"] = [{"url_key": key, "outcome": "ok", "code": None} for key, _ in plan.urls]
        summary.update(page=page, version="7.2" if purpose == "check" else "8.0",
                       latest_published_version="8.0" if purpose == "publish" else "7.0")
        summary["hashes"] = drafts[1]["field_hashes"]
        summary["summary_digest"] = hashlib.sha256(_canonical(
            {key: value for key, value in summary.items() if key != "summary_digest"}
        )).hexdigest()
        source = tmp_path / f"corrected-{purpose}.json"
        source.write_text(json.dumps(summary), encoding="utf-8")
        magazine_reads.record_read_command("acme", "acme_wins", read_id, source, now=NOW + timedelta(minutes=1))
        recorded = json.loads(receipts.read_text(encoding="utf-8").splitlines()[-1])
        assert recorded["result"] == "match"
        if purpose == "publish":
            assert recorded["draft_observation_id"] == "draft-7.2"

    with receipts.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({**pin, "read_id": "pin-2", "pin_epoch": 2}) + "\n")
    with pytest.raises(ValueError, match="re-pinned"):
        magazine_reads.read_command("acme", "acme_wins", 1, "check", None, None)
    (corrected / "tombstone.json").write_text(json.dumps({
        "schema_version": "3.0", "state": "withdrawn", "withdrawn_at": "2026-12-12T22:01:00Z",
        "recorded": {}, "reason": "Withdrawn", "removed_archive_digest": manifest["archive_digest"],
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="withdrawn"):
        magazine_reads.read_command("acme", "acme_wins", 1, "publish", None, None)


def test_summary_refuses_future_observation() -> None:
    plan = replace(
        _plan(),
        issued_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    payload = _summary(plan)
    payload["observed_at"] = (
        datetime.now(timezone.utc) + timedelta(minutes=5)
    ).isoformat().replace("+00:00", "Z")
    payload["summary_digest"] = hashlib.sha256(_canonical(payload)).hexdigest()
    with pytest.raises(ValueError, match="future"):
        load_read_summary(plan, payload)


@pytest.mark.parametrize("purpose", ("check", "publish"))
@pytest.mark.parametrize("change", ("missing", "changed"))
@pytest.mark.parametrize("field", ("release_revision", "archive_digest", "render_digest",
                                    "draft_observation_id", "pin_epoch", "draft_version"))
def test_real_read_refuses_an_old_or_changed_release_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    purpose: str, change: str, field: str,
) -> None:
    programs = _programs(tmp_path)
    monkeypatch.setattr(magazine_reads, "_active_programs_root", lambda: programs)
    edition = programs / "acme/magazine/editions/acme_wins"
    issue = edition / "issues/issue_001"
    issue.mkdir(parents=True)
    page = dict(_plan().target)
    receipts = issue / "receipts.jsonl"
    pin = {
        "schema_version": "3.0", "record_type": "observation", "kind": "pin",
        "read_id": "pin-1", "pin_epoch": 1, "observed_at": "2026-12-12T21:50:00Z",
        "result": "match", "reasons": [], "page": page,
    }
    receipts.write_text(json.dumps(pin) + "\n" + json.dumps({
        "schema_version": "3.0", "record_type": "observation", "kind": "draft",
        "intent_id": "draft-7.1", "pin_epoch": 1, "observed_at": "2026-12-12T21:55:00Z",
        "outcome": "match", "version": "7.1", "field_hashes": _summary(_plan())["hashes"],
        "projection_match": True, "download_sha256": "0" * 64,
    }) + "\n", encoding="utf-8")
    archive = programs / "acme/magazine/archive/acme_wins/issue_001/arev_1"
    archive.mkdir(parents=True)
    (archive / "preview.html").write_bytes(b"preview")
    manifest = {
        "schema_version": "3.0", "binding": {
            "pin_epoch": 1, "draft_observation_id": "draft-7.1", "page_version": "7.1",
            "render_digest": "a" * 64, "page_pin": {"identity": page},
        },
        "publisher_approval": {"asserted_at": "2026-12-12T21:58:00Z"},
        "files": {"preview.html": hashlib.sha256(b"preview").hexdigest()},
    }
    manifest["archive_digest"] = hashlib.sha256(
        (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode()
    ).hexdigest()
    (archive / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    magazine_reads.read_command("acme", "acme_wins", 1, purpose, None, None)
    read_id = next(line.split()[-1] for line in capsys.readouterr().out.splitlines() if line.startswith("Read "))
    path = issue / "browser" / read_id / "plan.json"
    plan_payload = json.loads(path.read_text(encoding="utf-8"))
    assert all(key in plan_payload["target"] for key in (
        "release_revision", "archive_digest", "render_digest", "draft_observation_id", "pin_epoch", "draft_version",
    ))
    if change == "missing":
        plan_payload["target"].pop(field)
    else:
        plan_payload["target"][field] = 99 if field in {"release_revision", "pin_epoch"} else "b" * 64
    path.write_text(json.dumps(plan_payload), encoding="utf-8")
    plan = load_read_plan(path)
    summary = _summary(plan)
    summary["calls"] = [{"url_key": key, "outcome": "ok", "code": None} for key, _ in plan.urls]
    summary["version"] = "7.1" if purpose == "check" else "8.0"
    summary["summary_digest"] = hashlib.sha256(_canonical(
        {key: value for key, value in summary.items() if key != "summary_digest"}
    )).hexdigest()
    source = tmp_path / "summary.json"
    source.write_text(json.dumps(summary), encoding="utf-8")
    with pytest.raises(ValueError, match="issue a new read"):
        magazine_reads.record_read_command("acme", "acme_wins", read_id, source, now=NOW + timedelta(minutes=1))
    assert len(receipts.read_text(encoding="utf-8").splitlines()) == 2


def test_purpose_schema_validation_and_canonical_values() -> None:
    plan = replace(_plan(), purpose="metrics")
    metrics = ReadSummary(
        plan.read_id,
        plan.purpose,
        plan.pin_epoch,
        plan.issued_at,
        plan.runner,
        (),
        {"page": {}, "lifetime": [], "daily": {}},
        "",
    )
    with pytest.raises(ValueError, match="lifetime"):
        reads._validate_purpose_fields(metrics)
    with pytest.raises(ValueError, match="integers"):
        reads._canonical_json({"value": 1.5})
    with pytest.raises(ValueError, match="keys"):
        reads._canonical_json({1: "value"})  # type: ignore[dict-item]
    with pytest.raises(ValueError, match="unsupported"):
        reads._canonical_json(object())


def test_recording_reconciles_page_check_publish_and_metrics(
    tmp_path: Path,
) -> None:
    plan = _plan()
    check_summary = load_read_summary(plan, _summary(plan))
    pin_plan = replace(plan, read_id="read-pin", purpose="pin")
    pin_summary = load_read_summary(pin_plan, _summary(pin_plan))
    pin_path = record_read_summary(
        pin_plan,
        pin_summary,
        edition_root=tmp_path,
    )
    assert json.loads(pin_path.read_text(encoding="utf-8"))["result"] == "match"

    receipts = tmp_path / "issues" / "issue_001" / "receipts.jsonl"
    draft = {
        "schema_version": "3.0",
        "record_type": "observation",
        "kind": "draft",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "observed_at": "2026-12-12T22:01:00Z",
        "outcome": "match",
        "version": "7.1",
        "field_hashes": dict(check_summary.fields["hashes"]),  # type: ignore[arg-type]
        "projection_match": True,
        "download_sha256": "0" * 64,
    }
    with receipts.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(draft) + "\n")
    checked = record_read_summary(plan, check_summary, edition_root=tmp_path)
    assert "field_hashes" in checked.read_text(encoding="utf-8")

    publish_payload = _summary(plan)
    publish_payload["purpose"] = "publish"
    publish_payload["version"] = "8.0"
    publish_payload["latest_published_version"] = "8.0"
    publish_payload["summary_digest"] = hashlib.sha256(_canonical(
        {key: value for key, value in publish_payload.items() if key != "summary_digest"}
    )).hexdigest()
    publish_plan = replace(plan, read_id="read-publish", purpose="publish")
    publish_payload["read_id"] = publish_plan.read_id
    publish_payload["summary_digest"] = hashlib.sha256(_canonical(
        {key: value for key, value in publish_payload.items() if key != "summary_digest"}
    )).hexdigest()
    publish = load_read_summary(publish_plan, publish_payload)
    publish_binding = {
        "render_digest": "a" * 64,
        "archive_digest": "b" * 64,
        "page": dict(publish_plan.target),
        "page_version": "7.1",
        "approved_at": "2026-12-12T21:59:00Z",
        "draft_observation_id": "intent-1",
    }
    stale_binding = dict(publish_binding)
    stale_binding["approved_at"] = "2026-12-12T22:02:00Z"
    with pytest.raises(ValueError, match="approval"):
        record_read_summary(
            publish_plan,
            publish,
            edition_root=tmp_path,
            publish_binding=stale_binding,
        )
    wrong_version = dict(publish_binding)
    wrong_version["page_version"] = "6.1"
    with pytest.raises(ValueError, match="version"):
        record_read_summary(
            publish_plan,
            publish,
            edition_root=tmp_path,
            publish_binding=wrong_version,
        )
    publish_record_path = record_read_summary(
        publish_plan,
        publish,
        edition_root=tmp_path,
        publish_binding=publish_binding,
    )
    publish_record = json.loads(
        publish_record_path.read_text(encoding="utf-8").splitlines()[-1]
    )
    assert publish_record["render_digest"] == "a" * 64
    assert publish_record["archive_digest"] == "b" * 64

    metric_plan = replace(plan, read_id="read-metrics", purpose="metrics")
    metric_summary = ReadSummary(
        metric_plan.read_id,
        metric_plan.purpose,
        metric_plan.pin_epoch,
        metric_plan.issued_at,
        metric_plan.runner,
        (),
        {
            "page": dict(plan.target),
            "lifetime": {"views": 1, "unique_viewers": 1, "complete": True},
            "daily": [
                {
                    "date": "2026-12-12",
                    "views": 2,
                    "unique_viewers": 1,
                    "complete": False,
                },
                {"date": "bad"},
            ],
            "window_aggregates": None,
        },
        "",
    )
    metrics = record_read_summary(
        metric_plan,
        metric_summary,
        edition_root=tmp_path,
    )
    assert len(metrics.read_text(encoding="utf-8").splitlines()) == 2
    with pytest.raises(ValueError, match="verified publish"):
        record_read_summary(
            replace(metric_plan, pin_epoch=metric_plan.pin_epoch + 1),
            replace(metric_summary, pin_epoch=metric_plan.pin_epoch + 1),
            edition_root=tmp_path,
        )


def test_recording_refuses_invalid_roots_and_unverified_metrics(
    tmp_path: Path,
) -> None:
    plan = _plan()
    summary = load_read_summary(plan, _summary(plan))
    with pytest.raises(ValueError, match="intake reads"):
        record_read_summary(
            replace(plan, purpose="intake-index"),
            summary,
            edition_root=tmp_path,
        )
    with pytest.raises(ValueError, match="missing its issue"):
        record_read_summary(
            replace(plan, issue=None),
            summary,
            edition_root=tmp_path,
        )
    metrics = ReadSummary(
        plan.read_id,
        "metrics",
        plan.pin_epoch,
        plan.issued_at,
        plan.runner,
        (),
        {"lifetime": None, "daily": None},
        "",
    )
    with pytest.raises(ValueError, match="verified publish"):
        record_read_summary(
            replace(plan, purpose="metrics"),
            metrics,
            edition_root=tmp_path,
        )


def test_manual_pin_is_publication_for_metrics_only(tmp_path: Path) -> None:
    from src.core.magazine.metrics import resolve_metric_anchor
    programs = _programs(tmp_path)
    edition_root = programs / "acme" / "magazine" / "editions" / "acme_wins"
    issue_root = edition_root / "issues" / "issue_001"
    issue_root.mkdir(parents=True)
    (issue_root / "plan.yaml").write_text("schema_version: '1.0'\nedition_id: acme_wins\nissue: 1\npublication: manual\n")
    plan = _plan()
    pin = replace(plan, read_id="read-pin", purpose="pin")
    payload = _summary(pin)
    payload["version"] = "7.0"
    payload["summary_digest"] = hashlib.sha256(_canonical({key: value for key, value in payload.items() if key != "summary_digest"})).hexdigest()
    record_read_summary(pin, load_read_summary(pin, payload), edition_root=edition_root)
    metric = replace(plan, read_id="read-metrics", purpose="metrics")
    summary = ReadSummary(metric.read_id, "metrics", 1, NOW, "agent", (), {"page": dict(plan.target), "lifetime": {"views": 1, "unique_viewers": 1, "complete": True}}, "")
    record_read_summary(metric, summary, edition_root=edition_root)
    rows = magazine_records.load_issue(programs / "acme", "acme_wins", 1)
    assert not rows.releases and not rows.approvals
    assert not any(row.get("kind") == "publish" for row in rows.receipts)
    assert resolve_metric_anchor(issue_root, plan={"publication": "manual"}, release=None, pin=dict(rows.receipts[0])).isoformat().startswith("2026-12-12T21:00")
    from src.commands.magazine_reads import _write_metrics_outputs
    _write_metrics_outputs(programs, "acme", "acme_wins", 1, pin_epoch=1)
    engagement = json.loads((issue_root / "engagement.json").read_text(encoding="utf-8"))
    assert engagement["sent"] is False and engagement["publication"] == "manual publish"
    assert "manual publish" in (edition_root / "engagement.md").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="verified publish"):
        record_read_summary(replace(metric, read_id="read-vertex"), summary, edition_root=tmp_path)


@pytest.mark.parametrize(("current", "published", "missing_time"), [("0.1", None, False), ("7.0", None, False), ("7.1", "7.1", False), ("7.0", "6.0", False), ("7.0", "0.0", False), ("7.0", "7.0", True)])
def test_manual_metrics_refuse_pin_without_matching_positive_published_version(tmp_path: Path, current: str, published: str | None, missing_time: bool) -> None:
    programs = _programs(tmp_path)
    edition_root = programs / "acme" / "magazine" / "editions" / "acme_wins"
    issue_root = edition_root / "issues" / "issue_001"
    issue_root.mkdir(parents=True)
    (issue_root / "plan.yaml").write_text("schema_version: '1.0'\nedition_id: acme_wins\nissue: 1\npublication: manual\n")
    plan = replace(_plan(), read_id="read-pin", purpose="pin")
    payload = _summary(plan)
    payload.update(version=current, latest_published_version=published)
    if missing_time:
        payload["published_at"] = None
    payload["summary_digest"] = hashlib.sha256(_canonical({key: value for key, value in payload.items() if key != "summary_digest"})).hexdigest()
    record_read_summary(plan, load_read_summary(plan, payload), edition_root=edition_root)
    metric = replace(plan, read_id="read-metrics", purpose="metrics")
    summary = ReadSummary(metric.read_id, "metrics", 1, NOW, "agent", (), {"page": dict(plan.target), "lifetime": {"views": 1, "unique_viewers": 1, "complete": True}}, "")
    with pytest.raises(ValueError, match="fresh pin"):
        record_read_summary(metric, summary, edition_root=edition_root)


def test_manual_minor_draft_binds_published_major_and_republish_keeps_anchor(tmp_path: Path) -> None:
    from src.core.magazine.metrics import resolve_metric_anchor
    programs = _programs(tmp_path)
    edition_root = programs / "acme" / "magazine" / "editions" / "acme_wins"
    issue_root = edition_root / "issues" / "issue_001"
    issue_root.mkdir(parents=True)
    (issue_root / "plan.yaml").write_text("schema_version: '1.0'\nedition_id: acme_wins\nissue: 1\npublication: manual\n")
    plan = replace(_plan(), read_id="read-pin", purpose="pin")
    payload = _summary(plan)
    payload.update(version="7.1", latest_published_version="7.0", published_at="2026-12-12T20:00:00Z", latest_published_version_at="2026-12-12T19:00:00Z")
    payload["summary_digest"] = hashlib.sha256(_canonical({key: value for key, value in payload.items() if key != "summary_digest"})).hexdigest()
    record_read_summary(plan, load_read_summary(plan, payload), edition_root=edition_root)
    metric = replace(plan, read_id="read-metrics", purpose="metrics")
    def observation(version: str, published: str) -> ReadSummary:
        return ReadSummary(metric.read_id, "metrics", metric.pin_epoch, NOW, "agent", (), {"page": dict(plan.target), "version": version, "latest_published_version": published, "lifetime": {"views": 1, "unique_viewers": 1, "complete": True}}, "")
    record_read_summary(metric, observation("7.1", "7.0"), edition_root=edition_root)
    with pytest.raises(ValueError, match="matching manual publication pin"):
        record_read_summary(replace(metric, read_id="wrong-page"), replace(observation("7.1", "7.0"), fields={"page": {**plan.target, "item_id": "wrong"}, "version": "7.1"}), edition_root=edition_root)
    rows = magazine_records.load_issue(programs / "acme", "acme_wins", 1)
    assert resolve_metric_anchor(issue_root, plan={"publication": "manual"}, release=None, pin=dict(rows.receipts[0])).isoformat() == "2026-12-12T19:00:00+00:00"
    anchor = json.loads((issue_root / "metric_anchor.json").read_text())
    assert anchor["published_version"] == "7.0"
    record_read_summary(replace(metric, read_id="republished"), replace(observation("8.0", "8.0"), read_id="republished"), edition_root=edition_root)
    record_read_summary(replace(metric, read_id="changed-publication"), replace(observation("7.1", "8.0"), read_id="changed-publication"), edition_root=edition_root)
    fresh = replace(plan, read_id="fresh-pin", pin_epoch=2)
    payload.update(read_id=fresh.read_id, pin_epoch=2, version="8.0", latest_published_version="8.0", published_at="2026-12-12T21:00:00Z", latest_published_version_at="2026-12-12T21:00:00Z")
    payload["summary_digest"] = hashlib.sha256(_canonical({key: value for key, value in payload.items() if key != "summary_digest"})).hexdigest()
    record_read_summary(fresh, load_read_summary(fresh, payload), edition_root=edition_root)
    metric = replace(metric, read_id="fresh-metrics", pin_epoch=2)
    record_read_summary(metric, observation("8.0", "8.0"), edition_root=edition_root)
    rows = magazine_records.load_issue(programs / "acme", "acme_wins", 1)
    assert resolve_metric_anchor(issue_root, plan={"publication": "manual"}, release=None, pin=dict(rows.receipts[-1])).isoformat() == "2026-12-12T19:00:00+00:00"


def test_manual_pin_preserves_explicit_null_publication_time(tmp_path: Path) -> None:
    programs = _programs(tmp_path)
    edition_root = programs / "acme" / "magazine" / "editions" / "acme_wins"
    issue_root = edition_root / "issues" / "issue_001"
    issue_root.mkdir(parents=True)
    (issue_root / "plan.yaml").write_text("publication: manual\n")
    plan = replace(_plan(), read_id="read-pin", purpose="pin")
    payload = _summary(plan)
    payload.update(version="7.0", latest_published_version="7.0", latest_published_version_at=None)
    payload["summary_digest"] = hashlib.sha256(_canonical({key: value for key, value in payload.items() if key != "summary_digest"})).hexdigest()
    record_read_summary(plan, load_read_summary(plan, payload), edition_root=edition_root)
    rows = magazine_records.load_issue(programs / "acme", "acme_wins", 1)
    assert "latest_published_version_at" in rows.receipts[0]
    assert rows.receipts[0]["latest_published_version_at"] is None
    assert rows.receipts[0]["published_at"] == "2026-12-12T21:00:00Z"
    metric = replace(plan, read_id="read-metrics", purpose="metrics")
    summary = ReadSummary(metric.read_id, "metrics", 1, NOW, "agent", (), {"page": dict(plan.target), "lifetime": {"views": 1, "unique_viewers": 1, "complete": True}}, "")
    with pytest.raises(ValueError, match="fresh pin"):
        record_read_summary(metric, summary, edition_root=edition_root)


def test_publish_same_second_is_accepted_but_earlier_second_refused(tmp_path: Path) -> None:
    plan = replace(_plan(), purpose="publish")
    payload = _summary(plan)
    payload.update(version="8.0", latest_published_version="8.0")
    payload["summary_digest"] = hashlib.sha256(_canonical({key: value for key, value in payload.items() if key != "summary_digest"})).hexdigest()
    summary = load_read_summary(plan, payload)
    binding = {"render_digest": "a" * 64, "archive_digest": "b" * 64, "page": dict(plan.target), "page_version": "7.1", "approved_at": "2026-12-12T22:01:00.900000Z", "draft_observation_id": "intent-1"}
    record_read_summary(plan, summary, edition_root=tmp_path, publish_binding=binding)
    with pytest.raises(ValueError, match="predates"):
        record_read_summary(replace(plan, read_id="earlier"), summary, edition_root=tmp_path, publish_binding={**binding, "approved_at": "2026-12-12T22:01:01Z"})


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda value: value.__setitem__("schema_version", "2.0"), "schema"),
        (lambda value: value.__setitem__("intent_id", "other"), "intent_id"),
        (lambda value: value.__setitem__("pin_epoch", 2), "pin_epoch"),
        (
            lambda value: value.__setitem__(
                "page", {"site": "other", "list_id": "x", "item_id": "x", "file_name": "x"}
            ),
            "page",
        ),
        (
            lambda value: value.__setitem__("provider_error_code", "bad code"),
            "error code",
        ),
        (lambda value: value.__setitem__("field_hashes", []), "field_hashes"),
        (lambda value: value.__setitem__("outcome", "unknown"), "outcome"),
        (
            lambda value: value.__setitem__(
                "observed_at", "2026-12-12T18:00:00Z"
            ),
            "issuance",
        ),
        (
            lambda value: value.__setitem__(
                "observed_at", "2099-12-12T20:00:00Z"
            ),
            "future",
        ),
    ],
)
def test_save_download_refuses_mismatched_binding(
    tmp_path: Path,
    change,
    message: str,
) -> None:
    intent = {
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "issued_at": "2026-12-12T19:00:00Z",
        "expires_at": "2026-12-12T22:00:00Z",
        "target": {
            "site": "site",
            "list_id": "list",
            "item_id": "42",
            "file_name": "Example.aspx",
        },
    }
    observation = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "outcome": "failed",
        "observed_at": "2026-12-12T20:00:00Z",
        "page": intent["target"],
        "version": "7.0",
        "field_hashes": {},
        "provider_error_code": None,
    }
    change(observation)
    with pytest.raises(ValueError, match=message):
        record_save_observation(
            receipts_path=tmp_path / "receipts.jsonl",
            intent=intent,
            observation=observation,
            download_bytes=b"{}",
            expected_render_digest="a" * 64,
            expected_field_hashes={},
        )


@pytest.mark.parametrize(
    ("version", "version_changed"),
    [
        ("not-a-version", True),
        ("6.9", True),
        ("7.0", True),
        ("7.2", False),
    ],
)
def test_save_download_refuses_nonadvancing_version(
    tmp_path: Path,
    version: str,
    version_changed: bool,
) -> None:
    intent = {
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "expected_version": "7.0",
        "issued_at": "2026-12-12T19:00:00Z",
        "expires_at": "2099-12-12T22:00:00Z",
    }
    observation = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "outcome": "saved",
        "page_layout_type": "Article",
        "observed_at": "2026-12-12T20:00:00Z",
        "page": {},
        "checkout_version": "7.1",
        "version": version,
        "version_changed": version_changed,
        "field_hashes": {},
    }
    with pytest.raises(ValueError, match="version"):
        record_save_observation(
            receipts_path=tmp_path / "receipts.jsonl",
            intent=intent,
            observation=observation,
            download_bytes=b"{}",
            expected_render_digest="a" * 64,
            expected_field_hashes={},
        )


@pytest.mark.parametrize("checked_out", [None, True])
def test_save_download_requires_checked_in_sitepage(
    tmp_path: Path,
    checked_out: bool | None,
) -> None:
    intent = {
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "expected_version": "7.0",
        "issued_at": "2026-12-12T19:00:00Z",
        "expires_at": "2099-12-12T22:00:00Z",
    }
    observation = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "outcome": "saved",
        "observed_at": "2026-12-12T20:00:00Z",
        "page": {},
        "checkout_version": "7.1",
        "version": "7.1",
        "checked_out": checked_out,
        "version_changed": True,
        "field_hashes": {},
    }
    with pytest.raises(ValueError, match="checked-in SitePage"):
        record_save_observation(
            receipts_path=tmp_path / "receipts.jsonl",
            intent=intent,
            observation=observation,
            download_bytes=b"{}",
            expected_render_digest="a" * 64,
            expected_field_hashes={},
        )


def test_page_read_refuses_non_boolean_sitepage_checkout_state() -> None:
    plan = replace(_plan(), purpose="publish")
    payload = _summary(plan)
    payload["checked_out"] = None
    payload.pop("summary_digest")
    payload["summary_digest"] = hashlib.sha256(_canonical(payload)).hexdigest()

    with pytest.raises(ValueError, match="checked_out.*boolean"):
        load_read_summary(plan, payload)


@pytest.mark.parametrize(
    "version",
    ["8.1.0", "8.0.1.0", "malformed.0", "8.-1.0"],
)
def test_publish_refuses_non_major_sitepage_versions(version: str) -> None:
    plan = replace(_plan(), purpose="publish")
    summary = load_read_summary(plan, _summary(plan))
    summary = replace(summary, fields={**summary.fields, "version": version})

    record = reads._page_read_record(plan, summary, {}, ())

    assert record["result"] == "mismatch"
    assert "page is not a published major SitePage version" in record["reasons"]


@pytest.mark.parametrize(
    "checkout_version",
    [None, "not-a-version", "6.9", "8.1"],
)
def test_save_download_refuses_invalid_checkout_version(
    tmp_path: Path,
    checkout_version: str | None,
) -> None:
    intent = {
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "expected_version": "7.0",
        "issued_at": "2026-12-12T19:00:00Z",
        "expires_at": "2099-12-12T22:00:00Z",
    }
    observation = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "outcome": "saved",
        "observed_at": "2026-12-12T20:00:00Z",
        "page": {},
        "checkout_version": checkout_version,
        "version": "7.2",
        "version_changed": True,
        "field_hashes": {},
    }
    with pytest.raises(ValueError, match="checkout version|Page version"):
        record_save_observation(
            receipts_path=tmp_path / "receipts.jsonl",
            intent=intent,
            observation=observation,
            download_bytes=b"{}",
            expected_render_digest="a" * 64,
            expected_field_hashes={},
        )


def test_save_download_refuses_invalid_discarded_flag(tmp_path: Path) -> None:
    intent = {
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "issued_at": "2026-12-12T19:00:00Z",
        "expires_at": "2099-12-12T22:00:00Z",
    }
    observation = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "outcome": "failed",
        "discarded": "yes",
        "observed_at": "2026-12-12T20:00:00Z",
        "page": {},
        "version": "7.1",
        "field_hashes": {},
        "render_digest": "a" * 64,
    }
    with pytest.raises(ValueError, match="discarded"):
        record_save_observation(
            receipts_path=tmp_path / "receipts.jsonl",
            intent=intent,
            observation=observation,
            download_bytes=b"{}",
            expected_render_digest="a" * 64,
            expected_field_hashes={},
        )


def test_failed_save_download_refuses_mismatched_render_digest(
    tmp_path: Path,
) -> None:
    intent = {
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "issued_at": "2026-12-12T19:00:00Z",
        "expires_at": "2099-12-12T22:00:00Z",
    }
    observation = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "outcome": "failed",
        "step": "save",
        "observed_at": "2026-12-12T20:00:00Z",
        "page": {},
        "version": "7.1",
        "field_hashes": {},
        "render_digest": "b" * 64,
    }
    with pytest.raises(ValueError, match="render digest"):
        record_save_observation(
            receipts_path=tmp_path / "receipts.jsonl",
            intent=intent,
            observation=observation,
            download_bytes=b"{}",
            expected_render_digest="a" * 64,
            expected_field_hashes={},
        )


def test_save_download_refuses_overlong_error_message(tmp_path: Path) -> None:
    intent = {
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "issued_at": "2026-12-12T19:00:00Z",
        "expires_at": "2099-12-12T22:00:00Z",
    }
    observation = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "outcome": "failed",
        "step": "save",
        "observed_at": "2026-12-12T20:00:00Z",
        "page": {},
        "version": "7.1",
        "field_hashes": {},
        "render_digest": "a" * 64,
        "error_message": "x" * 201,
    }
    with pytest.raises(ValueError, match="error_message"):
        record_save_observation(
            receipts_path=tmp_path / "receipts.jsonl",
            intent=intent,
            observation=observation,
            download_bytes=b"{}",
            expected_render_digest="a" * 64,
            expected_field_hashes={},
        )


def test_v3_read_and_intent_records_remain_legacy_reader_compatible(
    tmp_path: Path,
) -> None:
    plan = _plan()
    summary = load_read_summary(plan, _summary(plan))
    receipts_path = record_read_summary(
        plan,
        summary,
        edition_root=tmp_path,
    )
    loaded = load_receipts(receipts_path)
    assert loaded[-1].mode == "check"
    assert loaded[-1].field_hashes
    assert loaded[-1].layout_fingerprint == loaded[-1].field_hashes["layout"]
    assert loaded[-1].signed_in["login"]

    intent = SaveIntent(
        schema_version="3.0",
        intent_id="intent-v3",
        operation=IntentOperation.SAVE,
        principal="CONTOSO\\ved",
        created_at=NOW,
        expires_at=NOW + timedelta(hours=4),
        page=PageIdentity(
            site="https://acme.invalid",
            list_id="list",
            item_id="42",
            file_name="Example.aspx",
        ),
        pin_epoch=1,
        expected_version="7.0",
        layout_fingerprint="a" * 64,
        payload_fingerprint="b" * 64,
        render_digest="c" * 64,
        recorded=OperatorAssertionRef(
            asserted_by="operator",
            asserted_at=NOW,
            principal="CONTOSO\\ved",
        ),
        login="i:0#.f|membership|account_a@example.com",
        os_principal="CONTOSO\\ved",
        pinned_user_id="17",
        field_hashes={"title": "d" * 64},
    )
    record_intent(receipts_path, intent)
    restored = load_intents(receipts_path)
    assert restored[-1].schema_version == "3.0"
    assert restored[-1].login == intent.login


def test_ingress_and_download_refusals(tmp_path: Path) -> None:
    malformed = tmp_path / "malformed.json"
    malformed.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="malformed"):
        reads.ingest_readback(
            source=malformed,
            issue_root=tmp_path / "issue",
            maximum_bytes=20,
        )
    with pytest.raises(ValueError, match="maximum_bytes"):
        reads.ingest_readback(
            source=malformed,
            issue_root=tmp_path / "issue",
            maximum_bytes=0,
        )
    list_file = tmp_path / "list.json"
    list_file.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="one object"):
        reads.ingest_readback(
            source=list_file,
            issue_root=tmp_path / "issue",
            maximum_bytes=20,
        )
    with pytest.raises(ValueError, match="safe name"):
        reads.find_download(
            downloads_dir=tmp_path,
            kind="save",
            identifier="../bad",
            issued_at=NOW,
            maximum_bytes=20,
        )


def test_command_helpers_validate_plans_intents_and_downloads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(magazine_reads, "PROGRAMS_ROOT", _programs(tmp_path))
    with pytest.raises(Exception, match="safe name"):
        magazine_reads._find_plan("acme", "acme_wins", "../bad")
    with pytest.raises(Exception, match="not found"):
        magazine_reads._find_plan("acme", "acme_wins", "missing")
    config_path = (
        tmp_path
        / "programs"
        / "acme"
        / "magazine"
        / "editions"
        / "acme_wins"
        / "edition.yaml"
    )
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["magazine"] = {"downloads_dir": str(tmp_path / "Downloads")}
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    assert downloads_dir(
        load_edition(tmp_path / "programs" / "acme", "acme_wins")
    ) == (
        tmp_path / "Downloads"
    ).resolve()
    receipts: tuple[dict[str, object], ...]
    with pytest.raises(Exception, match="No open save"):
        magazine_reads._open_intent((), "intent-1")
    receipts = (
        {
            "schema_version": "3.0",
            "record_type": "intent",
            "operation": "save",
            "intent_id": "intent-1",
            "issued_at": "2026-12-12T20:00:00Z",
        },
    )
    assert magazine_reads._open_intent(receipts, "intent-1")["intent_id"] == "intent-1"
    with pytest.raises(Exception, match="issued_at"):
        magazine_reads._parse_time(None, "issued_at")
    with pytest.raises(Exception, match="ISO-8601"):
        magazine_reads._parse_time("bad", "issued_at")
    with pytest.raises(Exception, match="UTC offset"):
        magazine_reads._parse_time("2026-12-12T20:00:00", "issued_at")


def test_read_command_routes_agent_and_invalid_purposes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = replace(_plan(), read_id="agent-read", runner="agent")
    monkeypatch.setattr(magazine_reads, "resolve_read_plan", lambda *args, **kwargs: plan)
    monkeypatch.setattr(
        magazine_reads,
        "write_read_program",
        lambda *args, **kwargs: (
            tmp_path / "plan.json",
            tmp_path / "read_guest.js",
        ),
    )
    magazine_reads.read_command(
        " acme ",
        " acme_wins ",
        1,
        "check",
        None,
        "1, 2",
    )
    assert "read_guest.js" in capsys.readouterr().out
    with pytest.raises(Exception, match="purpose"):
        magazine_reads.read_command(
            "acme",
            "acme_wins",
            1,
            "other",
            None,
            None,
        )


def test_record_read_command_handles_console_download_and_intake(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[no-untyped-def]
            value = NOW + timedelta(minutes=2)
            return value if tz is not None else value.replace(tzinfo=None)

    monkeypatch.setattr(reads, "datetime", FrozenDateTime)
    programs = _programs(tmp_path, intake=True)
    monkeypatch.setattr(magazine_reads, "PROGRAMS_ROOT", programs)
    plan_path, _wrapper = write_read_program(
        replace(
            resolve_read_plan(_pin_request(), programs_root=programs, now=NOW),
            runner="console",
        ),
        programs_root=programs,
    )
    plan = load_read_plan(plan_path)
    payload = _summary(plan)
    payload["page"] = {
        **payload["page"],
        "item_id": "42",
        "url": plan.target["page_url"],
    }
    payload["calls"] = [
        {"url_key": key, "outcome": "ok", "code": None}
        for key, _url in plan.urls
    ]
    payload["summary_digest"] = hashlib.sha256(_canonical(
        {key: value for key, value in payload.items() if key != "summary_digest"}
    )).hexdigest()
    source = tmp_path / "download.json"
    source.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(
        magazine_reads, "_find_plan", lambda *_args: plan_path
    )
    monkeypatch.setattr(
        magazine_reads, "find_download", lambda **_kwargs: source
    )
    magazine_reads.record_read_command(
        "acme", "acme_wins", plan.read_id, None
    )
    assert not source.exists()

    intake_plan = replace(
        plan,
        read_id="read-intake",
        purpose="intake-index",
        pin_epoch=0,
        issue=None,
        target={"site": "https://site", "list_id": "list"},
        root_relative=("intake", "list", "reads", "read-intake"),
    )
    intake_payload = {
        "schema_version": "3.0",
        "read_id": intake_plan.read_id,
        "purpose": "intake-index",
        "pin_epoch": 0,
        "observed_at": "2026-12-12T22:01:00Z",
        "runner": intake_plan.runner,
        "calls": [
            {"url_key": key, "outcome": "ok", "code": None}
            for key, _url in intake_plan.urls
        ],
        "list_id": "list",
        "complete": True,
        "count": 0,
        "signed_in": {"id": "1", "login": "login", "email": "email"},
        "rows": [],
    }
    intake_payload["summary_digest"] = hashlib.sha256(_canonical(
        intake_payload
    )).hexdigest()
    intake_file = tmp_path / "intake.json"
    intake_file.write_text(json.dumps(intake_payload), encoding="utf-8")
    monkeypatch.setattr(
        magazine_reads, "load_read_plan", lambda _path: intake_plan
    )
    intake_plan_path = tmp_path / "intake-plan" / "plan.json"
    intake_plan_path.parent.mkdir()
    intake_plan_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        magazine_reads, "_find_plan", lambda *_args: intake_plan_path
    )
    imported: list[dict[str, object]] = []
    monkeypatch.setattr(
        magazine_reads,
        "import_intake_read",
        lambda _root, value: imported.append(dict(value)),
    )
    magazine_reads.record_read_command(
        "acme", "acme_wins", intake_plan.read_id, intake_file
    )
    assert imported


def test_record_read_command_refuses_unusable_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _plan()
    plan_path = tmp_path / "editions" / "id" / "issues" / "issue_001"
    plan_path.mkdir(parents=True)
    path = plan_path / "plan.json"
    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(magazine_reads, "_find_plan", lambda *_args: path)
    monkeypatch.setattr(magazine_reads, "load_read_plan", lambda _path: plan)
    with pytest.raises(Exception, match="missing"):
        magazine_reads.record_read_command("acme", "acme_wins", plan.read_id, None)
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"x" * (64 * 1024 + 1))
    with pytest.raises(Exception, match="64 KB"):
        magazine_reads.record_read_command(
            "acme", "acme_wins", plan.read_id, bad
        )
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(Exception, match="malformed"):
        magazine_reads.record_read_command(
            "acme", "acme_wins", plan.read_id, bad
        )
    bad.write_text("[]", encoding="utf-8")
    with pytest.raises(Exception, match="one JSON object"):
        magazine_reads.record_read_command(
            "acme", "acme_wins", plan.read_id, bad
        )


def test_record_draft_command_reconciles_download_and_refuses_changed_render(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs = _programs(tmp_path)
    monkeypatch.setattr(magazine_reads, "PROGRAMS_ROOT", programs)
    intent = {
        "intent_id": "intent-1",
        "issued_at": "2026-12-12T20:00:00Z",
        "render_digest": "a" * 64,
    }
    download = tmp_path / "vertex-save-intent-1.json"
    download.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        magazine_reads, "_open_intent", lambda *_args: intent
    )
    monkeypatch.setattr(
        magazine_reads, "find_download", lambda **_kwargs: download
    )
    monkeypatch.setattr(
        magazine_reads,
        "_expected_save_fields",
        lambda *_args, **_kwargs: ("a" * 64, {}),
    )
    monkeypatch.setattr(
        magazine_reads,
        "record_save_observation",
        lambda **_kwargs: {"outcome": "match", "version": "7.1"},
    )
    magazine_reads.record_draft_command(
        "acme", "acme_wins", 1, "intent-1", None
    )
    assert not download.exists()
    monkeypatch.setattr(
        magazine_reads,
        "_expected_save_fields",
        lambda *_args, **_kwargs: ("b" * 64, {}),
    )
    explicit = tmp_path / "save.json"
    explicit.write_text("{}", encoding="utf-8")
    with pytest.raises(Exception, match="render changed"):
        magazine_reads.record_draft_command(
            "acme", "acme_wins", 1, "intent-1", explicit
        )


def test_low_level_read_helpers_cover_refusal_and_idempotent_paths(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="UTC offset"):
        reads._wire_time(datetime(2026, 12, 12))
    with pytest.raises(ValueError, match="ISO-8601"):
        reads._parse_time("bad", "time")
    with pytest.raises(ValueError, match="UTC offset"):
        reads._parse_time("2026-12-12T00:00:00", "time")
    with pytest.raises(ValueError, match="existing file"):
        reads._read_bounded(tmp_path / "missing", 10)
    too_large = tmp_path / "large"
    too_large.write_bytes(b"x" * 11)
    with pytest.raises(ValueError, match="64 KB"):
        reads._read_bounded(too_large, 10)

    journal = tmp_path / "records.jsonl"
    record = {
        "schema_version": "3.0",
        "read_id": "read-1",
        "observed_at": "2026-12-12T20:00:00Z",
        "window": "lifetime",
        "views": 1,
        "unique_viewers": 1,
        "complete": True,
    }
    assert magazine_records.append_issue_record(
        journal,
        record,
        issue=1,
        kind="metric",
        identity=("read_id", "day", "window"),
    )
    assert not magazine_records.append_issue_record(
        journal,
        record,
        issue=1,
        kind="metric",
        identity=("read_id", "day", "window"),
    )
    with pytest.raises(ValueError, match="different bytes"):
        magazine_records.append_issue_record(
            journal,
            {**record, "views": 2},
            issue=1,
            kind="metric",
            identity=("read_id", "day", "window"),
        )
    journal.write_text("[]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="object"):
        magazine_records.append_issue_record(
            journal,
            record,
            issue=1,
            kind="metric",
            identity=("read_id", "day", "window"),
        )


def test_low_level_page_and_metric_helpers_refuse_invalid_states() -> None:
    plan = _plan()
    summary = ReadSummary(
        plan.read_id,
        "check",
        1,
        NOW,
        "agent",
        (),
        {"page": {}, "hashes": {}},
        "",
    )
    with pytest.raises(ValueError, match="signed-in"):
        reads._page_read_record(plan, summary, {}, Path("missing"))
    assert reads._latest_reference_hashes(Path("missing")) is None
    assert reads._valid_metric({"views": True, "unique_viewers": 1, "complete": True}) is False
    with pytest.raises(ValueError, match="no valid metric"):
        reads._metric_records(
            ReadSummary(
                plan.read_id,
                "metrics",
                1,
                NOW,
                "agent",
                (),
                {"lifetime": None, "daily": []},
                "",
            )
        )
    with pytest.raises(ValueError, match="query or fragment"):
        reads._contained_page_url(
            "https://acme.invalid/teams/example",
            "https://acme.invalid/teams/example/page.aspx?query=1",
        )
    assert reads._page_url_from_identity(
        {"site": "https://acme.invalid", "file_name": "Page.aspx"}
    ).endswith("Page.aspx")


def test_write_and_plan_load_refuse_size_and_schema_edges(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs = _programs(tmp_path)
    plan = resolve_read_plan(_pin_request(), programs_root=programs, now=NOW)
    with pytest.raises(ValueError, match="64 KB"):
        write_read_program(
            replace(plan, target={"large": "x" * (64 * 1024)}),
            programs_root=programs,
        )
    path, _wrapper = write_read_program(plan, programs_root=programs)
    raw = json.loads(path.read_text(encoding="utf-8"))
    for key, value in (
        ("target", []),
        ("urls", [None]),
    ):
        changed = dict(raw)
        changed[key] = value
        path.write_text(json.dumps(changed), encoding="utf-8")
        with pytest.raises(ValueError):
            load_read_plan(path)
    path.unlink()
    path.write_bytes(b"x" * (64 * 1024 + 1))
    with pytest.raises(ValueError, match="64 KB"):
        load_read_plan(path)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda value: value.__setitem__("calls", [None]), "call"),
        (
            lambda value: value.__setitem__(
                "calls", [{"url_key": "item", "outcome": "bad", "code": None}]
            ),
            "outcome",
        ),
        (
            lambda value: value.__setitem__(
                "calls",
                [{"url_key": "item", "outcome": "ok", "code": "bad code"}],
            ),
            "code",
        ),
        (
            lambda value: value["page"].__setitem__("site", "https://other.invalid"),
            "site",
        ),
        (
            lambda value: value["page"].__setitem__("url", "https://other.invalid"),
            "URL",
        ),
        (
            lambda value: value["page"].__setitem__("item_id", "other"),
            "item_id",
        ),
    ],
)
def test_summary_refuses_call_and_target_errors(mutation, message: str) -> None:
    plan = _plan()
    payload = _summary(plan)
    mutation(payload)
    with pytest.raises(ValueError, match=message):
        load_read_summary(plan, payload)


def test_summary_purpose_fields_cover_intake_and_metrics_failures() -> None:
    plan = _plan()
    for purpose, fields, message in (
        ("metrics", {}, "page"),
        ("metrics", {"page": {}, "lifetime": [], "daily": []}, "lifetime"),
        ("metrics", {"page": {}, "lifetime": None, "daily": {}}, "daily"),
        ("intake-index", {}, "missing list_id"),
        (
            "intake-index",
            {
                "list_id": "list",
                "complete": 1,
                "count": 0,
                "signed_in": {},
                "rows": [],
            },
            "boolean",
        ),
        (
            "intake-index",
            {
                "list_id": "list",
                "complete": True,
                "count": False,
                "signed_in": {},
                "rows": [],
            },
            "count",
        ),
        ("intake-content", {"list_id": "list", "rows": {}}, "invalid"),
    ):
        with pytest.raises(ValueError, match=message):
            reads._validate_purpose_fields(
                ReadSummary(
                    plan.read_id,
                    purpose,  # type: ignore[arg-type]
                    1,
                    NOW,
                    "agent",
                    (),
                    fields,
                    "",
                )
            )


def test_read_records_cover_mismatch_and_idempotence_branches(
    tmp_path: Path,
) -> None:
    plan = _plan()
    payload = _summary(plan)
    summary = load_read_summary(plan, payload)
    mismatched = replace(
        summary,
        fields={
            **summary.fields,
            "checkout_user_id": "18",
            "latest_published_version": "7.1",
        },
    )
    record_path = tmp_path / "receipts.jsonl"
    first = reads._page_read_record(
        replace(
            plan,
            purpose="publish",
            target={**plan.target, "expected_version": "7.2"},
        ),
        mismatched,
        {},
        record_path,
    )
    assert "checked out by another user" not in first["reasons"]
    assert "expected page version is not current" in first["reasons"]
    assert "no verified draft reference" in first["reasons"]
    checked_out_to_current_user = replace(
        summary,
        fields={
            **summary.fields,
            "checkout_user_id": str(summary.fields["signed_in"]["id"]),  # type: ignore[index]
        },
    )
    checked = reads._page_read_record(
        plan,
        checked_out_to_current_user,
        {},
        (),
    )
    assert "PAGE CHECKED OUT" not in checked["reasons"]
    record_path.write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "record_type": "observation",
                "read_id": "read-draft",
                "kind": "draft",
                "intent_id": "intent-draft",
                "pin_epoch": 1,
                "observed_at": "2026-12-12T21:00:00Z",
                "outcome": "match",
                "version": "7.1",
                "field_hashes": {"canvas": "different"},
                "projection_match": True,
                "download_sha256": "0" * 64,
            }
        ) + "\n",
        encoding="utf-8",
    )
    changed = reads._page_read_record(plan, summary, {}, record_path)
    assert changed["reasons"] == ["field hashes changed"]
    assert reads._latest_draft_version(record_path) == "7.1"


def test_page_read_record_rejects_checked_out_sitepage() -> None:
    plan = replace(_plan(), purpose="publish")
    summary = load_read_summary(plan, _summary(plan))
    checked_out = replace(
        summary,
        fields={**summary.fields, "checked_out": True},
    )

    record = reads._page_read_record(plan, checked_out, {}, ())

    assert record["result"] == "mismatch"
    assert "page is checked out" in record["reasons"]
    assert record["checked_out"] is True


def test_new_matching_page_receipt_requires_checked_in_sitepage(
    tmp_path: Path,
) -> None:
    record = {
        "schema_version": "3.0",
        "record_type": "observation",
        "kind": "publish",
        "read_id": "read-publish",
        "pin_epoch": 1,
        "observed_at": "2026-12-12T22:01:00Z",
        "result": "match",
        "reasons": [],
    }

    with pytest.raises(ValueError, match="checked-in SitePage"):
        magazine_records.append_issue_record(
            tmp_path / "receipts.jsonl",
            record,
            issue=1,
            kind="receipt",
            identity=("read_id", "day", "window"),
        )


def test_new_matching_save_receipt_requires_checked_in_sitepage(
    tmp_path: Path,
) -> None:
    record = {
        "schema_version": "3.0",
        "record_type": "observation",
        "kind": "draft",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "observed_at": "2026-12-12T22:01:00Z",
        "outcome": "match",
        "version": "7.1",
        "field_hashes": {},
        "projection_match": True,
        "download_sha256": "0" * 64,
    }

    with pytest.raises(ValueError, match="checked-in SitePage"):
        magazine_records.append_save_observation(
            tmp_path / "receipts.jsonl",
            record,
        )


def test_read_record_ignores_list_checkout_columns_for_page_state(
    tmp_path: Path,
) -> None:
    plan = replace(_plan(), purpose="publish")
    payload = _summary(plan)
    payload["version"] = "8.0"
    payload["latest_published_version"] = "8.0"
    payload["published_at"] = "2026-12-12T20:30:00Z"
    payload["summary_digest"] = hashlib.sha256(
        _canonical(
            {
                key: value
                for key, value in payload.items()
                if key != "summary_digest"
            }
        )
    ).hexdigest()
    summary = load_read_summary(plan, payload)
    checkout_only = replace(
        summary,
        fields={
            **summary.fields,
            "checkout_user_id": "different-user",
        },
    )
    draft = {
        "schema_version": "3.0",
        "record_type": "observation",
        "kind": "draft",
        "outcome": "match",
        "field_hashes": payload["hashes"],
    }

    record = reads._page_read_record(plan, checkout_only, {}, (draft,))

    assert record["result"] == "match"
    assert record["reasons"] == []


@pytest.mark.parametrize("purpose", ("check", "publish"))
def test_page_read_keeps_raw_hashes_and_strict_fields(purpose: str) -> None:
    plan = replace(_plan(), purpose=purpose)
    payload = _summary(plan)
    if purpose == "publish":
        payload["version"] = "8.0"
        payload["latest_published_version"] = "8.0"
    summary = load_read_summary(plan, {
        **payload, "summary_digest": hashlib.sha256(_canonical({
            key: value for key, value in payload.items() if key != "summary_digest"
        })).hexdigest(),
    })
    hashes = dict(payload["hashes"])
    draft = {
        "kind": "draft", "outcome": "match",
        "field_hashes": {**hashes, "canvas": "a" * 64},
    }
    assert reads._page_read_record(plan, summary, {}, (draft,))["result"] == "mismatch"
    assert reads._page_read_record(plan, summary, {}, (draft,))["field_hashes"] == hashes
    draft["field_hashes"] = hashes
    assert reads._page_read_record(plan, summary, {}, (draft,))["result"] == "match"
    for change in ({"checked_out": True},
                   {"hashes": {**hashes, "description": "d" * 64}}):
        changed = replace(summary, fields={**summary.fields, **change})
        assert reads._page_read_record(plan, changed, {}, (draft,))["result"] == "mismatch"


def test_save_recording_keeps_raw_hashes_and_rejects_unproven_canvas(tmp_path: Path) -> None:
    hashes = {key: hashlib.sha256(key.encode()).hexdigest()
              for key in ("title", "topic", "banner", "description", "canvas", "layout")}
    intent = {
        "intent_id": "intent-1", "pin_epoch": 1, "expected_version": "7.0",
        "issued_at": "2026-12-12T19:00:00Z", "expires_at": "2026-12-12T22:00:00Z",
        "login": "account", "pinned_user_id": "17", "layout_hash": hashes["layout"],
    }
    observation = {
        "schema_version": "3.0", "record_type": "save_observation",
        "intent_id": "intent-1", "pin_epoch": 1, "outcome": "saved",
        "page_layout_type": "Article",
        "observed_at": "2026-12-12T20:00:00Z", "checkout_version": "7.1",
        "version": "7.2", "checked_out": False, "field_hashes": {**hashes, "canvas": "a" * 64},
        "render_digest": "b" * 64,
    }
    kwargs = {
        "receipts_path": tmp_path / "receipts.jsonl", "intent": intent,
        "download_bytes": b"{}", "expected_render_digest": "b" * 64,
        "expected_field_hashes": hashes, "expected_canvas_hashes": ("a" * 64,),
    }
    record = record_save_observation(observation=observation, **kwargs)
    assert record["outcome"] == "match"
    assert record["field_hashes"]["canvas"] == "a" * 64
    for change in (
        {"field_hashes": {**observation["field_hashes"], "canvas": "f" * 64}},
        {"field_hashes": {**observation["field_hashes"], "layout": "e" * 64}},
    ):
        kwargs["receipts_path"] = tmp_path / ("receipts-" + str(len(list(tmp_path.iterdir()))) + ".jsonl")
        result = record_save_observation(observation={**observation, **change}, **kwargs)
        assert result["outcome"] == "mismatch"


def test_save_observation_covers_payload_codes_and_closed_id_binding(
    tmp_path: Path,
) -> None:
    intent = {
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "expected_version": "7.0",
        "issued_at": "2026-12-12T19:00:00Z",
        "expires_at": "2026-12-12T22:00:00Z",
        "payload_fingerprint": "a" * 64,
        "login": "i:0#.f|membership|account_a@example.com",
        "pinned_user_id": "17",
        "layout_hash": "c" * 64,
    }
    observation = {
        "schema_version": "3.0",
        "record_type": "save_observation",
        "intent_id": "intent-1",
        "pin_epoch": 1,
        "outcome": "saved",
        "page_layout_type": "Article",
        "observed_at": "2026-12-12T20:00:00Z",
        "checkout_version": "7.1",
        "version": "7.2",
        "checked_out": False,
        "field_hashes": {"layout": "c" * 64},
        "render_digest": "b" * 64,
        "payload_fingerprint": "wrong",
    }
    with pytest.raises(ValueError, match="payload fingerprint"):
        record_save_observation(
            receipts_path=tmp_path / "receipts.jsonl",
            intent=intent,
            observation=observation,
            download_bytes=b"{}",
            expected_render_digest="b" * 64,
            expected_field_hashes={"layout": "c" * 64},
        )
    observation["payload_fingerprint"] = "a" * 64
    first = record_save_observation(
        receipts_path=tmp_path / "receipts.jsonl",
        intent=intent,
        observation=observation,
        download_bytes=b"{}",
        expected_render_digest="b" * 64,
        expected_field_hashes={"layout": "c" * 64},
    )
    assert first["outcome"] == "match"
    assert record_save_observation(
        receipts_path=tmp_path / "receipts.jsonl",
        intent=intent,
        observation=observation,
        download_bytes=b"{}",
        expected_render_digest="b" * 64,
        expected_field_hashes={"layout": "c" * 64},
    ) == first
    with pytest.raises(ValueError, match="closed"):
        record_save_observation(
            receipts_path=tmp_path / "receipts.jsonl",
            intent=intent,
            observation=observation,
            download_bytes=b"different",
            expected_render_digest="b" * 64,
            expected_field_hashes={"layout": "c" * 64},
        )


def test_find_download_and_publish_reference_refusals(tmp_path: Path) -> None:
    for kind in ("other", "save"):
        kwargs = {
            "downloads_dir": tmp_path,
            "kind": kind,
            "identifier": "intent",
            "issued_at": NOW,
            "maximum_bytes": 1 if kind == "save" else 0,
        }
        with pytest.raises(ValueError):
            reads.find_download(**kwargs)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="issuance"):
        reads.find_download(
            downloads_dir=tmp_path,
            kind="save",
            identifier="intent",
            issued_at=datetime(2026, 12, 12),
            maximum_bytes=1,
        )
    receipts = tmp_path / "receipts.jsonl"
    receipts.write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "record_type": "observation",
                "read_id": "read-publish",
                "kind": "publish",
                "pin_epoch": 1,
                "observed_at": "2026-12-12T22:00:00Z",
                "result": "mismatch",
                "reasons": [],
            }
        ) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="verified publish"):
        plan = _plan()
        reads._require_verified_publish(
            receipts,
            plan,
            ReadSummary(
                plan.read_id,
                plan.purpose,
                plan.pin_epoch,
                plan.issued_at,
                plan.runner,
                (),
                {"page": dict(plan.target)},
                "",
            ),
        )


def test_downloads_and_draft_command_cover_platform_and_invalid_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs = _programs(tmp_path)
    monkeypatch.setattr(magazine_reads, "PROGRAMS_ROOT", programs)
    config_path = (
        programs / "acme" / "magazine" / "editions" / "acme_wins" / "edition.yaml"
    )
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["magazine"] = {"downloads_dir": ""}
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match="downloads_dir"):
        load_edition(programs / "acme", "acme_wins")

    receipts = tmp_path / "receipts.jsonl"
    with pytest.raises(Exception, match="non-object"):
        magazine_reads._open_intent(([],), "intent-1")  # type: ignore[arg-type]
    with pytest.raises(Exception, match="LEGACY"):
        magazine_reads._open_intent(
            ({"schema_version": "2.0", "record_type": "intent"},),
            "intent-1",
        )
    receipts = (
        {"schema_version": "2.0", "record_type": "observation"},
        {"schema_version": "3.0", "record_type": "intent",
         "operation": "save", "intent_id": "intent-1"},
    )
    assert magazine_reads._open_intent(receipts, "intent-1")["intent_id"] == (
        "intent-1"
    )
    issue = tmp_path / "issue"
    with pytest.raises(Exception, match="render revision"):
        magazine_reads._expected_save_fields(issue)
    render = issue / "render" / "rev_1"
    render.mkdir(parents=True)
    render.joinpath("manifest.json").write_text(
        json.dumps({}), encoding="utf-8"
    )
    render.joinpath("payload.json").write_text(
        json.dumps(
            {
                "Title": "x",
                "BannerImageUrl": "/banner.png",
                "CanvasContent1": "[]",
                "LayoutWebpartsContent": "",
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(Exception, match="render_digest"):
        magazine_reads._expected_save_fields(issue)
    render.joinpath("manifest.json").write_text(
        json.dumps({"render_digest": "d" * 64}),
        encoding="utf-8",
    )
    layout = json.dumps([{
        "webPartData": {
            "properties": {
                "title": "x",
                "topicHeader": "Synthetic topic",
                "showTopicHeader": True,
            }
        }
    }])
    render.joinpath("payload.json").write_text(
        json.dumps({
            "Title": "x",
            "TopicHeader": "Synthetic topic",
            "BannerImageUrl": "/banner.png",
            "CanvasContent1": "[]",
            "LayoutWebpartsContent": layout,
        }),
        encoding="utf-8",
    )
    render_digest, field_hashes = magazine_reads._expected_save_fields(issue)
    assert render_digest == "d" * 64
    assert field_hashes["topic"] == hashlib.sha256(
        b""
    ).hexdigest()
    assert magazine_reads._field_text(None) == b""
    assert magazine_reads._field_text({"b": 2, "a": 1}) == b'{"a":1,"b":2}'


def test_missing_config_and_bounded_summary_edges(
    tmp_path: Path,
) -> None:
    programs = _programs(tmp_path)
    edition = (
        programs / "acme" / "magazine" / "editions" / "acme_wins"
    )
    with pytest.raises(ValueError, match="intake configuration"):
        resolve_read_plan(
            ReadRequest("acme", "acme_wins", None, "intake-index"),
            programs_root=programs,
            now=NOW,
        )
    (edition / "edition.yaml").unlink()
    with pytest.raises(ValueError, match="edition.yaml"):
        resolve_read_plan(_pin_request(), programs_root=programs, now=NOW)
    with pytest.raises(ValueError, match="non-empty"):
        reads._required_string("", "value")

    plan = replace(_plan(), issued_at=NOW + timedelta(hours=1))
    path = tmp_path / "summary.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="malformed"):
        load_read_summary(plan, path)
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="one object"):
        load_read_summary(plan, path)
    path.write_bytes(b"x" * (64 * 1024 + 1))
    with pytest.raises(ValueError, match="64 KB"):
        load_read_summary(plan, path)
    payload = _summary(_plan())
    with pytest.raises(ValueError, match="predates"):
        load_read_summary(plan, payload)


def test_intake_plan_round_trip_and_invalid_issue_path(tmp_path: Path) -> None:
    programs = _programs(tmp_path, intake=True)
    plan = resolve_read_plan(
        ReadRequest("acme", "acme_wins", None, "intake-index"),
        programs_root=programs,
        now=NOW,
    )
    path, _wrapper = write_read_program(plan, programs_root=programs)
    assert path == (
        programs
        / "acme"
        / "magazine"
        / "intake"
        / str(plan.target["list_id"])
        / "reads"
        / plan.read_id
        / "plan.json"
    )
    loaded = load_read_plan(path)
    assert loaded.issue is None
    invalid = tmp_path / "acme" / "magazine" / "editions" / "acme_wins" / "browser" / "x" / "plan.json"
    invalid.parent.mkdir(parents=True)
    invalid.write_bytes(path.read_bytes())
    with pytest.raises((ValueError, IndexError)):
        load_read_plan(invalid)


def test_command_summary_binding_draft_errors_and_plan_ambiguity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    programs = _programs(tmp_path)
    monkeypatch.setattr(magazine_reads, "PROGRAMS_ROOT", programs)
    real_find_plan = magazine_reads._find_plan
    plan = _plan()
    plan_dir = tmp_path / "plans"
    plan_dir.mkdir()
    path = plan_dir / "plan.json"
    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(magazine_reads, "_find_plan", lambda *_args: path)
    monkeypatch.setattr(magazine_reads, "load_read_plan", lambda _path: plan)
    summary_path = plan_dir / "summary.json"
    summary_path.write_bytes(b"different")
    source = tmp_path / "source.json"
    source.write_text(json.dumps(_summary(plan)), encoding="utf-8")
    with pytest.raises(Exception, match="different summary bytes"):
        magazine_reads.record_read_command(
            "acme", "acme_wins", plan.read_id, source
        )

    monkeypatch.setattr(
        magazine_reads,
        "_open_intent",
        lambda *_args: {
            "intent_id": "intent-1",
            "issued_at": "2026-12-12T20:00:00Z",
            "render_digest": "a" * 64,
        },
    )
    large = tmp_path / "large.json"
    large.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    with pytest.raises(Exception, match="2 MB"):
        magazine_reads.record_draft_command(
            "acme", "acme_wins", 1, "intent-1", large
        )
    malformed = tmp_path / "malformed.json"
    malformed.write_text("{", encoding="utf-8")
    with pytest.raises(Exception, match="malformed"):
        magazine_reads.record_draft_command(
            "acme", "acme_wins", 1, "intent-1", malformed
        )
    malformed.write_text("[]", encoding="utf-8")
    with pytest.raises(Exception, match="one JSON object"):
        magazine_reads.record_draft_command(
            "acme", "acme_wins", 1, "intent-1", malformed
        )

    edition = (
        programs / "acme" / "magazine" / "editions" / "acme_wins"
    )
    for parent in (
        edition / "issues" / "issue_001" / "browser" / "same",
        programs / "acme" / "magazine" / "intake" / "list" / "reads" / "same",
    ):
        parent.mkdir(parents=True)
        parent.joinpath("plan.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(magazine_reads, "_find_plan", real_find_plan)
    with pytest.raises(Exception, match="ambiguous"):
        magazine_reads._find_plan("acme", "acme_wins", "same")


def test_journals_publish_checks_and_download_fallbacks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    journal = tmp_path / "journal.jsonl"
    magazine_records.append_issue_record(
        journal,
        {
            "schema_version": "3.0",
            "read_id": "two",
            "observed_at": "2026-12-12T20:00:00Z",
            "window": "lifetime",
            "views": 2,
            "unique_viewers": 2,
            "complete": True,
        },
        issue=1,
        kind="metric",
        identity=("read_id", "day", "window"),
    )
    plan = _plan()
    publish = ReadSummary(
        plan.read_id,
        "publish",
        1,
        NOW,
        "agent",
        (),
        {
            **_summary(plan),
            "latest_published_version": "7.1",
        },
        "",
    )
    record = reads._page_read_record(
        replace(plan, purpose="publish"),
        publish,
        {},
        Path("missing"),
    )
    assert "page is not a published major SitePage version" in record["reasons"]
    with pytest.raises(ValueError, match="missing page"):
        reads._page_read_record(
            plan,
            replace(publish, fields={}),
            {},
            Path("missing"),
        )

    monkeypatch.setattr(
        magazine_downloads,
        "_IS_WINDOWS",
        True,
    )
    monkeypatch.setattr(
        magazine_downloads.ctypes,
        "windll",
        type(
            "Windll",
            (),
            {
                "shell32": type(
                    "Shell",
                    (),
                    {"SHGetKnownFolderPath": staticmethod(
                        lambda *_args: (_ for _ in ()).throw(OSError())
                    )},
                )(),
            },
        )(),
        raising=False,
    )
    monkeypatch.setattr(magazine_downloads.Path, "home", lambda: tmp_path)
    edition = _programs(tmp_path / "other")
    monkeypatch.setattr(magazine_reads, "PROGRAMS_ROOT", edition)
    assert downloads_dir(load_edition(edition / "acme", "acme_wins")) == (
        tmp_path / "Downloads"
    ).resolve()


def test_last_journal_download_and_size_branches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = _plan()
    path = (
        {"schema_version": "3.0", "record_type": "note"},
        {
            "schema_version": "3.0",
            "record_type": "intent",
            "operation": "save",
            "intent_id": "intent-1",
        },
        {
            "schema_version": "3.0",
            "record_type": "observation",
            "kind": "draft",
            "outcome": "match",
            "intent_id": "intent-1",
        },
    )
    with pytest.raises(Exception, match="already closed"):
        magazine_reads._open_intent(path, "intent-1")

    invalid_intent = (
        {
            "schema_version": "3.0",
            "record_type": "intent",
            "operation": "save",
            "intent_id": "other",
        },
    )
    with pytest.raises(Exception, match="No open save intent 'intent-1'"):
        magazine_reads._open_intent(invalid_intent, "intent-1")

    with pytest.raises(ValueError, match="No download"):
        reads.find_download(
            downloads_dir=tmp_path,
            kind="save",
            identifier="missing",
            issued_at=NOW,
            maximum_bytes=10,
        )
    with pytest.raises(ValueError, match="positive integer"):
        reads.find_download(
            downloads_dir=tmp_path,
            kind="save",
            identifier="intent",
            issued_at=NOW,
            maximum_bytes=0,
        )

    pin_path = tmp_path / "pins.jsonl"
    pin_path.write_text(
        "\n"
        + json.dumps(
            {
                "schema_version": "3.0",
                "record_type": "observation",
                "read_id": "read-pin",
                "kind": "pin",
                "result": "mismatch",
                "pin_epoch": 1,
                "observed_at": "2026-12-12T22:00:00Z",
                "reasons": [],
                "page": {},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert reads._latest_pin(pin_path) is None
    assert reads._latest_reference_hashes(pin_path) is None

    programs = _programs(tmp_path / "program")
    oversized = replace(
        resolve_read_plan(_pin_request(), programs_root=programs, now=NOW),
        target={"value": "x" * 70_000},
    )
    with pytest.raises(ValueError, match="64 KB"):
        write_read_program(oversized, programs_root=programs)
    with pytest.raises(ValueError, match="Ingress path"):
        reads.ingest_readback(
            source=tmp_path / "missing",
            issue_root=tmp_path / "issue",
            maximum_bytes=10,
        )
    large = tmp_path / "large.json"
    large.write_bytes(b"x" * 11)
    with pytest.raises(ValueError, match="maximum size"):
        reads.ingest_readback(
            source=large,
            issue_root=tmp_path / "issue",
            maximum_bytes=10,
        )

    bad_path = (
        tmp_path
        / "editions"
        / "id"
        / "issues"
        / "bad"
        / "browser"
        / "id"
        / "plan.json"
    )
    bad_path.parent.mkdir(parents=True)
    bad_path.write_text(
        json.dumps(
            {
                "schema_version": "3.0",
                "read_id": "id",
                "purpose": "check",
                "pin_epoch": 1,
                "issued_at": "2026-12-12T00:00:00Z",
                "expires_at": "2026-12-12T01:00:00Z",
                "runner": "agent",
                "urls": [],
                "target": {},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="issue path"):
        load_read_plan(bad_path)

    oversized_payload = _summary(plan)
    oversized_payload["padding"] = "x" * (64 * 1024)
    with pytest.raises(ValueError, match="64 KB"):
        load_read_summary(plan, oversized_payload)
