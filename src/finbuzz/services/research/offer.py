"""Reads the key figures of a public issue out of its offer document, each with its own words.

Only exact patterns, no model. A figure that two places give differently, or that the document
leaves open, is said and never chosen or filled in.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from itertools import pairwise

from finbuzz.files import finance_words as words
from finbuzz.files import headers, units

NAMES = {
    "opens": "Opens", "closes": "Closes", "lists": "Listing day", "price_low": "Price band from",
    "price_high": "Price band to", "price": "Issue price", "lot": "Shares in one lot",
    "face": "Face value", "fresh": "New shares, money to the company",
    "sale": "Old shares, money to those who sell", "fresh_shares": "Number of new shares",
    "sale_shares": "Number of old shares sold", "uses_open": "Uses of the money left open",
    "eps": "Profit for one share",
    "size": "Size of the issue", "times": "Times subscribed",
    "times_institutions": "Times subscribed by institutions",
    "times_wealthy": "Times subscribed by large investors",
    "times_retail": "Times subscribed by small investors",
}  # fmt: skip
USE, PEER = "use:", "peer:"
"""Facts with a name of their own: one use of the money in rupees, one similar company's P/E."""
WANTED = ("opens", "closes", "price_low", "price_high", "lot", "face", "fresh", "sale", "eps")

_N = r"(\d[\d,]*(?:\.\d+)?)"
_RS = r"(?:₹|Rs\.?|INR|`)\s?"
_MONEY = rf"{_RS}{_N}\s?(lakh crore|crores?|millions?|lakhs?|lacs?|billions?)\b"
_OPEN = r"\[\s?[●•*. ]{0,5}\s?\]"
_TIMES = {"lakh crore": 10**12, "crore": 10**7, "million": 10**6, "lakh": 10**5, "lac": 10**5,
          "billion": 10**9}  # fmt: skip
_DAY = (
    r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s)?"
    r"((?:\d{1,2}(?:st|nd|rd|th)?\s[A-Z][a-z]+,?\s\d{4})|(?:[A-Z][a-z]+\s\d{1,2},?\s\d{4})|"
    r"(?:\d{1,2}[-/.]\d{1,2}[-/.]\d{4}))"
)
_OFFER = r"(?:bid\s?/?\s?)?(?:offer|issue)"
_MARK = r"\s?(?:[*^#]|\(\d\)){0,2}\s?[:|]?\s?"
_ON = r"\s?(?:on|date)?"
_UP = r"aggregating\s(?:up\s?to|to|upto)?\s?"
# What may stand between a name and its amount: never another part of the issue, or the amount of
# the shares that are sold would be read as that of the new ones.
_TO = r"(?:(?!aggregating|offer\sfor\ssale|fresh\sissue)(?:[^.;]|\.\d)){0,200}?"
_ONE = {
    "fresh": re.compile(rf"fresh\sissue\b{_TO}{_UP}{_MONEY}", re.I),
    "sale": re.compile(rf"offer\sfor\ssale\b{_TO}{_UP}{_MONEY}", re.I),
    "fresh_shares": re.compile(
        r"(?:fresh\sissue|issue\scomprises\sissue)\s(?:of\s)?(?:up\s?to\s)?"
        rf"{_N}{_MARK}equity\sshares",
        re.I,
    ),
    "sale_shares": re.compile(
        rf"offer\sfor\ssale\s(?:of\s)?(?:up\s?to\s)?{_N}{_MARK}equity\sshares", re.I
    ),
    "face": re.compile(rf"face\svalue\s(?:of\s)?{_RS}{_N}\seach", re.I),
    "lot": re.compile(rf"(?:bid|minimum|market)\slot\b[^.;₹]{{0,60}}?\b{_N}\sequity\sshares", re.I),
    "opens": re.compile(rf"{_OFFER}\sopen(?:s|ing|ed)?{_ON}{_MARK}{_DAY}", re.I),
    "closes": re.compile(rf"{_OFFER}\sclos(?:es|ing|ed)?{_ON}{_MARK}{_DAY}", re.I),
}
_BAND = re.compile(
    rf"price\sband\b(?:[^.;₹]){{0,80}}?{_RS}{_N}\s?(?:per\sequity\sshare\s)?(?:to|and|-|–)\s?{_RS}{_N}",
    re.I,
)  # fmt: skip
_LEFT_OPEN = {
    "price_low": re.compile(rf"price\sband\b[^.;]{{0,80}}?{_RS}{_OPEN}", re.I),
    "opens": re.compile(rf"{_OFFER}\sopen\w*{_ON}{_MARK}{_OPEN}", re.I),
    "closes": re.compile(rf"{_OFFER}\sclos\w*{_ON}{_MARK}{_OPEN}", re.I),
    "fresh": re.compile(rf"fresh\sissue\b{_TO}{_UP}{_RS}{_OPEN}", re.I),
    "sale": re.compile(rf"offer\sfor\ssale\b{_TO}{_UP}{_RS}{_OPEN}", re.I),
    "lot": re.compile(rf"(?:bid|minimum)\slot\b[^.;]{{0,60}}?{_OPEN}", re.I),
}
_USES = re.compile(r"objects?\s(?:of|for)\sthe\s|use\sof\s(?:the\s)?(?:net\s)?proceeds", re.I)
_BASIS = re.compile(r"basis\s(?:for|of)\s(?:the\s)?(?:offer|issue)\sprice", re.I)
_SPENT = re.compile(r"estimated\sutili[sz]ation|amount|to\sbe\sfunded", re.I)
_TOTAL = re.compile(r"^(?:grand\s)?total\b|^net\sproceeds$", re.I)
_PE = re.compile(r"\bp\s?/\s?e\b", re.I)
_DILUTED = re.compile(r"\bdiluted\b", re.I)
_PART = re.compile(
    r"\b(?:months?|quarters?|half)\b|\bperiod\s(?:ended|from)\b|\bfrom\b.*\bto\b", re.I
)
_NONE = re.compile(r"not\sapplicable|n\.?\s?a\.?|nil", re.I)
_NO_USE = re.compile(r"already|\bcost\b|%|per\s?cent|fiscal|\bfy\s?\d", re.I)
_NO_COMPANY = re.compile(r"^(?:our|the)\scompany|average|highest|lowest|industry|\bissuer\b", re.I)


@dataclass(frozen=True)
class Seen:
    what: str
    value: str
    quote: str
    page: int | None
    section: str


@dataclass
class Read:
    found: list[Seen] = field(default_factory=list)
    differ: dict[str, list[Seen]] = field(default_factory=dict)
    """What two places give differently."""
    left_open: list[str] = field(default_factory=list)
    """What the document itself leaves blank, as a draft does."""
    notes: list[str] = field(default_factory=list)

    @property
    def missing(self) -> list[str]:
        held = {s.what for s in self.found} | set(self.differ) | set(self.left_open)
        return [w for w in WANTED if w not in held]


def read(pieces: Sequence[dict], year_ends: int = 3) -> Read:
    """`pieces` are the saved parts of the document: page, section and text, in order."""
    seen: dict[str, list[Seen]] = {}
    made = Read()
    for piece in pieces:
        for one in (*_in_text(piece), *_no_sale(piece)):
            seen.setdefault(one.what, []).append(one)
    for what, held in seen.items():
        if len({s.value for s in held}) > 1:
            made.differ[what] = _each_once(held)
        else:
            made.found.append(held[0])
    text = [(p, " ".join(p["text"].split())) for p in pieces]
    for what, pattern in _LEFT_OPEN.items():
        if what not in seen and any(pattern.search(t) for _, t in text):
            made.left_open += [what] if what != "price_low" else ["price_low", "price_high"]
    _uses(pieces, made)
    _basis(pieces, made, year_ends)
    return made


def _each_once(held: list[Seen]) -> list[Seen]:
    return list({s.value: s for s in reversed(held)}.values())[::-1]


def _in_text(piece: dict) -> Iterator[Seen]:
    # A table row is a sentence of its own; the marks between its cells only stand in the way.
    text = " ".join(piece["text"].replace(" | ", " ").replace("\n", " ; ").split())
    for what, pattern in _ONE.items():
        for m in pattern.finditer(text):
            if (value := _value(what, m)) is not None:
                yield _seen(piece, what, value, m[0])
    for m in _BAND.finditer(text):
        low, high = (_plain(_number(g)) for g in m.groups())
        if Decimal(low) <= Decimal(high):
            yield _seen(piece, "price_low", low, m[0])
            yield _seen(piece, "price_high", high, m[0])


def _no_sale(piece: dict) -> Iterator[Seen]:
    """The first page says in a table that nobody sells old shares."""
    rows = _cells(piece)
    for over, row in pairwise(rows):
        at = next((n for n, c in enumerate(over) if re.match(r"offer\sfor\ssale\b", c, re.I)), None)
        if at is not None and at < len(row) and _NONE.fullmatch(row[at]):
            yield _seen(piece, "sale", "0", f"{over[at]}: {row[at]}")


def _seen(piece: dict, what: str, value: str, quote: str) -> Seen:
    return Seen(what, value, quote.strip()[:600], piece["page"], piece["section"])


def _value(what: str, m: re.Match) -> str | None:
    if what in ("opens", "closes"):
        text = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", m[1]).replace(",", "")
        if parts := re.fullmatch(r"([A-Z][a-z]+)\s(\d{1,2})\s(\d{4})", text):
            text = f"{parts[2]} {parts[1]} {parts[3]}"
        try:
            day = words.period(text)
        except (ValueError, TypeError):
            return None
        return day.day.isoformat() if day and day.kind == "day" and day.day else None
    if what in ("fresh", "sale"):
        return _plain(_number(m[1]) * _scale(m[2]))
    return _plain(_number(m[1]))


def _scale(word: str) -> int:
    word = word.lower()
    return _TIMES.get(word) or _TIMES[word.removesuffix("s")]


def _number(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


def _plain(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _cells(piece: dict) -> list[list[str]]:
    return [[c.strip() for c in line.split(" | ")] for line in piece["text"].splitlines()]


def _figure(cell: str) -> Decimal | None:
    try:
        return _number(re.sub(rf"{_RS}|\(\d\)|\s|[*#^]", "", cell))
    except InvalidOperation:
        return None


def _uses(pieces: Sequence[dict], made: Read) -> None:
    """The first table under the objects of the issue whose rows add up to its total, or whose
    total the document leaves open."""
    wrong = False
    for piece in pieces:
        rows = [r for r in _cells(piece) if sum(map(bool, r)) > 1]
        unit = next((u for u in units.declared(piece["text"][:400]) if u.money), None)
        if not _USES.search(piece["section"]) or len(rows) < 2 or unit is None:
            continue
        last = next((n for n, r in enumerate(rows) if _TOTAL.search(_label(r))), None)
        for at in _of_money(rows, last):
            uses, unknown = _column(rows[1:last], at)
            total = _figure(rows[last][at]) if last is not None else None
            if not uses:
                continue
            whole = sum(v for _, v, _ in uses)
            if total is None or unknown:
                made.found.append(_seen(piece, "uses_open", str(len(unknown)), "; ".join(unknown)))
                made.notes.append(
                    "The document leaves open the total of what the money is for"
                    + (f" and the amount for: {'; '.join(unknown)}." if unknown else ".")
                )
            elif abs(whole - total) > Decimal("0.02") * len(uses):
                wrong = True
                continue
            made.found += [
                _seen(piece, f"{USE}{name[:150]}", _plain(v * unit.factor), quote)
                for name, v, quote in uses
            ]
            return
    made.notes.append(
        "The table of what the money is for does not add up to its total, so it was not used."
        if wrong else "No table of what the money is for was found that adds up to a total."
    )  # fmt: skip


def _label(row: Sequence[str]) -> str:
    return next((c for c in row if re.search(r"[A-Za-z]{3}", c)), "")


def _use(label: str) -> str:
    return re.sub(r"\s?\(\d\)|^\(?(?:\d{1,2}|[ivx]{1,4})[.)]\s", "", label).rstrip("*#^ ")


def _of_money(rows: list[list[str]], last: int | None) -> list[int]:
    """The columns that may hold what each use gets out of the issue, the likeliest first."""
    if last is None:
        return []
    size = headers.count(rows)
    width = min(len(rows[0]), len(rows[last]))
    over = [" ".join(r[n] for r in rows[:size] if n < len(r)) for n in range(width)]
    if not _SPENT.search(" ".join(over)):
        return []
    fit = [n for n in range(1, width) if not _NO_USE.search(over[n])]
    return sorted(fit, key=lambda n: (not re.search(r"net\sproceeds", over[n], re.I), -n))


def _column(rows: Sequence[Sequence[str]], at: int) -> tuple[list[tuple[str, Decimal, str]], list]:
    """What each use gets, and the uses whose amount is left open."""
    held, unknown = [], []
    for row in rows:
        label, cell = _label(row), row[at] if at < len(row) else ""
        if label and re.fullmatch(_OPEN, cell):
            unknown.append(_use(label))
        elif label and (value := _figure(cell)):
            held.append((_use(label), value, " | ".join(row)))
    return held, unknown


def _year(head: str, cell: str, year_ends: int) -> tuple[words.Period | None, str]:
    """The full year a row is about, and a figure that was printed so close that it joined it."""
    if _PART.search(cell):
        return None, ""
    joined = re.fullmatch(r"(.*\b(?:19|20)\d\d)\s(\d+\.\d+)", cell)
    text, stuck = joined.groups() if joined else (cell, "")
    if re.fullmatch(r"20\d\d", text) and re.search(r"fiscal|financial|f\.?\s?y|year", head, re.I):
        text = f"FY{text}"
    return words.period(text, year_ends), stuck


def _basis(pieces: Sequence[dict], made: Read, year_ends: int) -> None:
    """Profit for one share in the newest year, and the P/E of the companies the document names."""
    newest: tuple | None = None
    peers: dict[str, list[Seen]] = {}
    for piece in pieces:
        if not _BASIS.search(piece["section"]):
            continue
        rows = [r for r in _cells(piece) if len(r) > 1]
        if len(rows) < 2:
            continue
        head = rows[0]
        at = next((n for n, c in enumerate(head) if _DILUTED.search(c)), None)
        pe = next((n for n, c in enumerate(head) if _PE.search(c)), None)
        for row in rows[1:]:
            quote = f"{' | '.join(head)} — {' | '.join(row)}"
            period, stuck = _year(head[0], row[0], year_ends)
            if at is not None and at < len(row) and period and period.kind in ("FY", "day"):
                end, value = period.last_day(year_ends), _figure(row[at] or stuck)
                if end and value is not None and (newest is None or end > newest[0]):
                    newest = (end, _seen(piece, "eps", _plain(value), quote))
            name = row[0].strip()
            if pe is not None and pe < len(row) and re.search(r"[A-Za-z]{3}", name):
                value = _figure(row[pe])
                if value and value > 0 and not period and not _NO_COMPANY.search(name):
                    one = _seen(piece, f"{PEER}{name[:150]}", _plain(value), quote)
                    peers.setdefault(one.what, []).append(one)
    for what, held in peers.items():
        if len({s.value for s in held}) > 1:
            made.differ[what] = _each_once(held)
        else:
            made.found.append(held[0])
    if newest:
        made.found.append(newest[1])
