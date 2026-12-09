"""Generate canonical gate and typed-config reference fragments.

The generated ``spec_reference_snapshot.md`` owns the gate/config tables.
CLI command and exit-code contracts remain in the separately generated
``cli_reference_snapshot.md``.
"""

from __future__ import annotations

import argparse
import ast
import dataclasses
import sys
import tempfile
import types
from pathlib import Path
from typing import Any, Union, get_args, get_origin, get_type_hints


REPO_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = REPO_ROOT / "tests" / "contracts" / "spec_reference_snapshot.md"
CLI_REFERENCE_PATH = REPO_ROOT / "tests" / "contracts" / "cli_reference_snapshot.md"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.core.models_v2 import (
    ADOConfig,
    AIConfig,
    EditionConfig,
    GatherActivationConfig,
    KustoConfig,
    M365Config,
    Program,
    WorkIQRetrievalConfig,
)
from src.core.quality_gates.gate_registry import (
    CONTRACT_ONLY_GATE_REFERENCES,
    QG_POLICY_MATRIX,
    RUNTIME_GATE_REFERENCES,
)


CONFIG_REFERENCE_TYPES: tuple[type[Any], ...] = (
    Program,
    EditionConfig,
    ADOConfig,
    AIConfig,
    KustoConfig,
    M365Config,
    WorkIQRetrievalConfig,
    GatherActivationConfig,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero when the generated snapshot differs from the checked-in file.",
    )
    args = parser.parse_args(argv)
    rendered = render_reference_snapshot()
    target = args.output.resolve()
    if not CLI_REFERENCE_PATH.exists():
        print(
            f"FAIL: {CLI_REFERENCE_PATH.relative_to(REPO_ROOT)} does not exist; "
            "run scripts/generate_cli_reference.py first.",
            file=sys.stderr,
        )
        return 2
    if args.check:
        if not target.exists():
            print(f"FAIL: {target} does not exist; run without --check to seed it.", file=sys.stderr)
            return 2
        if target.read_text(encoding="utf-8") != rendered:
            print(f"FAIL: {target} drifted from the live gate/config models.", file=sys.stderr)
            return 1
        print(f"OK: {target} matches the live gate/config models.")
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_text_atomic(target, rendered)
    print(f"Wrote {target}")
    return 0


def render_reference_snapshot() -> str:
    lines = [
        "# Vertex Generated Spec References",
        "",
        "Generated from `src/core/quality_gates/gate_registry.py` and typed config models.",
        "Do not edit manually. Regenerate with `python scripts/generate_spec_references.py`.",
        "",
        "## CLI Exit-Code Authority",
        "",
        "Numeric CLI command semantics are owned by "
        "`tests/contracts/cli_reference_snapshot.md`, generated from the live "
        "Typer command tree by `scripts/generate_cli_reference.py`. This "
        "snapshot does not duplicate command exits; canonical specs cite that "
        "generated authority instead.",
        "",
        "## Runtime Quality Gates",
        "",
        "| Gate | Check | Forceable | Failure exit |",
        "|---|---|---|---|",
    ]
    failure_exits = _runtime_failure_exit_codes()
    for reference in RUNTIME_GATE_REFERENCES:
        exits = sorted(failure_exits.get(reference.id, set()))
        exit_text = " / ".join(str(exit_code) for exit_code in exits) if exits else "0 (no failing call)"
        lines.append(
            f"| **{reference.id}** | {_escape(reference.check)} | "
            f"{'Yes' if reference.forceable else 'No'} | {exit_text} |"
        )
    lines.extend(["", "## Contract-Only Quality Gates", "", "| Gate | Contract | Forceable |", "|---|---|---|"])
    for reference in CONTRACT_ONLY_GATE_REFERENCES:
        lines.append(
            f"| **{reference.id}** | {_escape(reference.check)} | "
            f"{'Yes' if reference.forceable else 'No'} |"
        )
    lines.extend(
        [
            "",
            "## Reserved and Policy Quality Gates",
            "",
            "| Gate | Policy | Enforcement point | Behavior | Forceable | Activation | Delegate |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for policy in QG_POLICY_MATRIX:
        lines.append(
            "| **{id}** | {name} | {point} | {behavior} | {forceable} | {activates} | {delegate} |".format(
                id=policy.id,
                name=_escape(policy.name),
                point=_escape(policy.enforcement_point),
                behavior=_escape(policy.enforce_behavior),
                forceable=_escape(policy.forceable),
                activates=_escape(policy.activates),
                delegate=_escape(policy.delegates_to or ""),
            )
        )
    lines.extend(["", "## Typed Config Reference", ""])
    for model in CONFIG_REFERENCE_TYPES:
        lines.extend(_render_dataclass_reference(model))
    return "\n".join(lines).rstrip() + "\n"


def _render_dataclass_reference(model: type[Any]) -> list[str]:
    hints = get_type_hints(model)
    lines = [
        f"### `{model.__name__}`",
        "",
        "| Field | Type | Required | Default |",
        "|---|---|---|---|",
    ]
    for field in dataclasses.fields(model):
        required = field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING
        if required:
            default = ""
        elif field.default is not dataclasses.MISSING:
            default = repr(field.default)
        else:
            default = "<factory>"
        lines.append(
            f"| `{field.name}` | `{_escape(_type_label(hints[field.name]))}` | "
            f"{'Yes' if required else 'No'} | `{_escape(default)}` |"
        )
    lines.append("")
    return lines


def _runtime_failure_exit_codes() -> dict[str, set[int]]:
    result: dict[str, set[int]] = {}
    source_files = [
        *sorted((REPO_ROOT / "src" / "core" / "quality_gates").glob("*.py")),
        REPO_ROOT / "src" / "commands" / "confirm.py",
        *sorted((REPO_ROOT / "src" / "commands" / "confirm_stages").glob("*.py")),
    ]
    for path in source_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            if not (
                isinstance(call.func, ast.Name)
                and call.func.id == "GateEvaluation"
            ):
                continue
            gate_id = _literal_call_value(call, "gate_id", 0)
            passed = _literal_call_value(call, "passed", 1)
            exit_code = _literal_call_value(call, "exit_code", 3)
            if isinstance(gate_id, str) and passed is False and isinstance(exit_code, int):
                result.setdefault(gate_id, set()).add(exit_code)
    return result


def _literal_call_value(call: ast.Call, name: str, position: int) -> object | None:
    node: ast.expr | None = None
    for keyword in call.keywords:
        if keyword.arg == name:
            node = keyword.value
            break
    if node is None and position < len(call.args):
        node = call.args[position]
    if node is None:
        return None
    try:
        return ast.literal_eval(node)
    except (TypeError, ValueError):
        return None


def _type_label(annotation: Any) -> str:
    if annotation is Any:
        return "any"
    if annotation is type(None):
        return "None"
    if annotation is Ellipsis:
        return "..."
    origin = get_origin(annotation)
    arguments = get_args(annotation)
    if origin in (types.UnionType, Union):
        return " | ".join(_type_label(argument) for argument in arguments)
    if origin is not None:
        rendered_origin = getattr(origin, "__name__", str(origin).replace("typing.", ""))
        if arguments:
            return f"{rendered_origin}[{', '.join(_type_label(argument) for argument in arguments)}]"
        return rendered_origin
    if hasattr(annotation, "__name__"):
        return annotation.__name__
    return str(annotation).replace("typing.", "")


def _write_text_atomic(target: Path, content: str) -> None:
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=str(target.parent),
        prefix=f".{target.name}.",
        suffix=".tmp",
        delete=False,
    ) as handle:
        handle.write(content)
        temp_path = Path(handle.name)
    temp_path.replace(target)


def _escape(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


if __name__ == "__main__":
    raise SystemExit(main())
