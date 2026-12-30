"""A public issue against others: demand, price, use of the money, and how past ones did.

It gives no advice to apply. Each part stands alone, because no weighting of them was ever tested.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from statistics import median

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import valuation
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.priced import corrected_only
from finbuzz.services.research import issues, reports, value
from finbuzz.services.research.common import SERVICE
from finbuzz.services.research.issues import day_of, number, read
from finbuzz.services.research.offer import PEER, USE
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

AFTER = {"the first day": 0, "a month": 21, "half a year": 126, "a year": 252}
"""Trading days after the listing day."""
FEW, MOST = 5, 60
"""Fewer give no middle value. Of more, those of the nearest size are taken."""
INDEX = "NIFTY50"


class ScoreInput(Given):
    issue: str = Field(min_length=2, max_length=120, description="Company or symbol of the issue")
    peers: list[Symbol] = Field(
        [], max_length=10, description="Similar companies on the exchange, three or more"
    )
    known_on: date | None = Field(None, description="As it stood on this day. Empty: today")


@capability(
    id="research.issue_score", service=SERVICE, title="IPO scorecard", private=True, slow=True,
    does="Holds a public issue against others: times subscribed, price on profit against similar "
    "companies, who gets the money, and how past issues of its size did afterwards",
    items=("N-37",), example={"issue": "Alpha Pumps Limited", "peers": ["KSB", "SHAKTIPUMP"]},
)  # fmt: skip
def issue_score(ctx: Context, given: ScoreInput) -> Answer:
    issue = issues.find(ctx, given.issue, given.known_on)
    day = given.known_on or local_day("IN")
    issues.cited(ctx, [issue])
    said, tables, facts, lost = [], [], [], []
    for part in (_demand, _price, _money, _past):
        try:
            head, more, shown = part(ctx, given, issue, day)
        except (CannotDo, DataGap) as reason:
            lost.append(str(getattr(reason, "reason", reason)))
            continue
        said.append(head)
        facts += more
        tables += shown
    tables.append(Table(
        title="Every figure and where it stands", columns=["What", "Value", "Where", "Known since"],
        rows=[[issues.title(k), read(k, f["value"]), f["place"], f["known_on"]]
              for k, f in issue["facts"].items()],
    ))  # fmt: skip
    if not said:
        raise DataGap("nothing_known", f"nothing can be compared yet: {'; '.join(lost)}")
    return Answer(
        headline=" ".join(said) + (f" Not known: {'; '.join(lost)}." if lost else ""),
        facts=facts, tables=tables,
        notes=["This is no advice to apply or not. How past issues did says little about one of "
               "them, and nobody tested whether these four parts foretell anything."],
        output_class="security_opinion", as_of=day,
        status="partial" if lost else "ok", reason_code="parts_missing" if lost else "",
        data={"issue": issue["company"], "missing": lost,
              "facts": {f.label: f.value for f in facts}},
    )  # fmt: skip


def _demand(ctx: Context, given: ScoreInput, issue: dict, day: date) -> tuple:
    whole = issue["facts"].get("times")
    if not whole:
        raise DataGap("no_times", "how often it is subscribed")
    times, on = float(whole["value"]), whole["known_on"]
    opens, closes = day_of(issue, "opens"), day_of(issue, "closes")
    if opens and on < opens:
        raise CannotDo(f"demand, as the figure you saved is of {on:%d %b %Y} and the issue opens "
                       f"on {opens:%d %b %Y}")  # fmt: skip
    still = " and it is still open" if closes and on <= closes else ""
    parts = [[issues.title(w), number(issue, w)] for w in issues.TIMES if w in issue["facts"]]
    past = [t for i in _others(ctx, issue, day) if (t := number(i, "times")) is not None]
    more = [Fact(label="Times subscribed", value=times, unit="times", how=f"on {on:%d %b %Y}")]
    if len(past) >= FEW:
        less = 100 * sum(t < times for t in past) / len(past)
        more.append(Fact(label="Past issues with less demand", value=round(less, 1), unit="%",
                         how=f"of {len(past)} saved ones"))  # fmt: skip
    return (f"It was subscribed {show(times)} times on {on:%d %b %Y}{still}.", more,
            [Table(title="Demand", columns=["By whom", "Times"], rows=parts)])  # fmt: skip


def _price(ctx: Context, given: ScoreInput, issue: dict, day: date) -> tuple:
    price = number(issue, "price") or number(issue, "price_high")
    eps = number(issue, "eps")
    if price is None or eps is None:
        raise DataGap("no_price", "its price on profit, as the price or the profit is missing")
    if eps <= 0:
        raise DataGap("a_loss", "its price on profit, as it made a loss")
    own = price / eps
    rows = [[k.removeprefix(PEER), float(f["value"]), f["place"]]
            for k, f in issue["facts"].items() if k.startswith(PEER)]  # fmt: skip
    gone = []
    for symbol in given.peers:
        asked = reports.CompanyInput(symbol=symbol, known_on=day)
        try:
            peer = value.company(ctx, asked)
            if peer.held.old:
                raise CannotDo("its newest report is old")
            rows.append(
                [symbol, round(value.ratios(peer)["pe"], 1), f"price of {peer.day:%d %b %Y}"]
            )
        except KeyError:
            gone.append(f"{symbol}: it made no profit")
        except (DataGap, CannotDo) as reason:
            gone.append(f"{symbol}: {getattr(reason, 'reason', reason)}")
    more = [Fact(label="Price on profit", value=round(own, 1), unit="times",
                 how="upper end of the band by the profit for one share")]  # fmt: skip
    tables = [Table(title="Similar companies", columns=["Company", "Price on profit", "Where"],
                    rows=[[issue["company"], round(own, 1), "this issue"], *rows])]  # fmt: skip
    if gone:
        tables.append(Table(title="Not compared", columns=["Company and why"],
                            rows=[[g] for g in gone]))  # fmt: skip
    head = f"It costs {show(round(own, 1))} times its yearly profit"
    if len(rows) < 3:
        return f"{head}; fewer than three similar companies are known.", more, tables
    middle = valuation.middle_half([r[1] for r in rows])[1]
    more.append(Fact(label="Middle of the similar companies", value=round(middle, 1), unit="times"))
    return f"{head}, similar companies {show(round(middle, 1))} times.", more, tables


def _money(ctx: Context, given: ScoreInput, issue: dict, day: date) -> tuple:
    fresh, sale = number(issue, "fresh"), number(issue, "sale")
    uses = [(k.removeprefix(USE), float(f["value"]), f["place"])
            for k, f in issue["facts"].items() if k.startswith(USE)]  # fmt: skip
    if fresh is None or sale is None or not fresh + sale:
        raise DataGap("no_split", "who gets the money, as the new or the old shares are missing")
    out = 100 * sale / (fresh + sale)
    more = [Fact(label="Goes to owners who sell", value=round(out, 1), unit="%",
                 how="offer for sale by the whole issue")]  # fmt: skip
    tables = []
    if uses:
        whole = sum(v for _, v, _ in uses)
        left = number(issue, "uses_open")
        tables.append(Table(
            title="What the company does with its part"
            + (", as far as the document gives the amounts" if left is not None else ""),
            columns=["Use", "Crore of rupees", "Part %", "Where"],
            rows=[[n, round(v / issues.CRORE, 2), round(100 * v / whole, 1), at]
                  for n, v, at in sorted(uses, key=lambda u: -u[1])],
        ))  # fmt: skip
    return f"{show(round(out, 1))}% of the money goes to owners who sell.", more, tables


# How past issues did


def _others(ctx: Context, issue: dict, day: date) -> list[dict]:
    """Those listed before this one opened, so that nothing of later days is in the comparison."""
    before = min(day_of(issue, "opens") or day, day)
    return [i for i in issues.held(ctx, before) if i["id"] != issue["id"]
            and (d := day_of(i, "lists")) and d < before]  # fmt: skip


def _past(ctx: Context, given: ScoreInput, issue: dict, day: date) -> tuple:
    others = [i for i in _others(ctx, issue, day) if i["symbol"] and number(i, "price")]
    if issue["board"]:
        others = [i for i in others if i["board"] in ("", issue["board"])]
    if len(others) < FEW:
        raise DataGap("few_past", f"how past issues did: only {len(others)} are saved with symbol "
                      "and price. Paste a list with Save past public issues")  # fmt: skip
    own, near = issues.size(issue), others
    if own:
        near = [i for i in others if (s := issues.size(i)) and own / 2 <= s <= own * 2]
    alike = bool(own) and len(near) >= FEW
    near = sorted(near if alike else others, key=lambda i: day_of(i, "lists"), reverse=True)[:MOST]
    before = min(day_of(issue, "opens") or day, day)
    came, gone = _came(ctx, near, before)
    rows, first = [], None
    for name, n in AFTER.items():
        done = [c for c in came if n in c]
        if len(done) < FEW:
            rows.append([f"After {name}", len(done), *[None] * 5])
            continue
        own_way = sorted(c[n][0] for c in done)
        low, middle, high = valuation.middle_half(own_way)
        ahead = [a - b for a, b in (c[n] for c in done) if b is not None]
        rows.append([f"After {name}", len(done), round(middle, 1), round(low, 1), round(high, 1),
                     round(100 * sum(x < 0 for x in own_way) / len(done), 1),
                     round(median(ahead), 1) if len(ahead) >= FEW else None])  # fmt: skip
        first = first or (name, middle, len(done))
        if name == "a year":
            first = (name, middle, len(done))
    kind = "of about its size" if alike else "of any size"
    if first is None:
        raise DataGap("no_prices", f"how past issues did: only {len(came)} of {len(near)} have "
                      "prices from their listing day on")  # fmt: skip
    whole = all(i["facts"]["price"]["place"].endswith(issues.WHOLE) for i in near)
    tables = [Table(
        title=f"Past issues {kind}, against their issue price",
        columns=["When", "Issues", "Middle %", "Lower quarter %", "Upper quarter %",
                 "Below the issue price %", "Middle against the Nifty 50 %"], rows=rows,
    )]  # fmt: skip
    if gone:
        tables.append(Table(title="Past issues with missing prices", columns=["Company", "Why"],
                            rows=gone))  # fmt: skip
    way = "above" if first[1] >= 0 else "below"
    head = (
        f"{first[2]} past issues {kind} stood in the middle {show(round(abs(first[1]), 1))}% {way} "
        f"their issue price after {first[0]}."
    )
    if gone or not whole:
        head += " Some past issues are missing, so this may look too good."
    return head, [], tables


def _came(ctx: Context, near: Sequence[dict], day: date) -> tuple[list[dict], list[list]]:
    """For each issue the result in percent after so many trading days, and that of the index."""
    ctx.progress("Getting the prices of past issues")
    symbols = [i["symbol"] for i in near]
    start = min(day_of(i, "lists") for i in near)
    raw, no_raw = ctx.data.many_bars(symbols, start, day, adjusted=False, known_on=day)
    even, no_even = corrected_only(*ctx.data.many_bars(symbols, start, day, known_on=day))
    try:
        index = ctx.data.bars(INDEX, start - timedelta(10), day, known_on=day).rows
    except DataGap:
        index = ()
    came, gone = [], []
    for i in near:
        symbol, listed, price = i["symbol"], day_of(i, "lists"), number(i, "price")
        if gap := no_raw.get(symbol) or no_even.get(symbol):
            gone.append([i["company"], gap.reason])
            continue
        first = next((r for r in raw[symbol].rows if r.day >= listed), None)
        rows = [r for r in even[symbol].rows if r.day >= listed]
        if first is None or not rows or first.day != listed or rows[0].day != listed:
            gone.append([i["company"], f"no price on its listing day, {listed:%d %b %Y}"])
            continue
        base = next((r.close for r in reversed(index) if r.day < listed), None)
        then = {r.day: r.close for r in index}
        found = {}
        for n in AFTER.values():
            if n < len(rows):
                worth = first.close * rows[n].close / rows[0].close
                market = then.get(rows[n].day)
                found[n] = (100 * (worth / price - 1),
                            100 * (market / base - 1) if base and market else None)  # fmt: skip
        came.append(found)
        if rows[-1].day < day - timedelta(30):
            gone.append([i["company"], f"its prices end on {rows[-1].day:%d %b %Y}"])
    return came, gone
