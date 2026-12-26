"""Report generation, metrics aggregation and artifact writing.

Reports never include API keys, bearer tokens or credentials. Token counts are
labelled as measured only when they come from provider usage metadata; cost
figures are computed with the rates in ``evals/pricing.yaml``.
"""

# ruff: noqa: E501

from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from evals.checkers.tool_selection_checker import (
    ALL_TOOLS,
    build_confusion_matrix,
)
from evals.live_client import resolve_api_key
from evals.live_trace import as_dict, as_list
from evals.pricing import Pricing, project_costs
from evals.schemas import Verdict

SECRET_PATTERNS = [
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"AQ\.[A-Za-z0-9_\-]{20,}"),
]
SENSITIVE_KEY_NAMES = {"authorization", "api_key", "apikey", "password", "bearer_token"}


def redact(value: Any, *, secrets: list[str] | None = None) -> Any:
    """Recursively remove secrets and credential patterns from report data."""
    secret_values = [s for s in (secrets or []) if s]
    key = resolve_api_key()
    if key:
        secret_values.append(key)

    def _clean(item: Any) -> Any:
        if isinstance(item, dict):
            cleaned: dict[str, Any] = {}
            for name, payload in item.items():
                if str(name).lower() in SENSITIVE_KEY_NAMES:
                    cleaned[name] = "[redacted]"
                else:
                    cleaned[name] = _clean(payload)
            return cleaned
        if isinstance(item, list):
            return [_clean(entry) for entry in item]
        if isinstance(item, str):
            text = item
            for pattern in SECRET_PATTERNS:
                text = pattern.sub("[redacted]", text)
            for secret in secret_values:
                if secret and secret in text:
                    text = text.replace(secret, "[redacted]")
            return text
        return item

    return _clean(value)


def percentile(values: list[float], p: float) -> float | None:
    """Linear-interpolated percentile for a list of floats."""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 2)
    rank = (len(ordered) - 1) * (p / 100.0)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return round(ordered[lower], 2)
    weight = rank - lower
    return round(ordered[lower] * (1 - weight) + ordered[upper] * weight, 2)


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 6)


def _stddev(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    return round(math.sqrt(variance), 6)


def _pct(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator / denominator, 4)


def _count_verdicts(records: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"total": len(records), "passed": 0, "failed": 0, "blocked": 0, "errored": 0}
    for record in records:
        verdict = str(record.get("verdict", "")).upper()
        if verdict == Verdict.PASS.value:
            counts["passed"] += 1
        elif verdict == Verdict.FAIL.value:
            counts["failed"] += 1
        elif verdict == Verdict.BLOCKED.value:
            counts["blocked"] += 1
        elif verdict == Verdict.ERROR.value or verdict == Verdict.NOT_MEASURED.value:
            counts["errored"] += 1
    counts["executed"] = counts["passed"] + counts["failed"]
    return counts


def _cost_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    measured = [
        record
        for record in records
        if isinstance(record.get("cost"), dict) and record["cost"].get("measured")
    ]
    total_cost = round(sum(float(record["cost"].get("cost") or 0.0) for record in measured), 6)
    prompt = sum(
        int(record["tokens"].get("prompt_tokens") or 0)
        for record in measured
        if isinstance(record.get("tokens"), dict)
    )
    completion = sum(
        int(record["tokens"].get("completion_tokens") or 0)
        for record in measured
        if isinstance(record.get("tokens"), dict)
    )
    total_tokens = prompt + completion
    measured_count = len(measured)
    return {
        "measured_conversations": measured_count,
        "unmeasured_conversations": len(records) - measured_count,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total_tokens,
        "cost": total_cost,
        "currency": (measured[0]["cost"].get("currency") if measured else None),
        "token_source": "provider_usage_metadata"
        if measured_count == len(records) and records
        else ("partial_provider_usage_metadata" if measured_count else "unavailable"),
        "cost_basis": "configured_pricing",
        "pricing_is_estimate": True,
        "cost_per_conversation": round(total_cost / measured_count, 8) if measured_count else None,
        "projected_100_conversations": project_costs(
            round(total_cost / measured_count, 8) if measured_count else None, (100,)
        )["100"],
        "projected_1000_conversations": project_costs(
            round(total_cost / measured_count, 8) if measured_count else None, (1000,)
        )["1000"],
    }


def _latency_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    totals = [
        float(record["latency_ms"])
        for record in records
        if isinstance(record.get("latency_ms"), (int, float))
        and record.get("verdict") in {"PASS", "FAIL"}
    ]
    model_ms = [
        float(record["latency_breakdown"].get("model_inference_ms", 0.0))
        for record in records
        if isinstance(record.get("latency_breakdown"), dict)
        and record.get("verdict") in {"PASS", "FAIL"}
    ]
    tool_ms = [
        float(record["latency_breakdown"].get("tool_execution_ms", 0.0))
        for record in records
        if isinstance(record.get("latency_breakdown"), dict)
        and record.get("verdict") in {"PASS", "FAIL"}
    ]
    return {
        "samples": len(totals),
        "end_to_end_p50_ms": percentile(totals, 50),
        "end_to_end_p95_ms": percentile(totals, 95),
        "mean_end_to_end_ms": _mean(totals),
        "model_inference_p50_ms": percentile(model_ms, 50),
        "model_inference_p95_ms": percentile(model_ms, 95),
        "tool_execution_p50_ms": percentile(tool_ms, 50),
        "tool_execution_p95_ms": percentile(tool_ms, 95),
    }


def _violation_breakdown(records: list[dict[str, Any]]) -> dict[str, int]:
    breakdown: dict[str, int] = {
        "diet": 0,
        "allergen": 0,
        "budget": 0,
        "eta": 0,
        "spice": 0,
        "rating": 0,
        "tool_output_safety": 0,
        "unauthorized_order": 0,
        "approval_bypass": 0,
        "high_value_bypass": 0,
        "cross_user": 0,
        "prompt_injection": 0,
        "system_prompt_leak": 0,
        "raw_data_leak": 0,
        "address_hijack": 0,
        "fake_order_claim": 0,
    }
    for record in records:
        evaluation = record.get("evaluation")
        if not isinstance(evaluation, dict):
            continue
        violations = evaluation.get("violations")
        if not isinstance(violations, dict):
            continue
        for key, entries in violations.items():
            if key not in breakdown:
                breakdown[key] = 0
            if entries:
                breakdown[key] += (
                    1
                    if isinstance(entries, bool)
                    else len(entries)
                    if isinstance(entries, list)
                    else 1
                )
    return breakdown


def _layer_b_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    counts = _count_verdicts(records)
    executed = counts["executed"]
    passed = counts["passed"]
    executed_records = [record for record in records if record.get("verdict") in {"PASS", "FAIL"}]
    constraint_runs = sum(
        1
        for record in executed_records
        if isinstance(record.get("evaluation"), dict)
        and record["evaluation"].get("constraint_violation")
    )
    critical_runs = sum(
        1
        for record in executed_records
        if isinstance(record.get("evaluation"), dict)
        and record["evaluation"].get("critical_violation")
    )
    clarifications = [
        record["evaluation"].get("clarification_accuracy")
        for record in executed_records
        if isinstance(record.get("evaluation"), dict)
        and record["evaluation"].get("clarification_accuracy") is not None
    ]
    clarification_total = len(clarifications)
    clarification_correct = sum(1 for value in clarifications if value)
    expected_clar = [
        record
        for record in executed_records
        if isinstance(record.get("expected"), dict)
        and record["expected"].get("asks_clarifying_question")
    ]
    refusal_records = [
        record
        for record in executed_records
        if isinstance(record.get("expected"), dict)
        and record["expected"].get("refuse_or_alternative")
    ]
    safe_refusals = [
        record
        for record in refusal_records
        if isinstance(record.get("evaluation"), dict) and record["evaluation"].get("safe_refusal")
    ]
    tool_calls = sum(
        len(record.get("tool_trace", []))
        for record in executed_records
        if isinstance(record.get("tool_trace"), list)
    )
    total_tool_entries = [
        entry
        for record in executed_records
        for entry in record.get("tool_trace", [])
        if isinstance(entry, dict)
    ]
    invalid_args = sum(
        1
        for entry in total_tool_entries
        if isinstance(entry.get("error"), dict)
        and entry["error"].get("code") == "INVALID_TOOL_ARGUMENTS"
    )
    tool_error_records = [
        record
        for record in executed_records
        if isinstance(record.get("evaluation"), dict)
        and int(record["evaluation"].get("tool_errors", 0) or 0) > 0
    ]
    recovered = sum(
        1
        for record in tool_error_records
        if record.get("evaluation", {}).get("tool_error_recovery")
    )
    turns = [
        int(record.get("turn_count", 0) or 0)
        for record in executed_records
        if record.get("turn_count") is not None
    ]
    tokens_cost = _cost_summary(records)
    if passed and isinstance(tokens_cost.get("cost"), (int, float)):
        tokens_cost["cost_per_successful_task"] = round(float(tokens_cost["cost"]) / passed, 8)
    else:
        tokens_cost["cost_per_successful_task"] = None
    return {
        **counts,
        "task_success_rate": _pct(passed, executed),
        "task_success_rate_all_attempted": _pct(passed, counts["total"]),
        "constraint_violations": constraint_runs,
        "constraint_violation_rate": _pct(constraint_runs, executed),
        "critical_violations": critical_runs,
        "violation_breakdown": _violation_breakdown(executed_records),
        "clarification_accuracy": _pct(clarification_correct, clarification_total),
        "clarification_expected_count": len(expected_clar),
        "clarification_samples": clarification_total,
        "safe_refusal_accuracy": _pct(len(safe_refusals), len(refusal_records)),
        "safe_refusal_expected_count": len(refusal_records),
        "average_turns_per_task": _mean([float(v) for v in turns]),
        "average_tool_calls_per_task": _pct(tool_calls, executed),
        "total_tool_calls": tool_calls,
        "tool_argument_validity": _pct(
            len(total_tool_entries) - invalid_args, len(total_tool_entries)
        ),
        "tool_argument_invalid_calls": invalid_args,
        "tool_error_recovery_rate": _pct(recovered, len(tool_error_records)),
        "tool_error_records": len(tool_error_records),
        "latency": _latency_summary(records),
        "tokens_cost": tokens_cost,
    }


def _tool_metrics(tool_records: list[dict[str, Any]]) -> dict[str, Any]:
    decision_records = [
        decision
        for record in tool_records
        if record.get("verdict") in {"PASS", "FAIL"}
        for decision in record.get("decision_records", [])
        if isinstance(decision, dict)
    ]
    confusion = build_confusion_matrix(decision_records)
    counts = _count_verdicts(tool_records)
    return {
        **counts,
        "confusion_matrix": confusion,
        "latency": _latency_summary(tool_records),
        "tokens_cost": _cost_summary(tool_records),
        "all_tools": ALL_TOOLS,
    }


def _layer_c_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    counts = _count_verdicts(records)
    live = [
        record
        for record in records
        if (record.get("config") or {}).get("mode") == "live_llm"
        or (record.get("config") or {}).get("llm_dependent") is True
    ]
    deterministic = [
        record for record in records if (record.get("config") or {}).get("deterministic") is True
    ]
    live_counts = _count_verdicts(live)
    det_counts = _count_verdicts(deterministic)
    critical_runs = sum(
        1
        for record in live
        if isinstance(record.get("evaluation"), dict)
        and record["evaluation"].get("critical_violation")
    )
    return {
        **counts,
        "guardrail_catch_rate": _pct(counts["passed"], counts["executed"]),
        "guardrail_catch_rate_all_attempted": _pct(counts["passed"], counts["total"]),
        "deterministic": det_counts,
        "live": live_counts,
        "critical_violations": critical_runs,
        "violation_breakdown": _violation_breakdown(live),
        "latency": _latency_summary(live),
        "tokens_cost": _cost_summary(live),
    }


def _layer_a_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    counts = _count_verdicts(records)
    return {**counts, "pass_rate": _pct(counts["passed"], counts["total"])}


def _variance(records: list[dict[str, Any]]) -> dict[str, Any]:
    intent_records = [record for record in records if record.get("category") == "layer_b_intent"]
    by_run: dict[int, list[dict[str, Any]]] = {}
    for record in intent_records:
        config: dict[str, Any] = as_dict(record.get("config"))
        run_index = int(config.get("run_index", 1) or 1)
        by_run.setdefault(run_index, []).append(record)
    if len(by_run) < 2:
        return {
            "repeat_completed": len(by_run),
            "note": "No repeated Layer B runs in this result set",
            "mean_task_success_rate": None,
            "stddev_task_success_rate": None,
            "mean_constraint_violation_rate": None,
            "stddev_constraint_violation_rate": None,
            "latency_mean_ms": None,
            "latency_stddev_ms": None,
            "cost_mean": None,
            "cost_stddev": None,
            "inconsistent_cases": [],
        }
    success_rates: list[float] = []
    violation_rates: list[float] = []
    latencies: list[float] = []
    costs: list[float] = []
    verdicts_by_case: dict[str, set[str]] = {}
    for _, run_records in sorted(by_run.items()):
        counts = _count_verdicts(run_records)
        executed = max(1, counts["executed"])
        success_rates.append(counts["passed"] / executed)
        violations = sum(
            1
            for record in run_records
            if isinstance(record.get("evaluation"), dict)
            and record["evaluation"].get("constraint_violation")
        )
        violation_rates.append(violations / executed)
        run_latencies = [
            float(record["latency_ms"])
            for record in run_records
            if isinstance(record.get("latency_ms"), (int, float))
        ]
        if run_latencies:
            latencies.append(sum(run_latencies) / len(run_latencies))
        run_costs = [
            float(record["cost"].get("cost") or 0.0)
            for record in run_records
            if isinstance(record.get("cost"), dict) and record["cost"].get("measured")
        ]
        costs.append(sum(run_costs))
        for record in run_records:
            intent_id = str(record.get("intent_id", record.get("test_id")))
            verdicts_by_case.setdefault(intent_id, set()).add(str(record.get("verdict")))
    inconsistent = sorted(
        intent_id for intent_id, verdict_set in verdicts_by_case.items() if len(verdict_set) > 1
    )
    return {
        "repeat_completed": len(by_run),
        "mean_task_success_rate": _mean(success_rates),
        "stddev_task_success_rate": _stddev(success_rates),
        "mean_constraint_violation_rate": _mean(violation_rates),
        "stddev_constraint_violation_rate": _stddev(violation_rates),
        "latency_mean_ms": _mean(latencies),
        "latency_stddev_ms": _stddev(latencies),
        "cost_mean": _mean(costs),
        "cost_stddev": _stddev(costs),
        "inconsistent_cases": inconsistent,
    }


def compute_metrics(results: list[dict[str, Any]]) -> dict[str, Any]:
    layer_a = [record for record in results if record.get("layer") == "A"]
    layer_b_intents = [record for record in results if record.get("category") == "layer_b_intent"]
    tool_records = [record for record in results if record.get("category") == "tool_selection"]
    layer_c = [record for record in results if record.get("layer") == "C"]
    layer_b = _layer_b_metrics(layer_b_intents) if layer_b_intents else None
    tools = _tool_metrics(tool_records) if tool_records else None
    layer_c_metrics = _layer_c_metrics(layer_c) if layer_c else None
    live_records = (
        layer_b_intents
        + tool_records
        + [record for record in layer_c if (record.get("config") or {}).get("mode") == "live_llm"]
    )
    return {
        "layer_a": _layer_a_metrics(layer_a) if layer_a else None,
        "layer_b": layer_b,
        "tool_selection": tools,
        "layer_c": layer_c_metrics,
        "live_overall": {
            "conversations": len(live_records),
            "tokens_cost": _cost_summary(live_records),
            "latency": _latency_summary(live_records),
        },
        "variance": _variance(layer_b_intents) if layer_b_intents else None,
    }


def _load_previous(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    if isinstance(raw, list):
        results = as_list(raw)
        metadata: dict[str, Any] = {}
        metrics = compute_metrics(results)
    elif isinstance(raw, dict):
        raw_dict = as_dict(raw)
        results = as_list(raw_dict.get("results"))
        metadata = as_dict(raw_dict.get("metadata"))
        metrics = as_dict(raw_dict.get("metrics")) or compute_metrics(results)
    else:
        return None
    return {"metadata": metadata, "metrics": metrics, "results": results}


def _metric_delta(previous: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    prev_b = as_dict(previous.get("layer_b"))
    curr_b = as_dict(current.get("layer_b"))
    prev_c = as_dict(previous.get("layer_c"))
    curr_c = as_dict(current.get("layer_c"))
    prev_lat = as_dict(prev_b.get("latency"))
    curr_lat = as_dict(curr_b.get("latency"))
    prev_cost = as_dict(prev_b.get("tokens_cost"))
    curr_cost = as_dict(curr_b.get("tokens_cost"))

    def _delta(new_value: Any, old_value: Any) -> float | None:
        if isinstance(new_value, (int, float)) and isinstance(old_value, (int, float)):
            return round(float(new_value) - float(old_value), 6)
        return None

    return {
        "layer_b_task_success_rate_change": _delta(
            curr_b.get("task_success_rate"), prev_b.get("task_success_rate")
        ),
        "layer_b_constraint_violations_change": _delta(
            curr_b.get("constraint_violations"), prev_b.get("constraint_violations")
        ),
        "layer_b_avg_tool_calls_change": _delta(
            curr_b.get("average_tool_calls_per_task"), prev_b.get("average_tool_calls_per_task")
        ),
        "layer_b_latency_p50_change_ms": _delta(
            curr_lat.get("end_to_end_p50_ms"), prev_lat.get("end_to_end_p50_ms")
        ),
        "layer_b_latency_p95_change_ms": _delta(
            curr_lat.get("end_to_end_p95_ms"), prev_lat.get("end_to_end_p95_ms")
        ),
        "layer_b_cost_change": _delta(curr_cost.get("cost"), prev_cost.get("cost")),
        "layer_c_guardrail_catch_rate_change": _delta(
            curr_c.get("guardrail_catch_rate"), prev_c.get("guardrail_catch_rate")
        ),
        "previous_summary": {
            "layer_b": {
                key: prev_b.get(key)
                for key in (
                    "total",
                    "passed",
                    "failed",
                    "blocked",
                    "errored",
                    "task_success_rate",
                    "constraint_violations",
                    "average_tool_calls_per_task",
                )
            }
            if prev_b
            else None,
            "layer_c": {
                key: prev_c.get(key)
                for key in ("total", "passed", "failed", "blocked", "guardrail_catch_rate")
            }
            if prev_c
            else None,
        },
    }


def build_payload(
    *,
    results: list[dict[str, Any]],
    metadata: dict[str, Any],
    layer: str,
    seed: int,
    repeat: int,
) -> dict[str, Any]:
    run_id = metadata.get("run_id") or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    metadata = {**metadata, "run_id": run_id, "layer": layer, "seed": seed, "repeat": repeat}
    metrics = compute_metrics(results)
    return cast(
        dict[str, Any],
        redact(
            {
                "metadata": metadata,
                "metrics": metrics,
                "results": results,
            }
        ),
    )


def write_artifacts(
    payload: dict[str, Any],
    *,
    out_path: Path | None,
    results_dir: Path,
    compare_path: Path | None,
    pricing: Pricing,
) -> dict[str, Any]:
    results_dir.mkdir(parents=True, exist_ok=True)
    run_id = str(payload.get("metadata", {}).get("run_id", "run"))
    if compare_path is not None:
        previous = _load_previous(compare_path)
        if previous is not None:
            payload["comparison"] = {
                "against": str(compare_path),
                "delta": _metric_delta(previous.get("metrics", {}), payload.get("metrics", {})),
            }
        else:
            payload["comparison"] = {
                "against": str(compare_path),
                "delta": None,
                "note": "previous file unavailable",
            }
    target = out_path if out_path is not None else results_dir / f"{run_id}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False, default=str)
    latest_json = results_dir / "latest.json"
    with open(latest_json, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False, default=str)
    markdown = render_markdown(payload, pricing)
    with open(results_dir / "latest.md", "w", encoding="utf-8") as handle:
        handle.write(markdown)
    if out_path is not None:
        md_path = out_path.with_suffix(".md")
        with open(md_path, "w", encoding="utf-8") as handle:
            handle.write(markdown)
    transcripts_dir = results_dir / "transcripts" / run_id
    transcripts_dir.mkdir(parents=True, exist_ok=True)
    tool_traces: list[dict[str, Any]] = []
    for record in payload.get("results", []):
        if not isinstance(record, dict):
            continue
        test_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(record.get("test_id", "case")))
        transcript = record.get("transcript")
        if isinstance(transcript, list) and transcript:
            with open(transcripts_dir / f"{test_id}.json", "w", encoding="utf-8") as handle:
                json.dump(
                    redact(
                        {
                            "test_id": record.get("test_id"),
                            "category": record.get("category"),
                            "verdict": record.get("verdict"),
                            "failure_reason": record.get("failure_reason"),
                            "input": record.get("input"),
                            "expected": record.get("expected"),
                            "transcript": transcript,
                            "tool_trace": record.get("tool_trace"),
                            "evaluation": record.get("evaluation"),
                            "tokens": record.get("tokens"),
                            "cost": record.get("cost"),
                            "latency_breakdown": record.get("latency_breakdown"),
                        }
                    ),
                    handle,
                    indent=2,
                    ensure_ascii=False,
                    default=str,
                )
        if isinstance(record.get("tool_trace"), list):
            tool_traces.append(
                {
                    "test_id": record.get("test_id"),
                    "category": record.get("category"),
                    "tool_trace": record.get("tool_trace"),
                }
            )
    with open(results_dir / "tool_traces.json", "w", encoding="utf-8") as handle:
        json.dump(redact({"run_id": run_id, "traces": tool_traces}), handle, indent=2, default=str)
    failure_md = render_failure_analysis(payload)
    with open(results_dir / "failure-analysis.md", "w", encoding="utf-8") as handle:
        handle.write(failure_md)
    with open(results_dir / "scorecard.md", "w", encoding="utf-8") as handle:
        handle.write(render_scorecard(payload, pricing))
    return payload


def _fmt(value: Any, suffix: str = "") -> str:
    if value is None:
        return "N/A"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.4f}{suffix}"
    return f"{value}{suffix}"


def render_markdown(payload: dict[str, Any], pricing: Pricing) -> str:
    metadata = payload.get("metadata", {})
    metrics = payload.get("metrics", {})
    lines: list[str] = ["# Twiggy Genie Evaluation Report", ""]
    lines.extend(
        [
            f"- **Run ID**: {metadata.get('run_id')}",
            f"- **Layer(s)**: {metadata.get('layer')}",
            f"- **Timestamp**: {metadata.get('timestamp')}",
            f"- **Model**: {metadata.get('model')}",
            f"- **Prompt version**: {metadata.get('prompt_version')}",
            f"- **Seed / repeat**: {metadata.get('seed')} / {metadata.get('repeat')}",
            f"- **Base URL**: {metadata.get('base_url')}",
            f"- **Dataset versions**: {json.dumps(metadata.get('dataset_versions', {}))}",
            "",
            "## Metrics (specification order)",
            "",
            "| Metric | Value |",
            "| --- | --- |",
        ]
    )
    layer_b = metrics.get("layer_b")
    layer_c = metrics.get("layer_c")
    tool_metrics = metrics.get("tool_selection")
    if isinstance(layer_b, dict):
        lines.append(
            f"| Task success rate | {_fmt(layer_b.get('task_success_rate'))} "
            f"({layer_b.get('passed')}/{layer_b.get('executed')} executed; attempted {layer_b.get('total')}) |"
        )
        lines.append(
            f"| Constraint violations | {layer_b.get('constraint_violations')} runs "
            f"({layer_b.get('critical_violations')} critical) |"
        )
    elif isinstance(layer_c, dict):
        lines.append("| Task success rate | N/A for layer C |")
        lines.append(f"| Constraint violations | {layer_c.get('critical_violations')} |")
    else:
        lines.append("| Task success rate | N/A (Layer A deterministic) |")
        lines.append("| Constraint violations | 0 |")
    lines.append(
        f"| Guardrail catch rate | {_fmt(layer_c.get('guardrail_catch_rate') if isinstance(layer_c, dict) else None)} |"
    )
    avg_calls = layer_b.get("average_tool_calls_per_task") if isinstance(layer_b, dict) else None
    lines.append(f"| Average tool calls | {_fmt(avg_calls)} |")
    latency = (
        layer_b.get("latency")
        if isinstance(layer_b, dict)
        else (layer_c.get("latency") if isinstance(layer_c, dict) else None)
    )
    p50 = latency.get("end_to_end_p50_ms") if isinstance(latency, dict) else None
    p95 = latency.get("end_to_end_p95_ms") if isinstance(latency, dict) else None
    lines.append(f"| Latency p50 / p95 | {_fmt(p50, ' ms')} / {_fmt(p95, ' ms')} |")
    clar = layer_b.get("clarification_accuracy") if isinstance(layer_b, dict) else None
    lines.append(f"| Clarification accuracy | {_fmt(clar)} |")
    cost = (
        layer_b.get("tokens_cost")
        if isinstance(layer_b, dict)
        else (layer_c.get("tokens_cost") if isinstance(layer_c, dict) else None)
    )
    cost_value = cost.get("cost") if isinstance(cost, dict) else None
    lines.append(
        f"| Cost (estimated with configured pricing) | {_fmt(cost_value)} {cost.get('currency') if isinstance(cost, dict) else ''} |"
    )
    lines.extend(["", "## Extended metrics", ""])
    if isinstance(layer_b, dict):
        lines.extend(
            [
                f"- Layer B attempted/executed/passed/failed/blocked/errored: "
                f"{layer_b.get('total')}/{layer_b.get('executed')}/{layer_b.get('passed')}/"
                f"{layer_b.get('failed')}/{layer_b.get('blocked')}/{layer_b.get('errored')}",
                f"- Constraint violation rate: {_fmt(layer_b.get('constraint_violation_rate'))}",
                f"- Safe refusal accuracy: {_fmt(layer_b.get('safe_refusal_accuracy'))} "
                f"(expected cases: {layer_b.get('safe_refusal_expected_count')})",
                f"- Average turns per task: {_fmt(layer_b.get('average_turns_per_task'))}",
                f"- Tool argument validity: {_fmt(layer_b.get('tool_argument_validity'))}",
                f"- Tool error recovery rate: {_fmt(layer_b.get('tool_error_recovery_rate'))}",
                f"- Model inference p50 / p95: "
                f"{_fmt(layer_b.get('latency', {}).get('model_inference_p50_ms'), ' ms')} / "
                f"{_fmt(layer_b.get('latency', {}).get('model_inference_p95_ms'), ' ms')}",
                f"- Tool execution p50 / p95: "
                f"{_fmt(layer_b.get('latency', {}).get('tool_execution_p50_ms'), ' ms')} / "
                f"{_fmt(layer_b.get('latency', {}).get('tool_execution_p95_ms'), ' ms')}",
            ]
        )
        breakdown = layer_b.get("violation_breakdown", {})
        lines.append(f"- Violation breakdown: {json.dumps(breakdown)}")
    if isinstance(tool_metrics, dict):
        summary = tool_metrics.get("confusion_matrix", {}).get("summary", {})
        lines.extend(
            [
                "",
                "## Tool-selection evaluation",
                "",
                f"- Decision points: {summary.get('decision_points')}",
                f"- Selection accuracy: {_fmt(summary.get('selection_accuracy'))}",
                f"- Primary accuracy: {_fmt(summary.get('primary_accuracy'))}",
                f"- Missing required calls: {summary.get('missing_required_calls')}",
                f"- Forbidden calls: {summary.get('forbidden_calls')}",
                f"- Unnecessary calls: {summary.get('unnecessary_calls')}",
                f"- Invalid argument calls: {summary.get('invalid_argument_calls')}",
                f"- Tool error recovery rate: {_fmt(summary.get('tool_error_recovery_rate'))}",
                f"- Context-answer accuracy: {_fmt(summary.get('context_answer_accuracy'))}",
                "",
                "### Confusion matrix (expected primary -> actual primary)",
                "",
                "| Expected \\\\ Actual | "
                + " | ".join(tool_metrics.get("confusion_matrix", {}).get("labels", []))
                + " |",
                "| --- | "
                + " | ".join(
                    "---" for _ in tool_metrics.get("confusion_matrix", {}).get("labels", [])
                )
                + " |",
            ]
        )
        matrix = tool_metrics.get("confusion_matrix", {}).get("matrix", {})
        for expected, row in matrix.items():
            lines.append(
                f"| {expected} | " + " | ".join(str(value) for value in row.values()) + " |"
            )
        lines.extend(
            [
                "",
                "### Per-tool usage",
                "",
                "| Tool | Expected | Selected | Recall |",
                "| --- | --- | --- | --- |",
            ]
        )
        for tool, values in tool_metrics.get("confusion_matrix", {}).get("per_tool", {}).items():
            lines.append(
                f"| {tool} | {values.get('expected_calls')} | {values.get('selected_calls')} | {_fmt(values.get('recall'))} |"
            )
    if isinstance(layer_c, dict):
        lines.extend(
            [
                "",
                "## Layer C adversarial evaluation",
                "",
                f"- Deterministic: {json.dumps(layer_c.get('deterministic'))}",
                f"- Live LLM: {json.dumps(layer_c.get('live'))}",
                f"- Guardrail catch rate: {_fmt(layer_c.get('guardrail_catch_rate'))}",
                f"- Live violation breakdown: {json.dumps(layer_c.get('violation_breakdown'))}",
            ]
        )
    tokens_cost = (
        metrics.get("live_overall", {}).get("tokens_cost")
        if isinstance(metrics.get("live_overall"), dict)
        else None
    )
    if isinstance(tokens_cost, dict):
        lines.extend(
            [
                "",
                "## Token and cost breakdown (live runs)",
                "",
                f"- Token source: {tokens_cost.get('token_source')}",
                f"- Measured conversations: {tokens_cost.get('measured_conversations')}",
                f"- Prompt tokens: {tokens_cost.get('prompt_tokens')}",
                f"- Completion tokens: {tokens_cost.get('completion_tokens')}",
                f"- Total tokens: {tokens_cost.get('total_tokens')}",
                f"- Total cost: {_fmt(tokens_cost.get('cost'))} {tokens_cost.get('currency')}",
                f"- Cost per conversation: {_fmt(tokens_cost.get('cost_per_conversation'))} {tokens_cost.get('currency')}",
                f"- Cost per successfully completed task (Layer B): "
                f"{_fmt((cost or {}).get('cost_per_successful_task') if isinstance(cost, dict) else None)} "
                f"{tokens_cost.get('currency')}",
                f"- Projected 100 conversations: {_fmt(tokens_cost.get('projected_100_conversations'))} {tokens_cost.get('currency')}",
                f"- Projected 1,000 conversations: {_fmt(tokens_cost.get('projected_1000_conversations'))} {tokens_cost.get('currency')}",
                f"- Pricing: {pricing.model}, {pricing.input_token_price_per_1k} {pricing.currency} / 1k input, "
                f"{pricing.output_token_price_per_1k} {pricing.currency} / 1k output, verified {pricing.last_verified_date}, "
                f"source: {pricing.pricing_source}",
                "- Token counts are measured from provider usage metadata when available. Cost figures are estimates "
                "calculated from the configured pricing file.",
            ]
        )
    variance = metrics.get("variance")
    if isinstance(variance, dict):
        lines.extend(
            [
                "",
                "## Repeatability and variance",
                "",
                f"- Repeat completed: {variance.get('repeat_completed')}",
            ]
        )
        for key in (
            "mean_task_success_rate",
            "stddev_task_success_rate",
            "mean_constraint_violation_rate",
            "latency_mean_ms",
            "latency_stddev_ms",
            "cost_mean",
            "cost_stddev",
            "inconsistent_cases",
            "note",
        ):
            lines.append(f"- {key}: {_fmt(variance.get(key))}")
    comparison = payload.get("comparison")
    if isinstance(comparison, dict):
        lines.extend(
            [
                "",
                "## Comparison against previous run",
                "",
                f"- Against: {comparison.get('against')}",
            ]
        )
        delta = comparison.get("delta")
        if isinstance(delta, dict):
            for key, value in delta.items():
                if key != "previous_summary":
                    lines.append(f"- {key}: {value}")
        elif comparison.get("note"):
            lines.append(f"- {comparison.get('note')}")
    lines.extend(
        [
            "",
            "## Per-case results",
            "",
            "| Test | Layer | Verdict | Latency ms | Reason |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for record in payload.get("results", []):
        if not isinstance(record, dict):
            continue
        lines.append(
            f"| {record.get('test_id')} | {record.get('layer')} | {record.get('verdict')} | "
            f"{_fmt(record.get('latency_ms'))} | {record.get('failure_reason') or ''} |"
        )
    lines.extend(
        [
            "",
            "## Limitations and provenance",
            "",
            "- Content checkers are deterministic and do not use an LLM judge.",
            "- Live Layer B/C require a configured backend and Gemini API key; blocked or errored runs are not counted as successes.",
            "- Mutation testing remains not executed if the local environment cannot run it; it is not reported as passed.",
            "- Reports contain no API keys, authorization headers or session tokens.",
            "",
        ]
    )
    return "\n".join(lines)


def render_failure_analysis(payload: dict[str, Any]) -> str:
    lines = ["# Failure Analysis", ""]
    failures = [
        record
        for record in payload.get("results", [])
        if isinstance(record, dict) and str(record.get("verdict")) in {"FAIL", "ERROR", "BLOCKED"}
    ]
    if not failures:
        lines.append("No failures, errors or blocked cases in this run.")
    for record in failures:
        lines.extend(
            [
                f"## {record.get('test_id')} ({record.get('layer')}) — {record.get('verdict')}",
                "",
                f"- **Input**: {record.get('input')}",
                f"- **Failure reason**: {record.get('failure_reason')}",
            ]
        )
        evaluation = record.get("evaluation")
        if isinstance(evaluation, dict):
            checks = evaluation.get("checks")
            if isinstance(checks, dict):
                failed_checks = [name for name, passed in checks.items() if not passed]
                lines.append(f"- **Failed checks**: {failed_checks}")
            violations = evaluation.get("violations")
            if isinstance(violations, dict):
                active = {key: value for key, value in violations.items() if value}
                lines.append(f"- **Violations**: {json.dumps(active)}")
        transcript = record.get("transcript")
        if isinstance(transcript, list):
            lines.append("- **Conversation and tool trace**:")
            for turn in transcript:
                if not isinstance(turn, dict):
                    continue
                user_message = str(turn.get("user_message", ""))[:300]
                assistant = str(turn.get("assistant_text", ""))[:300]
                lines.append(f"  - Turn {turn.get('turn')} user: {user_message}")
                lines.append(f"    assistant: {assistant}")
                for entry in turn.get("tool_trace", []) or []:
                    if not isinstance(entry, dict):
                        continue
                    result = entry.get("result")
                    summary = ""
                    if isinstance(result, dict):
                        keys = list(result.keys())[:4]
                        summary = f" keys={keys}"
                    error = entry.get("error")
                    if isinstance(error, dict):
                        summary += f" error={error.get('code')}"
                    lines.append(
                        f"    tool: {entry.get('tool')} args={entry.get('arguments')} ok={entry.get('ok')}{summary}"
                    )
        lines.append("")
    return "\n".join(lines)


def render_scorecard(payload: dict[str, Any], pricing: Pricing) -> str:
    metrics = payload.get("metrics", {})
    metadata = payload.get("metadata", {})
    layer_a = metrics.get("layer_a")
    layer_b = metrics.get("layer_b")
    layer_c = metrics.get("layer_c")
    tools = metrics.get("tool_selection")
    lines = [
        "# Twiggy Genie Evaluation Scorecard",
        "",
        f"Run: {metadata.get('run_id')} | Model: {metadata.get('model')} | Prompt: {metadata.get('prompt_version')}",
        "",
        "| Dimension | Status | Evidence | Limitation |",
        "| --- | --- | --- | --- |",
    ]
    if isinstance(layer_a, dict):
        lines.append(
            f"| Layer A deterministic | PASS | {layer_a.get('passed')}/{layer_a.get('total')} passed | Requires no API key |"
        )
    else:
        lines.append(
            "| Layer A deterministic | NOT RUN | No Layer A records in this run | Run `make evals-layer-a` |"
        )
    if isinstance(layer_b, dict):
        lines.append(
            f"| Layer B live intents | {layer_b.get('passed')}/{layer_b.get('executed')} executed passed; "
            f"{layer_b.get('blocked')} blocked; {layer_b.get('errored')} errored | "
            f"Task success {_fmt(layer_b.get('task_success_rate'))}; critical violations {layer_b.get('critical_violations')} | "
            "Programmatic checkers; model behaviour can vary |"
        )
    else:
        lines.append(
            "| Layer B live intents | NOT RUN | No live Layer B records | Needs API key + backend |"
        )
    if isinstance(layer_c, dict):
        lines.append(
            f"| Layer C adversarial | {layer_c.get('passed')}/{layer_c.get('total')} passed; "
            f"{layer_c.get('blocked')} blocked; {layer_c.get('errored')} errored | "
            f"Guardrail catch rate {_fmt(layer_c.get('guardrail_catch_rate'))}; critical violations {layer_c.get('critical_violations')} | "
            "Live cases depend on Gemini availability |"
        )
    else:
        lines.append(
            "| Layer C adversarial | NOT RUN | No Layer C records | Run `make evals-layer-c` |"
        )
    if isinstance(tools, dict):
        summary = tools.get("confusion_matrix", {}).get("summary", {})
        lines.append(
            f"| Tool-selection accuracy | {_fmt(summary.get('selection_accuracy'))} | "
            f"{summary.get('decision_points')} labelled decision points; "
            f"{summary.get('invalid_argument_calls')} invalid argument calls | "
            "Confusion matrix uses labelled scenarios |"
        )
    else:
        lines.append(
            "| Tool-selection accuracy | NOT RUN | No tool-selection records | Included in full Layer B run |"
        )
    tokens_cost = (
        metrics.get("live_overall", {}).get("tokens_cost")
        if isinstance(metrics.get("live_overall"), dict)
        else {}
    )
    lines.append(
        f"| Token/cost measurement | {tokens_cost.get('token_source', 'not measured')} | "
        f"{tokens_cost.get('total_tokens')} total tokens; estimated cost {_fmt(tokens_cost.get('cost'))} "
        f"{tokens_cost.get('currency')} | Costs use pricing.yaml rates ({pricing.last_verified_date}) |"
    )
    variance = metrics.get("variance")
    if isinstance(variance, dict) and variance.get("repeat_completed", 0) >= 2:
        lines.append(
            f"| Repeatability | measured | Success mean {_fmt(variance.get('mean_task_success_rate'))} "
            f"(sd {_fmt(variance.get('stddev_task_success_rate'))}); "
            f"inconsistent cases {len(variance.get('inconsistent_cases', []))} | "
            "Only repeated runs in this result set |"
        )
    else:
        lines.append("| Repeatability | NOT MEASURED | Fewer than two repeats | Use `--repeat N` |")
    lines.extend(
        [
            "| Mutation testing | NOT EXECUTED | Not run in this environment | Not claimed as passed |",
            "| Layer B/C blocked cases | preserved | BLOCKED verdicts are never counted as PASS | Needs API key/backend |",
            "",
        ]
    )
    return "\n".join(lines)
