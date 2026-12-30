"""Do a rule and the words it stands on point the same way?

evidence.py compares figures. Here are the other ways in which a rule can turn a person's words
around: the sale put into the purchase, above for below, a fall for a rise, "or" for "and", a "not"
lost or added, the weakest share for the strongest. Words can mean more than code can see, so each
of these is a doubt: it goes back to the model once and is told to the person after that.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Literal, NamedTuple

from finbuzz.quant import formula
from finbuzz.quant.formula import Call, Compare, Join, Math, Minus, Name, Node, Not
from finbuzz.quant.formula import Number as Num
from finbuzz.services.strategy.said import NAMED, Said, clause_at

Sign = Literal["<", ">"]
OTHER: dict[Sign, Sign] = {"<": ">", ">": "<"}
Side = Literal["buy", "sell"]


class Stretch(NamedTuple):
    """Where a quote stands in the whole description."""

    start: int
    end: int


class Read(NamedTuple):
    """What the checks look at: the rule and the words it stands on, in their place."""

    tree: Node
    whole: str
    quotes: list[list[Stretch]]
    """For each quote every place where it stands."""
    said: list[Said]
    """The figures in these places."""


def doubts(place: str, read: Read) -> Iterator[str]:
    """Why the rule may not say what the words say."""
    if place in ("buy", "sell_when"):
        yield from _side("buy" if place == "buy" else "sell", read)
    elif place in ("only_when", "sell_market"):
        yield from _allows(place, read)
    if place != "first":
        yield from _joined(read)
        yield from _not(read)
    yield from _directions(place, read)
    yield from _names(read)
    yield from _between(read)
    yield from _order(place, read)
    yield from _places(read)
    yield from _crossing(read)


# Walking a rule


def inside(node: Node) -> tuple[Node, ...]:
    match node:
        case Call(args=held) | Join(parts=held):
            return held
        case Minus(of=of) | Not(of=of):
            return (of,)
        case Math(left=a, right=b) | Compare(left=a, right=b):
            return (a, b)
    return ()


def every(node: Node) -> Iterator[Node]:
    yield node
    for part in inside(node):
        yield from every(part)


def calls(node: Node, *names: str) -> list[Call]:
    return [n for n in every(node) if isinstance(n, Call) and n.name in names]


def exact(value: float) -> Decimal:
    return Decimal(str(value))


def with_role(node: Node) -> Iterator[tuple[Decimal, str]]:
    """Each number, with the function whose number of days it is, or whose day or month."""
    if isinstance(node, Num):
        yield abs(exact(node.value)), ""
    elif isinstance(node, Call) and formula.FUNCTIONS[node.name].takes.endswith("n"):
        for part in node.args[:-1]:
            yield from with_role(part)
        if isinstance(node.args[-1], Num):
            yield exact(node.args[-1].value), node.name
    elif isinstance(node, Compare) and (named := calls(node, "weekday", "month")):
        for value, role in (pair for side in inside(node) for pair in with_role(side)):
            yield value, role or named[0].name
    else:
        for part in inside(node):
            yield from with_role(part)


# Buying or selling

NOT = re.compile(r"\b(?:no|not|never|nahi|nahin|na|mat|without|avoid|unless|except|outside|"
                  r"isn't|dont|doesnt|isnt|wont|warna|otherwise|"
                  r"cannot|nor|neither|stops?|fails?|ceases?|skip\w*|ignor\w*|exclud\w*|leave out|"
                  r"sit out|stay out|stay (?:in|on) cash|chhod\w*|"
                  r"(?:hold|keep|stay|remain)\b[^.;,]{0,25}\b(?:while|as long as|whilst)|"
                  r"jab tak(?=[^.;]*\brakh))\b|n't\b")  # fmt: skip
_BUY = r"buy|buys|buying|bought|purchase|purchases|enter|entry|go long|pick|khari\w+|accumulate"
_SELL = (r"sell|sells|selling|sale|exit|exits|get out|close the position|book|"
         r"kick(?: it| them)? out|square off|dump|bech\w*|nik[al]\w*|sl|stop ?loss|"
         r"(?:hold|keep|rakh\w*|stay|remain)\b[^.;]{0,25}\b(?:till|until|unless|while|as long as)|"
         r"jab tak\b[^.;]*\brakh\w*")  # fmt: skip
SIDES = re.compile(rf"\b(?:(?P<buy>{_BUY})|(?P<sell>{_SELL}))\b")
_SENTENCE = re.compile(r"[.;!?](?=\s|$)")
NEXT = re.compile(
    rf"(?<!dont)(?<!don't)(?<!not)(?<!never)(?<!\bno)\s"
    rf"(?=(?:{_BUY}|{_SELL}) (?:if|when|whenever|once|on|at|after|below|above)\b)"
)
"""Where "sell if ..." begins, people often write no comma. What stands before is about another
thing."""


def part_at(whole: str, at: int) -> str:
    """The part of the sentence around a place, without the order that follows on it."""
    clause = clause_at(whole, at)
    begin = max(whole.rfind(clause, 0, at + len(clause)), 0)
    cuts = [m.start() for m in NEXT.finditer(whole, begin, begin + len(clause))]
    start = max((c + 1 for c in cuts if c < at), default=begin)
    end = min((c for c in cuts if c >= at), default=begin + len(clause))
    return whole[start:end].strip()


def side_of(whole: str, at: Stretch) -> Side | None:
    """What the words around a quote are about, where that is clear."""
    begin = max((m.end() for m in _SENTENCE.finditer(whole, 0, at.start)), default=0)
    own = {m.lastgroup for m in SIDES.finditer(whole, at.start, at.end)}
    if not own:
        before = [m.lastgroup for m in SIDES.finditer(whole, begin, at.start)][-1:]
        clause = part_at(whole, max(at.start, at.end - 1))
        rest = whole[at.end : whole.find(clause, begin) + len(clause)]
        own = {*before, *(m.lastgroup for m in SIDES.finditer(rest))}
    return own.pop() if len(own) == 1 else None


def _side(side: Side, read: Read) -> Iterator[str]:
    sides = {side_of(read.whole, at) for places in read.quotes for at in places}
    if sides == {"sell" if side == "buy" else "buy"}:
        yield f"these words speak of {'selling' if side == 'buy' else 'buying'}"


_ONLY = re.compile(r"\b(?:only|sirf|tabhi|provided|as long as)\b")
_NO_PURCHASE = re.compile(r"\b(?:no|not|don't|dont|never|avoid|stop|mat|nahi) (?:new |any |fresh )*"
                          r"(?:buy\w*|purchas\w*|entr\w+|trades?|khari\w+|lo)\b|"
                          r"\b(?:sit out|stay out|stay (?:in|on) cash|kuch mat)\b")  # fmt: skip


def _allows(place: str, read: Read) -> Iterator[str]:
    """A rule on the index either lets purchases happen or sells everything. Only the words
    around it say which, because it stands behind the sale as often as behind the purchase."""
    around = [part_at(read.whole, p.start) + " " + read.whole[p.start : p.end]
              for held in read.quotes for p in held]  # fmt: skip
    text = " ".join(around)
    sides = {m.lastgroup for m in SIDES.finditer(text)}
    buys = "buy" in sides or _ONLY.search(text) or _NO_PURCHASE.search(text)
    if place == "only_when" and "sell" in sides and not buys:
        yield "these words sell when it comes true, and the rule lets shares be bought then"
    if place == "sell_market" and buys and "sell" not in sides:
        yield "these words speak of buying, and the rule sells everything"
    if place == "sell_market" and not sides and not _ONLY.search(text):
        yield "these words do not speak of selling, and the rule sells everything"
    ways = {
        way for way, said in ((">", ABOVE), ("<", BELOW)) if re.search(rf"\b(?:{said})\b", text)
    }
    if place == "only_when" and _NO_PURCHASE.search(text) and len(ways) == 1:
        signs = set(_signs(read.tree, lambda side: not isinstance(side, Name)))
        if signs == ways:
            yield "these words forbid purchases then, and the rule allows them only then"


# And, or, not

_THAN_THAT = r"(?:usse|isse|us se|is se) "
OR = re.compile(
    r"\b(?:or|either|ya|any of|one of|whichever|unless|otherwise)\b"
    rf"(?! (?:{_THAN_THAT})?(?:more|less|higher|lower|above|below|better|equal|so|over|under|"
    r"zyada|kam)\b)"
)
_NEAR = 15
"""Letters between two quotes that still belong together, such as "or when the"."""


_SALE = re.compile(r"\b(?:sell|exit|book|becho|nik[al]\w*|sl|stop ?loss|tgt|target)\b")
_AT_ONCE = re.compile(r"\b(?:both|together|at the same time|dono)\b")


def sells_twice(read: Read) -> bool:
    """ "Exit at 70, exit below 20 EMA" is either of them."""
    parts = {part_at(read.whole, at.start) for held in read.quotes for at in held}
    places = sorted(at for held in read.quotes for at in held)
    text = read.whole[places[0].start : max(p.end for p in places)] if places else ""
    return (len([p for p in parts if _SALE.search(p)]) > 1 or len(_SALE.findall(text)) > 1) and (
        not _AT_ONCE.search(text)
    )


def _joined(read: Read) -> Iterator[str]:
    ors = [n for n in every(read.tree) if isinstance(n, Join) and n.word == "or"]
    has_not = any(isinstance(n, Not) for n in every(read.tree))
    places = sorted(at for held in read.quotes for at in held)
    if not places:
        return
    # "From November to April" needs an or, and so does "in the last days".
    ors = [n for n in ors if not all(calls(p, "weekday", "month", "lag") for p in n.parts)]
    if (
        ors
        and not sells_twice(read)
        and not OR.search(read.whole, places[0].start, max(p.end for p in places))
    ):
        yield "the rule is content with one of its parts, and these words hold no “or”"
    if any(isinstance(n, Join) and n.word == "or" for n in every(read.tree)) or has_not:
        return
    held = [read.whole[p.start : p.end] for p in places]
    held += [read.whole[a.end : b.start] for a, b in zip(places, places[1:], strict=False)
             if 0 <= b.start - a.end <= _NEAR]  # fmt: skip
    if any(OR.search(text) for text in held):
        yield "these words hold an “or”, and the rule wants all of its parts at once"


def _not(read: Read) -> Iterator[str]:
    if not any(isinstance(n, Not) for n in every(read.tree)):
        return
    around = [read.whole[p.start : p.end] + " " + part_at(read.whole, p.start)
              for held in read.quotes for p in held]  # fmt: skip
    if not any(NOT.search(text) for text in around):
        yield "the rule holds a “not”, and these words hold none"


# Above and below

_OF_A_TIME = (
    r"(?! (?:the )?(?:last |past )?\d+[- ]?(?:day|week|month|year)s?\b"
    r"(?! (?:simple |exponential |moving )*(?:average|avg|[sed]?ma|high|low|mean)\b))"
)
ABOVE = (rf"above|over{_OF_A_TIME}|upar|exceed(?:s|ed)?|beyond|"
         r"(?<!sabse )(?:zyada|jyada|adhik)|at least|"
          r"(?:higher|greater|more|bigger|larger) than")  # fmt: skip
BELOW = (r"below|under|beneath|neeche|niche|(?<!sabse )kam|at most|up to|"
          r"(?:lower|less|fewer|smaller) than")  # fmt: skip
_WAY = re.compile(rf"(?:\b(?P<up>{ABOVE})\b|\b(?P<down>{BELOW})\b|(?P<up_>>)|(?P<down_><))")
_BEHIND = re.compile(
    rf"[^\d,.;]{{0,22}}\b(?:se|ke|ka|ki) (?:(?P<up>{ABOVE})|(?P<down>{BELOW}))\b"
    rf"|\s*(?:or|and|ya) (?:(?P<up2>above|more|higher|over|zyada)|(?P<down2>below|less|lower|under"
    r"|kam))\b"
)
""" "RSI 30 se neeche", "RSI 30 or below"."""
_OF_PRICES = re.compile(
    r"[- ]*(?:ke |ka |ki |period |simple |exponential |moving |closing )*"
    r"(?:average|avg|mean|ausat|[sed]?ma|high|low|peak|top|bottom)\b"
)
BY_DAY = re.compile(r"\b(?:day|days|daily|today|yesterday|aaj|kal|din|dino|session|candle|clos\w*|"
                    r"week\w*|haft\w*|month\w*|mahin\w*)\b")  # fmt: skip
"""A word of a time."""
FALL = re.compile(r"\b(?:down|fell|fall(?:s|en|ing)?|drop(?:s|ped)?|lost|los(?:e|es|ing)|"
                   r"declined?|gir\w*|slid|tumbled?|crashed|minus|dip(?:s|ped)?)\b")  # fmt: skip
RISE = re.compile(r"\b(?:up|rose|ris(?:e|es|en|ing)|gain(?:s|ed)?|jump(?:s|ed)?|climb(?:s|ed)?|"
                   r"badh\w*|rall(?:y|ied)|gap up)\b")  # fmt: skip
LESS = re.compile(r"\b(?:within|at most|up to|maximum|max|(?:not|no|never) (?:more|further|lower|"
                   r"higher) than|(?<!not )(?<!no )(?:less|fewer) than)\b")  # fmt: skip
_TIMES = re.compile(r"\b(?:twice|double|triple|times)\b")
"""Twice the average is at least twice, when nobody says more or less."""
_BESIDE = re.compile(
    rf"\b(?:(?P<up>{ABOVE})|(?P<down>{BELOW})) (?:(?!and\b|or\b)[a-z']+ ){{0,3}}?"
    r"(?P<name>open|high|low)\b"
)
""" "Above yesterday's high", where no figure can be compared."""
_OVER = re.compile(rf"\b(?:{ABOVE})\b")
_UNDER = re.compile(rf"\b(?:{BELOW}|off|from (?:its|the|their))\b")
_CROSS = re.compile(r"\b(golden|death) cross")


_AND_MORE = re.compile(r"(?:\s*(?:[,/&]|,? (?:and|or|aur|ya))\s*\d+)+")
_AND_THEN = re.compile(r"[a-z -]*?(?:average|avg|[sed]?ma|high|low)s?\b(?! (?:is |are )?"
                       r"(?:above|below|over|under|cross\w*|ke|se|rising|falling)|"
                       r" ?[<>])")  # fmt: skip


def is_of_prices(whole: str, said: Said) -> bool:
    """ "The 20-day average" is a figure of prices. "After 20 days" is one of time. The 20 of
    "above the 20, 50 and 200 day averages" is one as well."""
    if whole[slice(*said.at)].endswith("ma") or _OF_PRICES.match(whole, said.at[1]):
        return True
    more = _AND_MORE.match(whole, said.at[1]) if said.kind == "plain" else None
    return bool(more and _AND_THEN.match(whole, more.end()))


def way_of(read: Read, said: Said) -> Sign | None:
    """Whether the words ask for more or for less than a figure, where that is clear."""
    whole, (at, end) = read.whole, said.at
    clause = part_at(whole, at)
    begin = max(whole.rfind(clause, 0, at + len(clause)), 0)
    earlier = [s.at[1] for s in read.said if begin <= s.at[0] < at and s.at[1] <= at]
    near = max(earlier, default=begin)
    if hits := list(_WAY.finditer(whole, near, at)):
        way: Sign = ">" if hits[-1]["up"] or hits[-1]["up_"] else "<"
        before = [s for s in read.said if s.at[1] == near and s.kind == "percent"]
        if before and LESS.search(whole, begin, near):
            return OTHER[way]  # "Less than 5% below its high" is above most of it.
        # "Not above" and "do not buy when it is above" ask for less.
        return OTHER[way] if len(NOT.findall(whole[begin : hits[-1].start()])) % 2 else way
    if hit := _BEHIND.match(whole, end):
        way = ">" if hit["up"] or hit["up2"] else "<"
        return OTHER[way] if NOT.search(clause) else way
    if said.kind == "plain" and _TIMES.search(whole, at, min(end + 8, len(whole))):
        return ">"
    return None


def verdict(read: Read, said: Said) -> bool | None:
    """Whether the rule turns the words around this figure round. None where nothing says it."""
    clause = part_at(read.whole, said.at[0])
    wrong = _moves(read, said, clause)
    if wrong is None:
        wrong = _part_of(read, said, clause)
    # "Above 44 ema" names a number of days, although no "day" stands there.
    is_days = said.kind == "days" or said.kind == "plain" and is_of_prices(read.whole, said)
    if wrong is None and (said.kind != "days" or is_of_prices(read.whole, said)):
        way, ways = way_of(read, said), _ways(read.tree, said.value, is_days=is_days)
        if not ways and said.kind == "percent":
            ways = _ways(read.tree, said.value / 100)
        wrong = way not in ways if way and ways else None
    return wrong


def _directions(place: str, read: Read) -> Iterator[str]:
    other = {"buy": "sell", "sell_when": "buy"}.get(place)
    text = " ".join(read.whole[p.start : p.end] for held in read.quotes for p in held)
    if calls(read.tree, "rank") and _WORSE.search(text):
        return  # A rank below 12 is a place behind it. _places looks at that.
    for said in read.said:
        if other and side_of(read.whole, Stretch(*said.at)) == other:
            continue  # "Sell when it is below that average": which one stands with the purchase.
        if verdict(read, said):
            clause = part_at(read.whole, said.at[0])
            yield f"the words “{clause}” and the rule point in different directions"
    text = " ".join(read.whole[p.start : p.end] for held in read.quotes for p in held)
    if hit := _CROSS.search(text):
        ways = _ways(read.tree, Decimal(200), is_days=True)
        if ways and ways != {">" if hit[1] == "golden" else "<"}:
            yield f"a {hit[0]} is the other way round"


def _signs(node: Node, holds: Callable[[Node], bool], turned: bool = False) -> Iterator[Sign]:
    """For each comparison with something: does it ask for more or for less than that?"""
    if isinstance(node, Compare):
        sides = [holds(side) for side in inside(node)]
        before = all(calls(side, "lag") for side in inside(node))
        if node.sign in ("==", "!=") or before or sides[0] == sides[1]:
            return
        sign: Sign = node.sign[0]
        # "volume_ratio(20) > 1" asks for more than its average, "sma(close, 20) < close" too.
        if sides[0] and (isinstance(node.left, Num) or not isinstance(node.right, Num)):
            sign = OTHER[sign]
        yield OTHER[sign] if turned else sign
        return
    for part in inside(node):
        yield from _signs(part, holds, turned != isinstance(node, Not))


def _ways(tree: Node, value: Decimal, *, is_days: bool = False) -> set[Sign]:
    def holds(side: Node) -> bool:
        return any(n == value and bool(role) == is_days for n, role in with_role(side))

    return set(_signs(tree, holds))


def _names(read: Read) -> Iterator[str]:
    """The same for comparisons without a figure."""
    for at in (p for held in read.quotes for p in held):
        for hit in _BESIDE.finditer(read.whole, at.start, at.end):
            ways = set(_signs(read.tree, lambda side, name=hit["name"]: any(
                isinstance(n, Name) and n.name == name for n in every(side))))  # fmt: skip
            clause = part_at(read.whole, hit.start())
            way: Sign = ">" if hit["up"] else "<"
            before = clause[: clause.find(hit[0])]
            if LESS.search(before) or len(NOT.findall(before)) % 2:
                way = OTHER[way]
            if ways and way not in ways:
                yield f"the words “{clause}” and the rule point in different directions"


def _between(read: Read) -> Iterator[str]:
    """Between two averages is above one of them and below the other."""
    for at in (p for held in read.quotes for p in held):
        for hit in re.finditer(r"\bbetween\b", read.whole[at.start : at.end]):
            behind = [s for s in read.said if s.at[0] >= at.start + hit.end()]
            two = sorted(set(behind), key=lambda s: s.at)[:2]
            ways = [_ways(read.tree, s.value, is_days=s.kind == "days") for s in two]
            if len(two) == 2 and len(ways[0]) == 1 and ways[0] == ways[1]:
                yield "these words name something between two, and the rule is on one side of both"


def _moves(read: Read, said: Said, clause: str) -> bool | None:
    """ "Fell more than 5%" is a change below -5. None when the rule or the words are about
    something else."""
    falls, rises = bool(FALL.search(clause)), bool(RISE.search(clause))
    if re.search(r"deviations?|sigma", clause):
        falls, rises = "below" in clause, "above" in clause
    if said.kind == "days" or falls == rises:
        return None
    held = [(sign, value) for sign, value in _changes(read.tree) if abs(value) == said.value]
    if not held:
        return None
    is_less = bool(LESS.search(clause)) != bool(NOT.search(clause) and not LESS.search(clause))
    want: Sign = "<" if falls != is_less else ">"
    return not any(sign == want and (value < 0) == falls for sign, value in held)


def _changes(node: Node, turned: bool = False) -> Iterator[tuple[Sign, Decimal]]:
    """Each comparison of a change with a number, written as change, sign, number."""
    if isinstance(node, Compare) and node.sign not in ("==", "!="):
        left, right, sign = node.left, node.right, node.sign[0]
        if isinstance(left, Num):
            left, right, sign = right, left, OTHER[sign]
        if isinstance(right, Num):
            value = exact(right.value)
            if isinstance(left, Minus):
                left, value, sign = left.of, -value, OTHER[sign]
            if isinstance(left, Call) and left.name in ("change", "zscore"):
                yield (OTHER[sign] if turned else sign), value
    for part in inside(node):
        yield from _changes(part, turned != isinstance(node, Not))


def _part_of(read: Read, said: Said, clause: str) -> bool | None:
    """ "10% below the high" is high * 0.9 and less, "within 10% of the high" is more."""
    if said.kind != "percent":
        return None
    part = said.value / 100
    lower, higher = _ways(read.tree, 1 - part), _ways(read.tree, 1 + part)
    ways = lower or higher
    if not ways:
        return None
    # Only the words up to the figures beside it: "within 5% of the 52-week high which beat ...".
    begin = max(read.whole.rfind(clause, 0, said.at[0] + len(clause)), 0)
    end = begin + len(clause)
    start = max((s.at[1] for s in read.said if s.at[1] <= said.at[0]), default=0)
    stop = min((s.at[0] for s in read.said if s.at[0] >= said.at[1]), default=end)
    clause = read.whole[max(begin, start) : min(end, stop)]
    text = re.sub(r"\b(?:more|less) than\b|\bover(?= *$)", " ", LESS.sub(" ", clause))
    down = bool(FALL.search(text) or _UNDER.search(text))
    up = bool(RISE.search(text) or _OVER.search(text))
    is_less = bool(LESS.search(clause))
    if down and not up and not lower or up and not down and not higher:
        return True
    if down == up and not is_less:
        return None
    want: Sign = "<" if bool(lower) != is_less else ">"
    return want not in ways


# Which comes first, crossings, a named day

HIGHEST = re.compile(r"\b(?:best|strongest|highest|top|most|biggest|largest|gainers?|winners?|"
                      r"sabse (?:zyada|jyada|tez|upar))\b")  # fmt: skip
LOWEST = re.compile(r"\b(?:worst|weakest|lowest|least|smallest|cheapest|losers?|sabse kam)\b")


_NEAREST = re.compile(r"\b(?:nearest|closest)\b[^,.;]*\b(high|low)s?\b")


def _order(place: str, read: Read) -> Iterator[str]:
    """The highest figure comes first, so the lowest needs a minus."""
    held = [c.args[0] for c in calls(read.tree, "rank")]
    if place == "first" and not held:
        held = [read.tree]
    for quote in read.quotes:
        text = read.whole[quote[0].start : quote[0].end]
        low = bool(LOWEST.search(text) or (FALL.search(text) and HIGHEST.search(text)))
        if near := _NEAREST.search(text):
            low = near[1] == "low"
        high = bool(HIGHEST.search(text) or near) and not low
        for node in held:
            if isinstance(node, Minus) and isinstance(node.of, Minus):
                node = node.of.of  # The reading of calm shares holds a minus already.
            turned = isinstance(node, Minus) or (
                isinstance(node, Math)
                and isinstance(node.left, Minus)
                or isinstance(node, Math)
                and any(isinstance(p, Num) and p.value <= 0 for p in inside(node))
            )
            if isinstance(node, Math) and node.sign == "/" and isinstance(node.left, Num):
                continue
            if (low and not turned) or (high and turned):
                yield f"the words “{text}” and what comes first point in different directions"
                return


OUT = re.compile(r"\b(?:out of|bahar|outside|leaves?|left|longer|below the (?:top|best))\b")


_WORSE = re.compile(r"\brank\w*\b[^,.;]*\b(?:below|beyond|worse|more|above|past|behind|neeche)\b")


def _places(read: Read) -> Iterator[str]:
    """The top 10 are the places up to 10, unless somebody speaks of leaving them."""
    text = " ".join(part_at(read.whole, p.start) for held in read.quotes for p in held)
    if not (HIGHEST.search(text) or LOWEST.search(text)):
        return
    held = [n for n in every(read.tree) if isinstance(n, Compare)]
    if not all(calls(n, "rank") for n in held):
        return
    signs = set(_signs(read.tree, lambda side: isinstance(side, Num)))
    is_out = bool(OUT.search(text) or NOT.search(text) or _WORSE.search(text))
    if signs == {">"} and not is_out or signs == {"<"} and is_out:
        yield "the words and the rule mean different places among the shares"


def _crossing(read: Read) -> Iterator[str]:
    text = " ".join(read.whole[p.start : p.end] for held in read.quotes for p in held)
    if re.search(r"\bcross", text) and not calls(read.tree, "lag"):
        yield "these words speak of a crossing, and the rule is true on every day after it as well"


def names_day(value: Decimal, role: str, text: str) -> bool:
    """Whether a day of the week or a month was named that has this number."""
    # January and Monday are both 1.
    names = [n for n in NAMED if n.endswith("day") == (role == "weekday")]
    return value in {NAMED[n] for n in names if re.search(rf"\b{n}", text)}
