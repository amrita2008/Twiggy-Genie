"""Deterministic fake LLM provider for tests.

No network calls. Tests can script responses and optional text deltas, and
inspect the requests that the orchestrator sent.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.llm.interface import LLMMessage, LLMProvider, LLMResponse, LLMToolSpec


@dataclass
class FakeLLMRequest:
    system_prompt: str
    messages: list[LLMMessage]
    tools: list[LLMToolSpec]
    max_output_tokens: int
    temperature: float
    timeout_seconds: float


@dataclass
class FakeLLMProvider(LLMProvider):
    """Returns pre-scripted responses in order."""

    responses: list[LLMResponse] = field(default_factory=list)
    deltas: list[list[str]] = field(default_factory=list)
    model: str = "fake-genie"
    requests: list[FakeLLMRequest] = field(default_factory=list)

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
        self.requests.append(
            FakeLLMRequest(
                system_prompt=system_prompt,
                messages=list(messages),
                tools=list(tools),
                max_output_tokens=max_output_tokens,
                temperature=temperature,
                timeout_seconds=timeout_seconds,
            )
        )
        if not self.responses:
            return LLMResponse(text="", finish_reason="error", error_code="LLM_INVALID_RESPONSE")
        response = self.responses.pop(0)
        if on_delta is not None:
            chunks = (
                self.deltas.pop(0) if self.deltas else ([response.text] if response.text else [])
            )
            for chunk in chunks:
                await on_delta(chunk)
        return response


def scripted(*responses: LLMResponse, deltas: list[list[str]] | None = None) -> FakeLLMProvider:
    """Create a fake provider with a scripted list of responses."""
    return FakeLLMProvider(responses=list(responses), deltas=list(deltas or []))


def text_response(text: str, **kwargs: Any) -> LLMResponse:
    return LLMResponse(text=text, finish_reason="stop", **kwargs)


def tool_response(
    name: str,
    arguments: dict[str, Any],
    *,
    call_id: str = "call-1",
    text: str = "",
) -> LLMResponse:
    from app.llm.interface import LLMToolCall

    return LLMResponse(
        text=text,
        tool_calls=[LLMToolCall(name=name, arguments=arguments, id=call_id)],
        finish_reason="tool_calls",
    )
