from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
from pathlib import Path
from typing import Iterable


REPO_ROOT = Path(__file__).resolve().parents[1]
SKIP_PATHS = {
    "scripts/check_publication_content.py",
    "scripts/scrub_internal_names.py",
    "tests/unit/test_publication_content_scan.py",
    "tests/unit/test_ai_trace_sanitizer.py",
    # Narrow schema-example exception: no publication content or runtime data lives here.
    "vertex/policies/source_waivers.schema.yaml",
}
ALLOWED_VALUES = (
    "synthetic@microsoft.com",
    "AccountName=x;AccountKey=abcdEFGH1234567890+/=",
    "123-45-6789",
    "555-555-5555",
    "000-00-0000",
    "202) 555-0101",
    "202) 555-0102",
    "202-555-0133",
    "202-555-0134",
    "(206) 555-0101",
    "998877665544332211",
    "name@domain.com",
)
SYNTHETIC_TEST_PII_PATTERNS = (
    re.compile(r"^[^@]+@(?:synthetic-\d+\.(?:example|test|com)|revision\.example|domain\.(?:com|tld)|evil\.example)$", re.IGNORECASE),
    re.compile(r"^(?:JDoe|Lead|PM|Priya)@(?:Example\.com|SYNTHETIC-03\.EXAMPLE)$", re.IGNORECASE),
)
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bAccountKey=[A-Za-z0-9+/=]{24,}"),
    re.compile(r"\bDefaultEndpointsProtocol=https?;AccountName=[^;]+;AccountKey=[A-Za-z0-9+/=]{24,}"),
)
PII_PATTERNS = (
    re.compile(
        r"\b[A-Za-z0-9._%+-]+@"
        r"(?!(?:[A-Za-z0-9-]+\.)*example\.(?:com|net|org|test|invalid)\b|contoso\.(?:com|example)\b|"
        r"users\.noreply\.github\.com\b|pytest\.)"
        r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
    ),
    re.compile(r"\b(?:\+1[-. ]?)?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b"),
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(r"[A-Za-z]:[\\/]+Users[\\/][^\\/\s]+"),
    re.compile(r"(?:packagefeedproxy\.microsoft\.io|(?:ms|ms-feed)-feed-[^/]+\.pkgs\.visualstudio\.com)"),
)
# Private program and codename tokens are matched by SHA-256 of the lower-cased
# token, so this public scanner never spells the names it protects.
PRIVATE_NAME_DIGESTS = frozenset(
    {
        "566020fc1376b2c940e9fc71d0c465d39e82fd145682f2256d1d678efeb99c7a",
        "f55121c29d0ca6ef7af7d7b03bc4670d559fd04325ede332f152619b57899c95",
        "41d9e2321b704b81620f6697fb78683973e52c0d7276a27f4c7cb124eb270ec8",
        "2450390502ae370649ec82ef367a588fed70949a081542dac641e9668f93bad1",
        "f0cb0ee9a455ea369487daf77a1bf7bb2718e529c039e117db0c8b949669c4ad",
        "39646ebb99158be06bf43cb4f3b11598c1363945c375a0d5e79fc4163c65c448",
        "c50a025863dcef5a97a7b42eaf2745d9dba0da7f058b41cd873e3d6f9984f4e4",
        "62d90e3a2a07f51a7549e7eb989af2a8442b3b506837be5321abe91fa9772c10",
    }
)
NAME_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9]+")
BINARY_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".pdf",
    ".docx",
    ".xlsx",
    ".zip",
    ".whl",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".pyc",
}


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _changed_paths(revision_range: str | None, staged: bool) -> list[str]:
    if revision_range:
        result = _git("diff", "--name-only", "--diff-filter=ACMR", revision_range)
    elif staged:
        result = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR")
    else:
        tracked = _git("ls-files")
        untracked = _git("ls-files", "--others", "--exclude-standard")
        return sorted(set(tracked.stdout.splitlines()) | set(untracked.stdout.splitlines()))
    if result.returncode != 0:
        raise SystemExit(result.stderr or "Unable to derive changed paths.")
    return result.stdout.splitlines()


def _full_tree_paths() -> list[str]:
    tracked = _git("ls-files")
    untracked = _git("ls-files", "--others", "--exclude-standard")
    if tracked.returncode != 0 or untracked.returncode != 0:
        raise SystemExit("Unable to derive full-tree publication paths.")
    return sorted(set(tracked.stdout.splitlines()) | set(untracked.stdout.splitlines()))


def _added_lines(path: str, revision_range: str | None, staged: bool) -> list[str]:
    if revision_range:
        result = _git("diff", "--unified=0", revision_range, "--", path)
    elif staged:
        result = _git("diff", "--cached", "--unified=0", "--", path)
    else:
        target = REPO_ROOT / path
        if not target.is_file():
            return []
        return target.read_text(encoding="utf-8", errors="strict").splitlines()
    if result.returncode != 0:
        raise SystemExit(result.stderr or f"Unable to inspect {path}.")
    return [
        line[1:]
        for line in result.stdout.splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]


def scan_lines(path: str, lines: Iterable[str]) -> list[str]:
    if path in SKIP_PATHS or Path(path).suffix.lower() in BINARY_SUFFIXES:
        return []
    findings: list[str] = []
    for line_number, line in enumerate(lines, start=1):
        if any(
            not _is_allowed_match_for_path(match, path)
            for match in NAME_TOKEN_PATTERN.finditer(line)
            if hashlib.sha256(match.group(0).lower().encode()).hexdigest() in PRIVATE_NAME_DIGESTS
        ):
            findings.append(f"{path}:{line_number}: private program name")
        for pattern in SECRET_PATTERNS:
            if any(not _is_allowed_match_for_path(match, path) for match in pattern.finditer(line)):
                findings.append(f"{path}:{line_number}: potential secret")
        for pattern in PII_PATTERNS:
            if any(not _is_allowed_match_for_path(match, path) for match in pattern.finditer(line)):
                findings.append(f"{path}:{line_number}: potential private/PII value")
    return findings


def _is_allowed_match(match: re.Match[str]) -> bool:
    return any(match.group(0) in allowed_value for allowed_value in ALLOWED_VALUES)


def _is_allowed_match_for_path(match: re.Match[str], path: str) -> bool:
    if _is_allowed_match(match):
        return True
    if path.startswith("tests/"):
        value = match.group(0)
        if any(pattern.fullmatch(value) for pattern in SYNTHETIC_TEST_PII_PATTERNS):
            return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan publication candidates for secrets and private data.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--range", dest="revision_range")
    source.add_argument("--staged", action="store_true")
    source.add_argument("--full-tree", action="store_true")
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args()

    if args.full_tree and args.paths:
        parser.error("--full-tree cannot be combined with explicit paths")
    paths = (
        _full_tree_paths()
        if args.full_tree
        else args.paths or _changed_paths(args.revision_range, args.staged)
    )
    findings: list[str] = []
    for path in paths:
        if path in SKIP_PATHS:
            continue
        try:
            lines = _added_lines(path, args.revision_range, args.staged)
        except UnicodeDecodeError:
            findings.append(f"{path}:1: unreadable/non-UTF8 file")
            continue
        findings.extend(scan_lines(path, lines))
    if findings:
        raise SystemExit("\n".join(sorted(set(findings))))
    print(f"Publication content scan OK: {len(paths)} files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
