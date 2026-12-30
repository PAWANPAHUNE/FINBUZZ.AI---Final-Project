#!/bin/bash
# Usage: run_http_check.sh <venv-python> <workdir> <port>. Starts the server, checks it, stops it.
set -u
CODE=0
PY="$1"; W="$2"; PORT="$3"; HERE="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$W"
export E5_TOKEN_READER="r-$(openssl rand -hex 12)" E5_TOKEN_WRITER="w-$(openssl rand -hex 12)" \
       E5_TOKEN_OTHER_AUDIENCE="o-$(openssl rand -hex 12)" E5_LEDGER="$W/e5-orders.jsonl" E5_AUDIT="$W/e5-audit.jsonl"
rm -f "$E5_LEDGER" "$E5_AUDIT"
(cd "$HERE" && exec "$PY" server.py "$PORT" > "$W/e5-server.log" 2>&1) & SERVER=$!
for _ in $(seq 1 40); do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; sleep 0.25; done
(cd "$HERE" && "$PY" check_http.py "$PORT") || CODE=1
echo "{\"orders_recorded\": $( [ -f "$E5_LEDGER" ] && wc -l < "$E5_LEDGER" | tr -d ' ' || echo 0 )}"
kill $SERVER 2>/dev/null; wait $SERVER 2>/dev/null
exit $CODE
