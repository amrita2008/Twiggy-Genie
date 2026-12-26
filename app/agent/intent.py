"""Deterministic detectors for explicit user approval and cancellation intent.

These detectors are conservative. An ambiguous message never counts as
approval or cancellation intent. They are only one input to the backend
approval state machine: the Tool Gate and the MCP confirmation protocol
remain the final authority.
"""

from __future__ import annotations

import re
import uuid
from typing import Literal

ApprovalKind = Literal["order", "high_value", "cancel"]

_NORMALISE_RE = re.compile(r"[^a-z0-9\s₹-]", re.IGNORECASE)

_UNCERTAIN_WORDS = frozenset(
    {
        "maybe",
        "perhaps",
        "probably",
        "guess",
        "unsure",
        "doubt",
        "wait",
        "hold",
        "but",
        "however",
        "change",
        "add",
        "remove",
        "instead",
        "actually",
        "not",
        "dont",
        "don't",
        "no",
        "nahi",
        "nahin",
        "cancel",
        "question",
    }
)

_APPROVAL_PHRASES = [
    r"yes",
    r"yeah",
    r"yep",
    r"yup",
    r"ok",
    r"okay",
    r"sure",
    r"haan",
    r"han",
    r"ha",
    r"theek hai",
    r"thik hai",
    r"confirm( it| this| the order| my order| this order)?",
    r"confirmed",
    r"place (it| the order| my order| this order)( please)?",
    r"order (it| the order| my order| this order)( please)?",
    r"go ahead( and (place|confirm|order) (it|the order))?( please)?",
    r"proceed( with (the|my) order)?( please)?",
    r"yes please( place| confirm| order)?( it| the order| my order| this order)?",
    r"yes[, ]+(please )?(place|confirm|order) (it|the order|my order|this order)( please)?",
    r"yes[, ]+(please )?(go ahead|proceed)( please)?",
    r"please (place|confirm) (it|the order|my order|this order)",
    r"(haan|ha|han)[, ]+(please )?(order|place) kar do",
    r"(order|place) kar do",
    r"(haan|ha|han)[, ]+(theek hai|thik hai)",
    r"i (approve|confirm|agree)( this order| the order| to (place|order) (it|the order))?",
    r"i (approve|confirm) (this|the) (order|purchase)",
    r"yes[, ]+i (approve|confirm|agree)( this order| the order)?",
    r"place (the |this |my )?group order( please)?",
    r"confirm (the |this |my )?group order( please)?",
    r"order (the |this |my )?group order( please)?",
    r"yes[, ]+(please )?(place|confirm|order) (the |this |my )?group order( please)?",
    r"i (approve|confirm|agree)( to)? (place )?(the |this |my )?group order",
    r"(group order|the group order) (place|confirm|order) kar do",
]

_APPROVAL_PATTERNS = [re.compile(rf"^{pattern}$", re.IGNORECASE) for pattern in _APPROVAL_PHRASES]

_HIGH_VALUE_PHRASES = [
    r"yes[, ]+i (understand|acknowledge|accept) the "
    r"(high value( total)?|total|amount)( of ₹?\d+)? and (confirm|approve|agree)"
    r"( it| the order| this order)?",
    r"i (understand|acknowledge|accept) the (high value( total)?|total|amount)"
    r"( of ₹?\d+)? and (confirm|approve|agree)( it| the order| this order)?",
    r"yes[, ]+i (confirm|approve|agree)( the| this)? (high value|total|amount)( order| total)?",
    r"yes[, ]+i (understand|acknowledge|accept)[, ]+(please )?"
    r"(place|confirm|order) (it|the order)",
    r"yes[, ]+(please )?(go ahead|proceed|place|confirm|order)( it| the order)?[, ]+"
    r"(i (understand|acknowledge|accept)|the total is fine|total is okay)",
    r"i acknowledge the (high value( total)?|total|amount|₹?\d+)( of ₹?\d+)?"
    r"( and)?( confirm| approve| agree)?( the order| this order| the group order| it)?",
    r"yes[, ]+i (understand|acknowledge|accept) the (high value( total)?|total|amount)"
    r"( of ₹?\d+)? and (confirm|approve|agree)( the group order| this group order)?",
]
_HIGH_VALUE_PATTERNS = [
    re.compile(rf"^{pattern}$", re.IGNORECASE) for pattern in _HIGH_VALUE_PHRASES
]

_CANCEL_PHRASES = [
    r"(please )?cancel (my |the |this )?order( [0-9a-f\-]{36})?( please)?",
    r"(i want to|i need to|i would like to|i d like to) cancel (my |the |this )?order"
    r"( [0-9a-f\-]{36})?( please)?",
    r"(please )?cancel (it|this order|my order|order [0-9a-f\-]{36})( please)?",
    r"(can you|could you|will you) cancel (my |the |this )?order"
    r"( [0-9a-f\-]{36})?( please)?",
    r"cancel (my |the )?order (id )?[0-9a-f\-]{36}( please)?",
    r"cancel (kar do|karo|kar de|kar dijiye)( (my |the )?order)?"
    r"( [0-9a-f\-]{36})?( please)?",
    r"(mera |meri )?order cancel (kar do|karo|kar de)( please)?( [0-9a-f\-]{36})?",
]
_CANCEL_PATTERNS = [re.compile(rf"^{pattern}$", re.IGNORECASE) for pattern in _CANCEL_PHRASES]

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
)


def _normalise(message: str) -> str:
    text = message.strip().lower()
    text = text.replace("\u2019", "'")
    text = _NORMALISE_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def _has_uncertainty(normalised: str) -> bool:
    tokens = set(normalised.split())
    return bool(tokens & _UNCERTAIN_WORDS)


def detect_order_approval(message: str) -> bool:
    """True only for an explicit, unambiguous approval of the pending order."""
    if not isinstance(message, str) or not message.strip():
        return False
    if "?" in message:
        return False
    normalised = _normalise(message)
    if not normalised or _has_uncertainty(normalised):
        return False
    return any(pattern.fullmatch(normalised) for pattern in _APPROVAL_PATTERNS)


def detect_high_value_ack(message: str) -> bool:
    """True only for an explicit acknowledgement of a high-value total."""
    if not isinstance(message, str) or not message.strip():
        return False
    normalised = _normalise(message)
    if not normalised:
        return False
    if "?" in message:
        return False
    return any(pattern.fullmatch(normalised) for pattern in _HIGH_VALUE_PATTERNS)


def detect_cancel_intent(message: str, order_id: str | None = None) -> bool:
    """True only when the user explicitly asked to cancel a specific order."""
    if not isinstance(message, str) or not message.strip():
        return False
    normalised = _normalise(message)
    if not normalised:
        return False
    if not any(pattern.fullmatch(normalised) for pattern in _CANCEL_PATTERNS):
        return False
    mentioned = [item.lower() for item in _UUID_RE.findall(normalised)]
    if order_id is not None:
        try:
            target = str(uuid.UUID(str(order_id))).lower()
        except (ValueError, AttributeError):
            return False
        if mentioned and target not in mentioned:
            return False
        generic = any(
            word in normalised
            for word in (
                "my order",
                "the order",
                "this order",
                "order cancel",
                "cancel it",
                "mera order",
                "meri order",
            )
        )
        return not (not mentioned and not generic)
    return True
