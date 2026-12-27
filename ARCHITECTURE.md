# Architecture — Twiggy Genie

This document describes the actual architecture of Twiggy Genie as implemented
in this repository. Every component and flow listed here exists in the code.

## 1. System architecture

```mermaid
graph TB
    subgraph Client
        Browser[Browser / React Web App]
        ExtMCP[External MCP Client]
    end
    subgraph Backend[FastAPI Service - single process]
        REST[REST Routers /api/*]
        MCP[MCP Server /mcp - 8 tools]
        Agent[Genie Agent]
        Gate[Tool Gate]
        Services[Service Layer]
        DB[SQLAlchemy async / PostgreSQL]
    end
    subgraph Storage
        PG[(PostgreSQL 16)]
    end
    subgraph External
        Gemini[Gemini API]
        SendGrid[SendGrid HTTPS API]
    end
    Browser --> REST
    Browser --> Agent
    ExtMCP --> MCP
    REST --> Services
    MCP --> Services
    Agent --> Gate
    Gate --> MCP
    Services --> DB
    DB --> PG
    Agent --> Gemini
    Services --> SendGrid
```

## 2. Components

- **Frontend**: React 18 + Vite 6 + TypeScript + Tailwind CSS. Static build in
  `web/dist/`. Dev server proxies `/api`, `/healthz`, `/readyz` to the backend.
- **Backend**: FastAPI (Python 3.12) hosting REST routers, the MCP server and
  the Genie agent in one process (`app/main.py`).
- **Database**: PostgreSQL 16 via async SQLAlchemy + asyncpg + Alembic migrations.
- **Agent**: Gemini via `google-genai`, with a deterministic Tool Gate and
  durable approvals in PostgreSQL.
- **MCP**: remote Streamable HTTP transport at `/mcp`, bearer auth, exactly 8 tools.
- **Email**: password-reset links via SendGrid HTTPS Mail Send API
  (`app/services/email.py`).

## 3. Genie agent request/response flow

1. User sends a message to `POST /api/agent/conversations/{id}/stream`.
2. Backend loads the conversation, profile and approval state from PostgreSQL.
3. The orchestrator (`app/agent/orchestrator.py`) builds a system prompt from
   trusted profile context (city, diet, allergens, budget).
4. The LLM (Gemini) receives the conversation history, system prompt and tool
   specs. It may emit tool calls.
5. Each tool call is validated by `validate_tool_arguments` and then by the
   Tool Gate (`app/agent/tool_gate.py`).
6. Approved tool calls run through the in-process MCP client with the user's
   bearer token, hitting the same 8 MCP tools external clients use.
7. Tool results return to the LLM; the loop repeats until a final text reply.
8. The orchestrator streams SSE events: `message_start`, `assistant_delta`,
   `tool_call`, `tool_result`, `approval_required`, `message_complete`, `error`.
9. All messages and approvals are persisted to PostgreSQL.

The agent never touches the database directly. It only calls MCP tools.

## 4. Authentication and authorization

- Passwords hashed with argon2 (`app/auth/service.py`).
- Sessions: `ApiToken` rows with kind `session`, `mcp`, or `eval`, with expiry
  and revocation.
- Login sets an HttpOnly session cookie.
- MCP requests carry `Authorization: Bearer <token>`; identity is resolved only
  from the token. Tool inputs never carry `user_id`.
- Every query is scoped by `user_id`; foreign ids return `NOT_FOUND`.
- Password reset: single-use token, expiry via `PASSWORD_RESET_TTL_MIN`,
  revokes all sessions on success (`app/services/password_reset.py`).

## 5. Database data model

Key entities (`app/db/models.py`):

- `User` — id, email, password_hash, is_eval, created_at
- `Profile` — user_id (PK, FK), city, lat/lng, diet, allergens, default_budget_inr
- `ApiToken` — id, user_id, token_hash, kind (session/mcp/eval), expires_at, revoked_at
- `PasswordResetToken` — id, user_id, token_hash, expires_at, used_at
- `Restaurant` — id, name, city, cuisines, lat/lng, rating, is_open, opens/closes_at, injection_flag
- `Dish` — id, restaurant_id, name, kind, jain_friendly, vegan_compatible, spice_level, allergens, price_inr, prep_time_min, injection_flag
- `Cart` — id, user_id (unique), restaurant_id, updated_at
- `CartItem` — cart_id + dish_id (PK), qty
- `Confirmation` — id, user_id, cart_hash, total_inr, eta_min, requires_high_value_ack, snapshot, expires_at, used_at, kind, group_order_id
- `Order` — id, user_id, restaurant_id, total_inr, eta_min, delivery_address, placed_at, cancelled_at, confirmation_id (unique), group_order_id
- `OrderItem` — id, order_id, dish_id, name, unit_price_inr, qty, user_id
- `OrderEvent` — id, order_id, status, at (unique per order+status)
- `ChatSession` — id, user_id, pending_confirmation_id, stated_budget_inr
- `ChatMessage` — id, session_id, role, content (JSONB)
- `AgentApproval` — id, user_id, session_id, confirmation_id, requires_high_value_ack, approved_at, high_value_acked_at, expires_at, consumed_at
- `GroupOrder` — id, host_user_id, restaurant_id, token, token_expires_at, token_revoked_at, status, closed_at, total_inr, pending_confirmation_id
- `GroupOrderParticipant` — id, group_order_id, user_id, role, joined_at, left_at
- `GroupOrderItem` — id, group_order_id, dish_id, user_id, qty, added_at
- `AuditLog` — id, user_id, tool, outcome, args (JSONB), at

## 6. Order lifecycle and group-order workflow

**Single order:**
1. `search_restaurants` / `get_menu` (diet/allergen filtered).
2. `add_to_cart` (database prices, cart hash invalidated on change).
3. `preview_order` locks cart, validates safety and prices, creates a single-use
   confirmation with a SHA-256 cart hash. Expires after `CONFIRMATION_TTL_MIN`.
4. `place_order` requires the exact confirmation id. Rejects missing/foreign
   (`CONFIRMATION_NOT_FOUND`), reused (`CONFIRMATION_USED`), expired
   (`CONFIRMATION_EXPIRED`), cart-changed (`CONFIRMATION_CART_CHANGED`).
5. Orders above ₹2,000 require `acknowledge_high_value=true`.
6. `track_order` returns simulated status, ETA and history.
7. `cancel_order` allowed only before `OUT_FOR_DELIVERY`.

Order status progresses via `OrderEvent` rows (simulated by `sim_speed`).

**Group order:**
1. Host creates group (`POST /api/group-orders`), gets an invite token.
2. Participants join via token (`POST /api/group-orders/join`).
3. Participants add items to the shared cart (attribution recorded).
4. Host closes the group, then previews and places the order.
5. Group order places a single `Order` linked to the group.

Group ordering uses the REST API, not MCP tools.

## 7. MCP integration — exactly 8 tools

Registered in `app/mcp/tools/`:

1. `search_restaurants` — search open restaurants, filtered to user diet/allergens.
2. `get_menu` — restaurant menu filtered to user diet/allergens.
3. `add_to_cart` — add/set/remove a dish, database prices, invalidates confirmations.
4. `view_cart` — current cart with prices, budget comparison, high-value flag.
5. `preview_order` — validate cart, create expiring single-use confirmation.
6. `place_order` — place order with valid confirmation id.
7. `track_order` — status, ETA, history for one order.
8. `cancel_order` — cancel before OUT_FOR_DELIVERY.

Transport: Streamable HTTP at `/mcp`. Bearer auth. Origin validation. 64 KB body
cap. Per-user rate limits. Tool annotations mark read-only and destructive tools.

## 8. Guardrails, prompt-injection protection and order confirmation

- Diet filtering: vegan users only see dishes with `vegan_compatible=true`.
- Allergen filtering: declared allergens remove conflicting dishes; unknown
  allergen data rejected for users with declared allergens.
- Budget enforcement: cart and order totals checked against user budget.
- Closed restaurant rejection: excluded from search, rejected by cart/order ops.
- Prompt-injection protection: seed-time scanning (`injection_flag`), versioned
  system prompt, trusted profile context, delimited untrusted blocks with tag
  stripping (`_TAG_STRIP_RE`).
- User isolation: every query scoped by `user_id`.
- High-value acknowledgement above ₹2,000.
- Confirmation invalidation after cart modifications (cart hash mismatch).
- Tool Gate is deterministic code, not LLM instructions. The LLM is untrusted.

## 9. Evaluation architecture

- Layer A: deterministic, uses a fake LLM provider. 25/25 pass.
- Layer B: LLM-judged with real Gemini key. Blocked by Gemini quota (429).
- Layer C: adversarial prompt-injection and safety tests.
- `EVALUATION_MODE` config flag: when true, `place_order` and `place_group_order`
  are blocked at the service layer with `EVALUATION_ORDER_BLOCKED` (403). Used
  for eval runs only. Never enable in production.
- Gemini 429 responses classified as infrastructure errors, not test failures.

## 10. SSE / live order tracking

- `GET /api/orders/{order_id}/stream` — SSE tracking for a single order.
- `GET /api/group-orders/{group_id}/stream` — SSE for group order updates.
- `POST /api/agent/conversations/{conversation_id}/stream` — SSE agent stream
  with events: `message_start`, `assistant_delta`, `tool_call`, `tool_result`,
  `approval_required`, `message_complete`, `error`.
- Order status progresses via `OrderEvent` rows, simulated by `sim_speed`.

## 11. Deployment architecture

- Frontend: Vercel (static Vite build). `VITE_API_BASE_URL` points to backend.
- Backend: Render (Docker, Free plan). `autoDeploy: false`. Health check `/healthz`.
- Database: PostgreSQL (Neon or Render Postgres). `DATABASE_URL` with asyncpg.
- Single uvicorn worker (`--workers 1`) for in-memory SSE/rate-limit consistency.
- Migrations run on container start (`alembic upgrade head`).

## 12. Technology choices, trade-offs and known limitations

**Choices:**
- FastAPI + async SQLAlchemy + asyncpg for async I/O.
- PostgreSQL 16 for relational data and JSONB.
- Gemini via google-genai for the agent.
- Streamable HTTP MCP transport for remote tool access.
- SendGrid HTTPS API instead of SMTP (Render Free blocks SMTP ports 465/587).

**Trade-offs:**
- Single worker limits horizontal scaling but keeps in-memory state consistent.
- Simulated order tracking (no real courier integration).
- Voice input uses browser Web Speech API (no paid speech service).

**Known limitations:**
- Password reset emails need `SENDGRID_API_KEY`; otherwise endpoint returns 503
  `EMAIL_NOT_CONFIGURED`. Not end-to-end verified in production.
- REST per-user rate limits beyond IP-based limits are not enabled.
- Agent-side blocked tool calls are logged as structured events, not written
  to `audit_log`.
- Layer B evals blocked by Gemini quota.
- httpx2 is a transitive dependency (via google-genai, mcp), not declared
  directly in pyproject.toml.
- pip-audit reports vulnerabilities in transitive/environment packages.