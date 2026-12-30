"""Checks a report in Finbuzz: the proof is made once more from the saved run and compared whole.

Only a file that a report run of Finbuzz wrote counts as made by Finbuzz. Its content was sealed
with the key of this computer, and the run keeps what it covered and when. An upload is a copy at
best, and is always called one.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

import psycopg
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.files import store
from finbuzz.services.kit import Answer, CannotDo, Context, Given, Table, capability
from finbuzz.services.portfolio import store as portfolios
from finbuzz.services.reports.make import SERVICE, assemble, find, get
from finbuzz.services.reports.verify import check, fingerprint
from finbuzz.services.saving import local_day

MADE, SAME = "Finbuzz made this file", "The saved run is the same"
WRITTEN_BY_CODE = frozenset(["figures", "origins", "checks", "void_when", "assumptions", "models"])
"""Parts that other code may write in another way without a change of the saved run."""
_LATER = {"waiting": ("waiting", "approved", "refused", "used"), "approved": ("approved", "used")}


class VerifyInput(Given):
    proof: UUID = Field(
        description="The proof file of the report", json_schema_extra={"widget": "file"}
    )


@dataclass(frozen=True)
class Origin:
    """Which report run wrote this proof. `plan` is what that run had fixed at its start."""

    file: store.File
    plan: dict
    copy: bool


@capability(
    id="report.verify", service=SERVICE, title="Check a report",
    does="Compares a report and its proof file with the saved run, and says whether it still holds",
    items=("X-ER", "X-AF-7"), private=True,
    example={"proof": "00000000-0000-0000-0000-000000000000"},
)  # fmt: skip
def verify(ctx: Context, given: VerifyInput) -> Answer:
    try:
        held = store.read(ctx.db, ctx.tenant_id, given.proof)
        record = json.loads(held.content)
    except store.NoFile as gone:
        raise CannotDo(str(gone), "no_file") from None
    except ValueError:
        raise CannotDo("this file is no proof file", "no_proof") from None
    ctx.source(store.source(held.about))
    named = record.get("id") if isinstance(record, dict) else None
    named = named if isinstance(named, str) else ""
    with ctx.space() as conn:
        origin = _origin(conn, held.about, named)
        known = origin or bool(named and _report(conn, named))
    files, lost = _beside(ctx, origin, record)
    wrong = check(record, files)
    rows = [
        _made(origin, held.about, known=bool(known)),
        ["The files fit each other", _state(wrong), _some(wrong)],
    ]
    if not wrong and origin:
        with ctx.space() as conn:
            rows += [_same_run(ctx, conn, origin, record), *_holds(ctx, conn, record)]
    rows += [["Every file is here", "not verified" if lost else "ok", ", ".join(lost)]]
    broken = sum(r[1] == "broken" for r in rows)
    old = sum(r[1] == "out of date" for r in rows)
    unsure = any(r[1] == "not verified" for r in rows)
    fits = bool(origin) and not broken and rows[2][1] == "ok"
    return Answer(
        headline=_headline(origin, broken=bool(broken), fits=fits, old=bool(old)),
        tables=[Table(title="Checks", columns=["Check", "State", "Detail"], rows=rows)],
        notes=["This shows that the report says what was saved. It does not show that the data of "
               "the sources was right."],
        data={"fits": fits, "out_of_date": bool(old), "copy": bool(origin and origin.copy)},
        status="partial" if unsure else "ok", reason_code="not_verified" if unsure else "",
    )  # fmt: skip


def _headline(origin: Origin | None, *, broken: bool, fits: bool, old: bool) -> str:
    if broken:
        return "The report was changed or does not fit the saved run."
    if origin is None:
        return "Nothing shows that this uploaded file is real: Finbuzz has no such report."
    if not fits:
        return "The report could not be compared with its saved run."
    what = ("This uploaded copy is the same as the proof that Finbuzz made, and that report"
            if origin.copy else "The report")  # fmt: skip
    return f"{what} fits the saved run{', but it is out of date' if old else ''}."


def _state(wrong: list[str]) -> str:
    return "broken" if wrong else "ok"


def _some(wrong: list[str]) -> str:
    return "; ".join(wrong[:5]) + (f" and {len(wrong) - 5} more" if len(wrong) > 5 else "")


def _origin(conn: psycopg.Connection, about: store.File, named: str) -> Origin | None:
    # A copy has the same bytes. That file was sealed when a run wrote it.
    rows = conn.execute(
        "SELECT f.id, f.name, f.kind, f.size, f.sha256, f.privacy, f.run_id, f.created_at, "
        "f.password IS NOT NULL AS locked, s.response -> 'value' AS plan "
        "FROM files f JOIN run_steps s ON s.run_id = f.run_id AND s.name = 'what' "
        "WHERE (f.id = %s OR f.sha256 = %s) AND s.response -> 'value' ->> 'id' = %s "
        "ORDER BY f.id = %s DESC, f.created_at",
        (about.id, about.sha256, named, about.id),
    ).fetchall()
    if not rows:
        return None
    plan = rows[0].pop("plan")
    return Origin(store.File(**rows[0]), plan, copy=rows[0]["id"] != about.id)


def _report(conn: psycopg.Connection, named: str) -> dict | None:
    """Whether a report with this id was ever made here."""
    return conn.execute(
        "SELECT 1 FROM run_steps WHERE name = 'what' AND response -> 'value' ->> 'id' = %s LIMIT 1",
        (named,),
    ).fetchone()


def _made(origin: Origin | None, about: store.File, *, known: bool) -> list:
    if origin and not origin.copy:
        return [MADE, "ok", ""]
    if origin:
        return [MADE, "ok", "You uploaded a copy. It is the same, byte for byte, as the file that "
                            f"Finbuzz made: {origin.file.name}"]  # fmt: skip
    if about.run_id or known:
        return [MADE, "broken", "Finbuzz made a report with this id, and its proof is another one"]
    return [MADE, "not verified",
            "It was uploaded, and no proof file of Finbuzz has this content"]  # fmt: skip


def _beside(ctx: Context, origin: Origin | None, record: object) -> tuple[dict, list[str]]:
    """The other files of the same report, as far as they are still in the store."""
    files, lost = {}, []
    listed = record.get("files") if isinstance(record, dict) else None
    listed = listed if isinstance(listed, list) else []
    for name in [str(f["name"]) for f in listed if isinstance(f, dict) and "name" in f]:
        one = find(ctx, origin.file.run_id, name) if origin else None
        if one is None:
            lost.append(name)
        else:
            files[name] = store.read(ctx.db, ctx.tenant_id, one["id"]).content
    return files, lost


def _same_run(ctx: Context, conn: psycopg.Connection, origin: Origin, record: dict) -> list:
    """Every part of the proof against one that is made now from the saved run."""
    try:
        got = get(ctx, origin.plan)
    except (CannotDo, ValueError) as gone:
        return [SAME, "not verified", str(gone)]
    now = assemble(conn, got, origin.plan, _written(conn, origin, record))
    differs = [k for k in now if k != "hash" and fingerprint(now[k]) != fingerprint(record[k])]
    if "approvals" in differs and approvals_fit(record["approvals"], now["approvals"]):
        differs.remove("approvals")
    if "code" not in differs:
        return [SAME, _state(differs), f"not the same: {', '.join(differs)}" if differs else ""]
    known = [k for k in differs if k not in WRITTEN_BY_CODE | {"code"}]
    if known:
        return [SAME, "broken", f"not the same: {', '.join(known)}"]
    said = "Finbuzz's code was changed since"
    unsure = [k for k in differs if k != "code"]
    if not unsure:
        return [SAME, "ok", f"{said}, and it still gives the same proof"]
    return [SAME, "not verified", f"{said}, so these parts cannot be compared: "
                                  f"{', '.join(unsure)}"]  # fmt: skip


def _written(conn: psycopg.Connection, origin: Origin, record: dict) -> list[dict]:
    """The files of this report as the store has them. One that was deleted is told elsewhere."""
    rows = conn.execute(
        "SELECT name, size, sha256 FROM files WHERE run_id = %s AND name LIKE %s ORDER BY name",
        (origin.file.run_id, f"%-{origin.plan['id'][:8]}-%"),
    ).fetchall()
    there = {r["name"]: r for r in rows if not r["name"].endswith("-proof.json")}
    for name, row in there.items():
        stem, _, kind = name.rpartition(".")
        row |= {"kind": kind, "language": stem[-2:]}
    known = [there.pop(f["name"], f) for f in record["files"]]
    return [*known, *there.values()]


def approvals_fit(then: list[dict], now: list[dict]) -> bool:
    """The same questions. An answer may have come since, but none may be taken back."""

    def asked(row: dict) -> dict:
        return {k: v for k, v in row.items() if k not in ("status", "decided_at")}

    if [asked(a) for a in then] != [asked(b) for b in now]:
        return False
    return all(
        b["status"] in _LATER.get(a["status"], (a["status"],))
        and a["decided_at"] in (None, b["decided_at"])
        for a, b in zip(then, now, strict=True)
    )


def _holds(ctx: Context, conn: psycopg.Connection, record: dict) -> list[list]:
    rows = []
    for when in record["void_when"]:
        if when["code"] == "version":
            now = portfolios.newest(conn, when["name"])
            same = now and now["kind"] == "saved" and now["version"] == when["number"]
            rows.append(["The portfolio is the same", "ok" if same else "out of date",
                         f"{when['name']}, version {when['number']}"])  # fmt: skip
        if when["code"] == "prices":
            state = _newer(ctx, date.fromisoformat(when["day"]), record["market"])
            rows.append(["No newer closing prices", state, when["day"]])
    return rows


def _newer(ctx: Context, day: date, market: str) -> str:
    """Today does not count: its closing price may not be there yet."""
    if market not in ("IN", "US"):
        return "not verified"
    start, end = day + timedelta(1), local_day(market) - timedelta(1)
    if start > end:
        return "ok"
    try:
        return "out of date" if ctx.data.trading_days(start, end, market=market) else "ok"
    except DataGap:
        return "not verified"
