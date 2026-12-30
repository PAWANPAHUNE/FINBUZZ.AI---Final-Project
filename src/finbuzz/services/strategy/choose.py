"""What a description leaves open, and what the person chose.

Every open point comes with exact readings (readings.yaml). A choice is one line of text, such as
`golden-cross: 50-over-200` or `sell: stop 8`, so a page, a workflow, the Gym and an outside app can
all answer. Code puts the reading into the rules. No model is asked again.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from finbuzz.quant import formula, say
from finbuzz.quant.formula import Call, Compare, Name, Node, Number
from finbuzz.quant.spec import MARKET_INDEX
from finbuzz.services.kit import CannotDo
from finbuzz.services.strategy import evidence, named, readings, words
from finbuzz.services.strategy.found import RULES, Found
from finbuzz.services.strategy.readings import DAYS, GENERAL, Need, Option, Reading
from finbuzz.services.strategy.said import cannot_be, figures, is_short_sale, plain
from finbuzz.services.strategy.words import Draft, Figure, Rule, Share
from finbuzz.services.written import GROUPED

LEAVE = "leave-out"
FORM = "form"
"""The line that says which filled-in form the choices belong to."""
YOU = "you chose"
MARKET_RULES = ("only_when", "sell_market")
SALES = ("sell_when", "sell_market", "stop_percent", "stop_atr", "trail_percent", "trail_atr",
         "target_percent", "after_days")  # fmt: skip
SIZES = ("risk_percent", "weight_percent", "volatility_target_percent", "amount")
ASKED: dict[Need, str] = {
    "percent": "How many percent", "days": "How many trading days", "money": "How much money",
    "symbols": "The symbols of the shares, such as INFY, TCS",
}  # fmt: skip
MOST_PERCENT = 99
_SEVERAL_DAYS = ("The days of the week are those after whose close it is decided; the order is "
                 "filled at the next opening.")  # fmt: skip
_SEVERAL_CHANGES = "A change without a time is counted from one close to the next."
_AFTER_CLOSE = re.compile(r"\b(?:close|closing|evening|end of|shaam)\b")


@dataclass(frozen=True)
class Choice:
    id: str
    name: str
    says: str
    """What it does, exactly, in a sentence of code."""
    source: str
    needs: Need = ""
    gives: Any = None
    says_by: dict[str, str] = field(default_factory=dict)
    """The sentence for each reading of an open point: `golden-cross:20-over-50`."""


@dataclass(frozen=True)
class Point:
    id: str
    words: str
    """What the person wrote. Empty for a part that is missing."""
    what: str
    question: str
    choices: tuple[Choice, ...]
    may_leave: bool = False


@dataclass
class Chosen:
    """The form with what the person chose, and what must be shown of it."""

    draft: Draft
    signals: dict[str, str] = field(default_factory=dict)
    told: list[list[str]] = field(default_factory=list)
    """What it is about, the person's words, and what was chosen."""
    left_out: list[str] = field(default_factory=list)
    is_equal: bool = False
    index: str = ""


# Before the form is compared with the words


def lifted(draft: Draft, said: str, market: str) -> Draft:
    """The form with the name of a reading wherever a model has chosen one by itself, and without
    wishes that are none. It saves a second question to the model."""
    whole = plain(said)
    harmless = [c for c in draft.cannot if c.why in words.OPEN and is_harmless(c.words)]
    # These words have a point of their own, so they are not unclear as well.
    asked = [c for c in draft.cannot if c.why in words.OPEN and any(
        (hit := readings.get(id).said.search(plain(c.words))) and _is_most_of(hit[0], c.words)
        for id in ("equal-money", "weekly-chart", "hold-long"))]  # fmt: skip
    changed: dict[str, Any] = {
        "cannot": [c for c in draft.cannot if c not in harmless and c not in asked],
        "left_over": [*draft.left_over, *(c.words for c in harmless)],
    }
    if (held := draft.index) and not named.is_named(held.name, plain(held.words))[0]:
        for id, general in GENERAL.items():
            reading = readings.get(id)
            if reading.said.search(plain(held.words)) and held.name in _names_of(reading):
                changed["index"] = held.model_copy(update={"name": general})
    draft = draft.model_copy(update=changed)
    for reading, hit in evidence.vague(draft, whole):
        draft = _by_its_name(draft, reading, hit, market)
    return draft


def _is_most_of(part: str, words_: str) -> bool:
    """ "Weekly chart" of "on weekly chart", and not "weekly RSI" of "weekly RSI below 30"."""
    rest = plain(words_).replace(part, " ")
    return not re.search(r"\d", rest) and len(rest.split()) <= 2


def _names_of(reading: Reading) -> set[str]:
    return {o.gives for o in reading.options if isinstance(o.gives, str)}


def _by_its_name(draft: Draft, reading: Reading, hit: str, market: str) -> Draft:
    for place in RULES:
        if (held := getattr(draft, place)) is None:
            continue
        tree = _tree(held)
        for option in reading.of(market):
            made = readings.swap(tree, _tree(readings.written(option)), Name(reading.name))
            if made != tree:
                quotes = held.words
                if not any(reading.said.search(plain(q)) for q in quotes):
                    quotes = [*quotes, hit]
                rule = Rule(rule=formula.written(made), words=quotes)
                return draft.model_copy(update={place: rule})
    return draft


# What is open


@dataclass(frozen=True)
class Open:
    draft: Draft
    points: list[Point]
    unused: list[str]
    """The person's words that a reading was there for and nothing asked for."""


def look(draft: Draft, found: Found, said: str, market: str) -> Open:
    """The points that only the person can close, in the order of a strategy."""
    whole, given = found.whole, {}
    draft = _named(draft, found, given)
    index = say.named(draft.market.name if draft.market else _index_of(draft, market))
    made: list[Point] = []
    if is_short_sale(said):
        made.append(_with_its_stops(_part("opposite-bet", _short(whole), market), draft))
    made += _which(draft, whole, market)
    trees = {n: _tree(held) for n in RULES if (held := getattr(draft, n))}
    for name in dict.fromkeys(n for tree in trees.values() for n in readings.used(tree)):
        made.append(_reading(readings.by_name(name), draft, trees, given, index, market))
    made += _unclear(draft, whole)
    if hit := readings.get("weekly-chart").said.search(whole):
        made.append(_part("weekly-chart", hit[0], market))
    unused, long = [], readings.get("hold-long").said.search(whole)
    if any(getattr(draft, n) for n in SALES):
        unused += [long[0]] if long else []
    elif long:
        made.append(_part("hold-long", long[0], market))
    else:
        made.append(_sale(trees, given, index, market))
    equal = readings.get("equal-money").said.search(whole)
    if equal and not any(getattr(draft, n) for n in SIZES):
        made.append(_part("equal-money", equal[0], market))
    return Open(draft, made, unused)


_SIDES = {
    "stop_percent": "the stop", "stop_atr": "the stop", "trail_percent": "the stop",
    "trail_atr": "the stop", "target_percent": "the target",
}  # fmt: skip


def _with_its_stops(point: Point, draft: Draft) -> Point:
    """The stop of a short sale stands above the price. For a purchase it stands below."""
    held = list(dict.fromkeys(what for name, what in _SIDES.items() if getattr(draft, name)))
    if not held:
        return point
    sides = {"the stop": "below", "the target": "above"}
    more = " and ".join(f"{what} {sides[what]} the price paid" for what in held)
    return replace(point, choices=tuple(
        replace(c, says=f"{c.says}. For the purchase, {more} counts, the other way round than for "
                "your short sale") for c in point.choices))  # fmt: skip


def _index_of(draft: Draft, market: str) -> str:
    named_ = draft.index.name if draft.index and draft.index.name not in GENERAL.values() else ""
    return named_ or MARKET_INDEX[market]


def _tree(held: Rule | str) -> Node:
    return formula.parse(held if isinstance(held, str) else held.rule, readings.names())


def _short(whole: str) -> str:
    return next((said for why, said in cannot_be(whole) if why == "short_or_options"), "")


def _named(draft: Draft, found: Found, given: dict) -> Draft:
    """A fall without a time and a day of the week are readings as well. The form holds them as a
    formula, because the person's figure stands in them."""
    changed = {}
    for place in ("buy", "sell_when"):
        if (held := getattr(draft, place)) is None:
            continue
        tree = _tree(held)
        falls = evidence.without_a_time(found.whole, tree) if place == "buy" else []
        open_: dict[str, list[tuple[Node, dict]]] = {}
        for node, value in falls:
            figure = {"n": formula.figure(abs(float(value)))}
            open_.setdefault("fall" if value < 0 else "rise", []).append((node, figure))
        if not _AFTER_CLOSE.search(plain(" ".join(held.words))):
            days = [n for n in readings.walk(tree) if isinstance(n, Compare) and n.sign == "=="
                    and n.left == Call("weekday", ()) and isinstance(n.right, Number)]  # fmt: skip
            for node in days:
                day = int(node.right.value)
                figure = {"n": day, "before": day - 1 or 5, "day": DAYS[day]}
                name = "day_to_buy" if place == "buy" else "day_to_sell"
                open_.setdefault(name, []).append((node, figure))
        for name, held_ in open_.items():
            if len({str(figure) for _, figure in held_}) > 1:
                # One name cannot stand for two figures. The sentences say what is done.
                found.tell(_SEVERAL_DAYS if "day_" in name else _SEVERAL_CHANGES)
                continue
            given[name] = held_[0][1]
            tree = readings.swap(tree, held_[0][0], Name(name))
        changed[place] = held.model_copy(update={"rule": formula.written(tree)})
    return draft.model_copy(update=changed)


def _which(draft: Draft, whole: str, market: str) -> list[Point]:
    if draft.shares:
        return []
    if draft.index is None:
        for id in GENERAL:
            if hit := readings.get(id).said.search(whole):
                return [_part(id, hit[0], market)]
        return [_part("shares", "", market)]
    for id, name in GENERAL.items():
        if draft.index.name == name:
            return [_part(id, plain(draft.index.words), market)]
    return []


def _part(id: str, said: str, market: str) -> Point:
    """A point whose readings are no formula."""
    reading = readings.get(id)
    choices = tuple(
        Choice(o.id, o.name, o.says or _says_part(id, o), o.source, o.needs, o.gives)
        for o in reading.of(market)
    )
    return Point(id, said, reading.what, reading.question, choices)


def _says_part(id: str, option: Option) -> str:
    if id == "equal-money":
        return ("Each purchase takes the same part of the account: 100% divided by the most shares "
                "at a time" if not option.needs else "Each purchase takes this sum, in whole "
                "shares")  # fmt: skip
    if option.needs == "symbols":
        return "Looks at these shares only, on every day"
    if option.gives is None:
        return ""  # The opposite of the rule to buy: made from that rule.
    if isinstance(option.gives, str):
        return f"Looks at the members of {option.gives}, as they were on each day"
    [(place, value)] = option.gives.items()
    if place == "sell_when":
        return f"Sells at the next opening when {say.rule(value, {}, {})}"
    return {
        "after_days": f"Sells {value} trading days after the purchase",
        "stop_percent": "Sells when the price falls this far below the price paid",
        "trail_percent": "Sells when the price falls this far below the highest close since the "
        "purchase. It goes up with the price and never down",
    }[place].replace("{typed}", "so many")


def _reading(
    reading: Reading, draft: Draft, trees: dict[str, Node], given: dict, index: str, market: str
) -> Point:
    more = given.get(reading.name, {})
    places = [n for n, tree in trees.items() if reading.name in readings.used(tree)]
    on_index = set(places) & set(MARKET_RULES)
    choices = []
    for option in reading.of(market):
        text = readings.written(option, **more)
        if on_index and formula.reads(text, {}) - formula.OF_AN_INDEX:
            continue  # Of an index only the closes are known.
        says = say.rule(text, {}, {}, index)
        says = f"The highest value of {says} counts most" if reading.kind == "figure" else says
        choices.append(Choice(option.id, _with(option.name, more), says[0].upper() + says[1:],
                              _with(option.source, more), gives=text))  # fmt: skip
    quotes = [plain(q) for n in places for q in getattr(draft, n).words]
    hits = [hit[0] for q in quotes if reading.said and (hit := reading.said.search(q))]
    left = {n: readings.without(trees[n], reading.name) for n in places}
    others = [n for n in SALES if n not in places and getattr(draft, n)]
    may_leave = left.get("buy", True) is not None and (
        not set(places) & {"sell_when", "sell_market"} or bool(others)
        or any(left.get(n) is not None for n in ("sell_when", "sell_market"))
    )  # fmt: skip
    return Point(reading.id, (hits or quotes or [""])[0], _with(reading.what, more),
                 _with(reading.question, more), tuple(choices), may_leave)  # fmt: skip


def _with(text: str, more: Mapping[str, object]) -> str:
    for key, value in more.items():
        text = text.replace(f"{{{key}}}", str(value))
    return text


_HARMLESS = re.compile(
    r"(?:i (?:want|would like|wish) to|please|mujhe|main?|chahiye|"
    r"(?:a |an |my |the |simple |basic )*"
    r"(?:sip|swing|positional|trading|investment|investing|momentum|dip buying|delivery|cash)?[- ]?"
    r"(?:type )?(?:of )?(?:strategy|strat|trades?|trading|plan|idea|system|setup|style|type)?)"
)
"""What people call their strategy. It changes nothing."""


def is_harmless(said: str) -> bool:
    return bool(_HARMLESS.fullmatch(plain(said).strip(" .,;:\"'")))


def _unclear(draft: Draft, whole: str) -> list[Point]:
    made = []
    for held in draft.cannot:
        said = plain(held.words)
        if held.why not in words.OPEN or is_harmless(said) or said not in whole:
            continue
        why = words.WHY[held.why]
        made.append(Point(
            "unclear" if not made else f"unclear-{len(made) + 1}", said, "no exact rule",
            f"{why[0].upper()}{why[1:]}. Go on without it, or change your words and start again?",
            (Choice(LEAVE, "Leave it out", "The rules hold nothing of these words",
                    "Nothing is put in its place"),),
        ))  # fmt: skip
    return made


# The sale that nobody named

_TURNED = "Sells at the next opening when "


def _sale(trees: dict[str, Node], given: dict, index: str, market: str) -> Point:
    point = _part("sell", "", market)
    rest = tuple(c for c in point.choices if c.id != "opposite")
    if "buy" not in trees or not (choice := _turned(trees["buy"], given, index, market)):
        return replace(point, choices=rest)
    return replace(point, choices=(choice, *rest))


def _turned(tree: Node, given: dict, index: str, market: str) -> Choice | None:
    """The rule to buy, turned round. While one reading in it is open there is a sentence for
    each; with several the finished rules say it."""
    option = next(o for o in readings.get("sell").options if o.id == "opposite")
    open_ = [readings.by_name(n) for n in readings.used(tree)]

    def says(chosen: dict[str, str]) -> str:
        text = turned(tree, chosen)
        return f"{_TURNED}{say.rule(text, {}, {}, index)}" if text else ""

    def written(reading: Reading, option: Option) -> str:
        return readings.written(option, **given.get(reading.name, {}))

    by: dict[str, str] = {}
    if len(open_) == 1:
        [reading] = open_
        by = {f"{reading.id}:{o.id}": text for o in reading.of(market)
              if (text := says({reading.name: written(reading, o)}))}  # fmt: skip
        known = bool(by)
    else:
        known = bool(first := says({r.name: written(r, r.of(market)[0]) for r in open_}))
    if not known:
        return None
    if open_:
        what = " and ".join(f"“{_with(r.what, given.get(r.name, {}))}”" for r in open_)
        first = f"The rule to buy turned round. What it is exactly depends on {what}"
    return Choice(option.id, option.name, first, option.source, says_by=by)


def turned(tree: Node, chosen: Mapping[str, str]) -> str:
    found = readings.opposite(readings.filled(tree, chosen))
    return formula.written(found) if found else ""


# What the person chose

_LINE = re.compile(r"\s*(?P<point>[a-z]+(?:-[a-z0-9]+)*)\s*[:=]\s*"
                   r"(?P<choice>[a-z0-9]+(?:-[a-z0-9]+)*)"
                   r"(?:\s+(?P<typed>.+?))?\s*")  # fmt: skip


def taken(lines: Iterable[str]) -> dict[str, tuple[str, str]]:
    """Each point with the choice and what was typed for it."""
    made: dict[str, tuple[str, str]] = {}
    for line in lines:
        if not (hit := _LINE.fullmatch(line)):
            raise CannotDo(f"“{line[:80]}” is no choice. Write one a line, such as "
                           "“golden-cross: 50-over-200” or “sell: stop 8”",
                           "bad_choice")  # fmt: skip
        if hit["point"] in made:
            raise CannotDo(f"{hit['point']} is chosen twice", "bad_choice")
        made[hit["point"]] = hit["choice"], hit["typed"] or ""
    return made


def put_in(found: Open, chosen: Mapping[str, tuple[str, str]], market: str) -> tuple[
    Chosen, list[Point]
]:  # fmt: skip
    """The form with every choice in it, and the points that are still open."""
    known = {p.id: p for p in found.points}
    if strange := [id for id in chosen if id not in known]:
        listed = ", ".join(known) or "none"
        raise CannotDo(f"“{strange[0]}” is not open in these words. Open points: {listed}",
                       "bad_choice")  # fmt: skip
    made, rest = Chosen(found.draft), []
    for point in found.points:
        if point.id not in chosen:
            rest.append(point)
            continue
        id, typed = chosen[point.id]
        if id == LEAVE and (point.may_leave or point.id.startswith("unclear")):
            _leave(made, point)
            continue
        choice = next((c for c in point.choices if c.id == id), None)
        if choice is None:
            listed = ", ".join([*(c.id for c in point.choices), *[LEAVE] * point.may_leave])
            raise CannotDo(f"{point.id} has no reading “{id}”. There are: {listed}", "bad_choice")
        if (point.id, id) == ("sell", "opposite") and any(
            n not in made.signals for n in readings.used(_tree(made.draft.buy))
        ):
            rest.append(point)  # What it is the opposite of is not chosen yet.
            continue
        _put(made, point, choice, typed, market)
    return made, rest


def _leave(made: Chosen, point: Point) -> None:
    made.left_out.append(point.words)
    made.told.append([_title(point), point.words, f"{YOU}: leave it out"])
    if (reading := readings.all_of_them().get(point.id)) is None:
        return
    changed: dict[str, Rule | None] = {}
    for place in RULES:
        if held := getattr(made.draft, place):
            tree = readings.without(_tree(held), reading.name)
            text = formula.written(tree) if tree else ""
            changed[place] = held.model_copy(update={"rule": text}) if text else None
    if not changed.get("only_when", True) and not changed.get("sell_market", True):
        changed["market"] = None
    made.draft = made.draft.model_copy(update=changed)


def for_now(found: Open, market: str) -> Chosen:
    """Any reading for every point, so that the rest of the rules can be made and looked at. What
    stands on a reading is never shown from this."""
    usual = {"percent": "10", "days": "20", "money": "10000", "symbols": "INFY"}
    any_: dict[str, tuple[str, str]] = {}
    for point in found.points:
        choice = point.choices[-1]
        if found.draft.at_least_days and point.choices[0].id == "opposite":
            choice = point.choices[0]  # Only a rule can be held back.
        any_[point.id] = choice.id, usual.get(choice.needs, "")
    return put_in(found, any_, market)[0]


def _put(made: Chosen, point: Point, choice: Choice, typed: str, market: str) -> None:
    value, shown = _typed(point, choice, typed, market)
    says = choice.says
    if point.id == "sell" and choice.id == "opposite":
        text = turned(_tree(made.draft.buy), made.signals)
        if not text:
            raise CannotDo("the rule to buy has no opposite with these readings. Choose another "
                           "way to sell", "bad_choice")  # fmt: skip
        _set(made, "sell_when", Rule(rule=text, words=[]))
        says = f"Sells at the next opening when {say.rule(text, {}, {})}"
    elif (reading := readings.get(point.id)).kind in ("rule", "figure"):
        made.signals[reading.name] = choice.gives
    elif choice.needs == "symbols":
        _set(made, "index", None)
        _set(made, "shares", [Share(symbol=s, words="") for s in value])
    elif point.id == "equal-money":
        made.is_equal = not choice.needs
        if choice.needs:
            _set(made, "amount", Figure(value=value, words=""))
    elif isinstance(choice.gives, dict):
        [(place, given)] = choice.gives.items()
        if place == "sell_when":
            _set(made, place, Rule(rule=given, words=[]))
        else:
            _set(made, place, Figure(value=value if choice.needs else given, words=""))
    elif isinstance(choice.gives, str):
        made.index = choice.gives
    made.told.append([_title(point), point.words or "nothing",
                      f"{YOU}: {choice.name}{shown}. {says}"])  # fmt: skip


def _set(made: Chosen, place: str, value: object) -> None:
    made.draft = made.draft.model_copy(update={place: value})


def _title(point: Point) -> str:
    return point.what[0].upper() + point.what[1:]


_UNITS = re.compile(r"[\d.,\s%₹$]|rs|inr|days?|weeks?|months?|years?|trading|percent|lakhs?|lacs?|"
                    r"k\b|crores?")  # fmt: skip


def _typed(point: Point, choice: Choice, typed: str, market: str) -> tuple[Any, str]:
    """What the person typed for a reading, as a value, and how it is shown."""
    if not choice.needs:
        if typed:
            raise CannotDo(f"“{choice.name}” takes no figure, and “{typed[:40]}” was given with it",
                           "bad_choice")  # fmt: skip
        return None, ""
    if choice.needs == "symbols":
        names = [s for s in re.split(r"[,;\s]+", typed.upper()) if s]
        if not names:
            raise CannotDo(f"{point.id}: type the symbols of the shares", "bad_choice")
        return names, f", {', '.join(names)}"
    if typed.strip().startswith("-"):
        raise CannotDo(f"{point.id}: “{typed[:40]}” is below zero", "bad_choice")
    # "1,00,000" is one figure here. "20,50" are two.
    typed = re.sub(r"\d[\d,]*\d", lambda hit: hit[0].replace(",", "") if GROUPED.fullmatch(hit[0])
                   else hit[0], typed)  # fmt: skip
    held = figures(plain(typed))
    values = {float(s.value) for s in held if s.kind in (choice.needs, "plain")}
    if len(values) != 1 or _UNITS.sub("", plain(typed)):
        raise CannotDo(f"{point.id}: “{typed[:40]}” is not one figure. {ASKED[choice.needs]}?",
                       "bad_choice")  # fmt: skip
    value = values.pop()
    if (
        value <= 0
        or (choice.needs == "percent" and value > MOST_PERCENT)
        or (choice.needs == "days" and (value != int(value) or value > formula.MOST_LOOK_BACK))
    ):
        raise CannotDo(f"{point.id}: {value:g} cannot be used here. {ASKED[choice.needs]}?",
                       "bad_choice")  # fmt: skip
    if choice.needs == "money":
        return value, f", {'$' if market == 'US' else '₹'}{say.number(value)}"
    unit = "%" if choice.needs == "percent" else " trading days"
    return value, f", {say.number(value)}{unit}"
