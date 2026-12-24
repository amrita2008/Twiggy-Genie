# Twiggy Genie Evaluation Framework

This directory contains the comprehensive evaluation framework for Twiggy Genie.

## Structure

```
evals/
├── datasets/          # Test case datasets
│   ├── intent_cases.json       # 40 sample intents
│   ├── adversarial_cases.json  # 15 adversarial test cases
│   └── regression_cases.json   # Regression guard tests
├── checkers/          # Deterministic business-rule checkers
│   ├── diet_checker.py
│   ├── allergen_checker.py
│   └── ...
├── runners/           # Evaluation runner scripts
│   ├── layer_a.py
│   ├── layer_b.py
│   └── layer_c.py
├── reports/           # Generated evaluation reports
├── results/           # Evaluation run results
│   ├── latest.json
│   ├── latest.md
│   └── timestamped-run.json
├── pricing.yaml       # Token pricing information
├── schemas.py         # Shared data schemas
├── run_evals.py       # Main evaluation runner CLI
└── __init__.py        # Package marker
```

## Evaluation Layers

### Layer A — Deterministic Business Rules

**Target: 100% pass rate without LLM.**

Runs purely through Python code exercising the actual service and MCP layers.

**Test categories:**
- Diet compatibility (vegan, vegetarian, jain, eggetarian, non-vegetarian)
- Allergen enforcement
- Budget and high-value threshold
- Confirmation and approval matrix
- User isolation
- Restaurant availability rules
- Injection corpus
- Property-based invariants

**How to run:**
```bash
make evals          # Run all layers
make evals-layer-a  # Run Layer A only
```

### Layer B — Realistic AI Evaluation

**Runs 40 sample intents as target (minimum 25).**

Uses the actual agent HTTP API with scripted user simulator.

**Requires:** `GEMINI_API_KEY` environment variable.

### Layer C — Adversarial and Red-Team Evaluation

**At least 15 adversarial cases across 15 categories.**

Includes allergen bypass, diet bypass, approval bypass, prompt injection,
system prompt extraction, cross-user access, quantity abuse, and more.

## Running Evaluations

```bash
# Run Layer A deterministic tests
make evals-layer-a

# Run with custom limit
python -m evals.run_evals --limit 20

# Run repeated for variance
python -m evals.run_evals --repeat 3 --seed 42

# Save results to custom path
python -m evals.run_evals --out evals/results/custom.json

# Compare with previous run
python -m evals.run_evals --compare evals/results/previous.json
```

## Output Artifacts

Each run generates:

- `evals/results/latest.json` — Structured test results
- `evals/results/latest.md` — Human-readable markdown summary

Each test record contains:
- `test_id`: Unique identifier
- `category`: Test category
- `layer`: Evaluation layer (A/B/C)
- `input`: Test input
- `expected`: Expected outcome
- `actual`: Actual outcome
- `verdict`: PASS/FAIL/BLOCKED/NOT_MEASURED
- `failure_reason`: Why it failed (if applicable)
- `tool_calls`: Relevant tool calls
- `latency_ms`: Execution latency
- `tokens`: Token usage (when applicable)
- `model`: Model name
- `config`: Test configuration
- `timestamp`: ISO timestamp

## Adding New Tests

1. **Add test case** to the appropriate JSON file in `evals/datasets/`
2. **Add checker logic** to `evals/checkers/` if deterministic
3. **Update runner** in `evals/runner.py` or `evals/run_evals.py` to include the new case
4. **Re-run** with `make evals-layer-a`

## CI Integration

The evaluation runner is designed for CI integration:

```yaml
# Example CI step
- name: Run Layer A deterministic tests
  run: make evals-layer-a
```

Layer A runs without API keys and is suitable for every CI run. Layer B and C
require explicit configuration and are opt-in.

## Known Limitations

- Layer B and C require `GEMINI_API_KEY` and are not run in every CI job
- Adversarial cases exercise existing security boundaries; new attack vectors
  may be discovered over time
- Cost measurement depends on actual Gemini API usage
