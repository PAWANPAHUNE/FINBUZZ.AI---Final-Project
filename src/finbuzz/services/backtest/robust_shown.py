"""How the checks of a backtest are shown. Code writes every word, and a label holds no figure."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

import numpy as np

from finbuzz.finance import returns
from finbuzz.quant.robust import Ran, luck, ratio, unseen
from finbuzz.quant.robust.regimes import Regime
from finbuzz.quant.robust.stress import Later, Nudged
from finbuzz.quant.robust.unseen import Unseen
from finbuzz.quant.robust.verdict import MEANS, Parts, Verdict, of_look
from finbuzz.quant.robust.walk import Walked
from finbuzz.services.backtest import shown
from finbuzz.services.backtest.again import Chosen
from finbuzz.services.kit import Answer, Chart, Fact, Table
from finbuzz.services.words import show

COUNTED = (
    "Each other set of numbers that ran here counts as a try from now on, and so does the walk. "
    "The same set on the same days counts once. Doubled costs and later first days are not "
    "counted, because nobody can choose them as better rules."
)
CHANCE = (
    f"{luck.FORMULA}, after every try of yours. It is worked out twice, for the account itself and "
    "for its own part, and the worse one counts"
)
OWN = "what is left without the part that goes along with the average share"
OTHERS = (
    "Other strategies of yours had used some of these days before. If you wrote these rules with "
    "that in mind, this look proves less."
)
PROMISE = "This word is about past prices. It is no promise and no advice to trade."
REGIME = {
    "calm rise": "calm rise: index above its 200-day average, small moves",
    "wild rise": "wild rise: index above its 200-day average, large moves",
    "fall": "fall: index below its 200-day average",
}


@dataclass(frozen=True)
class Checked:
    base: Ran
    average: np.ndarray
    """From the second day on, as every ratio here: nothing is held on the first."""
    walked: Walked | None
    short: str
    """Why there was no walk."""
    nudged: list[Nudged]
    unmoved: int
    """Numbers in the rules that could not be moved."""
    doubled: Ran
    later: list[Later]
    regimes: dict[str, Regime]
    days: tuple[date, ...]
    panel: str
    picked: bool
    """The person named the shares, so nobody can say which ones failed and were left out."""
    missing: tuple[str, ...]
    """Shares that belonged to the test and are not in it."""
    changed: str

    @property
    def line(self) -> np.ndarray:
        return self.base.returns[1:]


def answer(
    test: Chosen, found: Checked, parts: Parts, verdict: Verdict, chance: luck.Luck,
    looks: list[Unseen], kept: dict[str, str],
) -> Answer:  # fmt: skip
    part = found.panel != "PASS"
    return Answer(
        headline=headline(test, verdict, chance.chance, chance.tries),
        facts=_facts(found, parts, verdict, chance),
        tables=[t for t in (checks(verdict), _folds(found), _nudges(found), _costs(found),
                            _starts(found), _markets(found), looked(looks),
                            _files(kept)) if t.rows],
        charts=[_chart(found)],
        notes=[PROMISE, *_notes(found, chance)],
        files=list(kept.values()),
        data={"try_id": test.try_id, "version_id": test.version_id, "name": test.name,
              "version": test.version, "mark": verdict.mark, "reasons": verdict.reasons,
              "parts": parts.plain(), "tries": chance.tries, "of_family": chance.of_family,
              "chance": chance.chance, "files": kept},
        status="partial" if part else "ok", reason_code="survivorship" if part else "",
        output_class="calculation", as_of=test.end, market=test.strategy.market,
    )  # fmt: skip


def headline(test: Chosen, verdict: Verdict, chance: float | None, tries: int) -> str:
    said = f"{test.title}: {verdict.word}, {MEANS[verdict.mark]}"
    if chance is None:
        return f"{said}. The chance of luck cannot be worked out"
    after = f"{tries} {'try' if tries == 1 else 'tries'}"
    return f"{said}. The chance of luck is {small(chance)} after {after}"


def small(chance: float) -> str:
    """Never "0%": nothing here is certain."""
    return "below 0.01%" if chance < 1e-4 else show(percent(chance), "%")


def likely(label: str, chance: float | None, how: str = "") -> Fact:
    if chance is not None and chance < 1e-4:
        return Fact(label=label, value=small(chance), how=how)
    return Fact(label=label, value=percent(chance), unit="%", how=how)


def percent(part: float | None, places: int = 2) -> float | None:
    return None if part is None else round(100 * part, places)


def two(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _facts(found: Checked, parts: Parts, verdict: Verdict, chance: luck.Luck) -> list[Fact]:
    return [
        Fact(label="In one word", value=verdict.word, how="by fixed rules, not by a model"),
        likely("Chance of luck", chance.chance, CHANCE),
        likely("Chance of luck, the account itself", chance.own),
        likely("Chance of luck, its own part", chance.rest, OWN),
        Fact(label="Tries in all", value=chance.tries,
             how="every backtest and every variation you ever ran, of all strategies"),
        Fact(label="Tries of this strategy", value=chance.of_family),
        Fact(label="Sharpe ratio", value=two(chance.sharpe),
             how="yearly return for each unit of volatility, with a safe return of zero"),
        Fact(label="Sharpe ratio that luck would show", value=two(chance.best),
             how="of the best among so many worthless strategies"),
        Fact(label="Sharpe ratio, its own part", value=two(chance.rest_sharpe)),
        Fact(label="Part of the average share in the account", value=percent(chance.part),
             unit="%", how="how much of its daily moves the account takes part in"),
        *_range("Change a year", chance.yearly),
        *_range("Change a year, its own part", chance.rest_yearly),
        Fact(label="Chance that the best numbers were chosen by luck",
             value=percent(chance.overfit), unit="%",
             how="how often the best set in one half of the days was in the lower half in the "
                 "other; 50% is pure luck"),
        Fact(label="Finished trades", value=parts.trades),
        Fact(label="Days in the market", value=chance.moved,
             how="days on which the account was worth more or less than the day before"),
    ]  # fmt: skip


def _range(label: str, held) -> list[Fact]:
    how = "drawn again from the same days in blocks of a month"
    return [
        Fact(label=label, value=percent(held and held.value), unit="%"),
        Fact(label=f"{label}, low end", value=percent(held and held.low), unit="%", how=how),
        Fact(label=f"{label}, high end", value=percent(held and held.high), unit="%",
             how="19 of 20 draws lie between the two ends"),
    ]  # fmt: skip


SAYS = {True: "passed", False: "not passed", None: "not known"}


def checks(verdict: Verdict) -> Table:
    return Table(
        title="What was checked", columns=["Check", "Result", "Why"],
        rows=[[c.name, SAYS[c.passed], c.why] for c in verdict.checks],
    )  # fmt: skip


def _folds(found: Checked) -> Table:
    held = found.walked
    return Table(
        title="Numbers chosen on the days before, measured on the days after",
        columns=["Learned until", "From", "Until", "Numbers chosen", "Sharpe before",
                 "Sharpe after", "Change"],
        units=["", "", "", "", "", "", "%"],
        rows=[[f.learned_to, f.start, f.end, _numbers(f.params), two(f.before), two(f.after),
               percent(f.change)] for f in (held.folds if held else ())],
    )  # fmt: skip


def _numbers(params: dict[str, float]) -> str:
    return ", ".join(f"{n.replace('_', ' ')} {v:g}" for n, v in params.items()) or "none"


def _a_year(ran: Ran) -> object:
    """By days of the calendar, as the test itself says it, so that one run has one yearly figure.
    Less than a year is not stretched to one."""
    years = returns.years_between(ran.days[0], ran.days[-1])
    return percent(returns.cagr(1.0, 1 + ran.change, years)) if years >= 1 else None


def _nudges(found: Checked) -> Table:
    base = found.base
    first = ["as tested", "", "as written", percent(base.change), _a_year(base),
             two(ratio(found.line)), base.trades]  # fmt: skip
    return Table(
        title="Other numbers, one at a time",
        columns=["Number", "Moved by", "Moved to", "Change", "Change a year", "Sharpe ratio",
                 "Trades"],
        units=["", "", "", "%", "%", "", ""],
        rows=[first, *([m.nudge.dial.says, f"{m.nudge.percent:+g}%", m.nudge.value,
                        percent(m.ran.change), _a_year(m.ran),
                        two(ratio(m.ran.returns[1:])), m.ran.trades] for m in found.nudged)]
        if found.nudged else [],
    )  # fmt: skip


def _costs(found: Checked) -> Table:
    return Table(
        title="Twice the costs", columns=["Costs", "Change", "Change a year", "Sharpe ratio"],
        units=["", "%", "%", ""],
        rows=[[name, percent(ran.change), _a_year(ran),
               two(ratio(ran.returns[1:]))]
              for name, ran in (("as tested", found.base), ("charges and slippage doubled",
                                                            found.doubled))],
    )  # fmt: skip


def _starts(found: Checked) -> Table:
    return Table(
        title="Begun on other days", columns=["First day", "Change", "Change a year"],
        units=["", "%", "%"],
        rows=[[one.start, percent(one.ran.change), _a_year(one.ran)] for one in found.later],
    )  # fmt: skip


def _markets(found: Checked) -> Table:
    return Table(
        title="Kinds of market",
        columns=["Kind", "Days", "Change", "Average share", "Its own part"],
        units=["", "", "%", "%", "%"],
        rows=[[REGIME[name], r.days, percent(r.change), percent(r.average), percent(r.ahead)]
              for name, r in found.regimes.items()],
    )  # fmt: skip


def looked(seen: list[Unseen]) -> Table:
    return Table(
        title="The unseen days",
        columns=["Look", "From", "To", "Change", "Average share", "Its own part",
                 "Expected at least", "Expected at most", "Trades"],
        units=["", "", "", "%", "%", "%", "%", "%", ""],
        rows=[["first look" if u.first_look else "seen before", u.start, u.end,
               percent(u.change), percent(u.average), percent(u.ahead),
               *(percent(v) for v in u.promised or (None, None)), u.trades] for u in seen],
    )  # fmt: skip


def _files(kept: dict[str, str]) -> Table:
    return Table(title="Files", columns=["What", "Address"],
                 rows=[["The daily changes behind these figures", f"/files/{id_}"]
                       for id_ in kept.values()])  # fmt: skip


def _chart(found: Checked) -> Chart:
    def line(changes: np.ndarray) -> list[float]:
        return [round(100 * float(v), 2) for v in np.cumprod(1 + changes)]

    return Chart(
        title="100 at the beginning", x=list(found.days),
        series={"This strategy": line(found.base.returns),
                "The average share": line(np.r_[0.0, found.average])},
    )  # fmt: skip


def _notes(found: Checked, chance: luck.Luck) -> Iterator[str]:
    if found.panel != "PASS":
        yield lacking(found.missing)
    if found.picked:
        yield ("You chose these shares today, knowing how they did. That lifts every rule that "
               "holds them, so look at its own part and at the average share.")  # fmt: skip
    if found.changed:
        yield found.changed
    if found.short:
        yield f"The numbers were not chosen again on earlier days: {found.short}."
    if chance.why:
        yield f"The chance of luck: {chance.why}."
    yield ("The average share is the mean of all shares the rules could choose from, with their "
           "dividends and without any charges. Whoever picks shares by chance gets it, minus "
           "charges. The own part of a strategy is what is left without the share of these moves "
           "that it takes part in.")  # fmt: skip
    yield COUNTED
    yield ("What was measured with one set of numbers after another is put together from separate "
           "accounts: each stretch of days begins with cash and with what was chosen on the days "
           "before it.")  # fmt: skip
    yield ("The kind of market of a day is told by the index on the evening before. Small and "
           "large moves are told from the middle of the whole test, so this explains the past and "
           "is no rule to trade by.")  # fmt: skip
    yield "The notes of the backtest itself hold here as well."


# The unseen days


def look_answer(test: Chosen, seen: Unseen) -> Answer:
    missing = "" if seen.panel == "PASS" else lacking(seen.left_out)
    first = seen.first_look
    word = "First look" if first else "Seen before"
    said = (f"{word}: {test.title} changed by {show(percent(seen.change), '%')} from "
            f"{shown.on(seen.start)} to {shown.on(seen.end)}, after charges. The average share "
            f"changed by {show(percent(seen.average), '%')}")  # fmt: skip
    return Answer(
        headline=said,
        facts=[
            Fact(label="Look", value=word),
            Fact(label="Change", value=percent(seen.change), unit="%"),
            Fact(label="Average share", value=percent(seen.average), unit="%"),
            Fact(label="Its own part", value=percent(seen.ahead), unit="%", how=OWN),
            Fact(label="Index", value=percent(seen.index), unit="%",
                 how="as a price, without its dividends"),
            Fact(label="Expected at least", value=percent((seen.promised or (None,))[0]),
                 unit="%", how="19 of 20 draws from the tested days lie between the two ends"),
            Fact(label="Expected at most", value=percent((seen.promised or (None, None))[1]),
                 unit="%"),
            Fact(label="Worst fall", value=percent(seen.worst_fall), unit="%"),
            Fact(label="Finished trades", value=seen.trades),
            Fact(label="Trading days", value=seen.days),
        ],
        tables=[looked([seen])],
        notes=[_worth(seen), *([missing] if missing else []),
               *([OTHERS] if first and seen.others else []),
               PROMISE,
               "These days are known now. If you change the rules after this, no day is left that "
               "could check them, except the days still to come."],
        data={**unseen.plain(seen), "look_id": seen.try_id, "try_id": test.try_id,
              "name": test.name, "version": test.version, "version_id": test.version_id},
        status="partial" if missing else "ok",
        reason_code="survivorship" if missing else "",
        output_class="calculation", as_of=seen.end, market=test.strategy.market,
    )  # fmt: skip


def lacking(names: tuple[str, ...]) -> str:
    """What `survivorship` means for this result."""
    more = f" and {len(names) - shown.MOST_NAMES} more" if len(names) > shown.MOST_NAMES else ""
    named = f" Not in it: {', '.join(names[: shown.MOST_NAMES])}{more}." if names else ""
    return ("Do not rely on this result alone: not every company that belonged to the test is in "
            f"it with all its prices. Those are often the ones that failed.{named}")  # fmt: skip


def _worth(seen: Unseen) -> str:
    if not seen.first_look:
        return ("Seen before: somebody has looked at these days already, so this result proves "
                "nothing about the rules.")  # fmt: skip
    passed, why = of_look(True, seen.ahead, seen.as_promised)
    more = ("One stretch of days can speak against rules, but it does not prove them." if passed
            else "Do not rely on these rules.")  # fmt: skip
    if seen.as_promised is None:
        more += (" What the tested days made likely could not be worked out: their daily changes "
                 "are not there, or the account never moved.")  # fmt: skip
    return f"{why} {more}"
