"""Capabilities that write to the journal of trade ideas."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import suppress
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, capability
from finbuzz.services.saving import TYPED, ask_first, local_day, save
from finbuzz.services.theses import doubts, store
from finbuzz.services.theses.store import Deal, Idea, NotPossible

ITEMS = ("skill:trader-memory-core",)
ABOUT = {"service": "Trade Journal & Coach", "items": ITEMS, "writes": True, "private": True,
         "keeps_rights": True}  # fmt: skip
AN_ID = "00000000-0000-4000-8000-000000000000"
MONEY = {"IN": "INR", "US": "USD"}


class OneIdea(Given):
    idea: UUID = Field(
        description="The trade idea from your journal", json_schema_extra={"widget": "idea"}
    )


def saved(ctx: Context, name: str, do: Callable, made_from: Iterable | None = None) -> dict:
    """Saves, and turns "that does not fit" into a plain reason."""
    try:
        return save(ctx, name, do, made_from)
    except NotPossible as problem:
        raise CannotDo(str(problem), "journal") from None


def idea_of(ctx: Context, idea: UUID) -> dict:
    try:
        with ctx.space() as conn:
            return store.get(conn, idea)
    except NotPossible as problem:
        raise CannotDo(str(problem), "journal") from None


def market_of(ctx: Context, idea: UUID) -> str:
    return idea_of(ctx, idea)["market"]


def history_of(ctx: Context, idea: UUID) -> list[dict]:
    with ctx.space() as conn:
        return store.history(conn, idea)


def _not_compared(why: str) -> list[str]:
    return [f"The price was not compared with the market: {why}."] if why else []


def told(ctx: Context, row: dict, headline: str, *more: Fact, notes: list[str] = ()) -> Answer:
    """The answer after every change: where the idea stands now."""
    ctx.own("your trade journal")
    money = MONEY[row["market"]]
    facts = [
        *more,
        Fact(label="Status", value=row["status"].replace("_", " ")),
        Fact(label="Held now", value=row["quantity"], unit="shares"),
        Fact(label="Average entry", value=row["average_entry"], unit=money),
        Fact(label="Stop", value=row["stop"], unit=money),
        Fact(label="Result so far", value=row["realised"], unit=money, how="after all charges"),
        Fact(label="Look again on", value=row["next_review"]),
        Fact(label="Idea", value=row["id"], how="Leads to the idea with its history"),
    ]
    return Answer(
        headline=headline, facts=[f for f in facts if f.value is not None], notes=list(notes),
        data=row, market=row["market"],
    )  # fmt: skip


@capability(
    id="journal.new_idea", title="New trade idea",
    does="Saves why you want a trade, its prices and what would prove it wrong",
    example={"symbol": "INFY", "statement": "Breaks out of a four-month base on high volume",
             "kind": "breakout", "planned_entry": 1500, "stop": 1425, "target": 1700},
    **ABOUT,
)  # fmt: skip
def new_idea(ctx: Context, given: Idea) -> Answer:
    row = saved(ctx, "new", lambda c, key: store.create(c, given, key, local_day(given.market)),
                TYPED)  # fmt: skip
    text = "was already in your journal" if row["existed"] else "is in your journal"
    return told(ctx, row, f"The {given.symbol} idea {text}.")


class ManyIdeas(Given):
    ideas: list[Idea] = Field(
        min_length=1, max_length=100, description="The ideas, for example the results of a screen"
    )


@capability(
    id="journal.new_ideas", title="Several trade ideas at once",
    does="Saves a whole list of ideas, such as the results of a screen. A share that waits in "
    "your journal from the same screen, with about the same prices, is not saved again",
    example={"ideas": [{"symbol": "INFY", "statement": "Passed the breakout screen",
                        "kind": "breakout", "source": "breakout screen"}]},
    **ABOUT,
)  # fmt: skip
def new_ideas(ctx: Context, given: ManyIdeas) -> Answer:
    def do(conn, key: str) -> dict:
        # Looked up before anything is saved: two ideas for one share in one list are both kept.
        before = [None if store.made_by(conn, f"{key}:{n}") else store.waiting_like(conn, idea)
                  for n, idea in enumerate(given.ideas)]  # fmt: skip
        rows = [
            old | {"existed": True} if old
            else store.create(conn, idea, f"{key}:{n}", local_day(idea.market))
            for n, (idea, old) in enumerate(zip(given.ideas, before, strict=True))
        ]  # fmt: skip
        return {"rows": rows}

    rows = saved(ctx, "new", do, TYPED)["rows"]
    ctx.own("your trade journal")
    fresh = [r for r in rows if not r["existed"]]
    moved = [(i, r) for i, r in zip(given.ideas, rows, strict=True)
             if r["existed"] and i.planned_entry and r["planned_entry"]
             and i.planned_entry != r["planned_entry"]]  # fmt: skip
    return Answer(
        headline=f"{len(fresh)} new ideas saved; {len(rows) - len(fresh)} were there already.",
        notes=[f"{r['symbol']} waits in your journal with an entry of {float(r['planned_entry']):g}"
               f". This list says {float(i.planned_entry):g}. The old one was kept."
               for i, r in moved],
        facts=[Fact(label="Saved now", value=len(fresh)),
               Fact(label="Already there", value=len(rows) - len(fresh))],
        data={"ideas": [{"id": r["id"], "symbol": r["symbol"], "existed": r["existed"]}
                        for r in rows]},
    )  # fmt: skip


class Remark(OneIdea):
    note: str = Field("", max_length=2000, description="Why, in a few words")


@capability(
    id="journal.ready", title="Idea is ready to enter",
    does="Marks an idea as checked and waiting for its entry price",
    example={"idea": AN_ID, "note": "Closed above the base"}, **ABOUT,
)  # fmt: skip
def mark_ready(ctx: Context, given: Remark) -> Answer:
    day = local_day(market_of(ctx, given.idea))
    row = saved(ctx, "ready", lambda c, key: store.ready(c, given.idea, key, day, given.note),
                TYPED)  # fmt: skip
    return told(ctx, row, f"{row['symbol']} is ready to enter.")


SOLD = ("reduced", "closed", "invalidated")


def _look(idea: dict, deal: Deal, kinds: tuple[str, ...], *, first: bool = False) -> Callable:
    """What looks wrong with the price or the day, and whether it is saved already."""

    def look(ctx: Context) -> tuple[doubts.Doubts, str]:
        found, why = doubts.of_trade(ctx, idea, deal, first=first)
        return doubts.of_copy(ctx, idea, deal, kinds) | found, why

    return look


class Entry(OneIdea):
    deal: Deal = Field(description="The purchase that happened")
    past_stop: bool = Field(
        False, description="Tick if the price jumped and you were filled beyond your planned stop"
    )


A_DEAL = {"quantity": 66, "price": 1500, "day": "2026-01-05", "charges": 120.5}


@capability(
    id="journal.entry", title="Record an entry",
    does="Records a purchase, or a first short sale, for an idea; also when you add to it",
    example={"idea": AN_ID, "deal": A_DEAL}, **ABOUT,
)  # fmt: skip
def entry(ctx: Context, given: Entry) -> Answer:
    idea = idea_of(ctx, given.idea)
    today, first = local_day(idea["market"]), idea["status"] in store.WAITING
    why = ask_first(ctx, "entry", _look(idea, given.deal, ("opened", "added"), first=first))

    def do(conn, key: str) -> dict:
        if store.get(conn, given.idea)["status"] in store.WAITING:
            return store.open_position(
                conn, given.idea, key, given.deal, today, past_stop=given.past_stop
            )
        return store.add(conn, given.idea, key, given.deal, today)

    row = saved(ctx, "entry", do, TYPED)
    risk = Fact(
        label="Loss if the first stop is hit", value=row["risk_at_open"], unit=MONEY[row["market"]],
        how="(entry - stop) x shares at the first purchase, without charges",
    )  # fmt: skip
    notes = [] if row["stop"] else ["No stop is saved for this trade, so its risk is not known."]
    notes += _not_compared(why)
    return told(ctx, row, f"The {row['symbol']} entry is saved.", risk, notes=notes)


class Exit(OneIdea):
    deal: Deal = Field(description="The sale that happened")
    reason: Literal["target", "stop", "time", "plan changed", "proven wrong", "other"] = Field(
        "other", description="Why you sold"
    )


@capability(
    id="journal.exit", title="Record an exit",
    does="Records selling a part or all of a trade and works out the result after charges",
    example={"idea": AN_ID, "deal": A_DEAL | {"price": 1700, "day": "2026-02-10"},
             "reason": "target"},
    **ABOUT,
)  # fmt: skip
def leave(ctx: Context, given: Exit) -> Answer:
    from finbuzz.services.risk import breaker

    idea = idea_of(ctx, given.idea)
    market = idea["market"]
    why = ask_first(ctx, "exit", _look(idea, given.deal, SOLD))
    today, session = local_day(market), breaker.last_session(ctx, market)

    def do(conn, key: str) -> dict:
        wrong = (
            given.reason == "proven wrong"
            and store.get(conn, given.idea)["quantity"] == given.deal.quantity
        )
        row = store.reduce(
            conn, given.idea, key, given.deal, today, reason=given.reason, invalid=wrong
        )
        breaker.after_sale(conn, market, session)
        return row

    row = saved(ctx, "exit", do, TYPED)
    _look_at_losses(ctx, market)
    over = row["status"] in store.ENDED
    text = "trade is over" if over else "sale is saved, and you still hold a part"
    return told(ctx, row, f"The {row['symbol']} {text}.", notes=_not_compared(why))


def _look_at_losses(ctx: Context, market: str) -> None:
    """The loss stop looks at once, so a stop does not wait for the next question."""
    from finbuzz.services.risk import breaker

    # No limits yet, or no data: the entry itself is saved, and the loss stop says so when asked.
    with suppress(CannotDo, DataGap):
        breaker.assess(ctx, market)


class Drop(OneIdea):
    reason: str = Field(min_length=1, max_length=2000, description="Why the idea is dropped")


@capability(
    id="journal.drop", title="Drop an idea",
    does="Ends an idea that you never bought, with the reason",
    example={"idea": AN_ID, "reason": "Fell back into the base"}, **ABOUT,
)  # fmt: skip
def drop(ctx: Context, given: Drop) -> Answer:
    day = local_day(market_of(ctx, given.idea))
    row = saved(ctx, "drop", lambda c, key: store.invalidate(c, given.idea, key, day, given.reason),
                TYPED)  # fmt: skip
    return told(ctx, row, f"The {row['symbol']} idea is dropped.")


class Split(OneIdea):
    day: date = Field(description="First day the share traded after the split or bonus")
    shares_after: Decimal = Field(
        gt=0, le=1000, description="Shares held after it for one before: 2 for a 1:1 bonus"
    )


@capability(
    id="journal.split", title="Record a split or bonus",
    does="Corrects the number of shares, the entry and the stop after a split or bonus",
    example={"idea": AN_ID, "day": "2026-01-20", "shares_after": 2}, **ABOUT,
)  # fmt: skip
def record_split(ctx: Context, given: Split) -> Answer:
    today = local_day(market_of(ctx, given.idea))
    ask_first(
        ctx, "split", lambda c: (doubts.of_split(history_of(ctx, given.idea), given.day), "")
    )  # fmt: skip
    row = saved(
        ctx, "split",
        lambda c, key: store.split(c, given.idea, key, given.day, given.shares_after, today), TYPED,
    )  # fmt: skip
    return told(ctx, row, f"The {row['symbol']} trade is on the new share count.")


class Plan(OneIdea):
    planned_entry: store.Money | None = Field(None, description="New price to enter at")
    stop: store.Money | None = Field(None, description="New price to give up at")
    target: store.Money | None = Field(None, description="New price to take the profit at")
    note: str = Field("", max_length=2000, description="Why you change it")


@capability(
    id="journal.change_plan", title="Change stop or target",
    does="Saves a new stop, target or planned entry and keeps the old ones in the history",
    example={"idea": AN_ID, "stop": 1500, "note": "Protect the entry"}, **ABOUT,
)  # fmt: skip
def change_plan(ctx: Context, given: Plan) -> Answer:
    idea = idea_of(ctx, given.idea)
    day = local_day(idea["market"])
    if given.stop is not None or given.target is not None:
        ask_first(
            ctx, "plan", lambda c: (doubts.of_plan(c, idea, given.stop, given.target, day), "")
        )  # fmt: skip
    row = saved(
        ctx, "plan",
        lambda c, key: store.change_plan(
            c, given.idea, key, day, planned_entry=given.planned_entry, stop=given.stop,
            target=given.target, note=given.note,
        ),
        TYPED,
    )  # fmt: skip
    return told(ctx, row, f"The plan for {row['symbol']} is changed.")


class Review(OneIdea):
    state: Literal["ok", "warn", "review"] = Field(
        "ok", description="ok: still fine. warn: watch it. review: something is wrong"
    )
    note: str = Field("", max_length=2000, description="What you saw")


@capability(
    id="journal.review", title="Review an idea",
    does="Saves that you looked at an idea again and sets the next day to do so",
    example={"idea": AN_ID, "state": "ok", "note": "Holds above its base"}, **ABOUT,
)  # fmt: skip
def review(ctx: Context, given: Review) -> Answer:
    day = local_day(market_of(ctx, given.idea))
    row = saved(
        ctx, "review",
        lambda c, key: store.review(c, given.idea, key, day, given.state, given.note), TYPED,
    )  # fmt: skip
    return told(ctx, row, f"The review of {row['symbol']} is saved.")


class Written(OneIdea):
    text: str = Field(min_length=1, max_length=4000, description="Your note or lesson")
    kind: Literal["note", "lessons"] = Field(
        "note", description="note: at any time. lessons: what you learned, once the trade is over"
    )


@capability(
    id="journal.write", title="Write a note or a lesson",
    does="Adds a note to an idea, or the lesson once the trade is over",
    example={"idea": AN_ID, "text": "Too large before the results"}, **ABOUT,
)  # fmt: skip
def write(ctx: Context, given: Written) -> Answer:
    day = local_day(market_of(ctx, given.idea))
    row = saved(
        ctx, "write",
        lambda c, key: store.write(c, given.idea, key, day, given.kind, given.text), TYPED,
    )  # fmt: skip
    return told(ctx, row, f"Your text on {row['symbol']} is saved.")


class Correct(OneIdea):
    entry: int = Field(gt=0, description="Number of the wrong entry, from the history of the idea")
    right: store.Correction = Field(description="The right values")
    reason: str = Field(min_length=1, max_length=2000, description="What was wrong")


@capability(
    id="journal.correct", title="Correct a typing mistake",
    does="Puts right values in place of a mistyped purchase or sale and keeps the old one visible",
    example={"idea": AN_ID, "entry": 1, "right": {"price": 1500}, "reason": "One zero too many"},
    **ABOUT,
)  # fmt: skip
def correct(ctx: Context, given: Correct) -> Answer:
    idea = idea_of(ctx, given.idea)
    today, why = local_day(idea["market"]), ""
    events = history_of(ctx, given.idea)
    old = next((e for e in events if e["id"] == given.entry), None)
    if old and old["quantity"] and (given.right.price or given.right.day):
        right = Deal(
            quantity=given.right.quantity or old["quantity"],
            price=given.right.price or old["price"], day=given.right.day or old["day"],
        )  # fmt: skip
        first = old["kind"] == "opened"
        since = store.split_factor([e for e in events if e["day"] > right.day])
        why = ask_first(
            ctx, "correct", lambda c: doubts.of_trade(c, idea, right, first=first, splits=since)
        )
    row = saved(
        ctx, "correct",
        lambda c, key: store.correct(
            c, given.idea, key, given.entry, given.right, given.reason, today
        ),
        TYPED,
    )  # fmt: skip
    _look_at_losses(ctx, row["market"])
    notes = ["A stop that rested on the wrong entry is lifted, if the right one does not need it.",
             "The wrong entry stays in the history, marked as replaced.",
             "The worst and best price while held must be measured again.",
             *_not_compared(why)]  # fmt: skip
    return told(ctx, row, f"The entry of {row['symbol']} is corrected.", notes=notes)
