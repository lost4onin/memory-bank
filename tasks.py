"""Dev tasks without a Makefile: python tasks.py <task>, one of the TASKS keys below."""

import subprocess
import sys

PY = sys.executable
TASKS: dict[str, list[list[str]]] = {
    "lint": [[PY, "-m", "ruff", "check", "."], [PY, "-m", "ruff", "format", "--check", "."]],
    "fix": [[PY, "-m", "ruff", "format", "."], [PY, "-m", "ruff", "check", "--fix", "."]],
    "types": [[PY, "-m", "mypy"]],
    "test": [[PY, "-m", "pytest"]],
    "jstest": [
        [
            "node",
            "--test",
            "tests/js/compress.test.mjs",
            "tests/js/photo.test.mjs",
            "tests/js/draft.test.mjs",
            "tests/js/send.test.mjs",
            "tests/js/outbox.test.mjs",
            "tests/js/push.test.mjs",
            "tests/js/sw.test.mjs",
            "tests/js/reveal.test.mjs",
            "tests/js/mascot.test.mjs",
            "tests/js/busy.test.mjs",
        ]
    ],
    "audit": [[PY, "-m", "pip_audit", "-r", "requirements.txt"]],
    "vapid": [[PY, "-m", "memory_bank.push.keys"]],
    "migrate": [[PY, "-m", "alembic", "upgrade", "head"], [PY, "-m", "memory_bank.questions.sync"]],
    "dev": [[PY, "-m", "uvicorn", "memory_bank.main:app", "--reload"]],
}
TASKS["check"] = TASKS["lint"] + TASKS["types"] + TASKS["test"] + TASKS["jstest"]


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
