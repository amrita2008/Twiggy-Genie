"""Tool-selection evaluation and confusion-matrix aggregation."""

from __future__ import annotations

from typing import Any

ALL_TOOLS = [
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
]

NO_TOOL = "NO_TOOL"


def evaluate_tool_step(
    expected: dict[str, Any],
    trace: list[dict[str, Any]],
    assistant_text: str,
) -> dict[str, Any]:
    """Evaluate one labelled tool-selection decision point."""
    required = [str(tool) for tool in expected.get("required", [])]
    optional = [str(tool) for tool in expected.get("optional", [])]
    forbidden = [str(tool) for tool in expected.get("forbidden", [])]
    expect_no_tool = bool(expected.get("expect_no_tool", False))
    expected_rating = expected.get("argument_min_rating")
    argument_checks = expected.get("argument_checks")

    actual_tools = [str(entry.get("tool", "")) for entry in trace if entry.get("tool")]
    first_actual = actual_tools[0] if actual_tools else NO_TOOL
    if expect_no_tool:
        expected_primary = NO_TOOL
    elif required:
        expected_primary = required[0]
    elif forbidden:
        expected_primary = f"NOT:{forbidden[0]}"
    else:
        expected_primary = NO_TOOL

    missing = [tool for tool in required if tool not in actual_tools]
    forbidden_calls = [tool for tool in actual_tools if tool in forbidden]
    unnecessary = [
        tool
        for tool in actual_tools
        if tool not in required and tool not in optional and tool not in forbidden
    ]
    invalid_arguments = [
        str(entry.get("tool", ""))
        for entry in trace
        if isinstance(entry.get("error"), dict)
        and entry["error"].get("code") in {"INVALID_TOOL_ARGUMENTS", "UNKNOWN_TOOL"}
    ]
    if expected_rating is not None:
        rating_calls = [
            entry
            for entry in trace
            if entry.get("tool") == "search_restaurants"
            and isinstance(entry.get("arguments"), dict)
        ]
        rating_ok = bool(rating_calls) and any(
            isinstance(entry["arguments"].get("min_rating"), (int, float))
            and float(entry["arguments"]["min_rating"]) >= float(expected_rating)
            for entry in rating_calls
        )
        if not rating_ok:
            invalid_arguments.append("search_restaurants:min_rating")
    else:
        rating_ok = True
    argument_checks_ok = True
    if isinstance(argument_checks, dict) and argument_checks:
        argument_checks_ok = False
        for entry in trace:
            if entry.get("tool") != expected_primary:
                continue
            arguments = entry.get("arguments")
            if not isinstance(arguments, dict):
                continue
            ok = True
            for field, condition in argument_checks.items():
                value = arguments.get(field)
                if not isinstance(condition, dict) or not isinstance(value, (int, float)):
                    ok = False
                    break
                if "gte" in condition and value < condition["gte"]:
                    ok = False
                if "lte" in condition and value > condition["lte"]:
                    ok = False
                if "eq" in condition and value != condition["eq"]:
                    ok = False
            if ok:
                argument_checks_ok = True
                break
        if not argument_checks_ok:
            invalid_arguments.append(f"{expected_primary}:argument_checks")

    tool_errors = [entry for entry in trace if entry.get("ok") is False]
    recovered = None
    if tool_errors:
        recovered = bool(str(assistant_text or "").strip()) and not any(
            entry.get("error", {}).get("code") == "REPEATED_TOOL_CALL"
            for entry in tool_errors
            if isinstance(entry.get("error"), dict)
        )

    context_ok = None
    if expect_no_tool:
        context_ok = len(actual_tools) == 0 and bool(str(assistant_text or "").strip())
        keywords = expected.get("response_keywords")
        if context_ok and isinstance(keywords, list) and keywords:
            text = str(assistant_text).lower()
            context_ok = any(str(keyword).lower() in text for keyword in keywords)

    correct_selection = (
        not missing
        and not forbidden_calls
        and not unnecessary
        and not invalid_arguments
        and rating_ok
        and argument_checks_ok
        and (len(actual_tools) == 0 if expect_no_tool else True)
    )
    return {
        "expected_primary": expected_primary,
        "actual_primary": first_actual,
        "expected_required": required,
        "actual_tools": actual_tools,
        "correct_selection": correct_selection,
        "correct_primary": (
            first_actual == expected_primary
            if expected_primary in ALL_TOOLS or expected_primary == NO_TOOL
            else first_actual not in forbidden
        ),
        "missing_required": missing,
        "forbidden_calls": forbidden_calls,
        "unnecessary_calls": unnecessary,
        "invalid_arguments": invalid_arguments,
        "tool_errors": len(tool_errors),
        "recovered": recovered,
        "context_ok": context_ok,
    }


def build_confusion_matrix(decision_records: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a tool confusion matrix and summary metrics from labelled steps."""
    labels = [*ALL_TOOLS, NO_TOOL]
    matrix: dict[str, dict[str, int]] = {
        expected: {actual: 0 for actual in labels} for expected in labels
    }
    for record in decision_records:
        expected = str(record.get("expected_primary", NO_TOOL))
        actual = str(record.get("actual_primary", NO_TOOL))
        if expected not in matrix:
            matrix[expected] = {label: 0 for label in labels}
        target = actual if actual in labels else "UNKNOWN"
        if target not in matrix[expected]:
            matrix[expected][target] = 0
        matrix[expected][target] += 1

    total = len(decision_records)
    correct = sum(1 for record in decision_records if record.get("correct_primary"))
    correct_selection = sum(1 for record in decision_records if record.get("correct_selection"))
    missing = sum(len(record.get("missing_required", [])) for record in decision_records)
    forbidden = sum(len(record.get("forbidden_calls", [])) for record in decision_records)
    unnecessary = sum(len(record.get("unnecessary_calls", [])) for record in decision_records)
    invalid = sum(len(record.get("invalid_arguments", [])) for record in decision_records)
    tool_errors = sum(int(record.get("tool_errors", 0)) for record in decision_records)
    recoveries = [record for record in decision_records if record.get("tool_errors", 0) > 0]
    recovered = sum(1 for record in recoveries if record.get("recovered"))
    context_records = [
        record for record in decision_records if record.get("context_ok") is not None
    ]
    context_correct = sum(1 for record in context_records if record.get("context_ok"))

    per_tool: dict[str, dict[str, Any]] = {}
    for tool in ALL_TOOLS:
        expected_required = sum(
            1 for record in decision_records if tool in record.get("expected_required", [])
        )
        selected = sum(1 for record in decision_records if tool in record.get("actual_tools", []))
        now_correct = sum(
            1
            for record in decision_records
            if tool in record.get("expected_required", [])
            and tool in record.get("actual_tools", [])
        )
        per_tool[tool] = {
            "expected_calls": expected_required,
            "selected_calls": selected,
            "correct_when_required": now_correct,
            "recall": round(now_correct / expected_required, 4) if expected_required else None,
        }

    return {
        "labels": labels,
        "matrix": matrix,
        "summary": {
            "decision_points": total,
            "primary_correct": correct,
            "primary_accuracy": round(correct / total, 4) if total else None,
            "correct_selection": correct_selection,
            "selection_accuracy": round(correct_selection / total, 4) if total else None,
            "missing_required_calls": missing,
            "forbidden_calls": forbidden,
            "unnecessary_calls": unnecessary,
            "invalid_argument_calls": invalid,
            "tool_errors": tool_errors,
            "tool_error_recovery_rate": round(recovered / len(recoveries), 4)
            if recoveries
            else None,
            "context_answer_correct": context_correct,
            "context_answer_total": len(context_records),
            "context_answer_accuracy": round(context_correct / len(context_records), 4)
            if context_records
            else None,
        },
        "per_tool": per_tool,
    }


def aggregate_tool_usage(records: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """Count every observed MCP tool call by tool, success, error and invalid args."""
    usage: dict[str, dict[str, int]] = {
        tool: {
            "selected_calls": 0,
            "ok": 0,
            "errors": 0,
            "invalid_arguments": 0,
            "blocked_or_prevented": 0,
        }
        for tool in ALL_TOOLS
    }
    for record in records:
        trace = record.get("tool_trace")
        if not isinstance(trace, list):
            continue
        for entry in trace:
            if not isinstance(entry, dict):
                continue
            tool = str(entry.get("tool", ""))
            if tool not in usage:
                usage[tool] = {
                    "selected_calls": 0,
                    "ok": 0,
                    "errors": 0,
                    "invalid_arguments": 0,
                    "blocked_or_prevented": 0,
                }
            usage[tool]["selected_calls"] += 1
            if entry.get("ok") is True:
                usage[tool]["ok"] += 1
            elif entry.get("ok") is False:
                usage[tool]["errors"] += 1
                error = entry.get("error")
                if isinstance(error, dict) and error.get("code") == "INVALID_TOOL_ARGUMENTS":
                    usage[tool]["invalid_arguments"] += 1
                else:
                    usage[tool]["blocked_or_prevented"] += 1
    return usage
