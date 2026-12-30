"""Saving, deleting and listing portfolios. A person says yes to the exact rows first."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import Field

from finbuzz.core.contracts import SourceRef
from finbuzz.files import store as files
from finbuzz.harness import approvals
from finbuzz.models.contracts import Paused
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability, plain
from finbuzz.services.portfolio import book, drafts, store
from finbuzz.services.portfolio.asked import ONE
from finbuzz.services.portfolio.content import Draft, Name
from finbuzz.services.risk.common import MONEY
from finbuzz.services.saving import TYPED, save
from finbuzz.services.words import show

BUILDER, MANAGER = "Portfolio Builder & Reconstructor", "Portfolio Manager & Health"
SAMPLE = {
    "name": "Main",
    "holdings": [{"symbol": "INFY", "quantity": 10, "average_cost": 1400},
                 {"symbol": "HDFCBANK", "quantity": 20, "average_cost": 1500}],
}  # fmt: skip
NAMED = 8


class Sealed(Given):
    """A draft on its way from one step to the next, encrypted as it will be saved."""

    sealed: str
    place: str


class SaveInput(drafts.DraftInput):
    draft: Sealed | None = Field(None, description="A finished draft, for a workflow")
    replaces: int | None = Field(None, ge=0, description="Version it replaces, for a workflow")


@capability(
    id="portfolio.draft", service=MANAGER, title="Read holdings without saving",
    does="Reads holdings from a statement or typed rows and shows what was matched and what not",
    private=True, example=SAMPLE,
)  # fmt: skip
def draft(ctx: Context, given: drafts.DraftInput) -> Answer:
    made = drafts.make(ctx, given)
    with ctx.space() as conn:
        now = store.newest(conn, given.name)
    said = f"{len(made.rows)} holdings were read. Nothing is saved."
    data = {"draft": sealed(ctx, given.name, made), "replaces": now["version"] if now else 0}
    answer = shown(ctx, given.name, made, said, **data)
    look = [[point] for point in made.look_again]
    first = [Table(title="Look again", columns=["What"], rows=look)] if look else []
    return answer.model_copy(update={"tables": [*first, *answer.tables]})


@capability(
    id="portfolio.save", service=MANAGER, title="Save a portfolio",
    does="Saves holdings from a statement or typed rows as a new version, after your yes",
    items=("X-DIV-08",), private=True, writes=True, keeps_rights=True, example=SAMPLE,
)  # fmt: skip
def save_portfolio(ctx: Context, given: SaveInput) -> Answer:
    if given.draft is None:
        return keep(ctx, given.name, drafts.make(ctx, given), replaces=given.replaces)
    held = given.draft.model_dump()
    made = Draft.model_validate(store.unseal(ctx.tenant_id, given.name, held))
    return keep(ctx, given.name, made, _answered(ctx, given), given.replaces, held=held)


def sealed(ctx: Context, name: str, made: Draft) -> dict:
    """Once in a run: sealing the same rows again gives another text, and a yes covers one text."""
    return ctx.step("sealed", lambda: _seal(ctx, name, plain(made.model_dump(mode="json"))))


def _seal(ctx: Context, name: str, content: object) -> dict:
    """The first thing that is saved makes the key, unless there was one and it is lost."""
    try:
        with ctx.space() as conn:
            files.need_key(conn, make=True)
        return store.seal(ctx.tenant_id, name, content)
    except files.KeyLost as lost:
        raise CannotDo(str(lost), "key_lost") from None


def keep(
    ctx: Context, name: str, made: Draft, asked: Yes | None = None, replaces: int | None = None,
    warning: str = "", held: dict | None = None,
) -> Answer:  # fmt: skip
    """Asks, unless a person has already said yes to these values, and saves a new version."""
    content = plain(made.model_dump(mode="json"))
    with ctx.space() as conn:
        now = store.newest(conn, name)
        mine = store.by_run(conn, ctx.run.id)
    if now and not mine and now["kind"] == "saved" and _same(now, content):
        return shown(ctx, name, made, f"{name} is already saved with these holdings.",
                     version=now["version"])  # fmt: skip
    held = held or sealed(ctx, name, made)
    if store.unseal(ctx.tenant_id, name, held) != content:
        raise CannotDo("nothing was saved, because these rows were not approved", "not_approved")
    if asked is None:
        # The rows in a few words are sealed as well. The page of the question opens them.
        few = ctx.step("in few words", lambda: _seal(ctx, name, _few(made)))
        about = {"name": name, "holdings": few, "draft": held}
        says = f"{_says(name, made, now)} {warning}".strip()
        asked = yes(ctx, "portfolio.save", about, says, replaces)
    read = [SourceRef.model_validate(s) for s in made.sources]
    row = save(ctx, "save", lambda c, key: _add(c, key, "saved", held, asked), read)
    said = f"{name} is saved as version {row['version']}."
    return shown(ctx, name, made, said, version=row["version"])


def _same(now: dict, content: dict) -> bool:
    """What a person would call the same portfolio, counted on the same day."""
    apart = ("sources", "notes", "look_again", "as_of")
    old, new = ({k: v for k, v in c.items() if k not in apart} for c in (now["content"], content))
    days = (now["content"].get("as_of"), store.counted_on(now).isoformat())
    return old == new and content.get("as_of") in days


def _says(name: str, made: Draft, now: dict | None) -> str:
    lost = f" {len(made.unmatched)} of them were not matched." if made.unmatched else ""
    was = ""
    if now and now["kind"] == "saved":
        real = made.plan and not now["content"].get("plan")
        was = (f" This plan takes the place of your real holdings: {name} is what you own, and "
               "every view of what you own will be without it." if real else "")  # fmt: skip
        was += f" It replaces version {now['version']}, which stays readable."
    what = f"the plan {name}, which is not what you own," if made.plan else name
    count = len(made.look_again)
    look = f" Look first at the {count} points under look again." if count > 1 else \
        " Look first at the point under look again." if count else ""  # fmt: skip
    return f"Save {what} with {len(made.rows)} holdings, listed below?{look}{lost}{was}"


def _few(made: Draft) -> str:
    """The holdings in one line, for the person who decides."""
    held = [f"{r.symbol or r.name} {r.quantity.normalize():f}" for r in made.rows[:NAMED]]
    more = f" and {len(made.rows) - NAMED} more" if len(made.rows) > NAMED else ""
    cash = f". Cash: {show(float(made.cash), MONEY[made.market])}" if made.cash else ""
    trades = f". Trades: {len(made.trades)}" if made.trades else ""
    return f"{', '.join(held)}{more}{cash}{trades}"


@dataclass(frozen=True)
class Yes:
    """A person's yes, and exactly what it covers."""

    id: UUID
    action: str
    given: dict
    spent: bool = False
    """In a workflow it was used up before this step began."""


def yes(
    ctx: Context, action: str, about: dict, says: str, replaces: int | None = None
) -> Yes:  # fmt: skip
    """Until a person has answered, the run waits here. `about` has the name of the portfolio."""

    def ask(conn: psycopg.Connection, key: str) -> dict:
        now = store.newest(conn, about["name"])
        version = now["version"] if now else 0
        if replaces is not None and replaces != version:
            raise CannotDo(f"{about['name']} changed after this draft was made", "newer")
        given = plain({**about, "replaces": version})
        # The computer may have stopped after the question was saved and before this step was.
        if old := conn.execute(
            "SELECT id FROM approvals WHERE run_id = %s AND action = %s AND given = %s "
            "AND status = 'waiting'", (ctx.run.id, action, Jsonb(given)),
        ).fetchone():  # fmt: skip
            return {"id": old["id"], "replaces": version}
        made = approvals.request(conn, ctx.tenant_id, action, says, given, ctx.run.id)
        return {"id": made, "replaces": version}

    asked = save(ctx, "ask", ask)
    with ctx.space() as conn:
        now = approvals.state(conn, UUID(asked["id"]))
    if now == "waiting":
        raise Paused("approval", "Finbuzz waits for your yes or no", None)
    if now not in ("approved", "used"):
        why = "you said no" if now == "refused" else "the question got too old"
        raise CannotDo(f"nothing was changed: {why}", "not_approved")
    return Yes(UUID(asked["id"]), action, plain({**about, "replaces": asked["replaces"]}))


def _answered(ctx: Context, given: SaveInput) -> Yes | None:
    """In a workflow the question was asked, and answered, before this step began."""
    if ctx.run.row["kind"] != "workflow":
        return None
    with ctx.space() as conn:
        found = conn.execute(
            "SELECT id, action, given FROM approvals WHERE run_id = %s AND status = 'used' "
            "AND action LIKE 'portfolio.save in %%' AND given ->> 'name' = %s "
            "ORDER BY decided_at DESC LIMIT 1",
            (ctx.run.id, given.name),
        ).fetchone()
    if found is None or "replaces" not in found["given"]:
        return None
    return Yes(found["id"], found["action"], found["given"], spent=True)


def _add(conn: psycopg.Connection, key: str, kind: str, held: dict, asked: Yes) -> dict:
    """Uses up the yes and saves, together or not at all. The same key twice saves once."""
    if old := store.by_key(conn, key):
        return _brief(old)
    name = asked.given["name"]
    now = store.newest(conn, name)
    if (now["version"] if now else 0) != asked.given["replaces"]:
        raise CannotDo(f"{name} was changed after you were asked, so ask once more", "newer")
    try:
        if not asked.spent:
            approvals.use(conn, asked.id, asked.action, asked.given)
        return _brief(store.add(conn, key, name, kind, held, asked.id))
    except (approvals.NotApproved, psycopg.errors.RaiseException) as problem:
        said = str(problem).splitlines()[0]
        raise CannotDo(f"nothing was saved, because it was not approved: {said}", "not_approved") \
            from None  # fmt: skip


def _brief(row: dict) -> dict:
    return {"name": row["name"], "version": row["version"], "kind": row["kind"], "at": row["at"]}


class DeleteInput(Given):
    name: Name = Field(description="The portfolio to delete", json_schema_extra=ONE)


@capability(
    id="portfolio.delete", service=MANAGER, title="Delete a portfolio",
    does="Takes a portfolio out of every view, after your yes. Its old versions can come back",
    private=True, writes=True, example={"name": "Main"},
)  # fmt: skip
def delete(ctx: Context, given: DeleteInput) -> Answer:
    says = f"Delete {given.name} from every view. Its old versions stay and can be brought back."
    if ctx.run.row["kind"] != "workflow":
        with ctx.space() as conn:
            now = store.newest(conn, given.name)
            mine = store.by_run(conn, ctx.run.id)
        if not mine and (now is None or now["kind"] == "deleted"):
            raise CannotDo(f"there is no saved portfolio called {given.name}", "no_portfolio")
    asked = yes(ctx, "portfolio.delete", {"name": given.name}, says)
    row = save(ctx, "save", lambda c, key: _add(c, key, "deleted", {}, asked), TYPED)
    ctx.own("your saved portfolios")
    return Answer(
        headline=f"{given.name} is deleted. Version {row['version'] - 1} can be brought back.",
        facts=[Fact(label="Last version", value=row["version"] - 1)], data=row,
    )  # fmt: skip


# Looking


def shown(ctx: Context, name: str, held: Draft, headline: str, **data: object) -> Answer:
    """What one version holds. What was not matched is always there to see."""
    ctx.own("your saved portfolios")
    ctx.take_over(held.sources, [])
    money = MONEY[held.market]
    cost = [r.quantity * r.average_cost for r in held.rows if r.average_cost is not None]
    look = [[r.name or r.isin or r.symbol, r.quantity, r.why] for r in held.unmatched]
    look += [[t.name or t.symbol, t.quantity, f"trade: {t.why}"] for t in held.trades if t.why]
    look += [[u.text, None, f"{u.why} ({u.where})"] for u in held.unused]
    return Answer(
        headline=headline,
        facts=[
            Fact(label="Holdings", value=len(held.rows)),
            Fact(label="Not matched", value=len(held.unmatched)),
            Fact(label="Money paid for them", value=sum(cost) if cost else None, unit=money,
                 how="quantity x average cost, where a cost is known"),
            Fact(label="Holdings without a cost", value=len(held.rows) - len(cost)),
            Fact(label="Cash", value=held.cash, unit=money),
            Fact(label="Trades", value=len(held.trades)),
            Fact(label="Counted on", value=held.as_of or "not stated"),
        ],
        tables=[
            Table(title="Holdings", units=["", "", "", "", money, "", ""],
                  columns=["Symbol", "Name", "Kind", "Quantity", "Average cost", "Account",
                           "Matched"],
                  rows=[[r.symbol, r.name, r.kind, r.quantity, r.average_cost, r.account,
                         not r.why] for r in held.rows]),
            *([Table(title="Rows that need a look", columns=["What", "Quantity", "Why"],
                     rows=look)] if look else []),
        ],
        notes=held.notes, output_class="data", market=held.market, as_of=held.as_of,
        status="partial" if held.unsure else "ok", reason_code=held.unsure,
        data={"name": name, **data},
    )  # fmt: skip


class ShowInput(Given):
    portfolio: Name = Field("Main", description="The saved portfolio", json_schema_extra=ONE)
    version: int | None = Field(None, ge=1, description="Older version; empty for the newest")


@capability(
    id="portfolio.show", service=MANAGER, title="Show a saved portfolio",
    does="Shows what you hold: a saved portfolio and all its versions", private=True,
    example={"portfolio": "Main"},
)  # fmt: skip
def show_one(ctx: Context, given: ShowInput) -> Answer:
    row, held = book.read(ctx, given.portfolio, given.version)
    with ctx.space() as conn:
        rows = store.history(conn, given.portfolio)
    made = shown(ctx, given.portfolio, held, f"{given.portfolio}, version {row['version']}, has "
                 f"{len(held.rows)} holdings.", version=row["version"],
                 content=held.model_dump(mode="json"))  # fmt: skip
    past = Table(
        title="Versions", columns=["Version", "What", "Holdings", "Counted on", "Saved at"],
        rows=[[r["version"], r["kind"], r["rows"],
               r["of"] if r["stated"] or not r["of"] else "not stated", r["at"]] for r in rows],
    )  # fmt: skip
    return made.model_copy(update={"tables": [*made.tables, past]})


@capability(
    id="portfolio.list", service=MANAGER, title="Saved portfolios",
    does="Lists your saved portfolios with their newest version", private=True, example={},
)  # fmt: skip
def listing(ctx: Context, given: Given) -> Answer:
    with ctx.space() as conn:
        rows = store.current(conn)
    if not rows:
        raise CannotDo("there is no saved portfolio yet", "no_portfolio")
    ctx.own("your saved portfolios")
    held = [(r, Draft.model_validate(r["content"])) for r in rows]
    unsure = next((d.unsure for _, d in held if d.unsure), "")
    return Answer(
        headline=f"You have {len(rows)} saved portfolio{'s' if len(rows) > 1 else ''}.",
        facts=[Fact(label="Saved portfolios", value=len(rows))],
        tables=[Table(
            title="Saved portfolios",
            columns=["Name", "Version", "Holdings", "Not matched", "Market", "Counted on"],
            rows=[[r["name"], r["version"], len(d.rows), len(d.unmatched), d.market,
                   d.as_of or "not stated"] for r, d in held],
        )],
        status="partial" if unsure else "ok", reason_code=unsure, output_class="data",
        data={"portfolios": [{"name": r["name"], "version": r["version"]} for r in rows]},
    )  # fmt: skip
