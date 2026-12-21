# Twiggy Genie

Twiggy Genie is a food-ordering platform with a commerce API, an MCP server and
an AI ordering agent in one FastAPI service, backed by PostgreSQL.

**Current status: Phase 1 (canonical data, authentication and profiles).**
The repository contains the Phase 0 foundations plus canonical PostgreSQL
models and the initial Alembic migration, Argon2id authentication with opaque
hashed tokens, profile management, eval token issuance, deterministic dataset
seeding and prompt-injection scanning. Commerce endpoints, MCP tools, the Genie
agent, the web app and evaluations remain planned. See `docs/ARCHITECTURE.md`.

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
| `make test` | Run pytest with `uv run --frozen` |
| `make lint` | Run `ruff check .` |
| `make format` | Run `ruff format .` and `ruff check --fix .` |
| `make typecheck` | Run `mypy app tests` |
| `make audit` | Run `pip-audit` |
| `make check` | Run lint, typecheck and tests |

## Endpoints (Phase 1)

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
| `GET /docs` | Automatic FastAPI documentation for the current routes |

All errors use this envelope:

```json
{"error": {"code": "INVALID_INPUT", "message": "Human readable", "details": {}}}
```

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

## Local checks without Docker

```sh
make lint
make format
make typecheck
make test
make audit
```

The tests use safe fake settings and do not need production credentials or a
running database. CI runs the same checks with Python 3.12 and secure
dependency installation from `uv.lock`, plus gitleaks secret scanning.

## Project layout

```
app/                 FastAPI app, config, logging, errors, middleware, auth, db models
  db/migrations/     Alembic environment (Phase 1 initial revision)
tests/unit/          Configuration, logging, error and database tests
tests/integration/   API app, health/readiness and middleware tests
tests/mcp/           Placeholder for Phase 3 MCP conformance tests
tests/e2e/           Placeholder for Phase 6 end-to-end tests
deploy/              Docker Compose (Phase 0: db + api)
docs/                Architecture documentation
scripts/ evals/ web/ data/ automations/   Placeholders for later phases
```

## Security notes

- No credentials are committed. `.env.example` holds placeholders only.
- Logs are JSON. Sensitive keys, `SecretStr` values, database URL credentials
  and bearer/basic credentials are redacted.
- The container runs as non-root UID/GID 10001, with a read-only root filesystem
  and all Linux capabilities dropped.
- PostgreSQL has no published host port.
- Details of unexpected server errors stay in logs; clients get a generic
  message.
