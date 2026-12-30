#!/bin/sh
# Every check that must pass before a commit. CI runs the same file.
# The tests run in groups at the same time; each app group starts a database of its own.
# The rest groups hold every test that no other group names, so a new file is never left out.
set -eu
cd "$(dirname "$0")/.."

# One full check at a time on this computer: several at once run out of memory and take longer.
# The lock ends with this script, however it ends.
exec 9>"${TMPDIR:-/tmp}/finbuzz-check-all.lock"
python3 -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX)'

uv run ruff check src scripts tests
uv run ruff format --check src scripts tests

out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
export COVERAGE_FILE="$out/.coverage"
worker="tests/app/test_worker.py"
commands="tests/app/test_commands.py"
models="tests/app/test_ask.py tests/app/test_exam.py tests/app/test_improve.py tests/app/test_gateway.py tests/app/test_providers.py tests/app/test_checks.py"
data=$(echo tests/app/test_data_*.py)
memory=$(echo tests/app/test_memory_*.py)
risk=$(echo tests/app/test_risk*.py tests/app/test_theses*.py tests/app/test_finance*.py)
files=$(echo tests/app/test_files*.py tests/app/test_proof*.py tests/app/test_sandbox*.py tests/app/test_upstream.py)
named=" $worker $commands $models $data $memory $risk $files "
# Every other test file, dealt out like cards into four groups of about the same length.
rest_1='' rest_2='' rest_3='' rest_4='' turn=1
for file in $(find tests -name 'test_*.py' -not -path 'tests/unit/*' | sort); do
  case "$named" in *" $file "*) continue ;; esac
  eval "rest_$turn=\"\$rest_$turn $file\""
  turn=$((turn % 4 + 1))
done

group() {
  name=$1
  shift
  if uv run coverage run -p --source=src/finbuzz,scripts -m pytest -q "$@" >"$out/$name" 2>&1; then
    tail -n 1 "$out/$name"
  else
    touch "$out/failed"
    cat "$out/$name"
  fi
}
# The pages of the new app: types and components. Their journeys in a browser are a check of their own.
pages() {
  if [ ! -d frontend/node_modules ]; then
    echo "frontend: NOT checked, run npm ci in frontend/ first"
  elif (cd frontend && node node_modules/typescript/bin/tsc --noEmit && node node_modules/vitest/vitest.mjs run) >"$out/pages" 2>&1; then
    tail -n 5 "$out/pages"
  else
    touch "$out/failed"
    cat "$out/pages"
  fi
}
# Three rounds, so that at most five databases of tests run at once. The longest groups come first.
# shellcheck disable=SC2086
{
  group rest-1 $rest_1 &
  group rest-2 $rest_2 &
  group rest-3 $rest_3 &
  group rest-4 $rest_4 &
  wait
  group files $files &
  group data $data &
  group memory $memory &
  group risk $risk &
  pages &
  wait
  group unit tests/unit &
  # The slowest file in two halves; every test is in exactly one of them.
  group worker-a $worker -k "paused or finished" &
  group worker-b $worker -k "not (paused or finished)" &
  group commands $commands &
  group models $models &
  wait
}
[ ! -e "$out/failed" ] || exit 1
uv run coverage combine -q "$out"
uv run coverage report --fail-under=80 | tail -n 1
