from __future__ import annotations

import inspect
from typing import Any

from src.core.archive_store import ConfirmedIssueArchivePaths
from src.core.archive_store import write_confirmed_issue as _write_confirmed_issue
from src.core.snapshot_store import write_confirmed


def write_confirmed_issue(*args: Any, **kwargs: Any) -> ConfirmedIssueArchivePaths:
    bound = inspect.signature(_write_confirmed_issue).bind_partial(*args, **kwargs)
    bound.apply_defaults()
    if bound.arguments["snapshot_source"] is None:
        bound.arguments["snapshot_source"] = write_confirmed(
            edition=bound.arguments["edition"],
            issue_number=bound.arguments["issue_number"],
            snapshot=bound.arguments["snapshot"],
            archive_root=bound.arguments["archive_root"],
            acquire_lock=bound.arguments["acquire_lock"],
            programs_root=bound.arguments["programs_root"],
        )
        bound.arguments["snapshot_is_staged"] = False
    return _write_confirmed_issue(*bound.args, **bound.kwargs)
