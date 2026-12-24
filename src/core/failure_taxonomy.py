"""WS-17: failure taxonomy for SRE-grade observability.

The taxonomy classifies failures into well-known **categories** so
`vertex observability diagnose --program <program>` can explain *what kind* of
failure hit on the last gather, the **operator remediation hint**, and
whether the failure is **retryable** (re-running gather may succeed)
or **persistent** (requires operator action).

Categories are deliberately small and stable. They cover the failure
shapes observed in PB-37/46/47 (the perf/SLO family) without becoming
an unbounded allowlist of exception types.

Why a taxonomy vs ad-hoc string matching?
- **Stable vocabulary.** `transient_auth` covers any 401/403 with a
  rotation hint. New connector exceptions get added once.
- **Operator-actionable.** Every category has a `next_command` the
  operator can run, so the diagnose output is a copy-paste recipe, not
  a wall of text.
- **Retryable hint.** The gather scheduler can use `retryable=True`
  to decide whether to auto-retry or escalate.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re
from typing import Any


class FailureCategory(str, Enum):
    """Stable failure categories for SRE-grade observability."""
    TRANSIENT_AUTH = "transient_auth"           # 401/403, token expired
    RATE_LIMIT = "rate_limit"                   # 429, throttled
    NETWORK = "network"                         # ConnectionError, DNS, timeout
    QUERY_TIMEOUT = "query_timeout"             # Kusto/WorkIQ/Graph SLA breach
    SCHEMA_DRIFT = "schema_drift"               # field missing/unexpected
    CONTRACT_REFUSAL = "contract_refusal"       # authored result contract refused
    CARDINALITY = "cardinality"                 # scalar/table cardinality mismatch
    COMPLETION = "completion"                   # provider reported partial/incomplete result
    PERMISSION = "permission"                   # least-privilege scope missing
    RESOURCE = "resource"                       # OOM, disk full, file lock
    CONFIG = "config"                           # missing/invalid program.yaml
    DATA_CORRUPTION = "data_corruption"         # JSONL/JSON parse fail, hash mismatch
    PII_LEAK = "pii_leak"                       # payload contains PII outside slots
    UNKNOWN = "unknown"                         # unclassified


@dataclass(frozen=True, slots=True)
class FailureClassification:
    """The result of running an exception through the failure taxonomy."""
    category: FailureCategory
    retryable: bool
    next_command: str
    detail: str


# Map of category → next-command hint shown in `observability diagnose`.
_NEXT_COMMANDS: dict[FailureCategory, str] = {
    FailureCategory.TRANSIENT_AUTH: "vertex doctor --check-auth --edition <name>",
    FailureCategory.RATE_LIMIT: "vertex gather --edition <name>   # auto-retries; if persistent, file connector ticket",
    FailureCategory.NETWORK: "vertex doctor --channels --edition <name>   # inspect channel reachability",
    FailureCategory.QUERY_TIMEOUT: "vertex doctor --kusto --edition <name>   # check cluster SLA + slow query log",
    FailureCategory.SCHEMA_DRIFT: "vertex doctor --channels --edition <name>   # compare field map against expected schema",
    FailureCategory.CONTRACT_REFUSAL: "vertex doctor --kusto --edition <name>   # inspect declared result contract",
    FailureCategory.CARDINALITY: "vertex doctor --kusto --edition <name>   # inspect query cardinality declaration",
    FailureCategory.COMPLETION: "vertex doctor --kusto --edition <name>   # inspect provider completion state",
    FailureCategory.PERMISSION: "vertex admin scope audit --edition <name>   # check least-privilege scopes vs posture",
    FailureCategory.RESOURCE: "vertex doctor --storage --edition <name>   # inspect disk + journal size",
    FailureCategory.CONFIG: "vertex doctor --kb --edition <name>   # inspect program.yaml / edition.yaml",
    FailureCategory.DATA_CORRUPTION: "vertex doctor --consistency --edition <name>   # inspect archive + hash chain",
    FailureCategory.PII_LEAK: "vertex doctor --privacy --edition <name>   # check PII redaction discipline",
    FailureCategory.UNKNOWN: "vertex observability diagnose --program <name> --format json   # capture full exception chain",
}


_RETRYABLE_CATEGORIES: frozenset[FailureCategory] = frozenset({
    FailureCategory.TRANSIENT_AUTH,
    FailureCategory.RATE_LIMIT,
    FailureCategory.NETWORK,
    FailureCategory.QUERY_TIMEOUT,
})


# Substring patterns used to map an exception message → a category.
# Patterns are matched case-insensitively; the order in this list is
# the priority order (first match wins).
_PATTERN_TABLE: tuple[tuple[FailureCategory, tuple[str, ...], bool], ...] = (
    # category, substring patterns, retryable
    (FailureCategory.RATE_LIMIT, ("rate limit", "429", "too many requests", "throttled", "throttling"), True),
    (FailureCategory.PERMISSION, ("403", "forbidden", "insufficient privileges", "scope"), False),
    (FailureCategory.TRANSIENT_AUTH, ("401", "unauthorized", "token expired", "authentication", "auth failed", "auth error", "auth required", "credential"), True),
    (
        FailureCategory.COMPLETION,
        (
            "partial results refused",
            "typed result is partial",
            "completion contains errors",
            "completion metadata",
            "incomplete completion",
        ),
        False,
    ),
    (
        FailureCategory.CARDINALITY,
        ("cardinality", "scalar_required", "exactly one row", "scalar result", "row count does not match"),
        False,
    ),
    (
        FailureCategory.CONTRACT_REFUSAL,
        (
            "declared projected",
            "row admission",
            "row budget",
            "decoded byte",
            "decoded-byte",
            "result limit",
            "declared result contract",
            "query identity does not match",
        ),
        False,
    ),
    (
        FailureCategory.QUERY_TIMEOUT,
        (
            "query timeout",
            "request timed out",
            "query timed out",
            "kusto timeout",
            "sla breach",
            "deadline",
            "locally cancelled",
            "local cancellation",
        ),
        True,
    ),
    (FailureCategory.NETWORK, ("connection", "timeout", "dns", "ssl", "tls", "reset by peer", "broken pipe", "service unavailable", "503"), True),
    (
        FailureCategory.RESOURCE,
        ("out of memory", "disk full", "no space", "filelock", "locked", "exceeded the allowed limits", "80da0001"),
        False,
    ),
    (
        FailureCategory.SCHEMA_DRIFT,
        (
            "schema",
            "semantic error",
            "failed to resolve column",
            "syntax error",
            "missing field",
            "unexpected field",
            "field not found",
            "unknown column",
            "finite numeric value",
        ),
        False,
    ),
    (FailureCategory.DATA_CORRUPTION, ("jsonl", "json decode", "checksum mismatch", "invalid manifest", "hash mismatch"), False),
    (FailureCategory.PII_LEAK, ("pii", "redaction", "outside slot"), False),
    (FailureCategory.CONFIG, ("missing required", "config", "yaml", "missing file", "invalid configuration"), False),
)

_STRUCTURED_CODE_CATEGORIES: dict[str, FailureCategory] = {
    "401": FailureCategory.TRANSIENT_AUTH,
    "403": FailureCategory.PERMISSION,
    "408": FailureCategory.QUERY_TIMEOUT,
    "429": FailureCategory.RATE_LIMIT,
    "500": FailureCategory.NETWORK,
    "502": FailureCategory.NETWORK,
    "503": FailureCategory.NETWORK,
    "504": FailureCategory.QUERY_TIMEOUT,
    "authenticationfailed": FailureCategory.TRANSIENT_AUTH,
    "authorizationfailed": FailureCategory.TRANSIENT_AUTH,
    "forbidden": FailureCategory.PERMISSION,
    "permissiondenied": FailureCategory.PERMISSION,
    "querythrottled": FailureCategory.RATE_LIMIT,
    "ratelimit": FailureCategory.RATE_LIMIT,
    "requestthrottled": FailureCategory.RATE_LIMIT,
    "throttling": FailureCategory.RATE_LIMIT,
    "toomanyrequests": FailureCategory.RATE_LIMIT,
    "requesttimedout": FailureCategory.QUERY_TIMEOUT,
    "querytimedout": FailureCategory.QUERY_TIMEOUT,
    "timeout": FailureCategory.QUERY_TIMEOUT,
    "serviceunavailable": FailureCategory.NETWORK,
    "temporarilyunavailable": FailureCategory.NETWORK,
    "semanticerror": FailureCategory.SCHEMA_DRIFT,
    "semanticexception": FailureCategory.SCHEMA_DRIFT,
    "syntaxerror": FailureCategory.SCHEMA_DRIFT,
    "80da0001": FailureCategory.RESOURCE,
}

_STRUCTURED_TYPE_CATEGORIES: dict[str, FailureCategory] = {
    "kustoauthenticationerror": FailureCategory.TRANSIENT_AUTH,
    "kustothrottlingerror": FailureCategory.RATE_LIMIT,
    "kustonetworkerror": FailureCategory.NETWORK,
    "kustoapierror": FailureCategory.UNKNOWN,
    "kustomultiapierror": FailureCategory.UNKNOWN,
    "querytimeouterror": FailureCategory.QUERY_TIMEOUT,
}

_PYTHON_TYPE_CATEGORIES: dict[str, FailureCategory] = {
    "timeouterror": FailureCategory.QUERY_TIMEOUT,
    "cancellederror": FailureCategory.QUERY_TIMEOUT,
    "permissionerror": FailureCategory.PERMISSION,
    "connectionerror": FailureCategory.NETWORK,
    "oserror": FailureCategory.NETWORK,
    "typeerror": FailureCategory.SCHEMA_DRIFT,
    "valueerror": FailureCategory.CONFIG,
    "configerror": FailureCategory.CONFIG,
}

_SAFE_PATTERN_BY_CATEGORY: dict[FailureCategory, str] = {
    FailureCategory.TRANSIENT_AUTH: "authentication",
    FailureCategory.RATE_LIMIT: "429",
    FailureCategory.NETWORK: "connection",
    FailureCategory.QUERY_TIMEOUT: "query timeout",
    FailureCategory.SCHEMA_DRIFT: "schema",
    FailureCategory.CONTRACT_REFUSAL: "declared result contract",
    FailureCategory.CARDINALITY: "cardinality",
    FailureCategory.COMPLETION: "completion contains errors",
    FailureCategory.PERMISSION: "403",
    FailureCategory.RESOURCE: "out of memory",
    FailureCategory.CONFIG: "config",
    FailureCategory.DATA_CORRUPTION: "json decode",
    FailureCategory.PII_LEAK: "pii",
}

def classify_exception(exc: BaseException | str) -> FailureClassification:
    """Map an exception (or its string form) to a FailureClassification.

    Used by `vertex observability diagnose` to explain the last failure, and
    by the run-telemetry writer to tag the failure category in the
    per-channel health log."""
    chain = _exception_chain(exc)
    for candidate in chain:
        if not isinstance(candidate, BaseException):
            continue
        category = _classify_structured_exception(candidate)
        if category is not None and category is not FailureCategory.UNKNOWN:
            return _classification(category, "matched structured exception metadata")
    text = _exception_text(chain)
    status = re.search(r"(?<!\w)(401|403)(?!\w)", text)
    if status is not None:
        category = _STRUCTURED_CODE_CATEGORIES[status.group(1)]
        return _classification(category, f"matched pattern: {status.group(1)!r}")
    for candidate in chain:
        if not isinstance(candidate, BaseException):
            continue
        category = _classify_exception_type(candidate)
        if category is not None:
            return _classification(category, "matched structured exception type")

    for category, substrings, retryable in _PATTERN_TABLE:
        for substring in substrings:
            if _pattern_matches(text, substring):
                return FailureClassification(
                    category=category,
                    retryable=retryable,
                    next_command=_NEXT_COMMANDS[category],
                    detail=f"matched pattern: {substring!r}",
                )
    for candidate in chain:
        if isinstance(candidate, BaseException) and any(
            kind.__name__.lower() in {"autherror", "credentialexpired"} for kind in type(candidate).__mro__
        ):
            return _classification(FailureCategory.TRANSIENT_AUTH, "matched authentication exception type")
    return FailureClassification(
        category=FailureCategory.UNKNOWN,
        retryable=False,
        next_command=_NEXT_COMMANDS[FailureCategory.UNKNOWN],
        detail="no pattern matched; treat as novel failure",
    )


def classify_safely(exc: BaseException | str) -> FailureCategory:
    try:
        return classify_exception(exc).category
    except Exception:
        return FailureCategory.UNKNOWN


def safe_failure_suffix(error: BaseException | str) -> str:
    """Return only the taxonomy's fixed matched pattern, if any."""
    failure = classify_exception(error)
    if failure.category is FailureCategory.UNKNOWN:
        return ""
    if failure.detail.startswith("matched pattern:"):
        return f"; {failure.detail}"
    return f"; matched pattern: '{_SAFE_PATTERN_BY_CATEGORY[failure.category]}'"


def classify_message(message: str) -> FailureClassification:
    """Convenience for callers that already have a string (no exception)."""
    return classify_exception(message)


def is_retryable(category: FailureCategory) -> bool:
    """Whether a category suggests auto-retry is safe."""
    return category in _RETRYABLE_CATEGORIES


def classify_category(category: FailureCategory) -> FailureClassification:
    """Classify an explicitly recorded category without inspecting message text."""
    return FailureClassification(
        category=category,
        retryable=is_retryable(category),
        next_command=_NEXT_COMMANDS[category],
        detail="explicit failure category",
    )


def all_categories() -> tuple[FailureCategory, ...]:
    """Return the full taxonomy in stable declaration order."""
    return tuple(FailureCategory)


# -------- internals --------


def _exception_text(exc: BaseException | str | tuple[BaseException | str, ...]) -> str:
    chain = exc if isinstance(exc, tuple) else _exception_chain(exc)
    return " | ".join(str(candidate).lower() for candidate in chain)


def _exception_chain(exc: BaseException | str) -> tuple[BaseException | str, ...]:
    if isinstance(exc, str):
        return (exc,)
    chain: list[BaseException | str] = []
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append(current)
        current = current.__cause__ or current.__context__
    return tuple(chain)


def _classify_structured_exception(exc: BaseException) -> FailureCategory | None:
    for exception_type in type(exc).__mro__:
        category = _STRUCTURED_TYPE_CATEGORIES.get(exception_type.__name__.lower())
        if category is not None and category is not FailureCategory.UNKNOWN:
            return category

    for value in _structured_values(exc):
        if isinstance(value, int) and not isinstance(value, bool):
            category = _STRUCTURED_CODE_CATEGORIES.get(str(value))
        elif isinstance(value, str):
            normalized = re.sub(r"[^a-z0-9]", "", value.lower())
            category = _STRUCTURED_CODE_CATEGORIES.get(normalized)
            if category is None:
                if normalized.endswith("throttlingexception"):
                    category = FailureCategory.RATE_LIMIT
                elif normalized.endswith("authenticationexception"):
                    category = FailureCategory.TRANSIENT_AUTH
                elif normalized.endswith("semanticexception"):
                    category = FailureCategory.SCHEMA_DRIFT
        else:
            category = None
        if category is not None:
            return category
    return None


def _classify_exception_type(exc: BaseException) -> FailureCategory | None:
    for exception_type in type(exc).__mro__:
        category = _PYTHON_TYPE_CATEGORIES.get(exception_type.__name__.lower())
        if category is not None:
            return category
    return None


def _structured_values(exc: BaseException) -> tuple[Any, ...]:
    values: list[Any] = []
    for name in ("status_code", "status", "http_status_code", "code", "error_code"):
        value = getattr(exc, name, None)
        if value is not None and not isinstance(value, (dict, list, tuple)):
            values.append(value)

    for name in ("http_response", "response"):
        response = getattr(exc, name, None)
        if response is not None:
            for attr in ("status_code", "status"):
                value = getattr(response, attr, None)
                if value is not None:
                    values.append(value)

    api_error = _call_structured_getter(exc, "get_api_error")
    api_errors = _call_structured_getter(exc, "get_api_errors")
    candidates = [
        getattr(exc, "error", None),
        *(api_errors if isinstance(api_errors, (list, tuple)) else ()),
        api_error,
        getattr(exc, "kusto_response", None),
    ]
    for candidate in candidates:
        values.extend(_structured_object_values(candidate))
    return tuple(values)


def _structured_object_values(value: Any) -> tuple[Any, ...]:
    if value is None:
        return ()
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return (value,)
    if isinstance(value, dict):
        result: list[Any] = []
        for key, nested in value.items():
            if key in {"error", "code", "status", "status_code", "type", "@type"}:
                result.extend(_structured_object_values(nested))
            elif isinstance(nested, (dict, list, tuple)) and key in {
                "OneApiErrors",
                "errors",
                "Exceptions",
            }:
                result.extend(_structured_object_values(nested))
        return tuple(result)
    if isinstance(value, (list, tuple)):
        return tuple(
            item
            for nested in value
            for item in _structured_object_values(nested)
        )
    result = []
    for attr in ("code", "status_code", "status", "type"):
        nested = getattr(value, attr, None)
        if nested is not None:
            result.append(nested)
    return tuple(result)


def _call_structured_getter(exc: BaseException, name: str) -> Any:
    getter = getattr(exc, name, None)
    if not callable(getter):
        return None
    try:
        return getter()
    except Exception:
        return None


def _pattern_matches(text: str, pattern: str) -> bool:
    if re.fullmatch(r"[a-z0-9]+(?: [a-z0-9]+)*", pattern):
        return re.search(rf"(?<!\w){re.escape(pattern)}(?!\w)", text) is not None
    return pattern in text


def _classification(category: FailureCategory, detail: str) -> FailureClassification:
    return FailureClassification(
        category=category,
        retryable=is_retryable(category),
        next_command=_NEXT_COMMANDS[category],
        detail=detail,
    )


# Whitelist-checked regex for "PII redaction" sub-claim (used by tests
# to ensure the pattern table is exhaustive for known shapes).
def _all_patterns_compile() -> bool:
    """Sanity check that all patterns are valid substrings (always true; here as a hook for future regex upgrades)."""
    for _, substrings, _ in _PATTERN_TABLE:
        for substring in substrings:
            assert isinstance(substring, str) and substring
    return True
