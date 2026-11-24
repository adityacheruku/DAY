"""Local structural checks for the frozen Phase 1 design."""

import hashlib
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

CONTRACT = Path(__file__).resolve().parents[2] / "docs/api/openapi.yaml"
FROZEN_SHA256 = "f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b"
METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
PLACEHOLDER = re.compile(r"\{([^{}]+)\}")


class UniqueKeyLoader(yaml.SafeLoader):
    def construct_mapping(
        self, node: yaml.MappingNode, deep: bool = False
    ) -> dict[str, Any]:
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                raise ValueError("mapping keys must be strings")
            if key in mapping:
                raise ValueError(f"duplicate mapping key: {key}")
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


def _mapping(value: object, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a mapping")
    return value


def _resolve(document: dict[str, Any], reference: object) -> object:
    if not isinstance(reference, str) or not reference.startswith("#/"):
        raise ValueError("reference must be a local JSON pointer")
    current: Any = document
    for token in reference[2:].split("/"):
        if re.search(r"~(?![01])", token):
            raise ValueError(f"invalid JSON pointer: {reference}")
        key = token.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict) and key in current:
            current = current[key]
        elif (
            isinstance(current, list)
            and re.fullmatch(r"0|[1-9][0-9]*", key)
            and len(key) <= len(str(len(current)))
            and int(key) < len(current)
        ):
            current = current[int(key)]
        else:
            raise ValueError(f"unresolved local reference: {reference}")
    return current


def _validate_references(document: dict[str, Any]) -> None:
    pending = [document]
    seen: set[int] = set()
    while pending:
        node = pending.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, dict):
            if "$ref" in node:
                _resolve(document, node["$ref"])
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)


def _path_parameters(
    document: dict[str, Any], parameters: object
) -> set[str]:
    if not isinstance(parameters, list):
        raise ValueError("parameters must be a list")
    result: set[str] = set()
    for item in parameters:
        parameter = _mapping(item, "parameter")
        if "$ref" in parameter:
            parameter = _mapping(_resolve(document, parameter["$ref"]), "parameter")
        if parameter.get("in") != "path":
            continue
        name = parameter.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError("path parameter requires a name")
        if name in result:
            raise ValueError(f"duplicate path parameter: {name}")
        if parameter.get("required") is not True:
            raise ValueError(f"path parameter must be required: {name}")
        result.add(name)
    return result


def _validate_design(source: str) -> None:
    document = _mapping(yaml.load(source, Loader=UniqueKeyLoader), "document")
    if document.get("openapi") != "3.1.0":
        raise ValueError("expected an OpenAPI 3.1.0 document")
    info = _mapping(document.get("info"), "info")
    if any(not isinstance(info.get(key), str) or not info[key] for key in ("title", "version")):
        raise ValueError("info requires a title and version")
    paths = _mapping(document.get("paths"), "paths")
    if not paths:
        raise ValueError("paths must contain at least one path")
    if "components" in document:
        _mapping(document["components"], "components")
    _validate_references(document)

    operation_ids = set()
    for path, entry in paths.items():
        if not path.startswith("/") or re.search(r"[{}]", PLACEHOLDER.sub("", path)):
            raise ValueError(f"invalid path template: {path}")
        item = _mapping(entry, "path item")
        expected = set(PLACEHOLDER.findall(path))
        shared = _path_parameters(document, item.get("parameters", []))
        for method in METHODS.intersection(item):
            operation = _mapping(item[method], "operation")
            operation_id = operation.get("operationId")
            if not isinstance(operation_id, str) or not operation_id:
                raise ValueError("operation requires an operationId")
            if operation_id in operation_ids:
                raise ValueError(f"duplicate operationId: {operation_id}")
            operation_ids.add(operation_id)
            if not _mapping(operation.get("responses"), "responses"):
                raise ValueError("responses must contain at least one response")
            effective = shared | _path_parameters(document, operation.get("parameters", []))
            if effective != expected:
                raise ValueError(f"path parameters must match {path}")
    if not operation_ids:
        raise ValueError("paths must contain at least one operation")


VALID_DESIGN = """\
openapi: 3.1.0
info:
  title: Fixture
  version: "1"
paths:
  /fixture/{key}:
    parameters:
      - $ref: '#/components/parameters/key'
    get:
      operationId: readFixture
      responses:
        '200':
          description: Found
components:
  parameters:
    key:
      name: key
      in: path
      required: true
"""


def test_frozen_contract_bytes_and_structure() -> None:
    source = CONTRACT.read_bytes()
    assert hashlib.sha256(source).hexdigest() == FROZEN_SHA256
    _validate_design(source.decode("utf-8"))


def test_local_reference_to_inherited_path_parameter_is_valid() -> None:
    _validate_design(VALID_DESIGN)


def test_malformed_yaml_is_rejected() -> None:
    with pytest.raises(yaml.YAMLError):
        _validate_design("openapi: [3.1.0")


def test_yaml_cannot_construct_python_objects() -> None:
    with pytest.raises(yaml.YAMLError):
        _validate_design("!!python/object:builtins.object {}")


@pytest.mark.parametrize(
    ("source", "message"),
    [
        pytest.param("[]", "document must be a mapping", id="non-mapping-document"),
        pytest.param(
            VALID_DESIGN[: VALID_DESIGN.index("    get:")]
            + "    get: []\n"
            + VALID_DESIGN[VALID_DESIGN.index("components:") :],
            "operation must be a mapping",
            id="non-mapping-operation",
        ),
        pytest.param(
            VALID_DESIGN.replace("  title: Fixture", "  title: Fixture\n  title: Duplicate"),
            "duplicate mapping key: title",
            id="duplicate-yaml-key",
        ),
        pytest.param(
            VALID_DESIGN.replace(
                "components:",
                "  /other:\n    get:\n      operationId: readFixture\n"
                "      responses:\n        '200':\n          description: Found\ncomponents:",
            ),
            "duplicate operationId: readFixture",
            id="duplicate-operation-id",
        ),
        pytest.param(
            VALID_DESIGN.replace("name: key", "name: wrong"),
            "path parameters must match",
            id="mismatched-path-parameter",
        ),
        pytest.param(
            VALID_DESIGN.replace("required: true", "required: false"),
            "path parameter must be required",
            id="optional-path-parameter",
        ),
        pytest.param(
            VALID_DESIGN.replace("    parameters:\n      - $ref: '#/components/parameters/key'\n", ""),
            "path parameters must match",
            id="missing-path-parameter",
        ),
        pytest.param(
            VALID_DESIGN.replace("#/components/parameters/key", "#/components/parameters/missing"),
            "unresolved local reference",
            id="unresolved-local-reference",
        ),
        pytest.param(
            VALID_DESIGN.replace(
                "#/components/parameters/key",
                "https://example.invalid/fixture.yaml#/parameters/key",
            ),
            "reference must be a local JSON pointer",
            id="external-reference",
        ),
    ],
)
def test_invalid_design_shapes_are_rejected(source: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _validate_design(source)
