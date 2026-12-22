# Twiggy Genie

Twiggy Genie is a food-ordering platform with a commerce API, an MCP server and
an AI ordering agent in one FastAPI service, backed by PostgreSQL.

**Current status: Phase 3 (remote MCP server, eight tools, authentication and integration).**
The repository contains the Phase 0 foundations, Phase 1 canonical models,
authentication, profiles, eval tokens, deterministic seeding and
prompt-injection scanning, plus Phase 2 restaurant search, menus, carts,
confirmation-bound ordering, the order-status simulator, cancellation, order
history and the order SSE stream, plus Phase 3 remote MCP server with exactly
eight tools, Streamable HTTP transport at `/mcp`, bearer-token authentication,
Origin validation, 64 KB body cap, per-user rate limiting, typed schemas and
structured errors. The Genie agent, the web app and evaluations remain planned.
See `docs/ARCHITECTURE.md`.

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
  rules/             Diet, allergen, ETA, hours, budget and cart-hash rules
  services/          Seed, profiles, restaurants, cart and order services
  simulator/         Pure order-status simulator
  db/migrations/     Alembic environment (Phase 1 initial revision)
tests/unit/          Rule, simulator, config, logging, error and database tests
tests/integration/   PostgreSQL-backed API, confirmation, isolation and race tests
tests/mcp/           MCP conformance, security, tool behaviour and concurrency tests
tests/e2e/           Placeholder for Phase 6 end-to-end tests
deploy/              Docker Compose (db + api)
docs/                Architecture and security documentation
scripts/ evals/ web/ data/ automations/   Dataset and later-phase assets
```

## Security notes

- No credentials are committed. `.env.example` holds placeholders only.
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
