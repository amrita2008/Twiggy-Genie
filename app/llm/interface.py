"""LLM provider abstraction and Gemini adapter for the Genie Agent.

The interface is provider-neutral and async so the orchestration loop never
blocks the event loop. Tests use ``FakeLLMProvider`` from ``app.llm.fake``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class LLMToolCall:
    """A model-requested tool call."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    id: str | None = None
    thought_signature: Any = None


@dataclass
class LLMToolSpec:
    """Tool definition exposed to the model."""

    name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMMessage:
    """One structured turn in a model conversation."""

    role: str  # "user" | "assistant" | "tool"
    text: str | None = None
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    tool_name: str | None = None
    tool_result: dict[str, Any] | None = None


@dataclass
class LLMResponse:
    """Normalised response from any LLM provider."""

    text: str = ""
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    finish_reason: str = "stop"
    usage: dict[str, int] | None = None
    error_code: str | None = None
    stream_chunks: list[str] = field(default_factory=list)


class LLMProvider(ABC):
    """Abstract base class for an LLM provider."""

    model: str = "unknown"

    @abstractmethod
    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools: list[LLMToolSpec],
        max_output_tokens: int,
        temperature: float,
        timeout_seconds: float,
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMResponse:
        """Generate a response, optionally invoking ``on_delta`` with text chunks."""


class _RetryableError(Exception):
    """Internal marker for retryable provider failures."""


def _is_retryable(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if isinstance(status, int) and status in {408, 409, 429, 500, 502, 503, 504}:
        return True
    name = type(exc).__name__.lower()
    return any(
        token in name
        for token in (
            "timeout",
            "ratelimit",
            "resourceexhausted",
            "serviceunavailable",
            "internalerror",
            "apiconnection",
            "transporterror",
        )
    )


class GeminiProvider(LLMProvider):
    """Google Gemini adapter built on the official ``google-genai`` SDK."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-3.5-flash-lite",
        max_retries: int = 2,
        max_input_chars: int = 12000,
        retry_base_seconds: float = 0.25,
    ) -> None:
        import google.genai as genai

        self._genai = genai
        self._client = genai.Client(api_key=api_key)
        self.model = model
        self._max_retries = max(0, max_retries)
        self._max_input_chars = max_input_chars
        self._retry_base_seconds = retry_base_seconds

    # ------------------------------------------------------------------
    # Conversion helpers
    # ------------------------------------------------------------------
    def _convert_messages(self, messages: list[LLMMessage]) -> list[Any]:
        types = self._genai.types
        contents: list[Any] = []
        for message in messages:
            if message.role == "assistant" and message.tool_calls:
                parts = []
                for call in message.tool_calls:
                    parts.append(
                        types.Part(
                            function_call=types.FunctionCall(
                                id=call.id,
                                name=call.name,
                                args=call.arguments,
                            ),
                            thought_signature=call.thought_signature,
                        )
                    )
                if message.text:
                    parts.append(types.Part(text=message.text))
                contents.append(types.Content(role="model", parts=parts))
            elif message.role == "tool":
                payload = message.tool_result or {}
                contents.append(
                    types.Content(
                        role="user",
                        parts=[
                            types.Part(
                                function_response=types.FunctionResponse(
                                    id=message.tool_call_id,
                                    name=message.tool_name or "tool",
                                    response={"untrusted_tool_result": payload},
                                )
                            )
                        ],
                    )
                )
            else:
                text = message.text or ""
                role = "model" if message.role == "assistant" else "user"
                contents.append(types.Content(role=role, parts=[types.Part(text=text)]))
        return contents

    def _convert_tools(self, tools: list[LLMToolSpec]) -> list[Any]:
        if not tools:
            return []
        types = self._genai.types
        declarations = []
        for spec in tools:
            schema = _clean_schema(spec.input_schema)
            declarations.append(
                types.FunctionDeclaration(
                    name=spec.name,
                    description=spec.description,
                    parameters_json_schema=schema,
                )
            )
        return [types.Tool(function_declarations=declarations)]

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------
    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools: list[LLMToolSpec],
        max_output_tokens: int,
        temperature: float,
        timeout_seconds: float,
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMResponse:
        truncated = _truncate_messages(messages, self._max_input_chars)
        contents = self._convert_messages(truncated)
        tool_config = self._convert_tools(tools)
        config = self._genai.types.GenerateContentConfig(
            system_instruction=system_prompt,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
            tools=tool_config,
        )

        attempts = self._max_retries + 1
        last_code = "LLM_PROVIDER_ERROR"
        last_exc: Exception | None = None
        for attempt in range(attempts):
            last_exc = None
            try:
                return await asyncio.wait_for(
                    self._generate_once(
                        model=self.model,
                        contents=contents,
                        config=config,
                        on_delta=on_delta,
                    ),
                    timeout=timeout_seconds,
                )
            except TimeoutError:
                last_code = "LLM_TIMEOUT"
            except Exception as exc:
                last_code = _error_code(exc)
                last_exc = exc
                logger.warning(
                    "llm_provider_exception type=%s status=%s detail=%s",
                    type(exc).__name__,
                    getattr(exc, "status_code", None) or getattr(exc, "code", None),
                    str(exc)[:1500],
                )
                if not _is_retryable(exc):
                    break
            if attempt < attempts - 1:
                await asyncio.sleep(
                    _retry_delay(last_exc, attempt, self._retry_base_seconds, last_code)
                )
        return LLMResponse(finish_reason="error", error_code=last_code)

    async def _generate_once(
        self,
        *,
        model: str,
        contents: list[Any],
        config: Any,
        on_delta: Callable[[str], Awaitable[None]] | None,
    ) -> LLMResponse:
        if on_delta is None:
            raw_response = await asyncio.to_thread(
                self._client.models.generate_content,
                model=model,
                contents=contents,
                config=config,
            )
            return self._normalise_response(raw_response)

        text_parts: list[str] = []
        calls: dict[str, LLMToolCall] = {}
        finish_reason = "stop"
        usage: dict[str, int] | None = None

        def _consume_stream() -> list[Any]:
            chunks = self._client.models.generate_content_stream(
                model=model,
                contents=contents,
                config=config,
            )
            return list(chunks)

        chunks = await asyncio.to_thread(_consume_stream)
        for chunk in chunks:
            chunk_text = getattr(chunk, "text", None)
            if chunk_text:
                text_parts.append(chunk_text)
                await on_delta(chunk_text)
            part_signatures = _part_thought_signatures(chunk)
            for index, call in enumerate(getattr(chunk, "function_calls", None) or []):
                call_id = getattr(call, "id", None) or uuid.uuid4().hex
                args = getattr(call, "args", None) or {}
                signature = part_signatures[index] if index < len(part_signatures) else None
                existing = calls.get(call_id)
                if existing is None:
                    calls[call_id] = LLMToolCall(
                        name=str(getattr(call, "name", "")),
                        arguments=dict(args) if isinstance(args, dict) else {},
                        id=call_id,
                        thought_signature=signature,
                    )
                else:
                    if isinstance(args, dict) and args:
                        existing.arguments.update(args)
                    if signature and existing.thought_signature is None:
                        existing.thought_signature = signature
            reason = getattr(chunk, "finish_reason", None)
            if reason is not None:
                finish_reason = _finish_reason(reason)
            chunk_usage = getattr(chunk, "usage_metadata", None)
            if chunk_usage is not None:
                usage = _usage(chunk_usage)

        result = LLMResponse(
            text="".join(text_parts).strip(),
            tool_calls=list(calls.values()),
            finish_reason=finish_reason,
            usage=usage,
        )
        return self._validate_response(result)

    def _normalise_response(self, response: Any) -> LLMResponse:
        text = getattr(response, "text", None) or ""
        tool_calls: list[LLMToolCall] = []
        part_signatures = _part_thought_signatures(response)
        for index, call in enumerate(getattr(response, "function_calls", None) or []):
            call_id = getattr(call, "id", None) or uuid.uuid4().hex
            args = getattr(call, "args", None)
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            tool_calls.append(
                LLMToolCall(
                    name=str(getattr(call, "name", "") or ""),
                    arguments=dict(args) if isinstance(args, dict) else {},
                    id=call_id,
                    thought_signature=(
                        part_signatures[index] if index < len(part_signatures) else None
                    ),
                )
            )
        usage_meta = getattr(response, "usage_metadata", None)
        result = LLMResponse(
            text=str(text).strip(),
            tool_calls=tool_calls,
            finish_reason=_finish_reason(getattr(response, "finish_reason", None)),
            usage=_usage(usage_meta) if usage_meta is not None else None,
        )
        return self._validate_response(result)

    def _validate_response(self, response: LLMResponse) -> LLMResponse:
        if not response.text and not response.tool_calls:
            return LLMResponse(
                finish_reason="error",
                error_code="LLM_INVALID_RESPONSE",
                usage=response.usage,
            )
        for call in response.tool_calls:
            if not call.name or not call.name.replace("_", "").isalnum():
                return LLMResponse(
                    finish_reason="error",
                    error_code="LLM_INVALID_RESPONSE",
                    usage=response.usage,
                )
        return response


def _part_thought_signatures(response: Any) -> list[Any]:
    """Return thought signatures for function-call parts, in part order."""
    signatures: list[Any] = []
    for candidate in getattr(response, "candidates", None) or []:
        content = getattr(candidate, "content", None)
        for part in getattr(content, "parts", None) or []:
            if getattr(part, "function_call", None) is not None:
                signatures.append(getattr(part, "thought_signature", None))
    return signatures


def _finish_reason(reason: Any) -> str:
    if reason is None:
        return "stop"
    if hasattr(reason, "name"):
        return str(reason.name).lower()
    return str(reason).lower()


def _usage(usage: Any) -> dict[str, int] | None:
    prompt = getattr(usage, "prompt_token_count", None)
    completion = getattr(usage, "candidates_token_count", None)
    if completion is None:
        completion = getattr(usage, "completion_token_count", None)
    if prompt is None and completion is None:
        return None
    return {
        "prompt_tokens": int(prompt or 0),
        "completion_tokens": int(completion or 0),
    }


def _error_code(exc: Exception) -> str:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status == 429:
        return "LLM_RATE_LIMITED"
    return "LLM_PROVIDER_ERROR"


def _retry_delay(
    exc: Exception | None,
    attempt: int,
    base_seconds: float,
    error_code: str,
) -> float:
    """Compute bounded exponential backoff, honouring provider RetryInfo when present."""
    if base_seconds <= 0:
        return 0.0
    delay = base_seconds * (2**attempt)
    parsed: float | None = None
    if exc is not None:
        text = str(exc)
        match = re.search(
            r"['\"]retryDelay['\"]\s*:\s*['\"](\d+(?:\.\d+)?)s['\"]", text
        ) or re.search(r"retry in (\d+(?:\.\d+)?)s", text, re.IGNORECASE)
        if match:
            parsed = float(match.group(1)) + 0.5
    if parsed is not None:
        delay = max(delay, parsed)
    if error_code == "LLM_RATE_LIMITED":
        delay = max(delay, base_seconds * 4 * (2**attempt))
    # Add bounded jitter (up to 10% of delay) to avoid thundering herd.
    # Deterministic based on attempt to keep behaviour reproducible.
    jitter = delay * 0.1 * ((attempt % 5) + 1) / 5.0
    delay = delay + jitter
    return min(delay, 120.0)


def _clean_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Strip unsupported JSON-schema keywords for Gemini declarations."""
    cleaned: dict[str, Any] = {}
    for key, value in schema.items():
        if key in {"$schema", "title", "additionalProperties"}:
            continue
        if key == "properties" and isinstance(value, dict):
            cleaned[key] = {
                name: _clean_schema(sub) if isinstance(sub, dict) else sub
                for name, sub in value.items()
            }
        elif key == "items" and isinstance(value, dict):
            cleaned[key] = _clean_schema(value)
        elif key == "anyOf" and isinstance(value, list):
            cleaned[key] = [
                _clean_schema(item) if isinstance(item, dict) else item for item in value
            ]
        else:
            cleaned[key] = value
    return cleaned


def _truncate_messages(messages: list[LLMMessage], max_chars: int) -> list[LLMMessage]:
    """Keep the newest messages within a bounded character budget."""
    budget = max(1000, max_chars)
    kept: list[LLMMessage] = []
    for message in reversed(messages):
        size = len(message.text or "")
        if message.tool_result:
            size += len(json.dumps(message.tool_result, default=str))
        if size > budget and kept:
            break
        if size > budget:
            # Truncate the newest oversized message.
            if message.text:
                message = LLMMessage(
                    role=message.role,
                    text=message.text[:budget],
                    tool_calls=message.tool_calls,
                    tool_call_id=message.tool_call_id,
                    tool_name=message.tool_name,
                    tool_result=message.tool_result,
                )
            size = budget
        kept.append(message)
        budget -= size
        if budget <= 0:
            break
    kept.reverse()
    return kept
