"""What a heading or a cell says about its money: which currency, and in lakhs or in crores."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

TIMES = {
    "": 1, "thousand": 10**3, "lakh": 10**5, "million": 10**6, "crore": 10**7, "billion": 10**9,
    "trillion": 10**12, "lakh crore": 10**12, "thousand crore": 10**10,
}  # fmt: skip
_TIMES_WORDS = {
    "thousand crore": r"(?:thousand|'?000)\s{0,3}(?:crores?|crs?\b)",
    "lakh crore": r"(?:lakhs?|lacs?)\s{0,3}(?:crores?|crs?\b)",
    "thousand": r"thousands?|['’]?000s?\b|k\b", "lakh": r"lakhs?|lacs?",
    "crore": r"crores?|crs?\b\.?", "million": r"millions?|mn\b|mio\b|mln\b",
    "billion": r"billions?|bn\b|bln\b", "trillion": r"trillions?|tn\b",
}  # fmt: skip
_MONEY_WORDS = {
    "INR": r"₹|`|rs\b\.?|inr\b|(?:indian\s)?rupees?\b|रुपये|रुपए|रु\.?",
    "USD": r"us\$|us\sdollars?\b|usd\b|dollars?\b|\$", "EUR": r"€|eur\b|euros?\b",
    "GBP": r"£|gbp\b|pounds?\b", "JPY": r"¥|jpy\b|yen\b", "AED": r"aed\b|dirhams?\b",
    "SGD": r"s\$|sgd\b", "HKD": r"hk\$|hkd\b", "AUD": r"a\$|aud\b", "CAD": r"c\$|cad\b",
    "CHF": r"chf\b", "CNY": r"cny\b|rmb\b",
}  # fmt: skip


def _either(words: dict[str, str], name: str) -> str:
    return "|".join(f"(?P<{name}{i}>{w})" for i, w in enumerate(words.values()))


_MONEY = rf"(?:{_either(_MONEY_WORDS, 'm')})"
_TIMES = rf"(?:{_either(_TIMES_WORDS, 't')})"
_G = r"[\s.:,/-]{0,3}"
# Only words that declare: "Rs in crore", "₹ Cr", "(in million)". "Rs 300 crore" is an amount.
_DECLARED = [
    re.compile(rf"(?<![\w$]){_MONEY}{_G}(?:in\s{{1,3}})?{_G}{_TIMES}(?!\w)", re.I),
    re.compile(rf"\bin{_G}{_MONEY}?{_G}{_TIMES}(?!\w)", re.I),
    re.compile(rf"[(\[]\s{{0,3}}{_TIMES}\s{{0,3}}[)\]]", re.I),
    re.compile(rf"[(\[]\s{{0,3}}(?:in\s{{1,3}})?{_MONEY}\s{{0,3}}[)\]]", re.I),
    re.compile(rf"\bin\s{{1,3}}{_MONEY}(?!\w)", re.I),
]
CURRENCIES = frozenset(_MONEY_WORDS)
_ONLY_MONEY = re.compile(_MONEY, re.I)
_ANY_MONEY = re.compile(rf"(?<![\w$]){_MONEY}(?!\w)", re.I)
_DIGITS = r"\d{1,3}(?:,\d{2,3}){1,9}(?:\.\d{0,12})?|\d{1,24}(?:\.\d{0,12})?|\.\d{1,12}"
_AMOUNT = re.compile(
    rf"(?P<open>\()?\s{{0,3}}(?P<sign>[-−–+])?\s{{0,3}}(?:{_MONEY}\s{{0,3}})?(?P<sign2>[-−–])?"
    rf"(?P<digits>{_DIGITS})\s{{0,3}}(?:{_TIMES})?\s{{0,3}}(?P<after>/-|inr|usd|rupees?|dollars?)?"
    r"\s{0,3}(?P<percent>%)?\s{0,3}(?P<close>\))?",
    re.I,
)
_LONGEST = 60
_MINUS_INSIDE = re.compile(r"^([^\d()]{1,9})\(([^()]{1,40})\)$")
"""$(210) is the same as ($210)."""
_NEAR = 20


@dataclass(frozen=True)
class Unit:
    currency: str = ""
    """INR, USD and so on. Empty when nothing says it."""
    times: str = ""
    """lakh, crore, ... Empty for single rupees or dollars."""

    @property
    def factor(self) -> Decimal:
        return Decimal(TIMES[self.times])

    @property
    def money(self) -> str:
        """Only rupees are counted in lakhs and crores."""
        return self.currency or ("INR" if "lakh" in self.times or "crore" in self.times else "")


@dataclass(frozen=True)
class Amount:
    value: Decimal
    """As it is written, without its scale."""
    unit: Unit
    percent: bool = False


def declared(text: str, *, header: bool = False) -> list[Unit]:
    """What a text declares, in its order. In the header of a column a bare "INR" is enough."""
    spans: list[tuple[int, int, Unit]] = []
    for pattern in [*_DECLARED, *([_ANY_MONEY] if header else [])]:
        for m in pattern.finditer(text):
            if not any(a < m.end() and m.start() < b for a, b, _ in spans):
                spans.append((m.start(), m.end(), _unit(m)))
    return [unit for _, _, unit in sorted(spans, key=lambda x: x[0])]


def without(text: str, *, header: bool = False) -> str:
    """The text without the words that declare a unit."""
    for pattern in [*_DECLARED, *([_ANY_MONEY] if header else [])]:
        text = pattern.sub(" ", text)
    return text


def code(text: str) -> str:
    """The currency that a cell of its own names. "" when it names none. A word that is not known
    stays itself, so that nobody counts it as rupees."""
    text = text.strip(" \t.:()[]")
    if m := _ONLY_MONEY.fullmatch(text):
        return _unit(m).currency
    return "" if text in ("", "-") or amount(text) else text.upper()[:12]


def agreed(units: list[Unit]) -> Unit | None:
    """One unit when all the words fit together: "(Rs)" and "(in lakh)" are lakhs of rupees."""
    money = {u.currency for u in units} - {""}
    times = {u.times for u in units} - {""}
    if len(money) > 1 or len(times) > 1:
        return None
    return Unit(next(iter(money), ""), next(iter(times), ""))


_MONEY_BEFORE = re.compile(rf"(?<![\w$])({_MONEY})\s{{0,3}}$", re.I)
_MONEY_AFTER = re.compile(rf"\s{{0,9}}({_MONEY})(?!\w)", re.I)


def money_before(text: str, end: int) -> re.Match | None:
    """The currency right before a number that starts at `end`."""
    return _MONEY_BEFORE.search(text, max(0, end - _NEAR), end)


def money_after(text: str, start: int) -> re.Match | None:
    return _MONEY_AFTER.match(text, start)


def currency(m: re.Match) -> str:
    return _unit(m).currency


def _unit(m: re.Match) -> Unit:
    found = m.groupdict()
    money = next((n for i, n in enumerate(_MONEY_WORDS) if found.get(f"m{i}")), "")
    times = next((n for i, n in enumerate(_TIMES_WORDS) if found.get(f"t{i}")), "")
    return Unit(money, times)


def amount(text: str) -> Amount | None:
    """An amount with its own currency and scale: "$150", "2.5 lakh", "(1,200.00)"."""
    text = _MINUS_INSIDE.sub(r"(\1\2)", text.strip()[: _LONGEST + 1])
    m = _AMOUNT.fullmatch(text) if len(text) <= _LONGEST else None
    if m is None or bool(m["open"]) != bool(m["close"]) or (m["sign"] and m["sign2"]):
        return None
    if "," in m["digits"] and not re.fullmatch(r"[\d,]{1,40},\d{3}(?:\.\d{0,12})?", m["digits"]):
        return None
    unit = _unit(m)
    if (after := (m["after"] or "").lower()) and after != "/-":
        said = "INR" if after.startswith(("inr", "rup")) else "USD"
        if unit.currency not in ("", said):
            return None
        unit = Unit(said, unit.times)
    value = Decimal(m["digits"].replace(",", ""))
    minus = bool(m["open"]) or (m["sign"] or m["sign2"] or "+") != "+"
    return Amount(-value if minus else value, unit, bool(m["percent"]))
