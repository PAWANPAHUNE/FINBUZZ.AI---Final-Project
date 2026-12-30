"""One task from start to finish: choose the engine, work, check every figure, repair, answer."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import partial
from typing import Literal

from finbuzz.agents.profiles import get as profile_of
from finbuzz.core import policy
from finbuzz.core.contracts import HAS_VALUE, SourceRef, strictest
from finbuzz.data.contracts import Data
from finbuzz.gym import helpers, missions, results, talk
from finbuzz.gym.budget import Effort, room
from finbuzz.gym.claude import NOTHING, ClaudeEngine
from finbuzz.gym.deep import DeepEngine
from finbuzz.gym.desk import Desk
from finbuzz.gym.engine import CLAUDE_CRITICAL, CLAUDE_KIND, GROQ, Engine, Kind
from finbuzz.gym.finder import Finder
from finbuzz.gym.powers import Powers
from finbuzz.harness import belongs, labels, numbers
from finbuzz.harness.ask import output_of, to_correct, wants_judgement
from finbuzz.harness.engine import Run
from finbuzz.memory import capsule
from finbuzz.services.kit import OWN, Answer, CannotDo, Limits
from finbuzz.services.registry import get
from finbuzz.services.run import no_figures
from finbuzz.services.words import show
from finbuzz.skills.library import Library

Choice = Literal["auto", "claude", "groq"]
REPAIRS = {"quick": 0, "normal": 2, "deep": 2}
GONE = "[no such figure]"
WHOLE = "every part of the job was looked at"
ROOM_TO_GO_ON = 3
"""Calls that must be left to send an answer back for what it skipped."""
MANY_OWN = 4
MOST_SHOWN = 6
NO_VIEW = (
    "The model's own words read like a judgement on an investment, so they are left out. For a "
    "judgement, start the task again with Claude or with more effort."
)
_ID = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b")
"""The id of a file or note. The digits in it are no figures."""


@dataclass(frozen=True)
class Order:
    """What the user wants done."""

    task: str
    agent: str
    effort: Effort = "normal"
    engine: Choice = "auto"
    limits: tuple[str, ...] = ()
    programs: bool = False
    """On trial: tool calls through one program (gym/program.py)."""
    files: tuple[dict, ...] = ()
    """What gym/attached.py tells of each."""
    typed: bool = True
    """You wrote the task yourself. Otherwise a step of a workflow filled it in."""


@dataclass
class Done:
    text: str
    desk: Desk
    engine: str
    escalated: bool = False
    removed: int = 0
    notes: list[str] = field(default_factory=list)


def carry(run: Run, data: Data, order: Order, prefix: str = "") -> Done:
    profile = profile_of(order.agent)
    kind = kind_for(order)
    deep = order.effort == "deep"

    def solve(inner: Desk) -> str:
        return _until_proven(
            engine_for(kind), inner, talk.opening(inner, inner.task), order.effort
        )[0]  # fmt: skip

    finder = Finder(Library(run.db, run.tenant_id), helpers=deep)
    typed = " | ".join((order.task, *order.limits)) if order.typed else ""
    desk = Desk(
        run, data, profile, room(profile.budget, order.effort), finder, task=order.task,
        prefix=prefix, most_told=kind.told, programs=order.programs,
        help_with=partial(helpers.ask, solve, kind is not GROQ) if deep else None,
        powers=Powers(typed=typed),
    )  # fmt: skip
    desk.limits = order.limits
    desk.files = order.files
    if not prefix:
        capsule.start(run, order.task, limits=[capsule.Limit(text=t) for t in order.limits])
    messages = talk.opening(desk, order.task)
    if order.limits:
        lines = "\n".join(f"- {t}" for t in order.limits)
        messages = [{**messages[0], "content": f"{messages[0]['content']}\n\nLimits\n{lines}"}]
    text, messages = _until_proven(engine_for(kind), desk, messages, order.effort)
    escalated = kind is GROQ and policy.classify(text) == "security_opinion"
    if escalated:
        # Groq's agreement bars financial advice, so an opinion from it is never used.
        if desk.used_up():
            return _by_code(desk)
        run.progress("This needs a judgement, so Claude is taking over")
        kind = CLAUDE_CRITICAL
        text, _ = _until_proven(
            engine_for(kind), desk, talk.without_views(messages), order.effort
        )  # fmt: skip
    return Done(text, desk, "groq" if kind is GROQ else "claude", escalated)


def _by_code(desk: Desk) -> Done:
    """No call is left for Claude. What the services worked out is still yours to see, without a
    word of the model's view."""
    lines = [
        f"- {a['told']['expression']} = {a['told']['result']}"
        for _, a in sorted(desk.said.items())
        if a["tool"] == "calculate" and "expression" in a["told"]
    ]
    for ref, kept in desk.results.items():
        facts = kept["answer"]["facts"][:MOST_SHOWN]
        shown = "; ".join(f"{f['label']}: {{{{{ref}.{n}}}}}" for n, f in enumerate(facts))
        lines.append(f"- {kept['title']} [{ref}]: {shown or 'see below'}")
    if not lines:
        raise CannotDo(
            "This needs a judgement by Claude, but the model calls of this task are used up. "
            "Start it again with Claude or with more effort", "gym:no_calls_left"
        )  # fmt: skip
    return Done("\n".join(["What Finbuzz worked out:", *lines]), desk, "groq", notes=[NO_VIEW])


def kind_for(order: Order) -> Kind:
    """Your choice first. Otherwise Groq for quick work, Claude for deep work, and in between what
    the role asks for. A judgement always goes to Claude's strong model."""
    if wants_judgement(order.task):
        return CLAUDE_CRITICAL
    by_role = profile_of(order.agent).engine
    by_effort = {"quick": "groq", "normal": by_role, "deep": "claude"}[order.effort]
    chosen = by_effort if order.engine == "auto" else order.engine
    return CLAUDE_KIND if chosen == "claude" else GROQ


def engine_for(kind: Kind) -> Engine:
    return DeepEngine(kind) if kind is GROQ else ClaudeEngine(kind)


def _until_proven(
    engine: Engine, desk: Desk, messages: list[dict], effort: Effort
) -> tuple[str, list[dict]]:
    text, messages = engine.go(desk, messages)
    if skipped := _skipped(desk):
        desk.run.progress("Looking at the parts that are still missing")
        # Without the early answer: it is written anew, and the results need the room.
        messages = [
            *messages[:-1],
            {"role": "user", "content": GO_ON.format(names=", ".join(skipped))},
        ]
        text, messages = engine.go(desk, messages)
    for left in reversed(range(REPAIRS[effort] + 1)):
        bad = _checked(desk, text)
        if (text and not bad) or not left:
            break
        if desk.used_up():
            break  # What has no proof is taken out of the answer.
        desk.run.progress("Correcting numbers that have no proof")
        if bad:
            messages = [*messages[:-1], *to_correct(text, bad)]
        else:
            messages = [*messages, {"role": "user", "content": NOTHING}]
        text, messages = engine.go(desk, messages)
    return text, messages


GO_ON = (
    "Your answer came before the job was done. You have not used: {names}. Use each one that the "
    "task needs. Then write the whole answer again, for a reader who has not seen the first one. "
    "Say of a part only what a result shows, and do not write about services."
)


def _skipped(desk: Desk) -> list[str]:
    """The services that a ready job names and that its agent never tried. Looked at once."""
    mission = missions.all_missions().get(talk.job(desk))
    if mission is None or desk.prefix or desk.ended:
        return []
    if desk.room.calls - desk.meter.calls < ROOM_TO_GO_ON:
        return []

    def look() -> dict:
        tried = {a["name"] for a in map(_wanted, desk.said.values())}
        left = [s.id for s in mission.services if s.id not in tried and not s.model]
        named = ", ".join(f"“{get(i).title}”" for i in left)
        return {"missing": left, "why": f"Not looked at yet: {named}" if left else ""}

    return desk.run.note(f"{desk.prefix}whole", "check", WHOLE, {}, look)["response"]["missing"]


def _wanted(action: dict) -> dict:
    """The service that an action asked for, also when it could not be done."""
    try:
        given = json.loads(action["arguments"]) if action["tool"] == "use" else {}
    except (TypeError, ValueError):
        given = {}
    return {"name": given.get("name", "") if isinstance(given, dict) else ""}


def _checked(desk: Desk, text: str) -> list[str]:
    """What has no proof, in the words that the model is told. Each look is a step of the run."""

    def look() -> dict:
        bad = results.without_proof(text, proofs(desk) + methods(desk))
        bad += map(str, [*misnamed(desk, text), *misplaced(desk, text, told=True),
                          *misquoted(desk, text)])  # fmt: skip
        return {"unproven": bad}

    key = f"{desk.prefix}check:{desk.meter.calls}"
    return desk.run.note(key, "check", "numbers have proof", {}, look)["response"]["unproven"]


# Proof


def _flat(value: object) -> str:
    """As one text. An escaped line break or digit would hide the figure beside it."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return value
    return re.sub(r"\\[nrt]", " ", json.dumps(value, ensure_ascii=False))


def proofs(desk: Desk) -> list[str]:
    """What a figure in the answer may rest on: your words, and what tools calculated or read. What
    a helper says or a program prints is no proof, but the results they used are."""
    said = [_flat(kept["told"]) for kept in desk.results.values()]
    said += [
        _flat(a["told"]) for a in desk.said.values()
        if a["tool"] in ("calculate", "open") and "error" not in a["told"]
        and "method" not in a["told"] and "service" not in a["told"]
    ]  # fmt: skip
    return [desk.task, *desk.notes, *said]


def misnamed(desk: Desk, text: str) -> list[labels.Wrong]:
    """Figures under a name that is not theirs, such as the total paid called interest. Closed
    figures are not compared: the reason to write it again would tell the model about them."""
    open_ = {ref: k for ref, k in desk.results.items() if k["open"] and not k.get("quiet")}
    facts = [
        (f["label"], f["value"]) for k in open_.values() if k["uses"] != "calculate"
        for f in k["answer"]["facts"] if isinstance(f["value"], int | float | str)
    ]  # fmt: skip
    sums = [
        (a["told"]["expression"], a["told"]["result"]) for _, a in sorted(desk.said.items())
        if a["tool"] == "calculate" and "expression" in a["told"]
    ]  # fmt: skip
    known = labels.Known(words=(desk.task, *desk.notes), facts=tuple(facts), sums=tuple(sums))
    return labels.wrong(text, known)


def misplaced(desk: Desk, text: str, *, told: bool = False) -> list[belongs.Wrong]:
    """Figures of one company or period that the answer says of another. `told`: a model hears of
    it. Of a figure that it may not see it knows the label without its figures, so only that is
    compared then: the reason would name the day or the period that was kept from it."""
    facts, free, slots = [], [], []
    for ref, kept in desk.results.items():
        if kept.get("quiet"):
            continue
        about = tuple(kept.get("about", ()))
        slots += [
            (
                f"{{{{{ref}.{n}}}}}",
                belongs.Fact(
                    no_figures(f["label"])
                    if told and not kept["open"]
                    else f"{f['label']} {f['how']}",
                    about,
                ),
            )
            for n, f in enumerate(kept["answer"]["facts"])
        ]
        if kept["open"]:
            more, nobody = belongs.of_result(kept["answer"], about)
            facts += more
            free += nobody
    # What was opened may be anything, so it only ever speaks for a figure.
    free += [_flat(a["told"]) for a in desk.said.values()
             if a["tool"] in ("calculate", "open") and "error" not in a["told"]]  # fmt: skip
    known = belongs.Known(
        texts=(desk.task, *desk.notes), facts=tuple(facts), free=tuple(free), slots=tuple(slots)
    )
    return belongs.wrong(text, known)


def misquoted(desk: Desk, text: str) -> list[belongs.Quote]:
    opened = [_flat(a["told"]) for a in desk.said.values() if "error" not in a["told"]]
    return belongs.misquoted(text, [desk.task, *desk.notes, *opened])


def taken_out(desk: Desk, text: str, *, told: bool = False) -> list[numbers.Number | belongs.Quote]:
    """Right figures in a wrong place, and quotes that nobody wrote. `told`: see misplaced."""
    wrong = {w.number: None for w in (*misnamed(desk, text), *misplaced(desk, text, told=told))}
    return [*wrong, *misquoted(desk, text)]


def methods(desk: Desk) -> list[str]:
    return [a["told"]["text"] for a in desk.said.values() if "method" in a["told"]]


def assumed(desk: Desk) -> list[str]:
    """Figures that the model itself put into a service or a sum."""
    found: list[str] = []
    for action, known in _with_known(desk):
        if action["tool"] in ("use", "calculate", "program") and "error" not in action["told"]:
            # In a sum a small number is a step, such as "times 12 / 100". In a service it is a
            # value like any other.
            small = 1 if action["tool"] == "use" else numbers.SMALL
            given = _ID.sub(" ", results.SLOT.sub(" ", _flat(action["arguments"])))
            days, given = numbers.unproven_days(given, known)
            # Times 100 only turns a share into a percent.
            new = [n.text for n in numbers.unproven(given, known, small) if n.text != "100"] + days
            found += [n for n in new if n not in found]
        if action["tool"] == "helper":
            # A helper's task is written by a model, so a figure in it is as good as chosen.
            chosen = [n.text for n in numbers.unproven(_flat(action["arguments"]), known)]
            found += [n for n in [*chosen, *action.get("assumed", ())] if n not in found]
    return found


def made_up(desk: Desk) -> list[str]:
    """Results of sums that rest on nothing but the model's own numbers, or on so many of them
    that they could be built to say anything."""
    found: list[str] = []
    for action, known in _with_known(desk):
        found += action.get("made_up", ())
        if action["tool"] != "calculate" or "error" in action["told"]:
            continue
        given = _flat(action["arguments"])
        words = results.SLOT.sub(" ", given)
        own = len(numbers.unproven(words, known, -1))
        rests = results.SLOT.search(given) or own < len(numbers.find(words))
        if not rests or own >= MANY_OWN:
            result = action["told"].get("result")
            found.append(show(float(result)) if result else "A calculation")
    return list(dict.fromkeys(found))


def _with_known(desk: Desk) -> Iterator[tuple[dict, list[str]]]:
    """Every action, and what the model could have read a figure from before it."""
    known = [desk.task, *desk.notes]
    for _, action in sorted(desk.said.items()):
        yield action, known
        if action["tool"] != "program":
            known.append(_flat(action["told"]))


# The answer


def answer(done: Done) -> Answer:
    """Made only from the record. Figures are the services' own, whatever the text says."""
    desk = done.desk
    held = list(desk.results.values())
    sources = [SourceRef.model_validate(s) for kept in held for s in kept["sources"]]
    known, by_method = proofs(desk), methods(desk)
    wrong = taken_out(desk, done.text)
    said = belongs.withheld(done.text, wrong)
    bad = results.without_proof(said, known + by_method)
    text = results.written_out(said, known, lambda r, n: _shown(desk, r, n), by_method)
    from_methods = results.without_proof(said, known) if by_method else []
    from_methods = [n for n in from_methods if n not in bad]
    if not text.strip():
        raise CannotDo(
            "The model gave no answer. What it worked out is in the steps", "gym:no_answer"
        )
    limits = [Limits.read(m) for kept in held for m in kept["limits"]]
    worst = max(limits, key=lambda m: HAS_VALUE.index(m.status), default=Limits())
    status, reason = worst.status, worst.reason_code
    if desk.ended and status == "ok":
        status, reason = "partial", "budget"
    decision = output_of(text, desk.run.row["input"]["user_class"], desk.task)
    left = [
        one for _, a in sorted(desk.said.items())
        for one in [a.get("left"), *a.get("all_left", ())] if one
    ]  # fmt: skip
    days = [m.as_of for m in limits if m.as_of]
    return Answer(
        headline=text, status=status, reason_code=reason,
        output_class=strictest(["commentary", decision.output_class,
                                *(m.output_class for m in limits)]),
        as_of=min(days) if days else None, sources=sources or [_own()],
        notes=_notes(done, len(bad) + len(wrong), left, from_methods),
        data={
            "text": text, "removed": len(bad) + len(wrong), "assumed": assumed(desk),
            "left_out": left, "from_methods": from_methods, "made_up": made_up(desk),
            "engine": done.engine, "agent": desk.profile.id, "ended": desk.ended,
            "model": desk.last_step["name"], "qualified": desk.last_step["qualified"],
            "calls": desk.meter.calls, "tokens": desk.meter.tokens, "helpers": desk.helped,
            "parts": [
                {"step": k["ref"], "uses": k["uses"], "title": f"{k['title']} [{k['ref']}]",
                 **_as_made(k)} for k in held
            ],
        },
    )  # fmt: skip


def _as_made(kept: dict) -> dict:
    """Without the rows in words: the tables themselves stand beside it."""
    return {**kept["answer"], "facts": kept["answer"]["facts"][: kept.get("own_facts")]}


def _shown(desk: Desk, ref: str, number: int) -> str:
    facts = desk.results.get(ref, {"answer": {"facts": []}})["answer"]["facts"]
    return show(facts[number]["value"], facts[number]["unit"]) if number < len(facts) else GONE


def _own() -> SourceRef:
    from datetime import UTC, datetime

    return SourceRef(
        provider="you", dataset="your task", retrieved_at=datetime.now(UTC), licence_id="own",
        rights=OWN,
    )  # fmt: skip


def _notes(done: Done, removed: int, left: list[str], from_methods: list[str]) -> list[str]:
    notes, desk = [*done.notes], done.desk
    if desk.ended:
        notes.append(f"The work was cut short: {desk.ended}. The answer may miss something.")
    if removed:
        notes.append(f"{removed} number(s) had no proof and were taken out.")
    if labels.is_other_language(done.text):
        notes.append(labels.NOT_READ)
    if new := assumed(desk):
        notes.append(f"The model chose these values itself: {', '.join(new)}. Check them.")
    if built := made_up(desk):
        notes.append(
            f"{', '.join(built)}: worked out from numbers the model chose, not from yours. Do not "
            "rely on it."
        )
    if from_methods:
        notes.append(
            f"These figures come only from a written method, not from your data: "
            f"{', '.join(dict.fromkeys(from_methods))}."
        )
    if any(not kept["open"] for kept in desk.results.values()):
        notes.append("The model did not see all figures. Finbuzz filled them in on this computer.")
    if done.escalated:
        notes.append("Groq's answer read like a judgement, so Claude did it again.")
    if not desk.last_step["qualified"]:
        notes.append(
            f"{desk.last_step['name']} has not passed the exam for this kind of work. Do not base "
            "a decision on this answer."
        )
    return notes + [f"Not done: {one}" for one in left]
