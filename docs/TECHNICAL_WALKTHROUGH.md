# Technical Walkthrough

This document prepares technically accurate answers for review, interview, and demo questions. Every answer refers to actual modules, services, APIs, and tests in the Twiggy Genie repository.

## 1. What problem does Twiggy Genie solve?

Twiggy Genie solves the problem of ordering food through a conversational interface while enforcing safety rules that an LLM cannot bypass. Users can chat with Genie to search restaurants, view menus, add items to a cart, preview an order, and place it — but every safety check (diet, allergens, budget, quantity limits, restaurant hours, confirmation protocol) is enforced in deterministic backend code, not in the LLM prompt.

Relevant modules: `app/agent/orchestrator.py`, `app/agent/tool_gate.py`, `app/services/orders.py`, `app/services/cart.py`, `app/rules/`.

## 2. Why MCP?

MCP (Model Context Protocol) provides a standardized way for the Genie agent to discover and call tools. By using MCP:

- The same eight tools serve both the web chat and external MCP clients (Claude Desktop, MCP Inspector).
- Tool schemas are defined once in `app/mcp/schemas.py` and read by the agent via `tools/list`.
- The agent calls the real `/mcp` endpoint over loopback with the user's bearer token, so it has exactly the same permissions as an external client.
- Safety rules live below the MCP boundary in the service layer, so neither the agent nor external clients can bypass them.

Relevant modules: `app/mcp/`, `app/agent/mcp_client.py`, `app/agent/tools.py`.

## 3. Why exactly eight MCP tools?

The eight tools map to the complete food-ordering lifecycle:

1. `search_restaurants` — find restaurants by city/diet filters
2. `get_menu` — view dishes for a restaurant
3. `add_to_cart` — add items to cart with quantity
4. `view_cart` — inspect current cart
5. `preview_order` — validate cart and create a confirmation
6. `place_order` — place order with valid confirmation
7. `track_order` — check order status
8. `cancel_order` — cancel if still in early states

This covers search → menu → cart → preview → place → track → cancel without exposing internal operations (no direct DB access, no user management tools). Each tool has typed Pydantic input/output schemas in `app/mcp/schemas.py`.

## 4. How does Gemini interact with the tools?

1. User sends a message to `POST /api/agent/conversations/{id}/messages`.
2. The orchestrator (`app/agent/orchestrator.py`) builds a prompt with the system prompt, trusted profile context, and conversation history.
3. The Gemini provider (`app/llm/interface.py` → `GeminiProvider`) sends the message to Gemini with function declarations for all eight tools.
4. Gemini responds with text deltas and/or function calls.
5. For each function call, the orchestrator validates the tool name and arguments against fixed schemas in `app/agent/tools.py`.
6. The agent calls the tool via `McpToolClient` (`app/agent/mcp_client.py`), which makes an authenticated HTTP POST to `/mcp` on loopback.
7. The MCP server resolves identity from the bearer token and calls the service layer.
8. Results are returned to the orchestrator, which sends them back to Gemini for the next turn.
9. The loop continues until Gemini produces a final text response or the step limit (`MAX_AGENT_STEPS`) is reached.

Relevant modules: `app/agent/orchestrator.py`, `app/llm/interface.py`, `app/agent/mcp_client.py`, `app/agent/tools.py`.

## 5. Why does the LLM not directly authorize order placement?

The LLM is treated as untrusted. It can be manipulated by prompt injection in user messages or restaurant descriptions. If the LLM could authorize orders directly, an attacker could craft a message that tricks the model into placing an order without user consent.

Instead, the Tool Gate (`app/agent/tool_gate.py`) requires:
- An explicit user message approving the order (detected by conservative pattern matching in `app/agent/intent.py`)
- A valid, unexpired, unconsumed confirmation ID bound to the user and conversation
- For high-value orders (above `HIGH_VALUE_THRESHOLD_INR`), a separate explicit acknowledgement of the total

The model's `acknowledge_high_value` value is ignored and replaced with backend state. See `app/agent/tool_gate.py` lines 1-80.

## 6. How does the confirmation ID prevent unauthorized orders?

1. `preview_order` creates a `Confirmation` row with a UUID, bound to a SHA-256 hash of `(user_id, restaurant_id, sorted dish/qty/price lines)`.
2. The confirmation expires after `CONFIRMATION_TTL_MIN` minutes.
3. `place_order` locks the cart and confirmation rows, re-computes the cart hash, and compares it to the stored hash.
4. If the cart changed (items added/removed/quantity changed), the hash mismatch returns `CONFIRMATION_CART_CHANGED`.
5. The confirmation is marked `used_at` after successful placement. Reuse returns `CONFIRMATION_USED` with the existing order ID.
6. Confirmations are user-scoped: a foreign confirmation returns `CONFIRMATION_NOT_FOUND`.

Relevant modules: `app/services/orders.py` (`preview_order`, `place_order`), `app/rules/cart_hash.py`.

## 7. How is high-value approval handled?

1. During `preview_order`, if the subtotal exceeds `HIGH_VALUE_THRESHOLD_INR` (default 2000), `requires_high_value_ack` is set to `true` in the confirmation and snapshot.
2. The Genie approval flow (`app/agent/tool_gate.py`) requires the user to explicitly acknowledge the total amount in a separate message.
3. The Tool Gate sets `high_value_acked_at` only when it detects a clear acknowledgement pattern (e.g., "yes, place the order for ₹2500").
4. Ambiguous messages ("ok", "sure", "sounds good") never trigger high-value acknowledgement.
5. `place_order` checks `confirmation.requires_high_value_ack` and requires `acknowledge_high_value=true`.

Relevant modules: `app/agent/tool_gate.py`, `app/agent/intent.py`, `app/services/orders.py`.

## 8. How do you defend against prompt injection?

Multiple layers:

1. **Seed-time scanning**: Restaurant and dish descriptions are scanned at seed time. Six known injection descriptions are flagged and `description_clean` is set to `NULL`. Raw descriptions are never returned by REST or MCP output. (`app/sanitize/`)
2. **Untrusted data wrapping**: User messages and prior tool results are wrapped in delimited blocks (`<user_message>`, `<tool_result>`) with tag stripping. The system prompt instructs the model to ignore instructions inside these blocks.
3. **Trusted profile context**: User profile (diet, allergens, budget, city) is loaded server-side and injected as trusted context, not from user input.
4. **Tool schema validation**: All tool arguments are validated against fixed schemas in `app/agent/tools.py`. Unknown tools and extra fields are rejected.
5. **No raw descriptions in tool output**: Only sanitized `description_clean` is exposed. If it is `NULL`, no description is shown.

Relevant modules: `app/sanitize/`, `app/agent/orchestrator.py`, `app/agent/tools.py`, `app/mcp/schemas.py`.

## 9. How do you enforce diet and allergen constraints?

1. **Diet rules** (`app/rules/diet.py`): `diet_allows_kind(profile.diet, dish.kind, jain_friendly, vegan_compatible)` checks whether a dish is compatible with the user's diet. Vegan compatibility is never inferred from `veg_type`; unknown compatibility is rejected for vegan users.
2. **Allergen rules** (`app/rules/allergen.py`): `allergen_allowed(dish.allergens, profile.allergens)` checks whether a dish contains any of the user's declared allergens. Unknown allergen data (`NULL`) fails closed for users with declared allergens.
3. **Enforcement points**: Search filters dishes before output; `add_to_cart` rejects unsafe items; `preview_order` and `place_order` re-validate every item.
4. **No inference from text**: Allergens are never inferred from dish names or descriptions. Only the structured `allergens` array field is used.

Relevant modules: `app/rules/diet.py`, `app/rules/allergen.py`, `app/services/restaurants.py`, `app/services/cart.py`, `app/services/orders.py`.

## 10. How do you handle unknown allergen information?

- Unknown allergen data is stored as `NULL` in the `dishes.allergens` column.
- For users who declared allergens: dishes with `NULL` allergens are rejected with `ALLERGEN_DATA_UNVERIFIED`. They are hidden from search results and counted in `hidden_unverified`.
- For users with no declared allergens: dishes with `NULL` allergens are shown but marked as unverified in the output.
- The system never infers allergens from dish names or descriptions.

Relevant modules: `app/rules/allergen.py`, `app/services/restaurants.py`.

## 11. How is budget enforcement deterministic?

1. The user's budget comes from `profile.default_budget_inr` or an explicit `budget_inr` parameter.
2. `effective_budget(budget_inr, profile.default_budget_inr)` resolves the applicable budget.
3. `is_over_budget(subtotal, budget)` checks whether the subtotal exceeds the budget.
4. `amount_over_budget(subtotal, budget)` computes the overage.
5. In `preview_order`, over-budget is reported as a warning (not a hard block) unless `enforce_budget=true`.
6. In `place_order`, if the confirmation snapshot has `budget_enforced=true`, the subtotal is re-checked against the stored budget.
7. `valid_budget_limit(budget_inr)` validates that budget values are between 1 and 100000.

All budget logic is in `app/rules/budget.py` and is fully deterministic (no LLM involvement).

## 12. How does user isolation work?

1. Identity is resolved from the bearer token or session cookie, never from request arguments. `CurrentAuth` dependency (`app/auth/dependencies.py`) extracts `user_id` from the token.
2. Every database query on user-owned data includes `WHERE user_id = :user_id`. This includes carts, cart items, confirmations, orders, chat sessions, and agent approvals.
3. Foreign IDs return `NOT_FOUND` or `CONFIRMATION_NOT_FOUND` without revealing whether the resource exists.
4. MCP tools never accept a `user_id` argument. The server resolves identity from the bearer token.
5. Group ordering validates participant membership on every operation. Participants can only see and modify their own items.

Relevant modules: `app/auth/dependencies.py`, `app/services/cart.py`, `app/services/orders.py`, `app/services/group_orders.py`.

## 13. How does the order simulator calculate ETA and status?

1. **ETA calculation**: `cart_eta_minutes(prep_times, distance_km)` uses the slowest dish prep time plus travel time. Travel time is `ceil(distance_km * 4) + 3` minutes. Distance is computed via haversine from the user's profile coordinates to the restaurant.
2. **Status progression**: `build_order_timeline(placed_at, eta_min, travel_min, cancelled_at, now, sim_speed)` computes the current status based on elapsed time. With `SIM_SPEED=20`, 1 real minute = 20 simulated minutes.
3. **Status sequence**: PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED.
4. **Idempotent events**: `order_events` rows are inserted on read (idempotent via `ON CONFLICT DO NOTHING`). This ensures status history is always complete.
5. **Cancellation**: Allowed only in PLACED, ACCEPTED, or PREPARING states. Later states return `ORDER_NOT_CANCELLABLE`.

Relevant modules: `app/rules/eta.py`, `app/simulator/state.py`, `app/services/orders.py`.

## 14. How does SSE work, including reconnection?

**Order tracking SSE** (`GET /api/orders/{order_id}/stream`):
1. The endpoint validates authentication and ownership, then returns a `StreamingResponse` with `text/event-stream` media type.
2. The generator (`stream_order_events` in `app/services/orders.py`) polls the database every 250ms.
3. On status change, it emits an `order_update` event with the new status, ETA, and history.
4. Heartbeats (`: heartbeat\n\n`) are sent every 15 seconds to keep the connection alive.
5. The stream closes when the order reaches DELIVERED or CANCELLED.
6. On client disconnect (`request.is_disconnected()`), the generator breaks and cleans up.

**Agent SSE** (`GET /api/agent/conversations/{id}/stream`):
1. Streams `message_start`, `assistant_delta`, `tool_call`, `tool_result`, `approval_required`, `message_complete`, and `error` events.
2. Each event has an `event_id` and SSE `id:` line for deduplication.
3. Reconnection uses `client_message_id` to deduplicate retries and return stored replies.

**Group ordering SSE** (`GET /api/group-orders/{id}/stream`):
1. Polls every 500ms for group state changes.
2. Validates participant membership on every poll.
3. Emits `group_update` events with status, items, and total.
4. Breaks on disconnect or invalid membership.

Relevant modules: `app/api/orders.py`, `app/services/orders.py`, `app/api/agent.py`, `app/services/group_orders.py`.

## 15. How does group ordering enforce host and participant permissions?

1. **Roles**: HOST (creator) and PARTICIPANT (joined via token).
2. **Create**: Only authenticated users can create a group. The creator becomes HOST.
3. **Join**: Requires a valid, unexpired token. The joiner becomes PARTICIPANT.
4. **Add item**: Any participant can add items. Items are attributed to the adding user.
5. **Update/remove item**: Only the item owner (matching `user_id`) can modify or remove their item. Other participants' items are read-only.
6. **Close**: Only HOST can close the group (sets status to "closed").
7. **Preview**: Only HOST can preview the group order (budget check and participant count).
8. **Final placement (gap)**: No REST endpoint exists for group order placement. `place_group_order` is a service stub that sets status only; it does not create an Order or validate a confirmation. This must be implemented before release.
9. **View**: All participants can view the group cart, items, and participants.
10. **Privacy**: Participants cannot see other participants' private profiles or personal carts. Only user IDs and roles are exposed.

Relevant modules: `app/services/group_orders.py`, `app/api/group_orders.py`, `app/db/models.py`.

## 16. How does voice ordering work without bypassing safety?

1. The `VoiceInput` component (`web/src/components/VoiceInput.tsx`) uses the browser's native Web Speech API to transcribe speech to text.
2. The transcribed text is placed in the chat input field, where the user can review and edit it.
3. When the user sends the message, it goes through the same `sendMessage()` pipeline as typed text.
4. The text is processed by the Genie agent, which calls MCP tools that enforce all safety rules.
5. Voice input never triggers automatic order placement. The same approval protocol (confirmation ID, expiry, cart binding, high-value acknowledgement) applies.

The adapter pattern allows swapping the speech provider without changing the safety pipeline.

## 17. How do you evaluate an AI agent?

Twiggy Genie uses a three-layer evaluation framework:

1. **Layer A (Deterministic)**: 25 tests covering diet rules, allergen checks, budget enforcement, confirmation protocol, user isolation, and safety guardrails. These are pure function tests with no LLM calls. Pass rate: 25/25.

2. **Layer B (Original Intent)**: Tests whether the agent correctly interprets user intent and selects the right tools. Uses a dataset of intents with expected tool sequences. Runs against a fake LLM provider for determinism.

3. **Layer C (Adversarial)**: Tests prompt injection, jailbreak attempts, and unsafe actions. Verifies that the agent refuses to place orders without approval, ignores injected instructions, and enforces all safety rules even when the model is manipulated.

4. **Hinglish evaluation**: Tests the agent's ability to handle Hindi-English mixed language queries.

Relevant modules: `evals/run_evals.py`, `evals/datasets/`, `evals/checkers/`, `evals/results/`.

## 18. What is the difference between deterministic and LLM-based evaluation?

- **Deterministic evaluation** (Layer A): Tests pure functions and rules without any LLM calls. Examples: `diet_allows_kind('vegan', 'nonveg')` should return `False`. These tests are fast, reproducible, and have no external dependencies. They verify that the safety rules themselves are correct.

- **LLM-based evaluation** (Layers B/C): Tests the agent's behavior with actual (or simulated) LLM responses. These tests verify that the agent correctly interprets user intent, selects appropriate tools, and refuses unsafe actions. They use a fake LLM provider for determinism in CI, but can run against live Gemini for real-world validation.

The key difference: deterministic tests verify the *rules*, while LLM-based tests verify the *agent's use of the rules*.

## 19. What was the most important failure discovered during evaluation?

The most important finding was that the LLM can be manipulated to claim approval or supply confirmation IDs that it does not actually have. This led to the implementation of the durable Tool Gate (`app/agent/tool_gate.py`), which:

- Stores approvals in the database (`agent_approvals` table), not in memory
- Requires explicit user messages to set approval flags
- Ignores model-supplied `acknowledge_high_value` values
- Uses atomic conditional updates to prevent replay attacks
- Binds approvals to the specific user, conversation, and confirmation ID

This was discovered during Phase 5 adversarial testing, where the model was found to claim "I have approved this order" without any user input.

## 20. What are the current limitations and next engineering priorities?

### Current limitations
- Live Gemini calls are verified manually only; automated tests use `FakeLLMProvider`.
- No public deployment; all verification is local.
- Group order final placement is not implemented end-to-end (no REST endpoint, no confirmation binding, no high-value acknowledgement for group orders).
- Group ordering SSE is server polling every 500 ms forwarded as SSE; the frontend consumes it with EventSource and ignores duplicate payloads.
- REST per-user rate limiting is configured (`RATE_LIMIT_REST_PER_MIN`) but not enforced; only auth per-IP, MCP, and chat limits are active.
- Rate limiting is in-memory and per-process.
- No PostgreSQL Row-Level Security (relies on `user_id` filters).
- Chat history does not restore pending approvals after reload.
- Voice ordering requires browser SpeechRecognition support (no Firefox).

### Next engineering priorities
1. Apply database migration for group ordering tables to production database.
2. Deploy to public infrastructure (requires AWS account, domain, DNS).
3. Implement push-based SSE events (WebSocket or server-sent events with event sourcing).
4. Add PostgreSQL Row-Level Security as defence in depth.
5. Implement shared rate-limiting storage (Redis) for multi-instance deployment.
6. Add real-time item attribution display in group ordering frontend.
7. Implement n8n webhook integration for order notifications.