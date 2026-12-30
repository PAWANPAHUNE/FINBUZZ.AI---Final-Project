"""The evidence record: everything a person or a program needs to check a report later."""

from __future__ import annotations

import hashlib
import platform
from collections.abc import Iterator
from datetime import datetime
from functools import cache
from importlib import metadata
from pathlib import Path

import psycopg

import finbuzz
from finbuzz.services.kit import plain
from finbuzz.services.reports.content import Report, used
from finbuzz.services.reports.found import Found
from finbuzz.services.reports.hindi import English
from finbuzz.services.reports.verify import KIND, VERSION, fingerprint, seal

_CODE = (".py", ".yaml", ".sql", ".html")
_PACKAGES = ("numpy", "pandas", "scipy", "fpdf2", "matplotlib")
_NOT_FINE = ("broken", "not verified")


@cache
def code_version() -> dict:
    """A fingerprint of all of Finbuzz's own code and tables."""
    root = Path(finbuzz.__file__).parent
    whole = hashlib.sha256()
    files = sorted(p for p in root.rglob("*") if p.suffix in _CODE and p.is_file())
    for path in files:
        whole.update(f"{path.relative_to(root)}\0".encode())
        whole.update(hashlib.sha256(path.read_bytes()).digest())
    return {
        "sha256": whole.hexdigest(), "files": len(files), "python": platform.python_version(),
        "packages": {name: metadata.version(name) for name in _PACKAGES},
        "says": "The code when the report was made. The run does not keep the code it ran with.",
    }  # fmt: skip


def approvals(conn: psycopg.Connection, found: Found, until: datetime) -> list[dict]:
    """What a person was asked in this run before the report was made."""
    rows = conn.execute(
        "SELECT id, action, says, given_hash, status, asked_at, decided_at FROM approvals "
        "WHERE run_id = %s AND asked_at <= %s ORDER BY asked_at, id",
        (found.run["id"], until),
    ).fetchall()
    return [plain({**r, "id": str(r["id"])}) for r in rows]


def void_when(found: Found) -> list[dict]:
    """What makes the result out of date. `report.verify` tests the first two."""
    held = {
        (row["name"], row["version"])
        for step in found.steps
        if step["kind"] == "tool" and step["name"] == "holdings"
        for row in (step["response"].get("value") or {}).get("rows", [])
    }
    made = [{"code": "version", "name": n, "number": v} for n, v in sorted(held)]
    made.append({"code": "prices", "day": found.day})
    made += [{"code": code} for state, code in (("partial", "gap"), ("stale", "old"))
             if state in found.states]  # fmt: skip
    return made


def _models(found: Found) -> Iterator[dict]:
    names = ("name", "provider", "task_class", "prompt_name", "prompt_digest", "qualified",
             "input_tokens", "output_tokens", "basis")  # fmt: skip
    for step in found.steps:
        if step["kind"] == "model":
            yield {n: step[n] for n in names}


def _not_fine(found: Found) -> Iterator[dict]:
    """Rows of the result that say that a limit is broken or could not be checked."""
    for part in found.parts:
        for table in part.payload.get("tables") or []:
            for row in table["rows"]:
                if state := next((v for v in row if v in _NOT_FINE), None):
                    yield {"where": table["title"], "what": str(row[0]), "state": state}


def record(
    found: Found, made: Report, tongues: list[English], files: list[dict], asked: list[dict],
    made_at: datetime, report_id: str,
) -> dict:  # fmt: skip
    run, result = found.run, found.result
    given = run["input"]
    return seal(plain({
        "kind": KIND, "version": VERSION, "id": report_id, "owner": str(run["user_id"]),
        "market": result["market"], "as_of": result["as_of"], "made_at": made_at.isoformat(),
        "run": {
            "id": str(run["id"]), "kind": run["kind"], "ref": run["ref"], "title": run["title"],
            "capability": result["capability"], "started_at": run["created_at"].isoformat(),
            "steps_covered": list(found.scope), "result_hash": fingerprint(result),
        },
        "input": {"given": given.get("given", {}),
                  "workflow_hash": fingerprint(given["workflow"]) if "workflow" in given else ""},
        "sources": result["sources"], "code": code_version(), "models": list(_models(found)),
        "assumptions": [n for p in found.parts for n in p.payload.get("notes") or []],
        "figures": [
            {"ref": f.ref, "value": f.value, "unit": f.unit, "origin": f.origin,
             "path": list(f.path), "said": f.said,
             "shown": {t.code: t.figure(f) for t in tongues}}
            for f in made.figures
        ],
        "origins": [{"ref": o.ref, "labels": list(o.labels), "how": o.how,
                     "sources": list(o.sources)} for o in used(made)],
        "checks": {
            "status": result["status"], "reason_code": result["reason_code"],
            "provenance": result["provenance_kind"], "class": result["output_class"],
            "not_fine": list(_not_fine(found)),
            "left_out": result["payload"].get("left_out", []),
            "failures": [{"name": s["name"], "why": s["response"].get("problem", "")}
                         for s in found.steps if s["kind"] == "failure"],
        },
        "cost": {
            "charged_usd": float(sum(s["charged_usd"] for s in found.steps)),
            "list_price_usd": float(sum(s["list_price_usd"] for s in found.steps)),
        },
        "approvals": asked, "void_when": void_when(found),
        "steps": [{"key": s["key"], "kind": s["kind"], "name": s["name"],
                   "hash": step_hash(s)} for s in found.steps],
        "result": result, "files": files,
    }))  # fmt: skip


def step_hash(step: dict) -> str:
    return fingerprint(plain({"request": step["request"], "response": step["response"]}))
