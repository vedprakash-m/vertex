from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from src.core.exceptions import ConfigError


class UniqueKeySafeLoader(yaml.SafeLoader):
    def __init__(self, stream: str) -> None:
        super().__init__(stream)
        self._checked_mappings: set[yaml.MappingNode] = set()

    def flatten_mapping(self, node: yaml.MappingNode) -> None:
        # Check authored keys before merges expand; aliased nodes may be revisited.
        if node not in self._checked_mappings:
            self._checked_mappings.add(node)
            keys: set[Any] = set()
            for key_node, _ in node.value:
                if key_node.tag in {"tag:yaml.org,2002:merge", "tag:yaml.org,2002:value"}:
                    key = key_node.value
                else:
                    key = self.construct_object(key_node)
                try:
                    if key in keys:
                        raise yaml.constructor.ConstructorError(problem="duplicate explicit mapping key")
                    keys.add(key)
                except TypeError as error:
                    raise yaml.constructor.ConstructorError(problem="unhashable mapping key") from error
        # Keep established first-alias-wins semantics across PyYAML 6.0.3/6.0.4;
        # 6.0.4 deduplicates merged scalar-node ids and can select a later alias.
        merge: list[tuple[yaml.Node, yaml.Node]] = []
        index = 0
        while index < len(node.value):
            key_node, value_node = node.value[index]
            if key_node.tag == "tag:yaml.org,2002:merge":
                del node.value[index]
                if isinstance(value_node, yaml.MappingNode):
                    self.flatten_mapping(value_node)
                    merge.extend(value_node.value)
                elif isinstance(value_node, yaml.SequenceNode):
                    submerge: list[list[tuple[yaml.Node, yaml.Node]]] = []
                    for subnode in value_node.value:
                        if not isinstance(subnode, yaml.MappingNode):
                            raise yaml.constructor.ConstructorError(
                                "while constructing a mapping",
                                node.start_mark,
                                "expected a mapping for merging, but found %s" % subnode.id,
                                subnode.start_mark,
                            )
                        self.flatten_mapping(subnode)
                        submerge.append(subnode.value)
                    submerge.reverse()
                    for values in submerge:
                        merge.extend(values)
                else:
                    raise yaml.constructor.ConstructorError(
                        "while constructing a mapping",
                        node.start_mark,
                        "expected a mapping or list of mappings for merging, but found %s"
                        % value_node.id,
                        value_node.start_mark,
                    )
            elif key_node.tag == "tag:yaml.org,2002:value":
                key_node.tag = "tag:yaml.org,2002:str"
                index += 1
            else:
                index += 1
        if merge:
            node.value = merge + node.value


try:
    _FAST_YAML_LOADER: type = yaml.CSafeLoader
except AttributeError:  # LibYAML not available in this environment; pure-Python fallback.
    _FAST_YAML_LOADER = yaml.SafeLoader


def fast_safe_load(text: str) -> Any:
    """specs/people.md §8.5: "The loader uses LibYAML `CSafeLoader` when
    available with behavior-parity coverage for the pure-Python fallback."
    Deliberately scoped to the shared people-registry loaders that name
    this requirement (entities/people_directory/teams/memberships,
    Phase 2a/3) -- NOT a blanket replacement of `load_yaml_mapping`/
    `load_yaml_list`'s `yaml.safe_load` elsewhere in this module, which
    have many callers across the wider codebase outside this spec's
    scope and would need their own separate behavior-parity review."""
    return yaml.load(text, Loader=_FAST_YAML_LOADER)


def load_yaml_document_strict(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(
            f"Cannot read configuration at {path} ({type(error).__name__}). "
            "Preserve the file; check access and UTF-8 before retrying."
        ) from error
    try:
        document = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError) as error:
        raise ConfigError(
            f"Cannot parse configuration at {path} ({type(error).__name__}). "
            "Preserve the file; check YAML syntax and values before retrying."
        ) from error
    return document


def load_yaml_mapping_strict(path: Path) -> dict[str, Any]:
    document = load_yaml_document_strict(path)
    if not isinstance(document, dict):
        raise ConfigError(f"Expected mapping at top-level in {path}.")
    return document


def load_yaml_mapping(
    path: Path,
    *,
    required: bool = True,
    default: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not path.exists():
        if required:
            raise ConfigError(f"Missing required file: {path}")
        return dict(default) if default is not None else {}
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (yaml.YAMLError, OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"Invalid YAML in {path}: {error}") from error
    if not isinstance(document, dict):
        raise ConfigError(f"Expected mapping at top-level in {path}")
    return document


def load_optional_yaml_mapping(path: Path) -> dict[str, Any] | None:
    """Like `load_yaml_mapping(path, required=False)`, but returns `None`
    (not `{}`) for a missing file -- the shape several registry modules
    need to distinguish "file absent" from "file present but empty"."""
    if not path.exists():
        return None
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (yaml.YAMLError, OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"Invalid YAML in {path}: {error}") from error
    if not isinstance(document, dict):
        raise ConfigError(f"Expected mapping at top-level in {path}")
    return document


def load_yaml_list(path: Path, *, required: bool = True) -> list[Any]:
    if not path.exists():
        if required:
            raise ConfigError(f"Missing required file: {path}")
        return []
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    except (yaml.YAMLError, OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"Invalid YAML in {path}: {error}") from error
    if not isinstance(document, list):
        raise ConfigError(f"Expected list at top-level in {path}")
    return document
