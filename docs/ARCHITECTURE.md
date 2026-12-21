# Twiggy Genie Architecture

This document describes the Twiggy Genie architecture and separates what is
implemented in Phase 0 from what is planned for later phases.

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

```
Browser / external MCP clients
        |
        v
   Caddy (TLS, static web, /api, /mcp)            <- Planned (Phase 8)
        |
        v
  FastAPI service "twiggy"                        <- Phase 0 skeleton implemented
  |  REST routers (/api/*)                        <- Planned (Phases 1-2)
  |  MCP server (/mcp, 8 tools)                   <- Planned (Phase 3)
  |  Genie agent (loopback MCP client)            <- Planned (Phase 5)
  |  Service layer: rules, guardrails, confirms   <- Planned (Phases 2, 4)
  |  Repository layer (SQLAlchemy, user_id scope) <- Planned (Phases 1-2)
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
Alembic revision, deterministic seeding and prompt-injection scanning. Commerce
endpoints, MCP tools, the Genie agent, the web app and evaluations remain
planned.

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
  environment that reads `DATABASE_URL` from settings. No revisions exist yet;
  Phase 1 adds models and the first migration.

### Planned components

- **REST routers (`app/api/`)** — auth, profile, tokens and eval token
  implemented in Phase 1; search, menu, cart, orders, chat SSE and preferences
  planned.
- **Auth (`app/auth/`)** — argon2id passwords, opaque hashed tokens, session
  cookies and bearer authentication. Implemented in Phase 1.
- **Domain and rules (`app/domain/`, `app/rules/`)** — diet (including vegan),
  allergen and city rules implemented in Phase 1; ETA, open hours and budget
  rules planned.
- **Services and repositories (`app/services/`)** — deterministic dataset
  seeding implemented in Phase 1; confirmation protocol, order lifecycle and
  user-scoped queries planned.
- **Order simulator (`app/simulator/`)** — status computed from timestamps and
  `SIM_SPEED`. Not implemented.
- **Sanitizer (`app/sanitize/`)** — seed-time prompt-injection scanner and
  cleaned-text output implemented in Phase 1; untrusted-text wrapper planned.
- **MCP server (`app/mcp_server/`)** — eight tools, typed schemas, bearer auth,
  Origin check, error mapping and audit log. Not implemented.
- **Genie agent (`app/agent/`)** — LLM loop, system prompt, Tool Gate, SSE
  events and session persistence. Not implemented.
- **Notifications (`app/notify/`)** — optional n8n webhook after commit. Not
  implemented.
- **React web app (`web/`)** — streaming chat, cart panel and order tracker. Not
  implemented.
- **Evaluation runner (`evals/`, `scripts/`)** — datasets, intents and runners.
  Not implemented.
- **Caddy and production deployment (`deploy/`)** — TLS proxy and host hardening.
  Not implemented; Phase 0 Compose contains only `db` and `api`.

## 3. Request and data flow

### Current flow (Phase 0)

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

### Planned flow (Phases 1-5)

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

### Implemented (Phase 0)

- Async SQLAlchemy engine (`postgresql+asyncpg`) with `pool_pre_ping=True`.
- `async_sessionmaker` with `expire_on_commit=False` and `autoflush=False`.
- Readiness probe uses `SELECT 1` with an `asyncio.timeout` bound.
- Engine disposal on application shutdown.
- Alembic async environment bound to the same settings. No tables or revisions
  yet.
- Compose PostgreSQL 16 service with a named volume and a `pg_isready`
  healthcheck. The database has no published host port; only the API container
  reaches it over the Compose network.

### Planned (Phases 1-2)

- Canonical tables from the specification: users, profiles, api_tokens,
  restaurants, dishes, carts, cart_items, confirmations, orders, order_items,
  order_events, chat_sessions, chat_messages, audit_log, agent_runs, tool_calls.
- Initial Alembic revision created in Phase 1; further revisions planned.
- Repository functions take `user_id` as a required parameter. Every query on
  user-owned data filters by it. Foreign IDs return `NOT_FOUND`.
- Row locking order for cart and confirmation operations: cart row first, then
  confirmation row.
- Money is integer rupees (`_inr`); timestamps are `timestamptz`.
- Optional PostgreSQL Row-Level Security as defence in depth.

## 7. Security boundaries

### Trust boundaries

- **The LLM is untrusted.** It can be manipulated by user text or dataset text.
  Safety rules, allergen checks, diet checks, budget limits, confirmations and
  order placement live in the service layer, never in prompts alone.
- **The user is identified only by a token.** Auth identity comes from the
  bearer token or session cookie, never from tool or request arguments.
- **Restaurant and dish text is untrusted data.** Planned: scan at seed time,
  never return raw descriptions, omit descriptions from tool output, wrap any
  free text sent to a model in `<untrusted_data>`.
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

### Planned controls (later phases)

- Session cookies with `HttpOnly`, `Secure`, `SameSite=Lax` (cookie transport
  details).
- Confirmation IDs, Genie Tool Gate and deterministic approval detection.
- Strict CSP and no raw HTML rendering in the frontend.
- Session cookies with `HttpOnly`, `Secure`, `SameSite=Lax`; Origin check on
  non-GET requests; JSON content type requirement.
- Per-IP and per-user rate limits and request size caps.
- Confirmation IDs: server-issued, single-use, expiring, cart-bound.
- Genie Tool Gate and deterministic approval detection.
- Injection scanner, cleaned-only output and `audit_log` entries for blocked
  actions.
- Strict CSP and no raw HTML rendering in the frontend.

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
| `LLM_MODEL` | No | `gemini-2.5-flash` | Non-empty |
| `SESSION_TTL_HOURS` | No | `168` | 1 to 8760 |
| `EVAL_TOKEN_TTL_HOURS` | No | `24` | 1 to 8760 |
| `EVAL_TOKEN_ENABLED` | No | `false` | Boolean |
| `SIM_SPEED` | No | `20` | More than 0, at most 10000 |
| `HIGH_VALUE_THRESHOLD_INR` | No | `2000` | At least 1 |
| `CONFIRMATION_TTL_MIN` | No | `5` | 1 to 60 |
| `MAX_AGENT_STEPS` | No | `8` | 1 to 50 |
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
- Compose shape adds Caddy and mounts `web/build`; Phase 0 intentionally leaves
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
- **Decision: Phase 0 tests avoid a real PostgreSQL instance.** The foundation
  has no schema or business queries; readiness is tested with a stub database
  and one unreachable localhost endpoint. Testcontainers and migration tests
  arrive with Phase 1/2. Trade-off: real database connectivity is only verified
  when `make up` runs and by the unreachable-port readiness test.

## 10. Known limitations and unresolved decisions

### Known limitations (Phase 1)

- No commerce endpoints, MCP tools, Genie agent, frontend or evaluation runner.
- `/mcp` does not exist yet; no MCP tools are registered.
- No Genie agent, LLM integration, frontend or evaluation runner.
- No Caddy service or production deployment files.
- The Alembic environment has no revisions and `target_metadata` is `None`
  until Phase 1 models exist.
- Foundation tests do not connect to a real PostgreSQL database.
- Rate limit values exist in settings but no limiter reads them yet.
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
  RLS is optional defence in depth and needs a decision in Phase 1/2.
- **Database readiness timeout value.** Default is 5 seconds; tune after real
  deployment latency is measured.
- **Worker count.** The specification requires one Uvicorn process for
  consistent in-memory rate limits and SSE state. Revisit only if deployment
  changes.
- **`EVAL_TOKEN_ENABLED`.** It defaults to `false`. The judging window must set
  it to `true` explicitly.
