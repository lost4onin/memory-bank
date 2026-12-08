from pathlib import Path

TEMPLATES = Path(__file__).parent.parent / "memory_bank" / "templates"
# UTF-8 read back as Latin-1 leaves these behind: "Â·" for "·", "â€" for curly quotes and dashes.
MOJIBAKE = ("\u00c2", "\u00e2\u20ac")


def test_no_template_carries_double_encoded_characters() -> None:
    garbled = [
        path.name
        for path in TEMPLATES.rglob("*.html")
        if any(mark in path.read_text(encoding="utf-8") for mark in MOJIBAKE)
    ]
    assert garbled == []
