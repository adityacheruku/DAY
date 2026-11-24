"""Focused source and dependency checks for the current scaffolds."""

import ast
import re
import tomllib
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Distribution and import names differ for PyYAML.
TEST_IMPORTS = {
    "pytest", "httpx2", "psycopg", "yaml", "tests", "integration_tests", "foundation_tests"
}
TEST_DISTRIBUTIONS = {"pytest", "httpx2", "psycopg", "pyyaml"}


def _distribution(requirement: str) -> str:
    return re.split(r"[^a-zA-Z0-9_.-]", requirement, maxsplit=1)[0].lower()


def test_android_settings_include_one_app_module() -> None:
    settings = (ROOT / "android/settings.gradle.kts").read_text(encoding="utf-8")
    includes = re.findall(r"(?m)^\s*include\s*\(([^)]*)\)", settings)
    assert len(includes) == 1
    assert includes[0].strip() == '":app"'
    assert (ROOT / "android/app/build.gradle.kts").is_file()


def test_backend_dependency_groups_remain_separate() -> None:
    configuration = tomllib.loads(
        (ROOT / "backend/pyproject.toml").read_text(encoding="utf-8")
    )
    runtime = {_distribution(item) for item in configuration["project"]["dependencies"]}
    groups = configuration["dependency-groups"]

    assert not runtime.intersection(TEST_DISTRIBUTIONS)
    assert {_distribution(item) for item in groups["dev"]} == {"pytest", "httpx2"}
    assert {_distribution(item) for item in groups["postgres"]} == {"psycopg"}
    assert {_distribution(item) for item in groups["quality"]} == {"pyyaml"}
    assert configuration["tool"]["uv"].get("default-groups", ["dev"]) == ["dev"]
    assert configuration["tool"]["pytest"]["ini_options"]["testpaths"] == ["tests"]


def _test_imports(tree: ast.Module) -> Iterator[tuple[int, str]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module == "backend":
                modules = [f"backend.{alias.name}" for alias in node.names]
            else:
                modules = [node.module]
        else:
            continue
        for module in modules:
            if module.removeprefix("backend.").split(".")[0] in TEST_IMPORTS:
                yield node.lineno, module


def test_backend_namespace_imports_cannot_bypass_the_boundary() -> None:
    synthetic = ast.parse(
        "from backend import foundation_tests as quality, tests, integration_tests\n"
        "from backend.day_backend import main\n"
    )
    assert list(_test_imports(synthetic)) == [
        (1, "backend.foundation_tests"),
        (1, "backend.tests"),
        (1, "backend.integration_tests"),
    ]


def test_backend_application_has_no_test_only_imports() -> None:
    app_dir = ROOT / "backend/day_backend"
    sources = sorted(app_dir.rglob("*.py"))
    assert sources
    for source in sources:
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        imports = list(_test_imports(tree))
        assert not imports, (source, imports)
