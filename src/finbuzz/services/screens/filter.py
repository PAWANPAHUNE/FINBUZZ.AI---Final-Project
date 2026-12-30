"""A filter in plain lines, applied to every share of a list on one day."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import get_close_matches
from typing import Literal

from pydantic import BaseModel, Field

from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.screens import ready
from finbuzz.services.screens.common import SERVICE, ListInput, load
from finbuzz.services.screens.measured import Unknown
from finbuzz.services.screens.measures import GROUPS, MEASURES, YEAR, Share, measure

_ONE = r"₹?\s*(-?[\d,]+(?:\.\d+)?)\s*([a-z%][a-z%. ]*?)?"
_OP = re.compile(
    r"^\s*(?P<name>.+?)\s*(?:is\s+|of\s+)?(?P<op>>=|<=|>|<|at least|at most|above|over|more than|"
    r"below|under|less than|between|from)\s*" + _ONE + r"(?:\s*\b(?:to|and)\s*" + _ONE + r")?\s*$",
    re.I,
)  # fmt: skip
_COMMAS = re.compile(r"-?(?:\d+|\d{1,3}(?:,\d{2,3})*,\d{3})(?:\.\d+)?")
_TIMES = {"": 1, "k": 1e3, "thousand": 1e3, "lakh": 1e5, "lac": 1e5, "million": 1e6, "mn": 1e6,
          "crore": 1e7, "cr": 1e7, "billion": 1e9, "bn": 1e9, "lakh crore": 1e12}  # fmt: skip
_PERCENT = {"%", "percent", "per cent", "pct"}
_MORE = {">=", ">", "at least", "above", "over", "more than"}
_LOOSE = {">=", "<=", "at least", "at most"}
_MONEY = {"IN": re.compile(r"dollar|\busd\b|\$", re.I),
          "US": re.compile(r"rupee|\brs\b|\binr\b|₹", re.I)}  # fmt: skip
"""Money of the other country in a rule."""
_NAMES = {
    word.casefold(): code for code, m in MEASURES.items()
    for word in (code, code.replace("_", " "), m.title, m.title.removesuffix(", crore"), *m.also)
}  # fmt: skip
_KIND = re.compile(r"^\s*(?P<name>sector|industry)\s+is\s+(?P<no>not\s+)?(?P<word>.+?)\s*$", re.I)
SHOWN = "price on profit below 20"
LIST = "All measures are listed in: What a filter can measure"


@dataclass(frozen=True)
class Rule:
    name: str
    low: float | None = None
    high: float | None = None
    strict: bool = False
    """The end itself does not fit: "above 0" is not "at least 0"."""

    @property
    def late(self) -> int:
        """Prices are here already. The accounts are asked only for shares that can still fit."""
        return 2 if MEASURES[self.name].reports else 0

    def __str__(self) -> str:
        m = MEASURES[self.name]
        if self.low is None:
            return f"{m.title} {self._word('below', 'at most')} {_plain(self.high)}{m.unit}"
        if self.high is None:
            return f"{m.title} {self._word('above', 'at least')} {_plain(self.low)}{m.unit}"
        return f"{m.title} from {_plain(self.low)} to {_plain(self.high)}{m.unit}"

    @property
    def title(self) -> str:
        return MEASURES[self.name].title

    def of(self, share: Share) -> tuple[float | None, str]:
        return measure(share, self.name)

    def _word(self, strict: str, loose: str) -> str:
        return strict if self.strict else loose

    def fits(self, value: float) -> bool:
        if self.strict and value in (self.low, self.high):
            return False
        return (self.low is None or value >= self.low) and (self.high is None or value <= self.high)


SAME = {
    "it": ("IT", "information technology"),
    "fmcg": ("FMCG", "fast moving consumer goods"),
}
"""A short word that people write, and what sources call the same."""


class Business(str):
    """The word of a source, with more words that can show the same."""

    more: str

    def __new__(cls, value: str, more: str = "") -> Business:
        made = super().__new__(cls, value)
        made.more = more
        return made


@dataclass(frozen=True)
class Kind:
    """What the company does, by the words of the source."""

    name: str
    no: bool
    word: str
    late = 1

    def __str__(self) -> str:
        return f"{self.title} is {'not ' if self.no else ''}{self.word}"

    @property
    def title(self) -> str:
        return self.name.capitalize()

    def of(self, share: Share) -> tuple[str | None, str]:
        try:
            sector, industry = share.business
        except Unknown as missing:
            return None, str(missing)
        found = industry if self.name == "industry" else sector
        if not found:
            return None, f"no source names its {self.name}"
        # The sector of a bank is "Financial Services". Its industry or its name says bank.
        more = f"{industry}, {share.about.name}" if self._bank else ""
        return Business(found, more), ""

    @property
    def _bank(self) -> bool:
        return self.word.casefold() in ("bank", "banks", "banking")

    def fits(self, value: str) -> bool:
        """At the start of a word: IT is in "IT services" and not in "Utilities"."""
        words = ("bank",) if self._bank else SAME.get(self.word.casefold(), (self.word,))
        text = f"{value}, {getattr(value, 'more', '')}"
        return any(re.search(rf"\b{re.escape(w)}", text, re.I) for w in words) != self.no


def read(text: str, market: str = "IN") -> list[Rule | Kind]:
    rules: list[Rule | Kind] = []
    for line in filter(str.strip, text.splitlines()):
        kind = _KIND.match(line)
        rules.append(Kind(kind["name"].lower(), bool(kind["no"]), kind["word"]) if kind
                     else _rule(line, market))  # fmt: skip
    if not rules:
        raise CannotDo(f"write at least one rule, such as: {SHOWN}", "rules")
    return rules


def _rule(line: str, market: str) -> Rule:
    if _MONEY[market].search(line):
        raise _unclear(line, "Amounts are in rupees for India and in dollars for the United States")
    m = _OP.match(line)
    said = " ".join((m["name"] if m else line).casefold().removesuffix(" ratio").split())
    name = _NAMES.get(said) or _NAMES.get(f"{said} ratio") if m else None
    if not m or not name:
        near = dict.fromkeys(_NAMES[w] for w in get_close_matches(said, _NAMES, 5, 0.6))
        hint = ", ".join(MEASURES[n].title.lower() for n in near)
        raise _unclear(line, f"Write one rule on each line, such as: {SHOWN}. "
                       + (f"Near to it: {hint}. " if hint else "") + LIST)  # fmt: skip
    op, (_, _, first, unit, second, last) = m["op"].lower(), m.groups()
    two = op in ("between", "from")
    if two != (second is not None):
        raise _unclear(line, "Two ends are written like this: price on profit from 5 to 20")
    # "from 500 to 1,000 crore": a unit said once is meant for both.
    value = _amount(line, name, first, unit or last)
    if second is None:
        strict = op not in _LOOSE
        return (Rule(name, value, strict=strict) if op in _MORE
                else Rule(name, high=value, strict=strict))  # fmt: skip
    high = _amount(line, name, second, last or unit)
    if high < value:
        raise _unclear(line, "Two ends are written like this: price on profit from 5 to 20")
    return Rule(name, value, high)


def _amount(line: str, name: str, text: str, unit: str | None) -> float:
    """What the person means. A unit is used or refused, never dropped."""
    m = MEASURES[name]
    if not _COMMAS.fullmatch(text):
        raise _unclear(line, f"A comma in {text} could mean two things. Write 0.5 or 1,00,000")
    word = " ".join((unit or "").casefold().replace(".", "").split())
    if word not in _TIMES and word not in _PERCENT:
        word = re.sub(r"\s*(?:rupees|rs|dollars|shares)$", "", word)
        word = " ".join(w.removesuffix("s") for w in word.split())
    value = float(text.replace(",", ""))
    if m.unit == "%":
        if word and word not in _PERCENT:
            raise _unclear(line, f"{m.title} is counted in percent, such as 15%")
        return value
    if m.unit == "x":
        if word not in ("", "x", "time"):
            raise _unclear(line, f"{m.title} is counted in times, such as 0.5, which is 50%")
        return value
    if word not in _TIMES:
        raise _unclear(line, f"Finbuzz does not know this unit: {unit}")
    if not m.title.endswith(", crore"):
        return value * _TIMES[word]
    return value * _TIMES[word] / 1e7 if word else value


def _unclear(line: str, why: str) -> CannotDo:
    return CannotDo(f"this rule is not clear: {line.strip()[:80]}. {why}", "rules")


def _plain(value: float | None) -> str:
    """17000000 stays that and does not become 1.7e+07."""
    return f"{value:.10g}"


class FilterInput(ListInput):
    rules: str = Field(
        "",
        max_length=2000,
        description="One rule on each line, such as: price on profit below 20, or: sector is not "
        "bank. All measures are listed in What a filter can measure",
    )
    ready: Literal[
        "", "high dividend", "small and growing", "large and oversold", "near a breakout",
        "growing dividend", "deep value", "leaders", "fallen and large", "cheap on ebitda",
    ] = Field("", description="Or start from a ready set. Your own rules count too")  # fmt: skip
    sort_by: str = Field("", max_length=60, description="Highest first by this measure")
    top: int = Field(50, ge=1, le=300, description="How many shares to show")


@capability(
    id="screens.filter", service=SERVICE, title="Filter shares by your rules",
    does="Keeps the shares of a list that fit every rule, shows each figure, and names the shares "
    "that could not be judged", items=("skill:finviz-screener", "X-DIV-05"), slow=True,
    example={"index": "NIFTY50", "rules": "Price on profit below 25\nReturn on equity above 15"},
)  # fmt: skip
def filter_shares(ctx: Context, given: FilterInput) -> Answer:
    given_set = ready.SETS.get(given.ready)
    lines = [given_set.rules(given.market)] if given_set else []
    rules = read("\n".join([*lines, given.rules]), given.market)
    sort = _NAMES.get(given.sort_by.casefold().strip()) if given.sort_by else None
    if given.sort_by and not sort:
        raise CannotDo(f"{given.sort_by} cannot be measured. {LIST}", "sort_by")
    world = load(ctx, given, YEAR + 1, least=1)
    rules.sort(key=lambda r: r.late)
    wanted = list(dict.fromkeys([*(r.name for r in rules), *([sort] if sort else [])]))
    fitting, failed, unknown = [], dict.fromkeys(map(str, rules), 0), {}
    together: dict = {}
    kinds: dict[str, set[str]] = {}
    for n, (symbol, bars) in enumerate(world.bars.items(), 1):
        if n % 25 == 0:
            ctx.progress(f"{n} of {len(world.bars)} shares measured")
        share, held, lost, out = Share(symbol, given.market, bars, ctx, together), {}, [], False
        for rule in rules:
            value, why = rule.of(share)
            if isinstance(value, str):
                kinds.setdefault(rule.name, set()).add(value)
            if value is None:
                lost.append(f"{rule.title.lower()}: {why}")
            elif rule.fits(value):
                held[rule.name] = value
            else:
                failed[str(rule)] += 1
                out = True
                break
        if out:
            continue
        if lost:
            unknown[symbol] = "; ".join(lost)
            continue
        if sort and sort not in held:
            held[sort] = measure(share, sort)[0]
        fitting.append((symbol, bars.last.close, held))
    lead = next((r for r in rules if isinstance(r, Rule)), None)
    if key := sort or (lead and lead.name):
        up = 1 if sort is None and lead and lead.low is None else -1
        fitting.sort(key=lambda x: (x[2][key] is None, up * (x[2][key] or 0), x[0]))
    judged = len(world.bars) - len(unknown)
    tables = [Table(
        title="Shares that fit",
        columns=["Share", "Close", *(_column(n) for n in wanted)],
        rows=[[s, close, *(_shown(held[n]) for n in wanted)]
              for s, close, held in fitting[: given.top]],
    )] if fitting else []  # fmt: skip
    tables.append(Table(title="First rule that each other share broke", columns=["Rule", "Shares"],
                        rows=[[r, n] for r, n in failed.items()]))  # fmt: skip
    if unknown:
        tables.append(Table(title="Could not be judged", columns=["Share", "What is missing"],
                            rows=[[s, why] for s, why in sorted(unknown.items())]))  # fmt: skip
    notes = ["Figures from accounts are those of the last yearly report that was public that day.",
             *Share.said(together), *world.notes]  # fmt: skip
    if given_set and given.market == "IN":
        notes.insert(0, ready.CHOICE)
    notes += [f"In the words of the source, {name} is one of: {', '.join(sorted(found))}."
              for name, found in kinds.items()]  # fmt: skip
    if len(fitting) > given.top:
        notes.insert(0, f"{len(fitting) - given.top} more shares fit and are not shown.")
    lost_ones = f" For {len(unknown)} a figure is missing." if unknown else ""
    limits = world.limits or ({"status": "partial", "reason_code": "not_all_judged"}
                              if unknown else {})  # fmt: skip
    return Answer(
        headline=f"{len(fitting)} of {judged} shares that could be judged fit all your rules on "
        f"{world.day:%d %b %Y}.{lost_ones}{world.rest}",
        facts=[*world.facts(len(fitting)), Fact(label="Could not be judged", value=len(unknown))],
        tables=[*tables, *world.tables()], notes=notes, output_class="calculation",
        as_of=world.day, market=given.market,
        data={"day": world.day, "fits": [s for s, *_ in fitting], "rules": [str(r) for r in rules],
              "values": {s: held for s, _, held in fitting}, "unknown": unknown,
              "looked_at": len(world.asked), "left_out": world.left},
        **limits,
    )  # fmt: skip


def _column(name: str) -> str:
    if name not in MEASURES:
        return name.capitalize()
    m = MEASURES[name]
    return f"{m.title} {m.unit}".strip()


def _shown(value: float | str | None) -> float | str | None:
    return round(value, 2) if isinstance(value, float | int) else value


class NothingAsked(Given):
    pass


@capability(
    id="screens.measures", service=SERVICE, title="What a filter can measure",
    does="Lists every measure that a filter rule can use, with the way it is worked out",
    items=("skill:finviz-screener",), example={},
)  # fmt: skip
def list_measures(ctx: Context, given: NothingAsked) -> Answer:
    rows = [[group, m.title, m.how, code.replace("_", " "), ", ".join(m.also)]
            for group, held in GROUPS.items() for code, m in held.items()]  # fmt: skip
    return Answer(
        headline=f"A rule can use {len(rows)} measures, and the sector or industry of a company.",
        tables=[Table(title="What a filter can measure", rows=rows,
                      columns=["Group", "Measure", "How it is worked out", "Short name",
                               "Other names"]),
                Table(title="Ready sets for Indian shares", columns=["Set", "Its rules"],
                      rows=[[name, "; ".join(map(str, read(s.rules("IN"))))]
                            for name, s in ready.SETS.items()]),
                Table(title="Sets of the original that are not possible", columns=["Set", "Why"],
                      rows=[[name, why] for name, why in ready.NOT_POSSIBLE.items()])],
        notes=[f"Write one rule on each line, such as: {SHOWN}, or: sector is not bank.",
               "Yearly figures are those of the last yearly report that was public on the day. A "
               "measure whose figures are missing is said for each share, never taken as zero.",
               ready.CHOICE,
               "Not measured. Forecasts, surprises and target prices of analysts, and themes: no "
               "free source has them for India. Free float, holdings and deals of insiders and "
               "funds, options: the exchanges publish them, and no program may fetch them there. "
               "How many shares are still sold short: nobody publishes it. The highest price of "
               "all time: only a year of prices is loaded for a list.",
               "The day of the next results, news and patterns of a chart have services of their "
               "own."],
        output_class="calculation",
    )  # fmt: skip


# From plain words to rules


class Condition(BaseModel):
    field: Literal[
        "pe",
        "roe",
        "debt_to_equity",
        "market_cap_crore",
        "dividend_yield",
        "price_change_1y",
        "promoter_holding",
    ]
    op: Literal["above", "below"]
    value: float


class Filter(BaseModel):
    """The same form as in the model exam, so that a passed exam counts here. A test compares."""

    market: Literal["NSE", "BSE", "US"]
    conditions: list[Condition]
    sort_by: (
        Literal[
            "pe",
            "roe",
            "debt_to_equity",
            "market_cap_crore",
            "dividend_yield",
            "price_change_1y",
            "promoter_holding",
        ]
        | None
    )


class WordsInput(Given):
    question: str = Field(
        min_length=5, max_length=600, description="What you look for, in your own words"
    )


@capability(
    id="screens.read_filter", service=SERVICE, title="Turn words into filter rules",
    does="A model turns your words into exact rules. Nothing is screened: check the rules and use "
    "them in Filter shares by your rules", items=("skill:finviz-screener",),
    example={"question": "Shares with a P/E under 20, ROE over 15% and little debt under 0.5"},
)  # fmt: skip
def read_filter(ctx: Context, given: WordsInput) -> Answer:
    ctx.own("your words")
    said = ctx.model("structured", "filter", given.question, answer=Filter)
    found = Filter.model_validate(said["data"])
    rules, lost = [], []
    for c in found.conditions:
        if c.field in MEASURES:
            rules.append(_rule(f"{c.field} {c.op} {_plain(c.value)}", "IN"))
        else:
            lost.append(c.field.replace("_", " "))
    if not rules:
        raise CannotDo("no rule was found in these words that Finbuzz can measure. "
                       + LIST, "no_rule")  # fmt: skip
    made: Literal["ok", "partial"] = "partial" if lost else "ok"
    notes = ["Compare each rule with what you meant before you use it. Above and below leave the "
             "number itself out: write at least or at most to let it in."]  # fmt: skip
    if lost:
        notes.append(f"Not in the data, so left out: {', '.join(lost)}.")
    if not said["qualified"]:
        notes.append(f"{said['model']} has not passed an exam for this.")
    return Answer(
        headline=f"{len(rules)} rules were read from your words."
        + (f" Left out, because it is not in the data: {', '.join(lost)}." if lost else ""),
        tables=[Table(title="Rules, one on each line", columns=["Rule"],
                      rows=[[str(r)] for r in rules])],
        notes=notes, output_class="commentary", status=made,
        reason_code="left_out" if lost else "", data={"rules": "\n".join(map(str, rules))},
    )  # fmt: skip
