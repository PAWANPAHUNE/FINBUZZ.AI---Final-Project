"""A regular look at the dividend shares you hold: which ones need your attention."""

from __future__ import annotations

from uuid import UUID

from finbuzz.data.contracts import DataGap
from finbuzz.finance import dividends as dv
from finbuzz.services import held
from finbuzz.services.held import HOLDINGS
from finbuzz.services.income import warnings
from finbuzz.services.income.judge import NO_BALANCE, payout
from finbuzz.services.income.paper import (
    MOST,
    SERVICE,
    SPECIALS,
    SPECIALS_HELP,
    Paper,
    read_many,
)  # fmt: skip
from finbuzz.services.income.warnings import FINE, LOOK, OPEN, RULES, WATCH, Found, Known
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import MARKET, Market
from finbuzz.services.rows import lines
from finbuzz.services.saving import local_day

NEWS_DAYS = 90
DO = {
    LOOK: "Buy no more until you have read its last report", WATCH: "Check it at its next results",
    OPEN: "Look up what is missing", FINE: "Nothing to do",
}  # fmt: skip


class ReviewInput(Given):
    holdings: HOLDINGS = held.typed()
    file: UUID | None = held.statement()
    market: Market = MARKET
    specials: SPECIALS = lines(SPECIALS_HELP)


@capability(
    id="income.review", service=SERVICE, title="Dividend review of what you hold",
    does="Six warnings for each dividend share you hold: a cut, weak cover, debt, red flags in "
    "the news, a shrinking business and a changed policy",
    items=("skill:kanchi-dividend-review-monitor", "X-AT-020"), private=True, slow=True,
    example={"holdings": "INFY, 100\nTCS, 20"},
)  # fmt: skip
def review(ctx: Context, given: ReviewInput) -> Answer:
    mine, notes = held.read(ctx, given.holdings, given.file)
    if len(mine) > MOST:
        raise CannotDo(f"{len(mine)} holdings are too many at once. Take at most {MOST}")
    day = local_day(given.market)
    papers, missing = read_many(ctx, [h.symbol for h in mine], given.market, day, given.specials)
    news, about_news = _news(ctx, list(papers))
    # A fund or a share that never paid is no dividend holding.
    payers = {s: p for s, p in papers.items() if p.paid is None or p.paid}
    found = {s: warnings.check(known(p, news)) for s, p in payers.items()}
    states = {s: warnings.worst(f) for s, f in found.items()}
    order = sorted(found, key=lambda s: (warnings.ORDER.index(states[s]), s))
    never = sorted(papers.keys() - payers.keys())
    odd = sorted({s for s, p in payers.items() if p.odd})
    blind = [s for s in order if any(f.state == OPEN for f in found[s])]
    counts = {state: sum(v == state for v in states.values()) for state in warnings.ORDER}
    return Answer(
        headline=_headline(counts, len(blind) + len(missing), odd),
        facts=[Fact(label=state.capitalize(), value=n) for state, n in counts.items()],
        tables=[
            Table(title="Your dividend shares", columns=["Symbol", "Result", "What to do", "Why"],
                  rows=[[s, states[s], DO[states[s]], _why(found[s], states[s])] for s in order]),
            Table(title="All six checks", columns=["Symbol", *RULES.values()],
                  rows=[[s, *(f.state for f in found[s])] for s in order]),
            Table(title="What was not checked", columns=["Symbol", "Check", "Why"],
                  rows=[[s, RULES[f.rule], f.why] for s in order for f in found[s]
                        if f.state == OPEN]),
            Table(title="No result for these", columns=["Symbol", "Why"],
                  rows=[[s, w] for s, w in sorted(missing.items())]),
        ],
        notes=[
            "The rules are those of an original skill for the United States: a fall of 1%, cover "
            "of the dividend by free cash, and the cover of interest below 2.5 times.",
            "Money spent on buybacks and what the company expects are not known here, so two "
            "signs are never seen.", about_news, *notes,
            *([f"{', '.join(never)} paid no dividend in the data and is left out."] if never
              else []),
            *([f"Payments of {', '.join(odd)} look special. Name them under specials if they are."]
              if odd else []),
            *dict.fromkeys(n for p in payers.values() for n in p.notes),
        ],
        data={"states": states, "missing": missing,
              "found": {s: [vars(f) for f in fs] for s, fs in found.items()}},
        status="partial" if missing or blind or odd else "ok",
        reason_code="not_all_known" if missing else "not_all_checked" if blind
        else "special_unclear" if odd else "",
        output_class="security_opinion", as_of=min([p.price_day for p in papers.values()],
                                                   default=day), market=given.market,
    )  # fmt: skip


def _headline(counts: dict[str, int], open_: int, odd: list[str]) -> str:
    text = f"{counts[LOOK]} of your dividend shares need a closer look and {counts[WATCH]} need "
    text += "watching."
    if open_:
        text += f" {open_} could not be checked fully."
    if odd:
        text += f" A payment of {', '.join(odd)} looks special and counts as a usual one here."
    return text


def _why(found: list[Found], state: str) -> str:
    return "; ".join(f.why for f in found if f.state == state) if state != FINE else ""


def _news(ctx: Context, symbols: list[str]) -> tuple[dict[str, tuple[str, ...]], str]:
    if not symbols:
        return {}, "No news was read."
    try:
        items = ctx.data.news(symbols, days=NEWS_DAYS)
    except DataGap as gap:
        return {}, f"No news was read: {gap.reason}."
    found: dict[str, tuple[str, ...]] = dict.fromkeys(symbols, ())
    for item in items:
        for symbol in set(item.symbols) & found.keys():
            found[symbol] += (item.title, item.text)
    return found, (f"Headlines of the last {NEWS_DAYS} days that were searched for fixed words: "
                   f"{len(items)}. A company's filings are not read.")  # fmt: skip


def known(paper: Paper, news: dict[str, tuple[str, ...]]) -> Known:
    """What the paper says, in the shape the rules need."""
    latest, before = _last_two(paper)
    yearly = list(paper.by_year().values())[-5:]
    margins = [_part(paper, "net_profit", "revenue", b) for b in (2, 1, 0)]
    covers = [_cover(paper, b) for b in range(len(paper.years) - 1, -1, -1)]
    debts = [_net_debt(paper, b) for b in (2, 1, 0)]
    interest = [_part(paper, "ebit", "interest_expense", b) for b in (1, 0)]
    swing = dv.swing(yearly)
    paid = paper.figure("dividends_paid")
    empty, lately = paper.empty_years(), paper.lately() if paper.paid else "fine"
    whole = len(yearly) >= 3 and not empty
    return Known(
        latest=latest, before=before, late=lately == "late", unclear=lately == "less",
        covers=tuple(c for c in covers if c is not None),
        free=payout(paper)["free_cash"], paid_out=None if paid is None else abs(paid),
        net_debt=() if None in debts else tuple(debts),  # type: ignore[arg-type]
        interest_cover=tuple(i for i in interest if i is not None),
        texts=news.get(paper.symbol), revenue_growth=_revenue(paper),
        margin_down=None if None in margins else margins[2] < min(margins[:2]),  # type: ignore
        stalled=None if len(yearly) < 2 else not dv.fell(yearly[-1], yearly[-2]),
        was_cut=lately == "cut" or dv.fell(yearly[-2], yearly[-1], dv.CUT) if whole else None,
        swings=None if swing is None or empty else swing > dv.MOST_SWING,
        frozen=abs(yearly[-1] / yearly[-2] - 1) <= 0.005 if whole else None,
        lower=whole and dv.fell(yearly[-2], yearly[-1]), empty=empty,
        special=any((paper.day - p.day).days <= 365 for p in paper.specials),
        no_balance="" if paper.group == "company" else NO_BALANCE[paper.group],
    )  # fmt: skip


def _last_two(paper: Paper) -> tuple[float | None, float | None]:
    """The two that differ most to the worse: the last 12 months and the 12 before, and two
    payments of a steady quarterly rhythm in the United States, else the last two whole years.
    An interim and a final dividend are different by nature."""
    paid, pairs = paper.paid or [], []
    lately = dv.lately(paid, paper.day)
    if lately.before and lately.state != "fine":
        pairs.append((lately.now, lately.before))
    if (dv.rhythm(paid) or 0) >= 4 and paper.known.market == "US":
        pairs.append((paid[-1].amount, paid[-2].amount))
    else:
        yearly = list(paper.by_year().values())
        pairs += [(yearly[-1], yearly[-2])] if len(yearly) >= 2 and yearly[-2] else []
    if not pairs:
        return None, None
    now, before = min(pairs, key=lambda p: p[0] / p[1])
    return float(now), float(before)


def _cover(paper: Paper, back: int) -> float | None:
    out = payout(paper, back)
    paid = paper.figure("dividends_paid", back)
    if out["free_cash"] is None or paid is None:
        return None
    return abs(paid) / out["free_cash"] if out["free_cash"] > 0 else float("inf") if paid else 0.0


def _part(paper: Paper, above: str, below: str, back: int) -> float | None:
    a, b = paper.figure(above, back), paper.figure(below, back)
    return None if a is None or not b else a / abs(b)


def _net_debt(paper: Paper, back: int) -> float | None:
    debt, cash = paper.figure("total_debt", back), paper.figure("cash", back)
    return None if debt is None or cash is None else debt - cash


def _revenue(paper: Paper) -> float | None:
    """Growth over all the years there are, at least three of them."""
    held_ = [v for b in range(len(paper.years)) if (v := paper.figure("revenue", b)) is not None]
    if len(held_) < 3 or min(held_[0], held_[-1]) <= 0:
        return None
    return dv.growth(held_[-1], held_[0], len(held_) - 1)
