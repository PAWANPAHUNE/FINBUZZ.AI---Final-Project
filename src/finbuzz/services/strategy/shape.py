"""How the parts of a strategy belong together: and, or, two sales, which share is first, and
what a figure beside another figure is for. Each of these can be filled in with the right figures
and still be another strategy.
"""

from __future__ import annotations

import re

from finbuzz.quant import formula, say
from finbuzz.quant.formula import Join, Minus, Node
from finbuzz.services.strategy import meaning, proof, second
from finbuzz.services.strategy.found import PLACES, Found
from finbuzz.services.strategy.meaning import OR, Read, Stretch, every, part_at
from finbuzz.services.strategy.said import MONTH, WEEK, YEAR, clause_at, plain
from finbuzz.services.strategy.words import Draft, Figure

_AND = re.compile(r"\b(?:and|aur|but|with|plus)\b")


def look_at(found: Found, draft: Draft) -> None:
    for name, raw, read in found.rules:
        _joined(found, name, raw, read)
        if name in ("sell_when", "sell_market"):
            _till(found, name, read)
            _held_while(found, name, raw, read)
    _first(found)
    _ranks(found)
    _two_figures(found, draft)
    _phrases(found)
    _verbs_behind(found)


def _text(read: Read) -> str:
    places = sorted(at for held in read.quotes for at in held)
    return read.whole[places[0].start : max(p.end for p in places)] if places else ""


def _joined(found: Found, name: str, raw: Node, read: Read) -> None:
    joins = [n for n in every(raw) if isinstance(n, Join)]
    kinds = {n.word for n in joins}
    text = _text(read)
    if name == "sell_when" and kinds == {"and"} and meaning.sells_twice(read):
        found.fault(f"{PLACES[name]}: the words name more than one reason to sell, and the rule "
                    "sells only when all of them are true at once: join them with or",
                    hard=False)  # fmt: skip
    if not (kinds and OR.search(text)):
        return
    own = [p.text for p in proof.pieces(read, None)]
    if kinds == {"or"} and len(own) > 2 and _AND.search(text) and not _all_of_one_kind(joins):
        found.fault(f"{PLACES[name]}: the words hold an “and” as well, and the rule is content "
                    "with one of its parts", hard=False)  # fmt: skip
    elif kinds == {"and", "or"}:
        found.tell(f"“{' … '.join(t.strip() for t in own)}” holds both “and” and “or”. It is read "
                   f"as: {say.rule(formula.written(raw), {}, {})}.")  # fmt: skip


def _all_of_one_kind(joins: list[Join]) -> bool:
    return all(meaning.calls(p, "weekday", "month", "lag") for n in joins for p in n.parts)


_TILL = re.compile(r"\b(?:hold|keep|stay|remain|rakh\w*)\b[^.;,]{0,25}\b(?:till|until)\b")
_DOWN_TO = re.compile(r"\b(?:till|until)\b.{0,40}\b(?:drop\w*|fall\w*|cross\w*|break\w*|leave\w*|"
                      r"goes|clos\w+|out)\b")  # fmt: skip


def _till(found: Found, name: str, read: Read) -> None:
    text = " ".join(part_at(read.whole, at.start) for held in read.quotes for at in held)
    if _TILL.search(text) and not _DOWN_TO.search(text):
        found.tell(f"“{text}” can be meant in two ways. It is read as: sells when "
                   f"{say.rule(formula.written(read.tree), {}, {})}.")  # fmt: skip


_WHILE = re.compile(r"(?:\b(?:hold|keep|stay|remain)\b[^.;,]{0,30}\b(?:while|as long as|whilst)|"
                    r"\bjab tak(?=[^.;]*\brakh))\b(?P<rest>.*)")  # fmt: skip


def _held_while(found: Found, name: str, raw: Node, read: Read) -> None:
    """ "Hold it while it is above the average" sells when it is below."""
    for at in (at for held in read.quotes for at in held):
        begin = max((m.end() for m in re.finditer(r"[.;,]\s", read.whole[: at.start])), default=0)
        if not (hit := _WHILE.search(read.whole, begin, at.end)):
            continue
        ways = proof.way_in(hit["rest"])
        signs = {proof.polarity(n, turned) for n, turned in proof.comparisons(raw)}
        if len(ways) == 1 and ways == signs:
            found.fault(f"{PLACES[name]}: “{hit[0]}” says when to hold, and the rule sells then",
                        hard=False)  # fmt: skip


_LOW = re.compile(rf"{meaning.LOWEST.pattern}|\b(?:lower|low|smaller|cheaper|kam|sasta|saste|"
                  r"weaker|worse|calm\w*|nichl\w*)\b")  # fmt: skip
_HIGH = re.compile(rf"{meaning.HIGHEST.pattern}|\b(?:higher|high|bigger|larger|stronger|zyada|"
                   r"jyada|more|better|nearest|closest)\b")  # fmt: skip


def _first(found: Found) -> None:
    """Which share comes first is a direction as well, and needs a word like every other one."""
    for name, raw, read in found.rules:
        if name != "first":
            continue
        text = _text(read)
        low, high = bool(_LOW.search(text)), bool(_HIGH.search(text))
        is_turned = isinstance(raw, Minus)
        if low != high and low != is_turned and not meaning.calls(raw, "stdev"):
            found.fault(f"{PLACES[name]}: “{text}” wants the {'lowest' if low else 'highest'} "
                        "first, and the rule the other way round", hard=False)  # fmt: skip
        elif low == high:
            found.tell(f"“{text}” does not say which comes first. It is read as: the highest of "
                       f"{say.rule(formula.written(raw), {}, {})}.")  # fmt: skip


_PERIODS = (
    (r"\bweek|\bhaft", WEEK),
    (r"\bmonth|\bmahin", MONTH),
    (r"\byear|\bsaal|\bannual", YEAR),
)


def _ranks(found: Found) -> None:
    """The top of the week is no top of the day, and both rules look at the same list."""
    over = {name: set(second.ranked_over(raw)) for name, raw, _ in found.rules}
    for name, _, read in found.rules:
        text = " ".join(part_at(read.whole, at.start) for held in read.quotes for at in held)
        if not over[name]:
            continue
        said = {
            int(s.value)
            for s in found.said
            if s.kind == "days"
            and any(at.start <= s.at[0] < at.end for held in read.quotes for at in held)
        }
        if not said:
            said = {n for words, n in _PERIODS if re.search(words, text)
                    and not re.search(rf"(?:every|each|har|per) (?:{words})", text)}  # fmt: skip
        if said and not said & over[name]:
            found.fault(f"{PLACES[name]}: “{text}” names another time for the order of the shares",
                        hard=False)  # fmt: skip
    if over.get("buy") and over.get("sell_when") and over["buy"] != over["sell_when"]:
        found.fault("the rule to buy puts the shares in order by another time than the rule to "
                    "sell", hard=False)  # fmt: skip


# What a figure is for


_COST = re.compile(r"\b(?:fees?|broker\w*|charge\w*|commission\w*|costs?|per order|an order)\b")
_FEE = re.compile(rf"{_COST.pattern}|\b(?:a|per) trade\b")
_EACH = re.compile(
    r"\b(?:each|per|every|har|apiece|equal\w*|one|a (?:share|stock)|(?:in|for) a|ek)\b"
)
_ON_TOP = re.compile(r"\b(?:after|once|baad|pe|at)\b")
_TIME_OF_A_MOVE = re.compile(r"\b(?:in|over|within|during|last|past|previous|me|mein)\s*(?:the )?"
                             r"(?:last |past )?$")  # fmt: skip
_AFTER_A_THING = re.compile(
    r"\s*after\b(?! (?:that|then|this|the (?:buy\w*|purchase|entry)|buy\w*|purchas\w*|"
    r"entry|entering|khar\w+|which|it was bought|i buy)\b)(?=\s+\w)"
)


def _at(found: Found, held: Figure) -> list[Stretch]:
    """Where the figure of a field stands."""
    quote = plain(held.words).strip(" .,;:\"'")
    value = meaning.exact(held.value)
    return [Stretch(*s.at) for s in found.figures(quote) if s.value == value]


_IN_SO_LONG = re.compile(
    r"\b(?:in|over|last|past) (?:the )?(?:last |past )?\d+[- ]?(?:days?|weeks?|months?|din)\b"
    r"|\b\d+ ?(?:din|days?|hafte|mahine|months?|weeks?) (?:me|mein|ke andar)\b"
    r"|\b(?:in|on) (?:a|one) (?:single )?day\b|\bek (?:hi )?din (?:me|mein)\b"
)


_ALL = r"(?:account|portfolio|capital|overall|equity|net worth)"
_WHOLE = re.compile(rf"\b{_ALL}\b[^\d,.;]{{0,25}}$")
_OF_WHOLE = re.compile(
    rf"\s*(?:%|percent|per cent)?\s*(?:of|on|in|from) (?:the |my |total )*{_ALL}\b"
)


_OF_ANOTHER = re.compile(
    r"\s*(?:%|percent|per cent)?\s*(?:below|above|under|over) (it|that|this|the average|the same)\b"
    r"(?! (?:buy|entry|purchase|cost|price))"
)
_ONLY_IF = re.compile(r"\b(?:only|sirf|tabhi) (?:if|when|with|in|at|jab)\b[^,.;\d]{0,20}$")
_A_LIMIT = re.compile(r"\b(?:less than|more than|above|below|under|over|within) (?:rs\.? ?|₹ ?)?$")


def _two_figures(found: Found, draft: Draft) -> None:
    whole = found.whole

    def tell(name: str, text: str, why: str) -> None:
        found.fault(f"{PLACES[name]}: “{text}” {why}", hard=False)

    for name in ("amount", "fee_per_order"):
        if held := getattr(draft, name):
            texts = [clause_at(whole, at.start) for at in _at(found, held)]
            of = _COST if name == "amount" else _FEE
            is_fee = [bool(of.search(t)) for t in texts]
            if (
                texts
                and name == "amount"
                and any(_A_LIMIT.search(whole[: at.start]) for at in _at(found, held))
            ):
                tell(name, texts[0], "is a limit, and here it is the sum for each purchase")
            if texts and name == "amount" and all(is_fee):
                tell(name, texts[0], "speaks of a cost")
            if texts and name == "fee_per_order" and not any(is_fee):
                tell(name, texts[0], "does not speak of a cost")
    if held := draft.weight_percent:
        texts = [_wider(whole, at) for at in _at(found, held)]
        if texts and not any(_EACH.search(t) for t in texts):
            found.tell(f"“{texts[0]}” does not say of what. It is read as {held.value:g}% of the "
                       "account in each purchase.")  # fmt: skip
        if draft.positions and draft.positions.value * held.value > 100:
            found.tell(f"{draft.positions.value:g} places of {held.value:g}% are more than the "
                       "account holds. It is read as both, and money is there for only "
                       f"{int(100 // held.value)} at a time.")  # fmt: skip
    if held := draft.target_percent:
        for at in _at(found, held):
            clause = clause_at(whole, at.start)
            if re.search(r"\btrail|\btsl\b", clause):
                tell("target_percent", clause, "names a stop that follows only after this gain, "
                     "which cannot be said: here it sells at the gain")  # fmt: skip
    for name in ("target_percent", "stop_percent"):
        for at in _at(found, held) if (held := getattr(draft, name)) else ():
            clause = part_at(whole, at.start)
            if _IN_SO_LONG.search(clause):
                tell(name, clause, "is a move in a time, and here it counts from the purchase on")
            if hit := _OF_ANOTHER.match(whole, at.end):
                tell(name, clause, f"compares with something before it (“{hit[1]}”), and here it "
                     "counts from the purchase")  # fmt: skip
            if name == "target_percent" and _ONLY_IF.search(whole[: at.start]):
                tell(name, clause, "is a condition for another sale, and here it sells by itself")
            if _WHOLE.search(whole[: at.start]) or _OF_WHOLE.match(whole, at.end):
                tell(name, clause, "speaks of the whole account, and here it counts for each share")
    if held := draft.trail_percent:
        for at in _at(found, held):
            clause = clause_at(whole, at.start)
            others = [s for s in found.said if s.kind == "percent" and s.value != held.value
                      and part_at(whole, s.at[0]) == part_at(whole, at.start)]  # fmt: skip
            if re.search(r"\b(?:after|once|baad)\b[^,.;]{0,15}$", whole[: at.start]) or (
                others and re.search(r"\b(?:after|once|baad)\b", clause)
            ):
                tell("trail_percent", clause, "lets the stop follow only later, and here it "
                     "follows from the purchase on")  # fmt: skip
    _days(found, draft, tell)
    _places(found, draft, tell)


def _wider(whole: str, at: Stretch) -> str:
    """The clause, and the word right behind it: "10% of the account, equally"."""
    clause = clause_at(whole, at.start)
    begin = max(whole.find(clause), 0)
    return whole[begin : begin + len(clause) + 12]


_LATER = re.compile(r"\b(?:not|doesn't|does not|nahi|never|unless|if|jab|agar)\b")


def _days(found: Found, draft: Draft, tell) -> None:
    whole = found.whole
    for name in ("after_days", "at_least_days"):
        if not (held := getattr(draft, name)):
            continue
        places = _at(found, held)
        clauses = {at: part_at(whole, at.start) for at in places}
        if places and all(_AFTER_A_THING.match(whole, at.end) for at in places):
            tell(name, clauses[places[0]], "counts from something else than the purchase, and here "
                 "the days count from the purchase")  # fmt: skip
        elif places and all(_TIME_OF_A_MOVE.search(whole[: at.start]) and _moves(clauses[at])
                            for at in places):  # fmt: skip
            tell(name, clauses[places[0]], "is the time in which the price moves, and here it is "
                 "the time until the sale")  # fmt: skip


def _moves(clause: str) -> bool:
    return bool(
        meaning.FALL.search(clause) or meaning.RISE.search(clause)
        or re.search(r"\b(?:target|not hit|hit|reach\w*)\b", clause)
    )  # fmt: skip


_IN_A_TIME = re.compile(
    r"\s*(?:new )?(?:trades?|buys|purchases?|orders?|stocks?|shares?)? ?(?:per|a|each|every|har|"
    r"in a) (?:day|week|month|din|haft\w*|mahin\w*)\b"
)


def _places(found: Found, draft: Draft, tell) -> None:
    """ "The top 20" of the sale is no number of places, and "5 trades a week" is none either."""
    if not (held := draft.positions):
        return
    for at in _at(found, held)[:1]:
        clause = part_at(found.whole, at.start)
        if _IN_A_TIME.match(found.whole, at.end):
            tell("positions", clause, "is a number of purchases in a time, and here it is the "
                 "most shares held at once")  # fmt: skip
        elif meaning.OUT.search(clause):
            tell("positions", clause, "speaks of when to sell, and here it is the most shares held "
                 "at once")  # fmt: skip


_PHRASES = (
    (re.compile(r"\b(?:aur|then|and|phir) (?:khari\w+|le lo|buy more|buy again|add)\b|"
                r"\b(?:buy|add|bought|khari\w+)\b[^,.;]{0,15}\bagain\b|\bdobara (?:khari\w+|lo)\b"),
     "a share that is held is not bought again before it is sold"),
)  # fmt: skip
_ALREADY = re.compile(r"\b(?:khari\w+|buy|lo|lena)\b")


def _phrases(found: Found) -> None:
    for pattern, why in _PHRASES:
        for hit in pattern.finditer(found.whole):
            ahead = found.whole[: hit.start()]
            if "again" in hit[0] or "more" in hit[0] or _ALREADY.search(ahead):
                found.fault(f"“{clause_at(found.whole, hit.end() - 1)}”: here {why}", hard=False)
                break


_AN_IF = re.compile(r"\s*(?:if|when|whenever|once|jab|agar|,|:)")


def _verbs_behind(found: Found) -> None:
    """ "Above 50 dma buy, below 20 dma sell": here each order stands behind its condition."""
    whole = found.whole.rstrip(" .!")
    verbs = list(meaning.SIDES.finditer(whole))
    if len(verbs) != 2 or verbs[1].end() != len(whole) or _AN_IF.match(whole, verbs[0].end()):
        return
    first, last = verbs
    if first.lastgroup == last.lastgroup or not proof.names_a_way(whole[: first.start()]):
        return
    own = {first.lastgroup: (0, first.start()), last.lastgroup: (first.end(), last.start())}
    for name, side in (("buy", "buy"), ("sell_when", "sell")):
        for _, _, read in (r for r in found.rules if r[0] == name):
            begin, end = own[side]
            for at in (at for held in read.quotes for at in held):
                if at.end <= begin or at.start >= end or at.end > end + len(first[0]) + 1:
                    found.fault(f"{PLACES[name]}: “{whole[at.start:at.end]}” stands beside the "
                                "other order: each order stands behind its condition here",
                                hard=False)  # fmt: skip
                    return
