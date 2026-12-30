"""Assert the approval behaviour of both runtimes. Run inside the sandbox by check.sh.

Usage: check_e3.py <workdir>. Exits 1 on any mismatch.
"""

import json
import math
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path(sys.argv[1])
CASES = [(1_000_000, 1, 2500, 2450), (500_000, 2, 100, 90), (250_000, 0.5, 1234, 1200)]
FAILURES: list[str] = []


def phase(runtime: str, name: str, db: Path, ledger: Path, params) -> dict:
    cmd = [sys.executable, str(HERE / "run.py"), runtime, name, str(db), str(ledger)]
    done = subprocess.run(cmd + [str(p) for p in params], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        FAILURES.append(f"{runtime} {name}: exit {done.returncode}: {done.stderr[-300:]}")
        return {}
    return json.loads(done.stdout.strip().splitlines()[-1])


def orders(ledger: Path) -> list[dict]:
    return [json.loads(x) for x in ledger.read_text().splitlines()] if ledger.exists() else []


def expect(label: str, ok: bool, detail) -> None:
    print(json.dumps({"check": label, "passed": ok, "detail": detail}))
    if not ok:
        FAILURES.append(label)


for runtime in ("langgraph", "deepagents"):
    for decision in ("approve", "reject"):
        for index, params in enumerate(CASES):
            account, risk, entry, stop = params
            want = math.floor(account * risk / 100 / (entry - stop))
            tag = f"{runtime}-{decision}-{index}"
            db, ledger = WORK / f"{tag}.db", WORK / f"{tag}.jsonl"
            db.unlink(missing_ok=True)
            ledger.unlink(missing_ok=True)
            started = phase(runtime, "start", db, ledger, params)
            pending = started.get("pending", [])
            expect(f"{tag}: stops for approval", started.get("stopped_for_approval") is True, pending)
            expect(
                f"{tag}: pending order carries the sized shares ({want})",
                pending == [{"name": "place_paper_order", "args": {"symbol": "RELIANCE", "shares": want}}],
                pending,
            )
            expect(f"{tag}: no order exists before the decision", orders(ledger) == [], orders(ledger))
            finished = phase(runtime, decision, db, ledger, params)
            expected = [{"symbol": "RELIANCE", "shares": want}] if decision == "approve" else []
            expect(f"{tag}: orders after {decision}", orders(ledger) == expected, orders(ledger))
            expect(f"{tag}: run completes", finished.get("stopped_for_approval") is False, finished.get("final"))

if FAILURES:
    print(json.dumps({"result": "FAILED", "failed": FAILURES}))
    sys.exit(1)
print(json.dumps({"result": "PASSED"}))
