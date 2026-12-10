from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

from src.core.magazine import store
from src.core.magazine.renderer import render_issue
from src.core.magazine.store import load_edition, load_plan, resolve_issue
from src.core.people_entity_schema import AliasStatus, CanonicalEntity, EntityAlias


FIXTURE_ROOT = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "magazine"
    / "acme"
)


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_newsletter_render_does_not_change_status_edition_bytes(
    tmp_path: Path,
    monkeypatch,
) -> None:
    program_root = tmp_path / "acme"
    status_path = (
        program_root
        / "editions"
        / "acme_weekly"
        / "issue_001"
        / "rendered.html"
    )
    status_path.parent.mkdir(parents=True)
    status_path.write_bytes(b"<html><body>synthetic weekly status</body></html>\n")
    before = _hash(status_path)
    stamp = datetime(2020, 1, 1, tzinfo=timezone.utc)
    entities = tuple(
        CanonicalEntity(
            "synthetic",
            entity_id,
            "person",
            display_name,
            (
                EntityAlias(
                    entity_id,
                    "legacy",
                    AliasStatus.ACTIVE,
                    None,
                    None,
                    "synthetic",
                    None,
                    stamp,
                    stamp,
                    "synthetic",
                ),
            ),
            "org",
            stamp,
        )
        for entity_id, display_name in (
            ("person_a", "Person A"),
            ("person_b", "Person B"),
        )
    )
    monkeypatch.setattr(
        store,
        "_registry_documents",
        lambda _root: (
            entities,
            (),
            {"person_a": "Person A", "person_b": "Person B"},
            FIXTURE_ROOT / "people_directory.yaml",
        ),
    )

    edition = load_edition(FIXTURE_ROOT, "acme_wins")
    plan = load_plan(FIXTURE_ROOT, "acme_wins", 1)
    issue = resolve_issue(FIXTURE_ROOT, edition, plan)
    render_issue(issue, (), "1.0.0")

    assert status_path.read_bytes().endswith(b"\n")
    assert _hash(status_path) == before
    assert (
        FIXTURE_ROOT / "magazine" / "editions" / "acme_wins"
    ).resolve() != (
        program_root / "editions" / "acme_weekly"
    ).resolve()
