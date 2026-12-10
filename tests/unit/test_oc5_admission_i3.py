from __future__ import annotations

from dataclasses import FrozenInstanceError, is_dataclass
import json
from pathlib import Path
from typing import Any, Mapping

import pytest
from typer.testing import CliRunner

from src.commands.rev import app as rev_app
from src.core.ledger.candidate_store import load_pending_candidates
from src.core.rev.entity_types import EntityType
from src.core.rev.identity import HydrationLocator
from src.core.rev.ports import EnumeratedCandidate
from src.core.rev.result import Forbidden, Incomplete, PortResult, RateLimited, Success, Unsupported
from src.m365.rev.sharepoint_hydrator import (
    FakeRevSharePointClient,
    GraphDriveItem,
    SharePointContext,
    SharePointHydrator,
)


def _candidate(resource_id: str = "item-1", *, drive_id: str = "drive-1", etag: str = "etag-1") -> EnumeratedCandidate:
    return EnumeratedCandidate(
        locator=HydrationLocator(
            source_type=EntityType.DRIVE_ITEM,
            tenant_id="t1",
            principal_mailbox="tpm@example.com",
            container=drive_id,
            resource_id=resource_id,
            etag_hint=etag,
        ),
        relevance_score=0.9,
        correlation_id="corr-i3",
    )


def _text_item(
    *,
    item_id: str = "item-1",
    body: bytes = b"Launch milestone completed on 2026-11-11.",
    etag: str = "etag-1",
) -> GraphDriveItem:
    return GraphDriveItem(
        item_id=item_id,
        drive_id="drive-1",
        name="notes.txt",
        mime_type="text/plain",
        file_content=body,
        size=len(body),
        etag=etag,
        site_id="site-1",
    )


class _StubAdmissionScanner:
    def __init__(self, result: PortResult[Any]) -> None:
        self._result = result
        self.calls: list[dict[str, Any]] = []

    def scan(
        self,
        content: bytes,
        *,
        source_type: EntityType,
        source_id: str,
        mime_type: str,
        route_metadata: Mapping[str, Any],
        correlation_id: str,
    ) -> PortResult[Any]:
        self.calls.append(
            {
                "content": content,
                "source_type": source_type,
                "source_id": source_id,
                "mime_type": mime_type,
                "route_metadata": dict(route_metadata),
                "correlation_id": correlation_id,
            }
        )
        return self._result


def test_evidence_admission_decision_rejects_blank_scanner_and_malformed_checks() -> None:
    from src.core.rev.ports import EvidenceAdmissionDecision, EvidenceAdmissionStatus

    passed = EvidenceAdmissionStatus.PASSED
    with pytest.raises(ValueError, match="scanner_id must not be blank"):
        EvidenceAdmissionDecision(scanner_id="  ", policy_version="2026.12", malware=passed, dlp=passed, privacy=passed)
    with pytest.raises(TypeError, match="policy_version must be a string"):
        EvidenceAdmissionDecision(scanner_id="oc5-scanner", policy_version=2026, malware=passed, dlp=passed, privacy=passed)
    with pytest.raises(TypeError, match="admission checks must be EvidenceAdmissionStatus values"):
        EvidenceAdmissionDecision(
            scanner_id="oc5-scanner", policy_version="2026.12", malware="passed", dlp=passed, privacy=passed,
        )


def test_evidence_admission_decision_contract_properties_and_slots() -> None:
    from src.core.rev.ports import EvidenceAdmissionDecision, EvidenceAdmissionStatus

    assert is_dataclass(EvidenceAdmissionDecision)
    passed = EvidenceAdmissionDecision(
        scanner_id="oc5-scanner",
        policy_version="2026.12",
        malware=EvidenceAdmissionStatus.PASSED,
        dlp=EvidenceAdmissionStatus.PASSED,
        privacy=EvidenceAdmissionStatus.PASSED,
    )
    assert not hasattr(passed, "__dict__")
    with pytest.raises(FrozenInstanceError):
        passed.policy_version = "mutated"  # type: ignore[misc]
    assert passed.admitted is True
    assert passed.denied is False
    assert len(passed.checks) == 3

    denied = EvidenceAdmissionDecision(
        scanner_id="oc5-scanner",
        policy_version="2026.12",
        malware=EvidenceAdmissionStatus.PASSED,
        dlp=EvidenceAdmissionStatus.DENIED,
        privacy=EvidenceAdmissionStatus.PASSED,
    )
    assert denied.admitted is False
    assert denied.denied is True

    blank_policy = EvidenceAdmissionDecision(
        scanner_id="oc5-scanner",
        policy_version="   ",
        malware=EvidenceAdmissionStatus.PASSED,
        dlp=EvidenceAdmissionStatus.PASSED,
        privacy=EvidenceAdmissionStatus.PASSED,
    )
    assert blank_policy.admitted is False
    assert blank_policy.denied is False


def test_sharepoint_hydrator_without_scanner_stays_metadata_only() -> None:
    secret_body = b"Unscanned SharePoint document text that must not be admitted."
    item = _text_item(body=secret_body)
    hydrator = SharePointHydrator(
        FakeRevSharePointClient((item,)),
        SharePointContext(tenant_id="t1", principal_mailbox="tpm@example.com", drive_id="drive-1"),
    )

    result = hydrator.hydrate(_candidate(), correlation_id="corr-no-scanner")

    assert isinstance(result, Success)
    assert result.value.metadata_only is True
    assert result.value.chunks == ()
    assert "must not be admitted" not in result.value.canonical_text


@pytest.mark.parametrize(
    "scanner_result_factory",
    [
        lambda: Incomplete(value=None, reason="scanner_unavailable"),
        lambda: RateLimited(provider="admission_scanner", retry_after_seconds=30),
        lambda: Unsupported(entity_type="drive_item", reason="scanner_unsupported_mime"),
        lambda: Success("malformed-non-decision"),
    ],
)
def test_sharepoint_hydrator_unavailable_or_malformed_scan_falls_back_to_metadata_only(
    scanner_result_factory,
) -> None:
    item = _text_item(body=b"Unscanned body should remain excluded.")
    scanner = _StubAdmissionScanner(scanner_result_factory())
    hydrator = SharePointHydrator(
        FakeRevSharePointClient((item,)),
        SharePointContext(tenant_id="t1", principal_mailbox="tpm@example.com", drive_id="drive-1"),
        admission_scanner=scanner,
    )

    result = hydrator.hydrate(_candidate(), correlation_id="corr-fallback")

    assert len(scanner.calls) == 1
    assert isinstance(result, Success)
    assert result.value.metadata_only is True
    assert result.value.chunks == ()
    assert "should remain excluded" not in result.value.canonical_text


@pytest.mark.parametrize("denied_field", ["malware", "dlp", "privacy"])
def test_sharepoint_hydrator_denied_admission_returns_forbidden(denied_field: str) -> None:
    from src.core.rev.ports import EvidenceAdmissionDecision, EvidenceAdmissionStatus

    kwargs = {
        "malware": EvidenceAdmissionStatus.PASSED,
        "dlp": EvidenceAdmissionStatus.PASSED,
        "privacy": EvidenceAdmissionStatus.PASSED,
    }
    kwargs[denied_field] = EvidenceAdmissionStatus.DENIED
    decision = EvidenceAdmissionDecision(
        scanner_id="oc5-scanner",
        policy_version="2026.12",
        **kwargs,
    )
    item = _text_item(body=b"Blocked payload.")
    scanner = _StubAdmissionScanner(Success(decision))
    hydrator = SharePointHydrator(
        FakeRevSharePointClient((item,)),
        SharePointContext(tenant_id="t1", principal_mailbox="tpm@example.com", drive_id="drive-1"),
        admission_scanner=scanner,
    )

    result = hydrator.hydrate(_candidate(), correlation_id="corr-denied")

    assert isinstance(result, Forbidden)
    assert result.scope == "content_admission"


def test_sharepoint_hydrator_forbidden_scanner_result_returns_content_admission_forbidden() -> None:
    item = _text_item(body=b"Blocked payload.")
    scanner = _StubAdmissionScanner(Forbidden(scope="dlp", reason="policy_violation"))
    hydrator = SharePointHydrator(
        FakeRevSharePointClient((item,)),
        SharePointContext(tenant_id="t1", principal_mailbox="tpm@example.com", drive_id="drive-1"),
        admission_scanner=scanner,
    )

    result = hydrator.hydrate(_candidate(), correlation_id="corr-forbidden")

    assert isinstance(result, Forbidden)
    assert result.scope == "content_admission"


def test_sharepoint_hydrator_rejects_partial_unavailable_or_blank_policy_admission() -> None:
    from src.core.rev.ports import EvidenceAdmissionDecision, EvidenceAdmissionStatus

    partial = EvidenceAdmissionDecision(
        scanner_id="oc5-scanner",
        policy_version="2026.12",
        malware=EvidenceAdmissionStatus.PASSED,
        dlp=EvidenceAdmissionStatus.UNAVAILABLE,
        privacy=EvidenceAdmissionStatus.PASSED,
    )
    blank_policy = EvidenceAdmissionDecision(
        scanner_id="oc5-scanner",
        policy_version="",
        malware=EvidenceAdmissionStatus.PASSED,
        dlp=EvidenceAdmissionStatus.PASSED,
        privacy=EvidenceAdmissionStatus.PASSED,
    )
    item = _text_item(body=b"Must not admit without complete passing scan.")
    for decision in (partial, blank_policy):
        hydrator = SharePointHydrator(
            FakeRevSharePointClient((item,)),
            SharePointContext(tenant_id="t1", principal_mailbox="tpm@example.com", drive_id="drive-1"),
            admission_scanner=_StubAdmissionScanner(Success(decision)),
        )
        result = hydrator.hydrate(_candidate(), correlation_id="corr-incomplete-policy")
        assert not (isinstance(result, Success) and result.value.metadata_only is False)
        if isinstance(result, Success):
            assert result.value.metadata_only is True
            assert "Must not admit" not in result.value.canonical_text


def test_sharepoint_hydrator_admits_when_all_passed_and_still_applies_local_privacy_checks() -> None:
    from src.core.rev.ports import EvidenceAdmissionDecision, EvidenceAdmissionStatus

    decision = EvidenceAdmissionDecision(
        scanner_id="oc5-scanner",
        policy_version="2026.12",
        malware=EvidenceAdmissionStatus.PASSED,
        dlp=EvidenceAdmissionStatus.PASSED,
        privacy=EvidenceAdmissionStatus.PASSED,
    )
    clean_item = _text_item(body=b"Launch milestone completed on 2026-11-11.")
    clean_scanner = _StubAdmissionScanner(Success(decision))
    hydrator = SharePointHydrator(
        FakeRevSharePointClient((clean_item,)),
        SharePointContext(tenant_id="t1", principal_mailbox="tpm@example.com", drive_id="drive-1"),
        admission_scanner=clean_scanner,
    )

    admitted = hydrator.hydrate(_candidate(), correlation_id="corr-pass")
    assert isinstance(admitted, Success)
    assert admitted.value.metadata_only is False
    assert "Launch milestone completed" in admitted.value.canonical_text

    credential_item = _text_item(
        item_id="item-secret",
        body=b"Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjMifQ.signaturevalue1234567890",
        etag="etag-secret",
    )
    secret_hydrator = SharePointHydrator(
        FakeRevSharePointClient((credential_item,)),
        SharePointContext(tenant_id="t1", principal_mailbox="tpm@example.com", drive_id="drive-1"),
        admission_scanner=_StubAdmissionScanner(Success(decision)),
    )
    blocked = secret_hydrator.hydrate(
        _candidate(resource_id="item-secret", etag="etag-secret"),
        correlation_id="corr-secret",
    )
    assert isinstance(blocked, Forbidden)


def test_rev_run_sharepoint_fixture_without_scanner_stages_no_candidates(tmp_path: Path) -> None:
    programs_root = tmp_path / "programs"
    knowledge_dir = programs_root / "demo" / "knowledge"
    knowledge_dir.mkdir(parents=True)
    (knowledge_dir / "engms_pages.yaml").write_text(
        "pages:\n"
        "  - id: launch-page\n"
        "    title: Launch status\n"
        "    url: https://contoso.sharepoint.com/sites/demo/launch.txt\n"
        "    program_ids: [demo]\n",
        encoding="utf-8",
    )
    fixture = tmp_path / "sharepoint-fixture.json"
    fixture.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "page_id": "launch-page",
                        "item_id": "drive-item-1",
                        "drive_id": "drive-1",
                        "site_id": "site-1",
                        "etag": "v3",
                        "name": "launch.txt",
                        "mime_type": "text/plain",
                        "last_modified": "2026-11-11T12:30:00Z",
                        "content_text": "Launch deployment completed 2026-11-11.",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        rev_app,
        [
            "run",
            "--program", "demo",
            "--mailbox", "tpm@example.com",
            "--sharepoint-fixture", str(fixture),
            "--programs-root", str(programs_root),
        ],
    )

    assert result.exit_code == 0, result.output
    report, _ = json.JSONDecoder().raw_decode(result.output)
    assert report["candidates_staged"] == 0
    assert load_pending_candidates("demo", programs_root=programs_root) == ()
