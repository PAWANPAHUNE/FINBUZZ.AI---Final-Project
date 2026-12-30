#!/bin/bash
# Usage: check.sh <venv-python> <workdir>. Runs every phase offline in a macOS sandbox.
set -u
# The probe below must fail (no network). Any other output aborts: isolation is not proven.
PY="$1"; W="$2"; HERE="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$W"; W="$(cd "$W" && pwd -P)"
cat > "$W/profile.sb" <<SB
(version 1)
(allow default)
(deny network*)
(deny file-write*)
(allow file-write* (subpath "$W") (subpath "/dev"))
(deny file-read* (subpath "$HOME/.ssh") (subpath "$HOME/.claude") (subpath "$HOME/.codex") (subpath "$HOME/.config") (subpath "$HOME/Library/Keychains") (subpath "$HOME/Documents") (subpath "$HOME/Desktop"))
SB
run() { (cd "$HERE" && env -i PATH=/usr/bin:/bin HOME="$W" TMPDIR="$W" PYTHONDONTWRITEBYTECODE=1 \
  sandbox-exec -f "$W/profile.sb" "$PY" "$@" 2>&1); }
CONTROL="$(run -c "print('control-ok')" | tail -1)"
[ "$CONTROL" = "control-ok" ] || { echo "interpreter control failed under the sandbox: $CONTROL"; exit 4; }
PROBE="$(run -c "import socket;s=socket.socket();s.settimeout(3);s.connect(('1.1.1.1',443))" | tail -1)"
echo "network probe: $PROBE"
# Only the sandbox's own denial counts: a timeout or an unreachable network does not prove enforcement.
case "$PROBE" in "PermissionError: [Errno 1] Operation not permitted") ;; *) echo "isolation not proven"; exit 4;; esac
run check_e3.py "$W"; exit $?
