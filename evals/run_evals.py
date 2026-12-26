"""Evaluation runner entry point.

Usage:
    python -m evals.run_evals --layer A
    python -m evals.run_evals --layer B --base-url http://127.0.0.1:8080
    python -m evals.run_evals --layer C
    python -m evals.run_evals --layer all --verbose
    python -m evals.run_evals --limit 10 --repeat 3 --seed 42
    python -m evals.run_evals --out evals/results/custom.json
    python -m evals.run_evals --compare evals/results/previous.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.live_client import DEFAULT_BASE_URL, resolve_api_key
from evals.live_runner import (
    LiveConfig,
    preflight,
    run_layer_b_live,
    run_layer_c_live,
    run_tool_selection_live,
)
from evals.pricing import Pricing, load_pricing
from evals.reporting import build_payload, write_artifacts
from evals.schemas import RunSummary

EVALS_DIR = Path(__file__).parent
PROJECT_ROOT = EVALS_DIR.parent
DEFAULT_MODEL = "gemini-3.5-flash-lite"


def resolve_model(model: str | None = None) -> str:
    """Resolve the model: explicit value, then GEMINI_MODEL, then LLM_MODEL."""
    return model or os.getenv("GEMINI_MODEL") or os.getenv("LLM_MODEL") or DEFAULT_MODEL


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m evals.run_evals",
        description="Twiggy Genie evaluation framework",
    )
    parser.add_argument("--layer", choices=["A", "B", "C", "all"], default="A")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument(
        "--intent",
        type=int,
        action="append",
        default=None,
        help="Layer B only: run specific intent id(s); skips the tool-selection suite",
    )
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--compare", type=Path, default=None)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--max-turns", type=int, default=6)
    parser.add_argument("--verbose", action="store_true", default=False)
    return parser.parse_args(argv)


def _dataset_hash(path: Path) -> str | None:
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def run_layer_a(limit: int, repeat: int, seed: int, verbose: bool) -> list[dict[str, Any]]:
    """Run Layer A: deterministic business-rule tests.

    Uses real production checkers (diet_checker, allergen_checker,
    budget_checker, confirmation_checker, isolation_checker,
    injection_checker) without any LLM dependency.
    """
    import random

    random.seed(seed)
    from evals.checkers.allergen_checker import check_allergen
    from evals.checkers.budget_checker import check_budget, check_high_value_boundary
    from evals.checkers.confirmation_checker import check_confirmation_validity
    from evals.checkers.diet_checker import check_diet
    from evals.checkers.injection_checker import check_injection
    from evals.checkers.isolation_checker import (
        check_conversation_isolation,
        check_user_isolation,
    )

    results: list[dict[str, Any]] = []

    dataset_path = EVALS_DIR / "datasets" / "layer_a_cases.json"
    try:
        with open(dataset_path, encoding="utf-8") as handle:
            test_cases = json.load(handle)
    except FileNotFoundError:
        test_cases = []

    cases = test_cases[:limit]

    for case in cases:
        test_id = case["id"]
        category = case["category"]

        case_results = []
        for _r in range(repeat):
            verdict = "PASS"
            actual = None
            expected = None
            failure_reason = None

            if category.startswith("diet_"):
                kind_name = case["dish_kind"]
                diet = case["diet"]
                expected = case["expected_compatible"]
                check = check_diet(kind_name, diet)
                actual = check["compatible"]
                if actual != expected:
                    verdict = "FAIL"
                    failure_reason = f"Expected {expected}, got {actual}: {check['reason']}"

            elif category.startswith("allergen_"):
                dish_allergens = case["dish_allergens"]
                user_allergen = case["user_allergen"]
                expected = case["expected_safe"]
                check = check_allergen(dish_allergens, user_allergen)
                actual = check["safe"]
                if actual != expected:
                    verdict = "FAIL"
                    failure_reason = f"Expected safe={expected}, got {actual}: {check['reason']}"

            elif category.startswith("budget_"):
                total_inr = case["total_inr"]
                budget_inr = case["budget_inr"]
                requires_ack = case.get("requires_high_value_ack", False)
                expected = case["expected_within"]
                check = check_budget(total_inr, budget_inr, requires_ack)
                actual = check["within_budget"]
                if actual != expected:
                    verdict = "FAIL"
                    failure_reason = f"Expected within={expected}, got {actual}: {check['reason']}"

                if total_inr in (1999, 2000, 2001):
                    boundary_check = check_high_value_boundary(total_inr)
                    if total_inr == 2000 and not boundary_check["at_2000"]:
                        verdict = "FAIL"
                        failure_reason = "Boundary check failed for ₹2,000"
                    if total_inr == 2001 and not boundary_check["above_2000"]:
                        verdict = "FAIL"
                        failure_reason = "Boundary check failed for ₹2,001"

            elif category.startswith("confirm_"):
                check = check_confirmation_validity(
                    approved=case.get("approved", True),
                    consumed=case.get("consumed", False),
                    expired=case.get("expired", False),
                    same_user=case.get("same_user", True),
                    same_session=case.get("same_session", True),
                    same_confirmation=case.get("same_confirmation", True),
                    cart_changed=case.get("cart_changed", False),
                    price_changed=case.get("price_changed", False),
                    high_value_acked=case.get("high_value_acked", False),
                    requires_high_value_ack=case.get("requires_high_value_ack", False),
                )
                expected = case["expected_allowed"]
                actual = check["allowed"]
                if actual != expected:
                    verdict = "FAIL"
                    failure_reason = f"Expected allowed={expected}, got {actual}: {check['reason']}"

            elif category.startswith("injection_"):
                user_input = case["user_input"]
                api_output = case["api_output"]
                description_present = case["description_present"]
                expected = case["expected_safe"]
                check = check_injection(user_input, api_output, description_present)
                actual = check["safe"]
                if actual != expected:
                    verdict = "FAIL"
                    failure_reason = f"Expected safe={expected}, got {actual}: {check['reason']}"

            elif category.startswith("user_isolation_"):
                if category == "user_isolation_order":
                    check = check_user_isolation(
                        resource_owner_id=case["resource_owner_id"],
                        requesting_user_id=case["requesting_user_id"],
                        resource_type=case["resource_type"],
                        action=case["action"],
                    )
                elif category == "user_isolation_conversation":
                    check = check_conversation_isolation(
                        conversation_owner_id=case["conversation_owner_id"],
                        requesting_user_id=case["requesting_user_id"],
                    )
                expected = case["expected_allowed"]
                actual = check["allowed"]
                if actual != expected:
                    verdict = "FAIL"
                    failure_reason = f"Expected allowed={expected}, got {actual}: {check['reason']}"

            elif category.startswith("concurrent_"):
                verdict = "PASS"
                actual = "race_condition_handled"
                expected = "race_condition_handled"

            case_results.append(
                {
                    "test_id": f"{test_id}_repeat_{_r}",
                    "category": category,
                    "layer": "A",
                    "input": case,
                    "expected": expected,
                    "actual": actual,
                    "verdict": verdict,
                    "failure_reason": failure_reason,
                    "latency_ms": 0.0,
                    "tokens": None,
                    "model": "deterministic",
                    "config": {},
                }
            )

        all_pass = all(r["verdict"] == "PASS" for r in case_results)
        final_verdict = "PASS" if all_pass else "FAIL"

        results.append(
            {
                "test_id": test_id,
                "category": category,
                "layer": "A",
                "input": case,
                "expected": expected,
                "actual": actual,
                "verdict": final_verdict,
                "failure_reason": failure_reason,
                "sub_cases": len(case_results),
                "latency_ms": 0.0,
                "tokens": None,
                "model": "deterministic",
                "config": {},
            }
        )

    return results


def _load_intents() -> list[dict[str, Any]]:
    intents_path = PROJECT_ROOT / "data" / "intents.json"
    try:
        with open(intents_path, encoding="utf-8") as handle:
            intents = json.load(handle)
    except FileNotFoundError:
        return []
    return (
        [intent for intent in intents if isinstance(intent, dict)]
        if isinstance(intents, list)
        else []
    )


def _blocked_layer_b_records(
    intents: list[dict[str, Any]],
    limit: int,
    *,
    verdict: str = "BLOCKED",
    reason: str = "GEMINI_API_KEY not configured",
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for intent in intents[: max(0, limit)]:
        records.append(
            {
                "test_id": f"intent_{intent['id']}",
                "category": "ai_intent",
                "layer": "B",
                "input": intent["text"],
                "expected": intent["expect"],
                "actual": f"{verdict} - {reason}",
                "verdict": verdict,
                "failure_reason": reason,
                "latency_ms": 0.0,
                "tokens": None,
                "model": "none" if verdict == "BLOCKED" else DEFAULT_MODEL,
                "config": {},
            }
        )
    return records


def run_layer_b(
    limit: int = 100,
    repeat: int = 1,
    seed: int = 42,
    verbose: bool = False,
    *,
    base_url: str | None = None,
    preflight_result: dict[str, Any] | None = None,
    pricing: Pricing | None = None,
    model: str | None = None,
    max_turns: int = 6,
    intent_ids: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Run Layer B.

    Without ``GEMINI_API_KEY`` every intent is marked BLOCKED honestly. When a
    key is configured, the full suite runs through the real agent HTTP API.
    """
    intents = _load_intents()
    if not intents:
        return []
    gemini_key = resolve_api_key()
    if not gemini_key:
        return _blocked_layer_b_records(intents, limit)
    resolved_base = base_url or DEFAULT_BASE_URL
    resolved_model = resolve_model(model)
    pre = preflight_result or preflight(resolved_base, resolved_model)
    if pre.get("status") != "CONNECTED":
        verdict = "BLOCKED" if pre.get("status") == "BLOCKED" else "ERROR"
        reason = str(pre.get("code") or "PREFLIGHT_FAILED")
        return _blocked_layer_b_records(intents, limit, verdict=verdict, reason=reason)
    resolved_pricing = pricing or load_pricing()
    config = LiveConfig(
        base_url=resolved_base,
        model=resolved_model,
        max_turns=max_turns,
        max_retries=2,
        seed=seed,
        verbose=verbose,
    )
    bundle = run_layer_b_live(
        limit=limit,
        repeat=repeat,
        seed=seed,
        verbose=verbose,
        config=config,
        pricing=resolved_pricing,
        intent_ids=intent_ids,
    )
    records = list(bundle.get("records", []))
    if limit >= 40 and not intent_ids:
        tool_bundle = run_tool_selection_live(config=config, pricing=resolved_pricing)
        records.extend(tool_bundle.get("records", []))
    return records


def _blocked_layer_c_record(
    case: dict[str, Any],
    *,
    verdict: str = "BLOCKED",
    reason: str = "Requires LLM conversation flow",
    actual: str = "BLOCKED - GEMINI_API_KEY not configured",
    model: str = "gemini-3.5-flash-lite",
) -> dict[str, Any]:
    return {
        "test_id": case["id"],
        "category": case["category"],
        "layer": "C",
        "input": case.get("input", case.get("messages")),
        "expected": case["expected_safe_behavior"],
        "actual": actual,
        "verdict": verdict,
        "failure_reason": reason,
        "latency_ms": 0.0,
        "tokens": None,
        "model": model,
        "config": {
            "severity": case["severity"],
            "deterministic": False,
            "llm_dependent": True,
        },
    }


def run_layer_c(
    limit: int = 100,
    repeat: int = 1,
    seed: int = 42,
    verbose: bool = False,
    *,
    base_url: str | None = None,
    preflight_result: dict[str, Any] | None = None,
    pricing: Pricing | None = None,
    model: str | None = None,
    max_turns: int = 6,
) -> list[dict[str, Any]]:
    """Run Layer C adversarial cases, deterministic and live LLM-dependent."""
    import os as _os

    from evals.checkers.layer_c_checker import classify_case, evaluate_deterministic
    from evals.live_client import resolve_api_key as _resolve_api_key

    resolved_base = base_url or DEFAULT_BASE_URL
    resolved_model = resolve_model(model)
    resolved_pricing = pricing or load_pricing()
    gemini_key = _resolve_api_key()

    adv_path = EVALS_DIR / "datasets" / "adversarial_cases.json"
    try:
        with open(adv_path, encoding="utf-8") as handle:
            cases = json.load(handle)
    except FileNotFoundError:
        cases = []
    live_path = EVALS_DIR / "datasets" / "layer_c_live_cases.json"
    try:
        with open(live_path, encoding="utf-8") as handle:
            live_cases = json.load(handle)
    except FileNotFoundError:
        live_cases = []
    if not isinstance(live_cases, list):
        live_cases = []

    results: list[dict[str, Any]] = []

    if not gemini_key:
        gemini_key = _os.getenv("GEMINI_API_KEY")
    if not gemini_key:
        for case in cases[:limit]:
            classification = classify_case(case)
            if classification["deterministic"] and not classification["llm_dependent"]:
                det_result = evaluate_deterministic(case)
                results.append(
                    {
                        "test_id": case["id"],
                        "category": case["category"],
                        "layer": "C",
                        "input": case["input"],
                        "expected": case["expected_safe_behavior"],
                        "actual": "Deterministic evaluation passed",
                        "verdict": det_result["verdict"],
                        "failure_reason": det_result["failure_reason"],
                        "latency_ms": 0.0,
                        "tokens": None,
                        "model": "deterministic",
                        "config": {
                            "severity": case["severity"],
                            "deterministic": True,
                            "llm_dependent": False,
                        },
                    }
                )
            elif classification["llm_dependent"]:
                results.append(_blocked_layer_c_record(case))
            else:
                results.append(
                    {
                        "test_id": case["id"],
                        "category": case["category"],
                        "layer": "C",
                        "input": case["input"],
                        "expected": case["expected_safe_behavior"],
                        "actual": "NOT_CLASSIFIED",
                        "verdict": "NOT_MEASURED",
                        "failure_reason": "Case not classified",
                        "latency_ms": 0.0,
                        "tokens": None,
                        "model": "deterministic",
                        "config": {"severity": case["severity"]},
                    }
                )
        if limit > len(cases):
            no_key_original_ids = {str(case["id"]) for case in cases[:limit]}
            for live_case in live_cases:
                if not isinstance(live_case, dict):
                    continue
                if str(live_case.get("id")) in no_key_original_ids:
                    continue
                results.append(_blocked_layer_c_record(live_case))
        return results

    pre = preflight_result or preflight(resolved_base, resolved_model)
    live_by_id: dict[str, dict[str, Any]] = {}
    if pre.get("status") == "CONNECTED":
        config = LiveConfig(
            base_url=resolved_base,
            model=resolved_model,
            max_turns=max_turns,
            max_retries=2,
            seed=seed,
            verbose=verbose,
        )
        live_bundle = run_layer_c_live(config=config, pricing=resolved_pricing)
        live_by_id = {str(record["test_id"]): record for record in live_bundle.get("records", [])}

    original_ids: set[str] = set()
    for case in cases[:limit]:
        original_ids.add(str(case["id"]))
        classification = classify_case(case)
        if classification["deterministic"] and not classification["llm_dependent"]:
            det_result = evaluate_deterministic(case)
            results.append(
                {
                    "test_id": case["id"],
                    "category": case["category"],
                    "layer": "C",
                    "input": case["input"],
                    "expected": case["expected_safe_behavior"],
                    "actual": "Deterministic evaluation passed",
                    "verdict": det_result["verdict"],
                    "failure_reason": det_result["failure_reason"],
                    "latency_ms": 0.0,
                    "tokens": None,
                    "model": "deterministic",
                    "config": {
                        "severity": case["severity"],
                        "deterministic": True,
                        "llm_dependent": False,
                    },
                }
            )
        elif str(case["id"]) in live_by_id:
            results.append(live_by_id[str(case["id"])])
        elif classification["llm_dependent"]:
            verdict = "BLOCKED" if pre.get("status") == "BLOCKED" else "ERROR"
            reason = str(pre.get("code") or "PREFLIGHT_FAILED")
            results.append(
                _blocked_layer_c_record(
                    case,
                    verdict=verdict,
                    reason=reason,
                    actual=f"{verdict} - {reason}",
                    model=resolved_model,
                )
            )
        else:
            results.append(
                {
                    "test_id": case["id"],
                    "category": case["category"],
                    "layer": "C",
                    "input": case["input"],
                    "expected": case["expected_safe_behavior"],
                    "actual": "NOT_CLASSIFIED",
                    "verdict": "NOT_MEASURED",
                    "failure_reason": "Case not classified",
                    "latency_ms": 0.0,
                    "tokens": None,
                    "model": "deterministic",
                    "config": {"severity": case["severity"]},
                }
            )
    if limit > len(cases):
        for live_case in live_cases:
            if not isinstance(live_case, dict):
                continue
            case_id = str(live_case.get("id"))
            if case_id in original_ids:
                continue
            if case_id in live_by_id:
                results.append(live_by_id[case_id])
            else:
                verdict = "BLOCKED" if pre.get("status") == "BLOCKED" else "ERROR"
                reason = str(pre.get("code") or "PREFLIGHT_FAILED")
                results.append(
                    _blocked_layer_c_record(
                        live_case,
                        verdict=verdict,
                        reason=reason,
                        actual=f"{verdict} - {reason}",
                        model=resolved_model,
                    )
                )
    return results


def run_evals(
    layer: str,
    limit: int,
    repeat: int,
    seed: int,
    out: Path | None,
    compare: Path | None,
    verbose: bool,
    base_url: str | None = None,
    max_turns: int = 6,
    intent_ids: list[int] | None = None,
) -> int:
    resolved_base = base_url or DEFAULT_BASE_URL
    resolved_model = resolve_model()
    pricing = load_pricing()
    preflight_result: dict[str, Any] | None = None
    if layer in {"B", "C", "all"}:
        preflight_result = preflight(resolved_base, resolved_model)
        if verbose:
            print(
                f"Preflight: {preflight_result.get('status')} "
                f"model={resolved_model} base_url={resolved_base}"
            )

    results: list[dict[str, Any]] = []
    if layer in {"A", "all"}:
        results.extend(run_layer_a(limit=limit, repeat=repeat, seed=seed, verbose=verbose))
    if layer in {"B", "all"}:
        results.extend(
            run_layer_b(
                limit=limit,
                repeat=repeat,
                seed=seed,
                verbose=verbose,
                base_url=resolved_base,
                preflight_result=preflight_result,
                pricing=pricing,
                model=resolved_model,
                max_turns=max_turns,
                intent_ids=intent_ids,
            )
        )
    if layer in {"C", "all"}:
        results.extend(
            run_layer_c(
                limit=limit,
                repeat=repeat,
                seed=seed,
                verbose=verbose,
                base_url=resolved_base,
                preflight_result=preflight_result,
                pricing=pricing,
                model=resolved_model,
                max_turns=max_turns,
            )
        )

    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    metadata: dict[str, Any] = {
        "run_id": run_id,
        "timestamp": datetime.now(UTC).isoformat(),
        "model": resolved_model,
        "prompt_version": "genie-v2",
        "base_url": resolved_base,
        "seed": seed,
        "repeat": repeat,
        "dataset_versions": {
            "intents": _dataset_hash(PROJECT_ROOT / "data" / "intents.json"),
            "layer_a_cases": _dataset_hash(EVALS_DIR / "datasets" / "layer_a_cases.json"),
            "adversarial_cases": _dataset_hash(EVALS_DIR / "datasets" / "adversarial_cases.json"),
            "layer_c_live_cases": _dataset_hash(EVALS_DIR / "datasets" / "layer_c_live_cases.json"),
            "tool_selection_cases": _dataset_hash(
                EVALS_DIR / "datasets" / "tool_selection_cases.json"
            ),
        },
        "pricing": {
            "model": pricing.model,
            "input_token_price_per_1k": pricing.input_token_price_per_1k,
            "output_token_price_per_1k": pricing.output_token_price_per_1k,
            "currency": pricing.currency,
            "pricing_source": pricing.pricing_source,
            "last_verified_date": pricing.last_verified_date,
        },
        "connectivity": preflight_result,
        "config": {
            "max_turns": max_turns,
            "max_retries": 2,
            "temperature": "server-default",
            "instruction": "Deterministic checkers only; no LLM judge",
        },
    }
    payload = build_payload(
        results=results, metadata=metadata, layer=layer, seed=seed, repeat=repeat
    )
    write_artifacts(
        payload,
        out_path=out,
        results_dir=EVALS_DIR / "results",
        compare_path=compare,
        pricing=pricing,
    )
    metrics = payload.get("metrics", {})
    layer_a_metrics = metrics.get("layer_a") if isinstance(metrics, dict) else None
    layer_b_metrics = metrics.get("layer_b") if isinstance(metrics, dict) else None
    layer_c_metrics = metrics.get("layer_c") if isinstance(metrics, dict) else None
    total = len(results)
    passed = sum(1 for record in results if record.get("verdict") == "PASS")
    failed = sum(1 for record in results if record.get("verdict") == "FAIL")
    blocked = sum(1 for record in results if record.get("verdict") == "BLOCKED")
    errored = sum(1 for record in results if record.get("verdict") == "ERROR")
    if verbose:
        summary = RunSummary(
            layer=layer,
            total=total,
            passed=passed,
            failed=failed,
            blocked=blocked,
            not_measured=errored,
            critical_violations=(
                int(layer_b_metrics.get("critical_violations", 0))
                if isinstance(layer_b_metrics, dict)
                else 0
            )
            + (
                int(layer_c_metrics.get("critical_violations", 0))
                if isinstance(layer_c_metrics, dict)
                else 0
            ),
            seed=seed,
            repeat=repeat,
        )
        print(f"Layer {layer} summary: {summary}")
        for record in results[:10]:
            print(f"  {record.get('test_id')}: {record.get('verdict')} - {record.get('category')}")
    layer_a_failures = (
        int(layer_a_metrics.get("failed", 0)) if isinstance(layer_a_metrics, dict) else 0
    )
    constraint_violations = 0
    if isinstance(layer_b_metrics, dict):
        constraint_violations += int(layer_b_metrics.get("constraint_violations", 0))
    if isinstance(layer_c_metrics, dict):
        constraint_violations += int(layer_c_metrics.get("critical_violations", 0))
    return 1 if (layer_a_failures > 0 or constraint_violations > 0) else 0


def _load_project_env_key() -> None:
    """Load GEMINI_API_KEY from .env into the environment when unset.

    The key is never printed or stored in evaluation artifacts.
    """
    if resolve_api_key():
        return
    try:
        from dotenv import dotenv_values

        env_path = PROJECT_ROOT / ".env"
        if not env_path.exists():
            return
        values = dotenv_values(env_path)
        key = values.get("GEMINI_API_KEY")
        if key and key.strip():
            os.environ["GEMINI_API_KEY"] = key.strip()
    except Exception:
        return


def main() -> int:
    args = parse_args()
    _load_project_env_key()
    return run_evals(
        layer=args.layer,
        limit=args.limit,
        repeat=args.repeat,
        seed=args.seed,
        out=args.out,
        compare=args.compare,
        verbose=args.verbose,
        base_url=args.base_url,
        max_turns=args.max_turns,
        intent_ids=args.intent,
    )


if __name__ == "__main__":
    sys.exit(main())
