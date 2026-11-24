"""Focused source and dependency checks for the current scaffolds."""

import ast
import re
import tomllib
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


def test_backend_application_has_no_test_only_imports() -> None:
    app_dir = ROOT / "backend/day_backend"
    sources = sorted(app_dir.rglob("*.py"))
    assert sources
    for source in sources:
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                modules = [node.module]
            else:
                continue
            for module in modules:
                assert module.removeprefix("backend.").split(".")[0] not in TEST_IMPORTS, (
                    source, node.lineno, module
                )
