"""Small text helpers shared by the scrapers and the catalogue."""

import re
import unicodedata
from html import unescape

_PHONE = re.compile(r"(?<!\d)(?:(?:\+|00)?351[\s.\-]?)?(?:9[1236]\d|2\d{2})[\s.\-]?\d{3}[\s.\-]?\d{3}(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def redact(text: str) -> str:
    """Remove phone numbers and email addresses."""
    return _EMAIL.sub("[email removed]", _PHONE.sub("[phone removed]", text))


def clean_description(html: str) -> str:
    """An ad's description as plain text, without contact details."""
    text = re.sub(r"<br\s*/?>\s*|</p>\s*", "\n", html)
    text = unescape(re.sub(r"<[^>]+>", "", text))
    return redact(re.sub(r"\n{3,}", "\n\n", text).strip())


def fold(text: str) -> str:
    """Lower-case, no accents: 'São João' -> 'sao joao'."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def key(text: str) -> str:
    """Comparison key that ignores case, accents and punctuation: 'MT-07' and 'mt 07' -> 'mt07'."""
    return re.sub(r"[^a-z0-9]", "", fold(text))


def to_int(text: str | int | float | None) -> int | None:
    """'10.450 €' -> 10450, '20.000 km' -> 20000, anything without digits -> None."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return round(text)
    digits = re.sub(r"\D", "", text)
    return int(digits) if digits else None
