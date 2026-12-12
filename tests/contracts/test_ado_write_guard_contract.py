from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
_SUBPROCESS_CALLEES = {
    "subprocess.run",
    "subprocess.Popen",
    "subprocess.call",
    "subprocess.check_call",
    "subprocess.check_output",
    "os.system",
    "os.spawnl",
    "os.spawnlp",
    "os.spawnv",
    "os.spawnvp",
}
SUBPROCESS_BASELINE = {
    key: tuple(value)
    for key, value in json.loads(
        (REPO_ROOT / "governance/ado-write-subprocess-baseline.json").read_text(
            encoding="utf-8"
        )
    ).items()
}


def _subprocess_calls() -> dict[str, tuple[str, str]]:
    found: dict[str, tuple[str, str]] = {}
    for root in (REPO_ROOT / "src", REPO_ROOT / "scripts"):
        for path in sorted(root.rglob("*.py")):
            relative = path.relative_to(REPO_ROOT).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            parents = {
                child: node
                for node in ast.walk(tree)
                for child in ast.iter_child_nodes(node)
            }
            subprocess_aliases = _imported_callees(
                tree,
                module="subprocess",
                names={"run", "Popen", "call", "check_call", "check_output"},
            )
            subprocess_aliases.update(
                _imported_callees(
                    tree,
                    module="os",
                    names={"system", "spawnl", "spawnlp", "spawnv", "spawnvp"},
                )
            )
            ordinals: dict[tuple[str, str], int] = {}
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                callee = ast.unparse(node.func)
                callee = subprocess_aliases.get(callee, callee)
                if callee not in _SUBPROCESS_CALLEES:
                    continue
                function = "<module>"
                ancestor = node
                while ancestor in parents:
                    ancestor = parents[ancestor]
                    if isinstance(ancestor, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        function = ancestor.name
                        break
                executable = ast.unparse(node.args[0]) if node.args else "<none>"
                fingerprint = hashlib.sha256(
                    ast.dump(node, include_attributes=False).encode()
                ).hexdigest()
                ordinal_key = (function, callee)
                ordinals[ordinal_key] = ordinals.get(ordinal_key, 0) + 1
                key = f"{relative}:{function}:{callee}:{ordinals[ordinal_key]}"
                found[key] = (executable, fingerprint)
    return found


def test_subprocess_sites_match_reviewed_baseline() -> None:
    assert _subprocess_calls() == SUBPROCESS_BASELINE


def _mutation_violations(source: str, relative: str) -> list[str]:
    violations: list[str] = []
    if relative == "src/core/ado_write_gateway.py":
        return violations
    tree = ast.parse(source)
    parents = {
        child: node
        for node in ast.walk(tree)
        for child in ast.iter_child_nodes(node)
    }
    network_aliases = _imported_callees(
        tree,
        module="requests",
        names={"post", "patch", "put", "delete", "request"},
    )
    network_aliases.update(
        _imported_callees(
            tree,
            module="httpx",
            names={"post", "patch", "put", "delete", "request"},
        )
    )
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        callee = ast.unparse(node.func)
        callee = network_aliases.get(callee, callee)
        functions: list[str] = []
        ancestor = node
        while ancestor in parents:
            ancestor = parents[ancestor]
            if isinstance(ancestor, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append(ancestor.name)
        mutation_call = callee in {
            "requests.post",
            "requests.patch",
            "requests.put",
            "requests.delete",
            "httpx.post",
            "httpx.patch",
            "httpx.put",
            "httpx.delete",
        }
        if isinstance(node.func, ast.Attribute) and node.func.attr in {
            "post",
            "patch",
            "put",
            "delete",
        }:
            root = ast.unparse(node.func.value).lower()
            mutation_call = any(
                token in root
                for token in ("session", "client", "request", "http", "transport")
            )
        dynamic_mutation = (
            callee == "getattr"
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and node.args[1].value in {"post", "patch", "put", "delete"}
        )
        generic_request = callee.endswith(".request")
        if generic_request:
            mutation_call = not (
                relative == "src/core/ado_client.py"
                and "_request_with_progress" in functions
            )
        if callee == "urllib.request.Request":
            method = next(
                (
                    keyword.value
                    for keyword in node.keywords
                    if keyword.arg == "method"
                ),
                None,
            )
            has_body = len(node.args) >= 2 or any(
                keyword.arg == "data" for keyword in node.keywords
            )
            if (
                (
                    isinstance(method, ast.Constant)
                    and method.value in {"POST", "PATCH", "PUT", "DELETE"}
                    or method is None
                    and has_body
                )
                and not (
                    relative == "src/m365/azure_prompt_shields.py"
                    and "_call_shield_api" in functions
                )
            ):
                mutation_call = True
        if mutation_call or dynamic_mutation:
            violations.append(f"{relative}:{node.lineno}:{callee}")
    return violations


def test_ado_mutation_transport_exists_only_in_gateway() -> None:
    violations: list[str] = []
    for root in (REPO_ROOT / "src", REPO_ROOT / "scripts"):
        for path in root.rglob("*.py"):
            relative = path.relative_to(REPO_ROOT).as_posix()
            violations.extend(
                _mutation_violations(path.read_text(encoding="utf-8"), relative)
            )
    assert violations == []


@pytest.mark.parametrize(
    "source",
    (
        "session.request(method, 'https://example.test')",
        "session.put('https://example.test', data=b'x')",
        "getattr(session, 'patch')",
        "urllib.request.Request('https://example.test', method='POST')",
        "urllib.request.Request('https://example.test', data=b'x')",
    ),
)
def test_ast_contract_rejects_seeded_dynamic_write_paths(source: str) -> None:
    module = f"import urllib.request\nmethod = 'POST'\nsession = object()\n{source}\n"
    assert _mutation_violations(module, "src/example_escape.py")


def test_ast_contract_rejects_imported_request_aliases() -> None:
    source = "from requests import post as send\nsend('https://example.test')\n"
    assert _mutation_violations(source, "src/example_escape.py")


def _imported_callees(
    tree: ast.AST,
    *,
    module: str,
    names: set[str],
) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.ImportFrom)
            and node.module == module
            and node.level == 0
        ):
            for imported in node.names:
                if imported.name in names:
                    aliases[imported.asname or imported.name] = (
                        f"{module}.{imported.name}"
                    )
    return aliases


def test_ado_client_is_read_capability_only() -> None:
    path = REPO_ROOT / "src/core/ado_client.py"
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    assert not any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in {"create_saved_query", "_build_mutation_session"}
        for node in ast.walk(tree)
    )
    assert "_mutation_session" not in source
    assert "VERTEX_ADO_LIVE_CREATE_INTENT" not in (
        REPO_ROOT / "src/m365/ado_writer.py"
    ).read_text(encoding="utf-8")


def test_public_gateway_accepts_only_the_operation_descriptor() -> None:
    source = (REPO_ROOT / "src/core/ado_write_gateway.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source)
    function = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "dispatch_ado_write"
    )
    assert [argument.arg for argument in function.args.args] == ["operation"]
    assert not function.args.kwonlyargs
    assert function.decorator_list == []
    assert "ADO_WRITE_PAT" not in source
    assert "keyring" not in source
