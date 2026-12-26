#!/usr/bin/env bash
# Production smoke test for Twiggy Genie.
# Usage:
#   BASE_URL=https://your.domain SMOKE_TOKEN=<token> ./deploy/smoke.sh
#   or: ./deploy/smoke.sh https://your.domain [token]
# If no token is given and EVAL_TOKEN_ENABLED=true on the server, one is issued.
set -u

BASE_URL="${1:-${BASE_URL:-}}"
TOKEN="${2:-${SMOKE_TOKEN:-}}"
if [ -z "${BASE_URL}" ]; then
    echo "BASE_URL is required (e.g. https://twiggy.example.com)" >&2
    exit 2
fi
BASE_URL="${BASE_URL%/}"

CURL_INSECURE=""
if [ "${SMOKE_INSECURE:-0}" = "1" ]; then CURL_INSECURE="-k"; fi
case "${BASE_URL}" in *localhost*|*127.0.0.1*) CURL_INSECURE="-k";; esac

PASS=0
FAIL=0
ok() { echo "PASS: $1"; PASS=$((PASS+1)); }
no() { echo "FAIL: $1"; FAIL=$((FAIL+1)); }

# 1. Public HTTPS availability
if curl -fsS $CURL_INSECURE -o /dev/null --max-time 15 "${BASE_URL}/"; then ok "public HTTPS"; else no "public HTTPS"; fi

# 2. Valid TLS certificate (default CA verification; skipped for localhost)
if [ -n "$CURL_INSECURE" ]; then
    echo "SKIP: TLS certificate (insecure mode)"; 
else
    if curl -fsS -o /dev/null --max-time 15 "${BASE_URL}/healthz"; then ok "TLS certificate"; else no "TLS certificate"; fi
fi

# 3. HTTP -> HTTPS redirect
REDIR_CODE=$(curl -s -o /dev/null -w "%{http_code}" --max-time 15 "http://${BASE_URL#https://}/" 2>/dev/null || true)
if [ "$REDIR_CODE" = "301" ] || [ "$REDIR_CODE" = "302" ] || [ "$REDIR_CODE" = "308" ]; then ok "HTTP to HTTPS redirect"; else no "HTTP to HTTPS redirect"; fi

# 4. Frontend response
if curl -fsS $CURL_INSECURE --max-time 15 "${BASE_URL}/" | grep -q '<div id="root"></div>'; then ok "frontend response"; else no "frontend response"; fi

# 5. SPA route fallback
SPA_CODE=$(curl -fsS $CURL_INSECURE -o /dev/null -w "%{http_code}" --max-time 15 "${BASE_URL}/some/spa/route" 2>/dev/null || true)
if [ "$SPA_CODE" = "200" ]; then ok "SPA fallback"; else no "SPA fallback"; fi

# 6. /healthz
if curl -fsS $CURL_INSECURE --max-time 15 "${BASE_URL}/healthz" | grep -q '"status":"ok"'; then ok "healthz"; else no "healthz"; fi

# 7. /readyz
if curl -fsS $CURL_INSECURE --max-time 15 "${BASE_URL}/readyz" | grep -q '"status":"ready"'; then ok "readyz"; else no "readyz"; fi

# Obtain a token if needed.
if [ -z "${TOKEN}" ]; then
    TOKEN=$(curl -fsS $CURL_INSECURE --max-time 15 -X POST "${BASE_URL}/api/eval/token" \
        -H "Content-Type: application/json" \
        -d '{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}' 2>/dev/null \
        | python3 -c 'import sys,json; print(json.load(sys.stdin).get("token",""))' 2>/dev/null || true)
fi

# 8. Authenticated API request
if [ -n "$TOKEN" ] && curl -fsS $CURL_INSECURE --max-time 15 -H "Authorization: Bearer ${TOKEN}" "${BASE_URL}/api/auth/me" | grep -q 'user_id'; then ok "authenticated API"; else no "authenticated API"; fi

mcp_call() {
    local method="$1"; local params="$2"
    curl -fsS $CURL_INSECURE --max-time 15 -X POST "${BASE_URL}/mcp" \
        -H "Content-Type: application/json" \
        -H "Authorization: Bearer ${TOKEN}" \
        -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"${method}\",\"params\":${params}}" 2>/dev/null \
        | grep '^data:' | sed 's/^data: //' | head -1
}

# 9. Authenticated MCP initialization
INIT=$(mcp_call "initialize" '{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"smoke","version":"1.0"}}')
if echo "$INIT" | grep -q '"result"'; then ok "MCP initialize"; else no "MCP initialize"; fi

# 10. tools/list returns exactly eight tools
TOOLS_JSON=$(mcp_call "tools/list" '{}')
TOOL_COUNT=$(echo "$TOOLS_JSON" | python3 -c 'import sys,json; d=json.load(sys.stdin); print(len(d["result"]["tools"]))' 2>/dev/null || echo 0)
if [ "$TOOL_COUNT" = "8" ]; then ok "MCP tools/list == 8"; else no "MCP tools/list == 8"; fi

# 11. Authenticated MCP workflow: search restaurants and retrieve a menu.
SEARCH_JSON=$(mcp_call "tools/call" '{"name":"search_restaurants","arguments":{"limit":3,"include_closed":true}}')
RID=$(echo "$SEARCH_JSON" | python3 -c 'import sys,json; d=json.load(sys.stdin); t=json.loads(d["result"]["content"][0]["text"]); print(t["results"][0]["restaurant_id"] if t.get("results") else "")' 2>/dev/null || echo "")
if [ -n "$RID" ]; then ok "MCP search restaurants"; else no "MCP search restaurants"; fi
if [ -n "$RID" ]; then
    MENU_JSON=$(mcp_call "tools/call" "{\"name\":\"get_menu\",\"arguments\":{\"restaurant_id\":\"${RID}\"}}")
    if echo "$MENU_JSON" | grep -q 'dishes'; then ok "MCP get_menu"; else no "MCP get_menu"; fi
else
    no "MCP get_menu"
fi

# 12. SSE / streaming behavior through Caddy (MCP responses are SSE-framed).
SSE_OUT=$(curl -fsS $CURL_INSECURE --max-time 15 -X POST "${BASE_URL}/mcp" \
    -H "Content-Type: application/json" \
    -H "Authorization: Bearer ${TOKEN}" \
    -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"smoke","version":"1.0"}}}' 2>/dev/null || true)
if echo "$SSE_OUT" | grep -qE 'Content-Type: text/event-stream|^event:|^data:'; then ok "SSE streaming"; else no "SSE streaming"; fi

echo
echo "Smoke test: ${PASS} passed, ${FAIL} failed"
[ "$FAIL" -eq 0 ]