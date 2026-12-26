"""Deterministic extraction of user-stated budget constraints.

The model is never trusted to set or clear the budget. Trusted backend code
derives the constraint directly from the user's message and persists it on the
conversation session.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

MAX_STATED_BUDGET_INR = 100_000

# Time, distance and quantity units are not currency budgets.
_NON_BUDGET_UNIT = re.compile(
    r"^\s*(?:min(?:ute)?s?|hrs?|hours?|km|kms|items?|dishes?|people|persons?|"
    r"portions?|stars?|%|percent)\b",
    re.IGNORECASE,
)

_CHANGE_PATTERN = re.compile(
    r"\b(?:change|raise|increase|lower|decrease|reduce|set|update|make)\s+"
    r"(?:my\s+|the\s+)?budget\s+(?:from\s+[^.\n]{1,24}\s+)?(?:to|at)\s*"
    r"(?:₹|rs\.?|inr)?\s*(-?\d[\d,]*(?:\.\d+)?|[a-z]+)\b",
    re.IGNORECASE,
)

_BUDGET_PATTERN = re.compile(
    r"\b(?:under|below|less\s+than|up\s*to|upto|within|at\s+most|"
    r"no\s+more\s+than|not\s+more\s+than|"
    r"budget(?:\s*(?:is|of|to|at|:|=))?|"
    r"budget\s+limit(?:\s*(?:is|of|to|at|:|=))?|"
    r"price\s+limit(?:\s*(?:is|of|to|at|:|=))?|"
    r"max(?:imum)?\s+(?:budget|limit|price|spend)(?:\s*(?:is|of|to|at|:|=))?|"
    r"spend\s*(?:up\s*to|at\s*most)?)\s*"
    r"(?:₹|rs\.?|inr)?\s*(-?\d[\d,]*(?:\.\d+)?|[a-z]+)\b",
    re.IGNORECASE,
)

_CURRENCY_MAX_PATTERN = re.compile(
    r"\bmax(?:imum)?\s*(?:₹|rs\.?|inr)\s*(-?\d[\d,]*(?:\.\d+)?)\b",
    re.IGNORECASE,
)

_AMOUNT_WITH_UNIT_PATTERN = re.compile(
    r"\b(\d[\d,]*(?:\.\d+)?)\s*(?:rupees|rs\.?|inr)\s*"
    r"(?:budget|limit|max(?:imum)?)\b",
    re.IGNORECASE,
)

_CURRENCY_PREFIX_PATTERN = re.compile(
    r"(?<!\w)(?:₹|rs\.?|inr)\s*(-?\d[\d,]*(?:\.\d+)?)\b",
    re.IGNORECASE,
)

_AMOUNT_RUPEES_PATTERN = re.compile(
    r"\b(\d[\d,]*(?:\.\d+)?)\s*(?:rupees|rs\.?|inr)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class BudgetStatement:
    """Result of inspecting one user message for a budget statement."""

    kind: Literal["none", "set", "invalid"]
    amount_inr: int | None = None


def _parse_amount(raw: str) -> int | None:
    cleaned = raw.strip().lower()
    if not cleaned:
        return None
    if "." in cleaned:
        return None
    digits = cleaned.replace(",", "")
    if not digits.isdigit() or digits.startswith("-") or cleaned.startswith("-"):
        return None
    value = int(digits)
    if value < 1 or value > MAX_STATED_BUDGET_INR:
        return None
    return value


def extract_budget_statement(message: str) -> BudgetStatement:
    """Extract an explicit budget statement from a user message.

    Missing budget context returns ``none``. An explicit but malformed or
    out-of-range statement returns ``invalid`` so callers keep the previous
    constraint instead of weakening or clearing it.
    """
    text = message or ""

    change_match = _CHANGE_PATTERN.search(text)
    if change_match is not None:
        amount = _parse_amount(change_match.group(1))
        if amount is None:
            return BudgetStatement("invalid")
        return BudgetStatement("set", amount)

    candidates: list[tuple[int, str]] = []
    for pattern in (
        _BUDGET_PATTERN,
        _CURRENCY_MAX_PATTERN,
        _AMOUNT_WITH_UNIT_PATTERN,
        _CURRENCY_PREFIX_PATTERN,
        _AMOUNT_RUPEES_PATTERN,
    ):
        for match in pattern.finditer(text):
            # Reject clock/distance/quantity phrases such as "under 30 minutes".
            if pattern is _BUDGET_PATTERN and _NON_BUDGET_UNIT.match(text[match.end() :]):
                continue
            candidates.append((match.start(), match.group(1)))

    if not candidates:
        return BudgetStatement("none")

    candidates.sort(key=lambda item: item[0])
    amount = _parse_amount(candidates[-1][1])
    if amount is None:
        return BudgetStatement("invalid")
    return BudgetStatement("set", amount)
