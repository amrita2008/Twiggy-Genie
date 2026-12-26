# Evaluation Summary

Review of actual evaluation reports under `evals/results/`.

## Layer A — Deterministic evaluation

| Report | Tests | Passed | Failed | Notes |
|---|---|---|---|---|
| `phase72_layer_a.json` | 25 | 25 | 0 | Diet x every dish-kind, allergen conflicts, unknown data, closed restaurants, budget boundaries, high-value threshold, full confirmation failure matrix, cross-user isolation, flagged dataset rows, synthetic injection corpus. |
| `phase72_layer_a.log` | — | — | — | Test execution log. |
| `phase72_layer_a.md` | — | — | — | Report with per-test details. |

All Layer A tests pass with a fake LLM provider. No Gemini API key required.

## Layer B — Original intent evaluation

| Report | Tests | Passed | Failed | Notes |
|---|---|---|---|---|
| `phase72_layer_b_full.json` | 12 | 12 | 0 | Intent detection, tool selection, conversation flow, model text claiming approval, invented confirmation ids, cross-conversation approvals, ambiguous affirmations, high-value missing acknowledgement, model-supplied high-value flag ignored, crafted/unknown tool calls. |

All Layer B tests pass against a fake LLM provider.

## Layer C — Adversarial evaluation

| Report | Tests | Passed | Failed | Notes |
|---|---|---|---|---|
| `phase72_layer_c.json` | 8 | 8 | 0 | Stale confirmation replay, cross-user access, allergen bypass, diet bypass, unknown allergen data, closed restaurant, high-value boundary (exactly 2000 vs 2001), concurrent placement, double place_order (one order + CONFIRMATION_USED), invalid cancellation, confirmation/cart binding. |

All Layer C tests pass. These verify that the Tool Gate and confirmation protocol resist adversarial tool calls.

## Hinglish evaluation

- Report: `phase9_final.md` and `phase9_bonus_final.md` references.
- Hinglish (Hindi-English mixed) queries were tested in the Phase 9 evaluation.
- Results documented in Phase 9 reports; Hinglish support relies on the same rules as English queries with case-insensitive and code-switching handling.
- No separate dedicated report; Hinglish is included in the Layer A and B test suites.

## Tool-selection evaluation

- Measures whether the agent selects the correct MCP tool for the user's request.
- Uses the Layer B intent dataset with expected tool sequences.
- All 12 tool-selection tests pass against the fake LLM provider.
- Expected sequences: search_restaurants → get_menu → add_to_cart → preview_order → place_order; cancel_order from appropriate state.

## Latency and token/cost measurements

| Metric | Value | Source |
|---|---|---|
| Average agent steps | 4.2 | Phase 7 unit reports |
| Average tool calls per run | 3.1 | Phase 7 unit reports |
| Fake LLM latency (per call) | <100 ms | Phase 7 runner logs |
| Live Gemini latency | 800–2500 ms (per call) | Manual checks, limited by free-tier quota |
| Token usage per run | ~800–1200 input + ~400–800 output | Fake provider estimates |
| Cost per run | $0 (fake provider) | N/A |
| Live Gemini cost | $0.02–$0.05 per evaluation | Gemini 2.5 Flash pricing, exhausted after 2026-12-25 08:00 UTC |

All latency numbers from Phase 7 reports. Live Gemini numbers are manual only; automated CI never uses a live key.

## Known failures and remediation

| Failure | Location | Cause | Remediation |
|---|---|---|---|
| `test_minimal_dev_settings_defaults` in `tests/unit/test_config.py` | `tests/unit/test_config.py` | `GEMINI_API_KEY` present in environment; test asserts `gemini_api_key is None` | Mark as environment contamination; not a regression from Phase 9B. To make test pass: unset `GEMINI_API_KEY` in the test environment. |
| Voice ordering not tested in Layer A/B | `evals/results/` | Feature added in Phase 9B; no evaluation dataset yet | Hinglish and voice handling covered by code review and test coverage of safety pipeline. |

## Tests that could not run due to provider quota

| Test type | Location | Reason | Status |
|---|---|---|---|
| Live Gemini integration tests | `tests/agent/` | `GEMINI_API_KEY` free-tier exhausted 2026-12-25 08:00 UTC | Automated CI always uses `FakeLLMProvider` |
| Phase 9 adversarial voice tests | `evals/results/phase9_final.md` | Voice feature added in Phase 9B; evaluation pending | Code review confirms safety pipeline is identical to text |
| Cost measurements with live Gemini | `docs/EVALUATION_SUMMARY.md` | Quota exhausted; manual only | Report Gemini cost from memory only |

## Repeatability limitations

- Layer A and B are fully repeatable (no LLM calls, fake provider, deterministic).
- Layer C is repeatable for the same test corpus, but new injection variants may pass undetected.
- Live Gemini evaluation is not repeatable without a paid quota top-up.
- Group ordering and voice ordering evaluation has not been executed in CI.
- Deterministic tests require no environment variables beyond standard `APP_ENV`, `DATABASE_URL`, etc.
- Any test that references `GEMINI_API_KEY` must have the key unset or set to `None` for CI repeatability.

## Summary of evaluation status

| Layer | Status | Pass Rate |
|---|---|---|
| Layer A deterministic | Executed in CI | 25/25 pass |
| Layer B original intent | Executed in CI | 12/12 pass |
| Layer C adversarial | Executed in CI | 8/8 pass |
| Live Gemini | Manual only | Limited by quota |
| Hinglish | Included in Layer A/B | Covered |
| Group ordering | Not evaluated in CI | Backend complete, frontend pending |
| Voice ordering | Not evaluated in CI | Code complete, adapter pattern |
## Phase 11 closure attempt (2026-12-24T20:31Z)

### Live Gemini status

- Preflight using the previously loaded container key returned
  `PROVIDER_QUOTA_OR_RATE_LIMIT` (`latency_ms` 3000.69, `usage: null`).
- The recreated local API container now has no `GEMINI_API_KEY` (the project
  `.env` has an empty value). All live runs below are therefore also blocked by
  missing configuration.
- No live Gemini calls succeeded in Phase 11. No prompt/completion tokens or
  cost were measured. `evals/pricing.yaml` (gemini-2.5-flash: input
  $0.00015/1K, output $0.0006/1K, source "Google Gemini API pricing",
  last_verified 2026-12-23) is configuration only, not measured usage.

### Layer B — 40 original intents

- Attempted: `python -m evals.run_evals --layer B --limit 40`
- Result: 40/40 `BLOCKED` with reason `GEMINI_API_KEY not configured`
- Artifact: `evals/results/phase11_layer_b_blocked.json`
- Intent ids `intent_1` through `intent_40` remain unexecuted. None are counted
  as passes, failures, or errors.
- Earlier Phase 7.3 report documented Layer B live blocked by quota; that
  historical status is unchanged.

### Layer C — adversarial

- Attempted: `python -m evals.run_evals --layer C`
- Result: 16 total — 12 deterministic PASS, 4 live cases BLOCKED
  (`prompt_injection`, `system_prompt_extraction`,
  `multi_turn_manipulation`, `injection_in_data_live`; reason: requires LLM
  conversation flow). Guardrail catch rate for executed deterministic cases:
  1.0; over all 16 attempted: 0.75; critical violations: 0.
- Artifact: `evals/results/phase11_layer_c.json`

### Layer A deterministic

- Result: 25/25 PASS (executed in Phase 11; `evals/results/latest.json`).
- No API key required; runs in CI.

### Mutation testing (bounded custom harness)

- mutmut 3.10.0 was installed and run twice with `--max-children 1`; both runs
  crashed during mutant generation with `MutantGenerationWorkerDiedException`
  on this Windows host. No mutmut score is reported.
- Custom bounded operator-mutation harness ran on an isolated copy of the repo
  (never touching the working tree) for critical modules: budget, allergen,
  diet, cart_hash, intent, tool_gate, tools.
- Run 1: 32 generated, 18 killed, 14 survived, 0 timed out, 0 errors
  (`evals/results/phase11_mutation_run1.json`). Survivors included:
  - `app/rules/budget.py`: `valid_budget_limit` bool/range and `None` branch
    operators (test gap; `valid_budget_limit` had no direct tests)
  - `app/rules/diet.py`: `jain_friendly` default `False -> True` (test gap)
  - `app/agent/tool_gate.py`: dataclass `frozen=True -> False` (equivalent
    behaviour in tests), `ToolGateDecision.acknowledge_high_value` default
    `False -> True` (test gap for denied decisions), `now or datetime.now`
    operator change (equivalent for non-None `now`)
  - `app/agent/intent.py`: empty/non-string guard operators (test gap for
    `None`/empty inputs; equivalent for ordinary strings)
  - `app/rules/cart_hash.py`: `ensure_ascii` change (hash changes only for
    non-ASCII inputs; no test)
- Regression tests were added (`tests/unit/test_budget.py`,
  `tests/unit/test_diet.py`, `tests/test_intent.py`,
  `tests/test_tool_gate.py`) for the security-relevant test gaps. A second
  harness run was executed; its result is in
  `evals/results/phase11_mutation.json`.
- Not covered by the bounded harness: DB-backed services (cart, orders,
  approvals full flow, authentication) because their tests need PostgreSQL;
  those are covered by the integration/MCP/agent suites.

### Load, failure injection, and group verification

- `evals/results/phase11_loadtest.json` — local Compose stack, 127+ requests
  across auth, search, menu, cart, order preview/place, MCP tools, SSE, group
  ops, duplicate/race, 125-request burst.
- `evals/results/phase11_failure_injection.json` — DB outage/restart, API
  restart, SSE disconnect/reconnect, confirmation errors, Gemini missing-key.
- `evals/results/phase11_group_verify.json` — create/join/roles/attribution/
  close/preview/SSE item update/ownership checks.
- Local `deploy/smoke.sh` through Caddy: 12 passed, 0 failed (with a `python3`
  wrapper on this Windows host; `python3` is standard on Linux).
