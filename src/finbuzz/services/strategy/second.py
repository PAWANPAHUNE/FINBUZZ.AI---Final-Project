"""A second reading of the person's words, by code alone and without the rule in view.

It knows only plain ways of saying that something is above or below something else: "9 EMA crosses
above 21 EMA", "RSI 30 se neeche", "10% below its 52 week high". What it reads must be what the
rule compares. What it cannot read is not wrong, but nobody has confirmed it: the person is told
how the rule reads it. So a comparison is silent only when two readings agree.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from decimal import Decimal
from typing import NamedTuple

from finbuzz.quant.formula import Call, Compare, Join, Math, Minus, Name, Node
from finbuzz.quant.formula import Number as Num
from finbuzz.services.strategy import meaning, named
from finbuzz.services.strategy.meaning import OTHER, Sign, exact
from finbuzz.services.strategy.said import MONTH, QUARTER, WEEK, YEAR, Said

Key = tuple
"""What stands on one side: ("average", 20), ("rsi", 14), ("price",), ("number", 30)."""
PRICE: Key = ("price",)
VOLUME: Key = ("volume",)
MACD: Key = ("macd",)


class Pair(NamedTuple):
    one: Key
    other: Key
    part: Decimal = Decimal(1)
    """`one` is held against so much of `other`."""


# What the rule compares

TURNOVER: Key = ("turnover",)


def _side(node: Node) -> tuple[Decimal, Key]:
    match node:
        case Num(value=v):
            return Decimal(1), ("number", exact(v))
        case Minus(of=Num(value=v)):
            return Decimal(1), ("number", -exact(v))
        case Math(sign="*", left=a, right=b) if isinstance(a, Num) or isinstance(b, Num):
            by, of = (a, b) if isinstance(a, Num) else (b, a)
            part, key = _side(of)
            return part * exact(by.value), key  # type: ignore[union-attr]
        case Math(sign="/", left=a, right=Num(value=v)) if v:
            part, key = _side(a)
            return part / exact(v), key
    return Decimal(1), _key(node)


def _key(node: Node) -> Key:
    match node:
        case Name(name="close" | "price"):
            return PRICE
        case Name(name=name):
            return (name,)
        case Call(name="lag", args=(of, Num(value=1))) if isinstance(of, Call) and of.name in (
            "highest", "lowest"):  # fmt: skip
            return _key(of)
        case Call(name="lag", args=(of, Num(value=n))):
            return ("before", int(n), _key(of))
        case Call(name="highest", args=(Name(name="high" | "close"), Num(value=n))):
            return ("high", int(n))
        case Call(name="lowest", args=(Name(name="low" | "close"), Num(value=n))):
            return ("low", int(n))
        case Call(name="sma" | "ema", args=(of, Num(value=n))):
            inner = _key(of)
            if inner == MACD and n == 9:
                return ("signal",)
            if inner == TURNOVER:
                return TURNOVER  # Over how many days is told in a line of its own.
            return ("average", int(n), *(() if inner == PRICE else inner))
        case Call(name=name, args=(Name(name="close"), Num(value=n))):
            return (name, int(n))
        case Call(name=name, args=args):
            return (name, *(int(a.value) if isinstance(a, Num) else _key(a) for a in args))
        case Math(sign="-", left=Call(name="ema", args=(Name(name="close"), Num(value=12))),
                  right=Call(name="ema", args=(Name(name="close"), Num(value=26)))):  # fmt: skip
            return MACD
        case Math(sign="-" | "+" as sign, left=Call(name="sma", args=(Name(name="close"),
                  Num(value=n))), right=right):  # fmt: skip
            by, of = _side(right)
            if of == ("stdev", int(n)):
                return ("band", sign, int(n), by)
        case Math(sign="*", left=a, right=b) if {_key(a), _key(b)} == {PRICE, VOLUME}:
            return TURNOVER
        case Math(sign=sign, left=a, right=b):
            if sign == "-" and _key(a) == MACD and _key(b) == ("signal",):
                return ("histogram",)
            return (sign, _side(a), _side(b))
        case Minus(of=of):
            return ("minus", _key(of))
    return ("other", repr(node))


def compared(node: Compare) -> dict[Pair, Sign]:
    """The two sides in every way of writing that means the same, each with its sign."""
    way: Sign = node.sign[0]  # type: ignore[assignment]
    (a, one), (b, other) = _side(node.left), _side(node.right)
    if one[0] == "number" and other[0] != "number":
        a, one, b, other, way = b, other, a, one, _turned(way)
    if one[0] == "volume_ratio" and other[0] == "number":
        return _both(Pair(VOLUME, ("average", one[1], "volume"), other[1]), way)
    if one[0] == "zscore" and other[0] == "number":
        sign = "-" if other[1] < 0 else "+"
        return _both(Pair(PRICE, ("band", sign, one[1], abs(other[1]))), way)
    if other == ("number", Decimal(0)) and one[0] == "-":
        (c, left), (d, right) = one[1], one[2]
        if c != d:
            return _both(Pair(left, right, d / c), way) if c else {}
        a, one, b, other = c, left, d, right
    if other[0] == "number" and one[0] == "/":
        (c, left), (d, right) = one[1], one[2]
        return _both(Pair(left, right, other[1] * d / (a * c)), way) if a and c else {}
    is_macd = {one, other} == {("average", 12), ("average", 26)} and not meaning.calls(node, "sma")
    if is_macd and one == ("average", 26):
        one, other, way = other, one, _turned(way)
    if is_macd:
        return {Pair(MACD, ("number", Decimal(0))): way, **_both(Pair(one, other), way)}
    if other[0] == "number":
        return {Pair(one, other): way}
    return _both(Pair(one, other, b / a), way) if a and b else {}


def _turned(way: Sign) -> Sign:
    return OTHER.get(way, way)


def _both(pair: Pair, way: Sign) -> dict[Pair, Sign]:
    turned = Pair(pair.other, pair.one, 1 / pair.part) if pair.part else pair
    return {turned: _turned(way), pair: way}


def _either(pair: Pair) -> set[Pair]:
    return set(_both(pair, ">"))


# What the words compare

_N = r"(?P<n>\d+)"
_DEVIATION = r"(?:standard deviations?|std\.? ?dev\w*|sigma|sd)"
_UNIT = (
    r"(?:[- ]?(?P<unit>days?|d|din|dino|sessions?|weeks?|w|hafte|months?|m|mahine|years?|y|saal))?"
)
_KIND = r"(?:ke |ka |ki |simple |exponential |moving |smoothed |closing |its )*"
_AVERAGE = r"(?:d?ema|[sd]?ma|moving average|average|avg|ausat|averages|mean)\b"
_WORDS: tuple[tuple[str, str], ...] = (
    ("histogram", r"\b(?:macd )?histogram\b"),
    ("signal", r"\b(?:its |the )?signal(?: line)?\b"),
    ("macd", r"\bmacd(?: line)?\b"),
    ("bands", rf"\b(?P<n>\d+(?:\.\d+)?) {_DEVIATION} (?:below|above)\b"),
    ("band", r"\b(?P<which>lower|upper|middle|mid)(?: bollinger)?(?: bands?)\b"
             r"(?: ?\( ?(?P<days>\d+) ?, ?(?P<by>\d+(?:\.\d+)?) ?\))?|"
             r"\bbands? (?:ke |ka )?(?P<which_>lower|upper|middle)\b"),
    ("rsi", rf"\b{_N}[- ]?(?:day|d|period)?s?[- ]?rsi\b"),
    ("rsi", rf"\brsi ?\( ?{_N} ?\)"),
    ("rsi", rf"\brsi (?:of |over )?{_N}(?: days?)?(?= (?:is |goes |falls |drops |crosses )*"
            r"(?:above|below|under|over|less|more|<|>)| ?[<>])"),
    ("rsi", r"\brsi\b"),
    ("volumes", rf"\b{_N}{_UNIT}[- ]?(?:average|avg|mean) (?:daily )?(?:volume|turnover)\b"),
    ("atr", rf"\b{_N}[- ]?(?:day|d)?s?[- ]?atr\b"),
    ("average", rf"\b{_N}{_UNIT}[- ]?{_KIND}{_AVERAGE}"),
    ("average", rf"\b(?:d?ema|[sd]?ma) ?\(? ?{_N}\b ?\)?"),
    ("average", rf"\b{_AVERAGE[:-2]} (?:of|over) (?:the )?(?:last |past )?{_N}{_UNIT}\b"),
    ("average", rf"(?<=above |below |under )(?:its |the |their )?{_N}[- ]?(?:day|d)\b"
                r"(?! (?:high|low))"),
    ("turnover", r"\b(?:avg |average )?(?:daily )?turnover\b"),
    ("usual", r"\b(?:its |the )?(?:average|avg|usual|normal)\b"),
    ("high", rf"\b{_N}{_UNIT}[- ]?(?:ke |ka |closing )*high\b"),
    ("low", rf"\b{_N}{_UNIT}[- ]?(?:ke |ka |closing )*low\b"),
    ("high", rf"\bhigh(?:est)?(?: price)? (?:of|in|over) (?:the )?(?:last |past )?{_N}{_UNIT}\b"),
    ("low", rf"\blow(?:est)?(?: price)? (?:of|in|over) (?:the )?(?:last |past )?{_N}{_UNIT}\b"),
    ("high", r"\b(?P<unit>year|month|week|quarter|annual)(?:ly|'s)? high\b"),
    ("low", r"\b(?P<unit>year|month|week|quarter|annual)(?:ly|'s)? low\b"),
    ("before", r"\b(?:yesterday(?:'?s)?|(?:the )?(?:previous|prior|last|prev)(?: day)?(?:'s)?|"
               r"kal ka|kal ke) (?P<of>high|low|open|close|closing|volume)\b"),
    ("before", r"\b(?P<of>high|low|open|close|volume) of (?:yesterday|the previous day)\b"),
    ("before", rf"\b(?P<of>close|high|low|price) (?:of )?{_N} days (?:ago|before|back)\b"),
    ("figures", r"(?!)"),
    ("open", r"\b(?:its |the |day's |today's )?open(?:s|ing)?\b"),
    ("highest", r"\b(?:(?:the |its )?day(?:'s)? |today's )high\b"),
    ("lowest", r"\b(?:(?:the |its )?day(?:'s)? |today's )low\b"),
    ("atr", r"\batr\b"),
    ("volume", r"\bvolumes?\b"),
    ("price", r"\b(?:prices?|priced|clos(?:e|es|ed|ing)|cmp|ltp|bhav|trad(?:es|ing))\b"),
    ("way", r"\b(?P<behind>(?:ke|se|ki) )?(?:cross(?:es|ed|ing)?(?: (?:back )?(?:above|below|over|"
            rf"under))?|{meaning.ABOVE}|{meaning.BELOW})\b|[<>]=?"),
    ("break", r"\b(?:break(?:s|ing)?(?: (?:above|below|out of))?|broke|broken|"
              r"t(?:od|oot|ut)(?!ay)\w*|touch(?:es|ed|ing)?|hits?|at|makes?|making|made|new|naya)\b"),
    ("zero", r"\bzero\b"),
)  # fmt: skip
_LEXER = [(name, re.compile(pattern)) for name, pattern in _WORDS]
_SIZE = {"d": 1, "s": 1, "w": WEEK, "h": WEEK, "m": MONTH, "q": QUARTER, "y": YEAR, "a": YEAR}
_THINGS = frozenset(("histogram", "signal", "macd", "bands", "band", "rsi", "average", "volumes",
                     "usual", "high", "low", "before", "open", "highest", "lowest", "volume",
                     "turnover", "atr", "price", "zero", "figure"))  # fmt: skip


class Word(NamedTuple):
    kind: str
    at: tuple[int, int]
    key: Key = ()
    said: Said | None = None
    is_behind: bool = False


def _days(hit: re.Match) -> int:
    held = hit.groupdict()
    count = int(held.get("n") or 1)
    unit = (held.get("unit") or "d")[0]
    unit = "y" if (held.get("unit") or "").startswith("saal") else unit
    return YEAR if (count, unit) in ((52, "w"), (52, "h")) else count * _SIZE[unit]


def _thing(name: str, hit: re.Match) -> Key:
    held = hit.groupdict()
    match name:
        case "turnover":
            return TURNOVER
        case "histogram" | "signal" | "macd" | "open" | "volume" | "price" | "usual":
            return (name,)
        case "highest" | "lowest":
            return ({"highest": "high", "lowest": "low"}[name],)
        case "atr":
            return ("atr", int(held.get("n") or 14))
        case "volumes":
            return ("average", _days(hit), "volume")
        case "zero":
            return ("number", Decimal(0))
        case "band":
            which = held["which"] or held["which_"]
            sign = {"lower": "-", "upper": "+"}.get(which)
            days, by = int(held.get("days") or 20), Decimal(held.get("by") or 2)
            return ("band", sign, days, by) if sign else ("average", days)
        case "bands":
            return ("deviations", Decimal(held["n"]))
        case "rsi":
            return ("rsi", int(held.get("n") or 14))
        case "average" | "high" | "low":
            return (name, _days(hit))
        case "before":
            of = {"close": PRICE, "closing": PRICE, "price": PRICE}.get(held["of"], (held["of"],))
            return ("before", int(held.get("n") or 1), of)
    return ()


_FROM_A_SIDE = re.compile(r"\bfrom (?:above|below|under|over|neeche|upar)\b")


def _read(text: str, start: int, said: list[Said]) -> list[Word]:
    """The words that this reading knows, in their order. Longer names win: they come first."""
    taken = [False] * len(text)
    for hit in _FROM_A_SIDE.finditer(text):  # "Crosses it from below"
        taken[slice(*hit.span())] = [True] * len(hit[0])
    for hit in named.INDEX.finditer(text):  # The 50 of Nifty 50 is no level.
        taken[slice(*hit.span())] = [True] * len(hit[0])
    found: list[Word] = []

    def put(word: Word, a: int, b: int) -> None:
        if not any(taken[a:b]):
            taken[a:b] = [True] * (b - a)
            found.append(word)

    for name, pattern in _LEXER:
        for hit in pattern.finditer(text):
            behind = name == "way" and bool(hit["behind"])
            put(Word(name, hit.span(), _thing(name, hit), None, behind), *hit.span())
        if name == "figures":  # In the words above they are periods and no levels.
            for s in said:
                a, b = s.at[0] - start, s.at[1] - start
                if 0 <= a < b <= len(text) and s.kind != "bps":
                    put(Word("figure", (a, b), ("number", s.value), s), a, b)
    return sorted(found, key=lambda w: w.at)


class Reading(NamedTuple):
    pairs: set[Pair]
    """Each is one way to mean the words."""
    is_sure: bool
    """Whether a rule that compares none of these says something else."""
    ways: dict[Pair, Sign] = {}  # noqa: RUF012
    """Which side is the higher one, where the words say it."""


_NOTHING = Reading(set(), False)
_RISING = re.compile(r"\b(?:rising|rises|increasing|going up|badh rah\w+|sloping up)\b")
_FALLING = re.compile(r"\b(?:falling|decreasing|going down|gir rah\w+|sloping down)\b")
_DAY_TO_DAY = re.compile(
    r"\bclos\w+ (?:up|down)\b|\b(?:today|in (?:a|one) day|aaj|yesterday|kal|daily)\b"
)
_GAP = re.compile(r"\bgap(?:s|ped)?[- ]?(up|down)\b")


def read(pieces: list[tuple[int, str]], said: list[Said]) -> list[list[Reading]]:
    """What each piece compares. A piece without a thing or a way of its own shares those of the
    one before it: "above the 20 dma and 50 dma"."""
    words = [_read(text, start, said) for start, text in pieces]
    made: list[list[Reading]] = []
    before: Key | None = None
    for n, (_, text) in enumerate(pieces):
        is_open = words[n] and not re.search(r"\w", text[words[n][-1].at[1] :])
        own = _listed(words, n) if is_open else words[n]
        special = [Reading(found, True) for way in _SPECIAL if (found := way(text, own))]
        if special:
            made.append(special)
            before = None
            continue
        one, before = _one(text, own, before)
        made.append([one])
    return made


_LISTED = ("average", "high", "low")


def _listed(words: list[list[Word]], n: int) -> list[Word]:
    """ "Above the 50, 100 and 200 dma": the last one says what the others are."""
    own = words[n]
    if not own or own[-1].kind != "figure" or own[-1].said.kind != "plain":  # type: ignore
        return own
    if any(w.kind in ("rsi", "atr", "volume", "macd") for w in own):
        return own  # "RSI below 30 and 20 DMA above ..."
    for later in words[n + 1 :]:
        if not later or later[0].kind not in ("figure", *_LISTED):
            return own
        if later[0].kind in _LISTED:
            days = int(own[-1].said.value)  # type: ignore[union-attr]
            return [*own[:-1], Word(later[0].kind, own[-1].at, (later[0].kind, days))]
        if len(later) > 1:
            return own
    return own


_CROSS_OF = re.compile(r"\bcross(?:over|ing)? (?:of|between)\b")


def _one(text: str, words: list[Word], before: Key | None) -> tuple[Reading, Key | None]:
    if _PARTLY.search(text) and not any(w.said and w.said.kind != "days" for w in words):
        return _NOTHING, None  # A figure in words that the piece holds only a half of.
    if _CROSS_OF.search(text):
        return _NOTHING, None  # "A golden cross of the 50 and the 200 day average".
    things = [w for w in words if w.kind in _THINGS]
    ways = [w for w in words if w.kind == "way"] or [w for w in words if w.kind == "break"][:1]
    if not ways:
        if before and len(things) == 1 and things[0].kind in ("average", "figure", "high", "low"):
            return Reading(_pairs(before, things, None), True), before
        if len(things) == 1 and things[0].kind in ("average", "high", "low", "band"):
            return Reading(_pairs(PRICE, things, None), False), None  # "Exit on the 20 day low".
        return _NOTHING, things[0].key if len(things) == 1 else None
    if len(ways) > 1:
        chain = _chain(things, ways)
        return (Reading(chain, True) if chain else _NOTHING), None
    way = ways[0]
    ahead = [w for w in things if w.at[1] <= way.at[0]]
    behind = [w for w in things if w.at[0] >= way.at[1]]
    beside = [w for w in ahead if w.said and w.said.kind == "percent" and _is_beside(text, w, way)]
    by = beside[-1].said if beside and behind else None
    if by:
        ahead = [w for w in ahead if w is not beside[-1]]
    if way.is_behind or not behind:
        ahead, behind = ahead[:-1], ahead[-1:]  # "200 dma ke upar", "the 5 day low is broken".
        ahead = [w for w in ahead if w.kind != "figure"]
    if not behind or len(ahead) > 1 and way.kind == "way" and not _one_thing(ahead):
        return _NOTHING, None
    return _against(text, way, ahead, behind, by, before)


def _chain(things: list[Word], ways: list[Word]) -> set[Pair]:
    """ "50 DMA > 100 DMA > 200 DMA"."""
    if any(w.kind not in ("price", *_LISTED) for w in things):
        return set()  # "RSI below 30 only when Nifty is above 200 DMA" are two things.
    order = [w.kind == "way" for w in sorted([*things, *ways], key=lambda w: w.at)]
    if order != [n % 2 == 1 for n in range(2 * len(ways) + 1)] or any(w.is_behind for w in ways):
        return set()
    return {p for a, b in zip(things, things[1:], strict=False) for p in _pairs(a.key, [b], None)}


def _against(text: str, way: Word, ahead: list[Word], behind: list[Word], by: Said | None,
             before: Key | None) -> tuple[Reading, Key | None]:  # fmt: skip
    is_level = behind[0].kind == "figure"
    last = behind[-1]
    if last.kind in _LISTED and all(w.said and w.said.kind == "plain" for w in behind[:-1]):
        # "Above the 20/50/200 EMA"
        listed = [
            Word(last.kind, w.at, (last.kind, int(w.said.value))) for w in behind[:-1] if w.said
        ]
        if listed and _SLASHED.search(text):
            return Reading(
                {p for w in [*listed, last] for p in _pairs(PRICE, [w], None)}, True
            ), PRICE
    if not ahead and len(behind) == 2 and behind[0].kind == "rsi" and last.kind == "figure":
        ahead, behind, is_level = behind[:1], behind[1:], True  # "Sell above RSI 70".
    subjects = [ahead[-1].key] if ahead else [k for k in (before, PRICE) if k]
    if not ahead and not is_level and before and before[0] in ("rsi", "number", "atr"):
        subjects = [PRICE]
    subjects = [k for k in subjects if k[0] != "number" and k != behind[0].key]
    pairs = {p for k in subjects for p in _pairs(k, behind, by)}
    is_level = is_level and not _MONEY.match(text, behind[0].at[1])  # 500 rupees are a price.
    # "Sell above 70" does not say of what.
    is_sure = bool(pairs) and not (is_level and not ahead and before is None)
    ways = _ways(text, text[slice(*way.at)], pairs, {k for p in subjects for k in _same(p)}, by)
    return Reading(pairs, is_sure, ways), subjects[0] if subjects else None


_MONEY = re.compile(r"\s*(?:rs|rupees?|rupaye|₹|/-)")
_IS_UP = re.compile(rf"\b(?:{meaning.ABOVE})\b|>")
_IS_DOWN = re.compile(rf"\b(?:{meaning.BELOW})\b|<")


def _same(key: Key) -> tuple[Key, ...]:
    return _ANY_PRICE if key == PRICE else (key,)


def _ways(text: str, word: str, pairs: set[Pair], subjects: set[Key], by: Said | None
          ) -> dict[Pair, Sign]:  # fmt: skip
    """Left out where a "not", a "within" or an "until" may turn the word round."""
    up, down = bool(_IS_UP.search(word)), bool(_IS_DOWN.search(word))
    if (
        up == down
        or meaning.NOT.search(text)
        or re.search(r"\b(?:till|until)\b", text)
        or (by and meaning.LESS.search(text))
    ):
        return {}
    way: Sign = ">" if up else "<"
    return {p: way if p.one in subjects else _turned(way) for p in pairs}


_SLASHED = re.compile(r"\d ?[/&,] ?\d")
_PARTLY = re.compile(r"\b(?:half|quarter|third|percent|per cent|hundred|standard|twice|double|"
                     r"triple)\b|%")  # fmt: skip


def _one_thing(ahead: list[Word]) -> bool:
    """ "The close price", "volume traded"."""
    return len({w.key for w in ahead if w.key != PRICE}) <= 1


def _is_beside(text: str, one: Word, other: Word) -> bool:
    return not re.search(r"\w", text[one.at[1] : other.at[0]].replace("or more", ""))


_ANY_PRICE = (PRICE, ("high",), ("low",))


def _pairs(subject: Key, behind: list[Word], by: Said | None) -> set[Pair]:
    first, rest = behind[0], behind[1:]
    if subject[0] == "deviations" or first.key[0] == "deviations":
        return set()
    key, part = first.key, Decimal(1)
    if first.said:
        part_of = next((w for w in rest if w.kind in ("average", "usual", "high", "low", "price")),
                       None)  # fmt: skip
        if part_of:  # "2 times its average", "2% of the price"
            value = first.said.value
            key, part = part_of.key, value / 100 if first.said.kind == "percent" else value
        elif first.said.kind == "days" or first.said.kind == "percent" and subject == PRICE:
            return set()
        elif subject[0] == "average" and value_is_days(first.said):
            key = (*subject[:1], int(first.said.value), *subject[2:])  # "The 20 DMA above the 50"
    elif rest and rest[0].key != PRICE:
        return set()
    if key == ("usual",):
        if subject != VOLUME:
            return set()  # "That average" is one that was named before.
        key = ("average", 20)
    if subject == VOLUME and key[0] == "average":
        key = (*key[:2], "volume")
    elif (
        subject not in (PRICE, ("high",), ("low",), ("open",))
        and key[0] == "average"
        and (subject[0] != "average")
    ):
        key = (*key[:2], *subject)
    parts = [part]
    if by:
        parts = [1 - by.value / 100, 1 + by.value / 100]
    subjects = _ANY_PRICE if subject == PRICE and key[0] in ("high", "low", "band", "average") \
        else (subject,)  # fmt: skip
    return {p for s in subjects for x in parts for p in _both_or_one(s, key, x)}


def value_is_days(said: Said) -> bool:
    return said.kind == "plain" and said.value == int(said.value) and 2 <= said.value <= YEAR


def _both_or_one(subject: Key, key: Key, part: Decimal) -> set[Pair]:
    return {Pair(subject, key)} if key[0] == "number" else _either(Pair(subject, key, part))


def _gap(text: str, words: list[Word]) -> set[Pair]:
    if not (hit := _GAP.search(text)):
        return set()
    percents = [w.said.value for w in words if w.said and w.said.kind == "percent"]
    if len(percents) > 1:
        return set()
    by = percents[0] / 100 if percents else Decimal(0)
    part = 1 + by if hit[1] == "up" else 1 - by
    return _either(Pair(("open",), ("before", 1, PRICE), part))


def _slope(text: str, words: list[Word]) -> set[Pair]:
    """ "The 20 dma is rising": above what it was on the day before, or some days before."""
    things = [w for w in words if w.kind in _THINGS]
    if len(things) != 1 or not (_RISING.search(text) or _FALLING.search(text)):
        return set()
    if things[0].key[0] not in ("average", "rsi", "histogram", "macd", "volume"):
        return set()
    return {
        p for n in range(1, 64) for p in _either(Pair(things[0].key, ("before", n, things[0].key)))
    }


_GREEN = re.compile(r"\b(?:green|red|bullish|bearish)\b")


def _colour(text: str, words: list[Word]) -> set[Pair]:
    """A green day closes above its open. Some people mean the close of the day before."""
    things = [w for w in words if w.kind in _THINGS and w.kind not in ("price", "figure")]
    return _either(Pair(PRICE, ("open",))) if _GREEN.search(text) and not things else set()


def _deviations(text: str, words: list[Word]) -> set[Pair]:
    held = [w for w in words if w.kind == "bands"]
    average = [w for w in words if w.kind == "average"]
    if not held or len(average) != 1:
        return set()
    sign = "-" if re.search(rf"{_DEVIATION} below", text) else "+"
    return _either(Pair(PRICE, ("band", sign, average[0].key[1], held[0].key[1])))


_SO_MANY = re.compile(r"\b(?:twice|double|triple|times)\b|\d ?x\b")


def _times(text: str, words: list[Word]) -> set[Pair]:
    """ "Volume is twice the 20 day average", "volume kal se double"."""
    figures = [w for w in words if w.said and w.said.kind == "plain"]
    if not _SO_MANY.search(text) or len(figures) != 1 or not any(w.key == VOLUME for w in words):
        return set()
    value = figures[0].said.value  # type: ignore[union-attr]
    others = [w for w in words if w.kind in ("average", "usual", "before")]
    if len(others) == 1:
        of = others[0].key
        key = of if of[0] == "before" else ("average", of[1] if len(of) > 1 else 20, "volume")
        return _either(Pair(VOLUME, key, value))
    if not others and re.search(r"\b(?:yesterday|kal|previous day)\b", text):
        return _either(Pair(VOLUME, ("before", 1, VOLUME), value))
    return set()


_UP_TODAY = re.compile(
    r"\b(?:up|down) (?:today|on the day|for the day)\b|\b(?:is|are) (?:up|down)\b"
)
_WENT = re.compile(r"\breturns?\b|\b(?:upar|neeche|niche) (?:ga|ja|aa)\w*")


_FROM_IT = re.compile(r"\b(?:se|ke)\b")


def _move(text: str, words: list[Word]) -> set[Pair]:
    """ "Fell 10% in 20 days", "10% below its high", "within 5% of the 52 week high"."""
    figures = [w for w in words if w.said and w.said.kind == "percent"]
    things = [w for w in words if w.kind in _THINGS and w.kind not in ("figure", "price")]
    if not figures and not things and _UP_TODAY.search(text):
        return {
            Pair(("change", 1), ("number", Decimal(0))),
            *_either(Pair(PRICE, ("before", 1, PRICE))),
        }
    if len(figures) != 1 or _GAP.search(text):
        return set()  # "A gap up of more than 2%" is no rise as well.
    value = figures[0].said.value  # type: ignore[union-attr]
    if (
        len(things) == 1
        and things[0].key[0] in ("high", "low", "average", "before")
        and (
            things[0].at[0] >= figures[0].at[1]
            or _FROM_IT.search(text[things[0].at[1] : figures[0].at[0]])
        )
    ):
        if things[0].key[0] == "before" and things[0].key[2] == PRICE:
            return {
                *_either(Pair(PRICE, things[0].key, 1 + value / 100)),
                *_either(Pair(PRICE, things[0].key, 1 - value / 100)),
                Pair(("change", 1), ("number", value)),
                Pair(("change", 1), ("number", -value)),
            }
        return {p for s in _ANY_PRICE for part in (1 - value / 100, 1 + value / 100)
                for p in _either(Pair(s, things[0].key, part))}  # fmt: skip
    if things or not (meaning.FALL.search(text) or meaning.RISE.search(text)
                      or _WENT.search(text)):  # fmt: skip
        return set()
    days = {w.said.value for w in words if w.said and w.said.kind == "days"}
    if not days and (_DAY_TO_DAY.search(text) or not meaning.BY_DAY.search(text)):
        # Without a word of a time the person is asked for it.
        days = {Decimal(1)}
    if len(days) != 1:
        return set()
    n = int(days.pop())
    return {Pair(("change", n), ("number", v)) for v in (value, -value)}


BETWEEN = re.compile(r"\bbetween\b|\bke beech\b|\b(?:in|range|from)\b[^,.;]{0,12}\b\d+ ?"
                     r"(?:-|to|se) ?\d+|\b\d+ ?(?:-|to|se) ?\d+ (?:range|zone)")  # fmt: skip


def _between(text: str, words: list[Word]) -> set[Pair]:
    if not BETWEEN.search(text):
        return set()
    things = [w for w in words if w.kind in _THINGS]
    figures = [w for w in things if w.kind == "figure"]
    others = [w for w in things if w.kind != "figure"]
    if len(figures) == 2 and len(others) <= 1:
        key = others[0].key if others else PRICE
        return {Pair(key, w.key) for w in figures}
    if len(others) in (2, 3) and not figures:
        return {p for w in others[-2:] for p in _pairs(PRICE, [w], None)}
    return set()


_SPECIAL = (_gap, _slope, _colour, _deviations, _move, _between, _times)
"""Ways of saying it without "above" or "below". More than one can stand in a piece."""


# Do both readings agree?


def confirmed(node: Compare, readings: list[Reading]) -> bool | None:
    """True: the words compare the same. False: they surely compare something else. None: this
    reading does not know."""
    made = compared(node).keys()
    if any(made & r.pairs for r in readings):
        return True
    return False if readings and all(r.is_sure for r in readings) else None


def direction(node: Compare, turned: bool, readings: list[Reading]) -> bool | None:
    """Whether the words have the same side above as the rule. None where they do not say it."""
    made = compared(node)
    found = {r.ways[p] == (_turned(way) if turned else way)
             for r in readings for p, way in made.items() if p in r.ways}  # fmt: skip
    return (True in found) if found else None


def is_there(reading: Reading, nodes: list[Compare]) -> bool:
    """Whether the rule compares what the words surely compare."""
    return not (reading.is_sure and reading.pairs) or any(
        compared(n).keys() & reading.pairs for n in nodes
    )


def never_true(node: Compare) -> bool:
    """The highest price of 20 days holds the one of today, so nothing of today is above it."""
    left, right, sign = node.left, node.right, node.sign
    if sign == "<":
        left, right = right, left
    if sign not in ("<", ">"):
        return False
    prices = {"close", "open", "high", "low"}
    is_high = (
        isinstance(right, Call)
        and right.name == "highest"
        and isinstance(left, Name)
        and (left.name in prices and (right.args[0] in (Name("high"), left)))
    )
    is_low = (
        isinstance(left, Call)
        and left.name == "lowest"
        and isinstance(right, Name)
        and (right.name in prices and (left.args[0] in (Name("low"), right)))
    )
    return bool(is_high or is_low)


def never_both(node: Node) -> str:
    """ "At or above 980 and at or below 870": two limits that nothing can keep at once."""
    if not (isinstance(node, Join) and node.word == "and"):
        return ""
    least: dict[str, float] = {}
    most: dict[str, float] = {}
    for part in node.parts:
        if isinstance(part, Compare) and isinstance(part.right, Num) and part.sign[0] in "<>":
            held, name = (least, max) if part.sign[0] == ">" else (most, min), repr(part.left)
            limits, pick = held
            limits[name] = pick(limits.get(name, part.right.value), part.right.value)
    return next((name for name in least if name in most and least[name] > most[name]), "")


def ranked_over(node: Node) -> Iterator[int]:
    """The days of the figure that puts the shares in order."""
    for call in meaning.calls(node, "rank"):
        held = call.args[0]
        while isinstance(held, Minus):
            held = held.of
        if isinstance(held, Call):
            if isinstance(held.args[-1], Num):
                yield int(held.args[-1].value)
        else:
            yield from (int(v) for v, role in meaning.with_role(held) if role)
