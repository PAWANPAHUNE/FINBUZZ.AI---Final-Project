"""Your saved strategies: every version stays, and what changed between two is shown."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated

import psycopg
from psycopg.types.json import Jsonb
from pydantic import AfterValidator, Field

from finbuzz.core.contracts import SourceRef
from finbuzz.data.order import INDIA
from finbuzz.quant import say, spec, store
from finbuzz.quant.spec import BadStrategy, Strategy
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.saving import TYPED, ask_first, save
from finbuzz.services.strategy import shown
from finbuzz.services.words import many, signs

ITEMS = ("X-AT-012",)
ABOUT = {**shown.ABOUT, "private": True}
OTHER = "This name belongs to a strategy with another id"
KEPT = "Its versions and the count of its tests stay, because a test that is forgotten makes the "\
       "next result look luckier than it is."  # fmt: skip


def _can_be_read(text: str) -> str:
    """Refused while the form is still open, with every fault and its place."""
    spec.read(text)
    return text


RulesText = Annotated[str, AfterValidator(_can_be_read)]


class Named(Given):
    name: str = Field(min_length=1, max_length=shown.MOST_NAME,
                      description="The name you saved it under")  # fmt: skip


class SaveInput(Given):
    name: str = Field(
        min_length=1, max_length=shown.MOST_NAME,
        description="A name for it. The same name again saves the next version",
    )  # fmt: skip
    strategy: RulesText = Field(
        max_length=spec.MOST_TEXT, json_schema_extra={"widget": "long"},
        description="The whole text of the strategy file. Check it first and read its sentences",
    )  # fmt: skip
    note: str = Field("", max_length=2000, description="Why, or what you changed")


@capability(
    id="strategy.save", title="Save a strategy",
    does="Saves the rules of a strategy under a name. The same name with other rules is its next "
         "version, and every older version stays",
    items=ITEMS, writes=True, keeps_rights=True,
    example={"name": "Dips in a rise", "note": "First try", "strategy": shown.EXAMPLE}, **ABOUT,
)  # fmt: skip
def save_strategy(ctx: Context, given: SaveInput) -> Answer:
    ctx.own("the rules you entered")
    return keep(ctx, given.name, shown.read(given.strategy), given.note, made_from=TYPED)


def keep(ctx: Context, name: str, strategy: Strategy, note: str,
         made_by: store.MadeBy | None = None,
         made_from: Sequence[SourceRef] | None = None) -> Answer:  # fmt: skip
    """Saves a version once. Without `made_by` it is looked up whether a model wrote the rules.
    `made_from`: see `Context.space`. An older version that was read does not count for a new one
    that the person typed."""
    name = shown.label(name, "the name")
    shown.label(strategy.title, "the title in the file")
    _ask_whether_the_same(ctx, name, strategy)

    def do(conn: psycopg.Connection, key: str) -> dict:
        held = _versions(conn, name)
        was_gone = bool(held) and _is_gone(conn, name)
        by = made_by or _made_by(conn, spec.digest(strategy))
        row = store.save_version(
            conn, name, strategy, by, parent_id=held[-1]["id"] if held else None, note=note
        )
        now = store.versions(conn, name)
        # A run that goes on after a stop finds its own version there already, with its own note.
        began = conn.execute("SELECT created_at AS at FROM runs WHERE id = %s",
                             (ctx.run.id,)).fetchone()["at"]  # fmt: skip
        is_new = row["id"] not in [v["id"] for v in held] or (
            row["at"] >= began and row["note"] == note
        )
        return {"name": row["name"], "version": row["version"], "version_id": row["id"],
                "strategy_id": row["strategy_id"], "digest": row["digest"], "is_new": is_new,
                "newest": now[-1]["version"], "was_gone": was_gone, "note_kept": row["note"],
                "changed": _changed(now, row["version"])}  # fmt: skip

    return _saved(strategy, note, save(ctx, "strategy", do, made_from))


def _saved(strategy: Strategy, note: str, row: dict) -> Answer:
    name, version, notes = row["name"], row["version"], []
    if row["is_new"]:
        said = f"{name} is saved as version {version}."
        if version > 1:
            said += f" {many(len(row['changed']), 'line')} changed from version {version - 1}."
    else:
        said = f"Nothing new was saved: these rules are already version {version} of {name}."
        if note and note != row["note_kept"]:
            notes.append("Your note was not saved: a version is never changed.")
    if row["newest"] != version:
        said += f" The newest is version {row['newest']}, and a test by name uses the newest."
        notes.append("To test this older version, put its text into the backtest.")
    if row["was_gone"]:
        notes.append(f"{name} had been dropped. It is back on your list with all its versions.")
    return Answer(
        headline=said,
        facts=[Fact(label="Version", value=version),
               Fact(label="Newest version", value=row["newest"])],
        tables=[*_what_changed(row["changed"], version), shown.rules(strategy),
                shown.after("backtest.run")],
        notes=[*notes, f"In the backtest, type the name: {name}"],
        data={"strategy": shown.as_text(strategy), "says": say.plainly(strategy),
              **{k: row[k] for k in ("name", "version", "version_id", "strategy_id", "digest",
                                     "is_new", "changed")}},
        market=strategy.market,
    )  # fmt: skip


def _ask_whether_the_same(ctx: Context, name: str, strategy: Strategy) -> None:
    """A slip in the name would mix two strategies: their versions, and the days held back."""

    def look(other: Context) -> tuple[dict[str, str], str]:
        with other.space() as conn:
            held = _versions(conn, name)
        ids = {v["spec"]["id"] for v in held}
        if not ids or strategy.id in ids:
            return {}, ""
        return {OTHER: f"{OTHER}: {held[-1]['name']} is {held[-1]['spec']['id']}, and these rules "
                       f"are {strategy.id}. They would become version {len(held) + 1} of it and "
                       "share the days that are held back for its last check"}, ""  # fmt: skip

    ask_first(ctx, "this strategy", look)


def _versions(conn: psycopg.Connection, name: str) -> list[dict]:
    """None of them when the name is new."""
    try:
        return store.versions(conn, name)
    except CannotDo:
        return []


def _is_gone(conn: psycopg.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT is_gone, made_from FROM strategies WHERE lower(name) = lower(%s)", (name,)
    ).fetchone()
    return bool(row and row["is_gone"])


def _made_by(conn: psycopg.Connection, digest: str) -> store.MadeBy:
    """ "designer" when exactly these rules came out of Strategy from words: in a run of its own, in
    a step of a workflow or in the Gym. As soon as a person changed one line, they are theirs."""
    data = {"answer": {"data": {"digest": digest}}}
    row = conn.execute(
        "SELECT 1 FROM runs WHERE ref = 'strategy.from_words' AND result @> %(run)s "
        "UNION ALL SELECT 1 FROM run_steps WHERE kind = 'tool' AND (response @> %(gym)s "
        "OR (request @> %(uses)s AND response @> %(step)s)) LIMIT 1",
        {"run": Jsonb({"payload": {"data": {"digest": digest}}}),
         "gym": Jsonb({"results": [{"uses": "strategy.from_words", **data}]}),
         "uses": Jsonb({"uses": "strategy.from_words"}), "step": Jsonb(data)},
    ).fetchone()  # fmt: skip
    return "designer" if row else "you"


# Looking


def _changed(rows: list[dict], version: int) -> list[list[str]]:
    """What differs from the version before it."""
    by_number = {r["version"]: r["spec"] for r in rows}
    if version - 1 not in by_number:
        return []
    return shown.changes(by_number[version - 1], by_number[version])


def _what_changed(rows: list[list[str]], version: int) -> list[Table]:
    if not rows:
        return []
    return [Table(
        title="What changed", columns=["Place", f"Version {version - 1}", f"Version {version}"],
        rows=[[signs(cell) for cell in row] for row in rows],
    )]  # fmt: skip


class ListInput(Given):
    pass


@capability(
    id="strategy.list", title="Your strategies",
    does="Lists the strategies you saved, each with its newest version", items=ITEMS, example={},
    **ABOUT,
)  # fmt: skip
def listed(ctx: Context, given: ListInput) -> Answer:
    with ctx.space() as conn:
        rows = store.names(conn)
        gone = conn.execute("SELECT name, made_from FROM strategies WHERE is_gone ORDER BY name"
        ).fetchall()  # fmt: skip
    ctx.own("your saved strategies")
    notes = []
    if gone:
        notes.append(f"Dropped, and still to be seen by name: {', '.join(g['name'] for g in gone)}")
    return Answer(
        headline=f"You have saved {len(rows)} strateg{'y' if len(rows) == 1 else 'ies'}."
        if rows else "You have saved no strategy yet.",
        facts=[Fact(label="Strategies", value=len(rows))],
        tables=[
            Table(title="Your strategies",
                  columns=["Name", "Title", "Traded in", "Newest version", "Made by", "Saved"],
                  rows=[[signs(r["name"]), signs(r["title"]), r["market"], r["version"],
                         shown.MADE_BY[r["made_by"]], r["at"]] for r in rows]),
        ] if rows else [shown.after("strategy.from_words")],
        notes=notes,
        data={"strategies": [{"name": r["name"], "title": r["title"], "market": r["market"],
                              "version": r["version"], "version_id": str(r["version_id"]),
                              "made_by": r["made_by"], "at": r["at"]} for r in rows],
              "dropped": [g["name"] for g in gone]},
    )  # fmt: skip


class ShowInput(Named):
    version: int | None = Field(None, ge=1, description="Its number. Left empty, the newest")


def one(ctx: Context, name: str, version: int | None) -> tuple[dict, Strategy, list[dict]]:
    """The version that was asked for, its rules, and all versions."""
    with ctx.space() as conn:
        rows = store.versions(conn, name)
        number = version or rows[-1]["version"]
        row = next((r for r in rows if r["version"] == number), None)
        if row is None:
            raise CannotDo(f"{rows[0]['name']} has {many(len(rows), 'version')}, and no version "
                           f"{number}", "not_found", "missing")  # fmt: skip
        try:
            _, strategy = store.read_version(conn, row["id"])
        except BadStrategy as bad:
            raise CannotDo(f"version {number} was saved with rules that are refused today: {bad}",
                           "bad_strategy") from None  # fmt: skip
    ctx.own("your saved strategies")
    return row, strategy, rows


@capability(
    id="strategy.show", title="A saved strategy",
    does="Shows a saved strategy in plain sentences and as a file, with all its versions and what "
         "changed between them",
    items=ITEMS, example={"name": "Dips in a rise"}, **ABOUT,
)  # fmt: skip
def show(ctx: Context, given: ShowInput) -> Answer:
    row, strategy, rows = one(ctx, given.name, given.version)
    with ctx.space() as conn:
        is_gone = _is_gone(conn, given.name)
    number, newest = row["version"], rows[-1]["version"]
    notes = [f"Note: {signs(row['note'])}"] if row["note"] else []
    if is_gone:
        notes.append("You dropped this strategy. Saving it again brings it back to your list.")
    if number != newest:
        notes.append(f"A test by name uses version {newest}. To test version {number}, put its "
                     "text into the backtest.")  # fmt: skip
    return Answer(
        headline=f"{row['name']}, version {number} of {newest}, made by "
        f"{shown.MADE_BY[row['made_by']]}, saved on {_day(row['at'])}.",
        facts=[Fact(label="Version", value=number), Fact(label="Newest version", value=newest),
               Fact(label="Trading days needed before the first signal",
                    value=spec.look_back(strategy))],
        tables=[shown.rules(strategy), *_what_changed(_changed(rows, number), number),
                _history(rows), shown.file(strategy), shown.after("strategy.check",
                                                                  "backtest.run")],
        notes=notes,
        data={"strategy": shown.as_text(strategy), "says": say.plainly(strategy),
              "name": row["name"], "version": number, "version_id": str(row["id"]),
              "strategy_id": str(row["strategy_id"]), "digest": row["digest"],
              "is_gone": is_gone,
              "versions": [{"version": r["version"], "version_id": str(r["id"]),
                            "made_by": r["made_by"], "at": r["at"], "note": r["note"],
                            "changed": _changed(rows, r["version"])} for r in rows]},
        market=strategy.market,
    )  # fmt: skip


def _day(at: datetime) -> str:
    day = at.astimezone(INDIA)
    return f"{day.day} {day:%b %Y}"


def _history(rows: list[dict]) -> Table:
    def said(row: dict) -> str:
        changed = _changed(rows, row["version"])
        return "; ".join(f"{p}: {a} became {b}" for p, a, b in changed) or "the first version"

    return Table(
        title="All versions", columns=["Version", "Saved", "Made by", "Changed", "Note"],
        rows=[[r["version"], r["at"], shown.MADE_BY[r["made_by"]], signs(said(r)),
               signs(r["note"])] for r in reversed(rows)],
    )  # fmt: skip


@capability(
    id="strategy.drop", title="Drop a strategy",
    does="Takes a saved strategy off your list. Its versions and the count of its tests stay",
    items=ITEMS, writes=True, keeps_rights=True, example={"name": "Dips in a rise"}, **ABOUT,
)  # fmt: skip
def drop(ctx: Context, given: Named) -> Answer:
    ctx.own("your saved strategies")

    def do(conn: psycopg.Connection, key: str) -> dict:
        return {"name": store.drop(conn, given.name)["name"]}

    name = save(ctx, "drop", do)["name"]
    return Answer(
        headline=f"{name} is off your list.",
        notes=[KEPT, "Saving rules under this name again brings it back with all its versions."],
        data={"name": name},
    )  # fmt: skip
