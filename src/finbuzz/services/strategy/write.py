"""From words to exact rules, and the check of rules that somebody typed or changed.

A model fills in a form. Code compares it with the person's words, adds what a strategy needs and
nobody named, and says so. What a person reads and confirms are the sentences of quant.say.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, replace
from typing import Annotated, Literal

from pydantic import Field, ValidationError

from finbuzz.models.contracts import Paused
from finbuzz.quant import formula, say, spec
from finbuzz.quant.spec import BadStrategy, Costs, Strategy
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.strategy import choose, evidence, fields, readings, shown, words
from finbuzz.services.strategy.choose import Chosen, Point
from finbuzz.services.strategy.found import PLACES as FIELDS
from finbuzz.services.strategy.found import RULES
from finbuzz.services.strategy.said import impossible, is_short_sale, plain
from finbuzz.services.strategy.words import Draft, Figure
from finbuzz.services.words import many, signs

STOP = 10
"""Percent below the purchase, when a risk was named and no stop."""
PLACES = 10
"""Shares at a time, when nobody named a number and nothing else gives one."""
MOST_OUTPUT = 3000
Taken = dict[str, tuple[str, str]]
SAMPLE = (
    "Buy Nifty 50 shares that close above their 200-day average with RSI under 30, sell after 20 "
    "days or 8% down, at most 10 shares, 1% risk each"
)


class WordsInput(Given):
    words: str = Field(
        min_length=10, max_length=words.MOST_WORDS,
        description="Your strategy in your own words: which shares, when to buy, when to sell, how "
        "much in each",
        json_schema_extra={"widget": "long"},
    )  # fmt: skip
    market: Literal["IN", "US"] = Field("IN", description="IN for India, US for the United States")
    chosen: list[Annotated[str, Field(max_length=300)]] = Field(
        [], max_length=20,
        description="Empty the first time. When the answer leaves points open: your choice for "
        "each, one a line, such as “golden-cross: 50-over-200” or “sell: stop 8”. A line "
        "“form: ...” says which answer the choices belong to",
        json_schema_extra={"widget": "lines"},
    )  # fmt: skip


@dataclass(frozen=True)
class Made:
    strategy: Strategy
    """While points are open, with any reading in their place: only for `parts_so_far`."""
    assumed: list[str]
    """What the person did not say and code filled in."""
    read: list[str]
    """How words of theirs were counted, such as a month as 21 trading days."""
    doubts: list[str]
    """Where a rule may not say what the words say. Told, because code cannot be sure."""
    unused: list[str]
    beside: list[list[str]]
    """Each piece of the words and what was made of it."""
    points: list[Point]
    """What is still open. Without any the rules are finished."""
    draft: Draft
    left: list[str]
    """What the person chose to leave out."""
    form: str = ""
    """Which form of the model these rules stand on."""


@capability(
    id="strategy.from_words", title="Strategy from words",
    does="Turns your description of a strategy into exact rules, says them back in plain sentences "
         "and lists everything that you did not say. Where a word can mean several things, you "
         "choose. It adds no idea of its own and saves nothing",
    items=("X-AT-043", "X-AT-012"), example={"words": SAMPLE, "market": "IN"}, **shown.ABOUT,
)  # fmt: skip
def from_words(ctx: Context, given: WordsInput) -> Answer:
    ctx.own("your own words")
    chosen, is_short = choose.taken(given.chosen), is_short_sale(given.words)
    shown_form = chosen.pop(choose.FORM, ("", ""))[0]
    if not is_short and (found := impossible(given.words)):
        raise _cannot(found)
    made = _again(ctx, given, chosen, shown_form) or _asked_twice(ctx, given, chosen)
    return (
        _open(ctx, made, given, is_short) if made.points else _finished(ctx, made, given, is_short)
    )


HOW = "Your words, read by a model and checked by code"
SHORT = "A short sale cannot be tested here: only buying shares and selling them again can. "
OPPOSITE = "This is the opposite bet of your short sale: it gains when the share rises. "


def _finished(ctx: Context, made: Made, given: WordsInput, is_short: bool) -> Answer:
    whose = _whose(ctx, given)
    strategy, assumed = made.strategy, [*whose, *made.assumed]
    made = replace(made, beside=_by_whom(made.beside, whose))
    text = shown.as_text(strategy)
    tables = [
        *_lines("Look at this again", "Where the rules may not say what you wrote", made.doubts),
        shown.rules(strategy),
        _words_table(made),
        *_lines("How your words were counted", "What was read", made.read),
        Table(title="Assumed, because your words do not say it", columns=["What was filled in"],
              rows=[[line] for line in assumed]),
        *_lines("Your words that became no rule", "Your words", made.unused),
        shown.file(strategy),
        shown.after("strategy.check", "strategy.save", "backtest.run"),
    ]  # fmt: skip
    again = " Some of them may say something else than you wrote, see below." if made.doubts else ""
    lost = " Some of your words became no rule, see below." if made.unused else ""
    return Answer(
        headline=f"{OPPOSITE if is_short else ''}These are your words as exact rules.{again} "
        f"{many(len(assumed), 'thing')} that you did not say "
        f"{'was' if len(assumed) == 1 else 'were'} filled in.{lost} Nothing is saved yet.",
        facts=[
            Fact(label="Filled in without your words", value=len(assumed)),
            Fact(label="To look at again", value=len(made.doubts)),
            Fact(label="Trading days needed before the first signal",
                 value=spec.look_back(strategy)),
        ],
        tables=tables,
        notes=[*_no_past(strategy),
               "Read your words beside what they became, line by line. A model translated them and "
               "it can be wrong. Code has compared the figures and looked for rules that point the "
               "other way, and it cannot find every mistake.",
               "This says nothing about whether the strategy is good."],
        data={"status": "rules", "made_how": HOW, "strategy": text, "says": say.plainly(strategy),
              "assumed": assumed, "read": made.read, "doubts": made.doubts, "unused": made.unused,
              "chosen": given.chosen, "left_out": made.left, "points": [],
              "digest": spec.digest(strategy), "look_back": spec.look_back(strategy)},
        status="partial" if made.unused or made.doubts else "ok",
        reason_code="not_all_understood" if made.unused or made.doubts else "",
        market=strategy.market,
    )  # fmt: skip


def _open(ctx: Context, made: Made, given: WordsInput, is_short: bool) -> Answer:
    """Not finished and no refusal: what stands, and what each open point can mean."""
    whose = _whose(ctx, given)
    made = replace(made, beside=_by_whom(made.beside, whose))
    points, so_far = made.points, _so_far(made)
    is_no = is_short and any(p.id == "opposite-bet" for p in points)
    are = "is" if len(points) == 1 else "are"
    headline = f"{many(len(points), 'point')} {are} open before these are exact rules. "
    return Answer(
        headline=f"{SHORT if is_no else ''}{headline}Choose what you mean; nothing was chosen for "
        "you.",
        tables=[
            *(_choices(point, "an agent wrote" if whose else "you wrote") for point in points),
            Table(title="The strategy so far", columns=["What the strategy does"],
                  rows=[[line] for line in so_far]),
            _words_table(made),
            *_lines("Look at this again", "Where the rules may not say what you wrote",
                    made.doubts),
            *_lines("How your words were counted", "What was read", made.read),
            *_lines("Your words that became no rule", "Your words", made.unused),
        ],
        notes=[*whose,
               "These are definitions and no advice: their order says nothing. Your choice is put "
               "in by code. The finished rules come next, with all that is filled in."],
        data={"status": "no" if is_no else "choose", "made_how": HOW,
              "reason": words.WHY["short_or_options"] if is_no else "",
              "form": made.form, "points": [_plain(p) for p in points], "says": so_far,
              "chosen": given.chosen,
              "strategy": None, "read": made.read, "doubts": made.doubts, "unused": made.unused},
        status="partial", reason_code="open_points", market=given.market,
    )  # fmt: skip


def _choices(point: Point, who: str) -> Table:
    about = f" ({who} “{point.words}”)" if point.words else ""
    rows = [[c.name, c.says, c.source, f"{point.id}: {c.id}{_FIGURE[c.needs]}"]
            for c in point.choices]  # fmt: skip
    if point.may_leave:
        rows.append(["Leave it out", "The rules hold nothing of these words",
                     "Nothing is put in its place", f"{point.id}: {choose.LEAVE}"])  # fmt: skip
    return Table(
        title=f"{point.what[0].upper()}{point.what[1:]}{about}: {point.question}",
        columns=["Reading", "What it does exactly", "Where it comes from", "To choose it, write"],
        rows=[[signs(cell) for cell in row] for row in rows],
    )


_FIGURE = {"": "", "percent": " 8", "days": " 20", "money": " 25000", "symbols": " INFY, TCS"}
"""Shows how a figure is typed. The person puts their own there."""


def _plain(point: Point) -> dict:
    """For a page or another program. The formula stays out: it is put in by code."""
    return {
        "id": point.id, "words": point.words, "what": point.what, "question": point.question,
        "may_leave": point.may_leave,
        "choices": [{"id": c.id, "name": c.name, "says": c.says, "source": c.source,
                     "needs": c.needs, "says_by": c.says_by} for c in point.choices],
    }  # fmt: skip


def _so_far(made: Made) -> list[str]:
    """The sentences that stand, whatever is chosen. Open readings are named by their words."""
    draft, readings_ = made.draft, readings.all_of_them()
    gone = {"rank_by", "costs", ""}
    gone |= {"limits"} if draft.positions is None else set()
    gone |= {"rebalance"} if draft.choose is None else set()
    if not any(getattr(draft, n) for n in choose.SIZES):
        gone.add("size")
    named_ = {}
    for point in made.points:
        reading = readings_.get(point.id)
        if point.id in ("sell", "hold-long"):
            gone.add("exit")
        elif reading and reading.kind == "index":
            gone.add("universe")
        elif reading and reading.kind in ("rule", "figure"):
            gone.add(f"signals.{reading.name}")
            named_[say.called(reading.name)] = f"“{point.what}”"
    lines = [text for part, text in say.parts(made.strategy) if part not in gone]
    for name, what in named_.items():
        lines = [line.replace(name, what) for line in lines]
    return lines


def _words_table(made: Made) -> Table:
    return Table(title="Your words and what was made of them",
                 columns=["What", "Your words", "What it became"], rows=made.beside)  # fmt: skip


NO_PAST = {"NIFTY200": "Nifty 200", "NIFTYMIDCAP100": "Nifty Midcap 100"}
"""Lists that the open history of index members did not have on 2026-12-26."""


def _no_past(strategy: Strategy) -> list[str]:
    if (name := NO_PAST.get(strategy.universe.index or "")) is None:
        return []
    return [f"A test of these rules will be refused for now: the source here does not know which "
            f"shares were in the {name} on past days. The Nifty 100, the Nifty 500 and the Nifty "
            "Midcap 150 are known."]  # fmt: skip


def _lines(title: str, column: str, held: list[str]) -> list[Table]:
    return [Table(title=title, columns=[column], rows=[[line] for line in held])] if held else []


def _whose(ctx: Context, given: WordsInput) -> list[str]:
    """An agent may have written the description or made the choices. Then it is not the person's
    wish."""
    row = ctx.run.row
    if row["kind"] != "gym":
        return []
    task, made = plain(row["title"]), []
    if plain(given.words) not in task:
        made.append(f"All of it: an agent wrote this description and not you: “{given.words}”")
    if chosen := [c for c in given.chosen if plain(c) not in task]:
        made.append(f"An agent chose these readings and not you: {'; '.join(chosen)}")
    return made


def _by_whom(rows: list[list[str]], whose: list[str]) -> list[list[str]]:
    """The rows of the choices, with who made them."""
    if not any(line.startswith("An agent chose") for line in whose):
        return rows
    return [[c.replace(f"{choose.YOU}:", "an agent chose:", 1) if n == 2 else c
             for n, c in enumerate(row)] for row in rows]  # fmt: skip


def _cannot(found: list[tuple[str, str]]) -> CannotDo:
    listed = "; ".join(f"“{said}”: {why}" for said, why in found)
    return CannotDo(f"could not make exact rules, unclear: {listed}", "unclear")


# Asking


KEPT = "strategy.form"


def _again(ctx: Context, given: WordsInput, chosen: Taken, form: str) -> Made | None:
    """The person has seen the open points and chosen. The form they saw is taken again, so that no
    model can answer in another way now. `form` says which one, because the same words may have
    been filled in twice. None when there is no form of these words."""
    if not chosen:
        return None
    found = ctx.step("read the form again", lambda: {"form": _kept(ctx, given, form)})["form"]
    if form and not found:
        raise CannotDo("the answer that these choices belong to is not kept any more. Empty "
                       "“chosen” and start again", "bad_choice")  # fmt: skip
    try:
        draft = Draft.model_validate((found or {})["draft"])
        made, faults = _made(draft, given, chosen, last=True)
    except (KeyError, ValidationError):
        return None
    if made is None:
        raise CannotDo(f"these choices do not fit together: {'; '.join(faults)}", "bad_choice")
    return replace(made, form=_mark_of(draft))


def _mark_of(draft: Draft) -> str:
    """Tells two forms of the same words apart, in a line that a person can copy."""
    text = json.dumps(draft.model_dump(mode="json"), sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def _kept(ctx: Context, given: WordsInput, form: str) -> dict | None:
    with ctx.space() as conn:
        row = conn.execute(
            "SELECT response->'value' AS form FROM run_steps WHERE name = %(name)s "
            "AND request->>'words' = %(words)s AND (%(form)s = '' OR request->>'form' = %(form)s) "
            "ORDER BY at DESC, id DESC LIMIT 1",
            {"name": KEPT, "words": _mark(given), "form": form},
        ).fetchone()
    return row and row["form"]


def _mark(given: WordsInput) -> str:
    return hashlib.sha256(f"{given.market} {plain(given.words)}".encode()).hexdigest()


def _asked_twice(ctx: Context, given: WordsInput, chosen: Taken) -> Made:
    """A form that does not fit goes back once with what is wrong."""
    text, last = words.asked(given.words, given.market), False
    while True:
        sent, draft, faults = _filled(ctx, text)
        if draft:
            made, faults = _made(draft, given, chosen, last=last)
            if made:
                form, mark = {"draft": draft.model_dump(mode="json")}, _mark_of(draft)
                ctx.step(KEPT, lambda form=form: form,
                         asked={"words": _mark(given), "form": mark})  # fmt: skip
                return replace(made, form=mark)
        if last:
            raise CannotDo(
                f"could not make exact rules, unclear: {'; '.join(faults)}. Say it in other words "
                "and with figures, or write the rules yourself and check them", "unclear",
            )  # fmt: skip
        text, last = words.once_more(given.words, given.market, sent, faults), True


def _filled(ctx: Context, text: str) -> tuple[str, Draft | None, list[str]]:
    try:
        said = ctx.model("structured", words.PROMPT, text, answer=Draft, effort="medium",
                         max_output_tokens=MOST_OUTPUT)["data"]  # fmt: skip
    except Paused as stop:
        if stop.reason_code != "provider:bad_output":
            raise
        raise CannotDo("could not make exact rules: no model gave an answer that can be used. "
                       "Say it in shorter sentences, or write the rules yourself and check them",
                       "unclear") from None  # fmt: skip
    sent = json.dumps(said, ensure_ascii=False)
    try:
        return sent, Draft.model_validate(said or {}), []
    except ValidationError as error:
        wrong = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}"
                 for e in error.errors(include_url=False, include_input=False)]  # fmt: skip
        return sent, None, wrong


def _made(
    draft: Draft, given: WordsInput, taken: Taken | None = None, *, last: bool
) -> tuple[Made | None, list[str]]:
    """The strategy, or what is wrong with the form. A doubt goes back like a fault the first time;
    the second time it is told and stands beside the rules."""
    draft = choose.lifted(draft, given.words, given.market)
    found = evidence.look(draft, given.words, given.market)
    hard = [f.text for f in found.faults if f.hard]
    doubts = [f.text for f in found.faults if not f.hard]
    lost = [f"nothing in the form stands on the number in “{clause}”" for clause in found.lost]
    strange = [f"nothing in the form stands for “{text}”: make a rule of it, or put it in "
               "cannot or left_over" for text in found.strange]  # fmt: skip
    if (rest := _left_undone(draft)) and not last:
        return None, [*hard, *doubts, rest]
    _refuse(draft, found.whole, is_short=is_short_sale(given.words))
    hard += _missing(draft)
    if hard or (
        (doubts or lost or strange or (lost := _overlooked(draft, found.whole))) and not last
    ):
        return None, [*hard, *doubts, *lost, *strange]
    open_ = choose.look(draft, found, given.words, given.market)
    chosen, points = choose.put_in(open_, taken or {}, given.market)
    held = chosen if not points else choose.for_now(open_, given.market)
    try:
        strategy, assumed = fill(held, given.words, given.market)
    except BadStrategy as bad:
        return None, [f"{place}: {what}" if place else what for place, what in bad.faults]
    beside = _beside(open_.draft, points, strategy) + chosen.told
    return Made(
        strategy, [*found.filled, *assumed], found.counted, doubts,
        evidence.without_doubles([*evidence.unused(given.words, draft, found), *found.strange,
                                  *open_.unused]),
        beside, points, open_.draft, chosen.left_out,
    ), []  # fmt: skip


def _left_undone(draft: Draft) -> str:
    """One word that cannot be said is no reason to leave the others out."""
    unclear = [c.words for c in draft.cannot if c.why in words.OPEN]
    if draft.buy or not unclear or len(unclear) < len(draft.cannot):
        return ""
    return (
        f"no rule to buy is in the form. Only what cannot be said belongs in cannot, and "
        f"“{unclear[0][:80]}” may hold too much or stand beside a rule that can be said: make a "
        "rule of everything else that the person wants to buy by. A weekly or monthly candle is "
        "written as the same rule on daily prices, and the person is asked about it"
    )


def _refuse(draft: Draft, whole: str, *, is_short: bool) -> None:
    """A wish that daily prices cannot answer ends it. What is only unclear does when nothing to
    buy is left without it."""
    said = [c for c in draft.cannot if len(quote := plain(c.words)) > 1 and quote in whole
            and not (is_short and c.why == "short_or_options")]  # fmt: skip
    if no := [c for c in said if c.why not in words.OPEN or not draft.buy]:
        raise _cannot([(c.words, words.WHY[c.why]) for c in no])
    if is_short and draft.buy is None:
        raise _cannot(impossible(whole))
    if draft.buy is None and draft.shares and (hit := _EACH_MONTH.search(whole)):
        raise _cannot([(hit[0], words.WHY["buying_again"])])


_EACH_MONTH = re.compile(r"\bsip\b|\b(?:every|each|har|per) (?:month|week|mahin[ae]|haft[ae])\b|"
                         r"\b(?:monthly|weekly)\b")  # fmt: skip
_SALE = re.compile(r"\b(?:sell|sells|exit|becho|bech|stop|stop-?loss|sl|tsl|target|tgt|tp|book)\b")
_LIST = re.compile(r"\b(?:nifty|bank ?nifty|sensex|nasdaq|s&p|dow jones)\b")


def _overlooked(draft: Draft, whole: str) -> list[str]:
    """A part that seems to be named and that the form does not hold. The model looks once more
    before the person is asked for it."""
    made = []
    if not any(getattr(draft, n) for n in choose.SALES) and (hit := _SALE.search(whole)):
        made.append(f"no sale is in the form, and the words hold “{hit[0]}”")
    if not draft.index and not draft.shares and (hit := _LIST.search(whole)):
        made.append(f"no shares are in the form, and the words hold “{hit[0]}”")
    return made


def _beside(draft: Draft, points: list[Point], strategy: Strategy) -> list[list[str]]:
    """The person's words beside the meaning of what stands on them. A wrong turn that no check
    finds can be seen here."""
    index, rows = say.named(say.index_of(strategy)), []
    if draft.index and draft.index.name not in readings.GENERAL.values():
        rows.append(["The shares", draft.index.words, say.plainly(strategy)[0]])
    rows += [["A share", share.words, share.symbol.upper()] for share in draft.shares]
    for name, place in FIELDS.items():
        if held := getattr(draft, name):
            if name in RULES:
                became, said = say.rule(held.rule, {}, _names(held.rule), index), held.words
                for reading in map(readings.by_name, _names(held.rule)):
                    became = became.replace(say.called(reading.name), f"“{_what(reading, points)}”")
                said = " … ".join(said)
            else:
                became, said = f"{held.value:g}{fields.unit(name)}", held.words
            rows.append([place[0].upper() + place[1:], said, became])
    if draft.market:
        rows.append(["The index of that rule", draft.market.words, index])
    if draft.choose:
        rows.append(["When purchases are chosen", draft.choose.words,
                     f"after the close of {say.CHOSEN[draft.choose.every]}"])  # fmt: skip
    if draft.futures:
        rows.append(["Futures", draft.futures.words, "futures are bought and not shares"])
    return [[signs(cell) for cell in row] for row in rows]


def _what(reading: readings.Reading, points: list[Point]) -> str:
    """With the person's figure in it while it is open."""
    return next((p.what for p in points if p.id == reading.id), reading.name)


def _names(rule: str) -> dict[str, str]:
    return readings.first(formula.parse(rule, readings.names()))


def _missing(draft: Draft) -> list[str]:
    """What cannot be asked with a press. Filling it in would be a strategy of our own."""
    lacks = []
    if draft.index and draft.shares:
        lacks.append("which shares: an index and single shares are both named; choose one")
    if not draft.buy:
        lacks.append("when to buy: no rule on prices was found in the words")
    if sum(getattr(draft, name) is not None for name in choose.SIZES) > 1:
        lacks.append("how much in each: more than one way is named; choose one")
    return lacks


# Filling in


def fill(chosen: Chosen, said: str, market: str) -> tuple[Strategy, list[str]]:
    """The whole strategy, and a fixed sentence for each thing that is not from the words."""
    draft, assumed = chosen.draft, []
    exit_ = _exit(draft, assumed)
    symbols = [s.symbol for s in draft.shares]
    positions, size = _size(chosen, len({s.upper() for s in symbols}), assumed)
    most = _value(draft.most_in_one_percent)
    if most is None:
        most = 100
        assumed.append("No limit for one share was named, so none is set: one purchase may take up "
                       "to 100% of the account.")  # fmt: skip
    if draft.first is None and not 0 < len(symbols) <= positions:
        assumed.append("When more shares fit than there are places, they are taken by the "
                       "alphabet.")  # fmt: skip
    if draft.choose is None:
        assumed.append("Purchases are chosen after the close of every trading day.")
    if draft.futures is None:
        assumed.append("Shares are bought to keep (delivery), with money that is there.")
    index = chosen.index or (draft.index.name if draft.index else "")
    reads_market = draft.market and (draft.only_when or draft.sell_market)
    strategy = spec.build({
        "id": _id(said, market), "title": _title(said), "market": market,
        "segment": "future" if draft.futures else "delivery",
        "universe": {"symbols": symbols} if symbols else {"index": index},
        "signals": {name: text for name, text in chosen.signals.items() if _uses(draft, name)},
        "enter": draft.buy.rule, "rank_by": draft.first and draft.first.rule,
        "only_when": draft.only_when and draft.only_when.rule,
        "market_index": draft.market.name if reads_market else None, "exit": exit_,
        "size": size, "limits": {"positions": positions, "most_in_one_percent": most},
        "rebalance": draft.choose.every if draft.choose else "day",
        "costs": _costs(draft, said, assumed),
    })  # fmt: skip
    return strategy, assumed


def _uses(draft: Draft, name: str) -> bool:
    return any(name in readings.used(formula.parse(held.rule, readings.names()))
               for n in RULES if (held := getattr(draft, n)))  # fmt: skip


def _value(figure: Figure | None) -> float | None:
    return None if figure is None else figure.value


def _exit(draft: Draft, assumed: list[str]) -> dict:
    held = {
        "when": draft.sell_when and draft.sell_when.rule, "stop_atr": _value(draft.stop_atr),
        "stop_percent": _value(draft.stop_percent), "target_percent": _value(draft.target_percent),
        "after_days": _value(draft.after_days), "at_least_days": _value(draft.at_least_days),
        "when_market": draft.sell_market and draft.sell_market.rule,
        "trail_percent": _value(draft.trail_percent), "trail_atr": _value(draft.trail_atr),
    }  # fmt: skip
    stops = (draft.stop_percent, draft.stop_atr, draft.trail_percent, draft.trail_atr)
    if draft.risk_percent and not any(stops):
        held["stop_percent"] = STOP
        assumed.append(
            f"You named a risk but no stop, and the risk of a trade can only be counted with one. "
            f"A stop {STOP}% below the purchase price was put in. It sells shares, so choose your "
            "own."
        )
    return held


def _size(chosen: Chosen, shares: int, assumed: list[str]) -> tuple[float, dict]:
    draft = chosen.draft
    sizes = {name: _value(getattr(draft, name)) for name in choose.SIZES}
    size = {name: value for name, value in sizes.items() if value is not None}
    positions, weight = _value(draft.positions), size.get("weight_percent")
    if positions is None:
        full = max(1, math.floor(100 / max(weight, 0.2))) if weight and weight > 0 else None
        positions = min(n for n in (shares or None, full, None if full else PLACES) if n)
        why = "your words name no such number"
        if positions in (shares, full):
            why = "all that you named" if positions == shares else "more the money does not reach"
        assumed.append(f"At most {many(int(positions), 'share')} at a time: {why}.")
    if not size:
        weight = math.floor(10_000 / max(positions, 1)) / 100
        size = {"weight_percent": weight}
        if not chosen.is_equal:
            assumed.append(f"Equal parts: each purchase takes {weight:g}% of the account.")
    return positions, size


def _costs(draft: Draft, said: str, assumed: list[str]) -> dict:
    usual = Costs()
    slippage, volume = _value(draft.slippage_percent), _value(draft.most_of_volume_percent)
    fees = {"flat": _money(draft.fee_per_order), "percent": _money(draft.fee_percent)}
    if None not in fees.values() and fields.LOWER.search(plain(said)):
        fees = {"percent": fees["percent"], "most": fees["flat"]}  # "₹20 or 0.03%, the lower"
    if not any(fees.values()):
        assumed.append("No fee of your broker was named, so it counts as zero. Taxes and charges "
                       "are counted by the rule book.")  # fmt: skip
    if slippage is None:
        assumed.append(f"Slippage: orders are filled {usual.slippage_bps:g} basis points "
                       f"({usual.slippage_bps / 100:g}%) worse than the market shows.")  # fmt: skip
    if volume is None:
        assumed.append(f"At most {usual.most_of_volume_percent:g}% of a day's volume is traded.")
    return {
        "broker": {k: v for k, v in fees.items() if v is not None} or None,
        "slippage_bps": usual.slippage_bps if slippage is None else round(slippage * 100, 6),
        "most_of_volume_percent": usual.most_of_volume_percent if volume is None else volume,
    }  # fmt: skip


def _money(figure: Figure | None) -> str | None:
    return None if figure is None else str(figure.value)


def _title(said: str) -> str:
    """The beginning of the person's own words. It is a label that a model may see later."""
    text = " ".join("".join(c if c.isprintable() else " " for c in said).split())
    if len(text) > 70:
        text = f"{text[:70].rsplit(' ', 1)[0].rstrip(' ,.;:')} …"
    try:
        return shown.label(text, "the title")
    except CannotDo:
        return "Strategy from words"


def _id(said: str, market: str) -> str:
    """The same words give the same id, and other words another one: tries are counted under it."""
    start = "-".join(re.findall(r"[a-z]+", plain(said))[:5])[:40].strip("-") or "strategy"
    mark = hashlib.sha256(f"{market} {plain(said)}".encode()).hexdigest()[:8]
    return f"{start}-{mark}"


# Checking


class CheckInput(Given):
    strategy: str = Field(
        min_length=1, max_length=spec.MOST_TEXT,
        description="The whole text of a strategy file, as Strategy from words shows it",
        json_schema_extra={"widget": "long"},
    )  # fmt: skip


@capability(
    id="strategy.check", title="Check a strategy",
    does="Reads the rules of a strategy file back in plain sentences, or names every fault and its "
         "place. No model is asked, nothing is saved",
    items=("X-AT-012",), example={"strategy": shown.EXAMPLE},
    **shown.ABOUT,
)  # fmt: skip
def check(ctx: Context, given: CheckInput) -> Answer:
    ctx.own("the rules you entered")
    try:
        strategy = spec.read(given.strategy)
    except BadStrategy as bad:
        return _faulty(bad)
    days = spec.look_back(strategy)
    return Answer(
        headline="The rules can be read. This is what they do.",
        facts=[Fact(label="Trading days needed before the first signal", value=days,
                    how="a share with a shorter history gives no signal"),
               Fact(label="Faults", value=0)],
        tables=[shown.rules(strategy), shown.file(strategy),
                shown.after("strategy.save", "backtest.run")],
        notes=["This says that the rules are exact, not that they are good."],
        data={"strategy": shown.as_text(strategy), "says": say.plainly(strategy), "faults": [],
              "digest": spec.digest(strategy), "look_back": days},
        market=strategy.market,
    )  # fmt: skip


def _faulty(bad: BadStrategy) -> Answer:
    rows = [[place or "the whole text", what] for place, what in bad.faults]
    return Answer(
        headline=f"These rules cannot be used yet: {many(len(rows), 'fault')}.",
        facts=[Fact(label="Faults", value=len(rows))],
        tables=[Table(title="What is wrong", columns=["Place", "What"], rows=rows)],
        notes=["How the fields fit together is looked at when each of them can be read, so another "
               "fault can show up after these are repaired."],
        data={"strategy": None, "says": [], "faults": rows},
        status="partial", reason_code="bad_strategy",
    )  # fmt: skip
