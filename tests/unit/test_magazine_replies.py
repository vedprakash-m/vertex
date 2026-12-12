from __future__ import annotations

from pathlib import Path

import pytest

from src.core.magazine.replies import (
    load_replies,
    load_reply_excerpts,
)


def test_load_replies_refuses_legacy_yaml(tmp_path: Path) -> None:
    path = tmp_path / "replies.yaml"
    path.write_text(
        "schema_version: '1.0'\nbatch_id: batch-1\nrows: []\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Invalid JSONL"):
        load_replies(path)


def test_load_reply_excerpts_refuses_legacy_yaml(tmp_path: Path) -> None:
    path = tmp_path / "reply_excerpts.yaml"
    path.write_text(
        "schema_version: '1.0'\nrows: [{code: A1-a1b2c3, text: yes}]\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Invalid JSONL"):
        load_reply_excerpts(path)


def test_load_reply_journals_allow_missing_files(tmp_path: Path) -> None:
    assert load_replies(tmp_path / "missing-replies.jsonl") == ()
    assert load_reply_excerpts(tmp_path / "missing-excerpts.jsonl") == ()
