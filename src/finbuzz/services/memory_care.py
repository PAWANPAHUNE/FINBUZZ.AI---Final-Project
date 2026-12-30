"""Looks after memory: links, export, Obsidian, tidying and the measure of its search."""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from typing import Literal

from pydantic import Field

from finbuzz.memory import Entity, Link, export, graph, outlet, quality, store, sync, upkeep
from finbuzz.memory.places import places
from finbuzz.memory.records import EntityKind
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.memory import (
    KIND,
    MOST_ROWS,
    NOTE,
    SERVICE,
    by_person,
    in_plain_words,
    keep_private,
    pairs_table,
)

Kind = Literal["fact", "goal, limit or preference", "lesson", "way of working", "event",
               "true for a time", "copied text"]  # fmt: skip


def _day(day: date | None) -> str:
    return day.isoformat() if day else ""


class LinkInput(Given):
    first: str = Field(min_length=2, max_length=200, description="A name, such as a person")
    first_kind: EntityKind = Field("person", description="What the first name is")
    relation: str = Field(
        min_length=2, max_length=60, description="How it relates: promoter of, manages, holds"
    )
    second: str = Field(min_length=2, max_length=200, description="The other name")
    second_kind: EntityKind = Field("company", description="What the second name is")
    true_from: date | None = Field(None, description="Since when, if you know")
    true_to: date | None = Field(None, description="Until when, if it ended")
    published_on: date | None = Field(None, description="The day this became public")


@capability(
    id="memory.link", service=SERVICE, title="Link two names",
    does="Saves how a person, company, fund, sector, event or idea relates to another, with dates",
    example={"first": "A. Promoter", "relation": "promoter of", "second": "Example Mills"},
    writes=True, private=True,
)  # fmt: skip
@in_plain_words
def link(ctx: Context, given: LinkInput) -> Answer:
    first, second = Entity(given.first_kind, given.first), Entity(given.second_kind, given.second)
    if first == second:
        raise CannotDo("A name cannot be linked to itself")
    note = store.remember(
        ctx, "temporal", f"{given.first} {given.relation} {given.second}",
        origin="you" if by_person(ctx) else "model", links=[Link(first, given.relation, second)],
        true_from=given.true_from, true_to=given.true_to, published_on=given.published_on,
        key=f"link:{ctx.run.id}:{hashlib.sha256(given.model_dump_json().encode()).hexdigest()}",
    )  # fmt: skip
    ctx.own("your note")
    return Answer(
        headline="Linked.",
        facts=[Fact(label="Note", value=str(note.id)[:8], how="The note that holds this link")],
        data={"id": str(note.id)}, output_class="data",
    )  # fmt: skip


class MapInput(Given):
    name: str = Field("", max_length=200, description="Start from this name. Empty: everything")
    known_on: date | None = Field(None, description="As known on this day. Empty: today")
    steps: int = Field(2, ge=1, le=4, description="How many links away from the name")


@capability(
    id="memory.map", service=SERVICE, title="Relationships",
    does="How people, companies, funds and events in your notes hang together, with dates",
    example={"name": ""}, private=True,
    # Until then it also held names that only a document brought.
    remade=datetime(2026, 12, 30, 5, 40, tzinfo=UTC),
)  # fmt: skip
@in_plain_words
def relationships(ctx: Context, given: MapInput) -> Answer:
    # A prospectus names people whom the person never wrote about. They come only when asked for.
    held = graph.around(ctx, given.name, known_on=given.known_on, steps=given.steps,
                        from_notes=not given.name)  # fmt: skip
    names = {e["id"]: e["name"] for e in held["entities"]}
    if not held["links"]:
        raise CannotDo("There are no links yet for this. Add one with Link two names", "empty")
    keep_private(ctx, "links in your notes")
    links = held["links"]
    return Answer(
        headline=f"{len(names)} names and {len(links)} links.",
        facts=[Fact(label="Names", value=len(names)), Fact(label="Links", value=len(links))],
        tables=[
            Table(
                title="Links", columns=["From", "How", "To", "Since", "Until", "Shown by"],
                rows=[
                    [names[x["from_id"]], x["relation"], names[x["to_id"]], x["true_from"],
                     x["true_to"], str(x["memory_id"] or x["document_id"])[:8]]
                    for x in links[:MOST_ROWS]
                ],
            )
        ],
        data={
            "nodes": [{"id": str(e["id"]), "name": e["name"], "kind": e["kind"]}
                      for e in held["entities"]],
            "links": [{"from": str(x["from_id"]), "to": str(x["to_id"]), "how": x["relation"],
                       "since": _day(x["true_from"]), "until": _day(x["true_to"])} for x in links],
        },
        output_class="data",
    )  # fmt: skip


class Nothing(Given):
    pass


@capability(
    id="memory.export", service=SERVICE, title="Export memory",
    does="Writes your notes and texts into one JSON file on this computer. What may name your own "
    "money, and all else you did not let through, stays out",
    writes=True, private=True,
)  # fmt: skip
def export_all(ctx: Context, given: Nothing) -> Answer:
    file, counts = export.write(ctx)
    keep_private(ctx, "all your notes")
    return Answer(
        headline="Your notes and texts are saved in one file.",
        facts=[Fact(label="File", value=str(file)),
               Fact(label="Notes", value=counts["notes"]),
               Fact(label="Saved texts", value=counts["sources"]),
               Fact(label="Held back as private", value=counts["held_back"],
                    how="You have not let them through, or not what they were made from"),
               Fact(label="Earlier wordings held back", value=counts["held_wordings"])],
        notes=["To open its folder in Finder, choose Go, then Go to Folder, and paste the path.",
               "This is not a full backup: what was held back is only in Finbuzz's database. Use "
               "This may go to Obsidian for a note that may be in this file.",
               "The file has no password, so keep it safe.",
               "Deleting a note later also takes it out of this file, but not out of copies."],
        data={"counts": counts}, output_class="data",
    )  # fmt: skip


@capability(
    id="memory.sync", service=SERVICE, title="Sync with Obsidian",
    does="Writes notes into your Obsidian folder and lists what you changed there",
    writes=True, private=True,
)  # fmt: skip
@in_plain_words
def sync_notes(ctx: Context, given: Nothing) -> Answer:
    if ctx.user_class != "founder":
        # There is one folder on this computer, and it is the founder's.
        raise CannotDo("Only the owner of this computer can use the Obsidian folder", "not_yours")
    done = sync.sync(ctx)
    waiting = sync.waiting(ctx)
    keep_private(ctx, "your notes")
    notes = ["Notes with holdings, account numbers or keys are never written there."]
    if done.held_back:
        notes.append(
            "By themselves only plain rules, explained terms and public facts with a source go "
            "there. For the others use This may go to Obsidian: for some notes by their ids, or "
            "once for a whole kind."
        )
    if done.taken_back:
        notes.append("You undid some changes in the files, so they no longer wait. See them below.")
    for file, lines in done.lines_gone.items():
        notes.append(
            f"{file} was taken out as private. Your {len(lines)} lines at its top wait for your "
            "choice."
        )
    return Answer(
        headline=f"{len(waiting)} changes wait for your choice." if waiting else "All in step.",
        facts=[
            Fact(label="Folder", value=str(places().obsidian)),
            Fact(label="Written", value=done.written), Fact(label="Unchanged", value=done.same),
            Fact(label="Held back as private", value=done.held_back),
            Fact(label="Files left alone", value=len(done.skipped)),
            Fact(label="Waiting for your choice", value=len(waiting)),
        ],
        tables=[t for t in (_changes(waiting), *_left(done)) if t.rows], notes=notes,
        output_class="data", data={"waiting": [str(w["id"]) for w in waiting]},
    )  # fmt: skip


def _changes(waiting: list[dict]) -> Table:
    return Table(
        title="Changed in Obsidian", columns=["What", "Yours", "In Finbuzz now", "File", "Change"],
        rows=[
            [_what(w), w["text"], w["now_text"], w["file"], str(w["id"])[:8]]
            for w in waiting[:MOST_ROWS]
        ],
    )  # fmt: skip


def _what(change: dict) -> str:
    said = {"new": "new file", "edited": "edited", "removed": "file removed",
            "lines": "your lines from a file that had to go"}[change["kind"]]  # fmt: skip
    if change["both"]:
        said = "both sides changed"
    return f"{said}, an earlier wording" if change["earlier"] else said


def _left(done: sync.Report) -> list[Table]:
    return [
        Table(title="Files left alone", columns=["File", "Why"],
              rows=[[file, why] for file, why in list(done.skipped.items())[:MOST_ROWS]]),
        Table(title="Held back from Obsidian", columns=["Text", "Why", "Note"],
              rows=[[title, why, str(id)[:8]] for id, title, why in done.held[:MOST_ROWS]]),
        Table(title="Changes you undid in the file", columns=["File", "What it said"],
              rows=[[c["file"], c["text"]] for c in done.taken_back[:MOST_ROWS]]),
    ]  # fmt: skip


OPENED = (
    "Every note of this kind goes now, except what Finbuzz recognises as private. It misses many "
    "wordings, so open a kind only if you write nothing about your own money in it."
)


class MayGoInput(Given):
    notes: list[str] = Field(
        [], max_length=MOST_ROWS, description="First characters of each id, one on each line, as "
        "Sync or Find in memory shows them",
    )  # fmt: skip
    what: Literal["notes", "copied texts"] = Field("notes", description="What the ids belong to")
    kind: Kind | None = Field(
        None,
        description="A whole kind, now and later. Finbuzz then stops only what it recognises as "
        "private, and it misses many wordings",
    )
    may_go: bool = Field(True, description="Untick to hold them back again")


@capability(
    id="memory.may_go", service=SERVICE, title="This may go to Obsidian",
    does="Lets notes as they read now, or whole kinds of notes, into Obsidian and into exports",
    example={"notes": ["a1b2c3d4"]}, writes=True, private=True,
)  # fmt: skip
@in_plain_words
def may_go(ctx: Context, given: MayGoInput) -> Answer:
    if not by_person(ctx):
        raise CannotDo("Only you can decide this", "memory:not_you")
    if not given.notes and not given.kind:
        raise CannotDo("Name a note or a kind of notes")
    table = "memories" if given.what == "notes" else "documents"
    ids = [store.find_id(ctx, start, table) for start in given.notes if start.strip()]
    for one in ids:
        let = sync.let_through if table == "memories" else outlet.let_text
        let(ctx, one, go=given.may_go)
    kinds = [KIND.get(given.kind, given.kind)] if given.kind else []
    outlet.let_kinds(ctx, kinds, go=given.may_go)
    ctx.own("your choice")
    opened = [OPENED] if kinds and given.may_go else []
    return Answer(
        headline="They go there with the next sync." if given.may_go else "They stay in Finbuzz.",
        facts=[Fact(label="Notes or texts", value=len(ids)), Fact(label="Kinds", value=len(kinds))],
        notes=[*opened, "Notes marked as holdings, and account numbers or keys, never go.",
               "If you change a note later, Finbuzz looks at the new wording again.",
               "Copied texts go into exports only."],
        output_class="data",
    )  # fmt: skip


class DecideInput(Given):
    change: str = Field(
        min_length=6, max_length=36, description="First characters of the change, as Sync shows it"
    )
    choice: Literal["use mine", "keep Finbuzz's", "keep both"] = Field(
        description="use mine: your text becomes the note, or a removed note is deleted"
    )


@capability(
    id="memory.decide", service=SERVICE, title="Choose for an Obsidian change",
    does="Takes over what you changed in Obsidian, keeps the note as it is, or keeps both",
    example={"change": "a1b2c3d4", "choice": "keep both"},
    writes=True, private=True,
)  # fmt: skip
@in_plain_words
def decide(ctx: Context, given: DecideInput) -> Answer:
    if ctx.user_class != "founder" or not by_person(ctx):
        raise CannotDo("Only the owner of this computer can choose here", "not_yours")
    choices: dict[str, sync.Choice] = {
        "use mine": "use_mine", "keep Finbuzz's": "keep_finbuzz", "keep both": "keep_both",
    }  # fmt: skip

    def act() -> dict:
        change = store.find_id(ctx, given.change, "vault_changes")
        return {"said": sync.decide(ctx, change, choices[given.choice])}

    said = ctx.step("decide", act)
    keep_private(ctx, "your notes")
    return Answer(headline=said["said"], output_class="data")


MORE_PAIRS = "There are more pairs than these. Settle some and tidy again to see the others."


@capability(
    id="memory.tidy", service=SERVICE, title="Tidy memory",
    does="Joins exact repeats and lists notes that contradict each other",
    writes=True, private=True, slow=True,
)  # fmt: skip
@in_plain_words
def tidy(ctx: Context, given: Nothing) -> Answer:
    done = upkeep.tidy(ctx)
    keep_private(ctx, "your notes")
    pairs = upkeep.pairs(ctx)
    return Answer(
        headline=f"{len(pairs)} pairs of notes need your eye." if pairs else "Nothing to settle.",
        facts=[
            Fact(label="Repeats joined", value=done.merged),
            Fact(label="Pairs to look at", value=len(pairs)),
            Fact(label="Finished scratch notes deleted", value=done.finished),
            Fact(label="Texts read by the search model", value=done.vectors),
        ],
        tables=[pairs_table(pairs)] if pairs else [],
        notes=["Only notes with the same words, figures and dates are joined. "
               "Settle a pair by correcting or deleting one, or say that both are right.",
               *([MORE_PAIRS] if done.more else [])],
        output_class="data",
    )  # fmt: skip


class PairInput(Given):
    first: str = Field(min_length=6, max_length=36, description=NOTE)
    second: str = Field(min_length=6, max_length=36, description="The same for the other note")


@capability(
    id="memory.both_right", service=SERVICE, title="Both notes are right",
    does="Says that two notes do not contradict each other, so the pair is not shown again",
    example={"first": "a1b2c3d4", "second": "e5f6a7b8"},
    writes=True, private=True,
)  # fmt: skip
@in_plain_words
def both_right(ctx: Context, given: PairInput) -> Answer:
    upkeep.both_right(ctx, store.find_id(ctx, given.first), store.find_id(ctx, given.second))
    ctx.own("your choice")
    return Answer(headline="Both stay. This pair is not shown again.", output_class="data")


class QualityInput(Given):
    notes: int = Field(
        60, ge=60, le=quality.MOST_NOTES,
        description="How many made-up notes to search among. 1,000 takes up to a minute",
    )  # fmt: skip


@capability(
    id="memory.quality", service=SERVICE, title="Search quality",
    does="Measures how often the search finds the right note, on made-up notes and questions",
    example={"notes": 60}, slow=True,
)  # fmt: skip
def measure(ctx: Context, given: QualityInput) -> Answer:
    made = quality.measure(ctx, among=given.notes)
    ctx.own("made-up test questions that come with Finbuzz")
    whole = {s.method: s for s in made.scores if s.kind == "all"}
    best = whole[quality.ALL]
    right, asked = made.quiet[quality.ALL]
    wrong, answered = made.doubted[quality.ALL]
    return Answer(
        headline=f"The right note is among the first five for {best.top:.0%} of "
        f"{best.asked} questions.",
        facts=[
            Fact(label="Right note among the first five", value=round(100 * best.top, 1), unit="%"),
            Fact(label="Mean of one divided by its place", value=round(best.mrr, 3)),
            Fact(label="Says so when no note answers", value=f"{right} of {asked}"),
            Fact(label="Says so although a note does", value=f"{wrong} of {answered}"),
            Fact(label="Notes searched", value=made.held),
        ],
        tables=[
            Table(
                title="Each search alone and all together",
                columns=["Search", "Questions", "Asked", "In the first five", "Mean of 1/place"],
                units=["", "", "", "%", ""],
                rows=[[s.method, s.kind, s.asked, round(100 * s.top, 1), round(s.mrr, 3)]
                      for s in made.scores],
            )
        ],
        notes=[*made.notes,
               "All three searches together are not clearly better than meaning alone. Finbuzz "
               "keeps them together for links, for exact names and for when the model is missing.",
               "The notes and questions are made up, and the set is small: one question more or "
               "less proves nothing. Your own notes are neither used nor changed."],
        output_class="data",
    )  # fmt: skip
