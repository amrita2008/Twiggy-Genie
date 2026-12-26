"""Agent-side tool catalogue.

The MCP server exposes exactly eight commerce tools. Genie also has ten
collaborative group-order actions that call the authenticated group-order REST
endpoints; they are not registered as MCP tools.

Used to build model declarations and to validate tool arguments before the
Tool Gate and the tool clients (which validate again).
"""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator

from app.llm.interface import LLMToolSpec

MCP_TOOL_NAMES = frozenset(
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
GROUP_TOOL_NAMES = frozenset(
    {
        "create_group_order",
        "join_group_order",
        "view_group_order",
        "add_group_order_item",
        "update_group_order_item",
        "remove_group_order_item",
        "close_group_order",
        "preview_group_order",
        "place_group_order",
        "track_group_order",
    }
)
ALLOWED_TOOLS = MCP_TOOL_NAMES | GROUP_TOOL_NAMES

READ_ONLY_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "view_cart",
        "track_order",
        "view_group_order",
        "track_group_order",
    }
)
SENSITIVE_TOOLS = frozenset(
    {
        "add_to_cart",
        "preview_order",
        "place_order",
        "cancel_order",
        "create_group_order",
        "join_group_order",
        "add_group_order_item",
        "update_group_order_item",
        "remove_group_order_item",
        "close_group_order",
        "preview_group_order",
        "place_group_order",
    }
)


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
    LLMToolSpec(
        name="create_group_order",
        description=(
            "Create a collaborative group order as host. Search and pick a restaurant "
            "first. Returns the real invitation link and token. Never claim an invite "
            "was created unless this tool succeeds."
        ),
        input_schema=_obj(
            {
                "restaurant_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 64,
                    "description": "Restaurant id from search_restaurants.",
                },
                "city": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 80,
                    "description": "City selected for the group order.",
                },
            }
        ),
    ),
    LLMToolSpec(
        name="join_group_order",
        description=(
            "Join a group order with its invitation token. Only call with a token from a "
            "real invitation link."
        ),
        input_schema=_obj(
            {
                "invite_token": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 128,
                    "description": "Invitation token from the group link.",
                }
            },
            ["invite_token"],
        ),
    ),
    LLMToolSpec(
        name="view_group_order",
        description=(
            "View a group order with participants, attributed shared cart, combined total, "
            "invitation details for the host and placed order id. Read-only."
        ),
        input_schema=_obj(
            {
                "group_order_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "description": "Group order id.",
                }
            },
            ["group_order_id"],
        ),
    ),
    LLMToolSpec(
        name="add_group_order_item",
        description=(
            "Add a dish quantity to the shared group cart for the current participant. "
            "Never claim an item was added unless this tool succeeds."
        ),
        input_schema=_obj(
            {
                "group_order_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "description": "Group order id.",
                },
                "dish_id": {"type": "string", "minLength": 1, "maxLength": 64},
                "qty": {"type": "integer", "minimum": 1, "maximum": 20},
            },
            ["group_order_id", "dish_id"],
        ),
    ),
    LLMToolSpec(
        name="update_group_order_item",
        description=(
            "Update the quantity of the current participant's own group cart item. "
            "Never modify another participant's contribution."
        ),
        input_schema=_obj(
            {
                "group_order_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "description": "Group order id.",
                },
                "item_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "description": "Own group cart item id.",
                },
                "qty": {"type": "integer", "minimum": 1, "maximum": 20},
            },
            ["group_order_id", "item_id", "qty"],
        ),
    ),
    LLMToolSpec(
        name="remove_group_order_item",
        description=(
            "Remove a group cart item. Owners remove their own items; the host can remove "
            "any participant's item."
        ),
        input_schema=_obj(
            {
                "group_order_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "description": "Group order id.",
                },
                "item_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "description": "Group cart item id.",
                },
            },
            ["group_order_id", "item_id"],
        ),
    ),
    LLMToolSpec(
        name="close_group_order",
        description="Close an open group order to new contributions. Host only.",
        input_schema=_obj(
            {
                "group_order_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "description": "Group order id.",
                }
            },
            ["group_order_id"],
        ),
    ),
    LLMToolSpec(
        name="preview_group_order",
        description=(
            "Validate the closed group order and return an expiring confirmation_id and "
            "exact combined summary. Host only. Show the summary and ask for explicit "
            "host approval before place_group_order."
        ),
        input_schema=_obj(
            {
                "group_order_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "description": "Closed group order id.",
                },
                "budget_inr": {"type": "integer", "minimum": 1, "maximum": 100000},
            },
            ["group_order_id"],
        ),
    ),
    LLMToolSpec(
        name="place_group_order",
        description=(
            "Place exactly one combined group order with a confirmation_id from "
            "preview_group_order. Host only, after explicit approval of the exact preview. "
            "Any cart change invalidates the confirmation."
        ),
        input_schema=_obj(
            {
                "group_order_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "description": "Closed group order id.",
                },
                "confirmation_id": {"type": "string", "minLength": 36, "maxLength": 36},
                "acknowledge_high_value_total_inr": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "Exact total for a high-value group order acknowledgement.",
                },
            },
            ["group_order_id", "confirmation_id"],
        ),
    ),
    LLMToolSpec(
        name="track_group_order",
        description="Track a placed group order and its combined order status. Read-only.",
        input_schema=_obj(
            {
                "group_order_id": {
                    "type": "string",
                    "minLength": 36,
                    "maxLength": 36,
                    "description": "Placed group order id.",
                }
            },
            ["group_order_id"],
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
