"""Everything that speaks for a strategy and against it, on one page, with nothing left out.

Each backtest that was checked keeps its own word, so a bad one is not covered by a better one with
kinder days. The word is worked out again each time: what was found stays, but every try since then
makes luck likelier. The page saves no result and counts nothing.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from typing import Self
from uuid import UUID

import psycopg
from pydantic import Field, model_validator

from finbuzz.core.identity import User
from finbuzz.data.order import INDIA
from finbuzz.files import kinds
from finbuzz.files import store as files
from finbuzz.quant import spec, store
from finbuzz.quant.robust import luck, unseen
from finbuzz.quant.robust.verdict import MEANS
from finbuzz.services import rights
from finbuzz.services.backtest import again, robust, shown
from finbuzz.services.backtest import robust_shown as page
from finbuzz.services.backtest.robust import Judged
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.strategy import shown as rules_shown
from finbuzz.services.strategy.move import with_digest
from finbuzz.services.words import many, show

MOST_ROWS = 300
WHAT = {
    "test": "backtest", "walk": "other numbers, in the walk", "tune": "other numbers",
    "contest": "contest", "holdout": "look at the unseen days", "forward": "practice",
    "study": "study",
}  # fmt: skip
THE_WALK = "days not learned from"
NOT_CHECKED = "Not checked yet"
CHECK_IT = "Open its backtest and press: Is it more than luck?"


class EvidenceInput(Given):
    name: str = Field("", max_length=120, description="The name of a strategy you saved")
    run: UUID | None = Field(
        None, description="Or the id of the run of a backtest. Its page fills it in"
    )

    @model_validator(mode="after")
    def _one(self) -> Self:
        if bool(self.name) == (self.run is not None):
            raise ValueError("name a strategy, or one run of a backtest")
        return self


@capability(
    id="backtest.evidence", service=shown.SERVICE, title="Evidence for a strategy",
    does="Everything on one page: every version, every try with its figures, the look at the "
         "unseen days, what failed and why, and a file to repeat the test",
    items=("N-19", "X-AT-045", "X-DIV-15"), feature="backtest", private=True, explains=False,
    example={"name": "Above the 200-day average"},
)  # fmt: skip
def evidence(ctx: Context, given: EvidenceInput) -> Answer:
    again.shut(ctx)
    with ctx.space() as conn:
        held = _read(conn, given)
    newest, strategy = held["versions"][-1], spec.build(held["versions"][-1]["spec"])
    now = _of_newest(held)
    text = _file_text(newest, strategy, held)
    file = ctx.step("file", lambda: {"id": _keep(ctx, f"{strategy.id}-evidence.yaml", text)})["id"]
    return Answer(
        headline=_headline(held, now),
        facts=_facts(held, now),
        tables=[t for t in (
            *([page.checks(now.verdict)] if now else []), _versions(held), _tries(held),
            page.looked(held["looks"]), rules_shown.rules(strategy),
            Table(title="To repeat it", columns=["What", "Address"],
                  rows=[["The rules with their digest, and which days to test", f"/files/{file}"]]),
        ) if t.rows],
        charts=_chart(held),
        notes=list(_notes(held, now)), files=[file],
        data={"name": newest["name"], "version": newest["version"], "version_id": newest["id"],
              "mark": now.verdict.mark if now else None,
              "reasons": now.verdict.reasons if now else [],
              "chance": now.chance.chance if now else None, "tries": held["tries"].count,
              "of_family": held["tries"].of_family, "try_id": held["test"] and held["test"]["id"],
              "looked": held["was_looked_at"], "file": file},
        output_class="calculation", market=strategy.market,
    )  # fmt: skip


def _read(conn: psycopg.Connection, given: EvidenceInput) -> dict:
    name = given.name
    if given.run:
        row = conn.execute(
            "SELECT * FROM quant_tries WHERE id = %s", (again.of_run(conn, given.run),)
        ).fetchone()
        if row is None:
            raise CannotDo(f"{again.NOTHING} in this run", "not_found", "missing")
        name = store.read_version(conn, row["version_id"])[0]["name"]
    versions = store.versions(conn, name)
    ids, sid = [v["id"] for v in versions], versions[0]["strategy_id"]
    families = sorted({v["spec"]["id"] for v in versions})
    tries = conn.execute(
        "SELECT * FROM quant_tries WHERE version_id = ANY(%s) OR family = ANY(%s) "
        "ORDER BY id DESC", (ids, families),
    ).fetchall()  # fmt: skip
    counted = luck.counted(conn, own=versions[-1]["spec"]["id"])
    tests = [t for t in tries if t["kind"] == "test" and t["version_id"] in ids]
    of_newest = [t for t in tests if t["version_id"] == ids[-1]]
    return {
        "versions": versions, "tries": counted, "rows": tries, "tests": tests,
        "test": next(iter(of_newest), None), "looks": robust.looks_of(conn, sid),
        "was_looked_at": unseen.was_looked_at(conn, sid),
        "judged": {v["id"]: robust.judged(conn, sid, v["id"], spec.build(v["spec"]), counted)
                   for v in versions},
        "held_back": unseen.held_back(conn, sid) if tests else None,
    }  # fmt: skip


def _of_newest(held: dict) -> Judged | None:
    """The check of the newest backtest of the newest version, or of the newest one checked."""
    checked: list[Judged] = held["judged"][held["versions"][-1]["id"]]
    newest = held["test"] and held["test"]["id"]
    return next((j for j in checked if j.try_id == newest), next(iter(checked), None))


def _headline(held: dict, now: Judged | None) -> str:
    newest = held["versions"][-1]
    title = f"{newest['name']}, version {newest['version']}"
    if now is None:
        why = CHECK_IT if held["test"] else "It was not tested yet"
        return f"{title}: {NOT_CHECKED}. {why}"
    said = f"{title}: {now.verdict.word}, {MEANS[now.verdict.mark]}"
    if now.chance.chance is None:
        return f"{said}. The chance of luck cannot be worked out"
    return f"{said}. The chance of luck is {page.small(now.chance.chance)} by now"


def _facts(held: dict, now: Judged | None) -> list[Fact]:
    begin, end = held["held_back"] or (None, None)
    of = now and now.chance
    return [
        Fact(label="In one word", value=now.verdict.word if now else NOT_CHECKED,
             how="by fixed rules, not by a model"),
        page.likely("Chance of luck", of and of.chance, page.CHANCE),
        Fact(label="Checked on", value=now and now.at),
        Fact(label="Tries of this strategy", value=held["tries"].of_family,
             how="every backtest and every variation of it, also under other names"),
        Fact(label="Tries in all", value=held["tries"].count, how="of all your strategies"),
        Fact(label="Versions", value=len(held["versions"])),
        Fact(label="Held back from", value=begin, how="no backtest uses these days"),
        Fact(label="Held back to", value=end),
        Fact(label="Unseen days",
             value="looked at" if held["was_looked_at"] else
             "not looked at" if begin else "none yet"),
    ]  # fmt: skip


def _versions(held: dict) -> Table:
    tests = Counter(t["version_id"] for t in held["tests"])
    rows = []
    for v in reversed(held["versions"]):
        about = [v["version"], v["at"].astimezone(INDIA).date(),
                 rules_shown.MADE_BY[v["made_by"]], tests[v["id"]]]  # fmt: skip
        checked = [[j.verdict.word, " ".join(j.verdict.reasons), j.try_id, j.start, j.end]
                   for j in held["judged"][v["id"]]]  # fmt: skip
        rows += [[*about, *one, v["note"]]
                 for one in checked or [[NOT_CHECKED, "", None, None, None]]]  # fmt: skip
    return Table(
        title="Versions, and why each one failed",
        columns=["Version", "Saved", "Made by", "Backtests", "In one word", "Why not better",
                 "Checked backtest", "From", "To", "Your note"],
        rows=rows,
    )  # fmt: skip


def _tries(held: dict) -> Table:
    number = {v["id"]: v["version"] for v in held["versions"]}
    rows, title = held["rows"], "Every try"
    if len(rows) > MOST_ROWS:
        title = f"Every try, the newest {MOST_ROWS} of {len(rows)}"
    return Table(
        title=title,
        columns=["Number", "On", "What", "Version", "Numbers", "Change",
                 "Sharpe ratio", "Trades", "From", "To", "Money at first"],
        units=["", "", "", "", "", "%", "", "", "", "", ""],
        rows=[[t["id"], t["at"].astimezone(INDIA).date(), _what(t),
               number.get(t["version_id"], "under another name"), _numbers(t["params"]),
               page.percent(t["summary"].get("change")), page.two(t["summary"].get("sharpe")),
               t["summary"].get("trades"), t["start_day"], t["end_day"],
               _money(t["params"].get("cash"))] for t in rows[:MOST_ROWS]],
    )  # fmt: skip


def _what(row: dict) -> str:
    return THE_WALK if robust.CHECK in row["summary"] else WHAT[row["kind"]]


def _numbers(params: dict) -> str:
    held = {**(params.get("params") or {}), **(params.get("exit") or {})}
    return ", ".join(f"{n} {float(v):g}" for n, v in held.items() if v is not None)


def _money(cash: object) -> float | None:
    return None if cash is None else float(str(cash))


def _chart(held: dict) -> list[Chart]:
    known = [t for t in reversed(held["rows"]) if t["summary"].get("sharpe") is not None]
    if len(known) < 2:
        return []
    ratios = [round(t["summary"]["sharpe"], 2) for t in known]
    return [Chart(title="Sharpe ratio of each try, oldest first", kind="scatter",
                  x=[t["id"] for t in known], series={"Sharpe ratio": ratios})]  # fmt: skip


def _notes(held: dict, now: Judged | None):
    yield page.PROMISE
    if now and held["test"] and now.try_id != held["test"]["id"]:
        yield ("The newest backtest of this version was not checked. The word speaks of the one "
               f"with the number {now.try_id}.")  # fmt: skip
    words = {j.verdict.word for j in held["judged"][held["versions"][-1]["id"]]}
    if len(words) > 1:
        yield ("More than one backtest of this version was checked, and they got different words. "
               "Each has its own line in the table of the versions.")  # fmt: skip
    if any(t["version_id"] not in {v["id"] for v in held["versions"]} for t in held["rows"]):
        yield ("Tries under another name are listed as well, because their file has the same id: "
               "they are tries of the same idea.")  # fmt: skip
    empty = sum("change" not in t["summary"] for t in held["rows"] if t["kind"] != "study")
    if empty:
        yield (f"{many(empty, 'line')} without figures: the terms of a source do not allow keeping "
               "them. They count all the same.")  # fmt: skip
    if now and now.seen and now.seen.as_promised is not None:
        change, least = (show(page.percent(v), "%")
                         for v in (now.seen.change, now.seen.promised[0]))  # fmt: skip
        yield (f"On the unseen days it changed by {change}. The tested days had made at least "
               f"{least} likely.")  # fmt: skip
    yield ("The chance of luck was worked out again today, after everything you have tried since "
           "the check. More tries never make it smaller.")  # fmt: skip


# The file


def _file_text(newest: dict, strategy: spec.Strategy, held: dict) -> str:
    """The rules as `strategy.import` takes them, with what to type into the backtest. The import
    skips lines that begin with #."""
    text = with_digest(newest["name"], newest["version"], strategy)
    first, test = held["tests"][-1] if held["tests"] else None, held["test"]
    if not first or not test:
        return text
    _, end = held["held_back"]
    steps = [("Backtest it with", first["start_day"], end, first)]
    if _typed(test) != _typed(first):
        steps.append(("Then backtest it again with", test["start_day"], test["end_day"], test))
    more = [
        "# To repeat the test, import this file.",
        *(f"# {says}: first day {a}, last day {b}, money {_plain_money(t)}"
          for says, a, b, t in steps),
        "# The last fifth of the first period is held back, so the same days are tested.",
    ]  # fmt: skip
    lines = text.splitlines(keepends=True)
    at = next(n for n, line in enumerate(lines) if not line.startswith("#"))
    return "".join([*lines[:at], *(f"{line}\n" for line in more), *lines[at:]])


def _typed(row: dict) -> tuple:
    return row["start_day"], row["end_day"], _plain_money(row)


def _plain_money(row: dict) -> str:
    return f"{float(str(row['params']['cash'])):.2f}".rstrip("0").rstrip(".")


def _keep(ctx: Context, name: str, text: str) -> str:
    """The same page again finds the same file, so that looking does not fill the store."""
    name, content = files.clean_name(name), text.encode()
    with ctx.space() as conn:
        old = conn.execute(
            "SELECT id FROM files WHERE name = %s AND sha256 = %s ORDER BY created_at LIMIT 1",
            (name, hashlib.sha256(content).hexdigest()),
        ).fetchone()
    if old:
        return str(old["id"])
    owner = User(ctx.user_id, ctx.tenant_id, "", ctx.user_class)
    try:
        made_from = rights.saved(ctx.sources.values())
        kept = files.save(ctx.db, owner, name, content, run_id=ctx.run.id, made_from=made_from)
        return str(kept.id)
    except kinds.Refused as full:
        raise CannotDo(str(full), "no_room") from None
