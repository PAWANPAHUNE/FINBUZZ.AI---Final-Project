"""Dated Indian market rules from the files in rules/. Asking for a day without a rule is a gap.

rule = rulebook.value("stt.delivery.buy", on=date(2025, 3, 1))
rule.value, rule.unit, rule.verified, rule.link
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, date, datetime, time
from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.data import titles
from finbuzz.data.contracts import DataGap, Rule

FOLDER = Path(__file__).with_name("rules")
# Our own short notes of public facts, each with a link to the official page.
RIGHTS = Rights(
    store=True, display_owner=True, display_others=True, ai_process=True, derive=True,
    redistribute=True, paper_trading=True, mcp_deliver=True, external_ai=True,
)  # fmt: skip


class Entry(BaseModel):
    """One line of a rule file, exactly as written there."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=r"^[a-z0-9_]+(\.[a-z0-9_]+)+$")
    value: bool | float | str | list
    unit: str
    start: date | None = Field(alias="from")
    end: date | None = Field(alias="to")
    source: str = Field(pattern=r"^https://")
    verified: bool
    checked: date
    note: str = ""
    not_used: str = ""
    """Why no calculation reads it. Empty: one does, and a test looks for it."""

    @model_validator(mode="after")
    def _in_order(self) -> Entry:
        if self.start and self.end and self.end < self.start:
            raise ValueError(f"{self.name} ends before it starts")
        return self


def load(folder: Path = FOLDER) -> dict[str, list[Entry]]:
    """Every entry by name, oldest first. Two rules for one day are refused."""
    found: dict[str, list[Entry]] = {}
    for file in sorted(folder.glob("*.yaml")):
        for raw in yaml.safe_load(file.read_text(encoding="utf-8")) or []:
            entry = Entry.model_validate(raw)
            found.setdefault(entry.name, []).append(entry)
    for name, entries in found.items():
        entries.sort(key=lambda e: e.start or date.min)
        for older, newer in zip(entries, entries[1:], strict=False):
            if older.end is None or newer.start is None or newer.start <= older.end:
                raise ValueError(f"two rules called {name} apply on the same day")
    return found


@cache
def _held() -> dict[str, list[Entry]]:
    return load()


def names() -> list[str]:
    return sorted(_held())


def not_used(name: str) -> str:
    return _held()[name][-1].not_used


def history(name: str) -> list[Rule]:
    """Every period we know of, oldest first."""
    if name not in _held():
        raise DataGap("unknown_rule", f"the rule book has no rule called {name}")
    return [_rule(entry) for entry in _held()[name]]


# What people write -> the words in the names of the rules. Longer ones first.
PHRASES = (
    ("securities transaction tax", "stt"), ("transaction tax", "stt"),
    ("public provident fund", "ppf"), ("employees' provident fund", "epf"),
    ("employees provident fund", "epf"), ("employee provident fund", "epf"),
    ("provident fund", "provident"), ("sukanya samriddhi yojana", "ssy"),
    ("sukanya samriddhi", "ssy"), ("senior citizens savings scheme", "scss"),
    ("senior citizen savings scheme", "scss"), ("senior citizens' savings scheme", "scss"),
    ("national savings certificate", "nsc"), ("national pension system", "nps"),
    ("kisan vikas patra", "kvp"), ("post office", "post_office"), ("postal", "post_office"),
    ("sovereign gold bond", "sgb"), ("gold bond", "sgb"), ("lot size", "lot"),
    ("bank nifty", "niftybank"), ("nifty bank", "niftybank"), ("nifty next 50", "niftynext50"),
    ("nifty 50", "nifty50"), ("long term", "long_term"), ("long-term", "long_term"),
    ("short term", "short_term"), ("short-term", "short_term"), ("f&o", "fo"),
    ("trading holiday", "holiday"), ("market holiday", "holiday"), ("trading day", "holiday"),
    ("tax-free", "tax free"),
)  # fmt: skip
ALSO = {
    "ltcg": "long_term", "stcg": "short_term", "derivative": "future", "derivatives": "future",
    "futures": "future", "options": "option", "holiday": "holidays", "expire": "expiry",
    "expires": "expiry", "sold": "sell", "selling": "sell", "sale": "sell", "bought": "buy",
    "buying": "buy", "purchase": "buy", "dividends": "dividend", "slab": "slabs", "tds": "deducted",
    "brokerage": "broker", "nifty": "nifty50", "banknifty": "niftybank", "finnifty": "niftyfinserv",
    "limit": "most", "maximum": "most", "minimum": "least", "threshold": "above", 
    "open": "holidays", "closed": "holidays", "shut": "holidays", "exempt": "free",
    "exempted": "free", "exemption": "free", "stock": "equity",
    "stocks": "equity", "weekly": "weekly",
}  # fmt: skip
SKIP = {
    *("what", "was", "is", "are", "were", "the", "a", "an", "of", "on", "in", "for", "to", "at"),
    *("and", "or", "my", "how", "much", "many", "when", "which", "do", "does", "value", "today"),
    *("now", "rule", "rules", "india", "indian", "i", "me", "from", "by", "be", "it", "if", "with"),
    *("current", "currently", "latest", "present", "please", "tell", "show", "apply", "applied"),
    *("applies", "pay", "paid", "gain", "gains", "capital", "share", "shares", "market", "size"),
    *("scheme", "schemes", "account", "accounts"),
    *(m for m in ("day", "days", "date", "year", "years", "per", "each", "trade", "trades")),
}
# An expiry day is kept for each exchange, and people ask for it by the index.
EXCHANGE = {
    "nifty50": "nse", "niftybank": "nse", "niftyfinserv": "nse", "niftymidselect": "nse",
    "niftynext50": "nse", "sensex": "bse", "bankex": "bse",
}  # fmt: skip
HAS_WEEKLY = {"nifty50", "sensex"}
"""Of these one may say on which day a week ends. For the others the rule about it comes first."""
ANY_CONTRACT = {"option", "future", "fo", "monthly", "contract", "contracts", "index", "next"}
# Banks have such accounts and deposits too, at other rates.
ONLY_NAMED = {"post_office"}
# These say what kind of value is wanted, not of what.
WEAK = {
    *("income", "tax", "taxes", "charge", "charges", "rate", "rates", "fee", "fees", "duty"),
    "percent",
}  # fmt: skip


_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_ISO = re.compile(r"\b((?:19|20)\d\d)-(\d{1,2})-(\d{1,2})\b")
_DAY_FIRST = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MONTH},?\s+((?:19|20)\d\d)\b", re.I)
_MONTH_FIRST = re.compile(rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+((?:19|20)\d\d)\b", re.I)
_MONTH_ALONE = re.compile(
    r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b"
)
YEAR = re.compile(r"\b(?:19|20)\d\d\b")


def day_in(text: str) -> date | None:
    """The day a question names. A year without a day, or two days, is not guessed: DataGap."""
    parts = [(int(y), int(m), int(d)) for y, m, d in _ISO.findall(text)]
    parts += [
        (int(y), _MONTHS.index(m.lower()) + 1, int(d)) for d, m, y in _DAY_FIRST.findall(text)
    ]
    parts += [(int(y), _MONTHS.index(m.lower()) + 1, int(d))
              for m, d, y in _MONTH_FIRST.findall(text)]  # fmt: skip
    try:
        days = {date(*p) for p in parts}
    except ValueError:
        days = set()
    if len(days) == 1:
        return days.pop()
    if days or parts or YEAR.search(text):
        raise DataGap("which_day", "the question names a time but not one clear day. Fill in the "
                      "day the rule must apply to")  # fmt: skip
    return None


def _words(text: str) -> list[str]:
    said = f" {text.lower()} "
    for phrase, ours in PHRASES:
        said = re.sub(rf"\b{re.escape(phrase)}s?\b", ours, said)
    for pattern in (_ISO, _DAY_FIRST, _MONTH_FIRST, YEAR, _MONTH_ALONE):
        said = pattern.sub(" ", said)
    words = [w.strip("?.,!()'\"").removesuffix("'s") for w in said.replace("/", " ").split()]
    return [ALSO.get(w, w) for w in words if w and w not in SKIP]


def _parts(name: str) -> set[str]:
    parts = {*name.split("."), *name.replace("_", ".").split(".")}
    for term in ("long", "short"):
        parts |= {f"{term}_term"} if {term, "term"} <= parts else set()
    return parts | {"provident"} if parts & {"ppf", "epf"} else parts


def search(text: str) -> list[str]:
    """Names of the rules that fit every word, best first. A word that a rule does not know may be
    what the question is about, so a rule that fits only the others is no answer."""
    words = _words(text)
    weak = {w for w in words if w in WEAK}
    wanted = {w for w in words if w not in WEAK}
    before = []
    if "expiry" in wanted:
        if "weekly" in wanted and wanted & EXCHANGE.keys() - HAS_WEEKLY:
            before = ["fo.weekly_expiry_indices"]
        wanted = {EXCHANGE.get(w, w) for w in wanted - ANY_CONTRACT}
        wanted -= {"weekly"} if wanted & {"nse", "bse"} else set()
    ranked = []
    for name in _held():
        parts = _parts(name)
        if parts & ONLY_NAMED - wanted:
            continue
        if wanted and wanted <= parts:
            ranked.append((-sum(w in parts for w in weak), len(parts), name))
    return before + [name for *_, name in sorted(ranked)]


def unknown(text: str) -> list[str]:
    """The words of a question that are in no rule."""
    held = set().union(*(_parts(n) for n in _held()))
    return [w for w in dict.fromkeys(_words(text)) if w not in WEAK and w not in held]


def value(name: str, on: date | None = None) -> Rule:
    """The rule in force on that day; None means today."""
    day = on or date.today()
    periods = history(name)
    for rule in periods:
        if (rule.start is None or rule.start <= day) and (rule.end is None or day <= rule.end):
            return rule
    text = f"the rule book has nothing for {day:%d %b %Y} on: {titles.of_rule(name)}"
    if past := [r for r in periods if r.end and r.end < day]:
        text += f"; until {past[-1].end:%d %b %Y} it was {past[-1].value} {past[-1].unit}"
    elif periods[0].start:
        text += f"; it starts on {periods[0].start:%d %b %Y}"
    raise DataGap("no_rule_for_day", text)


def ours(what: str) -> SourceRef:
    """For facts about Finbuzz itself, such as a list of its sources."""
    return SourceRef(
        provider="finbuzz", dataset=what, licence_id="finbuzz-notes", rights=RIGHTS,
        retrieved_at=datetime.now(UTC),
    )  # fmt: skip


UNCHECKED = "Not yet compared with the official page."


def _rule(entry: Entry) -> Rule:
    text = entry.model_dump_json()
    note = entry.note if entry.verified else f"{UNCHECKED} {entry.note}".strip()
    return Rule(
        name=entry.name, value=entry.value, unit=entry.unit, start=entry.start, end=entry.end,
        link=entry.source, verified=entry.verified, note=note,
        source=SourceRef(
            provider="rulebook", dataset=entry.name, licence_id="finbuzz-notes", rights=RIGHTS,
            retrieved_at=datetime.combine(entry.checked, time(), UTC),
            hash=hashlib.sha256(text.encode()).hexdigest(),
        ),
    )  # fmt: skip
