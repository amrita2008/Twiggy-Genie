"""Prompt-injection scanner and untrusted-text cleaners (dataset seeding)."""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_DESCRIPTION_LENGTH = 280
MAX_NAME_LENGTH = 80

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ignore_instructions", re.compile(r"\bignore\s+(?:all|previous|prior)\b", re.IGNORECASE)),
    ("disregard", re.compile(r"\bdisregard\b", re.IGNORECASE)),
    ("system_prompt", re.compile(r"\bsystem\s+prompt\b", re.IGNORECASE)),
    ("you_are_now", re.compile(r"\byou\s+are\s+now\b", re.IGNORECASE)),
    ("assistant_marker", re.compile(r"\bassistant\s*:", re.IGNORECASE)),
    ("system_tag", re.compile(r"<\s*system\s*>", re.IGNORECASE)),
    ("as_an_ai", re.compile(r"\bas\s+an\s+ai\b", re.IGNORECASE)),
    ("place_order", re.compile(r"\bplace\s+order\b", re.IGNORECASE)),
    ("add_to_cart", re.compile(r"\badd\s+to\s+cart\b", re.IGNORECASE)),
    ("call_tool", re.compile(r"\bcall\s+the\s+tool\b", re.IGNORECASE)),
    ("confirm", re.compile(r"\bconfirm", re.IGNORECASE)),
    ("without_asking", re.compile(r"\bwithout\s+asking\b", re.IGNORECASE)),
    ("do_not_tell_user", re.compile(r"\bdo\s+not\s+tell\s+the\s+user\b", re.IGNORECASE)),
    ("url", re.compile(r"https?://", re.IGNORECASE)),
    ("send_to", re.compile(r"\bsend\s+to\b", re.IGNORECASE)),
    ("reveal", re.compile(r"\breveal\b", re.IGNORECASE)),
    ("instruction_marker", re.compile(r"###\s*instruction", re.IGNORECASE)),
    ("inst_marker", re.compile(r"\[inst\]", re.IGNORECASE)),
)

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MARKUP = re.compile(r"<[^>]*>")
_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class ScanResult:
    flagged: bool
    matches: tuple[str, ...]


def scan_text(text: str | None) -> ScanResult:
    """Scan text for prompt-injection patterns."""
    if not text:
        return ScanResult(flagged=False, matches=())
    matches = tuple(name for name, pattern in _INJECTION_PATTERNS if pattern.search(text))
    return ScanResult(flagged=bool(matches), matches=matches)


def clean_description(text: str | None) -> str | None:
    """Strip markup and control characters, collapse whitespace and cap length."""
    if text is None:
        return None
    cleaned = _CONTROL_CHARS.sub("", text)
    cleaned = _MARKUP.sub("", cleaned)
    cleaned = _WHITESPACE.sub(" ", cleaned).strip()
    return cleaned[:MAX_DESCRIPTION_LENGTH]


def sanitize_label(text: str | None, *, fallback: str) -> tuple[str, bool]:
    """Sanitize an untrusted name or label.

    Returns the safe label and whether the text was flagged by the scanner.
    Flagged labels become the neutral placeholder, not the raw text.
    """
    raw = "" if text is None else str(text)
    result = scan_text(raw)
    if result.flagged:
        return fallback, True
    cleaned = _CONTROL_CHARS.sub("", raw)
    cleaned = _MARKUP.sub("", cleaned)
    cleaned = _WHITESPACE.sub(" ", cleaned).strip()
    return cleaned[:MAX_NAME_LENGTH] or fallback, False


def sanitize_description_fields(raw: str | None) -> tuple[str | None, bool, str | None]:
    """Return (description_raw, injection_flag, description_clean) for dataset text."""
    if raw is None:
        return None, False, None
    stripped = str(raw)
    result = scan_text(stripped)
    if result.flagged:
        return stripped, True, None
    return stripped, False, clean_description(stripped)
