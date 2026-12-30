"""Dated market rules, asked for in everyday words: one rule, or the few that answer together."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

from pydantic import Field

from finbuzz.data import periods, rule_topics, rule_words, rulebook, titles
from finbuzz.data.contracts import DataGap, Rule
from finbuzz.data.rule_topics import Topic
from finbuzz.services import saving
from finbuzz.services.data_look import SERVICE, day
from finbuzz.services.data_rule_days import HOLIDAYS, days_of, holidays, open_or_closed
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.registry import all_capabilities
from finbuzz.services.rule_text import RULE_COLUMNS, row, said, short
from finbuzz.services.words import show

SELF = "data.rule"
MOST_RULES = 20
MOST_FACTS = 8
MOST_NAMED = 3
"""So many rules fit into one sentence."""
SCHEMES = {"ppf", "ssy", "scss", "nsc", "kvp", "nps", "epf", "post_office", "sgb"}
NO_ADVICE = "These are the rules in general, not tax advice for your case."


class RuleInput(Given):
    question: str = Field(min_length=2, max_length=200, description="What you want to know, in "
                          "your own words, such as: capital gains tax, STT on delivery, is the "
                          "market open tomorrow, lot size of Nifty 50")  # fmt: skip
    on: date | None = Field(
        None,
        description="The day the rule must apply to. Empty: the day in your question, or today",
    )
    show_history: Literal["no", "yes"] = Field("no", description="Also show older values")


@capability(
    id=SELF, service=SERVICE, title="Market rule on a day",
    does="Taxes on gains, dividends, futures and options, transaction taxes and charges, market "
    "hours, holidays, circuits, settlement, lots, expiry days and policy rates that applied on a "
    "given day, each with its official page",
    example={"question": "STT on delivery", "on": "2025-03-01"},
)  # fmt: skip
def rule(ctx: Context, given: RuleInput) -> Answer:
    asked = given.question.strip().lower()
    heard = rule_words.read(given.question, saving.local_day("IN"))
    if heard.two and not given.on:
        raise CannotDo("your question names two days. Ask for one of them, or for the trading "
                       "holidays of that month", "two_days")  # fmt: skip
    if asked in rulebook.names():
        names, topic = [asked], None
    elif made := open_or_closed(ctx, given.question, given.on, heard):
        return _heard(_not_used(made, [w for w in (*heard.turned, *heard.lost)
                                       if w not in periods.WORDS]), heard)  # fmt: skip
    else:
        topic, names = _fitting(given.question, heard)
    if names and names[0] in HOLIDAYS:
        names = ["calendar.us.holidays"] if "foreign" in heard.words else names
        return _heard(holidays(ctx, given.question, given.on, names[0], heard), heard)
    on = _day(given, heard, topic)
    if not names:
        raise CannotDo(_nothing(given.question, heard), "unknown_rule", "missing")
    if topic and topic.no_days and rule_topics.names_a_day(heard, given.on):
        raise CannotDo(topic.no_days, "no_holiday_list", "missing")
    left = topic.unused(heard) if topic else heard.turned
    if heard.older and not given.on:
        on, left = _before_now(names, on), [*([] if _older(names, on) else ["old"]), *left]
    return _heard(_not_used(_rules(ctx, given, names, on, topic), left), heard)


def who_answers(question: str) -> list[str]:
    """The services for an everyday question about rules, best first. Empty: it is not about one.

    With figures of its own, the service that works them out goes before the rule itself."""
    heard = rule_words.read(question, saving.local_day("IN"))
    topic = rule_topics.find(heard)
    told = topic.next if topic else rule_topics.elsewhere(question, heard)
    works_out = [c.id for c in all_capabilities().values() if f"“{c.title}”" in told]
    if not topic and not rule_topics.about_a_day(heard, None):
        return works_out
    return [*works_out, SELF] if heard.figures else [SELF, *works_out]


def _fitting(question: str, heard: rule_words.Read) -> tuple[Topic | None, list[str]]:
    """The few rules that answer together, or the one rule that fits every word."""
    topic = rule_topics.find(heard)
    if topic and not topic.late and rule_topics.is_sure(heard, topic):
        return topic, topic.rules
    if names := _search(question, heard):
        return None, names
    return topic, topic.rules if topic else []


def _search(question: str, heard: rule_words.Read) -> list[str]:
    """As it was typed, and then without the small words of Hinglish and with slips put right."""
    if not heard.lost and rule_topics.is_vague(heard):
        return []
    names = rulebook.search(question) or (rulebook.search(heard.plain) if heard.plain else [])
    if "tax" in heard.words:  # The interest of a scheme says nothing about the tax on it.
        return [n for n in names if n.split(".")[0] not in SCHEMES]
    return names


def _older(names: list[str], on: date) -> Rule | None:
    """The first of these rules that had another value before the one of that day."""
    for name in names:
        held = rulebook.history(name)
        now = next((r for r in held if (r.start is None or r.start <= on)
                    and (r.end is None or on <= r.end)), None)  # fmt: skip
        if now and now.start and any(r.end and r.end < now.start for r in held):
            return now
    return None


def _before_now(names: list[str], on: date) -> date:
    """The last day of the old value. Without an older one the day stays."""
    now = _older(names, on)
    return now.start - timedelta(1) if now and now.start else on


def _day(given: RuleInput, heard: rule_words.Read, topic: Topic | None) -> date:
    if given.on:
        return given.on
    if topic and topic.now:
        if heard.last_year and heard.day:
            return heard.day
        years = set(rulebook.YEAR.findall(heard.asked)) - {"2018"}
        return date(int(years.pop()), 1, 1) if len(years) == 1 else saving.local_day("IN")
    if heard.moved and heard.day:
        return heard.day
    try:
        named = rulebook.day_in(heard.asked)
    except DataGap:
        if not heard.day:
            raise
        named = None
    return named or heard.day or saving.local_day("IN")


def _nothing(question: str, heard: rule_words.Read) -> str:
    lost = rule_topics.not_held(heard) or [
        w for w in rulebook.unknown(heard.plain) if w in heard.lost]  # fmt: skip
    about = ", ".join(lost) if lost else f"all of this together: {question}"
    text = f"The rule book has nothing about {about}. Rules for other things are not shown instead"
    if place := rule_topics.elsewhere(question, heard):
        return f"{text}. {place}"
    if near := rule_topics.near(heard):
        return f"{text}. The nearest it holds: {titles.of_rule(near)}"
    return text


def _not_used(made: Answer, words: list[str]) -> Answer:
    """The rule is the right one for the rest of the question. What the other words change, nobody
    here knows, and that is said before anything else."""
    if not words:
        return made
    named = ", ".join(f"“{word}”" for word in dict.fromkeys(words))
    text = (
        f"Not used of your question: {named}. If that changes the matter, take this only as the "
        "rule in general."
    )
    return made.model_copy(update={"notes": [text, *made.notes]})


def _heard(made: Answer, heard: rule_words.Read) -> Answer:
    """Says how a misspelt word was read, before anything else."""
    fixed = [f"“{was}” was read as “{right}”." for was, right in heard.fixed.items()]
    return made.model_copy(update={"notes": [*fixed, *made.notes]}) if fixed else made


def _rules(
    ctx: Context, given: RuleInput, names: list[str], on: date, topic: Topic | None
) -> Answer:
    if topic:
        ctx.data.rule(names[0], on)  # Without the rule that matters most the others mislead.
    found, missing = _in_force(ctx, names[:MOST_RULES], on)
    rows = [row(r) for r in found]
    unsure = [titles.of_rule(r.name) for r in found if not r.verified]
    notes = [f"{gap}." for gap in missing]
    if any("expiry_weekday" in r.name for r in found):
        notes.append(
            "Monthly contracts end on the last such day of the month, weekly ones on this day of "
            "each week. Each exchange may have weekly contracts on one index only, since 20 Nov "
            "2024: look at its list of contracts for the index you mean."
        )
    if unsure:
        notes.append(f"Nobody has yet compared these with the official page: {', '.join(unsure)}.")
    if len(names) > MOST_RULES:
        notes.append(f"{len(names)} rules fit. The first {MOST_RULES} are shown.")
    if topic:
        notes += [topic.next] if topic.next else []
        notes += [NO_ADVICE] if any(r.name.startswith("tax.") for r in found) else []
    if given.show_history == "yes":
        rows = [row(r) for name in names[:MOST_RULES] for r in rulebook.history(name)]
    facts = days_of(ctx, {r.name: r for r in found}, on)
    facts += [Fact(label=titles.of_rule(r.name), value=said(r)) for r in found[:MOST_FACTS]]
    return Answer(
        headline=f"On {day(on)}: {_headline(found, topic)}",
        facts=[*facts, *_with_gst({r.name: r for r in found})],
        tables=[Table(title="Rules", columns=RULE_COLUMNS, rows=rows)],
        notes=notes, output_class="data",
        data={"on": on.isoformat(),
              "rules": [r.model_dump(mode="json", exclude={"source"}) for r in found]},
        as_of=min(r.source.retrieved_at for r in found),
        status="partial" if missing else "ok", reason_code="no_rule_for_day" if missing else "",
    )  # fmt: skip


def _with_gst(found: dict[str, Rule]) -> list[Fact]:
    """What stands on the bill: brokers name their depository charge before GST."""
    charge, gst = found.get("depository.brokers"), found.get("gst.broker_services")
    if not charge or not gst:
        return []
    billed = [f"{name} {show(inr * (1 + gst.value / 100), 'INR')}" for name, inr in charge.value]
    return [Fact(label="The same with GST, as on the bill", value=", ".join(billed),
                 how="charge x (1 + GST)")]  # fmt: skip


def _headline(found: list[Rule], topic: Topic | None) -> str:
    if topic and (text := topic.sentence({r.name: r for r in found}, short)):
        all_checked = all(r.verified for r in found if f"{{{r.name}}}" in topic.says)
        doubt = "" if all_checked else " Not all of it is checked on the official page yet."
        return f"{text}.{doubt}"
    shown = found if len(found) <= MOST_NAMED else found[:1]
    doubt = "" if all(r.verified for r in shown) else ", not yet checked on the official page"
    more = f" {len(found) - len(shown)} more below." if len(found) > len(shown) else ""
    return f"{'; '.join(f'{titles.of_rule(r.name)}: {said(r)}' for r in shown)}{doubt}.{more}"


def _in_force(ctx: Context, names: list[str], on: date) -> tuple[list[Rule], list[str]]:
    found, missing, last = [], [], None
    for name in names:
        try:
            found.append(ctx.data.rule(name, on))
        except DataGap as gap:
            missing.append(gap.reason)
            last = gap
    if not found and last:
        raise last
    return found, missing
