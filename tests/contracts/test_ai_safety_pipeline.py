from __future__ import annotations

import ast
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
AI_ROOT = REPO_ROOT / "src" / "ai"
EXCLUDED_MODULES = {
    "_pipeline.py",
    "client.py",
    "cost_guard.py",
    "deployment_fallback.py",
    "provider.py",
}

STRUCTURED_PIPELINE_CALLERS = {
    "src/ai/action_extractor.py": "action extraction",
    "src/ai/activation_judge.py": "activation assessment",
    "src/ai/backfill_extractor.py": "structured backfill extraction",
    "src/ai/claim_extractor.py": "claim extraction",
    "src/ai/discovery/_structured_event_markers.py": "structured event markers",
    "src/ai/discovery/kb_claim_extractor.py": "knowledge claim extraction",
    "src/ai/discovery/prose_event_extractor.py": "structured event extraction",
    "src/ai/intent_router.py": "intent routing",
    "src/ai/learning_distiller.py": "learning-rule distillation",
    "src/ai/m365_topic_router.py": "M365 topic routing",
    "src/ai/meeting_action_extractor.py": "meeting action extraction",
    "src/ai/onboard_assistant.py": "onboarding suggestions",
    "src/ai/rev/extractor.py": "REV structured extraction",
    "src/ai/rev/judge.py": "REV structured evaluation",
    "src/ai/setup_assistant.py": "setup suggestions",
    "src/commands/kb.py": "KB update planning",
}


def _module_has_llm_call(module: ast.Module) -> bool:
    return any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in {"chat", "structured"}
        for node in ast.walk(module)
    )


def _pipeline_calls(module: ast.Module) -> tuple[ast.Call, ...]:
    direct_names = {"process_generated_text"}
    module_names: set[str] = set()
    for node in module.body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "process_generated_text":
                    direct_names.add(alias.asname or alias.name)
                elif alias.name == "_pipeline":
                    module_names.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.endswith("._pipeline"):
                    module_names.add(alias.asname or alias.name.split(".")[-1])
    def dotted_name(node: ast.expr) -> str | None:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            prefix = dotted_name(node.value)
            return f"{prefix}.{node.attr}" if prefix else None
        return None

    return tuple(
        node
        for node in ast.walk(module)
        if isinstance(node, ast.Call)
        and (
            (
                isinstance(node.func, ast.Name)
                and node.func.id in direct_names
            )
            or (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "process_generated_text"
                and (
                    (
                        isinstance(node.func.value, ast.Name)
                        and node.func.value.id in module_names
                    )
                    or (dotted_name(node.func.value) or "").endswith("._pipeline")
                )
            )
        )
    )


def _module_uses_pipeline(module: ast.Module) -> bool:
    return bool(_pipeline_calls(module))


def _module_has_inline_safety_reimplementation(module: ast.Module) -> bool:
    """Return True if the module calls ``scan_text(...)`` AND
    ``InjectionDetector().scan(...)`` directly.

    D-26 regression guard: a module that re-implements the PII+injection
    pair by hand (without routing through ``process_generated_text``)
    bypasses the causality-sanitization stage and the optional grounding
    stage. The canonical safety wrapper is ``process_generated_text``;
    inline re-implementations are a contract violation.
    """
    has_scan_text = False
    has_injection_scan = False
    for node in ast.walk(module):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "scan_text"
        ):
            has_scan_text = True
        # ``InjectionDetector().scan(...)`` parses to a Call whose func
        # is an Attribute ``scan`` on a Call ``InjectionDetector()``.
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "scan"
            and isinstance(node.func.value, ast.Call)
            and isinstance(node.func.value.func, ast.Name)
            and node.func.value.func.id == "InjectionDetector"
        ):
            has_injection_scan = True
    return has_scan_text and has_injection_scan


def test_ai_modules_with_llm_calls_use_shared_safety_pipeline() -> None:
    violations: list[str] = []
    for file_path in sorted(AI_ROOT.rglob("*.py")):
        if file_path.name in EXCLUDED_MODULES:
            continue
        module = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
        if not _module_has_llm_call(module):
            continue
        if not _module_uses_pipeline(module):
            violations.append(str(file_path.relative_to(REPO_ROOT)).replace("\\", "/"))

    assert violations == []


def test_orchestrator_modules_with_direct_llm_calls_use_shared_safety_pipeline() -> None:
    """D-26: any src/commands or src/core module that calls an LLM client
    directly (``.chat``/``.structured``) — bypassing the src/ai feature modules
    that already enforce the pipeline — must route the model output through
    ``process_generated_text`` so no AI handoff escapes PII scrubbing and
    injection detection."""
    violations: list[str] = []
    for root in (REPO_ROOT / "src" / "commands", REPO_ROOT / "src" / "core"):
        for file_path in sorted(root.rglob("*.py")):
            module = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
            if not _module_has_llm_call(module):
                continue
            if not _module_uses_pipeline(module):
                violations.append(str(file_path.relative_to(REPO_ROOT)).replace("\\", "/"))

    assert violations == [], (
        "D-26: orchestrator modules make direct LLM calls without the shared safety "
        "pipeline (process_generated_text): " + ", ".join(violations)
    )


def test_no_ai_module_reimplements_safety_pipeline_inline() -> None:
    """D-26 regression guard: a module must not call ``scan_text(...)`` and
    ``InjectionDetector().scan(...)`` directly — that pair omits the
    causality-sanitization stage (and grounding) that the canonical
    ``process_generated_text`` wrapper applies. The contract freezes the rule
    so the former inline-pair bypass cannot return under a different name.

    The wrapper modules themselves (``_pipeline.py``, ``pii_scrubber.py``,
    ``injection_detector.py``) are the implementation and are excluded.
    """
    violations: list[str] = []
    excluded = {
        "_pipeline.py",
        "injection_detector.py",
        "safety/pii_scrubber.py",
        "safety/causality_sanitizer.py",
        "safety/confidence_tagger.py",
    }
    for file_path in sorted(AI_ROOT.rglob("*.py")):
        rel = file_path.relative_to(REPO_ROOT).as_posix()
        if any(rel.endswith(suffix) for suffix in excluded):
            continue
        module = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
        if _module_has_inline_safety_reimplementation(module):
            violations.append(rel)

    assert violations == [], (
        "D-26: these modules re-implement the PII+injection safety pair inline "
        "and must route through process_generated_text instead "
        "(see src/ai/_pipeline.py): " + ", ".join(violations)
    )


def _pipeline_callers() -> dict[str, tuple[ast.Call, ...]]:
    callers: dict[str, tuple[ast.Call, ...]] = {}
    for file_path in sorted((REPO_ROOT / "src").rglob("*.py")):
        module = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
        calls = _pipeline_calls(module)
        if calls:
            relative_path = file_path.relative_to(REPO_ROOT).as_posix()
            callers[relative_path] = calls
    return callers


def test_pipeline_callers_declare_grounding_mode() -> None:
    """Every pipeline call is explicitly narrative-grounded or structured."""
    callers = _pipeline_callers()
    classified_without_call = sorted(set(STRUCTURED_PIPELINE_CALLERS) - set(callers))
    assert classified_without_call == [], (
        "TSD-G01: structured caller classification is stale: "
        + ", ".join(classified_without_call)
    )

    missing: list[str] = []
    for relative_path, calls in sorted(callers.items()):
        for call in calls:
            keyword = next(
                (
                    keyword
                    for keyword in call.keywords
                    if keyword.arg == "allowed_items"
                ),
                None,
            )
            if keyword is None:
                missing.append(f"{relative_path}:{call.lineno}")
            elif (
                relative_path in STRUCTURED_PIPELINE_CALLERS
                and not (
                    isinstance(keyword.value, ast.Constant)
                    and keyword.value.value is None
                )
            ):
                missing.append(f"{relative_path}:{call.lineno} (structured)")

    assert missing == [], (
        "TSD-G01: every process_generated_text caller must declare "
        "allowed_items explicitly: " + ", ".join(missing)
    )


def test_discovered_narrative_callers_supply_grounding_evidence() -> None:
    """TSD-G01: report-facing narrative output cannot use safety-only mode."""
    callers = _pipeline_callers()
    violations: list[str] = []
    for relative_path, calls in sorted(callers.items()):
        if relative_path in STRUCTURED_PIPELINE_CALLERS:
            continue
        for call in calls:
            keyword = next(
                (
                    keyword
                    for keyword in call.keywords
                    if keyword.arg == "allowed_items"
                ),
                None,
            )
            if keyword is None or (
                isinstance(keyword.value, ast.Constant)
                and keyword.value.value is None
            ):
                violations.append(f"{relative_path}:{call.lineno}")

    assert violations == [], (
        "TSD-G01: report narrative callers must pass allowed_items to "
        "process_generated_text: " + ", ".join(violations)
    )


def test_pipeline_discovery_resolves_import_aliases_and_module_calls() -> None:
    module = ast.parse(
        "\n".join(
            (
                "from src.ai._pipeline import process_generated_text as scrub",
                "import src.ai._pipeline as ai_pipeline",
                "import src.ai._pipeline",
                "scrub(raw, allowed_items=items)",
                "ai_pipeline.process_generated_text(raw, allowed_items=items)",
                "src.ai._pipeline.process_generated_text(raw, allowed_items=items)",
            )
        )
    )

    assert [call.lineno for call in _pipeline_calls(module)] == [4, 5, 6]

    module_with_omission = ast.parse(
        "from src.ai import _pipeline as ai_pipeline\n"
        "ai_pipeline.process_generated_text(raw)\n"
    )
    calls = _pipeline_calls(module_with_omission)
    assert len(calls) == 1
    assert not any(keyword.arg == "allowed_items" for keyword in calls[0].keywords)
