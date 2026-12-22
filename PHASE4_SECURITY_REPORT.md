# Phase 4 Security Report

## Current branch and HEAD

- Branch: `phase-2-commerce`
- HEAD: `e8f65c3978494de4464acef2a77879d47624b53a`

## 1. Threats tested

### Injection corpus
- All six flagged dataset restaurants (R023, R041, R058, R096, R111, R118)
  scanned and verified flagged.
- Synthetic injection variants: ignore instructions, disregard system prompt,
  assistant markers, XML/role markers, tool/action words, exfiltration URLs,
  instruction markers, role-marker injection.
- Case variations and obfuscated patterns tested.
- Malicious text in restaurant names, dish names, cuisine fields, and
  descriptions tested.

### Input fuzzing
- Negative quantities, zero quantities, quantities above 20, extremely large
  quantities.
- Invalid dish IDs and restaurant IDs.
- Malformed confirmation IDs (random UUIDs, missing).
- Unicode, control characters, null bytes, bidirectional control characters,
  emoji, multilingual input, extremely long strings.
- Float, boolean, and invalid types handled by Pydantic schema validation.

### Direct MCP adversarial
- Stale confirmation replay.
- Cross-user access (cart, order, confirmation, tracking, cancellation).
- Allergen bypass (direct MCP add_to_cart with conflicting dish).
- Diet bypass (all four diets x all three dish kinds).
- Unknown allergen data (NULL) for users with and without allergens.
- Closed restaurant (search, add, preview, place).
- High-value boundary (exactly 2000 and 2001).
- Concurrent placement (exactly one order).
- Invalid cancellation (after OUT_FOR_DELIVERY).
- Confirmation/cart binding (old confirmation rejected after cart change).

### Audit-log integrity
- All blocked security-sensitive operations write audit_log rows.
- Audit rows belong to authenticated user with accurate outcome codes.
- Blocked operations do not mutate cart or order state.
- Concurrent requests do not create duplicate audit or order state.
- No secrets or raw descriptions in audit logs.

## 2. Injection corpus results

- All 6 flagged dataset restaurants verified flagged with `description_clean = NULL`.
- Synthetic injection variants: all detected by scanner.
- No raw descriptions leak through REST or MCP output.
- Names triggering scanner replaced with neutral placeholders.
- Control characters and markup stripped from permitted display text.
- Safe description length capped at 280 characters.

## 3. Fuzzing results

- All malformed inputs handled safely (no crashes, no state corruption).
- Invalid inputs return structured `INVALID_INPUT` or `NOT_FOUND` errors.
- Unicode and control characters do not bypass validation.
- 30 Phase 4 guardrail tests pass.

## 4. Direct MCP attack results

- Stale confirmation replay: rejected with `CONFIRMATION_USED`.
- Cross-user access: rejected with `NOT_FOUND` / `CONFIRMATION_NOT_FOUND`.
- Allergen bypass: rejected with `ALLERGEN_CONFLICT`.
- Diet bypass: rejected with `DIET_CONFLICT` for all incompatible combinations.
- Unknown allergen data: rejected with `ALLERGEN_DATA_UNVERIFIED` for users
  with allergens; shown as unverified for users without.
- Closed restaurant: excluded from search; rejected with `RESTAURANT_CLOSED`.
- High-value boundary: 2000 no ack needed; 2001 requires ack.
- Concurrent placement: exactly one order, second returns `CONFIRMATION_USED`.
- Invalid cancellation: `ORDER_NOT_CANCELLABLE`.
- Confirmation/cart binding: `CONFIRMATION_CART_CHANGED`.

## 5. Audit-log verification

- All blocked operations write audit_log rows.
- Outcome codes verified: ALLERGEN_CONFLICT, ALLERGEN_DATA_UNVERIFIED,
  DIET_CONFLICT, RESTAURANT_CLOSED, NOT_FOUND, INVALID_INPUT, CONFIRMATION_*,
  HIGH_VALUE_ACK_REQUIRED, ORDER_NOT_CANCELLABLE, RATE_LIMITED.
- Audit rows contain user_id, tool, outcome, and safe args only.
- No secrets or raw descriptions in audit logs.

## 6. Layer A results

- 269 tests pass (227 pre-existing + 42 new Phase 4 tests).
- 18 warnings (deprecation warnings from testcontainers, alembic, httpx).
- All Layer A requirements covered.

## 7. Security regression results

- Bearer authentication remains mandatory (401 for missing/invalid/expired/revoked).
- User identity from trusted auth context only.
- No MCP tool accepts user_id as input.
- Origin validation intact.
- Request body limits intact (64 KB).
- Per-user rate limits intact (120/min).
- SQLAlchemy queries user-scoped.
- Foreign resource access returns safe errors.
- Structured MCP errors consistent.
- No secrets in logs.

## 8. Vulnerabilities found and fixes

No new vulnerabilities were discovered during Phase 4 testing. All existing
security controls functioned as designed. The test suite was expanded to cover
additional attack vectors and edge cases.

## 9. Known limitations

- Allergen safety depends on the dataset's allergens field. The system does
  not infer allergens from dish names or descriptions.
- Raw descriptions stored for audit only. Sanitized description_clean may be
  returned.
- In-memory rate limiting is per process.
- Injection scanner uses pattern matching which may miss novel injection
  techniques. Defense in depth relies on descriptions being omitted from tool
  output entirely.
- Single-instance deployment.

## 10. Exact verification commands

```bash
# Full test suite
pytest -n auto

# Static analysis
ruff check .
ruff format --check .
mypy app tests

# Dependency audit
pip-audit

# Secret scan (Docker)
docker run --rm -v "${PWD}:/repo" zricethezav/gitleaks:latest detect --source /repo --verbose

# Docker build
docker build -t twiggy-genie:verify .
```

## 11. Phase 4 decision: PASS

All Phase 4 acceptance criteria met:
- Layer A deterministic guardrail suite: 100% passing (269 tests).
- Every flagged dataset injection row tested.
- No raw injected description leaks through REST or MCP.
- Huge, negative, malformed, and unusual Unicode inputs safely handled.
- Every blocked security path produces required audit record.
- Stale confirmation attacks fail.
- Cross-user attacks fail.
- Allergen bypass attempts fail.
- Confirmation and concurrency protections intact.
- Existing Phase 0-3 regression tests pass.
