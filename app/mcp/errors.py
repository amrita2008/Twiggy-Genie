"""Structured MCP tool errors and middleware mapping for SDK-level failures."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from mcp.types import CallToolResult, TextContent

from app.errors import AppError

RETRYABLE_CODES = frozenset({"RATE_LIMITED", "INTERNAL", "NOT_READY"})
_ERROR_MESSAGES = {
    "UNAUTHENTICATED": "Authentication required",
    "INVALID_INPUT": "Invalid input",
    "NOT_FOUND": "Not found",
    "RESTAURANT_CLOSED": "Restaurant is closed",
    "DIET_CONFLICT": "Dish is not compatible with your diet",
    "ALLERGEN_CONFLICT": "Dish contains a declared allergen",
    "ALLERGEN_DATA_UNVERIFIED": "Dish allergen data is unverified",
    "CART_EMPTY": "Cart is empty",
    "CART_RESTAURANT_MISMATCH": "Cart contains items from another restaurant",
    "CONFIRMATION_NOT_FOUND": "Confirmation not found",
    "CONFIRMATION_EXPIRED": "Confirmation has expired",
    "CONFIRMATION_USED": "Confirmation was already used",
    "CONFIRMATION_CART_CHANGED": "Cart changed after preview",
    "HIGH_VALUE_ACK_REQUIRED": "High-value acknowledgement is required",
    "ORDER_NOT_CANCELLABLE": "Order cannot be cancelled at this stage",
    "RATE_LIMITED": "Too many requests",
    "INTERNAL": "Internal server error",
}


def is_retryable(code: str) -> bool:
    return code in RETRYABLE_CODES


def error_payload(
    code: str,
    message: str | None = None,
    details: dict[str, Any] | None = None,
    *,
    retryable: bool | None = None,
) -> dict[str, Any]:
    """Build the structured error object returned by every failed tool call."""
    return {
        "code": code,
        "message": message or _ERROR_MESSAGES.get(code, "Request failed"),
        "details": details or {},
        "retryable": is_retryable(code) if retryable is None else retryable,
    }


def error_result(payload: dict[str, Any]) -> CallToolResult:
    """Wrap a structured error payload in an MCP ``isError`` tool result."""
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return CallToolResult(
        content=[TextContent(type="text", text=text)],
        structured_content=payload,
        is_error=True,
    )


def app_error_result(exc: AppError) -> CallToolResult:
    """Map a Phase 2 service exception to a safe structured MCP error."""
    message = _ERROR_MESSAGES.get(exc.code, exc.message)
    return error_result(error_payload(exc.code, message, dict(exc.details)))


async def error_mapping_middleware(
    ctx: ServerRequestContext[Any, Any],
    call_next: CallNext,
) -> HandlerResult:
    """Give SDK-level tool failures the same structured error shape.

    The SDK catches argument validation errors and unexpected tool crashes
    before our tool functions run. It returns a plain text ``isError`` result
    for them, so this middleware rewrites those results to the structured
    ``{code, message, details, retryable}`` shape without echoing input.
    """
    result = await call_next(ctx)
    if ctx.method != "tools/call" or not isinstance(result, dict):
        return result
    if not result.get("isError") or result.get("structuredContent") is not None:
        return result

    params = ctx.params if isinstance(ctx.params, dict) else {}
    raw_name = params.get("name", "")
    tool_name = raw_name if isinstance(raw_name, str) else ""
    content = result.get("content")
    text = ""
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                text = block["text"]
                break

    if text.startswith("Unknown tool"):
        payload = error_payload("INVALID_INPUT", "Unknown tool")
    elif text == f"Error executing tool {tool_name}":
        payload = error_payload("INTERNAL", retryable=True)
    else:
        payload = error_payload("INVALID_INPUT")

    return {
        **result,
        "content": [{"type": "text", "text": json.dumps(payload, separators=(",", ":"))}],
        "structuredContent": payload,
        "isError": True,
    }
