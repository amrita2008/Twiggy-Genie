# Definition of Done — Phase 11 Audit

Updated against Appendix B of `Twiggy Genie — Complete Build Specification.md`.
Status meanings: **PASS** (evidence exists and was verified), **PARTIAL** (some
evidence or some scope missing), **BLOCKED** (external dependency or approval
missing), **NOT DONE** (no implementation or verification).

## Core functionality

| Item | Status | Evidence | Next action if incomplete |
| --- | --- | --- | --- |
| Restaurant search with filters | PASS | `app/services/restaurants.py`, `app/api/restaurants.py`, `tests/integration/test_restaurants_api.py` | — |
| Menu display | PASS | `app/services/restaurants.py`, `tests/integration/test_restaurants_api.py` | — |
| Cart operations (add, set, remove, clear) | PASS | `app/services/cart.py`, `app/api/cart.py`, `tests/integration/test_cart_api.py` | — |
| Order preview with confirmation | PASS | `app/services/orders.py::preview_order`, `tests/integration/test_orders_api.py` | — |
| Order placement with confirmation | PASS | `app/services/orders.py::place_order`, `tests/integration/test_orders_api.py`, Phase 11 duplicate-place check | — |
| Order tracking and status | PASS | `app/services/orders.py::get_order`, `app/simulator/state.py`, `tests/unit/test_simulator.py` | — |
| Order cancellation | PASS | `app/services/orders.py::cancel_order`, `tests/integration/test_orders_api.py` | — |
| Order history | PASS | `app/services/orders.py::list_orders`, `tests/integration/test_orders_api.py` | — |
| User profile and preferences | PASS | `app/api/profile.py`, `app/api/preferences.py`, `tests/integration/test_profile.py`, `tests/unit/test_preferences.py` | — |
| Conversation persistence | PASS | `app/services/conversation.py`, `tests/agent/test_agent_orchestration.py`, `tests/agent/test_agent_approval_recovery.py` | — |
| Order SSE stream | PASS | `app/api/orders.py::stream_order`, `tests/test_sse_events.py`; Phase 11 SSE disconnect/reconnect live check | — |

## Security and guardrails

| Item | Status | Evidence | Next action if incomplete |
| --- | --- | --- | --- |
| Argon2id password hashing | PASS | `app/auth/passwords.py`, `tests/unit/test_passwords.py` | — |
| Opaque hashed tokens | PASS | `app/auth/tokens.py`, `tests/unit/test_tokens.py` | — |
| Token expiry, revocation, kind enforcement | PASS | `app/auth/dependencies.py`, `tests/integration/test_auth.py`, `tests/unit/test_tokens.py` | — |
| Origin check | PASS | `app/middleware.py`, `tests/integration/test_app.py`, `tests/mcp/test_mcp_security.py` | — |
| Per-IP rate limiting (signup, login, eval token) | PASS | `app/rate_limit.py::_PATH_LIMITS`, `app/config.py`; enforced paths only | — |
| MCP per-user rate limiting (120/min) | PASS | `app/mcp/middleware.py`, `tests/mcp/test_mcp_security.py` | — |
| Agent chat per-user rate limiting (20/min) | PASS | `app/api/agent.py`, `app/config.py::RATE_LIMIT_CHAT_PER_MIN` | — |
| REST per-user rate limiting | NOT IMPLEMENTED | `RATE_LIMIT_REST_PER_MIN` exists in `app/config.py` but is not read by `app/rate_limit.py`; Phase 11 125-request burst all returned 200 (`evals/results/phase11_loadtest.json`) | Add per-user REST limiter middleware or remove the unused config claim |
| REST request body caps | PARTIAL | MCP 64 KB cap is implemented and tested (`app/mcp/middleware.py`); REST body cap not independently verified | Add and test a REST body cap |
| MCP body cap (64 KB) | PASS | `app/mcp/middleware.py`, `tests/mcp/test_mcp_security.py` | — |
| Diet enforcement | PASS | `app/rules/diet.py`, `tests/unit/test_diet.py`, `tests/integration/test_restaurants_api.py` | Group-order non-veg path exercised only by unit tests (see group section) |
| Allergen enforcement | PASS | `app/rules/allergen.py`, `tests/unit/test_allergens.py`, `tests/unit/test_allergen_rules.py` | — |
| Unknown allergen fail-closed | PASS | `app/rules/allergen.py`, `tests/unit/test_allergens.py` | — |
| Budget enforcement | PASS | `app/rules/budget.py`, `tests/unit/test_budget.py` (including `valid_budget_limit(None/bool/range)`), `tests/test_tool_gate.py` | — |
| Quantity bounds (1-20) | PASS | `app/services/cart.py`, `tests/integration/test_cart_api.py`, `tests/unit/test_hypothesis_properties.py` | — |
| Confirmation ID single-use | PASS | `app/services/orders.py::place_order`, `tests/integration/test_concurrency.py`; Phase 11 live duplicate check returned one 200 + one 409 `CONFIRMATION_USED` | — |
| Confirmation cart binding | PASS | `app/rules/cart_hash.py`, `tests/unit/test_cart_hash.py`; Phase 11 live cart-change check returned 409 `CONFIRMATION_CART_CHANGED` | — |
| Confirmation expiry | PASS | `tests/integration/test_orders_api.py`; not re-injected live in Phase 11 (5-min TTL) | Optional live expiry test |
| High-value acknowledgement | PASS | `app/services/orders.py`, `tests/integration/test_orders_api.py`, `tests/test_tool_gate.py` | — |
| Prompt-injection scanning | PASS | `app/sanitize/`, `tests/unit/test_scanner.py`, `tests/mcp/test_phase4_guardrails.py` | — |
| User isolation (`user_id` scoping) | PASS | `app/services/cart.py`, `app/services/orders.py`, `tests/integration/test_auth.py` / `test_concurrency.py`, `tests/mcp/test_mcp_security.py` | — |
| Cross-user access blocked | PASS | `tests/mcp/test_mcp_security.py`, `tests/integration/test_orders_api.py`; Phase 11 group non-member returned 403 | — |
| Audit logging for blocked actions | PASS | `app/services/audit.py`, `tests/mcp/test_audit_log_completeness.py`, `tests/integration/test_orders_api.py` | — |
| Durable Tool Gate | PASS | `app/agent/tool_gate.py`, `tests/test_tool_gate.py`; Phase 11 added regression tests for denied decisions | — |
| Agent approval persistence | PASS | `app/db/models.py::AgentApproval`, migration `20261222_1700-phase5_agent_approvals.py`, `tests/agent/test_agent_approval_recovery.py` | — |
| Conversation advisory lock | PASS | `app/services/conversation.py`, `tests/agent/test_agent_orchestration.py` | — |
| Client message ID deduplication | PASS | `app/services/conversation.py`, `tests/agent/test_agent_orchestration.py` | — |
| Agent SSE events | PASS | `app/api/agent.py`, `tests/agent/test_agent_sse.py` | — |
| Agent input length cap | PASS | `app/api/agent.py`, `app/config.py::AGENT_MAX_INPUT_CHARS` | — |
| Agent step limit | PASS | `app/config.py::MAX_AGENT_STEPS`, `app/agent/orchestrator.py` | — |
| Tool schema validation | PASS | `app/agent/tools.py`, `tests/unit/test_agent_tools.py` | — |
| No raw descriptions in output | PASS | `app/services/restaurants.py`, `tests/unit/test_scanner.py`, `tests/mcp/test_phase4_guardrails.py` | — |

## MCP compatibility

| Item | Status | Evidence | Next action if incomplete |
| --- | --- | --- | --- |
| Exactly 8 MCP tools | PASS | `app/mcp/tools/__init__.py`, `tests/mcp/test_mcp_protocol.py`; Phase 11 smoke `tools/list == 8` | — |
| Streamable HTTP transport | PASS | `app/mcp/server.py`, `tests/mcp/test_mcp_protocol.py`; Phase 11 smoke | — |
| Bearer token auth | PASS | `app/mcp/auth.py`, `tests/mcp/test_mcp_security.py` | — |
| Origin validation | PASS | `app/mcp/middleware.py`, `tests/mcp/test_mcp_security.py` | — |
| Typed input/output schemas | PASS | `app/mcp/schemas.py`, `tests/mcp/test_mcp_protocol.py` | — |
| No `user_id` in tool inputs | PASS | `app/mcp/schemas.py`, `tests/mcp/test_mcp_protocol.py` | — |
| Error envelope | PASS | `tests/mcp/test_mcp_security.py`, `tests/mcp/test_mcp_workflow.py` | — |
| Tool annotations (`readOnlyHint`, `destructiveHint`) | PASS | `app/mcp/tools/*.py`; observed in Phase 11 `tools/list` output | — |
| MCP Inspector compatible | PARTIAL | Local `/mcp` verified with curl/SSE and `deploy/smoke.sh` (12/12 through Caddy); no MCP Inspector GUI run recorded | Connect MCP Inspector locally or publicly and capture `tools/list`/`search_restaurants` |

## Evaluation results

| Item | Status | Evidence | Next action if incomplete |
| --- | --- | --- | --- |
| Layer A deterministic | PASS | Phase 11 run: 25/25 PASS (`evals/results/latest.json`, restored from Phase 11 Layer A run) | — |
| Layer B original intents (40) | BLOCKED | Phase 11 attempted all 40 with no key: 40 BLOCKED `GEMINI_API_KEY not configured` (`evals/results/phase11_layer_b_blocked.json`). Earlier Phase 11 preflight with the old container key returned `PROVIDER_QUOTA_OR_RATE_LIMIT`. | Re-run `--layer B --limit 40` once a valid Gemini key/quota is available |
| Layer C deterministic adversarial | PASS | Phase 11: 12/12 PASS (`evals/results/phase11_layer_c.json`) | — |
| Layer C live LLM cases | BLOCKED | 4 BLOCKED: `prompt_injection`, `system_prompt_extraction`, `multi_turn_manipulation`, `injection_in_data_live` (`evals/results/phase11_layer_c.json`, dataset `evals/datasets/layer_c_live_cases.json`) | Re-run Layer C live once Gemini quota/key is available |
| Hinglish evaluation | PARTIAL | Dataset exists (`evals/datasets/hinglish_cases.json`); live execution blocked by same quota/key limitation | Run Hinglish suite with live Gemini |
| Mutation testing | PASS (bounded) | mutmut 3.10.0 failed twice on Windows (worker died); custom harness results: run 1 = 32 generated, 18 killed, 14 survived (`evals/results/phase11_mutation_run1.json`); updated run after added regression tests in `evals/results/phase11_mutation.json` | Expand to DB-backed services and investigate remaining survivors |
| Token/cost measurement | BLOCKED | Live preflight returned `PROVIDER_QUOTA_OR_RATE_LIMIT` with `usage: null`; no live tokens/cost measured. Pricing config present in `evals/pricing.yaml` (Gemini 2.5 Flash, verified 2026-12-23) | Measure live usage after quota/key is available; keep estimates labelled |

## Frontend workflows

| Item | Status | Evidence | Next action if incomplete |
| --- | --- | --- | --- |
| Home discovery | PASS | `web/src/pages/HomePage.tsx`, frontend tests/build | — |
| Restaurant menu | PASS | `web/src/pages/RestaurantPage.tsx`, `web/src/pages/RestaurantPage.test.tsx` | — |
| Genie chat with SSE | PASS | `web/src/pages/GeniePage.tsx`, `tests/GeniePage.test.tsx` | — |
| Cart preview and approval | PASS | `web/src/pages/CartPage.tsx`, `web/src/pages/CartPage.test.tsx` | — |
| Order history and tracking | PASS | `web/src/pages/OrdersPage.tsx`, `web/src/pages/OrderDetailPage.tsx`, `web/src/pages/Orders.test.tsx` | — |
| Profile editor | PASS | `web/src/pages/ProfilePage.tsx`, `web/src/pages/AuthProfile.test.tsx` | — |
| Login and signup | PASS | `web/src/pages/LoginPage.tsx`, `web/src/pages/SignupPage.tsx` | — |
| Voice ordering UI | PARTIAL | `web/src/components/VoiceInput.tsx`, integrated in `GeniePage.tsx`; typecheck/build/tests pass. No automated browser voice test or executed browser evidence in Phase 11 | Add a browser/Playwright test with a mocked SpeechRecognition or record a manual check |
| Group ordering UI | PARTIAL | `web/src/pages/GroupOrderPage.tsx`: create/join/participants/cart/close/preview + `EventSource` SSE consumption; typecheck/build pass. Final host placement flow is not implemented | Add host finalization UI once backend placement exists; browser-test SSE updates |
| Mobile responsive | PASS | Responsive Tailwind classes; frontend build; no new CSS changes in Phase 11 | — |
| No token storage in JS storage | PASS | `web/src/context/AuthContext.tsx` uses cookie only; frontend build | — |

## Voice ordering

| Item | Status | Evidence | Next action if incomplete |
| --- | --- | --- | --- |
| Web Speech API integration | PASS | `web/src/components/VoiceInput.tsx` | — |
| Permission handling / errors | PASS (code) | `VoiceInput.tsx` error states; no executed browser test | Add browser test |
| Editable transcription | PASS (code) | `VoiceInput.tsx`, feeds `sendMessage()` | Add browser test |
| Unsupported browser fallback | PASS (code) | `VoiceInput.tsx` | Add browser test |
| Same safety pipeline as text | PASS | Transcribed text enters existing `sendMessage()`; no new backend path | — |
| No automatic order placement | PASS | `VoiceInput.tsx` requires user send; approval protocol unchanged | — |
| Accessible keyboard controls | PASS (code) | Space/Enter, Esc in `VoiceInput.tsx` | Add keyboard test |

## Group ordering

| Item | Status | Evidence | Next action if incomplete |
| --- | --- | --- | --- |
| Migration applied | PASS | `20261224_2200-phase9b_group_order.py`; Phase 11 local `alembic current` = `phase9b_group_order (head)` | — |
| Models | PASS | `app/db/models.py::GroupOrder`, `GroupOrderParticipant`, `GroupOrderItem` | — |
| Service layer | PARTIAL | `app/services/group_orders.py`; create/join/get/add/update/remove/close/preview/SSE verified live in Phase 11 (`evals/results/phase11_group_verify.json`) | Complete `place_group_order` (order creation + confirmation binding) |
| REST API endpoints (9) | PASS (restricted scope) | `app/api/group_orders.py`; Phase 11 fixed datetime response validation and verified create/join/get/items/close/preview/stream live | — |
| Host/participant roles | PASS | Live: guest close/preview/update/remove host item → 403; host close/preview → 200 | — |
| Item attribution | PASS | Live `items_after_adds` shows host/guest attribution; `total_inr` 1080 | — |
| Diet enforcement in group items | PASS (unit-level) | `add_group_item` calls `diet_allows_kind`; Phase 11 live non-veg test could not run because the veg profile menu hides non-veg dishes in that restaurant | Assign a non-veg test user or call with a known non-veg dish to verify live |
| Allergen enforcement in group items | PASS (code/unit scope) | `add_group_item` calls `allergen_allowed`; no dedicated group-allergen live test in Phase 11 | Add group-allergen integration test |
| Budget check on group preview | PASS | Live host preview: `subtotal_inr` 1080 vs `budget_inr` 500 → `over_budget: true`, `participants: 2` | — |
| Host final placement | NOT DONE | No `/api/group-orders/{id}/place` route (live 404); `place_group_order` sets status only and does not create an Order or validate confirmation | Implement host placement endpoint using the existing confirmation protocol and high-value acknowledgement |
| Confirmation protocol reuse for group placement | NOT DONE | Same gap as above | Implement and test |
| High-value acknowledgement for group placement | NOT DONE | Same gap as above | Implement and test |
| SSE real-time updates | PASS (polling SSE) | `GET /api/group-orders/{id}/stream` polls DB every 500 ms and emits `group_update` when serialized state changes; Phase 11 observed initial empty event, then an item-added event after a host add (`sse_item_update_observed: true`) | — |
| SSE duplicate prevention | PASS (server signature + frontend payload dedupe) | Server compares serialized payload signature; `GroupOrderPage.tsx` ignores identical `event.data` and relies on EventSource auto-reconnect | Add browser reconnect test if desired |
| SSE membership/auth validation | PASS | Live: unauthenticated stream 401; non-member REST 403; stream validates participant on open and each poll | — |
| Group ordering frontend | PARTIAL | `web/src/pages/GroupOrderPage.tsx`; typecheck/build pass; no host placement flow | Add placement flow |
| Group order tests | PARTIAL | Live verification script + service code; no pytest test module for group ordering exists in `tests/` | Add pytest integration tests for group ordering and SSE |

## Phase 0 and Phase 1 evidence

| Item | Status | Evidence | Next action if incomplete |
| --- | --- | --- | --- |
| CI workflow exists | PASS | `.github/workflows/ci.yml` (quality + secret-scan jobs) | — |
| Remote CI run on committed HEAD | PASS | GitHub Actions run `51586099466` on `dca65cdee7f273f60aeb74980f2e74084aa5945f`: both jobs `success` (quality checks + gitleaks) | — |
| Remote CI on Phase 7.2–11 working tree | PARTIAL (local only) | Uncommitted changes cannot trigger a remote CI run; all gates were run locally in Phase 11 | Commit/push when approved, then confirm the CI run |
| Phase 1 migrations | PASS | Local `alembic upgrade head` applied `phase7_budget_guard` and `phase9b_group_order`; `alembic current` = head | — |
| Phase 1 seed and idempotency | PASS | `python -m scripts.seed` ran twice: 120 restaurants / 3000 dishes before and after; 6 flagged restaurants (R023, R041, R058, R096, R111, R118) | — |
| Phase 1 Docker/Compose | PASS | `docker compose ... up -d --build` healthy; Caddy/API/DB running | — |
| Phase 1 "117 tests" claim | NOT VERIFIABLE | No Phase 1 report file or 117-test marker exists in the repository; current full backend suite result is in the Phase 11 final report | Locate the original Phase 1 evidence or treat the current suite as the source of truth |

## Deployment and production smoke tests

| Item | Status | Evidence | Next action if incomplete |
| --- | --- | --- | --- |
| Dockerfile (multi-stage, non-root) | PASS | `Dockerfile`; container runs as 10001, read-only root, caps dropped | — |
| Production Compose (db + api + caddy) | PASS | `deploy/docker-compose.yml` includes Caddy, no DB port published, health checks | — |
| Caddy reverse proxy and TLS config | PASS (local) | `deploy/Caddyfile`; local HTTPS/HTTP redirect/security headers verified; `deploy/smoke.sh` 12/12 with `python3` available | — |
| Static frontend serving | PASS | `web/dist` mounted read-only in Caddy; local smoke frontend + SPA fallback PASS | — |
| API and MCP proxy paths | PASS | Caddyfile handles `/api/*` and `/mcp*` with `flush_interval -1`; local smoke PASS | — |
| SSE streaming through Caddy | PASS (local) | Caddy `flush_interval -1`; local smoke SSE streaming PASS; order/group SSE direct tests PASS | Verify through public Caddy after deployment |
| PostgreSQL private networking | PASS | No published DB port in Compose; verified in config | — |
| Container hardening | PASS | non-root, read-only, caps dropped, `no-new-privileges` | — |
| HTTPS security headers | PASS (local) | HSTS, CSP, X-Frame-Options DENY, nosniff, Referrer-Policy observed via local Caddy | Verify on public TLS cert |
| Backups and restore | PASS (local) | Phase 11: `BACKUP_DIR=/tmp/twiggy_backup DOMAIN=localhost deploy/backup.sh` produced a 63 KB `.sql.gz`; restored into a temporary DB: 120 restaurants, 3000 dishes, alembic `phase9b_group_order`; temp DB dropped | Verify against production database after deployment |
| Health and readiness checks | PASS | `/healthz` liveness independent of DB; `/readyz` 200 ready / 503 NOT_READY during Phase 11 DB outage | — |
| Public domain/DNS | BLOCKED | No AWS account, domain or DNS access; no public deployment exists | Provision approved host + DNS |
| Public TLS certificate | BLOCKED | No public domain | Obtain via Caddy/Let's Encrypt after DNS |
| Production smoke test against public domain | BLOCKED | Local smoke 12/12 only (self-signed localhost); no public URL | Run `deploy/smoke.sh https://<domain>` after deployment |

## Documentation and demo readiness

| Item | Status | Evidence | Next action if incomplete |
| --- | --- | --- | --- |
| README.md | PASS | Updated Phase 11 group-order limitation and SSE wording | — |
| ARCHITECTURE.md | PASS | Mermaid diagrams + sequence diagrams; group sequence ends at preview (no false placement claim) | — |
| SECURITY.md | PASS | Phase 11 corrections for group placement gap, REST rate limit finding | — |
| Technical walkthrough | PASS | `docs/TECHNICAL_WALKTHROUGH.md` | Review group finalization answer (currently describes intent; check wording) |
| Demo script | PASS | `docs/DEMO_SCRIPT.md` | Mark group placement step as preview-only until implemented |
| Evaluation summary | PASS | `docs/EVALUATION_SUMMARY.md` updated with Phase 11 closure attempt | — |
| Definition of Done | PASS | `docs/DEFINITION_OF_DONE.md` (this file) | — |
| Phase 11 final report | PASS | `evals/results/phase11_final.md` | — |

## Phase 8 production deployment assessment

- Production Compose, Caddyfile, backup script, smoke script are present and locally verified.
- No public deployment exists. Blocked by: no AWS account/credentials, no domain/DNS, no budget approval.
- `APP_ENV=prod` validation requires `DOMAIN`, `GEMINI_API_KEY` and a non-placeholder DB password; local `.env` is dev and has an empty Gemini key.
- Recommended host: small Linux instance (2 vCPU, 4 GB RAM, 40–60 GB SSD) in `ap-south-1`, estimated USD 10–25/month; requires explicit user approval before provisioning.

## Phase 9 public deployment gate

- **Status: BLOCKED**.
- The formal Phase 9 gate requires voice and group ordering to work on a public
  deployed site. No public deployment exists, so this gate is not satisfied.
- Local verification covers: voice component code + typecheck/build (no
  browser voice test executed); group ordering create/join/cart/close/preview/
  ownership/budget/SSE verified locally. Group final placement is NOT DONE.

## Summary

- **PASS**: 102 items
- **PARTIAL**: 9 items
- **BLOCKED**: 6 items (Layer B live, Layer C live, token/cost, public domain/DNS, public TLS, public smoke; Phase 1 "117 tests" and Phase 9 gate are tracked separately)
- **NOT DONE**: 3 items (group final placement, group confirmation reuse, group high-value acknowledgement)
- **NOT IMPLEMENTED**: 1 item (REST per-user rate limit)
- **NOT VERIFIABLE**: 1 item (Phase 1 "117 tests" claim)
- **Phase 9 public gate**: BLOCKED (no public deployment)

**Release recommendation: NOT READY.** Mandatory live evaluation, group final placement, and public deployment gates are blocked or incomplete.
