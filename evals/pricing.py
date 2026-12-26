"""Pricing configuration loader and cost calculations.

Cost figures are estimates based on the configured per-token prices. Token
counts come from provider usage metadata when available and are marked as
estimated otherwise. Never present an estimate as a measured value.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

PRICING_PATH = Path(__file__).parent / "pricing.yaml"


@dataclass(frozen=True)
class Pricing:
    model: str
    input_token_price_per_1k: float
    output_token_price_per_1k: float
    currency: str
    pricing_source: str
    last_verified_date: str
    note: str = ""


def load_pricing(path: Path | str | None = None) -> Pricing:
    target = Path(path) if path is not None else PRICING_PATH
    with open(target, encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        raise ValueError("pricing.yaml must contain a mapping")
    return Pricing(
        model=str(raw.get("model", "unknown")),
        input_token_price_per_1k=float(raw["input_token_price_per_1k"]),
        output_token_price_per_1k=float(raw["output_token_price_per_1k"]),
        currency=str(raw.get("currency", "USD")),
        pricing_source=str(raw.get("pricing_source", "")),
        last_verified_date=str(raw.get("last_verified_date", "")),
        note=str(raw.get("note", "")),
    )


def estimate_tokens(text: str) -> int:
    """Estimate token count from text length (about four characters per token)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def cost_for_tokens(
    prompt_tokens: int,
    completion_tokens: int,
    pricing: Pricing,
) -> float:
    """Calculate cost for token counts using the configured pricing."""
    input_cost = (max(0, prompt_tokens) / 1000.0) * pricing.input_token_price_per_1k
    output_cost = (max(0, completion_tokens) / 1000.0) * pricing.output_token_price_per_1k
    return round(input_cost + output_cost, 8)


def usage_cost(
    usage: dict[str, Any] | None,
    pricing: Pricing,
    *,
    estimated: bool = False,
) -> dict[str, Any]:
    """Return a cost breakdown for one usage payload.

    ``usage`` must contain ``prompt_tokens`` and ``completion_tokens``. When
    they are missing, the cost is not measured and is returned as None.
    """
    if not isinstance(usage, dict):
        return {
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
            "cost": None,
            "currency": pricing.currency,
            "estimated": estimated,
            "measured": False,
        }
    prompt = usage.get("prompt_tokens")
    completion = usage.get("completion_tokens")
    if not isinstance(prompt, int) or not isinstance(completion, int):
        return {
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
            "cost": None,
            "currency": pricing.currency,
            "estimated": estimated,
            "measured": False,
        }
    cost = cost_for_tokens(prompt, completion, pricing)
    measured = bool(usage.get("measured", not estimated)) and not estimated
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt + completion,
        "cost": cost,
        "currency": pricing.currency,
        "estimated": estimated or not measured,
        "measured": measured,
    }


def project_costs(
    cost_per_conversation: float | None, counts: tuple[int, ...] = (100, 1000)
) -> dict[str, float | None]:
    """Project cost for fixed conversation volumes."""
    if cost_per_conversation is None:
        return {str(count): None for count in counts}
    return {str(count): round(cost_per_conversation * count, 6) for count in counts}
