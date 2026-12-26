"""Helpers to extract structured traces from streamed agent SSE events."""

from __future__ import annotations

import json
import re
from typing import Any, cast


def as_dict(value: Any) -> dict[str, Any]:
    """Return a typed dict when the value is a mapping, else an empty dict."""
    if isinstance(value, dict):
        return cast(dict[str, Any], value)
    return {}


def as_list(value: Any) -> list[Any]:
    """Return a typed list when the value is a list, else an empty list."""
    if isinstance(value, list):
        return value
    return []


def extract_turn_trace(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Convert one turn's SSE events into transcript, tool-call and metric data."""
    deltas: list[str] = []
    final_text = ""
    tool_trace: list[dict[str, Any]] = []
    approval_events: list[dict[str, Any]] = []
    error_code: str | None = None
    error_message: str | None = None
    usage: dict[str, Any] | None = None
    llm_calls: list[dict[str, Any]] = []
    prompt_version: str | None = None

    for raw in events:
        event_name = raw.get("event")
        data = as_dict(raw.get("data"))
        t_ms = raw.get("_t_ms")
        if event_name == "message_start":
            value = data.get("prompt_version")
            if isinstance(value, str):
                prompt_version = value
        elif event_name == "assistant_delta":
            text = data.get("text")
            if isinstance(text, str):
                deltas.append(text)
        elif event_name == "tool_call":
            tool_trace.append(
                {
                    "tool": str(data.get("tool", "")),
                    "arguments": data.get("arguments"),
                    "ok": None,
                    "result": None,
                    "error": None,
                    "duration_ms": None,
                    "t_ms": t_ms,
                }
            )
        elif event_name == "tool_result":
            tool = str(data.get("tool", ""))
            ok = bool(data.get("ok", False))
            error_value = data.get("error")
            error = as_dict(error_value) if error_value is not None else None
            result = data.get("result")
            duration = data.get("duration_ms")
            matched = False
            if tool_trace and tool_trace[-1]["tool"] == tool and tool_trace[-1]["ok"] is None:
                entry = tool_trace[-1]
                entry["ok"] = ok
                entry["result"] = result
                entry["error"] = error
                entry["duration_ms"] = duration
                entry["completed_t_ms"] = t_ms
                matched = True
            if not matched:
                tool_trace.append(
                    {
                        "tool": tool,
                        "arguments": None,
                        "ok": ok,
                        "result": result,
                        "error": error,
                        "duration_ms": duration,
                        "t_ms": t_ms,
                        "completed_t_ms": t_ms,
                        "unmatched": True,
                    }
                )
        elif event_name == "approval_required":
            approval_events.append(dict(data))
        elif event_name == "message_complete":
            text = data.get("text")
            if isinstance(text, str):
                final_text = text
            raw_usage = data.get("usage")
            if isinstance(raw_usage, dict):
                usage = cast(dict[str, Any], raw_usage)
            raw_calls = data.get("llm_calls")
            if isinstance(raw_calls, list):
                llm_calls = [call for call in raw_calls if isinstance(call, dict)]
        elif event_name == "error":
            error_code = str(data.get("code", "INTERNAL"))
            error_message = str(data.get("message", "Request failed"))
            raw_usage = data.get("usage")
            if isinstance(raw_usage, dict) and usage is None:
                usage = cast(dict[str, Any], raw_usage)
            raw_calls = data.get("llm_calls")
            if isinstance(raw_calls, list) and not llm_calls:
                llm_calls = [call for call in raw_calls if isinstance(call, dict)]

    if not final_text and deltas:
        final_text = "".join(deltas).strip()

    prompt_tokens = 0
    completion_tokens = 0
    measured_usage = False
    for call in llm_calls:
        call_usage = call.get("usage")
        if not isinstance(call_usage, dict):
            continue
        prompt = call_usage.get("prompt_tokens")
        completion = call_usage.get("completion_tokens")
        if isinstance(prompt, int) and isinstance(completion, int):
            measured_usage = True
            prompt_tokens += prompt
            completion_tokens += completion
    if measured_usage:
        usage = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "measured": True,
        }
    elif usage is not None:
        prompt = usage.get("prompt_tokens")
        completion = usage.get("completion_tokens")
        if isinstance(prompt, int) and isinstance(completion, int):
            usage = {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "total_tokens": prompt + completion,
                "measured": True,
            }

    llm_duration_ms = 0.0
    for call in llm_calls:
        duration = call.get("duration_ms")
        if isinstance(duration, (int, float)):
            llm_duration_ms += float(duration)

    return {
        "assistant_text": final_text,
        "tool_trace": tool_trace,
        "approval_events": approval_events,
        "error_code": error_code,
        "error_message": error_message,
        "usage": usage,
        "llm_calls": llm_calls,
        "llm_duration_ms": round(llm_duration_ms, 2),
        "prompt_version": prompt_version,
    }


def extract_tool_results_for_dishes(trace: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return dish dictionaries exposed in tool results."""
    dishes: list[dict[str, Any]] = []
    for entry in trace:
        if not entry.get("ok"):
            continue
        _collect_dishes(entry.get("result"), dishes)
    return dishes


def _collect_truncated_text(text: str, out: list[dict[str, Any]]) -> None:
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        for match in re.finditer(r'"dish_id"\s*:\s*"([^"]+)"', text):
            out.append({"dish_id": match.group(1), "from_truncated_result": True})
        return
    _collect_dishes(parsed, out)


def _collect_dishes(payload: Any, out: list[dict[str, Any]]) -> None:
    if isinstance(payload, dict):
        dish_id = payload.get("dish_id")
        if isinstance(dish_id, str) and (
            "kind" in payload or "allergen_info" in payload or "price_inr" in payload
        ):
            out.append(cast(dict[str, Any], payload))
        if payload.get("truncated") is True and isinstance(payload.get("text"), str):
            _collect_truncated_text(payload["text"], out)
        for value in payload.values():
            _collect_dishes(value, out)
    elif isinstance(payload, list):
        for item in payload:
            _collect_dishes(item, out)
