"""Builds a plan to your limits with two alternatives. A plan is a proposal: nothing is ordered."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.portfolio import groups, limits, opponent, plans, store, wishes
from finbuzz.services.portfolio.asked import WHICH
from finbuzz.services.portfolio.book import AS_TRADED, ZERO, Book, load, nothing_held
from finbuzz.services.portfolio.content import Amount, Draft, Limits, Name, Targets, symbols
from finbuzz.services.portfolio.health import look_table, notes
from finbuzz.services.portfolio.opponent import Line
from finbuzz.services.portfolio.saving import BUILDER, keep, sealed, yes
from finbuzz.services.risk.common import INDEX, MARKET, MONEY, Market, Percent
from finbuzz.services.risk.cost import BROKER, RATES
from finbuzz.services.risk.own import BREAKS, of_books, saved
from finbuzz.services.risk.rates import Broker, TypedRates, tariff
from finbuzz.services.theses.store import Symbol

FEATURE = {"feature": "portfolio_optimiser"}
# A plan of before this could break a saved limit, or call money that is added one's own.
HOLDS_SAVED_LIMITS = datetime(2026, 12, 30, 5, 5, tzinfo=UTC)
NAMES = ("Plan", "First alternative", "Second alternative")
FUND_NOTE = ("ETFs are counted with the taxes of shares, which are higher than their own, so the "
             "real charges are not more.")  # fmt: skip
SAVE_AS = Field("", max_length=60, description="Only for a workflow: name of the plan to save")


class BuildInput(Given):
    portfolio: str = WHICH
    from_nothing: bool = Field(False, description="Tick to start with money only")
    new_money: Amount = Field(Decimal(0), description="Money that you add")
    words: str = Field(
        "", max_length=wishes.MOST_WORDS,
        description="Your limits in your own words. You confirm the list before anything is built",
    )  # fmt: skip
    limits: Limits = Field(
        [], description="Or exact limits, in percent of everything. Left empty, the saved ones"
    )  # fmt: skip
    shares: Annotated[list[Symbol], Field(max_length=50)] = Field(
        [], description="Other shares or ETFs that may be bought, one on each line"
    )
    keep: Annotated[list[Symbol], Field(max_length=300)] = Field(
        [], description="Shares that must stay as they are, one on each line"
    )
    targets: Targets = Field([], description="Wished shares; empty for the saved ones")
    goal: plans.Goal | None = Field(
        None, description="What counts most. Left out: your wished shares if there are any, else "
        "the least change, else an even spread"
    )  # fmt: skip
    cash_left: Percent | None = Field(
        None, description="Most cash to leave, in percent. Left out: no more than now"
    )
    count_unknown: bool = Field(
        False, description="Tick to count funds and unknown rows as if all of it were in the group"
    )
    broker: Broker | None = BROKER
    rates: TypedRates | None = RATES
    market: Market = MARKET
    save_as: str = SAVE_AS


@capability(
    id="portfolio.build", service=BUILDER, title="Build a portfolio to your limits",
    does="A plan in whole shares within your limits, after charges, with two real alternatives",
    items=("X-DIV-07", "X-WF-01", "X-AT-016", "N-41"), private=True, **FEATURE,
    example={"portfolio": "Main", "shares": ["ITC", "SUNPHARMA"],
             "limits": [{"what": "group", "name": "banks", "most": 20}]},
    remade=HOLDS_SAVED_LIMITS,
)  # fmt: skip
def build(ctx: Context, given: BuildInput) -> Answer:
    said, asked = _limits(ctx, given)
    book = start(ctx, given.portfolio, given.from_nothing, given.new_money, given.shares,
                 given.market, tuple(asked), [*given.keep, *symbols(given.targets)])  # fmt: skip
    wanted = tuple(asked or book.limits)
    aimed = given.targets or book.targets or given.goal
    if not wanted and not aimed and saved(ctx, given.market) is None:
        raise CannotDo("enter a limit, a goal or wished shares", "no_limits")
    wish = plans.Wish(
        limits=wanted, targets=tuple(given.targets or book.targets), goal=given.goal,
        cash_left=given.cash_left, count_unknown=given.count_unknown, keep=frozenset(given.keep),
        new_money=given.new_money,
    )  # fmt: skip
    return named(ctx, propose(ctx, book, wish, given.broker, given.rates, said), given.save_as)


def named(ctx: Context, made: Answer, name: str) -> Answer:
    """With the version that a saved plan of this name would replace, so that a later change of
    it is noticed before anything is saved."""
    if not name or "draft" not in made.data:
        return made
    with ctx.space() as conn:
        now = store.newest(conn, name)
    if now and now["kind"] == "saved" and not now["content"].get("plan"):
        raise CannotDo(f"{name} holds what you own. Save the plan under another name", "real")
    replaces = {"replaces": now["version"] if now else 0}
    draft = {"draft": sealed(ctx, name, Draft.model_validate(made.data["draft"]))}
    return made.model_copy(update={"data": made.data | replaces | draft})


def _limits(ctx: Context, given: BuildInput) -> tuple[list[Table], Limits]:
    """Typed limits are the person's own. Limits read from words are shown and confirmed first."""
    if not given.words:
        return [], given.limits
    if given.limits:
        raise CannotDo("write your limits in words or enter them exactly, not both")
    made = wishes.read(ctx, given.words)
    if not made.limits:
        raise CannotDo("no limit was found in these words. Name a number, such as: at most 20% in "
                       "banks", "no_limits")  # fmt: skip
    listed = "; ".join(limits.label(x) for x in made.limits)
    lost = [*(text for text, _ in made.refused), *made.left_over]
    more = f" Not used from your words: {'; '.join(lost)}." if lost else ""
    about = {"name": given.portfolio or "Main", "words": given.words,
             "limits": [x.model_dump(mode="json") for x in made.limits]}  # fmt: skip
    yes(ctx, "portfolio.limits", about, f"Build with these limits: {listed}?{more}")
    return wishes.tables(made), made.limits


def start(
    ctx: Context, portfolio: str, from_nothing: bool, money: Decimal, shares: list[str],
    market: Market, limits: Limits = (), typed: Iterable[str] = (),
) -> Book:  # fmt: skip
    """`typed` are the shares to keep and the wished ones, which are compared by their names."""
    if not from_nothing:
        book = load(ctx, portfolio, shares, limits, typed=typed)
        return book.holding({}, book.cash + money, keep_empty=True)
    if not money or not shares:
        raise CannotDo("to start with money only, enter the money and the shares that may be "
                       "bought")  # fmt: skip
    return nothing_held(ctx, market, money, shares, limits, typed)


def propose(
    ctx: Context, book: Book, wish: plans.Wish, broker: Broker | None, rates: TypedRates | None,
    said: list[Table] | None = None, headline: str = "",
) -> Answer:  # fmt: skip
    """Solves once, tests each plan, lets the other model argue, and shows it all. What the person
    saved as a limit holds in every plan, beside what was typed for this one."""
    rows: list[str] = []
    wish = replace(wish, limits=(*wish.limits, *(x for x in book.limits if x not in wish.limits)))
    # What is owned today: money that is added now is not part of it yet.
    owned = book.holding({}, book.cash - wish.new_money, keep_empty=True)
    owned = owned if owned.total else book

    def solve() -> dict:
        held = tariff(ctx, book.market, "delivery", broker, rates)
        risk = saved(ctx, book.market)
        capped = replace(wish, most_each=risk.account * risk.percent / 100) if risk else wish
        return {**plans.as_data(ctx, book, plans.build(ctx, book, capped, held), wish),
                "inside_now": _inside(ctx, owned, wish.limits, risk is not None),
                "notes": held.notes, "missing": held.missing,
                "counted": [f.model_dump() for f in held.facts]}  # fmt: skip

    ctx.progress("Trying to keep every limit in whole shares")
    done = ctx.step("plans", solve)
    rows += done.pop("notes")
    if not done.get("plans"):
        return _nothing(book, wish, done, said or [])
    ctx.progress("Testing the plans against the past")
    tested = [_tested(ctx, book, plan) for plan in done["plans"]]
    lines = _lines(book, wish, done, tested)
    against, more = opponent.argue(ctx, lines)
    return _shown(
        book, owned, wish, done, tested, [*(said or []), *against], [*rows, *more], headline
    )


def _inside(ctx: Context, owned: Book, wanted: Limits, risk: bool) -> bool:
    """Whether what is owned today keeps every limit there is. What is not known keeps nothing."""
    if not wanted and not risk:
        return False
    kept = all(c.status == "ok" for c in limits.check(owned, wanted))
    return kept and of_books(ctx, owned).state in ("", "kept")


def _nothing(book: Book, wish: plans.Wish, done: dict, said: list[Table]) -> Answer:
    if done["unproven"]:
        raise CannotDo(f"{done['unproven']}. Use fewer shares or a wider limit", "no_time")
    fixed = [[p.symbol or p.name, limits.two(book.percent(p.value)),
              p.why or ("you want it kept" if p.symbol in wish.keep
                        else "it cannot be traded in whole shares at a market price")]
             for p in book.positions if not p.tradable or p.symbol in wish.keep]  # fmt: skip
    return Answer(
        headline="No plan exists: these limits cannot be kept together. "
        + "; ".join(done["clash"]) + ".",
        facts=[Fact(label="Limits that clash", value=len(done["clash"])), *book.used],
        tables=[
            Table(title="Limits that clash", columns=["Limit"], rows=[[x] for x in done["clash"]]),
            *([Table(title="Not traded in a plan", columns=["Holding", "Share", "Why"],
                     units=["", "%", ""], rows=fixed)] if fixed else []), *said,
        ],
        notes=["Without any one of these limits a plan exists. Widen one of them, add other "
               "shares, or leave more cash.", *notes(book)],
        status="partial" if book.unsure else "ok", reason_code=book.unsure,
        market=book.market, as_of=book.as_of, data={"clash": done["clash"]},
    )  # fmt: skip


def _tested(ctx: Context, book: Book, plan: dict) -> dict:
    """The past on this plan. What cannot be measured is named, never left out."""
    prices = {p.symbol: str(p.price) for p in book.positions if p.live and not p.why}
    held, found = plans.holdings_of(plan, prices), {"gaps": []}
    if not held:
        return {"gaps": ["it holds nothing that has a market price"]}
    for name, capability_id, more in (
        ("moves", "risk.moves", {"index": INDEX[book.market]}),
        ("crisis", "risk.crisis_replay", {"crisis": "2020"}),
    ):
        try:
            answer = ctx.call(capability_id, holdings=held, market=book.market, **more)
        except (DataGap, CannotDo) as gap:
            found["gaps"].append(gap.reason)
            continue
        found[name] = answer.data
    return found


def _lines(book: Book, wish: plans.Wish, done: dict, tested: list[dict]) -> list[Line]:
    """What the opposing model may see: fixed words and states, no amount and no name."""
    plan = done["plans"][0]
    made = [Line(f"Goal: {plan['said']}"),
            Line("Prices: the last closing price of one day"),
            Line("Risk: price changes of the past two years at most")]  # fmt: skip
    for limit, found in zip(wish.limits, plan["limits"], strict=True):
        # The name of a share would tell what is held. A group name is the person's own wish.
        about = "one share" if limit.what == "symbol" else limits.label(limit)
        if limit.what == "group" and groups.find(limit.name).name not in groups.KNOWN:
            about = "one group"
        made.append(Line(f"Limit on {about}", found["status"]))
    made += [
        Line("Rows that could not be matched", "some" if book.lost else "none"),
        Line("Funds whose contents are not known",
             "some" if any(p.kind in groups.CLOSED and not p.why for p in book.positions)
             else "none"),
        Line("Volatility and a bad day", "measured" if "moves" in tested[0] else "not known"),
        Line("A replay of the great fall of the pandemic",
             "measured" if "crisis" in tested[0] else "not known"),
        Line("How much the answer moves with other prices",
             "measured" if done.get("wobble") else "not known"),
        Line("Income tax on sales", "not counted"),
    ]  # fmt: skip
    return made


def _state(plan: dict, open_: int) -> str:
    """The end of the headline. "Every limit" only when no other is saved elsewhere."""
    account = plan["account_limit"]
    if account == "broken":
        return BREAKS
    if open_:
        return f"Limits not verified: {open_}"
    if account:
        return "It keeps the limits that were checked"
    return "It keeps every limit" if plan["limits"] else "You have set no limits"


def _breaks(name: str) -> str:
    return f"{name}: {BREAKS[0].lower()}{BREAKS[1:]}."


def _shown(
    book: Book, owned: Book, wish: plans.Wish, done: dict, tested: list[dict], extra: list[Table],
    said: list[str], headline: str,
) -> Answer:  # fmt: skip
    found, money = done["plans"], MONEY[book.market]
    first = found[0]
    open_ = sum(c["status"] == "not verified" for c in first["limits"])
    open_ += first["account_limit"] == "not verified"
    partial = book.unsure or ("not_verified" if open_ else "") or (
        "charges_missing" if done["missing"] else "")  # fmt: skip
    return Answer(
        headline=headline or _headline(done["inside_now"], first, len(found) - 1, open_),
        facts=[
            Fact(label="Value today", value=limits.two(owned.total), unit=money),
            *([Fact(label="Money added", value=limits.two(wish.new_money), unit=money)]
              if wish.new_money else []),
            Fact(label="Orders in the plan", value=len(first["orders"])),
            Fact(label="Bought and sold", value=limits.two(Decimal(first["turnover"])), unit=money),
            Fact(label="Charges of the plan", value=limits.two(Decimal(first["charges"])),
                 unit=money, how="every order at the last price, by the dated rule book"),
            Fact(label="Cash after it", value=limits.two(Decimal(first["draft"]["cash"])),
                 unit=money),
            Fact(label="Limits not verified", value=open_),
            Fact(label="Nothing better exists", value=first["proven"],
                 how="proved by the solver for the goal of this plan"),
            *([] if first["proven"] else [
                Fact(label="At most this much better", value=first["gap"],
                     unit="" if first["goal"] == "fewest_orders" else money)]),
            Fact(label="Real alternatives", value=len(found) - 1), *book.used,
            *(Fact.model_validate(f) for f in done.get("counted", ())),
            Fact(label="Income tax on sales", value="not counted"),
        ],
        tables=[_orders(found[0], money), _side_by_side(book, found, tested, money),
                _shares(owned, found, done.get("wobble")), *_limit_tables(found),
                *(_orders(p, money, n) for p, n in zip(found[1:], NAMES[1:], strict=False)),
                *limits.meanings(book, wish.limits), *extra, *look_table(book)],
        notes=[
            "This is a proposal by your own rules. Nothing was ordered or saved.",
            *first["account"],
            *(_breaks(name) for name, plan in zip(NAMES[1:], found[1:], strict=False)
              if plan["account_limit"] == "broken"),
            f"Extra limit used: {done['cash_rule']}.",
            "Income tax on sales is not counted.",
            *(["Limits count what is not known as if all of it were in the group."]
              if wish.count_unknown else []),
            *([FUND_NOTE] if any(p.kind == "etf" and p.live for p in book.positions) else []),
            *said, *(f"Not shown: {x}." for x in done["left_out"]),
            *([f"Only {len(found) - 1} alternatives really differ from the plan."]
              if len(found) < 3 else []),
            *dict.fromkeys(f"Not measured: {g}." for t in tested for g in t["gaps"]),
            f"Prices are {AS_TRADED}.", *notes(book),
        ],
        output_class="security_opinion", status="partial" if partial else "ok",
        reason_code=partial, market=book.market, as_of=book.as_of,
        data={**done, "tested": tested, "draft": first["draft"],
              "names": list(NAMES[: len(found)])},
    )  # fmt: skip


def _headline(inside: bool, first: dict, others: int, open_: int) -> str:
    orders, state = len(first["orders"]), _state(first, open_)
    if not inside:
        return f"A plan is ready. Orders: {orders}. Alternatives: {others}. {state}."
    said = (f"This plan has {orders} orders. Alternatives: {others}." if orders
            else "Nothing needs to be bought or sold.")  # fmt: skip
    # What was not compared is not called kept.
    more = "" if state == "It keeps every limit" else f" {state}."
    return f"You are inside your limits. {said}{more}"


def _orders(plan: dict, money: str, name: str = NAMES[0]) -> Table:
    return Table(
        title=f"{name}: what it would buy and sell",
        columns=["Symbol", "Side", "Shares", "Price", "Value", "Charges"],
        units=["", "", "shares", money, money, money],
        rows=[[o["symbol"], o["side"], o["quantity"], *(limits.two(Decimal(o[k]))
                                                        for k in ("price", "value", "charges"))]
              for o in plan["orders"]],
    )  # fmt: skip


def _side_by_side(book: Book, found: list[dict], tested: list[dict], money: str) -> Table:
    def of(test: dict, part: str, *path: str) -> float | None:
        value = test.get(part)
        for step in path:
            value = value.get(step) if isinstance(value, dict) else None
        return value

    def percent(value: float | None) -> float | None:
        return None if value is None else round(100 * value, 2)

    def crisis(test: dict) -> float | None:
        replays = of(test, "crisis", "replays") or []
        return round(replays[0]["with_stand_in"] or replays[0]["loss"], 2) if replays else None

    def bad_day(test: dict) -> float | None:
        lost = of(test, "moves", "var")
        return None if lost is None else round(lost, 2)

    return Table(
        title="Side by side",
        columns=["Plan", "Goal", "Orders", "Bought and sold", "Charges", "Volatility in a year",
                 "Loss on a bad day", "Loss in a fall as in 2020", "Nothing better exists"],
        units=["", "", "", money, money, "%", money, money, ""],
        rows=[[name, p["said"], len(p["orders"]), limits.two(Decimal(p["turnover"])),
               limits.two(Decimal(p["charges"])), percent(of(t, "moves", "volatility")),
               bad_day(t), crisis(t), p["proven"]]
              for name, p, t in zip(NAMES, found, tested, strict=False)],
    )  # fmt: skip


def _shares(book: Book, found: list[dict], wobble: dict | None) -> Table:
    """Percent of everything now, in each plan, and how far the answer moves."""
    keys = [p.key for p in sorted(book.positions, key=lambda p: -(p.value or ZERO))]
    named = {p.key: p.symbol or p.name for p in book.positions} | {plans.CASH: "cash"}
    now = {p.key: book.percent(p.value) for p in book.positions} | {
        plans.CASH: book.percent(book.cash)
    }
    low, high = (wobble or {}).get("low", {}), (wobble or {}).get("high", {})
    rows = []
    for key in [*keys, plans.CASH]:
        parts = [limits.two(Decimal(p["shares"].get(key) or 0)) for p in found]
        range_ = [round(x[key], 1) if key in x else None for x in (low, high)]
        rows.append([named[key], limits.two(now[key]), *parts, *range_])
    columns = ["Holding", "Now", *NAMES[: len(found)], "Lowest in other pasts",
               "Highest in other pasts"]  # fmt: skip
    return Table(title="Shares of the money", columns=columns, rows=rows,
                 units=["", *["%"] * (len(columns) - 1)])  # fmt: skip


def _limit_tables(found: list[dict]) -> list[Table]:
    rows: dict[bool, list[list]] = {False: [], True: []}
    for name, plan in zip(NAMES, found, strict=False):
        for c in plan["limits"]:
            known, worst = (None if c[k] is None else limits.two(Decimal(c[k]))
                            for k in ("known", "worst"))  # fmt: skip
            rows[c["counts"]].append([name, c["label"], c["status"], known, worst, c["why"]])
    made = [
        Table(title="Limits after rounding and charges", rows=rows[False],
              columns=["Plan", "Limit", "State", "Known part", "Largest possible part", "Why"],
              units=["", "", "", "%", "%", ""]),
        Table(title="Limits on the number of holdings", rows=rows[True],
              columns=["Plan", "Limit", "State", "Known number", "Largest possible number", "Why"],
              units=["", "", "", "holdings", "holdings", ""]),
    ]  # fmt: skip
    return [t for t in made if t.rows]


# Saving a plan


class SavePlanInput(Given):
    run: UUID = Field(
        description="Id of the run that built the plan. The page of a plan fills it in by a link"
    )
    plan: int = Field(1, ge=1, le=3, description="1 for the plan, 2 or 3 for an alternative")
    name: Name = Field("Plan", description="Name to save it under, beside your holdings")


@capability(
    id="portfolio.save_plan", service=BUILDER, title="Save a built plan",
    does="Saves one plan of an earlier run as a portfolio of its own, after your yes",
    items=("X-AT-016",), private=True, writes=True, keeps_rights=True, **FEATURE,
    example={"run": "00000000-0000-0000-0000-000000000000", "plan": 1, "name": "Plan"},
)  # fmt: skip
def save_plan(ctx: Context, given: SavePlanInput) -> Answer:
    with ctx.space() as conn:
        row = conn.execute(
            "SELECT result FROM runs WHERE id = %s AND status = 'done' AND ref LIKE 'portfolio.%%'",
            (given.run,),
        ).fetchone()
    found = (((row or {}).get("result") or {}).get("payload") or {}).get("data", {}).get("plans")
    if not found:
        raise CannotDo("there is no built plan in this run", "no_plan")
    if given.plan > len(found):
        raise CannotDo(f"this run has only {len(found)} plans", "no_plan")
    chosen = found[given.plan - 1]
    made = Draft.model_validate(chosen["draft"])
    ctx.take_over(made.sources, [])
    changed = _changed(ctx, row["result"]["payload"]["data"].get("built_from", {}))
    above = _breaks(given.name) if chosen.get("account_limit") == "broken" else ""
    warnings = [w for w in (changed, above) if w]
    answer = keep(ctx, given.name, made, warning=" ".join(warnings))
    more = {"status": "partial",
            "reason_code": answer.reason_code or "holdings_changed"} if changed else {}  # fmt: skip
    return answer.model_copy(update={"output_class": "security_opinion",
                                     "notes": [*warnings, *answer.notes], **more})  # fmt: skip


def _changed(ctx: Context, then: dict[str, int]) -> str:
    """A plan fits only the holdings it was built from. Looked at once, before anything is saved."""

    def look() -> list[str]:
        with ctx.space() as conn:
            now = {r["name"]: r["version"] for r in store.current(conn)}
        return sorted(name for name, version in then.items() if now.get(name) != version)

    if not (names := ctx.step("still the same", look)):
        return ""
    return (f"{', '.join(names)} changed after this plan was built, so its orders may no longer "
            "fit. Build the plan again.")  # fmt: skip
