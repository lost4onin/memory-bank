import ast
import importlib
import sys
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

from fastapi import FastAPI

ROOT = Path(__file__).resolve().parent.parent


def _pinned() -> list[str]:
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def _imported_packages() -> set[str]:
    found: set[str] = set()
    for path in (ROOT / "memory_bank").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                found |= {alias.name.partition(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module.partition(".")[0])
    return found - sys.stdlib_module_names - {"memory_bank"}


def test_the_vercel_entrypoint_is_a_fastapi_app() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    module, _, name = config["tool"]["vercel"]["entrypoint"].partition(":")
    assert isinstance(getattr(importlib.import_module(module), name), FastAPI)


def test_the_runtime_is_pinned_to_the_python_the_tests_use() -> None:
    assert (ROOT / ".python-version").read_text(encoding="utf-8").strip() == "3.12"


def test_pyproject_and_requirements_pin_the_same_packages() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert config["project"]["dependencies"] == _pinned()


def test_every_package_the_app_imports_is_pinned() -> None:
    names = {line.partition("==")[0].partition("[")[0] for line in _pinned()}
    distributions = packages_distributions()
    # Starlette is FastAPI's own base and moves with its pin.
    for package in _imported_packages() - {"starlette"}:
        assert names & {name.lower() for name in distributions[package]}, package


def test_the_form_parser_fastapi_loads_by_itself_is_pinned() -> None:
    assert any(line.startswith("python-multipart==") for line in _pinned())
