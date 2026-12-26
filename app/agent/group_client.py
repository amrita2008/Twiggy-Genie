"""Authenticated REST client for Genie's collaborative group-order actions.

The public MCP server exposes exactly eight commerce tools. Genie's group-order
actions therefore call the real authenticated group-order REST endpoints on the
same FastAPI application with the user's bearer token. No group state is faked
and no service logic is duplicated.
"""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

import httpx2
from fastapi import FastAPI

from app.agent.mcp_client import McpClientError, McpError, McpToolError
from app.agent.tools import GROUP_TOOL_NAMES

BASE_URL = "http://testserver"


class GroupToolClient:
    """Calls Genie group-order REST tools on the authenticated local API."""

    def __init__(self, application: FastAPI, *, timeout_seconds: float = 15.0) -> None:
        self._application = application
        self._timeout_seconds = timeout_seconds

    async def call_tool(
        self,
        token: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        if tool_name not in GROUP_TOOL_NAMES:
            raise McpClientError("UNKNOWN_TOOL", "Unknown group-order tool")
        try:
            return await asyncio.wait_for(
                self._call_once(token, tool_name, arguments),
                timeout=self._timeout_seconds,
            )
        except McpError:
            raise
        except TimeoutError as exc:
            raise McpClientError(
                "MCP_TIMEOUT", "Group-order tool call timed out", retryable=True
            ) from exc
        except Exception as exc:
            raise McpClientError(
                "MCP_UNAVAILABLE", "Group-order tool call failed", retryable=True
            ) from exc

    async def _call_once(
        self,
        token: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        method, path, payload = _request_for(tool_name, arguments)
        headers = {"Authorization": f"Bearer {token}"}
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self._application),
            base_url=BASE_URL,
            headers=headers,
            timeout=30.0,
        ) as client:
            response = await client.request(method, path, json=payload)

        body = _json_body(response)
        if response.status_code >= 400:
            raw_error = body.get("error")
            error: dict[str, Any] = raw_error if isinstance(raw_error, dict) else {}
            code = str(error.get("code", "GROUP_TOOL_ERROR"))
            message = str(error.get("message", "Group-order tool call failed"))
            raw_details = error.get("details")
            details: dict[str, Any] = raw_details if isinstance(raw_details, dict) else {}
            retryable = response.status_code in {429, 500, 503} or bool(
                error.get("retryable", False)
            )
            raise McpToolError(
                code,
                message,
                retryable=retryable,
                details=details,
            )
        return _transform_result(tool_name, body)


def _request_for(
    tool_name: str, arguments: dict[str, Any]
) -> tuple[str, str, dict[str, Any] | None]:
    group_id = quote(str(arguments.get("group_order_id", "")), safe="")
    if tool_name == "create_group_order":
        payload: dict[str, Any] = {}
        if arguments.get("restaurant_id") is not None:
            payload["restaurant_id"] = arguments["restaurant_id"]
        if arguments.get("city") is not None:
            payload["city"] = arguments["city"]
        return "POST", "/api/group-orders", payload
    if tool_name == "join_group_order":
        return (
            "POST",
            "/api/group-orders/join",
            {"token": arguments.get("invite_token")},
        )
    if tool_name in {"view_group_order", "track_group_order"}:
        return "GET", f"/api/group-orders/{group_id}", None
    if tool_name == "add_group_order_item":
        return (
            "POST",
            f"/api/group-orders/{group_id}/items",
            {
                "dish_id": arguments.get("dish_id"),
                "qty": arguments.get("qty", 1),
            },
        )
    if tool_name == "update_group_order_item":
        item_id = quote(str(arguments.get("item_id", "")), safe="")
        return (
            "PATCH",
            f"/api/group-orders/{group_id}/items/{item_id}",
            {"qty": arguments.get("qty")},
        )
    if tool_name == "remove_group_order_item":
        item_id = quote(str(arguments.get("item_id", "")), safe="")
        return "DELETE", f"/api/group-orders/{group_id}/items/{item_id}", None
    if tool_name == "close_group_order":
        return "POST", f"/api/group-orders/{group_id}/close", None
    if tool_name == "preview_group_order":
        payload = {}
        if arguments.get("budget_inr") is not None:
            payload["budget_inr"] = arguments["budget_inr"]
        return "POST", f"/api/group-orders/{group_id}/preview", payload
    if tool_name == "place_group_order":
        payload = {
            "confirmation_id": arguments.get("confirmation_id"),
            "approve": True,
        }
        if arguments.get("acknowledge_high_value_total_inr") is not None:
            payload["acknowledge_high_value_total_inr"] = arguments[
                "acknowledge_high_value_total_inr"
            ]
        return "POST", f"/api/group-orders/{group_id}/place", payload
    raise McpClientError("UNKNOWN_TOOL", "Unknown group-order tool")


def _json_body(response: httpx2.Response) -> dict[str, Any]:
    try:
        parsed = response.json()
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _transform_result(tool_name: str, body: dict[str, Any]) -> dict[str, Any]:
    if tool_name == "create_group_order":
        return {
            "group_order_id": body.get("group_order_id"),
            "token": body.get("token"),
            "status": body.get("status"),
            "invite_url": body.get("invite_url"),
            "expires_at": body.get("token_expires_at"),
            "restaurant": body.get("restaurant"),
        }
    if tool_name == "place_group_order":
        return {"order": body}
    return body
