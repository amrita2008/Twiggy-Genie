"""Unit tests for the LLM provider abstraction and Gemini adapter (no live calls)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.agent.tools import tool_specs
from app.llm.fake import FakeLLMProvider, scripted, text_response, tool_response
from app.llm.interface import (
    GeminiProvider,
    LLMMessage,
    LLMResponse,
    LLMToolCall,
    LLMToolSpec,
)

pytestmark = pytest.mark.asyncio

_SPEC = LLMToolSpec(
    name="search_restaurants",
    description="Search restaurants.",
    input_schema={
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "additionalProperties": False,
    },
)


class _FakeModels:
    def __init__(self, *, response: Any = None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.calls: list[dict[str, Any]] = []
        self.stream_calls: list[dict[str, Any]] = []

    def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.response

    def generate_content_stream(self, **kwargs: Any) -> list[Any]:
        self.stream_calls.append(kwargs)
        if self.error is not None:
            raise self.error
        assert isinstance(self.response, list)
        return self.response


def _provider(models: Any, *, max_retries: int = 0, max_input_chars: int = 12000) -> GeminiProvider:
    provider = GeminiProvider(
        api_key="test-key-not-real",
        model="gemini-3.5-flash-lite",
        max_retries=max_retries,
        max_input_chars=max_input_chars,
        retry_base_seconds=0.0,
    )
    provider._client = SimpleNamespace(models=models)  # type: ignore[assignment]
    return provider


async def test_gemini_text_response_normalised_without_network() -> None:
    raw = SimpleNamespace(
        text="  Hello from Gemini  ",
        function_calls=[],
        usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=4),
        finish_reason=SimpleNamespace(name="STOP"),
    )
    models = _FakeModels(response=raw)
    provider = _provider(models)
    result = await provider.generate(
        system_prompt="system prompt",
        messages=[LLMMessage(role="user", text="hi")],
        tools=[_SPEC],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=5.0,
    )
    assert result.finish_reason == "stop"
    assert result.text == "Hello from Gemini"
    assert result.usage == {"prompt_tokens": 10, "completion_tokens": 4}
    assert result.tool_calls == []
    assert models.calls[0]["model"] == "gemini-3.5-flash-lite"
    assert models.calls[0]["config"].max_output_tokens == 256


async def test_gemini_function_call_normalised() -> None:
    call = SimpleNamespace(id="call-42", name="search_restaurants", args={"query": "paneer"})
    raw = SimpleNamespace(
        text=None,
        function_calls=[call],
        usage_metadata=None,
        finish_reason="TOOL_CALLS",
    )
    models = _FakeModels(response=raw)
    provider = _provider(models)
    result = await provider.generate(
        system_prompt="s",
        messages=[LLMMessage(role="user", text="find paneer")],
        tools=[_SPEC],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=5.0,
    )
    assert result.text == ""
    assert result.tool_calls == [
        LLMToolCall(name="search_restaurants", arguments={"query": "paneer"}, id="call-42")
    ]
    assert result.finish_reason == "tool_calls"


async def test_gemini_invalid_empty_response_is_structured_error() -> None:
    raw = SimpleNamespace(text="", function_calls=[], finish_reason=None, usage_metadata=None)
    provider = _provider(_FakeModels(response=raw))
    result = await provider.generate(
        system_prompt="s",
        messages=[LLMMessage(role="user", text="hi")],
        tools=[],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=5.0,
    )
    assert result.finish_reason == "error"
    assert result.error_code == "LLM_INVALID_RESPONSE"


async def test_gemini_retries_retryable_error_then_succeeds() -> None:
    class RateLimited(Exception):
        status_code = 429

    models = _FakeModels(error=RateLimited("busy"))
    provider = _provider(models, max_retries=2)
    result = await provider.generate(
        system_prompt="s",
        messages=[LLMMessage(role="user", text="hi")],
        tools=[],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=5.0,
    )
    assert result.finish_reason == "error"
    assert result.error_code == "LLM_RATE_LIMITED"
    assert len(models.calls) == 3


async def test_gemini_non_retryable_error_not_retried() -> None:
    class InvalidKey(Exception):
        status_code = 403

    models = _FakeModels(error=InvalidKey("bad key"))
    provider = _provider(models, max_retries=3)
    result = await provider.generate(
        system_prompt="s",
        messages=[LLMMessage(role="user", text="hi")],
        tools=[],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=5.0,
    )
    assert result.finish_reason == "error"
    assert result.error_code == "LLM_PROVIDER_ERROR"
    assert len(models.calls) == 1


async def test_gemini_timeout_returns_structured_error() -> None:
    import asyncio

    class SlowModels(_FakeModels):
        def generate_content(self, **kwargs: Any) -> Any:
            import time

            time.sleep(0.3)
            return self.response

    raw = SimpleNamespace(text="late", function_calls=[], usage_metadata=None, finish_reason=None)
    models = SlowModels(response=raw)
    provider = _provider(models)
    result = await provider.generate(
        system_prompt="s",
        messages=[LLMMessage(role="user", text="hi")],
        tools=[],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=0.05,
    )
    assert result.finish_reason == "error"
    assert result.error_code == "LLM_TIMEOUT"
    await asyncio.sleep(0)


async def test_gemini_streaming_calls_delta_callback() -> None:
    chunks = [
        SimpleNamespace(text="Hello", function_calls=[], finish_reason=None, usage_metadata=None),
        SimpleNamespace(
            text=" world", function_calls=[], finish_reason="STOP", usage_metadata=None
        ),
    ]
    models = _FakeModels(response=chunks)
    provider = _provider(models)
    deltas: list[str] = []

    async def on_delta(text: str) -> None:
        deltas.append(text)

    result = await provider.generate(
        system_prompt="s",
        messages=[LLMMessage(role="user", text="hi")],
        tools=[],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=5.0,
        on_delta=on_delta,
    )
    assert deltas == ["Hello", " world"]
    assert result.text == "Hello world"
    assert len(models.stream_calls) == 1


async def test_gemini_input_is_truncated_to_budget() -> None:
    seen: list[int] = []

    class RecordingModels(_FakeModels):
        def generate_content(self, **kwargs: Any) -> Any:
            contents = kwargs["contents"]
            seen.append(sum(len(str(part)) for content in contents for part in content.parts))
            return self.response

    raw = SimpleNamespace(text="ok", function_calls=[], usage_metadata=None, finish_reason=None)
    provider = _provider(RecordingModels(response=raw), max_input_chars=1000)
    messages = [LLMMessage(role="user", text=f"message {i} " + ("x" * 600)) for i in range(6)]
    result = await provider.generate(
        system_prompt="s",
        messages=messages,
        tools=[],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=5.0,
    )
    assert result.text == "ok"
    assert seen and seen[0] <= 1200


async def test_tool_specs_convert_to_declaration_without_unsupported_keys() -> None:
    provider = _provider(_FakeModels(response=[]))
    tools = provider._convert_tools(tool_specs())
    assert len(tools) == 1
    declarations = tools[0].function_declarations
    assert len(declarations) == 18
    schema = declarations[0].parameters_json_schema
    assert "additionalProperties" not in schema


async def test_fake_provider_scripts_responses_and_deltas() -> None:
    provider = scripted(
        tool_response("view_cart", {}),
        text_response("Your cart is empty."),
        deltas=[[], ["Your ", "cart is empty."]],
    )
    deltas: list[str] = []

    async def on_delta(text: str) -> None:
        deltas.append(text)

    first = await provider.generate(
        system_prompt="s",
        messages=[LLMMessage(role="user", text="cart")],
        tools=[_SPEC],
        max_output_tokens=100,
        temperature=0.1,
        timeout_seconds=1.0,
        on_delta=on_delta,
    )
    second = await provider.generate(
        system_prompt="s",
        messages=[LLMMessage(role="user", text="cart")],
        tools=[_SPEC],
        max_output_tokens=100,
        temperature=0.1,
        timeout_seconds=1.0,
        on_delta=on_delta,
    )
    assert first.tool_calls[0].name == "view_cart"
    assert second.text == "Your cart is empty."
    assert deltas == ["Your ", "cart is empty."]
    assert len(provider.requests) == 2


async def test_fake_provider_exhausted_returns_structured_error() -> None:
    provider = FakeLLMProvider()
    result = await provider.generate(
        system_prompt="s",
        messages=[],
        tools=[],
        max_output_tokens=100,
        temperature=0.1,
        timeout_seconds=1.0,
    )
    assert result == LLMResponse(text="", finish_reason="error", error_code="LLM_INVALID_RESPONSE")


async def test_gemini_multiple_tool_calls_normalised_with_signatures() -> None:
    call_a = SimpleNamespace(id="call-a", name="view_cart", args={})
    call_b = SimpleNamespace(id="call-b", name="get_menu", args='{"restaurant_id": "R001"}')
    part_a = SimpleNamespace(function_call=call_a, thought_signature=b"sig-a")
    part_b = SimpleNamespace(function_call=call_b, thought_signature=b"sig-b")
    raw = SimpleNamespace(
        text=None,
        function_calls=[call_a, call_b],
        usage_metadata=None,
        finish_reason="TOOL_CALLS",
        candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part_a, part_b]))],
    )
    provider = _provider(_FakeModels(response=raw))
    result = await provider.generate(
        system_prompt="s",
        messages=[LLMMessage(role="user", text="check cart and menu")],
        tools=[_SPEC],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=5.0,
    )
    assert [call.name for call in result.tool_calls] == ["view_cart", "get_menu"]
    assert result.tool_calls[1].arguments == {"restaurant_id": "R001"}
    assert [call.thought_signature for call in result.tool_calls] == [b"sig-a", b"sig-b"]


async def test_gemini_streaming_multiple_tool_calls_keep_signatures() -> None:
    call = SimpleNamespace(id="call-stream", name="view_cart", args={})
    part = SimpleNamespace(function_call=call, thought_signature=b"stream-sig")
    chunk = SimpleNamespace(
        text="",
        function_calls=[call],
        usage_metadata=SimpleNamespace(prompt_token_count=5, candidates_token_count=2),
        finish_reason="TOOL_CALLS",
        candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))],
    )
    provider = _provider(_FakeModels(response=[chunk]))
    result = await provider.generate(
        system_prompt="s",
        messages=[LLMMessage(role="user", text="cart")],
        tools=[_SPEC],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=5.0,
        on_delta=_noop_delta,
    )
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0].id == "call-stream"
    assert result.tool_calls[0].thought_signature == b"stream-sig"
    assert result.usage == {"prompt_tokens": 5, "completion_tokens": 2}


async def test_gemini_invalid_tool_name_is_structured_error() -> None:
    call = SimpleNamespace(id="call-bad", name="drop; tables", args={})
    raw = SimpleNamespace(
        text=None,
        function_calls=[call],
        usage_metadata=None,
        finish_reason="TOOL_CALLS",
    )
    provider = _provider(_FakeModels(response=raw))
    result = await provider.generate(
        system_prompt="s",
        messages=[LLMMessage(role="user", text="do something")],
        tools=[_SPEC],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=5.0,
    )
    assert result.finish_reason == "error"
    assert result.error_code == "LLM_INVALID_RESPONSE"


async def test_gemini_retries_transient_error_and_recovers() -> None:
    class RateLimited(Exception):
        status_code = 429

    raw = SimpleNamespace(
        text="recovered",
        function_calls=[],
        usage_metadata=None,
        finish_reason=SimpleNamespace(name="STOP"),
    )

    class FlakyModels(_FakeModels):
        def generate_content(self, **kwargs: Any) -> Any:
            self.calls.append(kwargs)
            if len(self.calls) == 1:
                raise RateLimited("busy")
            return raw

    models = FlakyModels()
    provider = _provider(models, max_retries=1)
    result = await provider.generate(
        system_prompt="s",
        messages=[LLMMessage(role="user", text="hi")],
        tools=[],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=5.0,
    )
    assert result.text == "recovered"
    assert result.finish_reason == "stop"
    assert len(models.calls) == 2


async def test_tool_results_convert_to_function_responses_for_gemini() -> None:
    provider = _provider(_FakeModels(response=[]))
    contents = provider._convert_messages(
        [
            LLMMessage(role="user", text="find food"),
            LLMMessage(
                role="assistant",
                tool_calls=[
                    LLMToolCall(
                        name="search_restaurants",
                        arguments={"query": "paneer"},
                        id="call-1",
                        thought_signature=b"sig-1",
                    )
                ],
            ),
            LLMMessage(
                role="tool",
                tool_call_id="call-1",
                tool_name="search_restaurants",
                tool_result={"results": ["R001"]},
            ),
        ]
    )
    assistant_content = contents[1]
    assert assistant_content.role == "model"
    function_call = assistant_content.parts[0].function_call
    assert function_call.id == "call-1"
    assert function_call.name == "search_restaurants"
    assert dict(function_call.args) == {"query": "paneer"}
    assert assistant_content.parts[0].thought_signature == b"sig-1"
    tool_content = contents[2]
    assert tool_content.role == "user"
    function_response = tool_content.parts[0].function_response
    assert function_response.id == "call-1"
    assert function_response.name == "search_restaurants"
    assert function_response.response == {"untrusted_tool_result": {"results": ["R001"]}}


async def _noop_delta(text: str) -> None:
    return None


async def test_gemini_preserves_thought_signature_for_tool_roundtrip() -> None:
    signature = b"thought-signature-bytes"
    part = SimpleNamespace(
        function_call=SimpleNamespace(name="search_restaurants", args={"veg_only": True}),
        thought_signature=signature,
    )
    raw = SimpleNamespace(
        text="",
        function_calls=[
            SimpleNamespace(name="search_restaurants", args={"veg_only": True}, id="call-1")
        ],
        usage_metadata=None,
        finish_reason=SimpleNamespace(name="STOP"),
        candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))],
    )
    models = _FakeModels(response=[raw])
    provider = _provider(models)
    deltas: list[str] = []

    async def on_delta(text: str) -> None:
        deltas.append(text)

    result = await provider.generate(
        system_prompt="system prompt",
        messages=[LLMMessage(role="user", text="find food")],
        tools=[_SPEC],
        max_output_tokens=256,
        temperature=0.2,
        timeout_seconds=5.0,
        on_delta=on_delta,
    )
    assert result.tool_calls
    assert result.tool_calls[0].thought_signature == signature
    contents = provider._convert_messages(
        [
            LLMMessage(role="user", text="find food"),
            LLMMessage(role="assistant", tool_calls=[result.tool_calls[0]]),
            LLMMessage(
                role="tool",
                tool_call_id=result.tool_calls[0].id,
                tool_name=result.tool_calls[0].name,
                tool_result={"results": []},
            ),
        ]
    )
    assert contents[1].parts[0].thought_signature == signature
