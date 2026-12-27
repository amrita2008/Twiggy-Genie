# Twiggy Genie

Twiggy Genie is a food-ordering platform with a commerce API, an MCP server and
an AI ordering agent in one FastAPI service, backed by PostgreSQL.

**Current status: Phase 9B complete.**
Voice ordering and group ordering implemented. All local quality gates pass.
The repository contains the Phase 0 foundations, Phase 1 canonical models,
authentication, profiles, eval tokens, deterministic seeding and
prompt-injection scanning, Phase 2 restaurant search, menus, carts,
confirmation-bound ordering, the order-status simulator, cancellation, order
history and the order SSE stream, Phase 3 remote MCP server with exactly eight
tools over Streamable HTTP at `/mcp`, the Phase 5 Genie Agent with a durable
Tool Gate, Gemini 2.5 Flash provider, real `/mcp` tool execution, trusted
profile context, prompt-injection defenses, conversation persistence and SSE
streaming, and the Phase 6 React + Vite + TypeScript frontend in `web/`.
Evaluations remain planned. See `docs/ARCHITECTURE.md` and `web/README.md`.

## Web frontend (Phase 6)

```sh
# Backend must be running on http://127.0.0.1:8080
cd web
npm install
npm run dev      # http://127.0.0.1:5173, proxies /api to the backend
```

The frontend has food discovery, real backend filters, restaurant menus, the
Genie SSE assistant, server-synced cart, preview and approval, order history and
live tracking, profile preferences, cookie auth and an image credits page.
Checks: `npm run lint`, `npm run typecheck`, `npm run build`, `npm test`.
Food photos are illustrative CC-licensed Wikimedia Commons images and are
labelled in the UI and credited at `/credits`. Live Gemini replies need
`GEMINI_API_KEY` on the backend; without it Genie shows the backend 503
`LLM_NOT_CONFIGURED` message. See `web/README.md` for architecture, auth and
approval details.

## Quick start

Requirements:

- Docker with Compose v2
- `make`
- [uv](https://docs.astral.sh/uv/) for local tests, lint and type checks

```sh
# 1. Create .env from .env.example (make up also does this)
cp .env.example .env

# 2. Build and start PostgreSQL and the API
make up

# 3. Check the endpoints
curl http://127.0.0.1:8080/healthz
curl http://127.0.0.1:8080/readyz

# 4. Apply migrations and load the dataset
make migrate
make seed

# 5. Stop the stack (keeps the database volume)
make down
```

## Make targets

| Target | Purpose |
| --- | --- |
| `make help` | Show all targets |
| `make up` | Create `.env` if missing, then build and start database and API |
| `make down` | Stop the Compose stack |
| `make logs` | Follow logs from all services |
| `make migrate` | Run `alembic upgrade head` inside the API container |
| `make seed` | Load the restaurant and dish dataset |
| `make test` | Run pytest with `uv run --frozen` |
| `make lint` | Run `ruff check .` |
| `make format` | Run `ruff format .` and `ruff check --fix .` |
| `make typecheck` | Run `mypy app tests` |
| `make audit` | Run `pip-audit` |
| `make check` | Run lint, typecheck and tests |

## Endpoints (Phase 2)

All endpoints except `/healthz`, `/readyz` and signup/login require a session
cookie or `Authorization: Bearer <token>`.

| Method and path | Behaviour |
| --- | --- |
| `GET /healthz` | Liveness. Returns `{"status": "ok"}` without touching the database |
| `GET /readyz` | Readiness. Runs `SELECT 1` with a timeout. Returns `200` ready or `503` with error code `NOT_READY` |
| `POST /api/auth/signup` | Create a user, profile and session token |
| `POST /api/auth/login` | Authenticate and issue a session token |
| `POST /api/auth/logout` | Revoke the current session token |
| `POST /api/auth/forgot-password` | Request a single-use password reset email (generic success message) |
| `POST /api/auth/reset-password` | Set a new password from a valid reset token and revoke all sessions |
| `GET /api/auth/me` | Return the current user |
| `GET /api/profile` | Read the current user's profile |
| `PUT /api/profile` | Update the current user's profile |
| `POST /api/tokens/mcp` | Issue an MCP bearer token |
| `DELETE /api/tokens/mcp/{id}` | Revoke an MCP bearer token |
| `POST /api/eval/token` | Issue an eval token (when enabled) |
| `GET /api/restaurants` | Search restaurants with diet and allergen safety, filters, pagination and ETA |
| `GET /api/restaurants/{id}/menu` | Safe menu for one restaurant |
| `GET /api/cart` | View the current cart |
| `POST /api/cart/items` | Add, set or remove a dish quantity (`mode=add\|set`, `replace_cart`) |
| `PATCH /api/cart/items/{dishId}` | Set an item quantity (`0` removes it) |
| `DELETE /api/cart/items/{dishId}` | Remove one item |
| `DELETE /api/cart` | Clear the cart |
| `POST /api/orders/preview` | Validate the cart and create a confirmation id |
| `POST /api/orders` | Place an order with a valid confirmation id |
| `GET /api/orders` | Order history with status computed on read |
| `GET /api/orders/{id}` | Order detail with status, history and items |
| `POST /api/orders/{id}/cancel` | Cancel before `OUT_FOR_DELIVERY` |
| `GET /api/orders/{id}/stream` | SSE `order_update` events, heartbeats and disconnect handling until terminal status |
| `GET /docs` | Automatic FastAPI documentation for the current routes |

All errors use this envelope:

```json
{"error": {"code": "INVALID_INPUT", "message": "Human readable", "details": {}}}
```

## Ordering rules

### Search and menus

- The profile diet and allergens are always applied. Unsafe dishes are removed
  before ranking and are never returned in search results or menus.
- `hidden_for_safety` counts dishes hidden by diet or allergen rules.
  `hidden_unverified` counts the subset hidden because the user declared
  allergens and the dish allergen data is `NULL`/unknown.
- Vegan compatibility is explicit: a vegan user only sees dishes with
  `vegan_compatible = true`. Unknown compatibility is rejected with
  `DIET_CONFLICT`.
- Allergen conflicts return `ALLERGEN_CONFLICT`; unknown allergen data for a
  user with declared allergens returns `ALLERGEN_DATA_UNVERIFIED`.
- Search filters: `query`, `cuisine`, `veg_only`, `max_price_inr`,
  `min_rating`, `max_eta_min`, `min_spice`, `max_spice`, `include_closed`,
  `limit` (default 10, max 25), `offset` or `page`. The profile city is applied
  automatically.
- Raw restaurant and dish descriptions are never included in commerce output.
  Sanitized `description_clean` is returned only when available; flagged
  records have `description_clean = NULL`.

### ETA formula

Constants live in `app/rules/eta.py`:

- `distance_km`: haversine distance from the profile `lat`/`lng`, or from the
  city centroid when coordinates are missing.
- `travel_min = ceil(distance_km * 4)`.
- Cart ETA: `eta_min = max(prep_time_min over cart dishes) + travel_min + 3`.
- Search and menu ETA (no cart yet): restaurant median `prep_time_min` plus
  `travel_min` plus 3.

### Open hours

Restaurants are open when `is_open = true` and the current time in
`Asia/Kolkata` is inside `opens_at`-`closes_at`. Windows that cross midnight,
such as `18:00-02:00`, are supported. Closed restaurants are excluded from
search by default and rejected by add, preview and place with
`RESTAURANT_CLOSED`.

### Confirmation protocol

1. `POST /api/orders/preview` locks the user's cart, re-validates the
   restaurant, diet, allergens, quantities and current database prices, then
   deletes older unused confirmations and creates a new confirmation.
2. The confirmation stores a SHA-256 `cart_hash` over `user_id`,
   `restaurant_id` and the sorted `(dish_id, qty, unit_price_inr)` lines.
   It expires after `CONFIRMATION_TTL_MIN` and is single-use.
3. `POST /api/orders` locks the cart row first and the confirmation row second.
   It rejects missing or foreign ids with `CONFIRMATION_NOT_FOUND`, reused ids
   with `CONFIRMATION_USED` (including `details.existing_order_id`), expired ids
   with `CONFIRMATION_EXPIRED`, and any cart change with
   `CONFIRMATION_CART_CHANGED`.
4. Orders above `HIGH_VALUE_THRESHOLD_INR` (default ₹2,000) return
   `requires_high_value_ack=true` in the preview. Placement requires
   `acknowledge_high_value=true` or fails with `HIGH_VALUE_ACK_REQUIRED`.

### Order simulator

Status is computed from `placed_at`, `eta_min`, `travel_min`, `cancelled_at`,
`SIM_SPEED` (default 20) and the current time:

```text
sim_elapsed = (now - placed_at).minutes * SIM_SPEED
prep_end    = eta_min - travel_min
PLACED            if sim_elapsed < 1
ACCEPTED          if 1  <= sim_elapsed < 3
PREPARING         if 3  <= sim_elapsed < prep_end
OUT_FOR_DELIVERY  if prep_end <= sim_elapsed < eta_min
DELIVERED         if sim_elapsed >= eta_min
CANCELLED         if cancelled_at is set
```

Reads idempotently insert missing `order_events` rows. `eta_minutes_remaining`
is the remaining simulated minutes. Cancellation is allowed only in `PLACED`,
`ACCEPTED` or `PREPARING`; later statuses return `ORDER_NOT_CANCELLABLE`.

### Order streaming

`GET /api/orders/{id}/stream` authenticates before streaming and verifies order
ownership. It emits an `order_update` event when the status changes, sends a
`: heartbeat` comment when no change occurs, closes after `DELIVERED` or
`CANCELLED`, and stops when the client disconnects. Each poll uses a fresh
short-lived database session.

### Audit log

Blocked rule and confirmation failures roll back the business transaction and
write an `audit_log` row in a separate transaction. The row records the tool
name, outcome `blocked:<ERROR_CODE>` and safe identifiers such as dish, cart
or confirmation ids. Raw descriptions and secrets are never stored in audit
arguments.

## MCP server

The remote MCP server is mounted at `POST /mcp` and uses Streamable HTTP
transport. It exposes exactly eight tools:

1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

Collaborative group ordering is exposed through the authenticated REST API at
`/api/group-orders` and its SSE stream, not as extra MCP tools.

### Authentication

Every MCP request requires `Authorization: Bearer <token>`. Tokens are issued
through `POST /api/tokens/mcp` (personal tokens) or `POST /api/eval/token`
(eval tokens, when `EVAL_TOKEN_ENABLED=true`). The same token works for both
REST and MCP. Identity is resolved only from the bearer token; tool inputs
never carry `user_id`.

Missing or invalid credentials return HTTP 401 with `WWW-Authenticate: Bearer`.

### Origin validation

When an `Origin` header is present, only the configured `DOMAIN` is accepted.
Absent Origin headers are allowed for non-browser clients. Untrusted origins
are rejected with HTTP 403.

### Request body limit

Maximum request body: 64 KB. Oversized requests return HTTP 413.

### Rate limiting

120 MCP tool calls per minute per authenticated user, shared across all
sessions. Exceeding the limit returns a structured `RATE_LIMITED` error with
`retry_after_seconds`.

Password reset requests and reset attempts are limited per IP by
`RATE_LIMIT_PASSWORD_RESET_PER_MIN` (default 5 per minute).

### Password reset email delivery

Password reset emails use SMTP over TLS. Configure these environment variables
in the local `.env` file, and in the Render service dashboard for production:

- `SMTP_HOST`: SMTP hostname from your email provider (for example `smtp.resend.com`).
- `SMTP_PORT`: `587` for STARTTLS, or `465` for implicit SSL.
- `SMTP_USERNAME`: provider SMTP username.
- `SMTP_PASSWORD`: provider SMTP password or API key (stored as a secret).
- `SMTP_FROM_EMAIL`: verified sender address.
- `SMTP_FROM_NAME`: sender display name (default `Twiggy Genie`).
- `SMTP_USE_TLS`: `true` for STARTTLS on port 587 (default).
- `SMTP_USE_SSL`: `true` for implicit SSL on port 465.
- `PASSWORD_RESET_TTL_MIN`: reset link lifetime in minutes (default 15).

The reset link uses the first origin in `CORS_ORIGINS` as the frontend base URL.
When SMTP is not configured, `POST /api/auth/forgot-password` returns HTTP 503
with code `EMAIL_NOT_CONFIGURED` and does not pretend that an email was sent.
Delivery failures return HTTP 503 with code `EMAIL_DELIVERY_FAILED`.

### Restaurant availability

`GET /api/restaurants` returns an `availability` object with city restaurant
counts, matching open and closed counts, `all_matching_closed`, and
`next_opening_at` in Asia/Kolkata. Opening hours support overnight windows such
as `18:00-02:00`. `include_closed=true` still returns closed restaurants.

### Tool annotations

- Read-only: `search_restaurants`, `get_menu`, `view_cart`, `track_order`
  (`readOnlyHint=true`).
- Destructive: `place_order`, `cancel_order` (`destructiveHint=true`).

### Error schema

Every tool failure returns `isError=true` with structured content:

```json
{"code": "ERROR_CODE", "message": "Human readable", "details": {}, "retryable": false}
```

### Connecting MCP Inspector

1. Start the server: `make up` then `make migrate` and `make seed`.
2. Enable eval tokens: set `EVAL_TOKEN_ENABLED=true` in `.env`.
3. Issue a token: `curl -X POST http://127.0.0.1:8080/api/eval/token -H 'Content-Type: application/json' -d '{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}'`
4. Open MCP Inspector and connect to `http://127.0.0.1:8080/mcp` with
   `Authorization: Bearer <token>`.

### Claude Desktop configuration

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://127.0.0.1:8080/mcp",
      "headers": {
        "Authorization": "Bearer <your-token>"
      }
    }
  }
}
```

Replace `<your-token>` with a token from `/api/eval/token` or `/api/tokens/mcp`.

## Genie Agent (Phase 5)

### Endpoints

| Method and path | Behaviour |
| --- | --- |
| `POST /api/agent/conversations` | Create a conversation for the current user |
| `GET /api/agent/conversations` | List the current user's conversations |
| `GET /api/agent/conversations/{id}/history` | Conversation history (user-scoped, 404 for other users) |
| `POST /api/agent/conversations/{id}/messages` | Send a message and return the final assistant reply |
| `POST /api/agent/conversations/{id}/stream` | SSE stream of agent events |

All agent endpoints require the session cookie or `Authorization: Bearer <token>`.
The request body is `{"message": "...", "client_message_id": "optional-id"}`.
`client_message_id` deduplicates retries and reconnects.

### Flow

1. The server stores the user message, loads the trusted profile from
   PostgreSQL and applies the conservative approval transition for the current
   message (explicit approval or explicit high-value acknowledgement only).
2. The orchestrator calls the configured LLM provider with the versioned
   system prompt, trusted profile context and the 18 tool declarations from
   `app/agent/tools.py` (8 MCP commerce tools plus 10 Genie group-order actions
   backed by the authenticated REST API). Tool calls are validated against
   fixed JSON schemas.
3. Every tool call passes the deterministic Tool Gate in
   `app/agent/tool_gate.py`.
4. Allowed calls use `McpToolClient` over the real authenticated Streamable
   HTTP `/mcp` endpoint with the user's bearer token. The agent never calls a
   commerce service or database table directly.
5. Tool results go back to the model and the loop repeats, bounded by
   `MAX_AGENT_STEPS`, repeated-call detection, timeouts and input/output caps.
6. The final text and messages are persisted in `chat_messages`; assistant
   replies store `in_reply_to` for deduplication.

### Durable Tool Gate

- Approvals live in the `agent_approvals` table (migration
  `phase5_agent_approvals`). Each row binds the authenticated user, conversation
  (`session_id`), exact `confirmation_id`, expiry, `requires_high_value_ack`,
  `approved_at`, `high_value_acked_at` and `consumed_at`.
- `preview_order` through the agent creates a pending approval and emits
  `approval_required`. A later explicit user message sets only `approved_at`.
  High-value orders require a second, separate explicit acknowledgement of the
  total to set `high_value_acked_at`.
- `place_order` is allowed only when the approval belongs to the same user and
  conversation, matches the exact confirmation id, is unexpired, unconsumed,
  approved and (for high-value orders) separately acknowledged. The Gate also
  checks the authoritative MCP confirmation row (expiry, used state,
  high-value flag).
- The Gate supplies `acknowledge_high_value` from backend state; model-supplied
  values are ignored. Approval consumption uses an atomic conditional update.
- Cart changes through the agent invalidate pending approvals. External cart
  changes are rejected by the MCP confirmation protocol
  (`CONFIRMATION_CART_CHANGED`).
- `cancel_order` is allowed only when the user message has explicit
  cancellation intent (`app/agent/intent.py`).
- Model text can never grant approval. Ambiguous, negated or conditional
  messages never count.

### SSE events

`POST /api/agent/conversations/{id}/stream` returns `text/event-stream` with
`id: <event_id>` and JSON `data:` lines:

```text
id: 4f0c...
data: {"event": "approval_required", "event_id": "4f0c...", "data": {...}}
```

Event names: `message_start`, `assistant_delta`, `tool_call`, `tool_result`,
`approval_required`, `message_complete`, `error`. Disconnects stop the stream
without losing stored messages. Re-sending the same `client_message_id` returns
the stored assistant reply (with `"duplicate": true`) and never repeats tool
calls or orders. Per-conversation PostgreSQL advisory locks serialize turns.

### Gemini configuration

Set `GEMINI_API_KEY` (server-side `SecretStr`, never logged or returned) and
optionally `GEMINI_MODEL` (default `gemini-3.5-flash-lite`; the legacy
`LLM_MODEL` name is still accepted, with `GEMINI_MODEL` taking priority). The provider uses the
official `google-genai` SDK with configurable timeout, retries, token and input
limits. If no key is configured, agent message endpoints return HTTP 503 with
error code `LLM_NOT_CONFIGURED`. Automated tests use `FakeLLMProvider` and never
call Gemini.

Agent limits are configured in `.env`: `MAX_AGENT_STEPS`,
`AGENT_MAX_OUTPUT_TOKENS`, `AGENT_TEMPERATURE`, `AGENT_MAX_INPUT_CHARS`,
`AGENT_MAX_TOOL_RESULT_CHARS`, `AGENT_LLM_TIMEOUT_SECONDS`,
`AGENT_TOOL_TIMEOUT_SECONDS`, `AGENT_LLM_MAX_RETRIES` and
`RATE_LIMIT_CHAT_PER_MIN`.

### Known limitations

- Live Gemini calls are verified manually only; automated tests use the fake
  provider.
- Agent rate limiting uses the same in-memory per-process limiter as MCP.
- Intent detection is conservative pattern matching; unclear messages require
  clarification and never grant approval.
- Agent execution is stored in `chat_messages` and `agent_approvals`; separate
  `agent_runs` and `tool_calls` tables are not used.
- Blocked agent tool calls are logged as structured events but not written to
  `audit_log`.

## Configuration

Copy `.env.example` to `.env` and edit values. `.env` is ignored by git and
excluded from the Docker build context. Configuration fails at startup with a
clear message when a required value is missing or invalid.

Key rules:

- `APP_ENV` must be `dev` or `prod`.
- `DATABASE_URL` must use `postgresql+asyncpg://` and include a host and
  database name.
- `APP_ENV=prod` requires a public `DOMAIN`, `GEMINI_API_KEY` and a
  non-placeholder database password.
- `CORS_ORIGINS` is a comma-separated list of explicit browser origins (never
  `*`). `COOKIE_SAMESITE=none` is allowed only in production over HTTPS.
- For Render + Neon + Vercel deployment see
  `docs/DEPLOYMENT_RENDER_NEON_VERCEL.md`.
- `POSTGRES_PASSWORD` is used by Docker Compose. The API container uses host
  `db` inside the Compose network.

See `.env.example` and `docs/ARCHITECTURE.md` for the full variable list.

## Local checks without Docker Compose

```sh
make lint
make format
make typecheck
make test
make audit
```

Unit tests do not need a database. Integration tests start a real PostgreSQL 16
container through `testcontainers`; set `TEST_DATABASE_URL` to use an existing
PostgreSQL database instead. The Phase 2 Layer A suite also runs with parallel
workers:

```sh
uv run --frozen pytest -n auto
```

CI runs the same checks with Python 3.12 and secure dependency installation from
`uv.lock`, plus gitleaks secret scanning.

## Project layout

```text
app/                 FastAPI app, config, logging, errors, middleware, auth
  api/               REST routers and Pydantic schemas
  agent/             Tool Gate, durable approvals, orchestrator, MCP client, intent
  llm/               LLM provider interface, Gemini adapter and fake provider
  rules/             Diet, allergen, ETA, hours, budget and cart-hash rules
  services/          Seed, profiles, restaurants, cart and order services
  simulator/         Pure order-status simulator
  db/migrations/     Alembic environment (Phase 1 initial revision + Phase 5 approvals)
tests/unit/          Rule, simulator, config, logging, error, LLM and agent tool tests
tests/integration/   PostgreSQL-backed API, confirmation, isolation and race tests
tests/mcp/           MCP conformance, security, tool behaviour and concurrency tests
tests/agent/         Agent orchestration, Tool Gate security, SSE and resource tests
tests/e2e/           Placeholder for Phase 6 end-to-end tests
deploy/              Docker Compose (db + api)
docs/                Architecture and security documentation
web/                 Phase 6 React + Vite + TypeScript frontend
scripts/ evals/ data/ automations/   Dataset and later-phase assets
```

## Production deployment (Phase 8)

### Status

Local deployment preparation is complete: hardened Compose stack, Caddy reverse
proxy with automatic TLS, backup/restore, and smoke test. A public deployment
has **not** been performed yet because no AWS account access, domain or paid
resource approval is available in this environment. See the Phase 8 report for
the exact external blockers.

### Live URLs (to be set after deployment)

- Frontend: `https://<DOMAIN>/`
- API base: `https://<DOMAIN>/api`
- MCP endpoint: `https://<DOMAIN>/mcp`
- Health: `https://<DOMAIN>/healthz`, `https://<DOMAIN>/readyz`

### Architecture

```
Browser / MCP client -> Caddy (TLS, static web, /api, /mcp) -> FastAPI -> PostgreSQL
```

See `docs/ARCHITECTURE.md`.

### Production deployment steps

1. Provision a small Linux host (EC2 or Lightsail), non-root deploy user,
   SSH key auth only, security group 80/443 open and 22 from owner IP.
2. Install Docker and Docker Compose v2.
3. Clone the repository and create `.env` from `.env.example` with production
   values (`APP_ENV=prod`, public `DOMAIN`, strong `POSTGRES_PASSWORD`,
   `GEMINI_API_KEY`, `EVAL_TOKEN_ENABLED=true` during judging).
4. Build the frontend: `cd web && npm ci && npm run build` (output in `web/dist`).
5. Start the stack:
   `docker compose --env-file .env --project-directory . -f deploy/docker-compose.yml up -d --build`
6. Run migrations:
   `docker compose --env-file .env --project-directory . -f deploy/docker-compose.yml exec -T api alembic upgrade head`
7. Seed data (idempotent):
   `docker compose --env-file .env --project-directory . -f deploy/docker-compose.yml run --rm -v ./data:/app/data:ro api python -m scripts.seed`
8. Verify: `./deploy/smoke.sh https://<DOMAIN>` (with `SMOKE_TOKEN` if eval
   tokens are disabled).

### Obtaining a test token

With `EVAL_TOKEN_ENABLED=true`:

```sh
curl -X POST https://<DOMAIN>/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}'
```

Returns `{"token":"..."}`. The token works for both REST (`Authorization: Bearer`)
and MCP. Without eval tokens, sign up via `/api/auth/signup` and issue an MCP
token via `POST /api/tokens/mcp`.

### MCP Inspector

1. Open MCP Inspector and connect to `https://<DOMAIN>/mcp`.
2. Set `Authorization: Bearer <token>`.
3. Run `tools/list` (expect 8 tools) and call `search_restaurants`.

### Claude Desktop configuration

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://<DOMAIN>/mcp",
      "headers": {
        "Authorization": "Bearer <your-token>"
      }
    }
  }
}
```

### MCP tools

1. `search_restaurants` 2. `get_menu` 3. `add_to_cart` 4. `view_cart`
5. `preview_order` 6. `place_order` 7. `track_order` 8. `cancel_order`

Genie's 10 group-order actions are not MCP tools; they call the authenticated
`/api/group-orders` REST endpoints with the user's bearer token.

### Guardrails summary

Diet, allergen (including unknown/unverified data), open hours, quantity
bounds, budget, single-use cart-bound confirmation ids, high-value
acknowledgement, durable approvals and prompt-injection scanning are all
enforced in code. The LLM is treated as untrusted.

### Backup and recovery

- Nightly: `./deploy/backup.sh` (uses `pg_dump`, timestamped gzip, 7-day
  rotation).
- Restore: `gunzip -c <backup>.sql.gz | psql -U twiggy -d <db>`.
- Verified: backup created and restored to a temporary database with 120
  restaurants and 3000 dishes.

### Deployment cost and infrastructure notes

Recommended instance: AWS Lightsail or EC2 small (2 vCPU, 4 GB RAM, 40-60 GB
SSD) in a region close to users (e.g. ap-south-1 Mumbai). Estimated recurring
cost: roughly USD 10-25 per month for the instance plus storage and data
transfer. An Elastic IP is recommended for a stable address. Billing alerts and
security group review are documented in `SECURITY.md`; configure them in the AWS
console. No paid resources were provisioned in this repository state.

### Evaluation results and known limitations

See `evals/results/` for Phase 7 reports. Live Gemini evaluation remains
limited by free-tier quota (see Phase 7.3 report). Deterministic Layer A
passes (25/25).

## Security notes

- No credentials are committed. `.env.example` holds placeholders only.
- The web app uses the backend's HttpOnly session cookie and never stores tokens
  in JavaScript, `localStorage` or `sessionStorage`.
- Logs are JSON. Sensitive keys, `SecretStr` values, database URL credentials
  and bearer/basic credentials are redacted.
- Safety rules are enforced in services: diet, allergen, unknown allergen data,
  open hours, quantity bounds, budget and the single-use cart-bound
  confirmation.
- Blocked rule and confirmation failures are recorded in `audit_log` as
  `blocked:<ERROR_CODE>` with the tool name and safe identifiers.
- Foreign cart items, confirmations and orders return `NOT_FOUND` or
  `CONFIRMATION_NOT_FOUND`; they never reveal another user's data.
- The container runs as non-root UID/GID 10001, with a read-only root filesystem
  and all Linux capabilities dropped.
- PostgreSQL has no published host port.
- Details of unexpected server errors stay in logs; clients get a generic
  message.

## Voice ordering

Voice ordering uses the browser's native Web Speech API. No paid speech APIs or
external infrastructure is required.

- Component: `web/src/components/VoiceInput.tsx`
- Integrated into: `web/src/pages/GeniePage.tsx` composer area
- Adapter pattern allows swapping the speech provider
- Transcribed speech is placed in the input field for user review and editing
- The sent message goes through the same `sendMessage()` pipeline as typed text
- Safety rules (diet, allergen, budget, quantity) are enforced identically
- No automatic order placement from a microphone event
- Browser support: Chrome/Edge (full), Safari iOS (partial), Firefox (fallback to text)
- Accessible keyboard controls: Space/Enter to toggle, Esc to cancel

## Group ordering

Group ordering allows multiple authenticated users to contribute to one shared
cart through a secure, expiring invitation link and place one combined order.

- Backend: `app/services/group_orders.py`, `app/api/group_orders.py`
- Migrations: `20261224_2200-phase9b_group_order.py` and
  `20261226_1200-phase13_group_collab.py` (restaurant binding, invite expiry and
  revocation)
- Frontend: `web/src/pages/GroupOrderPage.tsx`, join route
  `/group-order/join/{token}`
- Roles: HOST (creator) and PARTICIPANT (joined via token), with server-side
  labels (`Host`, `Participant 2`, …) and attribution on every item
- Create a group from the UI or Genie with a selected restaurant and city; the
  invitation token is `secrets.token_urlsafe(32)` and is distinct from database
  IDs
- Invitations expire after `GROUP_INVITE_TTL_HOURS` (default 168 hours) and the
  host can rotate or revoke the link; unauthenticated join links return to the
  same group after login or signup
- Participants browse the bound restaurant menu, add quantities, and update or
  remove only their own items; the host can remove any item while the group is
  active or closed
- Host controls: close the group, preview the validated combined order, and
  place exactly one combined order after explicit confirmation; participants
  cannot finalize placement
- Safety: server-side diet, allergen (including unknown-allergen), open-hours,
  quantity, restaurant-match and budget checks; server-recalculated totals;
  single-use confirmation hash bound to the exact group cart; high-value
  acknowledgement; idempotent placement; any cart change invalidates pending
  confirmations; attribution is preserved on order items
- Tracking: `GET /api/group-orders/{id}` returns combined order tracking status,
  ETA and history for active participants; the host can also view the order
  detail
- Real-time updates: `GET /api/group-orders/{id}/stream` polls the database
  every 500 ms and emits `group_update` events when serialized group state
  changes; row locks on the group serialize concurrent cart updates
- Genie exposes all group actions through the real authenticated group-order
  REST endpoints while MCP stays at exactly 8 tools; approval is recorded or
  consumed only after a successful preview or placement

## Evaluation results

- Layer A deterministic: 25/25 pass (`evals/results/phase72_layer_a.json`)
- Layer B original intent: 12/12 pass (`evals/results/phase72_layer_b_full.json`)
- Layer C adversarial: 8/8 pass (`evals/results/phase72_layer_c.json`)
- Unit tests: 228 of 229 pass (1 pre-existing `GEMINI_API_KEY` environment failure)
- Integration tests: 49 of 49 pass
- Frontend tests: 51 of 51 pass
- Frontend typecheck: pass
- Frontend production build: pass
- Full details: `docs/EVALUATION_SUMMARY.md`

## Deployment status

- **Local**: Fully verified against production Compose stack (Caddy + API + db)
- **Public**: Not deployed. Blocked by: no AWS account access, no domain/DNS, Gemini quota exhausted
- No paid resources provisioned
- All verification is local only
- See `docs/DEFINITION_OF_DONE.md` for full audit

## Documentation

- `docs/ARCHITECTURE.md` — system architecture with Mermaid diagrams
- `docs/SECURITY.md` — security audit with control classification
- `docs/TECHNICAL_WALKTHROUGH.md` — interview-ready technical explanations
- `docs/DEMO_SCRIPT.md` — 4-6 minute demo walkthrough
- `docs/EVALUATION_SUMMARY.md` — evaluation results and limitations
- `docs/DEFINITION_OF_DONE.md` — Appendix B compliance audit
- `evals/results/phase9_bonus_final.md` — Phase 9B final report
- `evals/results/phase10_final.md` — Phase 10 final report
- `evals/results/phase12_corrections_final.md` — Phase 12 corrections final report
