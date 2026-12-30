"""Reads the packet NSE publishes after each trading day, with the lists that belong to it: company
notices, board meetings, corporate actions, large deals, warnings and market values.

The packet names a day and no time. A notice therefore counts from the last moment of its day: a
look at the past sees it late rather than too early.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from datetime import date, datetime, time
from typing import NamedTuple

from finbuzz.data import nse_formats
from finbuzz.data.found import EventRow, FigureRow, Found, InstrumentRow, NewsRow
from finbuzz.data.nse_formats import Row, day_of, form, number, refuse, some
from finbuzz.data.order import INDIA

DEAL = "large_deal"
_HEAD = re.compile(r"^COMPANY NAME\s+SYMBOL\s*:\s*(ANNOUNCEMENTS|BM DATE\s*:\s*BM PURPOSE)")
_NAMED = re.compile(r"^(\S.*?) ([A-Z0-9][A-Z0-9&\-]*) : (.*)$")
_MEETING = re.compile(r"^(\d{1,2}-[A-Z]{3}-\d{4}) : (.*)$", re.IGNORECASE)
_FORM = re.compile(r"-XBRL(?=\s|$)")
USUAL = 3
_QUOTED = re.compile(r"regarding\s+['\"\u201c](.{5,160}?)['\"\u201d]")
_VALUE = "declaration of nav"
"""ETFs report their value each day. That is a price and no news."""
_PURPOSE = re.compile(
    r"^((?:Financial Results|Dividend|Bonus|Stock Split|Buyback|Fund Raising|Other business matters"
    r"|Voluntary Delisting|Scheme of Arrangement|[A-Z][a-z]+(?: [A-Z]?[a-z]+){0,3})"
    r"(?:/(?:[A-Z][a-z]+(?: (?:[a-z]+|Results|Raising|Split))*))*)(?=\s|$)"
)


def read(text: str, name: str, saved_on: date) -> tuple[str, Found]:
    """The one reader of every saved file, whoever saved it."""
    lines = text.lstrip("\ufeff").splitlines()
    head = _HEAD.match(lines[0]) if lines else None
    if head and head[1].startswith("BM"):
        return "board meetings", _meetings(_items(lines[1:]), saved_on)
    if head:
        return "announcements", _notices(_items(lines[1:]), saved_on)
    return nse_formats.read(text, name, saved_on)


def _items(lines: list[str]) -> list[tuple[str, str, str]]:
    """Company, symbol, words. A line that names no company goes on with the one before."""
    found: list[list[str]] = []
    for line in lines:
        if match := _NAMED.match(line):
            found.append([match[1].strip(), match[2], match[3].strip()])
        elif found and line.strip():
            found[-1][2] += " " + line.strip()
    return [(c, s, t) for c, s, t in found]


def last_moment(day: date) -> datetime:
    return datetime.combine(day, time(23, 59, 59), INDIA)


def _notices(items: list[tuple[str, str, str]], day: date) -> Found:
    held: dict[tuple[str, str, str], NewsRow] = {}
    forms = []
    read_all = [(company, symbol, *_subject(company, symbol, words))
                for company, symbol, words in items]  # fmt: skip
    usual = Counter(subject for _, _, subject, _, _ in read_all)
    known = sorted((s for s, count in usual.items() if count >= USUAL), key=len, reverse=True)
    for company, symbol, subject, text, is_form in read_all:
        # Some notices run on from the subject without a sign. The others show where it ends.
        if start := next((k for k in known if subject.startswith(f"{k} ")), ""):
            subject, text = start, f"{subject[len(start) :]} {text}".strip()
        if subject.lower() == _VALUE:
            continue
        # "Updates" alone says nothing. Many texts quote what they are about.
        about = _QUOTED.search(text)
        title = f"{company}: {subject}" + (f": {about[1].strip(' .')}" if about else "")
        code = hashlib.sha256(f"{title}\n{text}".encode()).hexdigest()[:20]
        row = NewsRow(
            id=f"notice:{day:%Y%m%d}:{symbol}:{code}", title=title, text=text, link="",
            published_at=last_moment(day), timed=False, symbols=(symbol,), kind="announcement",
            publisher="NSE",
        )  # fmt: skip
        if is_form:
            forms.append(((symbol, subject), row))
        else:
            held[symbol, subject, text] = row
    # The form for computers says again what the notice says, unless it stands alone.
    told = {(symbol, subject) for symbol, subject, _ in held}
    alone = {key: row for key, row in forms if key not in told}
    return Found(news=some([*held.values(), *alone.values()], "notices"))


def _subject(company: str, symbol: str, words: str) -> tuple[str, str, bool]:
    """("Agreements MUKANDLTD : Mukand Limited has ...") -> what it is about, and what it says."""
    if parts := re.match(rf"^(.*?)\s*{re.escape(symbol)}\s*:\s*(.*)$", words):
        return parts[1].strip() or "Notice", parts[2], False
    if parts := _FORM.search(words):
        return words[: parts.start()].strip(), words[parts.end() :].strip(), True
    at = words.lower().find(company.lower())
    if at > 0:
        return words[:at].strip(), words[at:], False
    return words[:80].strip(), words, False


def _meetings(items: list[tuple[str, str, str]], day: date) -> Found:
    events = []
    for _, symbol, words in items:
        match = _MEETING.match(words)
        if not match:
            continue
        purpose = _PURPOSE.match(match[2])
        title = purpose[1] if purpose else match[2][:80]
        events.append(EventRow(
            market="IN", day=day_of(match[1]), symbol=symbol, known_on=day, title=title,
            kind="results" if "result" in title.lower() else "board_meeting",
            detail=match[2][len(title):].strip(),
        ))  # fmt: skip
    return Found(events=some(events, "board meetings"))


KEPT = {"EQ", "BE", "BZ", "SM", "ST", "RR", "IV"}
"""Shares and trusts. All else in the list is interest on bonds, which is nothing of the share."""


@form("corporate actions of the packet", "series", "symbol", "record dt", "ex dt", "purpose")
def actions(rows: list[Row], name: str, saved_on: date) -> Found:
    mine = [{"symbol": r["symbol"], "purpose": r["purpose"], "ex date": r["ex dt"]}
            for r in rows if r["series"] in KEPT]  # fmt: skip
    found = nse_formats.corporate_actions(mine, name, saved_on) if mine else Found()
    # A day without any is a fact too, so an empty list is no broken file.
    events = [e.model_copy(update={"known_on": saved_on}) for e in found.events]
    return found.model_copy(update={"events": events})


@form("large deals", "date", "symbol", "client name", "buy/sell", "quantity traded")
def deals(rows: list[Row], name: str, saved_on: date) -> Found:
    """The block list has one column less than the bulk list; that tells them apart."""
    if len(rows) == 1 and "no records" in " ".join(rows[0].values()).lower():
        return Found()
    which = "Bulk" if rows and "remarks" in rows[0] else "Block"
    held: dict[tuple[str, date], list[_Deal]] = {}
    for r in rows:
        amount = number(r["quantity traded"])
        price = number(next((v for k, v in r.items() if k.startswith("trade price")), None))
        did = {"BUY": "bought", "SELL": "sold"}.get(r["buy/sell"].upper())
        if amount and price and did:
            deal = _Deal(r["client name"], did, amount, price, r["security name"])
            held.setdefault((r["symbol"], day_of(r["date"])), []).append(deal)
    made = [
        NewsRow(
            id=f"{which.lower()}:{day:%Y%m%d}:{symbol}", title=_title(which, mine), link="",
            text=" ".join(f"{d}." for d in mine), published_at=last_moment(day), timed=False,
            symbols=(symbol,), kind=DEAL, publisher="NSE",
        )
        for (symbol, day), mine in held.items()
    ]  # fmt: skip
    return Found(news=some(made, "deals"))


class _Deal(NamedTuple):
    who: str
    did: str
    shares: float
    price: float
    company: str

    def __str__(self) -> str:
        return f"{self.who} {self.did} {_in(self.shares)} shares at ₹{_in(self.price, 2)}"


def _title(which: str, deals: list[_Deal]) -> str:
    """One deal is told in full, several by their sides. The text names each."""
    name = deals[0].company
    if len(deals) == 1:
        return f"{which} deal in {name}: {deals[0]}"
    sides = [
        f"{len(mine)} {did} {_in(sum(d.shares for d in mine))} shares"
        for did in ("bought", "sold")
        if (mine := [d for d in deals if d.did == did])
    ]
    return f"{which} deals in {name}: {', '.join(sides)}"


def _in(value: float, places: int = 0) -> str:
    """1234567 -> 12,34,567"""
    whole, _, part = f"{value:.{places}f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
    return (f"{head},{tail}" if head else tail) + (f".{part}" if part else "")


NONE = "100"
STAGES = {
    "gsm": "gsm", "long term additional": "asm_long", "short term additional": "asm_short",
    "insolvency resolution": "insolvency", "esm": "esm",
}  # fmt: skip
"""Here the number is a stage, and 0 is one of them."""
MARKS = {
    "unsolicited sms": "unsolicited_messages", "default": "default", "ica": "creditors_agreement",
    "pledge": "pledge", "add on pb": "high_pb", "total pledge": "total_pledge",
    "social media": "social_media", "loss making": "loss_making",
    "the overall encumbered": "encumbered", "under bz": "bz_series",
    "company has failed": "listing_fee_unpaid", "derivative contracts": "leaves_futures",
    "scrip pe": "pe_above_50", "eps in the": "no_earnings", "less than 100": "few_traders",
}  # fmt: skip
MOVES = ("close to close", "high low price")


@form("warnings of the exchange", "scripcode", "symbol", "nse exclusive", "status", "series")
def warnings(rows: list[Row], name: str, saved_on: date) -> Found:
    """100 means none. A share without a warning gets the count 0, so "none" is told apart from
    "not looked at"."""
    titles = list(rows[0]) if rows else []
    where = {}
    for start, ours in {**STAGES, **MARKS}.items():
        title = next((t for t in titles if t.startswith(start)), None)
        if title is None:
            raise refuse("a column with a warning has another name than before")
        where[ours] = title
    moves = [t for t in titles if t.startswith(MOVES)]
    if not moves:
        raise refuse("the columns about large price moves are missing")
    staged, figures = set(STAGES.values()), []
    for r in rows:
        values = {ours: r[title] for ours, title in where.items()}
        if any(number(v) is None for v in values.values()):
            continue
        flags = {k: float(v) if k in staged else 1.0 for k, v in values.items() if v != NONE}
        jumps = sum(r[t] not in (NONE, "") for t in moves)
        if jumps:
            flags["large_moves"] = float(jumps)
        figures.append(_warned(r["symbol"], saved_on, "warnings", len(flags)))
        figures += [_warned(r["symbol"], saved_on, f"warning.{k}", v) for k, v in flags.items()]
    return Found(figures=some(figures, "shares"))


def _warned(symbol: str, day: date, name: str, value: float) -> FigureRow:
    return FigureRow(market="IN", subject=symbol, name=name, period="day", period_end=day,
                     value=value, unit="", known_on=day)  # fmt: skip


@form("market values", "trade date", "symbol", "series", "issue size", "category")
def market_values(rows: list[Row], name: str, saved_on: date) -> Found:
    title = next((t for t in rows[0] if t.startswith("market cap")), "") if rows else ""
    if not title:
        raise refuse("the column with the market value is missing")
    figures = [
        FigureRow(market="IN", subject=r["symbol"], name="market_cap", period="day",
                  period_end=day_of(r["trade date"]), value=value, unit="INR",
                  known_on=day_of(r["trade date"]))
        for r in rows if r["series"] in KEPT and (value := number(r[title]))
    ]  # fmt: skip
    return Found(figures=some(figures, "market values"))


@form("listed ETFs", "symbol", "underlying asset", "securityname", "dateoflisting", "isinnumber")
def etfs(rows: list[Row], name: str, saved_on: date) -> Found:
    return Found(instruments=[
        InstrumentRow(symbol=r["symbol"].upper(), market="IN", kind="etf", name=r["securityname"],
                      isin=r["isinnumber"], industry=r["underlying asset"],
                      listed_on=day_of(r["dateoflisting"]))
        for r in some(rows, "ETFs")
    ])  # fmt: skip
