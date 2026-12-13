from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN = (
    "VERTEX_MAGAZINE_LANE",
    "PYTEST_CURRENT_TEST",
    "pytest",
)


def test_source_has_no_test_detection() -> None:
    offenders = {
        token: [
            path.relative_to(REPO_ROOT).as_posix()
            for path in (REPO_ROOT / "src").rglob("*")
            if path.is_file()
            and "__pycache__" not in path.parts
            and token.encode() in path.read_bytes()
        ]
        for token in FORBIDDEN
    }
    assert offenders == {token: [] for token in FORBIDDEN}


def test_lane_harness_does_not_enable_production_routing() -> None:
    lane_test = (
        REPO_ROOT / "tests" / "e2e" / "test_magazine_lane.py"
    ).read_text(encoding="utf-8")
    sitecustomize = (
        REPO_ROOT / "tests" / "scripts" / "sitecustomize.py"
    ).read_text(encoding="utf-8")

    assert "VERTEX_MAGAZINE_LANE" not in lane_test
    assert "VERTEX_MAGAZINE_LANE" not in sitecustomize
    assert "VERTEX_MAGAZINE_TEST_HARNESS" in lane_test
    assert "VERTEX_MAGAZINE_TEST_HARNESS" in sitecustomize
