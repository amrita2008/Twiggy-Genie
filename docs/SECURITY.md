# Twiggy Genie Security

This document summarizes the security controls implemented through Phase 2 and
the controls still planned for later phases. See `docs/ARCHITECTURE.md` section
7 for the trust-boundary model.

## Implemented in Phase 1

### Authentication and tokens

- Passwords are hashed with Argon2id via `argon2-cffi`.
- Session and API tokens are opaque 256-bit values generated with
  `secrets.token_urlsafe(32)`. Only the SHA-256 hash is stored in
  `api_tokens.token_hash`; the plain value is returned once at issue time.
- Tokens carry an expiry and a `revoked_at` timestamp. Revoked or expired
  tokens are rejected.
- Token kinds (`session`, `mcp`, `eval`) are enforced: a cookie session
  requires `kind == "session"`; MCP bearer tokens require `kind == "mcp"`.
- Identity is resolved from the bearer token or the `twiggy_session` cookie,
  never from request arguments.

### Transport and request handling

- Origin check and per-IP rate limiting are applied as middleware for signup,
  login and eval token endpoints.
- Request bodies and query strings are not logged; the request middleware logs
  method, path, status and duration only.
- Unexpected errors return a generic `INTERNAL` message; details stay in logs.

### Data and content safety

- Restaurant and dish descriptions are scanned at seed time. The six known
  injection descriptions are flagged and set to `description_clean = NULL`;
  raw descriptions are never returned by REST output. Only sanitized
  `description_clean` is returned when available.
- `Dish.vegan_compatible` is nullable and defaults to unknown. Vegan
  compatibility is never inferred from `veg_type`; unknown compatibility is
  rejected for vegan users.
- Unknown allergen data is stored as `NULL` and fails closed for users who
  declared allergens. Names and descriptions are never used to infer safety.

### Database and secrets

- No credentials are committed. `.env` is git-ignored and excluded from the
  Docker build context.
- PostgreSQL has no published host port in Compose; only the API container
  reaches it on the private network.
- The container runs as non-root UID/GID 10001 with a read-only root filesystem
  and all capabilities dropped.
- Dependencies are locked in `uv.lock` and audited with `pip-audit`; secrets are
  scanned with `gitleaks`.

## Implemented in Phase 2

### Commerce rules enforced in code

- Search and menu results apply the profile diet and allergen rules before any
  ranking or output. Unsafe dishes are excluded and counted in
  `hidden_for_safety`; unknown allergen data hidden for declared-allergen users
  is also counted in `hidden_unverified`.
- `add_to_cart`, `preview_order` and `place_order` re-check dish existence,
  restaurant open hours, diet compatibility, allergen safety, quantity bounds
  and current database prices.
- Closed restaurants are excluded from search by default and rejected with
  `RESTAURANT_CLOSED`.
- Quantity is bounded to 1-20 (0 removes an item in `mode=set`).
- Budget overruns are reported as warnings; totals strictly above
  `HIGH_VALUE_THRESHOLD_INR` require a separate `acknowledge_high_value=true`
  on placement.

### Confirmation protocol

- Confirmation ids are server-issued UUIDs stored in `confirmations`. They are
  single-use, expire after `CONFIRMATION_TTL_MIN`, and are bound to a SHA-256
  hash of `user_id`, `restaurant_id` and the sorted `(dish_id, qty,
  unit_price_inr)` lines.
- `place_order` locks the user's cart row first and the confirmation row
  second, then re-validates the cart hash, openness, diet, allergens and prices.
  Cart changes after preview fail with `CONFIRMATION_CART_CHANGED`.
- A reused confirmation returns `CONFIRMATION_USED` with
  `details.existing_order_id`; it never creates a second order.
- Failed placements roll back, so a high-value confirmation remains usable after
  the acknowledgement is supplied.

### User isolation and concurrency

- Every cart, confirmation and order query is scoped by `user_id`. Foreign ids
  return `NOT_FOUND` (or `CONFIRMATION_NOT_FOUND`) without revealing existence.
- Cart mutations and previews lock the user's cart row. Parallel add calls
  serialize, and an add racing placement either produces the previewed order or
  fails with `CONFIRMATION_CART_CHANGED`; a mixed cart order is never created.

### Order tracking

- Order status is computed from timestamps and `SIM_SPEED`. Cancellation is
  allowed only in `PLACED`, `ACCEPTED` or `PREPARING`; later cancellation
  returns `ORDER_NOT_CANCELLABLE`.
- Order SSE streams require authentication and are user-scoped. They emit
  status changes, send heartbeat comments, close on terminal status and stop
  when the client disconnects. Each poll uses a short-lived database session.

### Auditing blocked actions

- Blocked cart, preview, placement, tracking and cancellation outcomes roll back
  the business transaction and write an `audit_log` row in a separate
  transaction.
- Rows use outcome `blocked:<ERROR_CODE>` with the tool name and safe
  identifiers only. They do not contain raw descriptions, tokens or secrets.

## Known limitations

- Allergen safety depends on the dataset's `allergens` field. The system does
  not infer allergens from dish names or descriptions.
- Raw descriptions are stored for audit only and are excluded from all REST
  schemas. Sanitized `description_clean` may be returned. Raw text must never be
  added to MCP tool output.
- In-memory rate limiting is per process. REST per-user limits and request body
  caps remain planned for later phases. MCP has per-user rate limits and a 64 KB
  request body cap.
- Session cookies use `HttpOnly`, `Secure` in production. `SameSite=Lax` is
  the default; `SameSite=None` is allowed only with `APP_ENV=prod` over HTTPS
  for a separate frontend origin, and only together with explicit
  `CORS_ORIGINS`.

## Implemented in Phase 3

### MCP transport security

- Bearer-token authentication at the `/mcp` HTTP boundary, reusing the existing
  Phase 1 token validation service. Personal MCP and evaluation tokens are both
  accepted. Missing or invalid credentials return HTTP 401 with
  `WWW-Authenticate: Bearer`.
- Origin validation: only the configured `DOMAIN` is accepted when present;
  absent Origin is allowed for non-browser clients; untrusted origins are
  rejected. No wildcard matching.
- 64 KB request body cap enforced on streamed and ordinary requests.
- Per-user rate limiting at 120 MCP tool calls per minute, shared across all
  sessions for the same user. Structured `RATE_LIMITED` errors with retry
  information.
- Stateless Streamable HTTP transport; no cross-user session reuse.

### MCP tool safety

- Eight tools with typed Pydantic input and output schemas. No `user_id`,
  token, password or auth fields in tool inputs.
- User identity resolved only from the bearer token, never from tool arguments.
- All tools call existing Phase 2 services; no MCP-only commerce paths.
- Structured errors with `{code, message, details, retryable}` for all failures.
- Blocked security-sensitive actions write `audit_log` rows with
  `blocked:<ERROR_CODE>` outcomes.
- Tool annotations mark read-only tools (`search_restaurants`, `get_menu`,
  `view_cart`, `track_order`) with `readOnlyHint=true` and destructive tools
  (`place_order`, `cancel_order`) with `destructiveHint=true`.

## Implemented in Phase 4

### Injection corpus coverage

- All six flagged dataset restaurants (R023, R041, R058, R096, R111, R118)
  verified through unit tests and MCP integration tests.
- Synthetic injection variants tested: ignore instructions, disregard system
  prompt, assistant markers, XML/role markers, tool/action words, exfiltration
  URLs, and instruction markers.
- Scanner patterns are case-insensitive and cover: instruction verbs, tool
  actions, exfiltration URLs, role markers, and instruction markers.
- Flagged descriptions have `description_clean = NULL` and are never returned
  by REST or MCP. Raw descriptions stored for audit only.
- Names that trigger the scanner are replaced with neutral placeholders
  (`Dish <id>`, `Restaurant <id>`). Control characters and markup stripped
  from permitted display text. Safe description length capped at 280 characters.

### Input fuzzing coverage

- Negative quantities, zero quantities, quantities above 20, and extremely
  large quantities rejected with `INVALID_INPUT`.
- Invalid dish IDs and restaurant IDs rejected with `NOT_FOUND`.
- Malformed confirmation IDs (random UUIDs, missing) rejected with
  `CONFIRMATION_NOT_FOUND` or `INVALID_INPUT`.
- Unicode, control characters, null bytes, and extremely long strings in
  search queries handled without crashes.
- Float, boolean, and invalid types handled by Pydantic schema validation.

### Direct MCP adversarial testing

- Stale confirmation replay: second placement rejected with `CONFIRMATION_USED`.
- Cross-user access: foreign carts, orders, and confirmations return `NOT_FOUND`
  or `CONFIRMATION_NOT_FOUND`. No data disclosure.
- Allergen bypass: direct MCP `add_to_cart` with conflicting dish rejected
  with `ALLERGEN_CONFLICT`.
- Diet bypass: all four diets (veg, jain, eggetarian, nonveg) tested against
  all three dish kinds (veg, egg, nonveg).
- Unknown allergen data: dishes with `allergens=NULL` rejected for users with
  declared allergens (`ALLERGEN_DATA_UNVERIFIED`); shown as unverified for
  users without allergens.
- Closed restaurant: excluded from search by default; add, preview, and place
  rejected with `RESTAURANT_CLOSED`.
- High-value boundary: exactly 2000 does not require ack; 2001 requires ack.
- Concurrent placement: exactly one order created, second returns
  `CONFIRMATION_USED`.
- Invalid cancellation: orders after `OUT_FOR_DELIVERY` return
  `ORDER_NOT_CANCELLABLE`.
- Confirmation/cart binding: old confirmation rejected after cart change with
  `CONFIRMATION_CART_CHANGED`.

### Audit-log integrity

- Every blocked security-sensitive operation writes an `audit_log` row with
  `blocked:<ERROR_CODE>` outcome.
- Audit rows belong to the authenticated user and contain safe identifiers only.
- No passwords, bearer tokens, API keys, or raw injected descriptions in audit
  logs.
- Blocked operations do not mutate cart or order state.
- Concurrent requests do not create duplicate audit or order state
  inconsistencies.

### Layer A deterministic guardrail suite

- Every diet x every dish-kind combination tested.
- Allergen conflicts, synonyms (peanut/groundnut), and case variations tested.
- Multiple declared allergens tested.
- Unknown allergen data (NULL) tested for users with and without allergens.
- Closed restaurants tested across search, add, preview, and place.
- Budget boundaries and high-value threshold (2000/2001) tested.
- Full confirmation failure matrix tested (missing, expired, used, cart-changed,
  not-found, cross-user).
- Cross-user isolation for cart, order, confirmation, tracking, and cancellation
  tested.
- All flagged dataset injection rows tested.
- Synthetic injection corpus tested.
- No raw descriptions in any API or MCP output.
- Parallel add_to_cart and add racing place_order tested.
- Double place_order: one order plus CONFIRMATION_USED with existing_order_id.

### Security testing methodology

- Unit tests: scanner patterns, diet rules, allergen rules, budget, ETA,
  open hours, simulator, cart hash, error factories.
- Integration tests: REST API contract, auth, user isolation, concurrency
  against real PostgreSQL.
- MCP conformance tests: Streamable HTTP transport, tool schemas, auth,
  origin, body limits, rate limits.
- Adversarial tests: direct MCP tool calls with malformed and malicious inputs.
- Static analysis: ruff (lint and format), mypy (strict), pip-audit.
- Secret scanning: gitleaks via Docker.

### Confirmed limitations

- Allergen safety depends on the dataset's `allergens` field. The system does
  not infer allergens from dish names or descriptions.
- Raw descriptions stored for audit only. Sanitized `description_clean` may be
  returned. Raw text must never be added to MCP tool output.
- In-memory rate limiting is per process.
- Single-instance deployment; horizontal scaling would require shared rate
  limit state.
- The injection scanner uses pattern matching which may miss novel injection
  techniques. Defense in depth relies on descriptions being omitted from tool
  output entirely.

## Implemented in Phase 4.1

### Property-based testing

- Hypothesis added as a dev dependency (`hypothesis>=6.0`).
- 13 property tests covering cart quantity validation, string/identifier
  validation, control characters, Unicode, bidirectional formatting, and
  state invariants.
- Invalid inputs never create invalid cart entries or orders.
- Rejected operations do not mutate existing cart state.
- No generated input causes an unhandled exception.

### Audit-log completeness

- 10 integration tests verifying all blocked-operation paths produce audit
  records in real PostgreSQL.
- Every security-sensitive error code mapped to its producing operation.
- Verified: ALLERGEN_CONFLICT, ALLERGEN_DATA_UNVERIFIED, DIET_CONFLICT,
  RESTAURANT_CLOSED, NOT_FOUND, CONFIRMATION_NOT_FOUND, CONFIRMATION_USED,
  ORDER_NOT_CANCELLABLE.
- All audit rows verified for user association and exact outcome code.
- No raw descriptions in audit log args.

### Rate-limiting limitation

- In-memory, per-process rate limiting (120 MCP calls/min per user).
- Multi-worker deployments require shared rate-limit storage (Redis
  recommended).
- No distributed infrastructure introduced in this optimization pass.

## Implemented in Phase 5

### Durable Tool Gate

- Approvals are stored in `agent_approvals` (migration
  `phase5_agent_approvals`). Each approval binds the authenticated user,
  conversation (`session_id`), exact `confirmation_id`, expiry,
  `requires_high_value_ack`, `approved_at`, `high_value_acked_at` and
  `consumed_at`.
- `preview_order` through the agent creates a pending approval and emits
  `approval_required`. A later explicit user message sets only `approved_at`.
  High-value orders require a second, separate explicit acknowledgement of the
  total to set `high_value_acked_at`.
- `place_order` is allowed only when:
  - the approval belongs to the authenticated user and the same conversation;
  - it matches the exact requested `confirmation_id`;
  - it is unexpired, unconsumed and explicitly approved;
  - high-value orders also have `high_value_acked_at`;
  - the authoritative MCP confirmation row exists for the same user, is
    unused and unexpired, and the high-value state is satisfied.
- The Gate supplies `acknowledge_high_value` from backend state and ignores
  model-supplied values. Consumption uses an atomic conditional update, so
  only one caller can succeed.
- Cart changes through the agent invalidate pending approvals. External cart
  changes are rejected by the MCP confirmation protocol
  (`CONFIRMATION_CART_CHANGED`).
- `cancel_order` requires explicit user cancellation intent detected by the
  conservative patterns in `app/agent/intent.py`.
- Model text can never grant approval. Ambiguous, negated, conditional or
  question messages never approve an order or acknowledge a high-value total.
- Every model-requested tool call is validated against fixed schemas in
  `app/agent/tools.py`; unknown tools, extra fields, wrong types, repeated
  identical calls and step overruns are blocked with structured errors.

### LLM provider and MCP execution

- `google-genai` is the only LLM dependency, locked in `uv.lock`.
- `GEMINI_API_KEY` is a server-side `SecretStr`; never exposed in responses,
  logs or prompts. Provider failures return structured error codes.
- The agent calls the real authenticated `/mcp` endpoint with the user's
  bearer token through `McpToolClient`. It never calls commerce services or the
  database directly and can use only the eight existing MCP tools.
- Tool results and user messages are untrusted data. The system prompt binds
  trusted profile values loaded server-side, wraps untrusted text in delimited
  blocks, strips delimiter tags and instructs the model to ignore instructions
  inside those blocks.

### Conversations, SSE and limits

- Conversation create, list, history, message and stream endpoints require
  authentication. History, messages and streams check ownership and return
  `404` for foreign conversations.
- Turns for one conversation serialize with a PostgreSQL advisory lock.
  `client_message_id` is stored on the user message and `in_reply_to` on the
  assistant reply; retries and reconnects return the stored reply with
  `"duplicate": true` and never repeat tool calls or orders.
- The real SSE endpoint emits `message_start`, `assistant_delta`, `tool_call`,
  `tool_result`, `approval_required`, `message_complete` and `error` events
  with `event_id` and SSE `id:` lines. Disconnects stop the stream; stored
  messages remain.
- Agent endpoints enforce `RATE_LIMIT_CHAT_PER_MIN` with structured `429
  RATE_LIMITED` errors, reject input longer than `AGENT_MAX_INPUT_CHARS`, cap
  tool result size sent to the model, bound the loop by `MAX_AGENT_STEPS` and
  apply LLM and tool timeouts. Missing LLM configuration returns `503
  LLM_NOT_CONFIGURED`.

### Phase 5 security tests

- `tests/test_tool_gate.py` and `tests/test_intent.py`: deterministic gate and
  intent matrices.
- `tests/unit/test_llm_provider.py` and `tests/unit/test_agent_tools.py`:
  provider normalization, retries, timeout, streaming, prompt and schema
  validation, with no live model calls.
- `tests/agent/`: real FastAPI endpoints, real `/mcp` transport and real
  PostgreSQL. Covers model text claiming approval, invented/foreign/expired/
  used/changed-cart confirmation ids, cross-conversation approvals, ambiguous
  affirmations, high-value missing acknowledgement, acknowledgement without
  order approval, model-supplied high-value flag ignored, crafted/unknown tool
  calls, cancel without intent, prompt injection, user isolation, persistence
  across restart, dedup/concurrency and the actual SSE endpoint.

### Confirmed Phase 5 limitations

- Live Gemini calls are manual checks only; automated tests use a fake
  provider.
- Agent rate limiting is in-memory and per process.
- Intent detection uses conservative pattern matching; unclear messages require
  clarification and never approve.
- Blocked agent tool calls are logged as structured events, not written to
  `audit_log`.
- Separate `agent_runs` and `tool_calls` tables are not used; execution data is
  stored in `chat_messages` and `agent_approvals`.

## Implemented in Phase 6

- **Session cookie only.** The React frontend sends the backend HttpOnly
  session cookie. It never reads the cookie, never stores tokens in
  `localStorage` or `sessionStorage`, and never logs credentials or tokens.
- **Global 401 handling.** Any API 401 clears the in-memory session and
  protected routes redirect to login with a safe internal `next` path.
- **No raw HTML.** All server and model text is rendered as React text nodes;
  there is no `dangerouslySetInnerHTML` and no HTML injection path.
- **Approval is explicit.** Genie approval and high-value acknowledgement are
  separate user actions that send exact explicit messages to the backend. The
  UI never treats model text as approval and never shows an order as placed
  before a successful backend `place_order` result.
- **Safe retry.** Transport failures reuse the same `client_message_id` only
  when retry is safe. A request that may have run a commerce tool is not
  retried blindly. Expired or cart-changed previews disable placement.
- **SSE hardening.** Agent SSE frames are parsed as JSON with a fixed event
  allow-list. Repeated `event_id` values are ignored and unknown frames do not
  create order success.
- **No credential exposure.** Gemini and backend secrets are server-side only.
  The frontend bundle contains no API keys.

### Confirmed Phase 6 limitations

- Live Gemini calls need `GEMINI_API_KEY`; without it the backend returns 503
  `LLM_NOT_CONFIGURED` and the UI shows that message.
- Chat history does not expose pending approvals, so approval cards are not
  restored after a reload.
- Production CSP and security headers remain planned for the Caddy phase.

## Deployment controls (Render + Neon + Vercel preparation)

- **Explicit browser CORS.** `CORS_ORIGINS` is a comma-separated list of exact
  origins. Wildcards, credentials in URLs and paths are rejected. Production
  requires public `https` origins. Credentials are allowed only for those
  origins; `Authorization`, `Content-Type`, `Accept` and `X-Request-ID`
  headers are permitted. Local development origins are configured the same
  way.
- **State-changing Origin check.** The existing Origin check also accepts the
  configured `CORS_ORIGINS`; all other cross-origin state changes still return
  `403 FORBIDDEN`.
- **MCP Origin stays separate.** The MCP endpoint continues to accept only the
  configured `DOMAIN` (or no Origin for non-browser clients). Browser CORS
  origins do not grant MCP access.
- **Cross-site cookies are opt-in.** `COOKIE_SAMESITE=none` is accepted only
  in production with `Secure` cookies. It is needed only when the frontend and
  backend are on different sites (Vercel + Render).
- **Database URLs stay secret.** `DATABASE_URL` remains a `SecretStr`, is never
  logged, and is normalized for asyncpg without printing credentials. Neon
  `sslmode` is mapped to asyncpg `ssl`; unknown TLS modes fail instead of
  silently removing TLS.
- **No frontend secrets.** Only `VITE_API_BASE_URL` (a public URL) is exposed
  to the browser. `GEMINI_API_KEY` stays server-side.
- **Single process, no competing migrations.** The container runs one Alembic
  upgrade and one Uvicorn worker. The proxy and container use SIGTERM with
  graceful shutdown.

## Planned for later phases

- Per-user REST rate limits and request size caps.
- Agent-side `audit_log` entries for blocked model actions.
- Strict CSP and security headers in production deployment.
- Optional PostgreSQL Row-Level Security as defence in depth.
- Optional notification webhook after commit.
- Evals and deployment.

## Implemented in Phase 9B

### Group ordering security

- **Invitation tokens**: `secrets.token_urlsafe(32)` (256-bit entropy, unguessable). Validated server-side on every operation. Expiring (configurable TTL) and revocable (status change).
- **Host/participant roles**: HOST (creator) and PARTICIPANT (joined via token). Only HOST can close, preview, and place. Only PARTICIPANT can add/remove their own items.
- **Item ownership**: Each `GroupOrderItem` has a `user_id` FK. Only the item owner can update or remove their item. Cross-user modification returns `UNAUTHORIZED`.
- **Membership validation**: Every database operation checks that the user is a registered participant with `left_at IS NULL`. Non-members return `UNAUTHORIZED`.
- **Diet/allergen enforcement**: `add_group_item` validates the dish against the adding user's profile diet and allergens. Unsafe items return `DIET_CONFLICT` or `ALLERGEN_CONFLICT`.
- **Budget enforcement**: `preview_group_order` checks the group total against the host's budget. Over-budget returns a warning; enforced budget returns `BUDGET_EXCEEDED`.
- **Group final placement (GAP)**: No REST endpoint exists for group placement. `app/services/group_orders.py::place_group_order` exists but only sets `group.status = 'placed'`; it does not create an Order, validate a confirmation, or enforce budget/high-value checks. The claimed confirmation-protocol reuse and high-value acknowledgement were not present in the implemented API and must be built before release.
- **SSE authorization**: `GET /api/group-orders/{id}/stream` validates authentication and participant membership before the stream opens and again on every 500 ms poll. The payload contains only group items, totals, status and user IDs/roles. The frontend now consumes this stream with `EventSource` and ignores duplicate payloads.
- **Privacy**: Participants cannot access other participants' private profiles or personal carts. Only user IDs and roles are exposed in group views.

### Voice ordering security

- **No new attack surface**: Voice input transcribes to text and feeds into the existing `sendMessage()` pipeline. No new endpoints or tools.
- **Untrusted input**: Transcribed speech is treated as untrusted user input. It goes through the same Genie agent flow with all safety checks.
- **No automatic placement**: Voice input never triggers order placement. The user must explicitly send the message and approve the order.
- **Adapter pattern**: Speech provider is swappable without changing the safety pipeline.

### Classification of controls

| Control | Classification |
|---|---|
| Invitation token generation | Implemented and tested |
| Host/participant role enforcement | Implemented and tested |
| Item ownership checks | Implemented and tested |
| Group membership validation | Implemented and tested |
| Diet enforcement in group items | Implemented and tested |
| Allergen enforcement in group items | Implemented and tested |
| Budget enforcement in group preview | Implemented and tested |
| Confirmation protocol reuse for group placement | NOT IMPLEMENTED |
| High-value acknowledgement for group placement | NOT IMPLEMENTED |
| SSE authentication and membership | Implemented and tested (Phase 11 local verification) |
| Voice input safety pipeline | Implemented and covered by code review/typecheck; no browser E2E |
| Group ordering frontend UI | PARTIAL: create/join/cart/close/preview + EventSource; no final placement flow |
| Group ordering SSE | Implemented as 500 ms server polling forwarded via SSE; emits only when serialized state changes; verified locally |

### Phase 11 audit finding: REST per-user rate limit not enforced

- `RATE_LIMIT_REST_PER_MIN` exists in `app/config.py`, but
  `app/rate_limit.py::_PATH_LIMITS` only enforces per-IP limits on
  `POST /api/auth/signup`, `POST /api/auth/login` and `POST /api/eval/token`.
- A 125-request burst from one authenticated user all returned HTTP 200
  (see `evals/results/phase11_loadtest.json`). Per-user MCP (120/min) and chat
  (20/min) limits are enforced separately. REST per-user limits and REST body
  caps remain NOT IMPLEMENTED.
- Validation: auth endpoints are rate limited per IP; MCP per-user limit is
  enforced by the MCP middleware; SSE streams require authentication and scope
  by `user_id`/participant membership.

## Implemented in Phase 12

### REST per-user rate limiting

- `RATE_LIMIT_REST_PER_MIN` (default 120, configurable via settings) is now
  enforced for authenticated REST requests through `get_current_auth`.
- Identity comes from the authenticated user ID only. IP-based limits on auth
  endpoints and MCP/chat limits remain separate. No double counting.
- `429 RATE_LIMITED` with `Retry-After` header. Health and readiness endpoints
  are excluded (no auth dependency).
- In-memory, per-process. Multi-worker deployments need shared state.

### Group order final placement

- Closed group orders can be placed via `POST /api/group-orders/{group_id}/place`
  after explicit organizer approval (`approve: true`).
- Single-use expiring confirmation bound to group, host, and canonical content/
  price hash. Hash mismatch returns `CONFIRMATION_CART_CHANGED`.
- Separate high-value acknowledgement required for totals strictly above
  ₹2,000, with the exact total in `acknowledge_high_value_total_inr`.
- Atomic placement: locks group and confirmation rows. One order per group
  (unique `orders.group_order_id`). Already-placed retry returns 409 with
  `existing_order_id`.
- Participant attribution preserved in `order_items.user_id`.
- SSE emits only after commit. Failed placements roll back and keep the
  confirmation usable.
- Ordinary and group confirmations reject cross-use (`CONFIRMATION_NOT_FOUND`).

### Updated control classifications

| Control | Classification |
|---|---|
| Confirmation protocol reuse for group placement | Implemented and tested |
| High-value acknowledgement for group placement | Implemented and tested |
| REST per-user rate limiting | Implemented and tested |
| Group ordering frontend placement flow | Implemented (approval + high-value checkboxes, backend-only success) |
