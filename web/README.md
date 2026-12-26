# Twiggy Genie Web (Phase 6)

React 18 + Vite + TypeScript + Tailwind frontend for the Phase 0–5 FastAPI backend.

## Run locally

```sh
# Terminal 1: backend on http://127.0.0.1:8080 (make up, migrate and seed first)
# Terminal 2:
cd web
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

The dev server proxies `/api`, `/healthz` and `/readyz` to `VITE_API_PROXY_TARGET`
(default `http://127.0.0.1:8080`). The production build output is `web/dist/`.

For a separate backend origin (Vercel frontend + Render backend), copy
`.env.example` to `.env.local` and set `VITE_API_BASE_URL` to the public backend
base URL (for example `https://YOUR-RENDER-SERVICE.onrender.com`). Leave it
empty for local development and same-origin deployments. Never put backend
secrets in `VITE_*` variables.

## Checks

```sh
cd web
npm run lint
npm run typecheck
npm run build
npm test
```

## Routes

| Route | Screen |
| --- | --- |
| `/` | Home: hero, offer tiles, categories, real restaurants and dish discovery |
| `/explore` | Restaurant search with URL-backed backend filters |
| `/restaurant/:id` | Restaurant menu with safe dietary and allergen details |
| `/genie` | Genie chat over the real agent SSE stream |
| `/cart` | Server-synced cart, preview and secure order placement |
| `/orders` | Order history |
| `/orders/:id` | Order tracking, live SSE updates and cancellation |
| `/profile` | Profile and food preferences |
| `/login`, `/signup` | Session cookie authentication |
| `/credits` | Food photo credits and attributions |

Cart, Genie, orders and profile routes are protected. Guests are redirected to
`/login?next=...` and returned after login.

## Architecture

- `src/lib/api.ts`: typed API client for auth, profile, restaurants, cart,
  orders and agent endpoints. One centralized error envelope parser.
- `src/lib/sse.ts`: strict SSE frame parser for JSON agent events. No automatic
  retry is built into the transport.
- `src/context/AuthContext.tsx`: restores the HttpOnly session cookie with
  `GET /api/auth/me` + `GET /api/profile`, handles login, signup, logout and
  global 401 session clearing.
- `src/context/CartContext.tsx`: the server cart is the source of truth. Every
  mutation replaces local state with the cart returned by the backend and
  increments a revision counter.
- `src/pages/GeniePage.tsx`: real `POST /api/agent/conversations/{id}/stream`
  client. Handles `message_start`, `assistant_delta`, `tool_call`,
  `tool_result`, `approval_required`, `message_complete` and `error`. Dedups by
  `event_id`, preserves order, ignores repeated event ids, and only marks an
  order placed on a successful `place_order` tool result. Retry is offered only
  for safe transport/interruption failures and reuses the same
  `client_message_id`.
- `src/pages/CartPage.tsx`: preview and approval fallback outside Genie. Shows
  the exact server summary, expiry timer and warnings. High-value orders need a
  separate unchecked acknowledgement before placement.
- `src/components/`: reusable UI, layout, header/mobile navigation, cart drawer,
  dish/restaurant cards, dialogs and state components.

## Auth storage and trade-offs

The backend sets an HttpOnly session cookie with SameSite=Lax. The frontend
never reads or writes the cookie, never stores tokens in `localStorage` or
`sessionStorage`, and never logs credentials. XSS cannot read the token, but
CSRF is mitigated by SameSite plus the backend Origin checks; production Caddy
should also set a strict CSP. On any API 401 the session is cleared and
protected routes redirect to login.

## Genie approval semantics

The backend has no `/approve` endpoint. Approval is the user's next explicit
message to the agent:

- Ordinary approval button sends `Yes, I approve this order.`
- High-value orders require a separate checkbox and confirmation button that
  send `Yes, I understand the high value total of ₹{total} and confirm this order.`
- The approval card expires when `expires_at` passes and invalidates if the
  cart revision changes. Nothing is shown as placed until the backend returns a
  successful `place_order` result.

Chat history does not expose pending approvals, so after a reload the user must
ask Genie to preview again. This is shown in the UI and is a backend limitation.

## Images and credits

Dish and restaurant photos are real CC-licensed Wikimedia Commons photos used
as clearly labelled "Illustrative" fallbacks. The backend dataset has no
verified image field. Attribution metadata is in `public/images/ATTRIBUTIONS.json`
and shown at `/credits`.

## Known limitations

- Live Gemini responses need `GEMINI_API_KEY` on the backend. Without it the
  Genie endpoint returns HTTP 503 `LLM_NOT_CONFIGURED`; the UI shows a clear
  message and keeps all manual cart/order flows available.
- Menu search and kind tabs on a restaurant page are local narrowing of the
  already server-filtered safe menu. They never override backend safety checks.
- Chat pending approval state is not restored after reload.
- Agent rate limiting is the backend in-memory per-process limiter.
