import importlib
import tomllib
from pathlib import Path

from fastapi import FastAPI

ROOT = Path(__file__).resolve().parent.parent


def test_the_vercel_entrypoint_is_a_fastapi_app() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    module, _, name = config["tool"]["vercel"]["entrypoint"].partition(":")
    assert isinstance(getattr(importlib.import_module(module), name), FastAPI)


def test_the_runtime_is_pinned_to_the_python_the_tests_use() -> None:
    assert (ROOT / ".python-version").read_text(encoding="utf-8").strip() == "3.12"


def test_pyproject_and_requirements_pin_the_same_packages() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    pinned = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
    assert config["project"]["dependencies"] == pinned
