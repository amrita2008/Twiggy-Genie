# Twiggy Genie Architecture

This document describes the Twiggy Genie architecture and separates what is
implemented through Phase 2 from what is planned for later phases.

Status legend:

- **Implemented** — code exists in this repository and is covered by tests.
- **Planned** — described by the build specification, not built yet.

## 1. System overview

Twiggy Genie is a food-ordering platform with three integrated parts:

1. **Twiggy Commerce API** — restaurants, menus, carts, orders and business rules.
2. **Twiggy MCP Server** — a remote Streamable HTTP MCP endpoint at `/mcp` with
   exactly eight tools and a bearer token per user.
3. **Genie** — a chat agent that orders food by calling the same MCP tools.

The target deployment is one FastAPI process that hosts REST, MCP and Genie,
backed by PostgreSQL 16. A Caddy reverse proxy serves the static web build and
forwards `/api/*` and `/mcp*` to the API.

```mermaid
graph TB
    subgraph Client
        Browser[Browser / Web App]
        MCPClient[External MCP Client]
    end
    subgraph Proxy
        Caddy[Caddy Reverse Proxy]
    end
    subgraph API[FastAPI Service]
        REST[REST Routers /api/*]
        MCP[MCP Server /mcp 8 tools]
        Agent[Genie Agent]
        Services[Service Layer]
        DB[SQLAlchemy / PostgreSQL]
    end
    subgraph Storage
        PG[(PostgreSQL 16)]
    end
    Browser --> Caddy
    MCPClient --> Caddy
    Caddy --> REST
    Caddy --> MCP
    REST --> Services
    MCP --> Services
    Agent --> MCP
    Services --> DB
    DB --> PG
```

```
Browser / external MCP clients
        |
        v
   Caddy (TLS, static web, /api, /mcp)            <- Planned (Phase 8)
        |
        v
  FastAPI service "twiggy"                        <- Phase 0 skeleton implemented
  |  REST routers (/api/*)                        <- Implemented (Phases 1-2)
  |  MCP server (/mcp, 8 tools)                   <- Implemented (Phase 3)
  |  Genie agent (loopback MCP client)            <- Implemented (Phase 5)
  |  Service layer: rules, guardrails, confirms   <- Implemented (Phase 2 core)
  |  Repository layer (SQLAlchemy, user_id scope) <- Implemented (Phases 1-2)
  |  Config, logging, health, error envelope      <- Implemented (Phase 0)
        |
        v
  PostgreSQL 16 (private Compose network)         <- Phase 0 foundation implemented
```

### Phase 0 implemented scope

| Area | Files | Status |
| --- | --- | --- |
| Settings and fail-fast validation | `app/config.py` | Implemented |
| Structured JSON logging and redaction | `app/logging.py` | Implemented |
| Standard error envelope | `app/errors.py` | Implemented |
| Request ID and request logging | `app/middleware.py` | Implemented |
| App factory, lifespan, `/healthz`, `/readyz` | `app/main.py` | Implemented |
| Async engine and session factory | `app/db/session.py` | Implemented |
| Alembic initial revision | `alembic.ini`, `app/db/migrations/` | Implemented (Phase 1) |
| Container and Compose foundation | `Dockerfile`, `deploy/docker-compose.yml` | Implemented |
| Developer commands | `Makefile` | Implemented |
| CI pipeline | `.github/workflows/ci.yml` | Implemented |
| Secret scanning config | `.gitleaks.toml` | Implemented |
| Foundation tests | `tests/unit/`, `tests/integration/` | Implemented |

Phase 1 adds canonical models, authentication, profiles, eval tokens, the initial
Alembic revision, deterministic seeding and prompt-injection scanning.

### Phase 2 implemented scope

| Area | Files | Status |
| --- | --- | --- |
| Diet, allergen, ETA, hours, budget and cart-hash rules | `app/rules/` | Implemented |
| Order-status simulator | `app/simulator/` | Implemented |
| Search and safe menus | `app/services/restaurants.py`, `app/api/restaurants.py` | Implemented |
| Cart operations with row locks | `app/services/cart.py`, `app/api/cart.py` | Implemented |
| Confirmation, placement, history, cancel, SSE | `app/services/orders.py`, `app/api/orders.py` | Implemented |
| Layer A unit and integration tests | `tests/unit/`, `tests/integration/` | Implemented |

MCP tools are implemented in Phase 3 and the Genie agent is implemented in
Phase 5. The web app and evaluations remain planned.

## 2. Component responsibilities

### Implemented in Phase 0

- **Application factory (`app/main.py`)** — loads validated settings, configures
  logging, creates one `Database` object, installs middleware and exception
  handlers, and exposes liveness and readiness probes. The factory accepts
  explicit settings, so tests and future entry points do not rely on hidden
  global state.
- **Configuration (`app/config.py`)** — Pydantic v2 settings read from environment
  variables and an optional `.env` file. Startup fails on missing or invalid
  configuration. Secrets are `SecretStr` values and validation errors do not
  echo input values.
- **Logging (`app/logging.py`)** — structlog JSON output for both structlog and
  standard-library loggers (uvicorn, SQLAlchemy, Alembic). A processor redacts
  sensitive keys, `SecretStr` values, database URL credentials and bearer/basic
  credentials in text. The Uvicorn access logger and HTTP client loggers are
  held at WARNING because their INFO records contain full request URLs with
  query strings; the request middleware logs the safe method, path, status and
  duration instead.
- **Error handling (`app/errors.py`)** — every error uses the envelope
  `{"error": {"code", "message", "details"}}`. Validation failures do not echo
  raw input. Unexpected exceptions return a generic `INTERNAL` message; details
  stay in logs.
- **Request context (`app/middleware.py`)** — pure ASGI middleware that assigns
  or validates `X-Request-ID`, binds it to the logging context, adds it to the
  response, and logs method, path, status and duration. Query strings, headers
  and bodies are not logged.
- **Database foundation (`app/db/session.py`)** — one async SQLAlchemy engine
  and session factory per application instance. `ping()` runs `SELECT 1` under
  `asyncio.timeout`, so readiness checks cannot hang indefinitely.
- **Health endpoints (`app/main.py`)**:
  - `GET /healthz` is liveness only. It never touches PostgreSQL.
  - `GET /readyz` checks PostgreSQL with a timeout. It returns `200` with
    `{"status": "ready", "checks": {"database": "ok"}}` or `503` with the
    standard error envelope and code `NOT_READY`.
- **Alembic (`alembic.ini`, `app/db/migrations/env.py`)** — async migration
  environment that reads `DATABASE_URL` from settings. The Phase 1 initial
  revision creates the canonical schema.

### Planned components

- **REST routers (`app/api/`)** — auth, profile, tokens and eval token
  implemented in Phase 1; search, menu, cart, orders and order SSE implemented
  in Phase 2; chat SSE and preferences planned.
- **Auth (`app/auth/`)** — argon2id passwords, opaque hashed tokens, session
  cookies and bearer authentication. Implemented in Phase 1.
- **Domain and rules (`app/domain/`, `app/rules/`)** — diet (including vegan),
  allergen, city, ETA, open hours, budget and cart-hash rules implemented.
- **Services and repositories (`app/services/`)** — deterministic dataset
  seeding in Phase 1; restaurant search/menus, cart operations, confirmation
  protocol, order lifecycle and user-scoped queries implemented in Phase 2.
- **Order simulator (`app/simulator/`)** — pure status function of timestamps
  and `SIM_SPEED`, with idempotent `order_events` syncing on reads. Implemented.
- **Sanitizer (`app/sanitize/`)** — seed-time prompt-injection scanner and
  cleaned-text output implemented in Phase 1; untrusted-text wrapper planned.
- **MCP server (`app/mcp/`)** — eight tools, typed schemas, bearer auth,
  Origin check, 64 KB body cap, per-user rate limits, error mapping and audit
  log. Implemented in Phase 3.
- **Genie agent (`app/agent/`)** — implemented in Phase 5: `tool_gate.py`
  (deterministic gate), `approvals.py` (durable `agent_approvals` lifecycle),
  `intent.py` (conservative approval/high-value/cancel detectors), `tools.py`
  (fixed tool specs and JSON-schema validation), `mcp_client.py` (authenticated
  loopback MCP client), `conversation.py` (persistence, ownership, advisory
  lock, dedup), `orchestrator.py` (bounded loop and SSE events), `app/llm/`
  (`LLMProvider`, `GeminiProvider`, `FakeLLMProvider`) and `app/api/agent.py`
  (conversation, message and real SSE endpoints).
- **Notifications (`app/notify/`)** — optional n8n webhook after commit. Not
  implemented.
- **React web app (`web/`)** — streaming chat, cart panel and order tracker. Not
  implemented.
- **Evaluation runner (`evals/`, `scripts/`)** — datasets, intents and runners.
  Not implemented.
- **Caddy and production deployment (`deploy/`)** — TLS proxy and host hardening.
  Not implemented; Phase 0 Compose contains only `db` and `api`.

## 3. Request and data flow

### Current flow (Phases 0-2)

```
HTTP request
  -> RequestContextMiddleware: request ID, start timer
  -> FastAPI router
       /healthz -> 200 {"status": "ok"}
       /readyz  -> Database.ping(timeout)
                      success -> 200 ready
                      failure -> 503 NOT_READY envelope
       unknown  -> HTTPException handler -> envelope (404/405/...)
       AppError -> AppError handler -> envelope
       validation error -> 400 INVALID_INPUT envelope, no raw input
       unexpected -> 500 INTERNAL envelope, details in logs only
  -> RequestContextMiddleware: JSON http_request log, X-Request-ID header
  -> HTTP response
```

The database connection is not opened at startup. The async engine is created
without network I/O; the first real connection happens on the first readiness
check (or the first database query in later phases). Shutdown disposes the
engine through the FastAPI lifespan.

### Commerce flow (Phase 2)

```
REST request (cookie or bearer token)
  -> CurrentAuth resolves user_id from api_tokens
  -> thin router (app/api)
  -> service layer (app/services): rules, locks, confirmations
  -> SQLAlchemy queries scoped by user_id
  -> PostgreSQL
```

Search and menu requests filter dishes through diet and allergen rules before
building output. Only sanitized `description_clean` may be exposed; raw
descriptions never leave the service. Cart mutations lock the user's cart row
first. Previews lock the cart and create a single-use confirmation bound to a
cart hash. Placement locks the cart then the confirmation, re-validates the
cart, inserts the order, items and first event, marks the confirmation used,
empties the cart and commits. Order reads compute status with the pure
simulator and idempotently insert missing `order_events` rows. Blocked
business outcomes roll back and write an `audit_log` row in a new transaction.

### MCP and Genie flow (Phases 3-5, implemented)

```
MCP client / Genie
  -> POST /mcp with bearertoken (or REST with session token)
  -> thin adapter (MCP tool or REST handler)
  -> service layer: validation, guardrails, confirmations
  -> repository layer: SQLAlchemy query scoped by user_id
  -> PostgreSQL
```

Genie calls `POST /mcp` on loopback with the signed-in user's token, so the
agent has exactly the same permissions and limits as an external MCP client.
Before any tool call, the server-side Tool Gate checks durable approvals,
confirmation state and explicit user intent. Model text cannot grant approval.

## 4. Why REST, MCP and Genie share one FastAPI service

- **Rules exist once.** Diet, allergen, budget, confirmation and injection rules
  live in the service layer. REST handlers and MCP tools are thin adapters over
  the same calls, so two surfaces cannot drift apart.
- **One deployable unit.** One process, one configuration, one database pool and
  one logging pipeline. In-memory rate limits and SSE state stay consistent.
- **Consistent identity.** REST cookies and MCP bearer tokens resolve to the same
  `api_tokens` lookup and the same `user_id` scoping in later phases.
- **Trade-off:** REST, MCP and Genie scale together, and a crash affects all
  three. For this project's single-host deployment this is simpler and safer
  than three services with duplicated rules or a shared rule library.

## 5. Why Genie calls MCP through loopback

- **Same tools guarantee.** Genie can only do what an external MCP client can
  do. It cannot bypass service rules; safety is enforced in code below the MCP
  boundary.
- **Schema source of truth.** Genie reads tool definitions from the MCP server's
  `tools/list`, so tool schemas stay in sync.
- **User isolation.** Genie uses the current user's token. Tools never accept a
  `user_id` argument.
- **Demo value.** The same tool surface powers the web chat and external MCP
  clients such as Claude Desktop or MCP Inspector.
- **Trade-off:** in-process HTTP calls add latency and need care with
  concurrency. The loopback path is designed for a single Uvicorn process and a
  generous connection pool. This flow is planned for Phase 5; Phase 0 only
  reserves the directory.

## 6. Database and repository architecture

### Implemented (Phases 0-2)

- Async SQLAlchemy engine (`postgresql+asyncpg`) with `pool_pre_ping=True`.
- `async_sessionmaker` with `expire_on_commit=False` and `autoflush=False`.
- Readiness probe uses `SELECT 1` with an `asyncio.timeout` bound.
- Engine disposal on application shutdown.
- Alembic async environment bound to the same settings; the Phase 1 initial
  revision creates all canonical Phase 1/2 tables.
- Compose PostgreSQL 16 service with a named volume and a `pg_isready`
  healthcheck. The database has no published host port; only the API container
  reaches it over the Compose network.
- Canonical tables implemented: users, profiles, api_tokens, restaurants,
  dishes, carts, cart_items, confirmations, orders, order_items, order_events,
  chat_sessions, chat_messages, audit_log and Phase 5 `agent_approvals`.
  Separate `agent_runs` and `tool_calls` tables are not used.
- Every query on user-owned data is scoped by `user_id`. Foreign ids return
  `NOT_FOUND` or `CONFIRMATION_NOT_FOUND`.
- Cart and confirmation operations lock the cart row first, then the
  confirmation row.
- Money is integer rupees (`_inr`); timestamps are `timestamptz`.
- Optional PostgreSQL Row-Level Security remains planned defence in depth.

## 6b. Sequence diagrams

### Normal order flow

```mermaid
sequenceDiagram
    participant U as User
    participant G as Genie (Frontend)
    participant A as FastAPI Agent
    participant L as Gemini LLM
    participant TG as Tool Gate
    participant M as MCP Server
    participant S as Commerce Service
    participant D as PostgreSQL

    U->>G: "Order 2 butter chicken"
    G->>A: POST /api/agent/conversations/{id}/messages
    A->>L: Send message + tool declarations
    L-->>A: function_call: search_restaurants
    A->>TG: Validate tool call
    TG-->>A: Allowed
    A->>M: POST /mcp (bearer token)
    M->>S: search_restaurants()
    S->>D: SELECT restaurants WHERE city = ...
    D-->>S: Results
    S-->>M: Restaurant list
    M-->>A: MCP result
    A->>L: Tool result
    L-->>A: function_call: add_to_cart
    A->>TG: Validate tool call
    TG-->>A: Allowed
    A->>M: POST /mcp (bearer token)
    M->>S: add_to_cart(dish_id, qty)
    S->>D: INSERT cart_item
    D-->>S: OK
    S-->>M: Cart updated
    M-->>A: MCP result
    A->>L: Tool result
    L-->>A: function_call: preview_order
    A->>TG: Validate tool call
    TG-->>A: Allowed
    A->>M: POST /mcp (bearer token)
    M->>S: preview_order()
    S->>D: INSERT confirmation (cart hash)
    D-->>S: Confirmation ID
    S-->>M: Confirmation + summary
    M-->>A: MCP result
    A->>L: Tool result
    L-->>A: Text: "Here is your order preview..."
    A-->>G: SSE: approval_required
    G-->>U: Show approval card
    U->>G: Click "Approve"
    G->>A: POST /api/agent/conversations/{id}/messages ("Yes, place order")
    A->>TG: Detect approval intent
    TG-->>A: Approved, set high_value_acked_at
    A->>L: Send message + approval context
    L-->>A: function_call: place_order(confirmation_id)
    A->>TG: Validate: approval exists, unexpired, unconsumed
    TG-->>A: Allowed
    A->>M: POST /mcp (bearer token)
    M->>S: place_order(confirmation_id)
    S->>D: Lock cart, lock confirmation, validate hash, insert order, mark used
    D-->>S: Order placed
    S-->>M: Order details
    M-->>A: MCP result
    A->>L: Tool result
    L-->>A: Text: "Order placed!"
    A-->>G: SSE: message_complete
    G-->>U: Show order confirmation
```

### Group ordering flow

```mermaid
sequenceDiagram
    participant H as Host
    participant P as Participant
    participant API as FastAPI
    participant S as Group Service
    participant D as PostgreSQL

    H->>API: POST /api/group-orders
    API->>S: create_group_order(host_user_id)
    S->>D: INSERT group_order + participant (host)
    D-->>S: Group ID + token
    S-->>API: {group_order_id, token}
    API-->>H: 200 {group_order_id, token}

    H->>P: Share invite link/token

    P->>API: POST /api/group-orders/join {token}
    API->>S: join_group_order(token, user_id)
    S->>D: Validate token, INSERT participant
    D-->>S: Joined
    S-->>API: {joined: true}
    API-->>P: 200 {joined: true}

    P->>API: POST /api/group-orders/{id}/items {dish_id, qty}
    API->>S: add_group_item(group_id, user_id, dish_id, qty)
    S->>D: Validate membership, diet, allergen, availability
    S->>D: INSERT group_order_item (user_id = participant)
    D-->>S: Item added
    S-->>API: {added: true}
    API-->>P: 200 {added: true}

    H->>API: GET /api/group-orders/{id}
    API->>S: get_group_order(group_id, host_user_id)
    S->>D: SELECT group + participants + items
    D-->>S: Group state
    S-->>API: {items, total, participants}
    API-->>H: 200 {group details}

    H->>API: POST /api/group-orders/{id}/close
    API->>S: close_group_order(group_id, host_user_id)
    S->>D: UPDATE status = 'closed'
    D-->>S: Closed
    S-->>API: {status: 'closed'}
    API-->>H: 200 {status: 'closed'}

    H->>API: POST /api/group-orders/{id}/preview
    API->>S: preview_group_order(group_id, host_user_id)
    S->>D: Validate all items, budget check
    S-->>API: {subtotal, budget, over_budget}
    API-->>H: 200 {preview}
```

## 7. Security boundaries

### Trust boundaries

- **The LLM is untrusted.** It can be manipulated by user text or dataset text.
  Safety rules, allergen checks, diet checks, budget limits, confirmations and
  order placement live in the service layer, never in prompts alone.
- **The user is identified only by a token.** Auth identity comes from the
  bearer token or session cookie, never from tool or request arguments.
- **Restaurant and dish text is untrusted data.** Seed-time scanning is
  implemented and raw descriptions are excluded from REST and MCP output.
  Phase 5 wraps user messages and prior tool metadata in delimited untrusted
  blocks, strips delimiter tags and keeps trusted profile data server-side.
- **External MCP clients are untrusted callers.** Planned: bearer auth, Origin
  check, 64 KB body cap, per-user rate limits and typed error mapping.
- **PostgreSQL is private.** It stays on the internal network and has no public
  port.

### Implemented controls (Phase 0)

| Control | Implementation |
| --- | --- |
| Fail-fast configuration | `Settings` validation raises at startup on missing or invalid values |
| No default secrets | Required `APP_ENV` and `DATABASE_URL`; no baked-in credentials |
| Secret handling | `SecretStr` for database URL, Gemini key and webhook URL; `hide_input_in_errors=True` |
| Production checks | `APP_ENV=prod` requires a public `DOMAIN`, `GEMINI_API_KEY` and a non-placeholder database password |
| Log redaction | Sensitive keys, nested values, `SecretStr`, URL credentials, bearer and basic auth text |
| No request secret logging | Middleware logs method, path, status and duration only; no query strings, headers or bodies. Uvicorn access and HTTP client INFO logs are suppressed because they include query strings |
| Safe error responses | Generic 500 message; validation details omit raw input |
| Readiness isolation | `/healthz` never touches the database; `/readyz` times out and reports without leaking connection details |
| Container hardening | Multi-stage build, pinned uv image, non-root UID/GID 10001, read-only root filesystem, dropped capabilities, `no-new-privileges` |
| Safe build context | `.dockerignore` excludes `.env`, git metadata, tests, docs, specs and caches |
| Secret scanning | `.gitleaks.toml` extends default rules with narrow allowlists for example placeholders and test passwords |
| Dependency audit | `pip-audit` in CI and Makefile |
| Locked dependencies | `uv.lock` committed; `uv sync --frozen` in CI and Docker build |

### Implemented controls (Phase 1)

- Argon2id passwords via `argon2-cffi`; opaque 256-bit tokens generated with
  `secrets.token_urlsafe(32)` and stored as SHA-256 hashes.
- Token expiry, revocation and token-kind checks; bearer or `twiggy_session`
  cookie identity resolution.
- Origin check and per-IP rate-limit middleware.
- Prompt-injection scanning at seed time; raw descriptions never returned by
  ordinary API output.
- Nullable, unknown-by-default `vegan_compatible` on dishes; unknown
  compatibility rejected for vegan users.

### Implemented controls (Phase 2)

- Diet, vegan, allergen and unknown-allergen checks are applied in search,
  menus, cart mutations, preview and placement.
- Closed restaurants are excluded from search by default and rejected by cart
  and order operations with `RESTAURANT_CLOSED`.
- Server-issued confirmation ids are single-use, expiring and bound to a
  SHA-256 cart hash over user, restaurant and sorted quantity/price lines.
- Cart row locks serialize cart mutations; placement locks cart then
  confirmation and re-validates the cart, prices, openness and safety.
- Reused confirmations return `CONFIRMATION_USED` with the existing order id;
  failed high-value acknowledgement leaves the confirmation unused.
- Order reads compute status and idempotently insert missing `order_events`.
- Order SSE streams require authentication, are scoped by `user_id`, send
  heartbeats, close at terminal status and stop on disconnect.
- Search supports `limit`, `offset` and `page` pagination with a 25-result cap.
- Sanitized `description_clean` is exposed only when available; raw
  descriptions never leave the service.
- Blocked rule and confirmation failures write `audit_log` rows with outcome
  `blocked:<ERROR_CODE>` and safe identifiers in a separate transaction.

### Implemented controls (Phase 5)

- Durable Tool Gate in `app/agent/tool_gate.py`: `place_order` requires an
  exact, unexpired, unconsumed, user- and conversation-bound approval and a
  valid MCP confirmation; high-value orders also require a separate explicit
  acknowledgement. The model's `acknowledge_high_value` value is ignored and
  replaced with backend state. Atomic consumption prevents replay.
- `cancel_order` is blocked without explicit user cancellation intent.
- Durable approval state in `agent_approvals` (migration
  `phase5_agent_approvals`); `preview_order` creates pending approvals and cart
  changes invalidate them.
- LLM output and tool arguments are validated against fixed schemas in
  `app/agent/tools.py`; unknown tools and repeated identical calls are blocked.
- Prompt-injection controls: versioned system prompt, trusted server-side
  profile context, delimited untrusted blocks with tag stripping, and safe
  failure messages. Tool results are structured MCP output only.
- Agent endpoints enforce ownership (404 for foreign conversations), input
  length caps, per-user rate limits and structured errors. Conversation turns
  use PostgreSQL advisory locks; `client_message_id` deduplicates retries and
  reconnects so orders are not placed twice.
- Real SSE endpoint emits `message_start`, `assistant_delta`, `tool_call`,
  `tool_result`, `approval_required`, `message_complete` and `error` events with
  `event_id` and SSE `id:` lines.

### Planned controls (later phases)

- REST per-user rate limits and request body caps.
- JSON content type requirement on state-changing requests.
- Agent-side `audit_log` entries for blocked model actions.
- Strict CSP and no raw HTML rendering in the frontend.
- Optional notification webhook and PostgreSQL Row-Level Security.

## 8. Configuration and deployment model

### Configuration

All configuration is environment based. `.env.example` is the committed
reference; `.env` is ignored and never enters the image.

| Variable | Required | Default | Validation |
| --- | --- | --- | --- |
| `APP_ENV` | Yes | — | `dev` or `prod` |
| `DATABASE_URL` | Yes | — | Must be `postgresql+asyncpg://`, with host and database name |
| `DOMAIN` | In prod | none | Bare hostname; loopback rejected in prod |
| `GEMINI_API_KEY` | In prod | none | Secret value; hidden from logs |
| `GEMINI_MODEL` | No | `gemini-3.5-flash-lite` | Non-empty; `LLM_MODEL` accepted as legacy fallback |
| `CORS_ORIGINS` | No | empty | Comma-separated explicit http(s) origins; no `*`; public https in prod |
| `COOKIE_SAMESITE` | No | `lax` | `lax` or `none`; `none` only in prod with HTTPS |
| `SESSION_TTL_HOURS` | No | `168` | 1 to 8760 |
| `EVAL_TOKEN_TTL_HOURS` | No | `24` | 1 to 8760 |
| `EVAL_TOKEN_ENABLED` | No | `false` | Boolean |
| `SIM_SPEED` | No | `20` | More than 0, at most 10000 |
| `HIGH_VALUE_THRESHOLD_INR` | No | `2000` | At least 1 |
| `CONFIRMATION_TTL_MIN` | No | `5` | 1 to 60 |
| `MAX_AGENT_STEPS` | No | `8` | 1 to 50 |
| `AGENT_MAX_OUTPUT_TOKENS` | No | `1024` | 1 to 8192 |
| `AGENT_TEMPERATURE` | No | `0.2` | 0 to 1 |
| `AGENT_MAX_INPUT_CHARS` | No | `12000` | 1000 to 200000 |
| `AGENT_MAX_TOOL_RESULT_CHARS` | No | `6000` | 500 to 50000 |
| `AGENT_LLM_TIMEOUT_SECONDS` | No | `30` | More than 0, at most 120 |
| `AGENT_TOOL_TIMEOUT_SECONDS` | No | `15` | More than 0, at most 120 |
| `AGENT_LLM_MAX_RETRIES` | No | `2` | 0 to 5 |
| `RATE_LIMIT_LOGIN_PER_MIN` | No | `10` | At least 1 |
| `RATE_LIMIT_EVAL_TOKEN_PER_MIN` | No | `30` | At least 1 |
| `RATE_LIMIT_REST_PER_MIN` | No | `120` | At least 1 |
| `RATE_LIMIT_MCP_PER_MIN` | No | `120` | At least 1 |
| `RATE_LIMIT_CHAT_PER_MIN` | No | `20` | At least 1 |
| `N8N_WEBHOOK_URL` | No | none | Optional `http://` or `https://` URL |
| `LOG_LEVEL` | No | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `DB_CONNECT_TIMEOUT_SECONDS` | No | `5` | More than 0, at most 60 |

`POSTGRES_PASSWORD` is read by Compose, not by the application. The API service
overrides `DATABASE_URL` to use host `db` inside the Compose network, while a
host-run tool can use `localhost` from `.env`.

### Local and Compose workflow (implemented)

- `make up` creates `.env` from `.env.example` when missing, then builds and
  starts PostgreSQL and the API. The API binds to `127.0.0.1:8080`.
- `make down` stops the stack and keeps the database volume.
- `make logs` follows Compose logs.
- `make migrate` runs `alembic upgrade head` in the running API container.
- `make test`, `make lint`, `make format`, `make typecheck`, `make audit` use
  `uv run --frozen` against the committed lockfile.
- Compose database healthcheck gates API startup. API healthcheck calls
  `/readyz`.

### Production deployment (planned, Phase 8)

- One always-on host, Caddy for TLS and static files, PostgreSQL on the private
  network, non-root read-only containers with dropped capabilities.
- Compose shape adds Caddy and mounts `web/dist`; Phase 0 intentionally leaves
  these out because no web build exists yet.
- The production `DATABASE_URL` password must not be a placeholder.

## 9. Architecture decisions and trade-offs

- **Decision: build from the specification because the workspace had no
  scaffold.** The workspace contained no project files, git repository or
  specification file. The specification was read from the user's Downloads
  folder. All Phase 0 files were created from scratch without touching the
  specification.
- **Decision: application factory with explicit settings injection.**
  `create_app(settings)` allows tests to build isolated apps with dependency
  overrides. The module-level `app` remains for `uvicorn app.main:app`. Trade-off:
  importing `app.main` requires valid configuration; tests set safe fake values
  in `tests/conftest.py`.
- **Decision: `SecretStr` for `DATABASE_URL`.**
  Prevents accidental exposure in `repr` and logs. A `sqlalchemy_database_url`
  property exposes the raw value only where SQLAlchemy needs it. Trade-off:
  callers must use the property.
- **Decision: require `postgresql+asyncpg://` only.** Async SQLAlchemy is the
  standard for the project. Rejecting `postgresql://` with a clear message
  avoids a confusing runtime driver error.
- **Decision: `APP_ENV` has no default.** A missing environment value fails
  startup instead of silently assuming development or production.
- **Decision: production validation requires `DOMAIN`, `GEMINI_API_KEY` and a
  non-placeholder database password.** Production-safe defaults; development
  remains easy to start.
- **Decision: `hide_input_in_errors=True` in settings.**
  Pydantic normally echoes the invalid input in validation errors. Hiding input
  prevents a bad database URL from leaking its password into logs.
- **Decision: structured JSON logs through `ProcessorFormatter`.**
  Application logs and third-party stdlib logs share one JSON format and one
  redaction path. Trade-off: global logging configuration changes on each
  `create_app` call; tests restore handlers.
- **Decision: suppress Uvicorn access logs and HTTP client INFO logs.**
  Uvicorn's access log and httpx INFO records include full URLs, including
  query strings that can carry tokens. The request middleware produces a JSON
  record with method, path, status and duration only. Trade-off: the raw
  access log is not available; use the `http_request` event instead.
- **Decision: redact by key fragments and credential patterns.** Keys containing
  `password`, `secret`, `api_key`, `authorization`, `cookie`, `credential`,
  `database_url`, `webhook_url`, `private_key`, or ending `_token`/`_secret` are
  redacted. Token-count metrics such as `input_tokens` are preserved. Trade-off:
  a secret stored in an innocently named key or embedded in an unusual text
  format would not be caught; code must avoid logging secrets at all.
- **Decision: ASGI middleware instead of `BaseHTTPMiddleware`.**
  Pure ASGI middleware avoids response buffering problems that would affect
  later SSE streams and has less overhead.
- **Decision: health endpoints at `/healthz` and `/readyz` (root).**
  Matches the specification's endpoint names and Compose checks. Trade-off: the
  Phase 8 Caddy config must route these paths if they should be public; they are
  intended for local and internal checks.
- **Decision: readiness failure uses the standard error envelope with code
  `NOT_READY` at HTTP 503.** Keeps one error format. Liveness stays dependency
  free so orchestration does not restart a healthy process for a database
  outage.
- **Decision: Compose publishes the API on `127.0.0.1:8080` in Phase 0 and
  does not publish PostgreSQL.** The gate needs a reachable API without Caddy.
  Production replaces the published port with Caddy. The trade-off is a
  Phase 0-only port mapping.
- **Decision: Compose includes only `db` and `api`.** Caddy needs `web/build`,
  which is a later phase. Adding a broken Caddy service now would fail the
  Compose workflow.
- **Decision: pin `mcp>=2.4,<3` in dependencies.** The official Python SDK's
  current stable line is 2.x (2.4.0 at the time of writing). Its server class is
  `MCPServer`; the older `FastMCP` name belongs to v1. The specification asks to
  pin a version and adapt to the current API, so Phase 3 will use the 2.x API.
  Trade-off: the dependency is locked now but unused until Phase 3; the major
  version cap prevents an accidental breaking upgrade.
- **Decision: `[tool.uv] package = false`.** The app is a source tree run by
  uvicorn, not an installed library. Dependency sync installs third-party
  packages only, keeping Docker builds and CI simpler.
- **Decision: pin uv 0.12.13 in the Dockerfile and CI.** Reproducible dependency
  installation from `uv.lock`. The CI workflow uses Python 3.12 and current
  action versions (`actions/checkout@v7`, `actions/setup-python@v7`,
  `astral-sh/setup-uv@v10.4.2`, `gitleaks/gitleaks-action@v3`). Trade-off: the
  uv version and action versions must be updated by hand.
- **Decision: multi-stage Dockerfile with `python:3.12-slim` and non-root user
  10001.** Small runtime image without compilers, matching Compose's
  `user: "10001:10001"` and read-only root filesystem.
- **Decision: search and menus filter by the profile city.** The MCP search
  schema has no city argument, and the product profile applies city
  automatically. Restaurants in other cities are excluded.
- **Decision: search and menu ETA uses restaurant median prep time.** Cart ETA
  uses the slowest cart dish. Both use haversine distance and the same
  `ceil(distance_km * 4) + 3` constants.
- **Decision: `hidden_for_safety` counts diet and allergen removals.**
  `hidden_unverified` is the subset removed only because allergen data is NULL
  for a user with declared allergens.
- **Decision: canonical JSON cart hashing.** The confirmation hash serializes
  user id, restaurant id and sorted `(dish_id, qty, unit_price_inr)` lines with
  sorted keys and no whitespace, so preview and placement compute identical
  hashes.
- **Decision: store `travel_min` in the confirmation snapshot.** The schema has
  no travel column on `orders`; keeping it in the persisted preview snapshot
  lets the simulator compute `prep_end` without adding a migration.
- **Decision: fixed +05:30 timezone for India.** India has no daylight saving,
  so a fixed offset handles opening hours without the optional `tzdata`
  package on Windows or Linux.
- **Decision: order SSE event name is `order_update`.** Each event carries
  `order_id`, `status`, `eta_min`, remaining minutes, restaurant name and
  history; the stream ends on `DELIVERED` or `CANCELLED`.
- **Decision: commerce routes return HTTP 200 for successful reads and writes.**
  Existing signup keeps HTTP 201. Errors use the standard envelope and rule-
  specific codes.
- **Decision: durable approvals in `agent_approvals`.** Approval binds the
  authenticated user, conversation, exact confirmation id, expiry and
  high-value state. It supersedes the earlier in-memory gate and survives
  restarts. Trade-off: an extra table and migration.
- **Decision: async `LLMProvider` with Gemini adapter and deterministic fake.**
  `GeminiProvider` uses the official `google-genai` SDK with function
  declarations, streaming deltas, timeouts, bounded retries and input
  truncation. Tests never make live model calls; a manually configured key can
  be checked live outside the test suite.
- **Decision: agent calls the real `/mcp` endpoint through in-process ASGI with
  the user's bearer token.** This reuses MCP auth, middleware, schemas and
  commerce services without a second commerce path. Trade-off: an extra
  in-process HTTP round trip per tool call.
- **Decision: approval state changes only from trusted backend code and
  explicit user messages.** The Gate ignores model text and model-supplied
  high-value flags. High-value orders require a separate explicit
  acknowledgement of the total.
- **Decision: SSE events carry `event`, `event_id` and `data` plus an SSE `id:`
  line.** `client_message_id` deduplication and per-conversation advisory locks
  make retries and reconnects safe and prevent double placement.

## 10. Frontend architecture (Phase 6)

The frontend lives in `web/` and is built with React 18, Vite 6, TypeScript,
Tailwind CSS and React Router. The production build is static in `web/dist/`.
The dev server proxies `/api`, `/healthz` and `/readyz` to the API target
(`VITE_API_PROXY_TARGET`, default `http://127.0.0.1:8080`).

- Pages and screens: home discovery, explore filters, restaurant menu, Genie,
  cart preview/approval, order history, order tracking, profile, login, signup
  and image credits.
- API layer: `src/lib/api.ts` centralizes typed REST requests and the backend
  error envelope. `src/lib/sse.ts` parses agent SSE and order SSE frames.
- Auth: the HttpOnly session cookie is the only credential. Auth context
  restores `/api/auth/me` + `/api/profile`, clears the session on any 401 and
  redirects protected routes to `/login?next=...`.
- Cart state: the server cart is authoritative. Mutations replace local state
  with the returned cart and increment a revision used to invalidate pending
  previews and Genie approval cards.
- Genie: streams the real agent SSE contract, dedups repeated `event_id`
  values, preserves event order, never retries blindly and only shows an order
  as placed after a successful `place_order` tool result. Approval uses the
  backend message-based flow; high-value orders need the separate checkbox
  acknowledgement. Expired or cart-changed confirmations are disabled.
- Design system: berry/wine palette, Fraunces + Plus Jakarta Sans fonts, warm
  cream surfaces, compact offer tiles, art-directed banners and labelled
  illustrative food photos. Mobile bottom navigation, responsive layouts and
  reduced-motion support are included.
- Images: CC-licensed Wikimedia Commons photos are used as labelled fallback
  illustrations because the backend dataset has no verified image field.

## 11. Known limitations and unresolved decisions

### Known limitations (current)

- The evaluation runner is not built yet.
- The web frontend needs a live `GEMINI_API_KEY` on the backend to show real
  Gemini replies. Without it Genie shows the backend 503
  `LLM_NOT_CONFIGURED` message while manual ordering still works.
- Food photos are illustrative fallbacks, not verified images of exact dishes.
- Chat history does not expose pending approvals; after a reload the user must
  ask Genie to preview the order again.
- `/mcp` is implemented with Streamable HTTP transport and exactly eight tools.
- No Caddy service or production deployment files.
- Agent execution is stored in `chat_messages` and `agent_approvals`; separate
  `agent_runs` and `tool_calls` tables are not used.
- Live Gemini calls are verified manually only; automated tests use
  `FakeLLMProvider`.
- Agent-side blocked tool calls are logged as structured events, not written
  to `audit_log`.
- Agent rate limiting is in-memory and per process, like MCP rate limiting.
- REST per-user rate limits and request body caps are not enabled yet;
  in-memory per-IP limits cover signup, login and eval token only.
- Order SSE polls the database every 100 ms per open connection and is intended
  for the single Uvicorn process model.
- The optional notification webhook is configured but not fired yet.
- Row-Level Security is not enabled; isolation relies on mandatory `user_id`
  filters and route tests.
- Logging redaction covers known keys and credential patterns, not arbitrary
  secret words inside exception text. Code must still avoid logging secrets.

### Unresolved decisions (for later phases)

- **Health endpoint exposure behind Caddy.** Root `/healthz` and `/readyz` match
  the specification. Phase 8 must decide whether Caddy proxies them or ops
  checks stay on the private network.
- **MCP SDK 2.x server API and FastAPI mounting.** Phase 3 must read the pinned
  SDK's documentation and mount its Streamable HTTP transport without blocking
  SSE or double-reading request bodies.
- **Database password requirements in production.** Phase 0 rejects a set of
  placeholder passwords. A stronger policy (length, entropy) depends on the
  final hosting secret store.
- **Row-Level Security.** User scoping in repositories is mandatory; PostgreSQL
  RLS is optional defence in depth and still needs a decision.
- **Database readiness timeout value.** Default is 5 seconds; tune after real
  deployment latency is measured.
- **Worker count.** The specification requires one Uvicorn process for
  consistent in-memory rate limits and SSE state. Revisit only if deployment
  changes.
- **`EVAL_TOKEN_ENABLED`.** It defaults to `false`. The judging window must set
  it to `true` explicitly.

## Phase 12 additions

- **Group placement endpoint**: `POST /api/group-orders/{group_id}/place` with
  `confirmation_id`, `approve`, and optional `acknowledge_high_value_total_inr`.
- **Confirmation kind**: `Confirmation.kind` (`order`/`group`) and
  `Confirmation.group_order_id` added. Ordinary and group confirmations reject
  cross-use.
- **Order attribution**: `Order.group_order_id` (nullable unique FK) and
  `OrderItem.user_id` (nullable FK) added for participant attribution.
- **Group hash**: `app/rules/group_hash.py` computes a canonical hash over
  group, host, restaurant, and sorted item lines.
- **REST rate limiter**: `SlidingWindowLimiter` in `app/auth/dependencies.py`,
  keyed by authenticated user ID, enforced once per request.
