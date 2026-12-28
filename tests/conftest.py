# Adapted from Shiproom tests/conftest.py

from __future__ import annotations

import os
import re
import sys

import typer.core

# Typer renders CLI errors through Rich panels (boxed, line-wrapped, ANSI-colored).
# That rendering is environment-sensitive — it depends on terminal width and on the
# FORCE_COLOR variable that CI runners (GitHub Actions) export — so plain-substring
# assertions on CLI error messages pass on a local dev shell but break under CI:
# ANSI codes get interspersed in the message and long messages wrap across panel
# lines. Disable Rich rendering so typer falls back to plain click error output,
# which prints the message unwrapped and uncolored — deterministic across platforms.
# Must run at conftest import, before the Typer app is invoked.
typer.core.HAS_RICH = False
os.environ.pop("FORCE_COLOR", None)
os.environ["NO_COLOR"] = "1"

from pathlib import Path

import pytest

try:
    import fcntl
except ImportError:
    fcntl = None


REPO_ROOT = Path(__file__).resolve().parents[1]
_DOTENV_PATCH = pytest.MonkeyPatch()
_REPO_ROOT_RESOLVED = REPO_ROOT.resolve()
_PRIVATE_SKIP_REASON_PATTERNS = (
    "private data",
    "private program",
    "operator-local",
    "operator data",
    "local programs/",
    "programs/acme",
    "programs/fabrikam",
    "gold corpus",
    "editions/",
    "fixture data",
)


def _audit_dir_fd_path(dir_fd: int) -> Path | None:
    if fcntl is not None and hasattr(fcntl, "F_GETPATH"):
        try:
            path = fcntl.fcntl(dir_fd, fcntl.F_GETPATH, bytes(1024)).split(b"\0", 1)[0]
            if path:
                return Path(os.fsdecode(path)).resolve()
        except (OSError, ValueError):
            pass
    for prefix in ("/proc/self/fd", "/dev/fd"):
        try:
            return Path(os.readlink(f"{prefix}/{dir_fd}")).resolve()
        except (OSError, ValueError):
            continue
    return None


def _protected_repo_path(path: object, *, dir_fd: object = None) -> Path | None:
    try:
        path_value = Path(os.fsdecode(path))  # type: ignore[arg-type]
        if (
            not path_value.is_absolute()
            and dir_fd is not None
            and (not isinstance(dir_fd, int) or dir_fd >= 0)
        ):
            if not isinstance(dir_fd, int):
                return _REPO_ROOT_RESOLVED / "programs"
            parent = _audit_dir_fd_path(dir_fd)
            if parent is None:
                return _REPO_ROOT_RESOLVED / "programs"
            path_value = parent / path_value
        resolved = path_value.resolve()
        relative = resolved.relative_to(_REPO_ROOT_RESOLVED)
    except (OSError, TypeError, ValueError):
        return None
    if not relative.parts:
        return None
    if relative.parts[0] in {"programs", "vertex-db"}:
        return resolved
    if (
        len(relative.parts) >= 2
        and relative.parts[1].startswith("vertex.sqlite3")
    ):
        return resolved
    return None


def _audit_repo_write_guard(event: str, args: tuple[object, ...]) -> None:
    if event in {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn"}:
        def blocked(value: object) -> bool:
            if isinstance(value, (list, tuple)):
                return any(blocked(item) for item in value)
            if isinstance(value, (str, bytes, os.PathLike)):
                return re.search(r"(?<![\w.-])(?:agency|workiq)(?:\.(?:exe|cmd|bat|ps1|com|py))?(?![\w.-])",
                                 os.fsdecode(value), re.IGNORECASE) is not None
            return False
        command_fields = 3 if event == "os.spawn" else 2
        if any(blocked(value) for value in args[:command_fields]):
            raise RuntimeError("Real WorkIQ process launch is forbidden in tests.")
    if not args:
        return
    candidates: tuple[tuple[object, object | None], ...] = ()
    if event == "open":
        path, mode, flags = args[:3]
        writable = (
            isinstance(mode, str)
            and any(marker in mode for marker in ("w", "a", "x", "+"))
        ) or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        if writable:
            dir_fd = args[3] if len(args) > 3 else None
            candidates = ((path, dir_fd),)
    elif event in {"os.mkdir", "os.rmdir", "os.remove", "os.unlink"}:
        dir_fd = args[-1] if len(args) > 1 else None
        candidates = ((args[0], dir_fd),)
    elif event in {"os.rename", "os.replace"}:
        candidates = (
            (args[0], args[2] if len(args) > 2 else None),
            (args[1], args[3] if len(args) > 3 else None),
        )
    protected = None
    for path, dir_fd in candidates:
        protected = _protected_repo_path(path, dir_fd=dir_fd)
        if protected is not None:
            break
    if protected is not None:
        raise RuntimeError(
            f"Test attempted to write protected repository state: {protected}"
        )


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-golden",
        action="store_true",
        default=False,
        help="Update golden files with current output.",
    )
    parser.addoption(
        "--run-integration",
        action="store_true",
        default=False,
        help="Run live integration tests that require Azure DevOps connectivity.",
    )


def pytest_configure(config: pytest.Config) -> None:
    import dotenv

    # CLI modules load dotenv during collection, before autouse fixtures can run.
    _DOTENV_PATCH.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    config.addinivalue_line(
        "markers",
        "integration: mark test as requiring live Azure DevOps connectivity",
    )
    sys.addaudithook(_audit_repo_write_guard)


def pytest_unconfigure(config: pytest.Config) -> None:
    _DOTENV_PATCH.undo()


@pytest.fixture(autouse=True)
def reset_output_subdir_cache() -> None:
    """Reset the edition_resolver output-subdir cache after each test.

    Prevents VERTEX_OUTPUT_SUBDIR set in one test from leaking into the next via
    the module-level _output_subdir_cached variable in edition_resolver.
    """
    yield
    from src.core.edition_resolver import _reset_output_subdir_cache
    _reset_output_subdir_cache()


@pytest.fixture(autouse=True)
def isolate_ado_usage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    from src.core import ado_usage

    folder = tmp_path / "ado-usage"
    monkeypatch.setattr(ado_usage, "_usage_dir", folder)
    monkeypatch.setattr(ado_usage, "_warned", False)
    monkeypatch.setattr(ado_usage, "_cleaned", False)
    monkeypatch.setattr(ado_usage, "_command", None)
    return folder


@pytest.fixture
def isolated_cli_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "_maybe_register_tier_decision_sink",
        "_maybe_run_scheduled_db_maintenance",
        "_maybe_run_session_catchup",
    ):
        monkeypatch.setattr(f"cli.{name}", lambda *_args, **_kwargs: None)


@pytest.fixture(scope="session")
def synthetic_report_seed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    from tests.support.synthetic_report_source import build_synthetic_report_source

    return build_synthetic_report_source(tmp_path_factory.mktemp("synthetic-report-seed"))


# Data-dependent tests that bypass the guarded `stage_v2_report_workspace` helper
# and assume private programs/acme or editions/acme_weekly config directly. These are
# gitignored, so on the fresh-clone CI these tests must skip rather than fail. (Tests
# that DO go through stage_v2_report_workspace already skip themselves; tests that own
# a skipif predicate are fixed at the predicate. This list covers the remainder.)
_REQUIRES_LIVE_PROGRAM_DATA: frozenset[str] = frozenset(
    {
        # tests/unit/test_commands_list.py
        "test_root_skip_issue_records_next_issue",
        "test_root_skip_issue_honors_vertex_default_edition",
        "test_root_skip_issue_falls_back_to_legacy_default_edition",
        # tests/unit/test_debt_baseline.py
        "test_build_debt_baseline_collects_expected_schema",
        # tests/golden/test_remediation_artifacts.py
        "test_quality_and_remediation_json_snapshots",
        # tests/contracts/test_phase4_step4_gold_corpus_scaffold.py (corpus is gitignored)
        "test_gold_corpus_directories_exist",
        "test_gold_corpus_has_minimum_case_counts",
        # tests/contracts/test_schema_versions.py
        "test_schema_versions_match_contract",
    }
)
_REQUIRES_GOLD_CORPUS: frozenset[str] = frozenset(
    {
        "test_gold_corpus_directories_exist",
        "test_gold_corpus_has_minimum_case_counts",
    }
)
_REQUIRES_FABRIKAM_EDITION: frozenset[str] = frozenset(
    {
        "test_root_skip_issue_honors_vertex_default_edition",
        "test_root_skip_issue_falls_back_to_legacy_default_edition",
    }
)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    for item in items:
        for marker_name in ("skip", "skipif"):
            marker = item.get_closest_marker(marker_name)
            if marker is None:
                continue
            reason = " ".join(str(value) for value in marker.args)
            reason += " " + " ".join(str(value) for value in marker.kwargs.values())
            if any(pattern in reason.casefold() for pattern in _PRIVATE_SKIP_REASON_PATTERNS):
                item.add_marker(pytest.mark.operator)

    # Skip live-data-dependent tests when private programs/acme data is absent
    # (fresh-clone CI). Runs regardless of the --run-integration flag.
    from tests.support.data_guards import live_program_data_available

    if not live_program_data_available():
        skip_no_data = pytest.mark.skip(
            reason="Requires local programs/acme data (absent on fresh-clone CI)"
        )
        for item in items:
            if item.name.split("[")[0] in _REQUIRES_LIVE_PROGRAM_DATA:
                item.add_marker(pytest.mark.operator)
                item.add_marker(skip_no_data)

    gold_corpus = REPO_ROOT / "programs" / "acme" / "gold_corpus"
    fabrikam_edition = REPO_ROOT / "programs" / "fabrikam" / "editions" / "fabrikam_weekly.yaml"
    for item in items:
        test_name = item.name.split("[")[0]
        if test_name in _REQUIRES_GOLD_CORPUS and not gold_corpus.is_dir():
            item.add_marker(pytest.mark.operator)
            item.add_marker(pytest.mark.skip(reason="Requires local programs/acme/gold_corpus data"))
        if test_name in _REQUIRES_FABRIKAM_EDITION and not fabrikam_edition.is_file():
            item.add_marker(pytest.mark.operator)
            item.add_marker(pytest.mark.skip(reason="Requires local programs/fabrikam edition data"))

    if config.getoption("--run-integration"):
        return
    skip_integration = pytest.mark.skip(reason="need --run-integration to run")
    for item in items:
        if item.get_closest_marker("integration") is not None:
            item.add_marker(skip_integration)


@pytest.fixture
def update_golden(request: pytest.FixtureRequest) -> bool:
    return bool(request.config.getoption("--update-golden"))


@pytest.fixture
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture
def fixtures_dir(repo_root: Path) -> Path:
    fixtures = repo_root / "tests" / "fixtures"
    if not fixtures.exists():
        pytest.skip("Requires local fixture data")
    return fixtures
