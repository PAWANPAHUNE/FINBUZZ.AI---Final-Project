#!/bin/bash
# E1 under an enforced macOS sandbox (addendum R07). The unmodified upstream screener may reach only loopback,
# may write only to its own data folder, and cannot read common credential folders. The probe must fail first.
# Logs and gateway records are written by this script outside the data folder, so the screener cannot alter them.
# The sandbox is a strong guard on a developer Mac, not a container or VM.
# Usage: run_isolated.sh <upstream checkout> <python with requests> <output dir>
set -euo pipefail
U="$(cd "$1" && pwd -P)"; PY="$2"; mkdir -p "$3"; OUT="$(cd "$3" && pwd -P)"; X="$(cd "$(dirname "$0")" && pwd -P)"
PROFILE="$(mktemp)"; G=""
cleanup() { rm -f "$PROFILE"; if [ -n "$G" ]; then kill "$G" 2>/dev/null || true; wait "$G" 2>/dev/null || true; fi; }
trap cleanup EXIT
run() { env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 "$@"; }
profile_for() {  # $1 = the one folder the screener may write
  cat > "$PROFILE" <<SB
(version 1)
(allow default)
(deny network*)
(allow network* (remote ip "localhost:*"))
(deny file-write*)
(allow file-write* (subpath "$1") (subpath "/dev"))
(deny file-read* (subpath "$HOME/.ssh") (subpath "$HOME/.claude") (subpath "$HOME/.codex") (subpath "$HOME/.config") (subpath "$HOME/Library/Keychains") (subpath "$HOME/Documents") (subpath "$HOME/Desktop"))
SB
}
mkdir -p "$OUT/probe"; profile_for "$OUT/probe"
PROBE="$(run HOME="$OUT/probe" sandbox-exec -f "$PROFILE" "$PY" -c "import socket;s=socket.socket();s.settimeout(3);s.connect(('1.1.1.1',443))" 2>&1 | tail -1 || true)"
[ "$PROBE" = "PermissionError: [Errno 1] Operation not permitted" ] || { echo "isolation not proven: $PROBE"; exit 4; }
echo "network probe failed as required"
SYMS=(); for i in $(seq -w 1 12); do SYMS+=("FINX$i.NS"); done
expected() { [ "$1" = alias ] && echo 11 || echo 0; }
for name in no_alias alias; do
  flag=""; [ "$name" = alias ] && flag=--alias-benchmark
  "$PY" -I "$X/gateway.py" --port 8791 $flag --symbols "${SYMS[@]}" & G=$!; sleep 1
  DATA="$OUT/$name/data"; rm -rf "$DATA"; mkdir -p "$DATA"; profile_for "$DATA"
  set +e
  run HOME="$DATA" PYTHONPATH="$X/shim" FINBUZZ_GATEWAY=http://127.0.0.1:8791 FMP_API_KEY=synthetic \
    sandbox-exec -f "$PROFILE" "$PY" "$U/skills/vcp-screener/scripts/screen_vcp.py" --universe "${SYMS[@]}" \
    --output-dir "$DATA" 2>&1 < /dev/null | cat > "$OUT/$name.log"; code=${PIPESTATUS[0]}
  set -e
  curl -s http://127.0.0.1:8791/_log > "$OUT/$name.requests.json"
  kill "$G"; wait "$G" 2>/dev/null || true; G=""
  [ "$code" -eq 0 ] || { echo "FAIL $name: screener exit $code"; exit 1; }
  got="$("$PY" -I -c "import glob,json,sys;f=glob.glob(sys.argv[1]+'/vcp_screener_*.json');assert len(f)==1,f;print(len(json.load(open(f[0]))['results']))" "$DATA")" || { echo "FAIL $name: expected exactly one fresh report"; exit 1; }
  [ "$got" = "$(expected "$name")" ] || { echo "FAIL $name: $got results, expected $(expected "$name")"; exit 1; }
  echo "== $name exit $code, $got results, $("$PY" -I -c "import json,sys;print(len(json.load(open(sys.argv[1]))))" "$OUT/$name.requests.json") requests seen by the gateway"
done
