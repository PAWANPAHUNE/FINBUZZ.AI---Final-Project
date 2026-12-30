"""What went along to a model, what stayed here, and how full its window was."""

from __future__ import annotations

import re

from finbuzz.core.contracts import SourceRef
from finbuzz.files.store import is_file
from finbuzz.gym.talk import MODEL_LIKES
from finbuzz.harness import numbers
from finbuzz.memory.records import tokens
from finbuzz.services.registry import get
from finbuzz.services.words import many, show
from finbuzz.web.entered import entered
from finbuzz.web.story import places, said, titles
from finbuzz.web.story.record import Record, messages
from finbuzz.web.story.shape import (
    Context,
    File,
    Holdings,
    LeftOut,
    Note,
    Offered,
    Page,
    Part,
    Window,
)

NO_MODEL = "No AI took part, so nothing went to a model."
MADE_FROM = "They were made from figures that may not leave this Mac."
LONG = "Only the first rows of a long table go along."
OWNED = re.compile(r"holdings|portfolio|trades|trade journal|practice account|you own")
"""How services name what they read of a person's own things (ctx.own)."""
TOOLS = "\n\nYour tools\n"
SAW = {"figures": 2, "places": 1, "nothing": 0}


def of_run(rec: Record) -> Context:
    held = _entered(rec)
    if rec.blank or not rec.models:
        says = "" if rec.models or not rec.over else NO_MODEL
        return Context(says=says, entered=held, holdings=None if rec.blank else _holdings(rec),
                       window=_window(rec))  # fmt: skip
    made = Context(
        says="", window=_window(rec), parts=_parts(rec), entered=held, notes=_notes(rec),
        limits=list(rec.given.get("limits") or []) if rec.is_gym else None, files=_files(rec),
        holdings=_holdings(rec), offered=_offered(rec), left_out=_left_out(rec),
        pages=[Page(says="The older talk was replaced by one page, because the window was full.",
                    **p) for p in rec.pages],
    )  # fmt: skip
    return made.model_copy(update={"says": _says(made)})


def _says(made: Context) -> str:
    went = [
        many(len(some), one)
        for some, one in ((made.notes, "note"), (made.files, "file"), (made.limits, "limit"))
        if some
    ]  # fmt: skip
    if made.offered:
        went.append(f"what {many(len(made.offered), 'service')} can do")
    first = "Your words went to the model" + (f", with {said.joined(went, 4)}." if went else ".")
    own = made.holdings
    return f"{first} {own.says}" if own and own.used else first


def _entered(rec: Record) -> list[dict]:
    if rec.workflow:
        inputs = rec.workflow.inputs
        return [{"label": (inputs.get(k) or {}).get("title") or k.replace("_", " ").capitalize(),
                 "lines": [said.short(v)]}
                for k, v in rec.given.items() if v not in (None, "", [], {})]  # fmt: skip
    return entered(get(rec.run["ref"]), rec.given) if rec.is_service else []


def _window(rec: Record) -> list[Window] | None:
    return [
        Window(turn=s["key"], model=s["name"], used=s["input_tokens"],
               of=s["request"].get("window"))
        for s in rec.models
    ] or None  # fmt: skip


def _parts(rec: Record) -> list[Part]:
    """The last call of the leading agent, or of the service, cut into what it was made of."""
    mine = [s for s in rec.models if not places.is_helpers(s["key"])]
    step = (mine or rec.models)[-1]
    rules, _, tools = (step["request"].get("system") or "").partition(TOOLS)
    made = [("The rules and the role", rules), ("What it may do", tools)]
    talk = messages(step)
    if places.turn(step["key"]) or rec.run["kind"] == "ask":
        made += _opening(rec, step, str(talk[0].get("content") or "") if talk else "")
        made += _talk(talk[1:])
    else:
        made.append(("What it was to read", "\n".join(m.get("content") or "" for m in talk)))
    return [Part(what=what, about_tokens=tokens(text)) for what, text in made if text.strip()]


def _opening(rec: Record, step: dict, text: str) -> list[tuple[str, str]]:
    if any(p["turn"] == step["key"] for p in rec.pages):
        return [("One page on what was done before", text)]
    memory = _memory(rec)
    notes = str(memory.get("text") or "")
    task = str(rec.given.get("task") or rec.run["title"])
    first, likes, offered = text.partition(MODEL_LIKES)
    offered, _, limits = offered.partition("\n\nLimits\n")
    rest = first.removeprefix(task)
    of_notes = notes if notes.strip() and notes.strip() != task.strip() else ""
    only_files = rest if rec.given.get("files") and not of_notes else ""
    return [
        ("Your words", task), ("Your notes", of_notes and rest), ("Your files", only_files),
        ("Services and methods that fit", likes + offered), ("Your limits", limits),
    ]  # fmt: skip


def _talk(rest: list[dict]) -> list[tuple[str, str]]:
    by = {"assistant": "What it said and chose before", "tool": "What the steps brought",
          "user": "What Finbuzz asked it to correct or to end"}  # fmt: skip
    return [
        (what, "\n".join(f"{m.get('content') or ''}{m.get('tool_calls') or ''}"
                         for m in rest if m["role"] == role))
        for role, what in by.items()
    ]  # fmt: skip


def _memory(rec: Record) -> dict:
    return next((s["response"] for s in rec.steps if s["name"] == "your notes"
                 and s["kind"] == "memory" and not places.is_helpers(s["key"])), {})  # fmt: skip


def _looks_for_notes(rec: Record) -> bool:
    return any(s["name"] == "your notes" for s in rec.steps)


def _notes(rec: Record) -> list[Note] | None:
    """A question without a note that fits saves no step, so there nobody can tell the two."""
    if not _looks_for_notes(rec):
        return None
    return [
        Note(id=n["id"], kind=n["kind"], text=n["note"]) for n in _memory(rec).get("notes") or ()
    ]


def _offered(rec: Record) -> list[Offered] | None:
    if not _looks_for_notes(rec) or not rec.is_gym:
        return None
    held = _memory(rec)
    why = held.get("fits_why") or {}
    return [
        Offered(id=f["name"], kind=f["kind"], why=said.why(why[f["name"]]) if why else None,
                title=titles.service(f["name"]) if f["kind"] == "service"
                else f["name"].replace("-", " ").capitalize())
        for f in held.get("fits") or ()
    ]  # fmt: skip


def _left_out(rec: Record) -> list[LeftOut]:
    made = [
        LeftOut(what=f"Your note “{n['title']}”" if n.get("title") else "A note of yours",
                why=said.short(n["why"][:1].upper() + n["why"][1:]) + ".")
        for n in _memory(rec).get("left_out") or ()
    ]  # fmt: skip
    for (_, ref), kept in rec.results.items():
        title = f"“{kept.held['title']}” [{ref}]"
        if not kept.is_open:
            names = sorted({titles.provider(s["provider"]) for s in kept.held["sources"]
                            if not s["rights"].get("ai_process")})  # fmt: skip
            why = f"The terms of {said.joined(names)} do not let a hosted model read them."
            made.append(LeftOut(what=f"The figures of {title}", why=why if names else MADE_FROM))
            continue
        for table in kept.held["told"].get("tables") or ():
            if more := table.get("more_rows"):
                what = f"{many(more, 'more row')} of “{table['title']}” in {title}"
                made.append(LeftOut(what=what, why=LONG))
    return made


def _files(rec: Record) -> list[File] | None:
    listed = [f for s in rec.steps if s["name"] == "your files"
              for f in s["response"].get("files") or ()]  # fmt: skip
    if not listed:
        return [] if rec.is_gym else None
    read = {s["dataset"] for step in rec.steps for s in step["response"].get("read") or ()}
    return [
        File(id=f["id"], kind=f["kind"], name=rec.file_names.get(f["id"]),
             model_saw="figures" if any(f["id"][:8] in name for name in read) else "nothing")
        for f in listed
    ]  # fmt: skip


def _holdings(rec: Record) -> Holdings:
    """What you own, read by a service of this run, and how much of it a model was shown."""
    turns, saw = [], "nothing"
    for step in rec.steps:
        is_read = places.step(step["key"]) == "holdings"
        if is_read or any(_is_owned(s) for s in step["response"].get("sources") or ()):
            turns.append(step["key"])
    for kept in rec.results.values():
        if any(_is_owned(s) for s in kept.held["sources"]):
            turns.append(kept.turn)
            mine = "figures" if kept.is_open else \
                "nothing" if kept.held.get("quiet") else "places"  # fmt: skip
            saw = max(saw, mine, key=SAW.__getitem__)
    result = rec.run["result"] or {}
    if rec.is_service and any(_is_owned(s) for s in result.get("sources") or ()):
        turns.append(places.ROOT)
        saw = _explained(rec)
    turns = list(dict.fromkeys(turns))
    if not turns:
        return Holdings(used=False, model_saw="nothing", says="Nothing you own was read for this.")
    says = {
        "figures": "What you own was read, and the model saw figures of it.",
        "places": "What you own was read. The model saw where a figure stands, and no figure.",
        "nothing": "What you own was read, and no figure of it went to a model.",
    }[saw]  # fmt: skip
    return Holdings(used=True, model_saw=saw, turns=turns, says=says)


def _is_owned(source: dict) -> bool:
    own = source["provider"] == "you" and bool(OWNED.search(source["dataset"]))
    return own and not is_file(SourceRef.model_validate(source))


def _explained(rec: Record) -> str:
    """What a service gave to a model is compared with its answer: is a figure of it in there?"""
    if not rec.models:
        return "nothing"
    given = " ".join(str(m.get("content") or "") for s in rec.models for m in messages(s))
    rows = [r for t in rec.payload.get("tables") or () for r in t["rows"]]
    mine = [f["value"] for f in rec.payload.get("facts") or ()] + [c for r in rows for c in r]
    known = [n for v in mine if isinstance(v, int | float) for n in numbers.find(show(v))]
    said_ = [n for n in numbers.find(given) if not (n.plain and abs(n.value) <= numbers.SMALL)]
    if any(numbers.same(n, k) for n in said_ for k in known):
        return "figures"
    return "places" if "{{" in given else "nothing"
