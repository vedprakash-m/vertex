from __future__ import annotations
from tests.support.synthetic_report_source import synthetic_report_root as repo_root

import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

from src.commands.report import generate_report_draft
from src.core.trusted_baseline_store import advance_trusted_baseline
from tests.support.report_test_setup import disable_kusto_in_report_copy, stage_v2_report_workspace
from tests.unit.test_commands_report import _sample_items


EDITION_NAME = "acme_weekly"


def _opt_in(reports_root: Path, edition: str = EDITION_NAME) -> None:
    path = reports_root.parent / "programs" / "acme" / "editions" / f"{edition}.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["carry_forward_prose"] = True
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")


def test_explicit_narrative_seeding_uses_selected_local_source(tmp_path) -> None:
    from tests.unit.test_narrative_store import _selected_artifact_root
    from src.core import narrative_store as store

    root = _selected_artifact_root(tmp_path)
    reports, archive = tmp_path / "reports", tmp_path / "archive"
    store.write_narrative_section("fixture_weekly", 1, "exec_summary", "selected source", reports, programs_root=root)
    state = store.seed_narratives_from_prior(
        "fixture_weekly", target_issue_number=2, source_issue_number=1, valid_filenames={"exec_summary.md"},
        removed_section_ids=set(), reports_root=reports, archive_root=archive, programs_root=root,
    )
    assert state is not None and state.source_path == "program_local"
    assert store.load_narrative_seeding_state("fixture_weekly", 2, reports, programs_root=root) == state
    assert not store.narrative_seeding_disabled("fixture_weekly", 2, reports, programs_root=root)
    assert "selected source" in store.load_narratives("fixture_weekly", 2, reports, programs_root=root)["exec_summary.md"]
    assert not reports.exists()


def test_explicit_narrative_seed_preview_preserves_selected_source(tmp_path) -> None:
    from tests.unit.test_narrative_store import _selected_artifact_root
    from src.core._db import database_read_snapshot
    from src.core import narrative_store as store

    root = _selected_artifact_root(tmp_path)
    reports, archive = tmp_path / "reports", tmp_path / "archive"
    store.write_narrative_section(
        "fixture_weekly",
        1,
        "exec_summary",
        "selected source",
        reports,
        programs_root=root,
    )
    before = {
        path: path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file()
    }

    with database_read_snapshot():
        preview = store.preview_narratives_from_prior(
            "fixture_weekly",
            target_issue_number=2,
            source_issue_number=1,
            valid_filenames={"exec_summary.md"},
            removed_section_ids=set(),
            reports_root=reports,
            archive_root=archive,
            programs_root=root,
        )

    assert preview["exec_summary.md"].strip() == "selected source"
    assert {
        path: path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file()
    } == before


def test_explicit_published_sync_preserves_selected_local_fallback(tmp_path) -> None:
    from tests.unit.test_narrative_store import _selected_artifact_root
    from src.core import narrative_store as store

    root = _selected_artifact_root(tmp_path)
    reports = tmp_path / "reports"
    store.write_narrative_section("fixture_weekly", 1, "exec_summary", "local", reports, programs_root=root)
    result = store.sync_published_baseline_to_target(
        "fixture_weekly", target_issue_number=2, source_issue_number=1, reports_root=reports,
        archive_root=tmp_path / "archive", programs_root=root,
        published_narratives={"ws_delivery.md": "published"}, valid_filenames={"exec_summary.md"},
    )
    assert result is not None
    target = root / "fixture" / "narratives" / "issue_002"
    assert "local" in (target / "exec_summary.md").read_text(encoding="utf-8")
    assert "published" in (target / "ws_delivery.md").read_text(encoding="utf-8")
    assert (target / store.SEEDING_MANIFEST_FILENAME).exists()
    assert store.find_unresolved_scaffold_placeholders("fixture_weekly", 2, reports, programs_root=root) == {}
    assert not reports.exists()


def test_unresolved_scaffold_scan_ignores_removed_sections(tmp_path) -> None:
    from tests.unit.test_narrative_store import _selected_artifact_root
    from src.core import narrative_store as store

    root = _selected_artifact_root(tmp_path)
    reports = tmp_path / "reports"
    store.write_narrative_section(
        "fixture_weekly", 2, "removed", "[Your narrative here]",
        reports, programs_root=root,
    )
    store.write_narrative_section(
        "fixture_weekly", 2, "active", "[Your narrative here]",
        reports, programs_root=root,
    )

    assert store.find_unresolved_scaffold_placeholders(
        "fixture_weekly", 2, reports, programs_root=root,
        removed_sections={"removed"},
    ) == {"ws_active.md": ("[Your narrative here]",)}


def test_generate_report_draft_seeds_narratives_from_trusted_prior_issue(repo_root, tmp_path) -> None:
    reports_root = stage_v2_report_workspace(repo_root, tmp_path)
    _opt_in(reports_root)
    archive_root = tmp_path / "archive"
    disable_kusto_in_report_copy(reports_root)

    prior_dir = reports_root.parent / "programs" / "acme" / "narratives" / "issue_001"
    prior_dir.mkdir(parents=True, exist_ok=True)
    (prior_dir / "exec_summary.md").write_text("Prior exec summary text.", encoding="utf-8")
    advance_trusted_baseline(
        EDITION_NAME,
        1,
        established_at=datetime(2026, 5, 13, 8, 0, tzinfo=timezone.utc),
        established_by="operator",
        editions_root=reports_root.parent / "editions",
        programs_root=reports_root.parent / "programs",
    )

    artifacts = generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=2,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=(tmp_path / "programs"),
        as_of=datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc),
        work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0),
        open_browser=False,
    )

    seeded_exec_summary = (
        reports_root.parent / "programs" / "acme" / "narratives" / "issue_002" / "exec_summary.md"
    ).read_text(encoding="utf-8")
    manifest_payload = json.loads(
        (
            reports_root.parent / "programs" / "acme" / "narratives" / "issue_002" / ".seeding_manifest.json"
        ).read_text(encoding="utf-8")
    )

    assert "<!-- SEEDED from Issue 001" in seeded_exec_summary
    assert "Prior exec summary text." in seeded_exec_summary
    assert artifacts.report.exec_summary_text == "Prior exec summary text."
    assert manifest_payload["source_issue"] == 1
    assert manifest_payload["source_path"] == "program_local"
    assert manifest_payload["files"]["exec_summary.md"]["source_hash"].startswith("sha256:")


def test_generate_report_draft_dry_run_previews_narrative_seed(repo_root, tmp_path) -> None:
    reports_root = stage_v2_report_workspace(repo_root, tmp_path)
    _opt_in(reports_root)
    archive_root = tmp_path / "archive"
    disable_kusto_in_report_copy(reports_root)
    programs_root = tmp_path / "programs"

    prior_dir = programs_root / "acme" / "narratives" / "issue_001"
    prior_dir.mkdir(parents=True, exist_ok=True)
    (prior_dir / "exec_summary.md").write_text(
        "Prior dry-run exec summary.", encoding="utf-8"
    )
    advance_trusted_baseline(
        EDITION_NAME,
        1,
        established_at=datetime(2026, 5, 13, 8, 0, tzinfo=timezone.utc),
        established_by="operator",
        editions_root=tmp_path / "editions",
        programs_root=programs_root,
    )

    artifacts = generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=2,
        dry_run=True,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=programs_root,
        as_of=datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc),
        work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0),
        open_browser=False,
    )

    assert artifacts.report.exec_summary_text == "Prior dry-run exec summary."
    assert not (programs_root / "acme" / "narratives" / "issue_002").exists()
    assert not (programs_root / "acme" / "overrides" / "issue_002.yaml").exists()


def test_generate_report_draft_reseed_replaces_seedable_narratives(repo_root, tmp_path) -> None:
    reports_root = stage_v2_report_workspace(repo_root, tmp_path)
    _opt_in(reports_root)
    archive_root = tmp_path / "archive"
    disable_kusto_in_report_copy(reports_root)

    prior_dir = reports_root.parent / "programs" / "acme" / "narratives" / "issue_001"
    prior_dir.mkdir(parents=True, exist_ok=True)
    (prior_dir / "exec_summary.md").write_text("Updated seeded exec summary.", encoding="utf-8")
    target_dir = reports_root.parent / "programs" / "acme" / "narratives" / "issue_002"
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "exec_summary.md").write_text("<!-- SCAFFOLD -->\n\n[Your narrative here]", encoding="utf-8")
    advance_trusted_baseline(
        EDITION_NAME,
        1,
        established_at=datetime(2026, 5, 13, 8, 0, tzinfo=timezone.utc),
        established_by="operator",
        editions_root=reports_root.parent / "editions",
        programs_root=reports_root.parent / "programs",
    )

    artifacts = generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=2,
        reseed=True,
        dry_run=False,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=(tmp_path / "programs"),
        as_of=datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc),
        work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0),
        open_browser=False,
    )

    seeded_exec_summary = (target_dir / "exec_summary.md").read_text(encoding="utf-8")

    assert "Updated seeded exec summary." in seeded_exec_summary
    assert "[Your narrative here]" not in seeded_exec_summary
    assert artifacts.report.exec_summary_text == "Updated seeded exec summary."


def test_generate_report_draft_no_seed_skips_trusted_baseline_seeding(repo_root, tmp_path) -> None:
    reports_root = stage_v2_report_workspace(repo_root, tmp_path)
    _opt_in(reports_root)
    archive_root = tmp_path / "archive"
    disable_kusto_in_report_copy(reports_root)

    prior_dir = reports_root.parent / "programs" / "acme" / "narratives" / "issue_001"
    prior_dir.mkdir(parents=True, exist_ok=True)
    (prior_dir / "exec_summary.md").write_text("Prior exec summary text.", encoding="utf-8")
    advance_trusted_baseline(
        EDITION_NAME,
        1,
        established_at=datetime(2026, 5, 13, 8, 0, tzinfo=timezone.utc),
        established_by="operator",
        editions_root=reports_root.parent / "editions",
        programs_root=reports_root.parent / "programs",
    )

    artifacts = generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=2,
        no_seed=True,
        dry_run=True,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=(tmp_path / "programs"),
        as_of=datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc),
        work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0),
        open_browser=False,
    )

    target_dir = reports_root.parent / "programs" / "acme" / "narratives" / "issue_002"

    assert not target_dir.exists()
    assert not (target_dir / ".seeding_manifest.json").exists()
    assert artifacts.report.exec_summary_text != "Prior exec summary text."


def test_generate_report_draft_respects_no_seed_sentinel(repo_root, tmp_path) -> None:
    reports_root = stage_v2_report_workspace(repo_root, tmp_path)
    _opt_in(reports_root)
    archive_root = tmp_path / "archive"
    disable_kusto_in_report_copy(reports_root)

    prior_dir = reports_root.parent / "programs" / "acme" / "narratives" / "issue_001"
    prior_dir.mkdir(parents=True, exist_ok=True)
    (prior_dir / "exec_summary.md").write_text("Prior exec summary text.", encoding="utf-8")
    target_dir = reports_root.parent / "programs" / "acme" / "narratives" / "issue_002"
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / ".no-seed").write_text("", encoding="utf-8")
    advance_trusted_baseline(
        EDITION_NAME,
        1,
        established_at=datetime(2026, 5, 13, 8, 0, tzinfo=timezone.utc),
        established_by="operator",
        editions_root=reports_root.parent / "editions",
        programs_root=reports_root.parent / "programs",
    )

    artifacts = generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=2,
        dry_run=True,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=(tmp_path / "programs"),
        as_of=datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc),
        work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0),
        open_browser=False,
    )

    assert not (target_dir / "exec_summary.md").exists()
    assert not (target_dir / ".seeding_manifest.json").exists()
    assert artifacts.report.exec_summary_text != "Prior exec summary text."


def test_generate_report_draft_reconciles_existing_next_issue_from_published_sidecar(repo_root, tmp_path) -> None:
    reports_root = stage_v2_report_workspace(repo_root, tmp_path)
    _opt_in(reports_root)
    archive_root = tmp_path / "archive"
    disable_kusto_in_report_copy(reports_root)

    program_archive_dir = reports_root.parent / "programs" / "acme" / "archive" / EDITION_NAME
    source_archive_dir = program_archive_dir / "narratives" / "issue_001"
    source_archive_dir.mkdir(parents=True, exist_ok=True)
    (source_archive_dir / "exec_summary.md").write_text("Confirmed summary text.\n", encoding="utf-8")
    published_dir = program_archive_dir / "published_narratives" / "issue_001"
    published_dir.mkdir(parents=True, exist_ok=True)
    (published_dir / "exec_summary.md").write_text("Published summary text.\n", encoding="utf-8")

    target_dir = reports_root.parent / "programs" / "acme" / "narratives" / "issue_002"
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "exec_summary.md").write_text("Confirmed summary text.\n", encoding="utf-8")

    advance_trusted_baseline(
        EDITION_NAME,
        1,
        established_at=datetime(2026, 5, 13, 8, 0, tzinfo=timezone.utc),
        established_by="operator",
        editions_root=reports_root.parent / "editions",
        programs_root=reports_root.parent / "programs",
    )

    artifacts = generate_report_draft(
        edition_name=EDITION_NAME,
        issue_number=2,
        dry_run=False,
        reports_root=reports_root,
        archive_root=archive_root,
        programs_root=(tmp_path / "programs"),
        as_of=datetime(2026, 5, 13, 18, 0, tzinfo=timezone.utc),
        work_item_loader=lambda bundle, timestamp: (_sample_items(timestamp), 0),
        open_browser=False,
    )

    seeded_exec_summary = (target_dir / "exec_summary.md").read_text(encoding="utf-8")
    manifest_payload = json.loads((target_dir / ".seeding_manifest.json").read_text(encoding="utf-8"))

    assert "Published summary text." in seeded_exec_summary
    assert artifacts.report.exec_summary_text == "Published summary text."
    assert manifest_payload["source_path"] == "published_archive_preferred"
    assert manifest_payload["files"]["exec_summary.md"]["source_path"] == "published_archive"
