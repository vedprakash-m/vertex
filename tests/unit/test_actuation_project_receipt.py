import json
from pathlib import Path

import pytest

from src.core import actuation_outbox as service
from src.core._db import open_program_db_with_retry
from src.core.actuation_outbox import DispatchResult, dispatch_leased_create_task, enqueue_create_task_intent, outbox_db_path
from src.core.ledger.durable_outbox_store import load_success_receipt
from tests.support.actuation_reconciliation import synthetic_authorized_effect_document, synthetic_completed_reconciliation


def test_create_restart_and_recovery_keep_project_name_with_space(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "programs"
    project = "Project With Space"
    key = "spaced-project"
    payload = {
        "operation": "create_task.v1", "operation_intent_id": key, "proposal_id": "proposal",
        "org": "org", "project": project,
        "authorized_effect": synthetic_authorized_effect_document(program_id="fixture", intent_id=key, project=project),
    }
    enqueue_create_task_intent(program_id="fixture", idempotency_key=key, operation_intent_id=key,
                               proposal_id="proposal", payload_json=json.dumps(payload), programs_root=root)

    def dispatch(entry) -> DispatchResult:
        return DispatchResult(succeeded=True, remote_id=42, remote_rev=2,
                              reconciliation=synthetic_completed_reconciliation(payload["authorized_effect"],
                                                                                 remote_id=42, remote_rev=2))

    original = service.mark_audited
    monkeypatch.setattr(service, "mark_audited", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("stop")))
    with pytest.raises(RuntimeError, match="stop"):
        dispatch_leased_create_task(program_id="fixture", idempotency_key=key, owner="worker", dispatch_fn=dispatch,
                                    programs_root=root)
    monkeypatch.setattr(service, "mark_audited", original)
    db = outbox_db_path("fixture", programs_root=root)
    receipt = json.loads(load_success_receipt(db, key) or "{}")
    assert receipt["project"] == project
    assert receipt["reconciliation"]["receipts"][0]["project"] == project
    with open_program_db_with_retry(db, durability="strict") as connection:
        connection.execute("UPDATE outbox SET lease_expires_at = '2000-01-01T00:00:00Z' WHERE outbox_id = ?", (key,))
    resumed = dispatch_leased_create_task(program_id="fixture", idempotency_key=key, owner="successor",
                                          dispatch_fn=lambda entry: pytest.fail("restart must not dispatch"),
                                          programs_root=root)
    assert resumed.status == "completed"
    assert resumed.entry.status == "completed"
