from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_module():
    path = REPO_ROOT / "scripts" / "check_publication_content.py"
    spec = importlib.util.spec_from_file_location("check_publication_content", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_scan_rejects_high_confidence_secret_and_private_host() -> None:
    module = _load_module()
    findings = module.scan_lines(
        "src/example.py",
        [
            "token = 'ghp_abcdefghijklmnopqrstuvwxyz123456'",
            "index = 'https://packagefeedproxy.microsoft.io/pypi/simple/'",
        ],
    )
    assert any("secret" in finding for finding in findings)
    assert any("private/PII" in finding for finding in findings)


def test_scan_allows_synthetic_test_controls() -> None:
    module = _load_module()
    assert module.scan_lines(
        "tests/unit/example.py",
        [
            'owner = "synthetic@microsoft.com"',
            'connection = "DefaultEndpointsProtocol=https;AccountName=x;AccountKey=abcdEFGH1234567890+/="',
            'sample = "contact owner@example.net or call (206) 555-0101"',
            'fixture = "contact owner@contoso.example"',
            'canary = "123-45-6789"',
            '@pytest.mark.perf',
        ],
    ) == []


def test_allowed_control_does_not_mask_secret_on_same_line() -> None:
    module = _load_module()
    findings = module.scan_lines(
        "tests/unit/example.py",
        [
            'control = "synthetic@microsoft.com"; '
            'token = "ghp_abcdefghijklmnopqrstuvwxyz123456"'
        ],
    )
    assert any("secret" in finding for finding in findings)


def test_allowed_match_does_not_mask_later_secret_match() -> None:
    module = _load_module()
    findings = module.scan_lines(
        "tests/unit/example.py",
        [
            "controls = "
            "'DefaultEndpointsProtocol=https;AccountName=x;"
            "AccountKey=abcdEFGH1234567890+/='; "
            "real = 'AccountKey=abcdefghijklmnopqrstuvwxyz123456'"
        ],
    )
    assert any("secret" in finding for finding in findings)


def test_private_names_are_matched_by_digest_without_plaintext(monkeypatch) -> None:
    import hashlib

    module = _load_module()
    monkeypatch.setattr(module, "PRIVATE_NAME_DIGESTS", frozenset({hashlib.sha256(b"zorblaxcodename").hexdigest()}))

    flagged = module.scan_lines("src/example.py", ["status = 'ZorblaxCodename_launch'"])
    clean = module.scan_lines("src/example.py", ["status = 'ordinary_launch'"])

    assert flagged == ["src/example.py:1: private program name"]
    assert clean == []


def test_full_tree_plant_is_flagged_in_real_temp_git_repo(tmp_path: Path) -> None:
    module = _load_module()
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    plant = tmp_path / "tests" / "unit" / "zz_plant.py"
    plant.parent.mkdir(parents=True)
    plant.write_text(
        'email = "bob@corp-real.com"\nwindows = r"C:\\Users\\bob"\n',
        encoding="utf-8",
    )
    module.REPO_ROOT = tmp_path
    sys.argv = ["check_publication_content.py", "--full-tree"]

    try:
        module.main()
    except SystemExit as exc:
        text = str(exc)
        assert "potential private/PII value" in text
        assert "zz_plant.py" in text
    else:
        raise AssertionError("full-tree scan missed planted PII")


def test_full_tree_reports_non_utf8_file(tmp_path: Path) -> None:
    module = _load_module()
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    plant = tmp_path / "zz_binary.py"
    plant.write_bytes(b"\xff\xfe")
    module.REPO_ROOT = tmp_path
    sys.argv = ["check_publication_content.py", "--full-tree"]

    try:
        module.main()
    except SystemExit as exc:
        assert "unreadable/non-UTF8 file" in str(exc)
        assert "zz_binary.py" in str(exc)
    else:
        raise AssertionError("full-tree scan silently skipped a non-UTF8 file")


