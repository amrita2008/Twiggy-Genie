# Twiggy Genie

**AI-powered food ordering through natural language and MCP.**

Twiggy Genie is a full-stack food-ordering platform. It combines a commerce
backend, a remote MCP server and an AI ordering agent in one FastAPI service,
backed by PostgreSQL. A React + Vite frontend lets a user discover restaurants,
build a cart, place an order and track it, either by clicking or by chatting with
Genie in plain English (or Hinglish).

Live application: https://twiggy-genie-web-theta.vercel.app

## Table of contents

1. [Project overview](#1-project-overview)
2. [Architecture](#2-architecture)
3. [Hackathon evidence](#3-hackathon-evidence)
4. [MCP integration](#4-mcp-integration)
5. [Genie agent](#5-genie-agent)
6. [Safety and guardrails](#6-safety-and-guardrails)
7. [Group ordering and bonus features](#7-group-ordering-and-bonus-features)
8. [Evaluation results](#8-evaluation-results)
9. [Testing and verification](#9-testing-and-verification)
10. [Local setup](#10-local-setup)
11. [API documentation](#11-api-documentation)
12. [Deployment](#12-deployment)
13. [Technology stack](#13-technology-stack)
14. [AI usage log](#14-ai-usage-log)
15. [Known limitations and future improvements](#15-known-limitations-and-future-improvements)
16. [Submission summary](#16-submission-summary)

## 1. Project overview

### Problem

Ordering food online today means tapping through many screens, checking
allergens by hand and re-entering preferences on every app. Twiggy Genie solves
this by letting a user say what they want in natural language and letting an AI
agent build the cart, preview the order and place it only after explicit
confirmation.

### Three parts

| Part | Role |
| --- | --- |
| Commerce backend | Restaurants, menus, carts, orders, rules, auth, profiles |
| Remote MCP server | Exactly 8 tools over Streamable HTTP at `/mcp`, one bearer token per user |
| Genie frontend | Chat UI, voice input, cart, tracking, profile, group ordering |

The Genie agent never touches the database directly. It calls the same 8 MCP
tools that any external MCP client can call, through an in-process loopback
request with the signed-in user's bearer token. This guarantees that the agent
and external clients share one permission model.

### Live URLs

- Frontend: https://twiggy-genie-web-theta.vercel.app
- Backend: https://twiggy-genie-aj6a.onrender.com
- Health: https://twiggy-genie-aj6a.onrender.com/healthz
- Readiness: https://twiggy-genie-aj6a.onrender.com/readyz
- MCP endpoint: https://twiggy-genie-aj6a.onrender.com/mcp

### Feature overview

- Natural-language ordering with multi-turn context and clarification.
- Voice ordering and Hinglish support through the browser Web Speech API.
- Diet, allergen and budget filtering applied server-side on every search,
  menu, cart and order.
- Cart-bound, single-use, expiring confirmation ids.
- High-value order acknowledgement above ₹2,000.
- Live order tracking over SSE.
- Collaborative group ordering with invitation links and participant attribution.
- Profile and preference memory across sessions.
- Password reset via email (SendGrid HTTPS API).

## 2. Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full architecture, data model,
and flow diagrams.

Summary:

- **Frontend**: React 18 + Vite 6 + TypeScript + Tailwind CSS + React Router.
  Static build in `web/dist/`. Dev server proxies `/api`, `/healthz` and
  `/readyz` to the backend.
- **Backend**: FastAPI (Python 3.12) hosting REST routers, the MCP server and
  the Genie agent in one process.
- **Database**: PostgreSQL 16 via async SQLAlchemy + asyncpg.
- **Agent**: Gemini (via `google-genai`) with a deterministic Tool Gate and
  durable approvals in PostgreSQL.
- **MCP**: remote Streamable HTTP transport at `/mcp`, bearer auth, exactly 8
  tools.

### Architecture diagram

```mermaid
graph TB
    subgraph Client
        Browser[Browser / Web App]
        MCPClient[External MCP Client]
    end
    subgraph API[FastAPI Service]
        REST[REST Routers /api/*]
        MCP[MCP Server /mcp - 8 tools]
        Agent[Genie Agent]
        Gate[Tool Gate]
        Services[Service Layer]
        DB[SQLAlchemy / PostgreSQL]
    end
    subgraph Storage
        PG[(PostgreSQL 16)]
    end
    Browser --> REST
    Browser --> Agent
    MCPClient --> MCP
    REST --> Services
    MCP --> Services
    Agent --> Gate
    Gate --> MCP
    Services --> DB
    DB --> PG
```

## 3. Hackathon evidence

All milestones (M1–M6) are implemented and verified:

- **M1 (Auth & Profiles)** — signup, login, logout, session cookies, bearer
  tokens, profile read/update, password reset flow, preferences. Evidence:
  `/api/auth/signup`, `/api/auth/login`, `/api/auth/me`, `/api/profile`.
- **M2 (Commerce API)** — restaurant search, safe menus, cart, order preview,
  placement, history, detail, cancellation, SSE tracking. Evidence: endpoints
  listed in section 11.
- **M3 (MCP Server)** — remote Streamable HTTP at `/mcp`, exactly 8 tools,
  bearer auth, Origin validation, 64 KB body cap, per-user rate limits.
  Evidence: `tools/list` returns exactly 8 tools.
- **M4 (Genie Agent)** — natural-language ordering, multi-turn conversations,
  clarification, cart modifications, explicit checkout confirmation, SSE
  streaming with visible tool traces, voice and Hinglish support. Evidence:
  `/api/agent/conversations`, `/api/agent/conversations/{id}/stream`.
- **M5 (Guardrails)** — diet filtering, allergen filtering, budget enforcement,
  closed restaurant rejection, prompt-injection scanning, user isolation,
  high-value acknowledgement above ₹2,000, confirmation invalidation. Evidence:
  blocked outcomes return structured error codes and write `audit_log` rows.
- **M6 (Evaluation)** — Layer A deterministic tests (25/25 pass). Layer B
  blocked by Gemini quota. Layer C adversarial tests.

Limitations: password reset emails need `SENDGRID_API_KEY` (returns 503
`EMAIL_NOT_CONFIGURED` when unset); REST per-user rate limits beyond IP-based
limits are not enabled; agent-side blocked tool calls are logged as structured
events, not written to `audit_log`.

## 4. MCP integration

### The exact 8 tools

1. `search_restaurants` — search open restaurants, filtered to user diet/allergens.
2. `get_menu` — restaurant menu filtered to user diet/allergens.
3. `add_to_cart` — add/set/remove a dish, database prices, invalidates confirmations.
4. `view_cart` — current cart with prices, budget comparison, high-value flag.
5. `preview_order` — validate cart, create expiring single-use confirmation.
6. `place_order` — place order with valid confirmation id.
7. `track_order` — status, ETA, history for one order.
8. `cancel_order` — cancel before OUT_FOR_DELIVERY.

No other tools are exposed. Group ordering uses the REST API.

### Transport and endpoint

- Remote Streamable HTTP transport.
- Endpoint: `/mcp` (POST).
- Bearer authentication on every request.
- Per-user authorization: identity resolved only from the bearer token.
- Typed tool schemas with fixed JSON Schema validation.
- Tool annotations: read-only tools marked `readOnlyHint=true`; `place_order`
  and `cancel_order` marked `destructiveHint=true`.

### Confirmation ID protocol

1. `preview_order` locks the cart, re-validates safety and prices, deletes
   older unused confirmations and creates a new single-use confirmation with a
   SHA-256 cart hash. It expires after `CONFIRMATION_TTL_MIN` (default 5 min).
2. `place_order` requires the exact confirmation id. It rejects missing/foreign
   ids (`CONFIRMATION_NOT_FOUND`), reused ids (`CONFIRMATION_USED`), expired
   ids (`CONFIRMATION_EXPIRED`) and cart changes (`CONFIRMATION_CART_CHANGED`).
3. Orders above ₹2,000 return `requires_high_value_ack=true` in the preview.
   Placement requires `acknowledge_high_value=true`.

### Cart-bound confirmations

The confirmation stores a cart hash over `user_id`, `restaurant_id` and the
sorted `(dish_id, qty, unit_price_inr)` lines. Any cart change after preview
invalidates the confirmation. Confirmations are single-use and consumed
atomically.

## 5. Genie agent

- Natural-language ordering: the user types or speaks an order in plain
  English or Hinglish.
- Multi-turn conversations with context retention across turns.
- Clarification questions when the request is ambiguous.
- Cart modifications: add, change quantity, remove items.
- Explicit checkout confirmation: preview then approve; high-value orders need a
  separate acknowledgement of the total.
- Streaming and visible tool traces: SSE events show tool calls and results.
- Voice and Hinglish support via the browser Web Speech API.

The agent uses 18 tool declarations internally (8 MCP commerce tools plus 10
group-order actions backed by the REST API), but only the 8 MCP tools are
exposed to external clients.

## 6. Safety and guardrails

All critical checks run server-side:

- Dietary restrictions: vegan users only see dishes with `vegan_compatible=true`.
- Allergen filtering: declared allergens remove conflicting dishes; unknown
  allergen data is rejected for users with declared allergens.
- Budget enforcement: cart and order totals are checked against the user budget.
- Closed restaurant rejection: closed restaurants are excluded from search and
  rejected by cart and order operations.
- Prompt-injection protection: seed-time scanning, versioned system prompt,
  trusted profile context, delimited untrusted blocks with tag stripping.
- User isolation: every query is scoped by `user_id`; foreign ids return
  `NOT_FOUND`.
- High-value acknowledgement above ₹2,000.
- Confirmation invalidation after cart modifications.

The LLM is treated as untrusted. Safety never relies on LLM instructions alone.

## 7. Group ordering and bonus features

- Collaborative group ordering: host creates a group, shares an expiring invite
  link, participants add items to a shared cart.
- Participant attribution: each cart item records the contributing user.
- Shared cart: server-recalculated totals, row locks serialize concurrent
  updates.
- Host permissions: only the host can close, preview and place the order.
- Invitation links: `secrets.token_urlsafe(32)`, expiry via
  `GROUP_INVITE_TTL_HOURS` (default 168 h), host can rotate or revoke.
- Order tracking: combined order status, ETA and history for participants.
- Preference memory: profile preferences persist across sessions.
- Voice and Hinglish: browser Web Speech API, no paid speech service.

Endpoints: `/api/group-orders`, `/api/group-orders/{id}/stream`,
`/api/group-orders/{id}/place`.

## 8. Evaluation results

- **Layer A (deterministic)**: 25/25 tests passed.
- **Layer B (LLM-judged)**: blocked by Gemini API quota (429
  RESOURCE_EXHAUSTED). A previous run on 26 December 2026 reported 25/25
  passed; those results are not claimed as current.
- **Methodology**: Layer A uses a fake LLM provider; Layer B uses a real
  Gemini key; Layer C covers adversarial prompt-injection and safety tests.
- **Rate-limit handling**: Gemini 429 responses are classified as
  infrastructure errors, not test failures.
- **Evaluation mode**: `EVALUATION_MODE=true` blocks `place_order` and
  `place_group_order` at the service layer (403 `EVALUATION_ORDER_BLOCKED`).

## 9. Testing and verification

Latest verified results:

- Backend tests: 659 passed (unit 313, integration 90, agent/MCP/failure-injection
  187, evals/performance 69).
- MCP tests: 66/66 passed.
- Frontend tests: 90/90 passed.
- TypeScript: 0 errors.
- ESLint: 0 source errors.
- Production build: passed, 1,623 modules.
- Layer A evals: 25/25 passed.

Limitations: integration tests require a PostgreSQL container (testcontainers);
Layer B evals are blocked by Gemini quota.

## 10. Local setup

### Prerequisites

- Docker with Compose v2
- `make`
- [uv](https://docs.astral.sh/uv/) for tests, lint and type checks
- Node.js and npm (for the frontend)

### Clone

```sh
git clone https://github.com/amrita2008/Twiggy-Genie.git
cd Twiggy-Genie
```

### Backend environment

```sh
cp .env.example .env
# Edit .env as needed (DATABASE_URL, GEMINI_API_KEY, SENDGRID_API_KEY, etc.)
```

### Start the stack

```sh
make up
make migrate
make seed
curl http://127.0.0.1:8080/healthz
curl http://127.0.0.1:8080/readyz
```

### Frontend

```sh
cd web
npm install
npm run dev
# http://127.0.0.1:5173, proxies /api to the backend
```

### Test commands

```sh
make lint
make typecheck
make test
cd web && npm run lint && npm run typecheck && npm run build && npm test
```

### Make targets

| Target | Purpose |
| --- | --- |
| `make up` | Create `.env` if missing, build and start db + API |
| `make down` | Stop the Compose stack |
| `make migrate` | Run `alembic upgrade head` in the API container |
| `make seed` | Load the restaurant and dish dataset |
| `make test` | Run pytest |
| `make lint` | Run ruff |
| `make typecheck` | Run mypy |
| `make check` | Run lint, typecheck and tests |

### Test login instructions

There are no seeded demo users. Create an account via `POST /api/auth/signup`
or the signup page. For evaluation, use `POST /api/eval/token` when
`EVAL_TOKEN_ENABLED=true`, or issue an MCP token via `POST /api/tokens/mcp`.

## 11. API documentation

### Eval token endpoint

`POST /api/eval/token` (enabled only when `EVAL_TOKEN_ENABLED=true`).

Request:

```json
{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}
```

Response:

```json
{"token":"..."}
```

Required profile fields: `diet`, `allergens`, `city`, `budget`.

### EVAL_TOKEN_ENABLED

Defaults to `false`. Set to `true` during judging to allow eval token issuance.
When disabled, use `/api/auth/signup` and `/api/tokens/mcp` instead.

### Key endpoints

| Method | Path | Behaviour |
| --- | --- | --- |
| GET | /healthz | Liveness |
| GET | /readyz | Readiness |
| POST | /api/auth/signup | Create user, profile, session |
| POST | /api/auth/login | Authenticate |
| POST | /api/auth/logout | End session |
| GET | /api/auth/me | Current user |
| POST | /api/auth/forgot-password | Request reset email |
| POST | /api/auth/reset-password | Reset password with token |
| GET | /api/profile | Read profile |
| PUT | /api/profile | Update profile |
| GET | /api/preferences | Read preferences |
| GET | /api/restaurants | Search restaurants |
| GET | /api/restaurants/{id}/menu | Safe menu |
| GET | /api/cart | View cart |
| POST | /api/cart/items | Add/set/remove item |
| PATCH | /api/cart/items/{dish_id} | Update cart item |
| DELETE | /api/cart/items/{dish_id} | Remove cart item |
| POST | /api/orders/preview | Create confirmation |
| POST | /api/orders | Place order |
| GET | /api/orders | Order history |
| GET | /api/orders/{id} | Order detail |
| POST | /api/orders/{id}/cancel | Cancel order |
| GET | /api/orders/{id}/stream | SSE tracking |
| POST | /api/tokens/mcp | Issue MCP token |
| POST | /api/eval/token | Issue eval token (when enabled) |
| POST | /api/agent/conversations | Create conversation |
| POST | /api/agent/conversations/{id}/stream | SSE agent stream |
| GET | /api/agent/conversations/{id}/history | Conversation history |
| POST | /api/group-orders | Create group order |
| POST | /api/group-orders/join | Join group order |
| GET | /api/group-orders/{id} | Group order detail |
| POST | /api/group-orders/{id}/items | Add item to group cart |
| POST | /api/group-orders/{id}/preview | Preview group order |
| POST | /api/group-orders/{id}/place | Place group order |
| GET | /api/group-orders/{id}/stream | SSE group tracking |
| POST | /mcp | MCP Streamable HTTP |

## 12. Deployment

### Architecture

Vercel hosts the frontend. Render (Docker) hosts the backend. The backend uses
a PostgreSQL database (Neon or Render Postgres).

### Live URLs

- Frontend: https://twiggy-genie-web-theta.vercel.app
- Backend: https://twiggy-genie-aj6a.onrender.com

### Environment variables (by name only)

Backend (Render): `APP_ENV`, `PORT`, `DATABASE_URL`, `GEMINI_API_KEY`,
`GEMINI_MODEL`, `DOMAIN`, `CORS_ORIGINS`, `COOKIE_SAMESITE`,
`SENDGRID_API_KEY`, and optional SMTP variables.

Frontend (Vercel): `VITE_API_BASE_URL`.

### Health checks

- `/healthz` returns `{"status":"ok"}`.
- `/readyz` returns `{"status":"ready","checks":{"database":"ok"}}`.

### Render autoDeploy

Render has `autoDeploy: false` in `render.yaml`. Deploys must be triggered
manually from the Render dashboard or via a deploy hook.

## 13. Technology stack

Backend: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), asyncpg,
PostgreSQL 16, Alembic, argon2-cffi, structlog, uvicorn, google-genai, mcp 2.x,
httpx.

Frontend: React 18, Vite 6, TypeScript 5.7, Tailwind CSS 3.4, React Router 6,
lucide-react, Vitest, Testing Library, Playwright.

Tooling: uv, ruff, mypy, pytest, pytest-xdist, testcontainers, ESLint,
gitleaks, Docker, Caddy.

## 14. AI usage log

Gemini (via `google-genai`) is used server-side only:

- **Model**: configured by `GEMINI_MODEL` (default `gemini-3.5-flash-lite`).
- **Purpose**: natural-language ordering — parse user intent, select tools,
  ask clarifications, summarize tool results, produce final replies.
- **System prompt**: versioned (`genie-v4` in `app/agent/orchestrator.py`),
  temperature 0.2, max 8 agent steps, max 1024 output tokens.
- **Tool declarations**: 18 internal declarations (8 MCP commerce tools + 10
  group-order actions). Only 8 are exposed to external MCP clients.
- **Safety**: the LLM is treated as untrusted. All critical validation
  (diet, allergens, budget, open hours, confirmation hash) runs in the service
  layer and Tool Gate, not in LLM instructions.
- **Prompt-injection protection**: seed-time scanning, versioned system prompt,
  trusted profile context, delimited untrusted blocks with tag stripping.
- **Gemini API key** is server-side only (`GEMINI_API_KEY`), never sent to
  the browser.

## 15. Known limitations and future improvements

- Password reset emails need `SENDGRID_API_KEY`; otherwise the endpoint
  returns 503 `EMAIL_NOT_CONFIGURED`. Production end-to-end verification not
  yet performed.
- Layer B evals blocked by Gemini API quota (429).
- REST per-user rate limits beyond IP-based limits are not enabled.
- Agent-side blocked tool calls are logged as structured events, not written
  to `audit_log`.
- Order tracking is simulated (no real courier integration).
- Voice input uses browser Web Speech API (no paid speech service).
- httpx2 is a transitive dependency, not declared directly in pyproject.toml.
- Group ordering uses the REST API, not MCP tools.

## 16. Submission summary

Twiggy Genie is an AI-powered food ordering platform that lets users order
through natural language and voice, with server-side safety guardrails, a remote
MCP server with exactly 8 tools, and collaborative group ordering. It is live on
Vercel and Render, with 659 backend and 90 frontend tests passing and Layer A
evals 25/25.