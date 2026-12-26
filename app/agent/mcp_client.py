"""Authenticated in-process MCP client for the Genie Agent.

Calls the existing ``/mcp`` Streamable HTTP endpoint on the same FastAPI
application with the authenticated user's bearer token. It uses the real MCP
protocol and the existing authentication, Origin, body-limit and rate-limit
middleware; no commerce service is called directly.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx2
from fastapi import FastAPI
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.agent.tools import MCP_TOOL_NAMES

MCP_BASE_URL = "http://testserver"
MCP_ENDPOINT = "http://testserver/mcp"


class McpError(Exception):
    """Base class for safe, structured MCP client failures."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details or {}


class McpToolError(McpError):
    """The MCP server returned a structured tool error (``isError=true``)."""


class McpClientError(McpError):
    """Transport, timeout or malformed-result failure."""


class _McpHttpTransport:
    """MCP client transport backed by the FastAPI app through ASGI."""

    def __init__(self, application: FastAPI, token: str) -> None:
        self._application = application
        self._token = token
        self._http: httpx2.AsyncClient | None = None
        self._streams: Any = None

    async def __aenter__(self) -> Any:
        headers = {"Authorization": f"Bearer {self._token}"}
        self._http = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self._application),
            base_url=MCP_BASE_URL,
            headers=headers,
            timeout=30.0,
        )
        await self._http.__aenter__()
        self._streams = streamable_http_client(MCP_ENDPOINT, http_client=self._http)
        return await self._streams.__aenter__()

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: Any,
    ) -> None:
        try:
            if self._streams is not None:
                await self._streams.__aexit__(exc_type, exc, tb)
        finally:
            if self._http is not None:
                await self._http.__aexit__(exc_type, exc, tb)


class McpToolClient:
    """Calls the eight MCP tools over the authenticated local MCP endpoint."""

    def __init__(self, application: FastAPI, *, timeout_seconds: float = 15.0) -> None:
        self._application = application
        self._timeout_seconds = timeout_seconds

    async def call_tool(
        self,
        token: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        if tool_name not in MCP_TOOL_NAMES:
            raise McpClientError("UNKNOWN_TOOL", "Unknown MCP tool")
        try:
            return await asyncio.wait_for(
                self._call_once(token, tool_name, arguments),
                timeout=self._timeout_seconds,
            )
        except McpError:
            raise
        except TimeoutError as exc:
            raise McpClientError("MCP_TIMEOUT", "MCP tool call timed out", retryable=True) from exc
        except Exception as exc:
            raise McpClientError("MCP_UNAVAILABLE", "MCP tool call failed", retryable=True) from exc

    async def _call_once(
        self,
        token: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        transport = _McpHttpTransport(self._application, token)
        async with Client(server=transport, mode="legacy") as client:
            result = await client.call_tool(tool_name, arguments)
        is_error = bool(getattr(result, "is_error", False))
        payload = _extract_payload(result)
        if payload is None:
            raise McpClientError("MCP_INVALID_RESPONSE", "Malformed MCP tool result")
        if is_error:
            code = str(payload.get("code", "MCP_TOOL_ERROR"))
            message = str(payload.get("message", "Tool call failed"))
            details = payload.get("details") if isinstance(payload.get("details"), dict) else {}
            retryable = bool(payload.get("retryable", False))
            raise McpToolError(code, message, retryable=retryable, details=details or {})
        return payload


def _extract_payload(result: Any) -> dict[str, Any] | None:
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        return structured
    content = getattr(result, "content", None)
    if isinstance(content, list):
        for item in content:
            text = getattr(item, "text", None)
            if isinstance(text, str):
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, dict):
                    return parsed
    return None
