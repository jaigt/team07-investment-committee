"""Text hygiene shared by the guards: Unicode clean-up and personal-data redaction.

Everything here is plain code. It runs on every question before any model sees it, and its output is what gets logged.
"""
from __future__ import annotations

import re
import unicodedata

# zero-width, bidi-control and other invisible characters that hide text from a reader but not from a model
_INVISIBLE = {c: None for c in (*range(0x200B, 0x2010), *range(0x202A, 0x202F), *range(0x2060, 0x2065),
                                *range(0x2066, 0x206A), 0xFEFF, 0x00AD, 0x180E)}
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def normalise(text: str) -> str:
    """NFKC-fold (full-width and look-alike letters become plain ones), drop invisible and control characters,
    and collapse runs of blanks. The question is matched and sent on in this form."""
    text = unicodedata.normalize("NFKC", text).translate(_INVISIBLE)
    text = _CONTROL.sub("", text)
    return re.sub(r"[ \t\r\f\v]+", " ", text).strip()


_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_SSN = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")
_CARD = re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])")
_PHONE = re.compile(r"(?<![\d.])(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)")
_SECRET = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bPK[A-Z0-9]{18,}\b"
                     r"|\bghp_[A-Za-z0-9]{30,}\b|\bxox[bpas]-[A-Za-z0-9-]{10,}\b")


def _luhn(digits: str) -> bool:
    total, flip = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if flip:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        flip = not flip
    return total % 10 == 0


def redact_personal(text: str) -> tuple[str, list[str]]:
    """Replace emails, phone numbers, US SSNs, card numbers (Luhn-valid only) and key-shaped secrets
    with [kind] markers. Returns the new text and the kinds found, once each."""
    found: list[str] = []

    def sub(pattern, kind, check=None):
        nonlocal text

        def repl(m):
            if check and not check(m.group(0)):
                return m.group(0)
            if kind not in found:
                found.append(kind)
            return f"[{kind}]"
        text = pattern.sub(repl, text)

    sub(_SECRET, "secret")
    sub(_EMAIL, "email")
    sub(_SSN, "ssn")
    sub(_CARD, "card", lambda s: 13 <= len(re.sub(r"\D", "", s)) <= 19 and _luhn(re.sub(r"\D", "", s)))
    sub(_PHONE, "phone")
    return text, found
