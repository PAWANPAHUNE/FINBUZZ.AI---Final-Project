"""The figures in the tables of a report, as records that a claim can be checked against.

Every cell is read together with its headers: period, unit, currency, sign, basis, and whether it
is an actual figure of the company. What the file does not settle is marked open. It proves nothing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from finbuzz.files import finance_words as words
from finbuzz.files import headers, units
from finbuzz.files.reader import Cell, Document, Table
from finbuzz.files.sections import find_company
from finbuzz.files.units import Unit
from finbuzz.harness import proof_vocabulary as vocabulary
from finbuzz.harness.proof_known import Known

NO_UNIT = "the document does not say the unit of this figure"
NO_SIGN = "the document does not settle whether this is a profit or a loss"
NO_SPAN = "the document does not say how long the period of this figure is"
NO_BASIS = "the document calls this both consolidated and standalone"
NOT_CLEAR = "the document has words at this figure that Finbuzz does not understand"

_PER_SHARE = {
    "eps", "basic eps", "diluted eps", "dividend per share", "final dividend", "interim dividend",
    "book value", "price",
}  # fmt: skip
_TIMES_OF = {"p/e", "p/b", "debt to equity", "ev/ebitda"}
_SHARES_OF = {
    "roe", "roce", "roa", "dividend yield", "market share", "promoter holding", "pledged shares",
    "gross npa ratio", "net npa ratio", "npa ratio", "provision coverage", "capital adequacy",
    "casa ratio", "growth rate",
}  # fmt: skip
_IN_PERCENT = re.compile(r"[(\[]\s{0,3}(?:in\s{1,3})?%\s{0,3}[)\]]|\bin\s{1,3}%", re.I)
_COUNTS = {"headcount", "customers", "users", "volume"}
_YEAR = re.compile(r"(?:19|20)\d\d")
_BASIS = re.compile(r"\b(consolidated|standalone)\b", re.I)
_MARKS = re.compile(r"[*#^†‡§¹²³]|\[\d{1,2}\]|\(\d{1,2}\)")
_BEHIND = re.compile(r"(?<=[\d)%])\s{0,3}(?:(?:[*#^†‡§¹²³]|\[\d{1,2}\]|\(\d{1,2}\))\s{0,3}){1,4}$")
_ENUMERATED = re.compile(r"^\s{0,9}(?:\(?(?:[ivxIVX]{1,5}|[a-zA-Z]|\d{1,2})[.)]\s{0,9})+")
_HARMLESS = re.compile(r"\((?:net|audited|unaudited|reviewed|actual)\)", re.I)
_BOTH_WAYS = re.compile(
    r"\b(?P<a>profits?|income|earnings)\s{0,3}"
    r"(?:/\s{0,3}\(?\s{0,3}loss(?:es)?\s{0,3}\)?|\(\s{0,3}loss(?:es)?\s{0,3}\))"
    r"|\(?\s{0,3}\bloss(?:es)?\s{0,3}\)?\s{0,3}/\s{0,3}(?P<b>profits?|income|earnings)\b", re.I
)  # fmt: skip
_VERSUS = [
    ("year", re.compile(r"\(?\b(?:yoy|y-o-y|y/y|year[- ]on[- ]year)\b\)?", re.I)),
    ("quarter", re.compile(r"\(?\b(?:qoq|q-o-q|q/q|quarter[- ]on[- ]quarter)\b\)?", re.I)),
]
_OTHER_SPAN = re.compile(
    r"\b(?:quarter(?:ly)?|half[- ]year(?:ly)?|(?:three|six|nine|3|6|9) months)\b", re.I
)
_YEAR_TOO = re.compile(
    r"\b(?:quarter|half[- ]year|months)\s{1,3}(?:ended\s{1,3})?(?:and|&)\s{1,3}(?:the\s{1,3})?"
    r"(?:(?:full|financial)\s{1,3})?year\b", re.I
)  # fmt: skip
"""The title is above both kinds of columns, and each column says for itself which one it is."""
_SHORT_PERIOD = re.compile(r"\b(?:Q[1-4]|[1-4]Q|H[12]|[12]H|9M)(?:\b|(?=\s?FY))", re.I)
MOST_FIGURES = 20_000
"""In a document. One with more is not read: its reading would hold up everything else."""
_MOST_CELLS = 200_000
_MOST_TITLES = 8
_NEAR_LINES = 3
_MOST_WORDS = 5
_ANOTHER_FIRM = re.compile(r"\b(?:limited|ltd|inc|plc|llp|pvt|corporation)\b", re.I)


@dataclass(frozen=True)
class _Said:
    """What one heading says about the figures under it."""

    units: tuple[Unit, ...] = ()
    basis: tuple[str, ...] = ()
    other: str = ""
    """"skip": clearly not the company's own actual figures. "open": not understood."""
    percent: bool = False
    short: bool = False
    """It speaks of quarters or half years."""
    shares: bool = False
    """All under it is written in percent: "Margins (%)"."""
    unknown: tuple[str, ...] = ()
    """Its words that nobody understood, when it is "open" for them."""


@dataclass(frozen=True)
class _Column:
    period: words.Period
    said: _Said
    sign: str | None = None
    """The currency at the first amount, empty when it has none. None before the first amount."""


@dataclass
class _Block:
    """Where the reading of a table stands."""

    titles: list[_Said]
    header: list[list[str]] = field(default_factory=list)
    columns: dict[int, _Column] = field(default_factory=dict)
    sections: list[_Said] = field(default_factory=list)
    money: str = ""
    """The currency, when the whole table names only one."""
    started: bool = False
    """A row with figures has been seen under this header."""


def read(
    document: Document, name: str, company: str = "", *, year_ends: int = words.MARCH
) -> list[Known]:
    """`name` says which document it is, for the proof."""
    company = company or find_company(document)
    if not company or sum(len(r) for t in document.tables for _, r in t.rows) > _MOST_CELLS:
        return []
    reader = _Reader(name, company, year_ends)
    found: list[Known] = []
    # What was read from a picture can have lost a minus sign, so it proves nothing.
    drawn = {page for code, page in document.notes if code == "ocr"}
    for table in (t for t in document.tables if t.page not in drawn):
        found += reader.table(table)
        if len(found) > MOST_FIGURES:
            return []
    return found


class _Turned(Table):
    first: int
    """Rows before it are titles and were not turned."""
    source: Table

    def cell(self, index: int, column: int) -> Cell:
        """With its place in the file, not in the turned table."""
        if index < self.first:
            return self.source.cell(index, column)
        return self.source.cell(self.first + column, index - self.first)


class _Reader:
    def __init__(self, name: str, company: str, year_ends: int) -> None:
        self.name, self.company, self.year_ends = name, company, year_ends
        own = {company, words.short_name(company)}
        self._own = re.compile(
            "|".join(rf"(?<!\w){re.escape(x)}(?!\w)" for x in sorted(own, key=len, reverse=True)),
            re.I,
        )

    # Headings

    def said(self, text: str, *, header: bool = False, whole: bool = True) -> _Said:
        """`whole` asks that every word is understood. Without it only clear words count."""
        rest = self._own.sub(" ", text)
        own_firm = rest != text
        spans = [(a, b) for a, b, _ in words.periods(rest, self.year_ends)]
        declared = tuple(units.declared(rest, header=header))
        for a, b in reversed(spans):
            rest = f"{rest[:a]} {rest[b:]}"
        rest = units.without(rest, header=header)
        other, unknown = "", ()
        if vocabulary.ANOTHER.search(rest) or (not own_firm and _ANOTHER_FIRM.search(rest)):
            other = "skip"
        elif whole:
            rest = _MARKS.sub(" ", rest)
            left = [w for w in vocabulary.WORD.findall(rest) if len(w) > 1]
            taken = words.measures(rest)
            named = {w for a, b, _ in taken for w in vocabulary.WORD.findall(rest[a:b])}
            unknown = tuple(
                w for w in left if w.lower() not in vocabulary.HEADING and w not in named
            )
            other = "open" if unknown else ""
        return _Said(
            declared, tuple(sorted({b.lower() for b in _BASIS.findall(text)})), other,
            "%" in rest, bool(_OTHER_SPAN.search(text) or _SHORT_PERIOD.search(text))
            and not _YEAR_TOO.search(text), bool(_IN_PERCENT.search(rest)) and not declared,
            unknown,
        )  # fmt: skip

    def _above(self, table: Table) -> list[_Said]:
        """The nearest line that declares a unit, and the last two lines before the table."""
        lines = [x.strip() for x in table.above.splitlines() if x.strip()]
        near = lines[-_NEAR_LINES:]
        found = [
            self.said(x, whole=_is_heading(x) and at >= len(near) - 2) for at, x in enumerate(near)
        ]
        unit = next((u for x in reversed(lines[: -len(near)]) if (u := units.declared(x))), [])
        far = [_Said(units=tuple(unit))] if unit and not any(s.units for s in found) else []
        named = not re.fullmatch(r"(?:table|sheet)?\s?\d{0,4}", table.place, re.I)
        return [*([self.said(table.place)] if named else []), *far, *found]

    # Rows

    def table(self, table: Table) -> list[Known]:
        table = self._turned(table)
        found: list[Known] = []
        block = _Block(self._above(table), money=_only_currency(table))
        for index, (_, row) in enumerate(table.rows):
            row = [" ".join(c.split()) for c in row]
            kind = self._kind(row, block)
            if len(found) > MOST_FIGURES:
                break
            if kind == "heading":
                self._heading(row[0], block)
            elif kind == "header":
                if block.started:  # What stood above the first part may not hold for this one.
                    doubt = any(s.other for s in [*block.titles, *block.sections])
                    block = _Block(
                        [*([_Said(other="open")] if doubt else []), *block.sections],
                        money=block.money,
                    )
                if len(block.header) < headers.MOST:
                    block.header.append(row)
                    block.columns = self._columns(block.header)
                else:
                    block.columns = {}
            elif kind == "off":
                block.columns = {}
            elif kind == "data" and block.columns:
                block.started = True
                self._first_signs(row, block)
                found += self._row(table, index, row, block)
        return found

    def _turned(self, table: Table) -> Table:
        """A table with its years in the rows is read as if they stood above the columns."""
        rows = [row for _, row in table.rows]
        top = next((i for i, row in enumerate(rows) if any(row[1:])), len(rows))
        head, body = rows[top : top + 1], rows[top + 1 :]
        if not body or any(_figure(c) or self._dates(c) for c in head[0][1:]):
            return table
        if not all(row and len(self._dates(row[0])) == 1 for row in body):
            return table
        width = max(map(len, [*head, *body]))
        turned = [
            [row[i] if i < len(row) else "" for row in [*head, *body]] for i in range(width)
        ]  # fmt: skip
        return _Turned(
            page=table.page, place=table.place, above=table.above, first=top, source=table,
            rows=[*table.rows[:top], *enumerate(turned, start=1)],
        )  # fmt: skip

    def _dates(self, text: str) -> list[words.Period]:
        return [p for _, _, p in words.periods(text, self.year_ends)]

    def _heading(self, text: str, block: _Block) -> None:
        said = self.said(text)
        if not block.header:
            block.titles = _add(block.titles, said)
            return
        if block.started or not block.sections:
            # Under "Segments" everything stays in doubt until the words say otherwise.
            doubts = {s.other for s in block.sections} - {""}
            # The nearest unit and the nearest basis hold on until another one is named.
            unit, shares = next(
                ((s.units, s.shares) for s in reversed(block.sections) if s.units or s.shares),
                ((), False),
            )
            basis = next((s.basis for s in reversed(block.sections) if s.basis), ())
            block.sections = (
                [_Said(unit, basis, percent=shares, shares=shares)]
                if unit or basis or shares
                else []
            )
            if doubts and not said.basis and said.other != "skip":
                # "India" under "Segments" is a segment. "Balance sheet" may be the whole again.
                other = "skip" if "skip" in doubts and said.other else "open"
                said = replace(said, other=other)
        block.sections = _add(block.sections, said)

    def _kind(self, row: list[str], block: _Block) -> str:
        filled = [i for i, c in enumerate(row) if c]
        if not filled:
            return ""
        if filled == [0]:
            return "heading"
        rest = [row[i] for i in filled if i]
        figures = [c for c in rest if _figure(c) is not None]
        years = [c for c in figures if _YEAR.fullmatch(c)]
        label = row[0]
        plain = label and words.measure(label) not in words.MEASURES
        if len(figures) > len(years) or (years and not plain and label):
            return "data"
        dated = [p for c in rest for _, _, p in words.periods(c, self.year_ends)]
        like_header = not label or self._is_label_head(label)
        if like_header:
            return "header"
        if not block.started:
            return "header" if dated or not block.header else "data"
        if not dated:
            return "data"
        return "off" if any(p.kind in ("day", "month", "calendar") for p in dated) else "header"

    def _is_label_head(self, label: str) -> bool:
        rest = units.without(self._own.sub(" ", label), header=True)
        found = {w.lower() for w in vocabulary.WORD.findall(rest)}
        return found <= vocabulary.LABEL_HEAD or bool(vocabulary.ANOTHER.fullmatch(rest.strip()))

    # Columns

    def _columns(self, header: list[list[str]]) -> dict[int, _Column]:
        texts = headers.join(header, self.year_ends)
        if texts is None:
            return {}
        label = self.said(texts[0], header=True)
        found = {}
        for i, text in enumerate(texts[1:], start=1):
            when = {p for _, _, p in words.periods(text, self.year_ends)}
            if len(when) != 1:
                continue
            said = self.said(text, header=True)
            found[i] = _Column(when.pop(), _Said(
                said.units or label.units, said.basis or label.basis,
                "skip" if "skip" in (said.other, label.other) else said.other or label.other,
                said.percent, False, said.shares or (label.shares and not said.units),
            ))  # fmt: skip
        return found

    # Figures

    def _row(self, table: Table, index: int, row: list[str], block: _Block) -> list[Known]:
        first = min(block.columns)
        label = " ".join(c for c in row[:first] if c and _figure(c) is None)
        if not label:
            return []
        line = _Label.of(label)
        if not line.metric:
            return []
        found = []
        for i, column in block.columns.items():
            cell = table.cell(index, i)
            levels = [column.said, *reversed(block.titles)]
            around = [*reversed(block.sections), *levels]
            if any(s.other == "skip" for s in around):
                continue
            if known := self._figure(cell, line, column, around):
                found.append(known)
        return found

    def _first_signs(self, row: list[str], block: _Block) -> None:
        """An American table writes the dollar sign only once, at the first amount of a column.

        A sign further down speaks of its own row, and a second currency makes all of it unclear.
        """
        if not block.money:
            return
        for i, column in block.columns.items():
            amount = _figure(row[i]) if i < len(row) and column.sign is None else None
            if amount:
                block.columns[i] = replace(column, sign=amount.unit.currency)

    def _figure(
        self, cell: Cell, line: _Label, column: _Column, around: list[_Said]
    ) -> Known | None:
        amount, when, of_something = _figure(cell.text), column.period, column.said.percent
        if amount is None:
            return None
        percent = amount.percent or line.percent or any(s.percent for s in around)
        shares = not line.units and _in_percent(around)
        if line.metric in words.SHARE_OF and (
            amount.percent or line.percent or of_something or shares
        ):
            line = replace(line, metric=words.SHARE_OF[line.metric])
        nearest = next((s for s in around if s.units), _Said())
        if _is_money(line) and (amount.percent or of_something):
            return None  # A share of something else, such as "% of revenue".
        unit, currency, why = _unit(line, amount, around, percent, column.sign or "")
        if shares and unit != "%" and line.metric not in _TIMES_OF and not line.times:
            why = why or NO_UNIT  # "Revenue" under "Margins (%)": an amount or a share?
        if line.metric in words.SHARE_OF and nearest.percent and not line.units:
            why = why or NO_UNIT  # "Gross NPA 2.25" under "(Rs in crore, except %)".
        value = amount.value
        if line.loss and value:
            why = why or (NO_SIGN if value < 0 else "")
            value = -abs(value)
        basis, two = _basis(around)
        flow = line.metric not in words.STOCKS
        if any(s.other == "open" for s in around):
            why = why or _not_clear(around)
        if flow and when.kind in ("day", "month", "calendar") and line.metric not in _PER_SHARE:
            why = why or NO_SPAN
        if when.kind == "FY" and flow and any(s.short for s in around):
            why = why or NO_SPAN
        return Known(
            company=self.company, metric=line.metric, called=line.called, period=str(when),
            unit=unit, currency=currency, value=value, basis=basis, versus=line.versus,
            open=why or (NO_BASIS if two else ""), document=self.name, place=cell.where,
        )  # fmt: skip


def _not_clear(around: list[_Said]) -> str:
    words = list(dict.fromkeys(w for s in around if s.other == "open" for w in s.unknown))
    return f"{NOT_CLEAR}: {', '.join(words[:_MOST_WORDS])}" if words else NOT_CLEAR


@dataclass(frozen=True)
class _Label:
    """What the first cell of a row says."""

    metric: str
    called: str
    """The words of the row. A loss is saved below zero, so there it is the name of the measure."""
    units: tuple[Unit, ...]
    percent: bool
    times: bool
    per_share: bool
    loss: bool
    versus: str

    @classmethod
    def of(cls, label: str) -> _Label:
        declared = tuple(units.declared(label))
        text = units.without(label)
        percent = "%" in text
        text = re.sub(r"\(?\s{0,3}(?:in\s{1,3})?%\s{0,3}\)?", " ", text)
        times = bool(re.search(r"\((?:x|times|in times)\)", text, re.I))
        text = re.sub(r"\((?:x|times|in times)\)", " ", text, flags=re.I)
        text = _HARMLESS.sub(" ", _MARKS.sub(" ", _ENUMERATED.sub("", text)))
        text = re.sub(r"[(\[]\s{0,9}[)\]]", " ", text)
        versus = next((name for name, p in _VERSUS if p.search(text)), "")
        for _, pattern in _VERSUS:
            text = pattern.sub(" ", text)
        both = _BOTH_WAYS.search(text)
        text = _BOTH_WAYS.sub(lambda m: m["a"] or m["b"], text)
        text = " ".join(text.replace(":", " ").split()).strip(" -–,.")
        metric = words.measure(text)
        if {w.lower() for w in vocabulary.WORD.findall(metric)} <= vocabulary.GENERIC:
            metric = ""
        loss = not both and metric in words.SIGNED and bool(words.LOSS.search(text))
        return cls(
            metric, metric if loss else label, declared, percent, times,
            "per share" in text.lower() or text.lower() == "dps", loss, versus,
        )  # fmt: skip


def _figure(text: str) -> units.Amount | None:
    """Without a mark of a footnote behind it. "(30)" alone is minus thirty and not a mark."""
    text = re.sub(r"(?<=\d)\s{0,3}(?:x|times)$", "", text.strip(), flags=re.I)
    return units.amount(text) or units.amount(_BEHIND.sub("", text))


def _add(run: list[_Said], said: _Said) -> list[_Said]:
    """Longer than any real run of headings: nobody knows what it says."""
    return [*run, said] if len(run) < _MOST_TITLES else [_Said(other="open")]


def _only_currency(table: Table) -> str:
    texts = [table.above, *(c for _, row in table.rows for c in row)]
    found = {u.currency for text in texts for u in units.declared(text, header=True)} - {""}
    return found.pop() if len(found) == 1 else ""


def _is_heading(line: str) -> bool:
    return len(line.split()) <= 14 and not line.endswith(".")


def _in_percent(around: list[_Said]) -> bool:
    """Whether the nearest heading with a unit says that all is in percent."""
    return next((s.shares for s in around if s.shares or s.units), False)


def _is_share(line: _Label) -> bool:
    name = line.metric
    return line.percent or name in _SHARES_OF or name.endswith(("margin", "growth"))


def _is_money(line: _Label) -> bool:
    return line.metric in words.MEASURES and not _is_share(line)


def _basis(around: Iterable[_Said]) -> tuple[str, bool]:
    """The nearest words count, and whether they name both."""
    for said in around:
        if said.basis:
            return ("", True) if len(said.basis) > 1 else (said.basis[0], False)
    return "", False


def _unit(
    line: _Label, amount: units.Amount, around: list[_Said], percent: bool, sign: str
) -> tuple[str, str, str]:
    """Unit, currency and what is not settled."""
    metric = line.metric
    if metric not in words.MEASURES and not line.units and _in_percent(around):
        # "Mutual funds" under "Shareholding (%)" is a share. "Loans" may also be an amount.
        if amount.unit == Unit() and not vocabulary.MONEY_LABEL.search(metric):
            return "%", "", ""
        return ("%" if amount.percent else ""), "", "" if amount.percent else NO_UNIT
    if _is_share(line) or amount.percent:
        return "%", "", "" if percent and amount.unit == Unit() else NO_UNIT
    if metric in _TIMES_OF or line.times:
        return "x", "", "" if amount.unit == Unit() and not line.units else NO_UNIT
    near = [(amount.unit,), line.units]
    if metric in _PER_SHARE:
        unit = units.agreed([u for level in near for u in level])
        named = metric.endswith("eps") or metric == "price" or line.per_share
        money = unit and (unit.currency or next(
            (u.money for s in around for u in s.units if u.money), sign))  # fmt: skip
        return "per share", money or "", "" if named and money and not unit.times else NO_UNIT
    if metric in _COUNTS:
        own = units.agreed([u for level in near for u in level])
        return (own.times if own else ""), "", "" if own and not own.currency else NO_UNIT
    unit = _money(amount.unit, line, [s.units for s in around])
    if unit and unit.times and not unit.money:
        unit = Unit(sign, unit.times)
    said = amount.unit.times or line.units or any(s.units for s in around)
    if unit is None or not unit.money or not said or (
        metric not in words.MEASURES
        and (not vocabulary.MONEY_LABEL.search(metric) or vocabulary.RATIO_LABEL.search(metric))
    ):  # fmt: skip
        return (unit.times if unit else ""), (unit.money if unit else ""), NO_UNIT
    return unit.times, unit.money, ""


def _money(cell: Unit, line: _Label, outer: list[tuple[Unit, ...]]) -> Unit | None:
    """The nearest words count. One that names only a part is completed by the next."""
    found = cell
    # A sign in the cell itself is only how the sheet writes money: ₹5,234 in a table in crores.
    named = False
    for level in [line.units, *outer]:
        if found.times:
            break
        unit = units.agreed(list(level))
        if unit is None or (found.money and unit.money and unit.money != found.money):
            return None
        if named and unit.currency and unit.times:
            return None  # "(Rs)" at the row, "Rs in crore" at the table: which one holds?
        named = named or bool(unit.currency and not unit.times)
        found = Unit(found.currency or unit.currency, found.times or unit.times)
    if found.times and not found.money:
        rest = next((u.money for level in outer for u in level if u.money), "")
        found = Unit(rest, found.times)
    return found
