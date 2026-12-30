#!/bin/bash
# Usage: run_client_check.sh <venv-python> <workdir> <port> claude|codex
# Starts the protected server, lets one real client call the read-only tool with the reader
# token, then stops the server. Uses per-run settings only; no global client setting changes.
# GUARD: this starts a real Claude Code or Codex process, which makes a model call that uses the
# account's quota. It is off unless E5_ALLOW_REAL_CLIENT=uses-account-quota is set on purpose.
# Only the reader token reaches the client. The "server saw" count includes protocol requests, so it
# does not prove the tool ran; see ADR-005 "Not covered".
set -u
[ "${E5_ALLOW_REAL_CLIENT:-}" = "uses-account-quota" ] || { echo "refused: set E5_ALLOW_REAL_CLIENT=uses-account-quota to run a real client"; exit 3; }
PY="$1"; W="$2"; PORT="$3"; CLIENT="$4"; HERE="$(cd "$(dirname "$0")" && pwd)"
case "$CLIENT" in claude|codex) ;; *) echo "client must be claude or codex"; exit 2;; esac
mkdir -p "$W/client-cwd"; W="$(cd "$W" && pwd -P)"
export E5_TOKEN_READER="r-$(openssl rand -hex 12)" E5_TOKEN_WRITER="w-$(openssl rand -hex 12)" \
       E5_TOKEN_OTHER_AUDIENCE="o-$(openssl rand -hex 12)" E5_LEDGER="$W/client-orders.jsonl"
(cd "$HERE" && exec "$PY" server.py "$PORT" > "$W/client-server.log" 2>&1) & SERVER=$!
trap 'kill $SERVER 2>/dev/null' EXIT
for _ in $(seq 1 40); do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; sleep 0.25; done
PROMPT="Use the position_size tool from the finbuzz server with account 1000000, risk_pct 1, entry 2500, stop 2450. Reply with only the number of shares."
cd "$W/client-cwd" || exit 1
if [ "$CLIENT" = claude ]; then
  cat > "$W/claude-mcp.json" <<JSON
{"mcpServers": {"finbuzz": {"type": "http", "url": "http://127.0.0.1:$PORT/mcp",
  "headers": {"Authorization": "Bearer \${E5_TOKEN_READER}"}}}}
JSON
  timeout 180 env -u E5_TOKEN_WRITER -u E5_TOKEN_OTHER_AUDIENCE claude -p --model haiku --mcp-config "$W/claude-mcp.json" --strict-mcp-config \
    --allowedTools "mcp__finbuzz__position_size" --max-turns 4 --no-session-persistence "$PROMPT" < /dev/null 2>&1 | tail -5
else
  timeout 180 env -u E5_TOKEN_WRITER -u E5_TOKEN_OTHER_AUDIENCE codex exec --ignore-user-config --ephemeral --skip-git-repo-check -s read-only \
    -c "mcp_servers.finbuzz.url=\"http://127.0.0.1:$PORT/mcp\"" \
    -c 'mcp_servers.finbuzz.bearer_token_env_var="E5_TOKEN_READER"' \
    -c 'mcp_servers.finbuzz.tools.position_size.approval_mode="approve"' "$PROMPT" < /dev/null 2>&1 | tail -12
fi
echo "--- server saw: $(grep -cE 'POST /mcp.* 200' "$W/client-server.log") accepted and $(grep -cE 'POST /mcp.* 401' "$W/client-server.log") rejected requests"
