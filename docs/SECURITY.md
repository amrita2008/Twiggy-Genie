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
- Session cookies use `HttpOnly`, `Secure` in production and `SameSite=Lax`.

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

## Planned for later phases

- Per-user REST rate limits and request size caps.
- Genie Tool Gate and deterministic approval detection.
- Strict CSP and no raw HTML rendering in the frontend.
- Optional PostgreSQL Row-Level Security as defence in depth.
- Optional notification webhook after commit.
