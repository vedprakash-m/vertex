from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_orphan_templates_are_removed_but_digest_remains_until_sunset() -> None:
    templates_root = REPO_ROOT / "templates"

    for orphan in (
        "base.deck.j2",
        "partials/nudge_hygiene.j2",
        "partials/nudge_hygiene_alt.j2",
        "partials/nudge_hygiene_consolidated.j2",
    ):
        assert not (templates_root / orphan).exists(), f"orphan template remains: {orphan}"

    assert (templates_root / "archetypes" / "digest.j2").exists()
