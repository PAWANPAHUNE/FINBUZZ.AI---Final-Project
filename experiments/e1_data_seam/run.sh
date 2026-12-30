#!/bin/bash
# E1: run the unmodified upstream VCP screener against the synthetic India gateway.
# Usage: run.sh <upstream checkout> <python with requests> <output dir>
set -u
U="$1"; PY="$2"; OUT="$3"; X="$(cd "$(dirname "$0")" && pwd)"
SYMS=(); for i in $(seq -w 1 12); do SYMS+=("FINX$i.NS"); done
for name in no_alias alias; do
  flag=""; [ "$name" = alias ] && flag=--alias-benchmark
  "$PY" -I "$X/gateway.py" --port 8791 $flag --symbols "${SYMS[@]}" & G=$!; sleep 1
  mkdir -p "$OUT/$name"
  env -i PATH=/usr/bin:/bin HOME="$OUT" PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$X/shim" \
    FINBUZZ_GATEWAY=http://127.0.0.1:8791 FMP_API_KEY=synthetic \
    "$PY" "$U/skills/vcp-screener/scripts/screen_vcp.py" --universe "${SYMS[@]}" \
    --output-dir "$OUT/$name" > "$OUT/$name.log" 2>&1
  echo "== $name exit $?"
  curl -s http://127.0.0.1:8791/_log > "$OUT/$name.requests.json"
  kill $G; wait $G 2>/dev/null
done
