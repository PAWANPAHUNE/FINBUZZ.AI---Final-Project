"""Is there a word of the person for everything that a rule does, and a rule for every word?

meaning.py looks for words that speak against a rule. Silence is no proof, so this goes the other
way: each comparison needs a word for its direction, and each condition in the words needs a
comparison. A direction that the words turn round is a doubt. One that they do not name at all is
told, because "buy at 1500" is said like that by many people.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Literal, NamedTuple

from finbuzz.quant import formula, say
from finbuzz.quant.formula import Call, Compare, Math, Minus, Name, Node, Not
from finbuzz.quant.formula import Number as Num
from finbuzz.services.strategy import meaning, readings, second
from finbuzz.services.strategy.meaning import NEXT, NOT, OTHER, Read, Sign, Stretch, calls, every
from finbuzz.services.strategy.said import CUT, NAMED, Said, clause_at, figures

Role = Literal["stop", "target", "risk", ""]


# What a percentage is for: "target 8 sl 4", "10% profit 5% loss"

_CUES = re.compile(
    r"\b(?:(?P<risk>risk\w*|jokhim)"
    r"|(?P<stop>t?sl|(?:trailing )?stop(?:[- ]?loss)?|loss(?:es)?|lose|nuksan|ghata|down|falls?|"
    r"fell|drops?|gir\w*|neeche|niche|below)"
    r"|(?P<target>targets?|tgt|tp|profits?|gains?|munafa|fayda|up|rises?|rose|badh\w*|upar|above))\b"
)


def role_of(whole: str, said: Said) -> Role:
    """The cue that belongs to this figure and not to the one beside it. In "target 8 sl 4" the
    cues go first, in "10% profit 5% loss" the figures do."""
    clause = clause_at(whole, said.at[0])
    begin = max(whole.rfind(clause, 0, said.at[0] + len(clause)), 0)
    end = begin + len(clause)
    figures = [m.span() for m in _FIGURE.finditer(whole, begin, end)]
    cues = list(_CUES.finditer(whole, begin, end))
    if not cues:
        return ""
    before = [m for m in cues if m.end() <= said.at[0]]
    behind = [m for m in cues if m.start() >= said.at[1]]
    is_first = not figures or cues[0].start() < figures[0][0]
    held = (before[-1:] or behind[:1]) if is_first else (behind[:1] or before[-1:])
    return held[0].lastgroup if held else ""  # type: ignore[return-value]


_FIGURE = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")


# Pieces of the words, and the comparisons of the rule


class Piece(NamedTuple):
    at: Stretch
    text: str


def pieces(read: Read, side: str | None = None) -> list[Piece]:
    """The parts of the sentences that the quotes stand in, one for each condition."""
    whole = read.whole
    cuts = [m.span() for m in CUT.finditer(whole)]
    cuts += [(m.start(), m.end()) for m in NEXT.finditer(whole)]
    # "Between 40 and 60" is one condition, and so is "10% or more".
    cuts = [c for c in cuts if not (_BETWEEN.search(whole[: c[0]]) or _OR_MORE.match(whole, c[0]))]
    cuts.sort()
    parts, begin = [], 0
    for start, end in [*cuts, (len(whole), len(whole))]:
        if start > begin:
            parts.append(Stretch(begin, start))
        begin = max(begin, end)
    quotes = [at for places in read.quotes for at in places]
    held = [p for p in parts if any(at.start < p.end and p.start < at.end for at in quotes)]
    if side:
        other = "sell" if side == "buy" else "buy"
        own = [p for p in held if meaning.side_of(whole, p) != other]
        held = own or held
    return [Piece(p, whole[p.start : p.end]) for p in held]


_OR_MORE = re.compile(r"\s(?:or|and|ya) (?:(?:us|is)se )?(?:more|less|higher|lower|above|"
                      r"below|better|"
                      r"over|under|greater|zyada|kam)\b(?! than)"
                      r"(?! \w*\d)(?! (?:the|its|their|a)\b)")  # fmt: skip
_BETWEEN = re.compile(r"\bbetween\b(?:(?!\sand\s)[^,.;]){0,40}$")


def comparisons(tree: Node, turned: bool = False) -> Iterator[tuple[Compare, bool]]:
    """Each with whether a "not" turns it round."""
    if isinstance(tree, Compare):
        yield tree, turned
        return
    for part in meaning.inside(tree):
        yield from comparisons(part, turned != isinstance(tree, Not))


_IDEAS: tuple[tuple[re.Pattern, frozenset[str]], ...] = tuple(
    (re.compile(words), frozenset(names.split()))
    for words, names in (
        (r"\brsi\b", "rsi"),
        (r"\bmacd\b", "ema"),
        (r"\batr\b", "atr"),
        (r"\bbollinger|\bbands?\b", "stdev zscore sma"),
        (r"\bvolumes?\b|\bturnover\b", "volume volume_ratio"),
        (r"\b(?:green|red|bullish|bearish) (?:day|candle)s?\b|\bgap(?:s|ped)?[- ](?:up|down)\b|"
         r"\b(?:the|its|day's|today's) open\b", "open"),
        (r"(?<![a-z])[sde]?ma\b|\baverages?\b|\bausat\b", "sma ema volume_ratio zscore"),
        (r"\bhigher highs?\b|\b(?:yesterday|previous|prior|last|yearly|annual|week|month|year|day)"
         r"(?:'s)?[- ](?:day's |week's )?highs?\b|\bnew high", "highest high"),
        (r"\blower lows?\b|\b(?:yesterday|previous|prior|last|yearly|annual|week|month|year|day)"
         r"(?:'s)?[- ](?:day's |week's )?lows?\b|\bnew low", "lowest low"),
        (r"\b(?:beat|beats|beating|(?:out|under)perform\w*)\b|\brelative strength\b(?! index)",
         "above_index"),
        (r"\b(?:mon|tues|wednes|thurs|fri)day", "weekday"),
        (r"\b(?:january|february|april|june|july|august|september|october|november|december)\b",
         "month"),
    )
)  # fmt: skip
"""What these words speak of, and the names of which one must then be in a rule."""


def _names(node: Node) -> set[str]:
    return {n.name for n in every(node) if isinstance(n, (Call, Name))}


def _fits(node: Compare, piece: Piece, read: Read) -> int:
    """How much of a comparison a piece of the words speaks of."""
    names = _names(node)
    score = sum(2 for words, held in _IDEAS if held & names and words.search(piece.text))
    values = {v for v, _ in meaning.with_role(node)} - {0, 1}
    for said in read.said:
        if piece.at.start <= said.at[0] < piece.at.end:
            part = said.value / 100
            score += 3 * bool({said.value, 1 - part, 1 + part} & values)
    if "rank" in names and (_FIRST.search(piece.text)):
        score += 2
    if "lag" in names and _DAYS_BEFORE.search(piece.text):
        score += 2
    if "change" in names and _MOVES.search(piece.text):
        score += 1
    if any(readings.by_name(n).said and readings.by_name(n).said.search(piece.text)
           for n in readings.used(node)):  # fmt: skip
        score += 3
    return score


_FIRST = re.compile(rf"{meaning.HIGHEST.pattern}|{meaning.LOWEST.pattern}|\brank")
_DAYS_BEFORE = re.compile(r"in a row|consecutive|straight|lagatar|running|\byesterday|\btoday|"
                          r"\b(?:previous|prior|last) (?:day|close|candle)|\bris(?:es|ing)|"
                          r"\bfalling|\bcross")  # fmt: skip
_MOVES = re.compile(rf"{meaning.FALL.pattern}|{meaning.RISE.pattern}|\breturns?\b")


# Up or down

_UP = re.compile(
    rf"\b(?:{meaning.ABOVE}|higher|more|{meaning.RISE.pattern[5:-3]}|green|bullish|positive|"
    r"break(?:s|ing|out)?|broke|t(?:od|oot|ut)(?!ay)\w*|increas\w*|grow\w*|twice|double|"
    r"triple|times|high volume|minimum|min|\d ?x|beats?|beating|outperform\w*|upwards?|"
    r"strong\w*|heavy|big|large)\b|>|\d\+"
)
_DOWN = re.compile(
    rf"\b(?:{meaning.BELOW}|lower|less|{meaning.FALL.pattern[5:-3]}|red|bearish|negative|"
    r"maximum|max|underperform\w*|lag(?:s|ging)?|downwards?|decreas\w*|shrink\w*|dry|dries|"
    r"low volume|weak\w*)\b|<"
)
_NO_WAY = re.compile(
    r"\bya (?:us|is)se (?:zyada|kam)\b|"  # "2% ya usse zyada gire"
    r"\b(?:lower|upper|middle|mid) (?:bollinger )?(?:bands?|line)\b|"
    r"\b(?:bands?) (?:ke |ka |ki )?(?:lower|upper|middle)\b|\bup to\b|\bsabse (?:zyada|jyada|kam)\b"
)
"""Names that hold such a word and say no direction."""
_FROM = re.compile(r"\bfrom (?:(below|neeche|under)|(above|upar|over))\b")
_LOW_ONE = re.compile(
    r"\blower (?:bollinger )?band|\bbands? (?:ke |ka )?lower\b|\blows?\b|\bbottom|\blowest\b"
)
_HIGH_ONE = re.compile(r"\bupper (?:bollinger )?band|\bbands? (?:ke |ka )?upper\b|\bhighs?\b|"
                       r"\bpeak|\btop\b|\bhighest\b")  # fmt: skip


_BREAK = re.compile(r"\b(?:break(?:s|ing)?|broke|broken|t(?:od|oot|ut)(?!ay)\w*)\b")


def way_in(text: str, side: str | None = None) -> set[Sign]:
    """The directions that a piece names. Touching a low is a way down, and crossing from below is
    one up."""
    text = _FROM.sub(lambda hit: " above " if hit[1] else " below ", text)
    bare = _NO_WAY.sub(" ", text)
    if side == "sell":
        bare = _BREAK.sub(" below ", bare)  # "25 DMA tute to niklo" is a fall through it.
    ways: set[Sign] = set()
    for pattern, way in ((_UP, ">"), (_DOWN, "<")):
        for hit in pattern.finditer(bare):
            before = len(NOT.findall(bare[: hit.start()]))
            ways.add(OTHER[way] if before % 2 else way)  # type: ignore[index]
    if not ways:
        ways |= {"<"} if _LOW_ONE.search(text) else set()
        ways |= {">"} if _HIGH_ONE.search(text) else set()
    return ways


def weight(node: Node) -> float:
    """How much of a yardstick a side is: the price is measured by its average, not the other way
    round, and everything is measured by a plain number."""
    match node:
        case Num():
            return 10_000
        case Name(name=name):
            return {"open": 0.2}.get(name, 0)
        case Call(name="atr"):
            return -1  # The price is the yardstick of its range.
        case Call(name="lag", args=(of, days)):
            return weight(of) + 0.5 * (days.value if isinstance(days, Num) else 1)
        case Call(args=args):
            days = args[-1].value if args and isinstance(args[-1], Num) else 0
            inner = weight(args[0]) if len(args) > 1 else 0
            return days + (inner if inner < 10_000 else 0)
        case Math(left=a, right=b):
            both = [w for w in (weight(a), weight(b)) if w < 10_000]
            return max(both, default=10_000)
        case Minus(of=of):
            return weight(of)
    return 0


def polarity(node: Compare, turned: bool) -> Sign | None:
    left, right = weight(node.left), weight(node.right)
    if node.sign in ("==", "!=") or left == right:
        return None
    sign: Sign = node.sign[0]  # type: ignore[assignment]
    return OTHER[sign] if (left > right) != turned else sign


def _is_before(node: Compare) -> bool:
    """Both sides are of earlier days: one half of a crossing, or one of several days in a row."""
    sides = meaning.inside(node)
    return any(calls(s, "lag") for s in sides) and all(
        calls(s, "lag") or not _names(s) for s in sides
    )


def _by_figure(node: Compare, turned: bool, piece: Piece, read: Read) -> bool | None:
    """What meaning.py says about this comparison alone. True: the words point the other way."""
    tree = Not(node) if turned else node
    one, found = read._replace(tree=tree), None
    for said in read.said:
        if not piece.at.start <= said.at[0] < piece.at.end:
            continue
        wrong = meaning.verdict(one, said)
        if wrong:
            return True
        found = False if wrong is False else found
    return found


# The checks


def doubts(name: str, read: Read, raw: Node, apart: list[Stretch], bought: Node | None = None, *,
           is_told: bool = False) -> Iterator[tuple[str, bool]]:  # fmt: skip
    """What the words turn round or leave open, and whether it is a doubt. `raw` is the rule with
    the names of open readings, `apart` the places that something else in the form stands on."""
    side = {"buy": "buy", "sell_when": "sell"}.get(name)
    held = pieces(read, side)
    if not held:
        return
    used: set[Piece] = set()
    nodes = list(comparisons(raw))
    there = second.read([(p.at.start, p.text) for p in held], figures(read.whole))
    flat = [r for found in there for r in found]
    known = [n for n, _ in nodes] + ([n for n, _ in comparisons(bought)] if bought else [])
    for node, turned in nodes:
        scores = {p: _fits(node, p, read) for p in held}
        best = max(scores.values())
        own = [p for p in held if scores[p] == best] if best else held
        used |= set(own) if best else set()
        if _is_before(node) and (mains := _mains(node, nodes)):
            if text := _earlier(node, turned, mains, " ".join(p.text for p in held)):
                yield text, True
            continue
        if _is_before(node) and any(re.search(r"\bcross", p.text) for p in own):
            yield (
                "a crossing needs the day itself and the day before, and one of them is missing",
                True,
            )
        is_so = second.direction(node, turned, flat)
        if is_so is False and not readings.used(node):
            yield (f"the words “{' … '.join(p.text.strip() for p in own)}” and the rule point in "
                   "different directions"), True  # fmt: skip
        ways = list(_way(node, turned, own, read, side)) if is_so is None else [("", False)]
        yield from (way for way in ways if way[0])
        if not (ways or is_told or _names(node) & _NO_SIDES or readings.used(node)
                or bought and _is_the_same(node, bought, own)):  # fmt: skip
            yield from _agree(node, turned, own, flat)
    yield from _rows(raw, held, read)
    yield from _calendar(raw, held)
    for reading in map(readings.by_name, readings.used(raw)):
        used |= {p for p in held if reading.said and reading.said.search(p.text)}
    if name != "first":
        yield from _unmade(held, there, known, raw, apart)
    used |= {p for p, found in zip(held, there, strict=True)
             if found and all(r.pairs and second.is_there(r, known) for r in found)}  # fmt: skip
    yield from _left(held, used, raw, apart, read, len(nodes))
    yield from _bands(read, raw)
    if not all(p in used for p in held):
        yield from _count(held, raw, apart, nodes)
    if name == "buy":
        yield from _happenings(held, raw)


_NO_SIDES = {"rank", "weekday", "month", "above_index"}
"""Looked at in a way of their own."""


def _is_the_same(node: Compare, bought: Node, own: list[Piece]) -> bool:
    """ "Sell below it": the two things of the rule to buy, the other way round."""
    if not any(_IT.search(p.text) or not re.search(r"\d", p.text) for p in own):
        return False
    made = second.compared(node)
    return any(made.keys() & second.compared(n).keys() for n, _ in comparisons(bought))


def _agree(node: Compare, turned: bool, own: list[Piece], there: list[second.Reading]
           ) -> Iterator[tuple[str, bool]]:  # fmt: skip
    """Two readings of the same words, one by the model and one by code."""
    if any(_ROW.search(p.text) for p in own) or second.confirmed(node, there):
        return
    if _is_before(node) and any(_DAYS_BEFORE.search(p.text) for p in own):
        node = Compare(node.sign, *_without_lag(node))
        if second.confirmed(node, there):
            return
    said = " … ".join(p.text.strip() for p in own)
    shown = say.rule(formula.written(Not(node) if turned else node), {}, {})
    if all(r.is_sure for r in there):
        yield f"“{said}” names other things than the rule compares: {shown}", True
    else:
        yield f"“{said}” is read as: {shown}.", False


def _unmade(held: list[Piece], there: list[list[second.Reading]], known: list[Compare], raw: Node,
            apart: list[Stretch]) -> Iterator[tuple[str, bool]]:  # fmt: skip
    """What code reads in the words and the rule does not compare."""
    if readings.used(raw) or _names(raw) & _NO_SIDES or any(_ROW.search(p.text) for p in held):
        return
    for piece, reading in zip(held, there, strict=True):
        if any(a.start < piece.at.end and piece.at.start < a.end for a in apart):
            continue
        shifted = [Compare(n.sign, *_without_lag(n)) for n in known]
        if not all(second.is_there(r, [*known, *shifted]) for r in reading):
            yield f"the rule does not compare what “{piece.text.strip()}” names", True


def _count(held: list[Piece], raw: Node, apart: list[Stretch],
           nodes: list[Turned]) -> Iterator[tuple[str, bool]]:  # fmt: skip
    """Two conditions in the words and one in the rule: one of them was lost."""
    asks = [p for p in held
            if _ASKS_FOR.search(_NO_WAY.sub(" ", p.text)) and not _MORE.match(p.text)
            and not any(a.start < p.at.end and p.at.start < a.end for a in apart)]  # fmt: skip
    there = sum(not (_is_before(n) and _mains(n, nodes)) for n, _ in nodes)
    there += len([n for n in readings.used(raw) if readings.by_name(n).kind == "rule"])
    if 0 < there < len(asks):
        shown = "” and “".join(p.text for p in asks)
        yield f"“{shown}” are {len(asks)} conditions, and the rule holds {there}", True


_HAPPENS = re.compile(
    r"\b(?:drops?|falls?|fell|dips?|slips?|goes|moves?|rises?|climbs?|gets?|comes?|breaks?) "
    r"(?:back )?(?:above|below|under|over)\b"
    r"|\b(?:ke|se) (?:neeche|niche|upar) (?:ja\w+|aa\w+|gir\w*)\b"
)


def _happenings(held: list[Piece], raw: Node) -> Iterator[tuple[str, bool]]:
    """ "When it falls below" is one day for some people and every day below for others."""
    if calls(raw, "lag"):
        return
    for piece in held:
        if hit := _HAPPENS.search(piece.text):
            yield (f"“{hit[0]}” is read as: on every day on which it is so, and not only on the "
                   "first one. Write “crosses” for the first day alone."), False  # fmt: skip


def _way(
    node: Compare, turned: bool, own: list[Piece], read: Read, side: str | None
) -> Iterator[tuple[str, bool]]:
    names = _names(node)
    want = polarity(node, turned)
    said = " … ".join(p.text for p in own)
    is_out = meaning.OUT.search(said) or NOT.search(said)
    if "rank" in names and want == ">" and side == "buy" and not is_out:
        yield f"“{said}” names the first places, and the rule takes the others", True
    if want is None or names & {"rank", "weekday", "month"} or readings.used(node):
        return
    verdicts = [_by_figure(node, turned, p, read) for p in own]
    if True in verdicts:
        return  # meaning.py says it.
    if False in verdicts:
        return
    if any(second.BETWEEN.search(p.text) for p in own):
        want_ = _of_two(node, own, read)
        if want_ and want_ != want:
            yield "these words name something between two, and the rule is outside of both", True
        return
    ways = set().union(*(way_in(p.text, side) or _before(p, read.whole) for p in own))
    if ways == {OTHER[want]}:
        yield f"the words “{said}” and the rule point in different directions", True
    elif want not in ways or len(ways) > 1:
        shown = say.rule(formula.written(Not(node) if turned else node), {}, {})
        yield (
            f"“{said}” does not say clearly whether above or below. It is read as: {shown}.",
            False,
        )


def _before(piece: Piece, whole: str) -> set[Sign]:
    """In "above both the 50 and 200 day averages" the second one shares the word."""
    ahead = whole[: piece.at.start]
    while hit := _GOES_WITH.search(ahead):
        if hit[0].startswith(",") and not _AN_ITEM.fullmatch(piece.text):
            break
        clause = clause_at(whole, len(_GOES_WITH.sub("", ahead)) - 1)
        if ways := way_in(clause):
            return ways
        ahead = ahead[: ahead.rfind(clause)]
    return set()


_AN_ITEM = re.compile(r"\s*(?:the |its )?\d+(?:[- ]?(?:day|d))?(?: ?(?:[sde]?ma|averages?|highs?|"
                      r"lows?))?\s*")  # fmt: skip
_GOES_WITH = re.compile(r"(?:\s(?:and|or|ya|aur|&)|,)\s*$")


def _of_two(node: Compare, own: list[Piece], read: Read) -> Sign | None:
    """Between 40 and 60: at least the smaller and at most the bigger one."""
    held = sorted({s.value for s in read.said for p in own
                   if s.kind != "days" and p.at.start <= s.at[0] < p.at.end})  # fmt: skip
    mine = {v for v, role in meaning.with_role(node) if not role} & set(held)
    if len(held) != 2 or len(mine) != 1:
        return None
    return ">" if mine == {held[0]} else "<"


Turned = tuple[Compare, bool]


def _shape(node: Compare) -> frozenset[str]:
    return frozenset(formula.written(side) for side in _without_lag(node))


def _mains(node: Compare, nodes: list[Turned]) -> list[Turned]:
    """The comparisons of the day itself that this one of an earlier day belongs to."""
    return [(n, t) for n, t in nodes if not _is_before(n) and _shape(n) == _shape(node)]


def _earlier(node: Compare, turned: bool, mains: list[Turned], text: str) -> str:
    """A crossing is the other way round on the day before, and days in a row are all alike."""
    want = polarity(node, turned)
    if want is None:
        return ""
    is_same = any(polarity(n, t) == want for n, t in mains)
    if _ROW.search(text):
        return "" if is_same else "days in a row go the same way, and the rule turns one round"
    return _NO_CROSSING if is_same else ""


_NO_CROSSING = "a crossing is the other way round on the day before, and here both days are alike"


def _rows(raw: Node, held: list[Piece], read: Read) -> Iterator[tuple[str, bool]]:
    """Three days in a row are three comparisons, and all of them must be true."""
    for piece in held:
        counts = [s.value for s in read.said if s.kind in ("days", "plain")
                  and piece.at.start <= s.at[0] < piece.at.end
                  and not meaning.is_of_prices(read.whole, s)]  # fmt: skip
        if not (hit := _ROW.search(piece.text)) or not counts:
            continue
        alike = [_shape(n) for n, _ in comparisons(raw) if _names(n) - {"rank"}]
        most = max((alike.count(s) for s in alike), default=0)
        if calls(raw, "lag") and most not in counts:
            yield (f"“{piece.text}” asks for {min(counts):f} days {hit[0]}, and the rule looks at "
                   f"{most}"), True  # fmt: skip
        if any(isinstance(n, meaning.Join) and n.word == "or" and all(
                calls(p, "lag") or _DAY_ITSELF & _names(p) for p in n.parts) for n in every(raw)
               ) and not meaning.OR.search(piece.text):  # fmt: skip
            yield f"“{piece.text}” wants every one of these days, and the rule only one", True


_DAY_ITSELF = {"close", "open"}
_MONTHS = [n for n in NAMED if not n.endswith("day")]
_WEEKDAYS = [n for n in NAMED if n.endswith("day")]


def _calendar(raw: Node, held: list[Piece]) -> Iterator[tuple[str, bool]]:
    """From November to April is six months, whatever the signs of the rule are."""
    text = " , ".join(p.text for p in held)
    for role, names in (("month", _MONTHS), ("weekday", _WEEKDAYS)):
        parts = list(_whole_parts(raw, role))
        said = re.findall(rf"\b({'|'.join(names)})", text)
        if not parts or not said:
            continue
        last = len(names)
        wanted = {NAMED[n] for n in said}
        if len(wanted) == 2 and re.search(
            rf"\b{said[0]}\w* (?:to|till|until|through|-|se) (?:the )?{said[1]}", text
        ):
            first, end = NAMED[said[0]], NAMED[said[1]]
            wanted = {(first - 1 + n) % last + 1 for n in range((end - first) % last + 1)}
        if NOT.search(text):
            wanted = set(range(1, last + 1)) - wanted
        made = {n for n in range(1, last + 1) if all(_is_true(p, n) for p in parts)}
        if made != wanted:
            yield f"the {role}s of the rule are not the ones in “{text}”", True


def _whole_parts(node: Node, role: str) -> Iterator[Node]:
    """The largest parts of a rule that look at nothing but the month, or the weekday."""
    if _names(node) == {role} and isinstance(node, (Compare, meaning.Join, Not)):
        yield node
        return
    for part in meaning.inside(node):
        yield from _whole_parts(part, role)


def _is_true(node: Node, day: int) -> bool:
    match node:
        case meaning.Join(word=word, parts=parts):
            return (any if word == "or" else all)(_is_true(p, day) for p in parts)
        case Not(of=of):
            return not _is_true(of, day)
        case Compare(sign=sign, left=left, right=right):
            a, b = (float(s.value) if isinstance(s, Num) else day for s in (left, right))
            return {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b, "==": a == b,
                    "!=": a != b}[sign]  # fmt: skip
    return True


_ROW = re.compile(
    r"in a row|consecutive|straight|lagatar|running|"
    r"\bhigher highs?\b.* for \d+ days|\blower lows?\b.* for \d+ days"
)


def is_a_state(tree: Node) -> bool:
    """Whether the rule asks the same of the day itself and of a day before: "above its average"
    and not "higher than the day before"."""
    nodes = [n for n, _ in comparisons(tree)]
    shifted = [_without_lag(n) for n in nodes if _is_before(n)]
    return any((n.left, n.right) in shifted for n in nodes if not calls(n, "lag"))


def _without_lag(node: Compare) -> tuple[Node, Node]:
    def days(side: Node) -> list[float]:
        return [c.args[-1].value for c in calls(side, "lag") if isinstance(c.args[-1], Num)]

    back = min([*days(node.left), *days(node.right)], default=0) if _is_before(node) else 0

    def of(n: Node) -> Node:
        match n:
            case Call(name="lag", args=(inner, Num(value=v))):
                return of(inner) if v <= back else Call("lag", (of(inner), Num(v - back)))
            case Call(name=name, args=args):
                return Call(name, tuple(of(a) for a in args))
            case Math(sign=sign, left=a, right=b):
                return Math(sign, of(a), of(b))
            case Minus(of=inner):
                return Minus(of(inner))
        return n

    return of(node.left), of(node.right)


_ASKS_FOR = re.compile(rf"{_UP.pattern}|{_DOWN.pattern}|\bcross\w*")


def names_a_way(text: str) -> bool:
    return bool(_ASKS_FOR.search(_NO_WAY.sub(" ", text)))


def _left(held: list[Piece], used: set[Piece], raw: Node, apart: list[Stretch], read: Read,
          count: int) -> Iterator[tuple[str, bool]]:  # fmt: skip
    """Conditions in the quotes that the rule does not hold."""
    names = _names(raw)
    for name in readings.used(raw):
        for option in readings.by_name(name).options:
            if isinstance(option.gives, str):
                names |= _names(
                    formula.parse(readings.written(option, n=1, before=1), readings.names())
                )
    for piece in held:
        quoted = [Stretch(max(q.start, piece.at.start), min(q.end, piece.at.end))
                  for places in read.quotes for q in places
                  if q.start < piece.at.end and piece.at.start < q.end]  # fmt: skip
        text = " ".join(read.whole[q.start : q.end] for q in quoted)
        if any(a.start < piece.at.end and piece.at.start < a.end for a in apart):
            continue
        lacks = [w for w, of in _IDEAS if (hit := w.search(text)) and not of & names]
        if lacks:
            hit = lacks[0].search(text)
            yield f"the rule holds nothing for “{hit[0]}” in “{piece.text}”", True
        elif (piece not in used and count and _ASKS_FOR.search(text)
              and not _MORE.match(piece.text) and not _of_the_price(raw, piece.text)):  # fmt: skip
            yield f"the rule holds nothing for “{piece.text}”", True


_MORE = re.compile(r"\s*(?:more|less|higher|lower|above|below|better|greater|fewer|zyada|kam)\b"
                   r"(?!.*\d)")  # fmt: skip
""" "10% or more" is one condition."""


def _of_the_price(raw: Node, text: str) -> bool:
    """ "Price is above it", "sell below it": which one stands in the other half of the words."""
    ways, is_it = way_in(text), bool(_IT.search(text))
    return any(polarity(n, t) in ways
               and (is_it or any(isinstance(side, Name) for side in meaning.inside(n)))
               for n, t in comparisons(raw))  # fmt: skip


_IT = re.compile(r"\b(?:it|that|this|them|these|uske|usse|iske|isse)\b")


def _bands(read: Read, raw: Node) -> Iterator[tuple[str, bool]]:
    """The lower band is the average minus the deviations, the upper one plus."""
    text = " ".join(read.whole[p.start : p.end] for held in read.quotes for p in held)
    want = {sign for pattern, sign in ((_LOWER_BAND, "-"), (_UPPER_BAND, "+"))
            if pattern.search(text)}  # fmt: skip
    made = {n.sign for n in every(raw) if isinstance(n, Math) and n.sign in "+-"
            and calls(n.right, "stdev")}  # fmt: skip
    for node, _ in comparisons(raw):
        for side, other in ((node.left, node.right), (node.right, node.left)):
            if calls(side, "zscore"):
                is_low = isinstance(other, Minus) or isinstance(other, Num) and other.value < 0
                made.add("-" if is_low else "+")
    if want and made and not want & made:
        yield "these words name one Bollinger band and the rule the other", True


_LOWER_BAND = re.compile(r"\blower (?:bollinger )?band|\bbands? (?:ke |ka )?lower\b")
_UPPER_BAND = re.compile(r"\bupper (?:bollinger )?band|\bbands? (?:ke |ka )?upper\b")


def is_day(text: str) -> bool:
    return any(re.search(rf"\b{n}", text) for n in NAMED if n.endswith("day"))
