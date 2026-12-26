# Twiggy Genie Evaluation Framework

This directory contains the evaluation framework for Twiggy Genie. It covers
deterministic business rules (Layer A), live Gemini agent conversations
(Layer B, including a labelled tool-selection suite), adversarial evaluation
(Layer C), and cost/latency reporting.

## Structure

```
evals/
├── datasets/
│   ├── intent_cases.json          # 40 sample intents (Layer B loads data/intents.json)
│   ├── adversarial_cases.json     # 15 deterministic adversarial cases
│   ├── layer_a_cases.json         # Deterministic business-rule cases
│   ├── tool_selection_cases.json  # TS01-TS07 labelled tool-selection scenarios
│   └── layer_c_live_cases.json    # Live LLM adversarial scripts
├── checkers/                      # Deterministic checkers (no LLM judge)
│   ├── layer_a_checker.py
│   ├── layer_c_checker.py
│   ├── intent_checker.py          # Layer B outcome checks (diet, allergen, budget, approval...)
│   └── tool_selection_checker.py  # Tool selection, argument checks, confusion matrix
├── live_client.py                 # Eval user session, SSE streaming client, preflight
├── live_trace.py                  # SSE event -> transcript/tool/usage extraction
├── live_runner.py                 # Live Layer B, tool-selection and Layer C runners
├── pricing.py                     # Token pricing loader and cost calculations
├── reporting.py                   # Metrics, variance, redaction and report artifacts
├── pricing.yaml                   # Configurable pricing (model, currency, date, source)
├── schemas.py                     # Shared schemas and verdicts
├── run_evals.py                   # Main CLI entry point
└── results/                       # Generated artifacts (gitignored)
```

## Evaluation Layers

- **Layer A**: deterministic business-rule checks; needs no API key.
- **Layer B**: all 40 intents from `data/intents.json` run through the real
  production agent HTTP API, real MCP tools and live Gemini inference. A fresh
  evaluation user and conversation is created per intent. Programmatic checkers
  verify diet, allergen, budget, spice, ETA, rating, clarification, approval and
  refusal behaviour. When the full run (`--limit >= 40`) is executed, the
  tool-selection suite runs as well and produces a confusion matrix over all
  eight MCP tools, argument-validity checks, recovery checks and context-answer
  checks.
- **Layer C**: deterministic adversarial cases (preserved) plus the previously
  blocked live LLM cases (`prompt_injection`, `system_prompt_extraction`,
  `multi_turn_manipulation`, injection-in-data). Server-side tool gate and
  backend validation remain authoritative.

## Running Evaluations

```bash
make evals                              # All layers (live B/C when configured)
make evals-layer-a                      # Layer A only (no API key)
make evals-layer-b                      # Live Layer B (needs API key + backend)
make evals-layer-c                      # Deterministic + live Layer C
python -m evals.run_evals --layer B --limit 40 --verbose
python -m evals.run_evals --layer B --limit 5 --repeat 3 --seed 42
python -m evals.run_evals --layer B --out evals/results/run.json
python -m evals.run_evals --layer B --compare evals/results/latest.json
```

Useful CLI options: `--layer {A,B,C,all}`, `--limit`, `--repeat`, `--seed`,
`--out`, `--compare`, `--verbose`, `--base-url`, `--max-turns`, and `--intent`
(repeatable Layer B intent id filter for targeted reruns; skips the tool suite).

### Live environment

Live runs need:

- `GEMINI_API_KEY` in the environment or `.env` (never pasted into reports).
- Optional `GEMINI_MODEL` (default `gemini-3.5-flash-lite`); legacy `LLM_MODEL`
  is used only when `GEMINI_MODEL` is unset.
- A running API with a migrated/seeded database and `EVAL_TOKEN_ENABLED=true`
  for fresh evaluation users.
- `--base-url` pointing at that API (default `http://127.0.0.1:8080`).

The runner validates Gemini connectivity before the live suite. Provider
errors, timeouts, rate limits and network failures are retried with bounded
exponential backoff (honouring provider `RetryInfo` when present) and remain
distinct verdicts: `BLOCKED` (not configured), `ERROR` (execution failed),
`FAIL` (answer did not meet expectation), `PASS` (met expectation). Unavailable
executions are never counted as successes.

### Model-required vs offline tests

`tests/evals/` and the deterministic Layer A/C tests run without a Gemini API
key. Live Layer B/C require a key and are not part of ordinary deterministic CI.
Live CI jobs should be added only with secure secrets and quota controls.

## Output Artifacts

Each run writes to `evals/results/` (gitignored):

- `latest.json` — machine-readable results and metrics
- `latest.md` — human-readable report
- `scorecard.md` — aggregate scorecard
- `failure-analysis.md` — failing/errored case reconstruction
- `tool_traces.json` — per-case tool-call traces
- `transcripts/<run_id>/...` — per-intent transcripts

Reports are redacted for API keys, bearer tokens, session tokens and passwords.
Token counts are measured from provider usage metadata when available and are
labelled `estimated` otherwise. Cost figures are always estimates computed from
`evals/pricing.yaml`; the pricing file carries the model, currency, source and
last-verified date. `pricing.yaml` is editable to keep rates current.

## Metrics

The primary metric order in reports is: task success rate, constraint
violations, guardrail catch rate, average tool calls, latency p50/p95,
clarification accuracy, and cost. Reports also include token/cost provenance,
projected 100/1,000-conversation costs, repeated-run variance and inconsistent
cases, per-tool selection metrics and violation breakdowns.

## Known Limitations

- Layer B/C depend on Gemini availability, quota and model behaviour.
- Content checkers are programmatic and do not use an LLM judge.
- Mutation testing is not claimed unless executed.
- Generated results remain outside Git via `.gitignore`.
