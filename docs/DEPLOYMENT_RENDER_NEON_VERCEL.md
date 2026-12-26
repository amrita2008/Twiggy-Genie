# Deployment Guide: Render + Neon + Vercel

This guide prepares Twiggy Genie for a free-tier deployment:

- Frontend: Vercel Hobby (static Vite build)
- Backend: Render Free Docker Web Service
- Database: Neon PostgreSQL Free
- AI: Gemini 3.5 Flash-Lite (`gemini-3.5-flash-lite`)
- Monitoring: UptimeRobot Free

The guide does not create accounts or cloud resources. The rendered Docker
configuration preserves the single FastAPI process with REST, `/mcp` and the
Genie agent.

## 1. Architecture

```text
Browser (Vercel Hobby)
  https://<vercel-app>.vercel.app
      |  HTTPS + JSON + SSE + HttpOnly session cookie
      |  VITE_API_BASE_URL -> https://<render-service>.onrender.com
      v
Render Free Docker Web Service (one Uvicorn worker)
  FastAPI REST (/api/*)  +  MCP (/mcp, 8 tools)  +  Genie SSE
  CE  |  SQLAlchemy asyncpg (TLS)
      v
Neon PostgreSQL Free
  https://<neon-endpoint>.neon.tech (database)

External MCP client (no Origin or configured DOMAIN)
      -> https://<render-service>.onrender.com/mcp (Bearer token)

UptimeRobot HTTP(S) monitor
      -> https://<render-service>.onrender.com/healthz
```

The frontend is a separate origin. REST uses CORS with explicit origins and
the session cookie with `SameSite=None; Secure` in production. MCP keeps its
own Origin validation based on `DOMAIN`.

## 2. Required accounts

- GitHub account with the repository.
- Render account (Free web service).
- Neon account (Free PostgreSQL project).
- Vercel account (Hobby project).
- Google AI Studio account for a Gemini API key (free-tier quota is not
  guaranteed).
- UptimeRobot account (Free monitor), optional.

No paid plan, payment credential or domain purchase is required.

## 3. Render service creation

1. Push the prepared branch to GitHub (after review and approval).
2. In Render, choose **New > Web Service** and connect the repository.
3. Use these settings:
   - Runtime: **Docker**
   - Dockerfile path: `Dockerfile`
   - Docker context: repository root
   - Instance type: **Free**
   - Health check path: `/healthz`
   - Region: same region as the Neon database when possible
4. Do not set a custom start command. The image command is:

   ```sh
   alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 \
     --port ${PORT:-10000} --workers 1 --proxy-headers \
     --timeout-graceful-shutdown 30 --no-access-log
   ```

5. The optional root `render.yaml` blueprint defines the same service and
   secret-free environment variable names. Review it before use.
6. Set environment variables from section 5. Secrets are dashboard values,
   not repository files.

Render sets `PORT`; the image defaults to `10000` when `PORT` is unset.
One worker is used to avoid competing migration processes and to preserve
in-memory rate-limit and SSE state.

## 4. Neon PostgreSQL setup

1. Create a Neon project and a database (for example `twiggy`).
2. Copy the **connection string** with TLS enabled.
3. Convert the scheme to the asyncpg driver and use the pooler hostname when
   Render connects from a different region:

   ```text
   postgresql+asyncpg://<user>:<password>@<neon-host>/<database>?ssl=require
   ```

   A Neon string that uses `?sslmode=require&channel_binding=require` is also
   accepted. The application maps `sslmode` to asyncpg `ssl` and removes
   `channel_binding`, which asyncpg does not support. An unsupported `sslmode`
   value fails startup instead of dropping TLS. Do not invent other URL
   parameters.
4. Set `DATABASE_URL` on Render. It stays a `SecretStr`, is never logged, and
   is not returned by any endpoint.
5. The engine uses `pool_pre_ping=True`, `pool_size=3`, `max_overflow=2`,
   `pool_recycle=300` and `pool_timeout=10`. These settings recover stale
   connections after Neon idle periods and scale compute to zero while keeping
   the pool small for Render Free. Connections are disposed on shutdown.

### Migration safety

- Migration history is linear and has one head: `phase9b_group_order`
  (`cc64750f5d53` -> `phase5_agent_approvals` -> `phase7_budget_guard` ->
  `phase9b_group_order`).
- The container runs `alembic upgrade head` once before Uvicorn starts. It does
  not run in multiple workers.
- Fresh Neon setup: the chain creates all tables from an empty database.
- Seeding is idempotent: `scripts/seed.py` uses PostgreSQL upserts on primary
  keys. Repeated runs update the same rows.
- Existing production data is not deleted by migrations or seeding.
- For a one-off seed, run from a trusted machine with the Neon `DATABASE_URL`:

  ```sh
  DATABASE_URL="postgresql+asyncpg://...@<neon-host>/<database>?ssl=require" \
    .venv/Scripts/python.exe -m scripts.seed --data-dir data
  ```

  The image also contains `data/restaurants.json` and `data/dishes.json`, so
  `python -m scripts.seed` can run inside the container if shell access is
  available. Never run the seed and migration commands from several places at
  the same time.

The Alembic environment uses the same `Settings` parser and normalized URL as
the API, so both connect with the same TLS settings.

## 5. Environment variables

Set these on the Render service:

| Variable | Value | Notes |
| --- | --- | --- |
| `APP_ENV` | `prod` | Enables production validation |
| `DOMAIN` | `<render-service>.onrender.com` | Bare hostname, no scheme. Used by MCP Origin checks and state-change Origin checks |
| `DATABASE_URL` | `postgresql+asyncpg://... ?ssl=require` | Secret; from Neon |
| `GEMINI_API_KEY` | `<key>` | Secret; server-side only |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Default in code and `.env.example` |
| `CORS_ORIGINS` | `https://<vercel-app>.vercel.app` | Exact HTTPS origin, comma-separated if more than one |
| `COOKIE_SAMESITE` | `none` | Required for cross-site Vercel -> Render cookies; only valid in prod with HTTPS |
| `PORT` | `10000` | Render supplies its own port; default is `10000` |
| `LOG_LEVEL` | `INFO` | Optional |
| `EVAL_TOKEN_ENABLED` | `false` | Set `true` only during a controlled evaluation window |
| `N8N_WEBHOOK_URL` | unset | Optional |

Do not set legacy `LLM_MODEL` on Render. If it is present, `GEMINI_MODEL`
takes priority, and the default in code is `gemini-3.5-flash-lite`; no runtime
path silently falls back to `gemini-2.5-flash`.

## 6. Migration and seed procedure

1. Confirm the Neon database is reachable and `DATABASE_URL` is a protected
   Render variable.
2. Deploy the service. Startup runs `alembic upgrade head` once.
3. Check the Render logs for migration success and `application_started`.
4. Seed once with `python -m scripts.seed --data-dir data` from a trusted
   machine or container shell. Expect 120 restaurants and 3000 dishes and
   six flagged restaurant IDs: `R023`, `R041`, `R058`, `R096`, `R111`, `R118`.
5. Verify `/readyz` returns `200` with `{"status":"ready","checks":{"database":"ok"}}`.

## 7. Vercel project setup

1. In Vercel, **Add New > Project**, import the repository.
2. Set **Root Directory** to `web`.
3. Framework preset: **Vite**.
4. Build command: `npm run build`.
5. Output directory: `dist` (also in `web/vercel.json`).
6. Add the environment variable:
   - `VITE_API_BASE_URL = https://<render-service>.onrender.com`
7. Deploy. `web/vercel.json` rewrites all paths to `/index.html`, so React
   Router deep links such as `/orders/<id>` and `/restaurant/<id>` work on
   refresh.
8. Do not add `GEMINI_API_KEY` or any backend secret to Vercel. `VITE_*`
   variables are public in the browser bundle.

Local development is unchanged: leave `VITE_API_BASE_URL` empty and Vite
proxies `/api`, `/healthz` and `/readyz` to `VITE_API_PROXY_TARGET`
(default `http://127.0.0.1:8080`).

## 8. CORS configuration

- Set `CORS_ORIGINS` to the exact Vercel origin, for example
  `https://twiggy-genie.vercel.app`. Include preview origins only if needed,
  separated by commas.
- Wildcards (`*`), credentials in URLs and paths are rejected at startup.
- `APP_ENV=prod` requires public `https` origins.
- Allowed headers: `Authorization`, `Content-Type`, `Accept`, `X-Request-ID`.
  Allowed methods: `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `OPTIONS`.
- Credentials are allowed for the configured origins; preflight is handled by
  CORS middleware. State-changing requests from other origins return `403`.
- MCP Origin validation is separate. Do not add the Vercel origin to `DOMAIN`
  for MCP. Non-browser MCP clients send no `Origin`; browser MCP clients need
  an Origin equal to `DOMAIN`.

## 9. MCP endpoint

- Public endpoint: `https://<render-service>.onrender.com/mcp`
- Use exactly `/mcp` with no trailing slash. A request to `/mcp/` gets a
  `307` redirect to `/mcp`; do not rely on redirects for POST requests.
- Transport: official MCP Python SDK Streamable HTTP, stateless, bearer token
  authentication.
- `tools/list` returns exactly eight tools: `search_restaurants`, `get_menu`,
  `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`,
  `cancel_order`.
- The MCP guard validates Origin, bearer auth and a 64 KB body cap. The
  application lifespan runs the SDK session manager. The same FastAPI process
  hosts REST, MCP and the agent; no second server is introduced.

## 10. Health checks

- `/healthz` is liveness only. It does not touch the database. Render's health
  check path is `/healthz`.
- `/readyz` is readiness. It runs `SELECT 1` with `DB_CONNECT_TIMEOUT_SECONDS`
  and returns `200` ready or `503 NOT_READY`. It does not leak connection
  details.
- Both support `GET`. `HEAD` is not mounted and is not needed.
- `/healthz` stays fast during database outages.

## 11. SSE verification

Endpoints with SSE:

- Agent response: `POST /api/agent/conversations/{id}/stream`
- Order tracking: `GET /api/orders/{id}/stream`
- Group orders: `GET /api/group-orders/{id}/stream`

All send `text/event-stream` with `Cache-Control: no-cache`,
`X-Accel-Buffering: no` and dispatcher checks for client disconnect.
The frontend reads agent SSE with `fetch` streaming and order/group SSE with
`EventSource` (`withCredentials: true`) pointed at `VITE_API_BASE_URL`.

Render proxy behavior to verify after first deploy:

- Long responses pass through the Render proxy; keep the client reconnect
  logic. Order SSE already polls every 100 ms and sends heartbeats. Group SSE
  polls every 500 ms and emits only on state change.
- Render Free may restart or suspend the instance. The browser `EventSource`
  reconnects automatically; the agent client offers a safe retry with the same
  `client_message_id`. No polling fallback was added to replace SSE.
- Client disconnect is detected with `request.is_disconnected()` and the
  generator exits. Verify the Render proxy idle timeout with a long stream
  after deploy.

## 12. Gemini model configuration

- `GEMINI_MODEL=gemini-3.5-flash-lite` is the default in `app/config.py`,
  `.env.example`, `app/llm/interface.py`, evaluation defaults and
  `evals/pricing.yaml`.
- The environment variable overrides the default. Legacy `LLM_MODEL` is
  accepted only when `GEMINI_MODEL` is not set.
- `gemini-2.5-flash` is not a runtime fallback anywhere in code.
- The provider normalizes text and tool calls, validates tool names, preserves
  `thought_signature` parts and returns structured errors for timeouts, quota
  exhaustion and invalid responses.
- `GEMINI_API_KEY` is required when `APP_ENV=prod` and stays server-side. If
  it is missing in dev, agent endpoints return `503 LLM_NOT_CONFIGURED`.
- Free-tier Gemini quota is not guaranteed. Live tool-calling is not verified
  while quota or key is unavailable; see the final report for the exact state.

## 13. UptimeRobot setup

1. Create an HTTP(S) monitor.
2. URL: `https://<render-service>.onrender.com/healthz`.
3. Method: `GET`; expected response: HTTP `200` containing `"status":"ok"`.
4. Interval: 5 minutes (free tier).
5. Do not monitor `/readyz` for wake-up pings because it touches the database.
   Use `/healthz`, which stays lightweight.

Important: Render Free suspends web services after inactivity. Periodic
UptimeRobot requests may keep the instance awake, but this does not guarantee
availability. Render may still restart or suspend the service, monthly
instance-hour limits still apply, and UptimeRobot pings do not prevent those
limits. The service is not marketed as always-on.

## 14. Deployment smoke tests

After Render, Neon and Vercel are live:

```sh
BASE_URL=https://<render-service>.onrender.com
curl -fsS "$BASE_URL/healthz"
curl -fsS "$BASE_URL/readyz"

# Browser origin preflight (must return the configured origin, not *)
curl -i -X OPTIONS "$BASE_URL/api/auth/login" \
  -H "Origin: https://<vercel-app>.vercel.app" \
  -H "Access-Control-Request-Method: POST" \
  -H "Access-Control-Request-Headers: content-type"

# Create a session and MCP token, then inspect MCP tools
BASE_URL="$BASE_URL" ./deploy/smoke.sh "$BASE_URL"
```

For MCP verification, use `Authorization: Bearer <token>` and the exact URL
`https://<render-service>.onrender.com/mcp`. Expect `tools/list` to return the
eight tools. Check frontend deep links and SSE in a browser on the Vercel URL.

## 15. Rollback procedure

- Render: use **Deploys > previous successful deploy > Rollback**. The database
  schema is not rolled back automatically; keep migrations backward compatible.
- Database: Neon keeps point-in-time restore/branch history within its plan
  limits. Create a branch or restore before destructive changes. Local backup
  scripts (`deploy/backup.sh`) are for Compose PostgreSQL, not Neon.
- Vercel: use **Deployments > previous deployment > Promote to Production**.
- Code: revert the deployment commit on the repository branch after approval.
  Never rewrite `main`.
- If a bad model or configuration value is suspected, change the Render
  environment variable (`GEMINI_MODEL`, `CORS_ORIGINS`, etc.) and redeploy.

## 16. Free-tier limits and risks

- **Render Free sleeps after inactivity.** The first request after sleep is
  slow. UptimeRobot pings may reduce sleep periods but do not guarantee uptime.
- **Render Free has a monthly instance-hour allowance.** Exceeding it suspends
  the service until the next month.
- **Render Free disk is ephemeral.** Do not store files locally. PostgreSQL is
  the only durable store.
- **Neon Free compute can scale to zero.** The first query after idle can be
  slow; `pool_pre_ping` and connection recycling handle stale connections.
- **Neon Free has storage and compute limits.** Watch storage and connection
  counts.
- **Gemini free-tier quota is not guaranteed.** Rate limits or quota exhaustion
  return structured errors. Agent calls can fail while manual REST ordering
  still works.
- **Provider restarts may happen.** Render restarts clear in-memory rate-limit
  buckets and open SSE connections. Clients must reconnect.
- **No SLA is available on these free plans.** Do not describe this deployment
  as guaranteed always-on.
- **Single process.** One Uvicorn worker keeps SSE and in-memory limits
  consistent. Horizontal scaling would need shared rate-limit storage and a
  review of SSE/background state.
- **REST per-user rate limiting is not implemented** (Phase 11 finding). Only
  signup/login/eval-token per-IP limits, MCP per-user limits and chat per-user
  limits are enforced.
- **Group order placement is not implemented.** Group flows support
  create/join/cart/close/preview/SSE only; the 8 MCP tools are not affected.

## Verification status

Local verification executed before any cloud provisioning:

- Backend: full pytest 493 passed (then 2 new MCP timeout tests passed in a
  focused run); ruff, ruff format, mypy and pip-audit passed; gitleaks found no
  leaks; Layer A 25/25 passed.
- Frontend: Vitest 10 files / 53 tests passed; typecheck, lint and production
  build passed (`web/dist`).
- Container: image built (381 MB), no secret files in image; dev and prod mode
  startup, health/readiness, MCP `tools/list` (8 tools), auth 401, Origin 403,
  tool call, structured error, group SSE, CORS preflight/cookie flags and
  graceful SIGTERM shutdown passed; fresh DB migration and double seed passed.
- Live Gemini tool-calling was NOT executed (no key/quota). Cloud resources,
  public URLs, Render proxy SSE behavior and UptimeRobot were NOT provisioned
  or verified.

See `evals/results/deployment_preparation_final.md` for the exact local
verification results, file change list and remaining blockers.
