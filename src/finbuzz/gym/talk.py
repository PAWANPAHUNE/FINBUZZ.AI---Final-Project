"""The conversation of a task, in one form for both engines, kept small enough for the model.

It is a list of messages as OpenAI names them. When it grows too long, the older turns are
replaced by the run capsule: code writes what was done, and limits and decisions stay word for word.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from uuid import UUID

from finbuzz.gym import attached, missions
from finbuzz.gym.desk import Desk
from finbuzz.harness.ask import ALL_THAT_FIT, choose
from finbuzz.memory import capsule, store
from finbuzz.memory.records import tokens
from finbuzz.memory.search import recall

HINTS = 4
LINES_KEPT = 25
MOST_LINE = 180
MODEL_LIKES = "This may fit. Look first if it does:"
FOR_THE_JOB = (
    "This job was made for these services. Use each one that it needs, by its name, up to four in "
    "one turn. Their input fields:"
)
FIELDS = (
    "Their input fields, so you can use them at once. Use up to four in one turn, and prefer a "
    "service over a sum of your own:"
)
FORMS = 2
"""How many results' worth of room these input fields may take."""
WITH_A_YES = (
    "You may also use these, which change the user's records: {}. When the task wants something "
    "saved, use the one that fits. Finbuzz then stops and shows the user the exact values to say "
    "yes or no to, so do not ask for a yes in your answer."
)
LAST = (
    "This is your last turn: {why}. Give the answer now, from what you have. Say plainly what is "
    "missing."
)


def opening(desk: Desk, task: str, hints: bool = True) -> list[dict]:
    """The task, your notes that fit it, and the services that look right. Saved once."""
    run, held = desk.run, desk.profile.memory

    def look() -> dict:
        # Private notes are looked for too, but only to say that they were held back.
        fitting = recall(
            run, task, types=held.types, origins=("you",), budget_tokens=ALL_THAT_FIT,
            for_model=False, reader=desk.profile.id,
        )  # fmt: skip
        notes = {"notes": []}
        if fitting.found:
            notes = choose(task, run.row["privacy"], fitting.found, held.tokens)
            notes["close"] = fitting.close
            with run.db.space(run.tenant_id) as conn:
                store.used(conn, run, [UUID(n["id"]) for n in notes["notes"]], "asked")
        fit, why = _fitting(desk, task) if hints else ([], {})
        first = next((f for f in fit if f["kind"] == "service"), None)
        more = [f["name"] for f in fit if f["kind"] == "service" and f is not first]
        return {
            **notes,
            "fits": fit,
            "fits_why": {f["name"]: why[f["name"]] for f in fit},
            "form": desk.finder.open(first["name"], 1, desk.profile, desk.most_told)
            if first else None,
            "forms": _forms(desk, more),
            "job": any(w.get("job") for w in why.values()),
        }  # fmt: skip

    saved = run.note(f"{desk.prefix}memory", "memory", "your notes", {}, look)["response"]
    # A correction is your word about the world and not a source, so a figure in it proves nothing.
    desk.notes = [n["note"] for n in saved["notes"] if n["kind"] == "user"]
    desk.from_notes = saved.get("text", "").removesuffix(task).removesuffix("Question\n").strip()
    desk.powers.notes += desk.from_notes
    blocks = [task, *_files(desk), *([desk.from_notes] if desk.from_notes else [])]
    if saved["fits"]:
        blocks.append("\n".join([MODEL_LIKES, *(_json(f) for f in saved["fits"])]))
    if saved.get("forms"):
        blocks.append(FOR_THE_JOB if saved.get("job", True) else FIELDS)
    blocks += [_json(form) for form in (saved["form"], *saved.get("forms", ())) if form]
    if desk.profile.asks:
        blocks.append(WITH_A_YES.format(", ".join(desk.profile.asks)))
    return [{"role": "user", "content": "\n\n".join(blocks)}]


def _fitting(desk: Desk, task: str) -> tuple[list[dict], dict[str, dict]]:
    """A ready job names what it needs. That comes first, and a search fills the rest."""
    mission = None if desk.prefix else missions.all_missions().get(job(desk))
    first = desk.finder.named([s.id for s in mission.services] if mission else (), desk.profile)
    found = desk.finder.look(task, desk.profile)
    more = [f for f in found.rows if f["name"] not in first.why]
    rows = [*first.rows, *more][: max(HINTS, len(first.rows))]
    return rows, found.why | first.why


def _forms(desk: Desk, names: list[str]) -> list[dict]:
    """So that an agent need not ask for each of them first. What is too long can be opened."""
    made, left = [], FORMS * desk.most_told
    for name in names:
        form = desk.finder.open(name, 1, desk.profile, desk.most_told)
        size = tokens(_json(form))
        if size <= left:
            made, left = [*made, form], left - size
    return made


def job(desk: Desk) -> str:
    return str(desk.run.row["input"].get("mission", ""))


def _files(desk: Desk) -> list[str]:
    return [attached.as_text(desk.files)] if desk.files else []


def asked(turn: int, why: str, actions: list[dict]) -> dict:
    """What a model wants to do. The ids come from the place, so they are the same every time."""
    return {
        "role": "assistant", "content": why,
        "tool_calls": [
            {"id": f"t{turn}c{n}", "type": "function",
             "function": {"name": a["name"], "arguments": a["arguments"]}}
            for n, a in enumerate(actions)
        ],
    }  # fmt: skip


def told(turn: int, place: int, found: dict) -> dict:
    return {"role": "tool", "tool_call_id": f"t{turn}c{place}", "content": _json(found)}


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def last_turn(talk: list[dict], why: str) -> list[dict]:
    return [*talk, {"role": "user", "content": LAST.format(why=why or "the calls are used up")}]


def without_views(talk: list[dict]) -> list[dict]:
    """For another model: what was found, without what the first one thought of it."""
    if talk[-1]["role"] == "assistant":
        talk = talk[:-1]
    return [{**m, "content": ""} if m["role"] == "assistant" else m for m in talk]


def fit(desk: Desk, turn: int, talk: list[dict], too_long: Callable[[list[dict]], bool]):
    """The conversation as it is, or its older turns as one page."""
    if not too_long(talk):
        return talk
    starts = [n for n, m in enumerate(talk) if m["role"] == "assistant"] or [len(talk)]
    page = _page(desk, turn)
    for start in [*starts[1:], len(talk)]:
        shorter = [{"role": "user", "content": page}, *talk[start:]]
        if not too_long(shorter):
            return shorter
    # The page alone is too long. The gateway will say so and the run pauses.
    return [{"role": "user", "content": page}]


def _page(desk: Desk, turn: int) -> str:
    def write() -> dict:
        moving = capsule.Moving(done=_done(desk), next_step="Go on from here, or give the answer")
        if desk.prefix:
            # The run's own capsule belongs to its main task.
            lines = "\n".join(f"- {d.what} [{d.ref}]" for d in moving.done)
            limits = "\n".join(f"- {t}" for t in desk.limits)
            return {"page": f"{desk.task}\n\nLimits\n{limits}\n\nDone so far\n{lines}"}
        page = capsule.as_text(capsule.compact(desk.run, moving))
        return {"page": "\n\n".join(b for b in (page, *_files(desk), desk.from_notes) if b)}

    key = f"{desk.prefix}page:{turn}"
    return desk.run.note(key, "memory", "run capsule", {}, write)["response"]["page"]


def _done(desk: Desk) -> tuple[capsule.Done, ...]:
    """Made by code from the record. Anything can be opened again by its reference."""
    made = [_line(kept) for kept in desk.results.values() if not kept.get("quiet")]
    if len(made) <= LINES_KEPT:
        return tuple(made)
    old = made[: len(made) - LINES_KEPT]
    first = f"{len(old)} earlier results, from {old[0].ref} to {old[-1].ref}. open shows each one"
    return (capsule.Done(what=first), *made[-LINES_KEPT:])


def _line(kept: dict) -> capsule.Done:
    said = kept["answer"]["headline"]
    if not kept["open"]:
        # Its own sentence is the first place after its figures (results.in_words).
        own, held = kept.get("own_facts", 0), len(kept["answer"]["facts"])
        says = f"it says {{{{{kept['ref']}.{own}}}}}, and " if own < held else ""
        said = f"{says}open {kept['ref']} shows its other slots"
    return capsule.Done(what=f"{kept['title']}: {said}"[:MOST_LINE], ref=kept["ref"])
