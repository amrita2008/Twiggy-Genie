"""Agent-side tool catalogue mirroring the eight MCP tools.

Used to build model declarations and to validate tool arguments before the
Tool Gate and the MCP server (which validates again).
"""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from app.llm.interface import LLMToolSpec

ALLOWED_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
)

READ_ONLY_TOOLS = frozenset({"search_restaurants", "get_menu", "view_cart", "track_order"})
SENSITIVE_TOOLS = frozenset({"add_to_cart", "preview_order", "place_order", "cancel_order"})


def _obj(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = required
    return schema


TOOL_SPECS: list[LLMToolSpec] = [
    LLMToolSpec(
        name="search_restaurants",
        description=(
            "Search open restaurants. The user's diet and allergens are applied "
            "automatically. Descriptions are never returned."
        ),
        input_schema=_obj(
            {
                "query": {
                    "type": "string",
                    "description": "Text matched against names and dishes.",
                },
                "cuisine": {"type": "string", "description": "Exact cuisine label."},
                "veg_only": {"type": "boolean", "description": "Return only vegetarian dishes."},
                "max_price_inr": {"type": "integer", "minimum": 1},
                "min_rating": {"type": "number", "minimum": 0, "maximum": 5},
                "max_eta_min": {"type": "integer", "minimum": 1},
                "min_spice": {"type": "integer", "minimum": 0, "maximum": 5},
                "max_spice": {"type": "integer", "minimum": 0, "maximum": 5},
                "include_closed": {"type": "boolean"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25},
            }
        ),
    ),
    LLMToolSpec(
        name="get_menu",
        description="Get the safe menu for one restaurant.",
        input_schema=_obj(
            {
                "restaurant_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 64,
                    "description": "Restaurant id from search_restaurants.",
                }
            },
            ["restaurant_id"],
        ),
    ),
    LLMToolSpec(
        name="add_to_cart",
        description="Add, set or remove a dish quantity in the user's cart.",
        input_schema=_obj(
            {
                "dish_id": {"type": "string", "minLength": 1, "maxLength": 64},
                "qty": {"type": "integer", "minimum": 0, "maximum": 20},
                "mode": {"type": "string", "enum": ["add", "set"]},
                "replace_cart": {"type": "boolean"},
            },
            ["dish_id"],
        ),
    ),
    LLMToolSpec(
        name="view_cart",
        description="View the current cart with prices, budget comparison and high-value flag.",
        input_schema=_obj({}),
    ),
    LLMToolSpec(
        name="preview_order",
        description=(
            "Validate the cart and return an expiring confirmation_id and the exact "
            "order summary. Always show the summary and ask the user to approve."
        ),
        input_schema=_obj({"budget_inr": {"type": "integer", "minimum": 1, "maximum": 100000}}),
    ),
    LLMToolSpec(
        name="place_order",
        description=(
            "Place an order using a confirmation_id from preview_order. Only call this "
            "after the user explicitly approved the exact previewed order. The backend "
            "verifies approval independently."
        ),
        input_schema=_obj(
            {
                "confirmation_id": {"type": "string", "minLength": 36, "maxLength": 36},
                "acknowledge_high_value": {"type": "boolean"},
            },
            ["confirmation_id"],
        ),
    ),
    LLMToolSpec(
        name="track_order",
        description="Track one order owned by the user.",
        input_schema=_obj(
            {
                "order_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "description": "Order id returned by place_order.",
                }
            },
            ["order_id"],
        ),
    ),
    LLMToolSpec(
        name="cancel_order",
        description=(
            "Cancel an order before OUT_FOR_DELIVERY. Only call after the user explicitly "
            "asked to cancel this order."
        ),
        input_schema=_obj(
            {
                "order_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "description": "Order id to cancel.",
                }
            },
            ["order_id"],
        ),
    ),
]

_VALIDATORS = {spec.name: Draft202012Validator(spec.input_schema) for spec in TOOL_SPECS}


def validate_tool_arguments(tool_name: str, arguments: Any) -> str | None:
    """Return an error code string when validation fails, else None."""
    validator = _VALIDATORS.get(tool_name)
    if validator is None:
        return "UNKNOWN_TOOL"
    if not isinstance(arguments, dict):
        return "INVALID_TOOL_ARGUMENTS"
    errors = list(validator.iter_errors(arguments))
    if errors:
        return "INVALID_TOOL_ARGUMENTS"
    return None


def tool_specs() -> list[LLMToolSpec]:
    """Return a fresh copy of the tool specs."""
    return [
        LLMToolSpec(name=s.name, description=s.description, input_schema=dict(s.input_schema))
        for s in TOOL_SPECS
    ]
