"""Exact-value masking of secrets stored in the session vault."""

import re
import unicodedata

LABELS = {
    "aadhaar": "AADHAAR",
    "pan": "PAN",
    "bank_account": "BANK ACCOUNT",
}
PAN = r"[A-Z]{5}[0-9]{4}[A-Z]"


def hidden(kind: str) -> str:
    return f"[{LABELS[kind]} HIDDEN – ask the owner to type it in the secure box]"


def compact_find(text: str, pattern: str, *, letters: bool = False, start: int = 0):
    """Find pattern in text with separators removed; yield (start, end) spans of the original text."""
    keep = [
        (i, str(unicodedata.decimal(c)) if c.isdecimal() else c.upper())
        for i, c in enumerate(text)
        if i >= start and (c.isdecimal() or (letters and c.isascii() and c.isalpha()))
    ]
    joined = "".join(c for _, c in keep)
    for match in re.finditer(pattern, joined):
        yield keep[match.start()][0], keep[match.end() - 1][0] + 1
