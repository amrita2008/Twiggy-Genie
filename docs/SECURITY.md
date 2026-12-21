# Twiggy Genie Security

This document summarizes the security controls implemented in Phase 1 and the
controls still planned for later phases. See `docs/ARCHITECTURE.md` section 7
for the trust-boundary model.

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
- Identity is resolved from the bearer token or the `twiggy_session` cookie, never
  from request arguments.

### Transport and request handling

- Origin check and per-IP rate limiting are applied as middleware.
- Request bodies and query strings are not logged; the request middleware logs
  method, path, status and duration only.
- Unexpected errors return a generic `INTERNAL` message; details stay in logs.

### Data and content safety

- Restaurant and dish descriptions are scanned at seed time. The six known
  injection descriptions are flagged and replaced with neutral placeholders in
  `description_clean`; raw descriptions are not returned by ordinary API output.
- `Dish.vegan_compatible` is nullable and defaults to unknown. Vegan
  compatibility is never inferred from `veg_type`; unknown compatibility is
  rejected for vegan users.

### Database and secrets

- No credentials are committed. `.env` is git-ignored and excluded from the
  Docker build context.
- PostgreSQL has no published host port in Compose; only the API container
  reaches it on the private network.
- The container runs as non-root UID/GID 10001 with a read-only root filesystem
  and all capabilities dropped.
- Dependencies are locked in `uv.lock` and audited with `pip-audit`; secrets are
  scanned with `gitleaks`.

## Planned for later phases

- Session cookies with `HttpOnly`, `Secure`, `SameSite=Lax`.
- Per-user rate limits and request size caps.
- Confirmation IDs: server-issued, single-use, expiring, cart-bound.
- Genie Tool Gate and deterministic approval detection.
- Strict CSP and no raw HTML rendering in the frontend.
- Optional PostgreSQL Row-Level Security as defence in depth.
