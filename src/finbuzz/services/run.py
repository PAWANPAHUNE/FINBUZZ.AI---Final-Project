"""Runs one capability: check who may, calculate, explain if asked, check every number, save."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from uuid import UUID

from finbuzz.core import policy
from finbuzz.core.contracts import Result, Use, kind_of, strictest
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.data.contracts import DataGap
from finbuzz.files import private
from finbuzz.harness import belongs, numbers, runs
from finbuzz.harness.engine import Run
from finbuzz.models import prompts
from finbuzz.models.contracts import Paused, Request
from finbuzz.services.kit import Answer, CannotDo, Capability, Context, digest, moment, plain
from finbuzz.services.registry import get
from finbuzz.services.words import show

VERSION = 1
MOST_EXPLAINED = 12_000
MAX_REPAIRS = 1
MOST_GIVEN = 2_000_000
KEPT_BACK = "It could not be worked out. The reason rests on data that only its owner may see"
_SLOT = re.compile(r"\{\{\s*(\d+)\s*\}\}")
# A figure in a label, except a usual period such as "200-day" or "5 years".
_FIGURE = re.compile(
    r"(?<!\d)(?!(?:1|2|3|4|5|6|7|9|10|12|13|14|20|21|26|30|50|52|90|100|150|180|200|250|252)"
    r"[\s-](?:day|week|month|quarter|year)s?\b)\d[\d,.]*"
)
# What a model may put next to a slot and so change the figure in it.
_BEFORE = re.compile(r"[\d.,₹$€]+$|(?:Rs\.?|INR|USD)\s*$", re.IGNORECASE)
_AFTER = re.compile(
    r"^\d[\d.,]*|^\s*(?:%|per ?cent\b|bps\b|basis points?\b|lakh crore\b|thousand\b|lakhs?\b"
    r"|lac\b|crores?\b|cr\b|millions?\b|mn\b|billions?\b|bn\b|trillions?\b|[kxlm]\b)",
    re.IGNORECASE,
)
_ASKING = "\n\nThe user asked: "
prompts.SEEDS["explain.blind"] = """\
You explain what a finance result means to an Indian investor, in plain words. The figures are
private to this computer, so you see only their labels, each with a number in double braces.

- Where a figure belongs, write its slot, such as {{3}}. Finbuzz puts the real value there.
- Never write a value yourself and never guess whether one is high, low, good or bad.
- Say what each main figure tells the reader and how it was worked out. At most 120 words.
- Never recommend, rate or judge an investment, and give no target and no forecast."""


class NotAllowed(Exception):
    """This user may not use this feature now."""


def start(
    db: Database, user: User, capability_id: str, given: dict, *, explain: bool = False,
    question: str = "", parent_id: UUID | None = None, once: runs.Once | None = None,
    by_itself: bool = False,
) -> UUID:  # fmt: skip
    """Checks the values and saves the run. The worker does it. Raises ValidationError.

    `by_itself`: no person asked for it now, so it may use no model."""
    held = get(capability_id)
    if held is None:
        raise KeyError(capability_id)
    # A tester may calculate; what they may see is decided on the result.
    if not policy.FEATURES[held.feature]:
        raise NotAllowed(f"{held.title} is built but switched off until it is legally cleared")
    checked = held.takes.model_validate(given)
    if len(checked.model_dump_json()) > MOST_GIVEN:
        raise NotAllowed("That is too much input for one run")
    return runs.start_work(
        db, user, "service", held.id, question or held.title,
        {"given": checked.model_dump(mode="json"), "explain": explain, "asked": question,
         "user_class": user.user_class, "slow": held.slow,
         **({"by_itself": True} if by_itself else {})},
        parent_id=parent_id, once=once,
    )  # fmt: skip


def work(run: Run) -> None:
    from finbuzz.data.engine import open_data

    held = get(run.row["ref"])
    if held is None:
        raise RuntimeError(f"no capability {run.row['ref']}")
    run.update(result=perform(run, held, open_data(run.db, run.tenant_id)).model_dump(mode="json"))


def perform(
    run: Run, held: Capability, data, *, given: dict | None = None, prefix: str = ""
) -> Result:
    """The whole of one service. Also used by the Gym, workflows and the MCP server.

    `given` and `prefix` are for a run that uses several capabilities.
    """
    ctx = Context(run, data, prefix)
    asked = run.row["input"]
    given = asked["given"] if given is None else given
    run.progress(f"Working on: {held.title}")
    try:
        found = ctx.finish(held, given)
    except (DataGap, CannotDo) as problem:
        # The reason is for the user, so it is kept beside the empty result.
        run.update(reason=reason_for(ctx, asked["user_class"], problem.reason))
        return _nothing(run, held, problem)
    sources, kind = tuple(found.sources), found.output_class
    if note := _terms(found):
        found = found.model_copy(update={"notes": [*found.notes, note]})
    payload = plain(found.model_dump(mode="json", exclude={"sources", "status", "as_of"}))
    if asked.get("explain"):
        said = explain(run, held, found, given, prefix) if held.explains else NOT_EXPLAINED.copy()
        kind = strictest((kind, said.pop("output_class", "data")))
        payload |= {**said, "output_class": kind}
    made = Result(
        status=found.status, reason_code=found.reason_code, provenance_kind=kind_of(sources),
        market=found.market, payload=payload, output_class=kind, sources=sources,
        as_of=moment(found.as_of or datetime.now(UTC)), capability=f"{held.id}@{VERSION}",
        run_id=str(run.id),
    )  # fmt: skip
    return made if asked["user_class"] == "founder" else for_reader(made)


def _terms(found: Answer) -> str:
    """The user decides what to do on this computer, and is told what the terms do not allow."""
    limits = []
    if found.output_class != "data" and (names := _without(found, "derive")):
        limits.append(f"The terms of {names} do not allow working out figures from its data, so "
                      "this is for your own eyes and at your own risk.")  # fmt: skip
    if names := _without(found, "store"):
        limits.append(f"The terms of {names} do not allow keeping its data, so these figures are "
                      "removed after a day.")  # fmt: skip
    return " ".join(limits)


def _without(found: Answer, use: Use) -> str:
    return ", ".join(sorted({s.provider for s in found.sources if not getattr(s.rights, use)}))


def for_reader(made: Result) -> Result:
    """A tester sees neither opinions nor data that only its owner may see."""
    if made.payload is None:
        return made
    if made.output_class == "security_opinion":
        return made.model_copy(
            update={
                "status": "blocked_policy", "reason_code": "policy:security_opinion",
                "payload": None,
            }
        )  # fmt: skip
    # What a user entered is theirs. Only the rest needs the right to be shown.
    others = tuple(s for s in made.sources if s.licence_id != "own")
    shown = made.model_copy(update={"sources": others}).for_use("display_others")
    if made.output_class != "data":
        shown = shown.for_use("derive")
    return shown.model_copy(update={"sources": made.sources})


def reason_for(ctx: Context, user_class: str, reason: str) -> str:
    """A reason may quote a figure, so for a tester it needs the same right as a result."""
    others = [s for s in ctx.sources.values() if s.licence_id != "own"]
    if user_class == "founder" or (
        all(s.rights.display_others for s in others) and policy.check(reason, user_class).allowed
    ):
        return reason
    return KEPT_BACK


def _nothing(run: Run, held: Capability, problem: DataGap | CannotDo) -> Result:
    return Result(
        status=problem.status, reason_code=problem.reason_code, provenance_kind="byok",
        market="NONE", payload=None,
        output_class="data", as_of=datetime.now(UTC), capability=f"{held.id}@{VERSION}",
        run_id=str(run.id),
    )  # fmt: skip


# Explaining

NOT_EXPLAINED = {
    "text": "",
    "text_note": "No model writes about the news: you see what was told and what fixed rules "
    "work out from it",
}


def explain(run: Run, held: Capability, found: Answer, given: dict, prefix: str = "") -> dict:
    """The text for a result. Without a model the numbers are still shown."""
    run.progress("Putting it in plain words")
    try:
        if all(s.rights.ai_process for s in found.sources):
            return _open(run, held, found, given, prefix)
        return _blind(run, held, found, prefix)
    except Paused as stop:
        if stop.reason_code.startswith("privacy"):
            raise
        return {"text": "", "text_note": f"No explanation: {stop}. The numbers are complete"}


def without_accounts(found: Answer) -> Answer:
    """What a model may read of it. Your holdings may go to one, the numbers of your accounts
    not: no answer needs them."""
    named = {
        str(row[n]) for t in found.tables for n, column in enumerate(t.columns)
        if column == "Account" for row in t.rows if row[n]
    }  # fmt: skip
    cut = {a: s for a, s in private.shortened(named, private.in_own_words).items() if a != s}
    if not cut:
        return found
    # Its `data` is for other services and is not told.
    told = {"headline", "facts", "tables", "notes"}
    seen = private.renamed(found.model_dump(include=told), cut)
    return found.model_copy(update={n: getattr(Answer.model_validate(seen), n) for n in told})


def _open(run: Run, held: Capability, found: Answer, given: dict, prefix: str) -> dict:
    found = without_accounts(found)
    shown = json.dumps(
        plain(
            {
                "what": held.does, "result": found.headline,
                "facts": [f.model_dump() for f in found.facts],
                "tables": [t.model_dump() for t in found.tables if not t.told],
                "notes": found.notes,
            }
        ),
        ensure_ascii=False,
    )[:MOST_EXPLAINED]  # fmt: skip
    asked = run.row["input"].get("asked") or held.title
    messages = [{"role": "user", "content": shown + _ASKING + asked}]
    known = [shown, asked, json.dumps(plain(given))]
    symbol = given.get("symbol")
    facts, free = belongs.of_result(
        plain(found.model_dump(mode="json")), [symbol] if isinstance(symbol, str) else []
    )
    whose = belongs.Known(texts=(asked,), facts=tuple(facts), free=tuple(free))
    for turn in range(MAX_REPAIRS + 1):
        step = _ask(run, f"{prefix}explain:{turn}", "explain.result", messages)
        text = step["response"]["text"]
        bad, wrong = numbers.unproven(text, known), belongs.wrong(text, whose)
        if not bad and not wrong:
            break
        from finbuzz.harness.ask import to_correct

        named = [*(n.text for n in bad), *map(str, wrong)]
        messages = [*messages, *to_correct(text, named, tools=False)]
    removed = [*bad, *(w.number for w in wrong)]
    return {**_judged(run, belongs.withheld(text, removed)), **_about(step, len(removed))}


def no_figures(label: str) -> str:
    """A label of a closed result for a model. A figure in it, such as "Loss of 4 of 9 trades", is
    as closed as the value."""
    return _FIGURE.sub("..", label)


def _blind(run: Run, held: Capability, found: Answer, prefix: str) -> dict:
    """For data that may not leave this computer: the model sees labels, code fills in values.

    Only labels. The words on how a figure was worked out may be drawn from the data, such as
    "weak" or "rising", and would give it away as surely as the figure."""
    labels = "\n".join(
        f"{{{{{i}}}}} " + no_figures(f.label) for i, f in enumerate(found.facts[:40])
    )
    text = f"What it does: {held.does}\n\nFigures\n{labels}\n\nTopic: {held.title}"
    step = _ask(run, f"{prefix}explain:blind", "explain.blind", [{"role": "user", "content": text}])
    # The number of a slot proves nothing, so it is no source for the words around it.
    known = [_SLOT.sub(" ", text)]
    parts = _SLOT.split(step["response"]["text"])
    words, slots = parts[::2], [int(s) for s in parts[1::2]]
    values = [
        show(found.facts[at].value, found.facts[at].unit) if at < len(found.facts) else ""
        for at in slots
    ]
    said = "".join(
        _beside_slots(numbers.remove(w, known), first=not n, last=n == len(slots)) + v
        for n, (w, v) in enumerate(zip(words, [*values, ""], strict=True))
    )
    return {
        **_judged(run, said),
        **_about(step, sum(len(numbers.unproven(w, known)) for w in words)),
        "text_note": "The model did not see your figures. Finbuzz filled them in on this computer",
    }


def _beside_slots(words: str, first: bool, last: bool) -> str:
    """The words between two slots, without anything that would become part of a figure."""
    if not first:
        words = _AFTER.sub("", words)
    if not last:
        words = _BEFORE.sub("", words)
    return words if words or first or last else " "


def _ask(run: Run, key: str, prompt: str, messages: list[dict]) -> dict:
    words = run.prompt(prompt)
    return run.model(
        f"{key}:{digest(prompt, messages)}",
        Request(
            task_class="explain", system=words.text, messages=messages, max_output_tokens=900,
            privacy=run.row["privacy"],
        ),
        words,
    )  # fmt: skip


def _judged(run: Run, text: str) -> dict:
    """An explanation may not become advice, whoever reads it."""
    about = run.row["input"]
    decision = policy.check(text, about["user_class"], about.get("asked", ""))
    if not decision.allowed or policy.classify(text) == "security_opinion":
        return {"text": "", "text_note": "The explanation was held back: it read like advice"}
    return {"text": text, "output_class": decision.output_class}


def _about(step: dict, removed: int) -> dict:
    return {"removed": removed, "model": step["name"], "qualified": step["qualified"]}
