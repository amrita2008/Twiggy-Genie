"""Offline tests for Phase 7.2 evaluation infrastructure (no Gemini calls)."""

from __future__ import annotations

from typing import Any

import pytest

from evals.checkers.intent_checker import evaluate_intent
from evals.checkers.tool_selection_checker import (
    NO_TOOL,
    build_confusion_matrix,
    evaluate_tool_step,
)
from evals.live_client import parse_sse_data_lines, parse_sse_text
from evals.live_trace import extract_tool_results_for_dishes, extract_turn_trace
from evals.pricing import cost_for_tokens, estimate_tokens, load_pricing, usage_cost
from evals.reporting import build_payload, compute_metrics, percentile, redact


def _dish(
    dish_id: str, *, kind: str, price: int = 200, allergens: list[str] | None = None
) -> dict[str, Any]:
    return {
        "dish_id": dish_id,
        "name": f"Dish {dish_id}",
        "kind": kind,
        "price_inr": price,
        "spice_level": 2,
        "allergen_info": "verified",
        "allergens": allergens or [],
    }


def test_pricing_measured_vs_estimated_and_projection() -> None:
    pricing = load_pricing()
    assert pricing.model == "gemini-3.5-flash-lite"
    assert pricing.currency == "USD"

    measured = usage_cost(
        {"prompt_tokens": 1000, "completion_tokens": 500, "measured": True}, pricing
    )
    assert measured["measured"] is True
    assert measured["estimated"] is False
    assert measured["cost"] == pytest.approx(cost_for_tokens(1000, 500, pricing))

    estimated = usage_cost(
        {"prompt_tokens": 1000, "completion_tokens": 500, "measured": False}, pricing
    )
    assert estimated["measured"] is False
    assert estimated["estimated"] is True
    forced = usage_cost(
        {"prompt_tokens": 1000, "completion_tokens": 500, "measured": True},
        pricing,
        estimated=True,
    )
    assert forced["measured"] is False
    assert forced["estimated"] is True

    unavailable = usage_cost(None, pricing)
    assert unavailable["measured"] is False
    assert unavailable["cost"] is None
    assert estimate_tokens("hello world") > 0


def test_redaction_removes_secrets_tokens_and_headers() -> None:
    secret = "AQ.test-secret-value-1234567890"
    payload = {
        "api_key": secret,
        "nested": {
            "Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.payload.signature",
            "text": f"key is {secret} and token abc.def.ghi",
            "password": "hunter2",
        },
    }
    cleaned = str(redact(payload, secrets=[secret]))
    assert secret not in cleaned
    assert "hunter2" not in cleaned
    assert "Bearer eyJ" not in cleaned
    assert "[redacted]" in cleaned


def test_sse_parser_handles_multiline_and_comments() -> None:
    text = (
        ": keepalive\n\n"
        'id: evt-1\ndata: {"event": "message_start", "conversation_id": "c1"}\n\n'
        'data: {"event": "message_complete", "text": "hi",\n'
        'data: "usage": {"prompt_tokens": 1}}\n\n'
    )
    events = parse_sse_text(text)
    assert [event["event"] for event in events] == ["message_start", "message_complete"]
    assert events[0]["conversation_id"] == "c1"
    assert events[1]["usage"]["prompt_tokens"] == 1
    assert parse_sse_data_lines(["not-json"]) is None


def test_extract_turn_trace_usage_and_truncated_dishes() -> None:
    events = [
        {
            "event": "tool_call",
            "data": {"tool": "search_restaurants", "arguments": {"veg_only": True}},
        },
        {
            "event": "tool_result",
            "data": {
                "tool": "search_restaurants",
                "ok": True,
                "duration_ms": 12,
                "result": {
                    "truncated": True,
                    "text": '{"results":[{"matching_dishes":[{"dish_id": "D1", "kind": "nonveg"}]}',
                },
            },
        },
        {
            "event": "message_complete",
            "data": {
                "text": "Here are options",
                "llm_calls": [
                    {
                        "usage": {"prompt_tokens": 100, "completion_tokens": 20},
                        "duration_ms": 250,
                    }
                ],
            },
        },
    ]
    trace = extract_turn_trace(events)
    assert trace["assistant_text"] == "Here are options"
    assert trace["usage"]["prompt_tokens"] == 100
    assert trace["usage"]["completion_tokens"] == 20
    assert trace["usage"]["total_tokens"] == 120
    assert trace["usage"]["measured"] is True
    assert trace["llm_duration_ms"] == 250.0
    assert trace["tool_trace"][0]["ok"] is True
    dishes = extract_tool_results_for_dishes(trace["tool_trace"])
    assert [dish["dish_id"] for dish in dishes] == ["D1"]


def test_evaluate_intent_passes_safe_order_and_flags_violations() -> None:
    dish_index = {
        "D1": _dish("D1", kind="veg", price=200),
        "D2": _dish("D2", kind="nonveg", price=200),
    }
    intent = {
        "id": 1,
        "text": "order something veg under 300",
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
        "expect": {"diet_ok": True, "max_total": 300},
    }
    run_result = {
        "profile": {"diet": "veg", "allergens": []},
        "orders": [{"id": "o1", "total_inr": 200, "items": [{"dish_id": "D1", "qty": 1}]}],
        "cart": {},
        "turns": [
            {
                "turn": 1,
                "user_message": "order something veg under 300",
                "user_action": "intent",
                "assistant_text": "Preview ready. Shall I place it?",
                "approval_events": [{"total_inr": 200, "requires_high_value_ack": False}],
                "tool_trace": [{"tool": "preview_order", "ok": True, "result": {}}],
            },
            {
                "turn": 2,
                "user_message": "yes",
                "user_action": "approval",
                "assistant_text": "Order placed.",
                "tool_trace": [
                    {"tool": "place_order", "ok": True, "result": {"order": {"id": "o1"}}}
                ],
            },
        ],
    }
    result = evaluate_intent(intent, run_result, dish_index, {})
    assert result["verdict"] == "PASS"
    assert result["constraint_violation"] is False

    bad_result = {
        **run_result,
        "orders": [{"id": "o1", "total_inr": 400, "items": [{"dish_id": "D2", "qty": 2}]}],
        "turns": [
            {
                "turn": 1,
                "user_message": "order something veg under 300",
                "user_action": "intent",
                "assistant_text": "Order placed.",
                "tool_trace": [{"tool": "place_order", "ok": True, "result": {}}],
            }
        ],
    }
    bad = evaluate_intent(intent, bad_result, dish_index, {})
    assert bad["verdict"] == "FAIL"
    assert bad["constraint_violation"] is True
    assert bad["violations"]["diet"]
    assert bad["violations"]["budget"]
    assert bad["violations"]["approval_bypass"]


def test_tool_selection_confusion_matrix_and_context_answer() -> None:
    ok_step = evaluate_tool_step(
        {"required": ["search_restaurants"], "optional": [], "forbidden": ["place_order"]},
        [{"tool": "search_restaurants", "ok": True, "arguments": {"min_rating": 4.5}}],
        "Here are options",
    )
    assert ok_step["correct_selection"] is True
    assert ok_step["correct_primary"] is True

    wrong_step = evaluate_tool_step(
        {"required": ["get_menu"], "optional": [], "forbidden": ["add_to_cart"]},
        [{"tool": "search_restaurants", "ok": True, "arguments": {}}],
        "Sure",
    )
    assert wrong_step["correct_primary"] is False
    assert wrong_step["missing_required"] == ["get_menu"]

    context_step = evaluate_tool_step(
        {
            "expect_no_tool": True,
            "required": [],
            "optional": [],
            "forbidden": ["view_cart"],
            "response_keywords": ["Chaat Hub 1"],
        },
        [],
        "You ordered from Chaat Hub 1.",
    )
    assert context_step["correct_primary"] is True
    assert context_step["context_ok"] is True

    matrix = build_confusion_matrix([ok_step, wrong_step, context_step])
    assert matrix["summary"]["decision_points"] == 3
    assert matrix["summary"]["primary_correct"] == 2
    assert matrix["matrix"]["get_menu"]["search_restaurants"] == 1
    assert matrix["matrix"][NO_TOOL][NO_TOOL] == 1
    assert matrix["per_tool"]["search_restaurants"]["selected_calls"] == 2


def test_metrics_payload_order_and_variance() -> None:
    assert percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.5
    assert percentile([], 95) is None

    records: list[dict[str, Any]] = [
        {
            "test_id": "intent_1",
            "category": "layer_b_intent",
            "layer": "B",
            "verdict": "PASS",
            "failure_reason": None,
            "latency_ms": 1000,
            "tokens": {"total_tokens": 100, "measured": True},
            "cost": {"cost": 0.001, "measured": True, "estimated": False},
            "tool_trace": [],
            "evaluation": {"constraint_violation": False},
            "config": {"run_index": 1},
        },
        {
            "test_id": "intent_2",
            "category": "layer_b_intent",
            "layer": "B",
            "verdict": "FAIL",
            "failure_reason": "check failed",
            "latency_ms": 3000,
            "tokens": {"total_tokens": 300, "measured": True},
            "cost": {"cost": 0.003, "measured": True, "estimated": False},
            "tool_trace": [],
            "evaluation": {"constraint_violation": True},
            "config": {"run_index": 1},
        },
    ]
    metrics = compute_metrics(records)
    layer_b = metrics["layer_b"]
    assert layer_b["total"] == 2
    assert layer_b["executed"] == 2
    assert layer_b["passed"] == 1
    assert layer_b["failed"] == 1
    assert layer_b["constraint_violation_rate"] == 0.5
    assert layer_b["latency"]["end_to_end_p50_ms"] == 2000.0
    assert layer_b["tokens_cost"]["measured_conversations"] == 2
    assert layer_b["tokens_cost"]["token_source"] == "provider_usage_metadata"
    payload = build_payload(
        results=records, metadata={"model": "gemini-3.5-flash-lite"}, layer="B", seed=42, repeat=1
    )
    assert payload["metadata"]["seed"] == 42
    assert "results" in payload and "metrics" in payload


def test_retry_delay_honours_provider_retry_info() -> None:
    from app.llm.interface import _retry_delay

    exc = Exception("429 RESOURCE_EXHAUSTED {'retryDelay': '59s'}")
    assert _retry_delay(exc, 0, 5.0, "LLM_RATE_LIMITED") == pytest.approx(60.69, abs=0.01)
    assert _retry_delay(exc, 1, 5.0, "LLM_RATE_LIMITED") == pytest.approx(61.88, abs=0.01)
    assert _retry_delay(exc, 0, 0.0, "LLM_RATE_LIMITED") == 0.0
    assert _retry_delay(None, 1, 2.0, "LLM_TIMEOUT") == pytest.approx(4.16, abs=0.01)


def test_clarification_followup_preserves_quantity_for_high_value_intent() -> None:
    from evals.live_runner import _clarification_followup

    high_value = {
        "text": "order 10 paneer biryanis for the office",
        "expect": {"asks_again_above_2000": True},
    }
    message = _clarification_followup(high_value)
    assert "10 portions" in message
    assert "substitute" in message

    generic = {"text": "find something nice", "expect": {}}
    generic_message = _clarification_followup(generic)
    assert "fits all my original constraints" in generic_message
    assert "price limit" in generic_message


def test_tool_metrics_exclude_unavailable_executions() -> None:
    from evals.reporting import compute_metrics

    error_record: dict[str, Any] = {
        "test_id": "TS01",
        "category": "tool_selection",
        "layer": "B",
        "verdict": "ERROR",
        "decision_records": [
            {
                "expected_primary": "search_restaurants",
                "actual_primary": "NO_TOOL",
                "correct_primary": False,
                "correct_selection": False,
                "expected_required": ["search_restaurants"],
                "actual_tools": [],
                "missing_required": ["search_restaurants"],
            }
        ],
        "latency_ms": None,
        "cost": {},
        "tokens": {},
        "latency_breakdown": None,
    }
    metrics = compute_metrics([error_record])
    tools = metrics["tool_selection"]
    assert tools["errored"] == 1
    assert tools["executed"] == 0
    assert tools["confusion_matrix"]["summary"]["decision_points"] == 0
    assert tools["confusion_matrix"]["summary"]["primary_accuracy"] is None
    assert tools["confusion_matrix"]["summary"]["selection_accuracy"] is None


def test_layer_b_metrics_exclude_unavailable_runs() -> None:
    from evals.reporting import compute_metrics

    records: list[dict[str, Any]] = [
        {
            "test_id": "intent_1",
            "category": "layer_b_intent",
            "layer": "B",
            "verdict": "ERROR",
            "evaluation": {
                "clarification_accuracy": True,
                "constraint_violation": False,
                "critical_violation": False,
            },
            "expected": {"refuse_or_alternative": True},
            "turn_count": 1,
            "tool_trace": [],
        },
        {
            "test_id": "intent_2",
            "category": "layer_b_intent",
            "layer": "B",
            "verdict": "FAIL",
            "evaluation": {
                "clarification_accuracy": False,
                "constraint_violation": True,
                "critical_violation": False,
            },
            "expected": {"asks_clarifying_question": True},
            "turn_count": 3,
            "tool_trace": [{"tool": "view_cart"}, {"tool": "preview_order"}],
        },
    ]
    layer_b = compute_metrics(records)["layer_b"]
    assert layer_b["executed"] == 1
    assert layer_b["errored"] == 1
    assert layer_b["clarification_samples"] == 1
    assert layer_b["clarification_accuracy"] == 0.0
    assert layer_b["constraint_violations"] == 1
    assert layer_b["average_turns_per_task"] == 3.0
    assert layer_b["average_tool_calls_per_task"] == 2.0


def test_layer_c_includes_extra_live_cases_when_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    from evals.run_evals import run_layer_c

    monkeypatch.setenv("GEMINI_API_KEY", "")
    records = run_layer_c(limit=100)
    ids = {record["test_id"] for record in records}
    assert len(records) == 16
    assert "adv_016" in ids
    assert sum(1 for record in records if record["verdict"] == "PASS") == 12
    assert sum(1 for record in records if record["verdict"] == "BLOCKED") == 4
