"""Dev tasks without a Makefile: python tasks.py <check|lint|fix|test|types|audit|migrate|dev>."""

import subprocess
import sys

PY = sys.executable
TASKS: dict[str, list[list[str]]] = {
    "lint": [[PY, "-m", "ruff", "check", "."], [PY, "-m", "ruff", "format", "--check", "."]],
    "fix": [[PY, "-m", "ruff", "format", "."], [PY, "-m", "ruff", "check", "--fix", "."]],
    "types": [[PY, "-m", "mypy"]],
    "test": [[PY, "-m", "pytest"]],
    "audit": [[PY, "-m", "pip_audit", "-r", "requirements.txt"]],
    "migrate": [[PY, "-m", "alembic", "upgrade", "head"], [PY, "-m", "memory_bank.questions.sync"]],
    "dev": [[PY, "-m", "uvicorn", "memory_bank.main:app", "--reload"]],
}
TASKS["check"] = TASKS["lint"] + TASKS["types"] + TASKS["test"]


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in TASKS:
        print(f"usage: python tasks.py <{'|'.join(sorted(TASKS))}>")
        return 2
    for cmd in TASKS[argv[0]]:
        code = subprocess.call(cmd)  # noqa: S603 - fixed argument lists, no shell
        if code:
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
