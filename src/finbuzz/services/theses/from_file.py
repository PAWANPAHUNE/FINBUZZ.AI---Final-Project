"""Takes the holdings of a statement over into the journal, only as far as the file says them.

A statement knows what you paid on average, not when or why you bought. So each trade counts from
the day of the statement, and its reason stays open.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from pydantic import Field

from finbuzz.files.holdings import Holding, Import, abroad
from finbuzz.files.match import Match
from finbuzz.files.store import is_file
from finbuzz.services import files
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.saving import ask_first, local_day
from finbuzz.services.theses import store
from finbuzz.services.theses.changes import ABOUT, saved
from finbuzz.services.theses.ledger import OPEN, Deal
from finbuzz.services.theses.store import Idea, Symbol
from finbuzz.services.words import show

MARKET, RUPEES = "IN", "INR"
NOT_SHARES = {"mutual_fund": "a mutual fund", "derivative": "a future or an option"}
ALREADY = "it is open in your journal already"
BEFORE = "it was taken over from this file before"
STAYS = (
    "This file stays on this computer, and so does everything taken from it: no model sees these "
    "trades later either. The page Files changes that, for the trades too."
)


class FromFile(files.HoldingsInput):
    only: list[Symbol] = Field(
        [], max_length=200, description="Only these symbols, one on each line. Empty: all of them"
    )
    held_since: date | None = Field(
        None, description="The day you bought them, if you know it. Empty: they count from the "
        "day of the statement",
    )  # fmt: skip
    as_of: date | None = Field(
        None, description="The day of the statement, only when the file does not say it"
    )


@capability(
    id="journal.from_file", title="Holdings into the journal",
    does="Takes the shares of an uploaded holdings statement into your journal as open trades, "
    "each at its average cost",
    example={"file": files.SOME_ID}, slow=True, **ABOUT,
)  # fmt: skip
def from_file(ctx: Context, given: FromFile) -> Answer:
    found = files.holdings_in(ctx, given)
    if not found.holdings:
        raise CannotDo("this file has trades and no holdings. Record each trade with its idea",
                       "no_holdings")  # fmt: skip
    since, stated = _days(found, given)
    its_file = [s for s in ctx.sources.values() if is_file(s)]
    known = files.matched(ctx, found.holdings, given.names_outside)
    fit, left = _sorted(found.holdings, known, given.only)
    ask_first(ctx, "holdings", lambda c: (_doubts(found), ""))
    rows = saved(
        ctx, "holdings", lambda c, key: _open(c, key, given, fit, since, stated), its_file,
    )  # fmt: skip
    left += [[symbol, why] for symbol, why in rows["left"]]
    ctx.own("your trade journal")
    made = rows["made"]
    return Answer(
        headline=f"{len(made)} holdings are in your journal now, {len(left)} were left out.",
        facts=[Fact(label="Taken over", value=len(made)), Fact(label="Left out", value=len(left)),
               Fact(label="Counted from", value=since)],
        tables=[t for t in (
            Table(title="In your journal now",
                  columns=["Symbol", "Shares", "Average cost", "Idea"], units=["", "", RUPEES, ""],
                  rows=[[r["symbol"], r["quantity"], r["average_entry"], r["id"]] for r in made]),
            Table(title="Left out", columns=["Name", "Why"], rows=left),
        ) if t.rows],
        notes=[
            *(_notes(found, since) if made else []),
            *files.unknown_here(known),
            *([STAYS] if made and not all(s.rights.ai_process for s in its_file) else []),
        ],
        data={"ideas": [{"id": r["id"], "symbol": r["symbol"]} for r in made]},
        status="partial" if left else "ok", reason_code="holdings_left_out" if left else "",
    )  # fmt: skip


def _notes(found: Import, since: date) -> list[str]:
    return [
        f"The file does not say when you bought. The trades count from {since:%d %b %Y}, and so do "
        "the days held and the worst and best price.",
        "What they gained or lost before that day does not count for your loss limits. The result "
        "of a sale in your journal is still against what you paid.",
        "No stop is saved for them, so their risk is not known. Set one with Change stop or "
        "target, and add why you hold them with Write a note or a lesson.",
        "Charges are 0, because a statement does not say if the cost has them in it.",
        *found.notes,
    ]


def _days(found: Import, given: FromFile) -> tuple[date, date]:
    """The day from which they count, and the day on which the file counted them."""
    today = local_day(MARKET)
    days = {h.as_of for h in found.holdings}
    in_file = min(days) if days and None not in days else None
    if in_file and given.as_of and given.as_of not in days:
        raise CannotDo(f"the file says that its holdings are of {in_file:%d %b %Y}", "date_unknown")
    stated = in_file or given.as_of
    if stated is None:
        # Not the day of the purchase: a split between the two would then count twice.
        raise CannotDo("this file does not say of which day its holdings are. Give the day of the "
                       "statement", "date_unknown")  # fmt: skip
    since = given.held_since or stated
    if max(since, stated) > today:
        raise CannotDo("the day from which they count is in the future", "date_unknown")
    if since > stated:
        raise CannotDo(f"the statement of {stated:%d %b %Y} has them already, so you did not buy "
                       "them later", "date_unknown")  # fmt: skip
    return since, stated


def _doubts(found: Import) -> dict[str, str]:
    doubts = {}
    if any(not h.currency for h in found.holdings):
        # A share of an Indian company in an American statement would be wrong by the rupee rate.
        text = "The file names no currency, so its prices would count as rupees"
        doubts[text] = text
    if wrong := [t for t in found.totals if not t.agrees]:
        text = "The rows of this file do not add up to the totals it states"
        said = "; ".join(f"{t.of} {show(t.stated)} against {show(t.counted)}" for t in wrong[:3])
        doubts[text] = f"{text}: {said}"
    return doubts


def _sorted(
    holdings: list[Holding], known: dict[tuple, Match], only: list[str]
) -> tuple[dict[str, list[Holding]], list[list[str]]]:
    """By symbol what can be taken over, and the rest with its reason."""
    by_symbol, left = defaultdict(list), []
    for held in holdings:
        match = known[held.isin, held.symbol, held.name]
        if match.by == "none":
            left.append([files.private.hide(held.name or held.symbol or held.isin), match.why])
        else:
            by_symbol[match.symbol].append(held)
    if missing := [s for s in only if s not in by_symbol]:
        raise CannotDo(f"{', '.join(missing)}: not among the matched holdings of this file",
                       "not_in_file")  # fmt: skip
    if only:
        by_symbol, left = {s: by_symbol[s] for s in dict.fromkeys(only)}, []
    reasons = {symbol: _unfit(rows) for symbol, rows in by_symbol.items()}
    left += [[symbol, why] for symbol, why in reasons.items() if why]
    return {s: rows for s, rows in by_symbol.items() if not reasons[s]}, left


def _unfit(rows: list[Holding]) -> str:
    kind = next((NOT_SHARES[h.asset_class] for h in rows if h.asset_class in NOT_SHARES), "")
    if kind:
        return f"it is {kind}, and the journal takes over shares only"
    if any(h.currency != RUPEES and (h.currency or abroad(h.exchange, h.isin)) for h in rows):
        return "it is not in rupees"
    if any(not h.average_cost or h.average_cost <= 0 for h in rows):
        return "the file does not say what you paid for it"
    if any(h.quantity <= 0 or h.quantity != h.quantity.to_integral_value() for h in rows):
        return "it is not a whole number of shares above 0"
    return ""


def _open(
    conn, key: str, given: FromFile, fit: dict[str, list[Holding]], since: date, stated: date
) -> dict[str, list]:
    made, left = [], []
    about = {"stated_on": str(stated), "held_since": bool(given.held_since)}
    for symbol, rows in fit.items():
        if any(r["symbol"] == symbol for r in store.listing(
            conn, statuses=OPEN, symbol=symbol, market=MARKET
        )):  # fmt: skip
            # A run that starts again after it saved finds its own trade here.
            mine = store.made_by(conn, f"{key}:{symbol}:opened")
            made.append(mine) if mine else left.append([symbol, ALREADY])
            continue
        idea = store.create(conn, Idea(
            symbol=symbol, market=MARKET, kind="holding", source=f"file {given.file}",
            statement="Held already. Taken over from a statement, which does not say why it was "
            "bought.",
        ), f"{key}:{symbol}", since)  # fmt: skip
        if idea["existed"]:
            left.append([symbol, BEFORE])
            continue
        shares = sum(h.quantity for h in rows)
        paid = sum(h.quantity * h.average_cost for h in rows) / shares
        deal = Deal(
            quantity=shares,
            price=round(paid, 4),
            day=since,
            note="From a statement: average cost, day of the statement or as you gave it",
        )
        made.append(store.open_position(
            conn, idea["id"], f"{key}:{symbol}:opened", deal, local_day(MARKET), about=about
        ))  # fmt: skip
    return {"made": made, "left": left}
