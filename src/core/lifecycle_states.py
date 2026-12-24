"""Shared lifecycle interpretation; persisted domain states are never rewritten."""

from enum import Enum

from src.core.models_v2 import LifecycleEventKind


class LifecycleState(str, Enum):
    PROPOSED = "proposed"
    ACTIVE = "active"
    AT_RISK = "at_risk"
    BLOCKED = "blocked"
    BREACHED = "breached"
    ESCALATED = "escalated"
    DEFERRED = "deferred"
    TERMINAL = "terminal"
    UNKNOWN = "unknown"


_STATES = {
    "risk": {
        "open": LifecycleState.ACTIVE, "escalated": LifecycleState.ESCALATED,
        "mitigated": LifecycleState.TERMINAL, "accepted": LifecycleState.TERMINAL,
        "closed": LifecycleState.TERMINAL,
    },
    "dependency": {
        "active": LifecycleState.ACTIVE, "resolved": LifecycleState.TERMINAL,
        "broken": LifecycleState.TERMINAL,
    },
    "decision": {
        "proposed": LifecycleState.PROPOSED, "decided": LifecycleState.TERMINAL,
        "superseded": LifecycleState.TERMINAL, "reverted": LifecycleState.TERMINAL,
        "withdrawn": LifecycleState.TERMINAL,
    },
    "action": {
        "proposed": LifecycleState.PROPOSED, "open": LifecycleState.ACTIVE,
        "in_progress": LifecycleState.ACTIVE, "done": LifecycleState.TERMINAL,
        "cancelled": LifecycleState.TERMINAL,
    },
    "claim": {
        "open": LifecycleState.ACTIVE, "met": LifecycleState.TERMINAL,
        "contradicted": LifecycleState.BREACHED, "stale": LifecycleState.AT_RISK,
        "deferred": LifecycleState.DEFERRED, "resolved": LifecycleState.TERMINAL,
    },
    "intervention": {
        "approved": LifecycleState.ACTIVE, "dismissed": LifecycleState.TERMINAL,
        "closed": LifecycleState.TERMINAL,
    },
    "milestone": {
        "on_track": LifecycleState.ACTIVE, "at_risk": LifecycleState.AT_RISK,
        "missed": LifecycleState.BREACHED, "completed": LifecycleState.TERMINAL,
        "deferred": LifecycleState.DEFERRED, "unknown": LifecycleState.UNKNOWN,
    },
}

_SCHEDULE = {
    "ok": LifecycleState.ACTIVE, "at_risk": LifecycleState.AT_RISK,
    "slipped": LifecycleState.BREACHED, "blocked": LifecycleState.BLOCKED,
}

_EVENTS = {
    LifecycleEventKind.BREACH: LifecycleState.BREACHED,
    LifecycleEventKind.ESCALATION: LifecycleState.ESCALATED,
    LifecycleEventKind.CLOSURE: LifecycleState.TERMINAL,
}

LIFECYCLE_FACT_DOMAINS = {
    "milestone.entry": "milestone", "risk.entry": "risk", "decision.entry": "decision",
    "dependency.link": "dependency", "action.item": "action", "claim.entry": "claim",
}
LIFECYCLE_EVENT_FACT_TYPES = {
    "risk.lifecycle", "dependency.lifecycle", "decision.lifecycle",
    "action.lifecycle", "claim.lifecycle", "intervention.lifecycle",
}


def _value(value: str | Enum | None) -> str:
    return (value.value if isinstance(value, Enum) else value or "").strip().lower()


def lifecycle_state(
    domain: str, status: str | Enum | None, *, schedule_status: str | Enum | None = None,
) -> LifecycleState:
    state = _STATES.get(domain, {}).get(_value(status), LifecycleState.UNKNOWN)
    if domain == "dependency" and state is LifecycleState.ACTIVE and schedule_status is not None:
        return _SCHEDULE.get(_value(schedule_status), LifecycleState.UNKNOWN)
    return state


def is_terminal_lifecycle_status(domain: str, status: str | Enum | None) -> bool:
    state = lifecycle_state(domain, status)
    return state is LifecycleState.TERMINAL or (domain in {"claim", "milestone"} and state is LifecycleState.DEFERRED)


def lifecycle_event_state(kind: LifecycleEventKind) -> LifecycleState | None:
    return _EVENTS.get(kind)
