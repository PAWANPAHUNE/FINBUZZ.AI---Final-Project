"""Your skill library: look, compare, bring a package in, take one out."""

from __future__ import annotations

import base64
import binascii
import os
import tempfile
from pathlib import Path

from pydantic import Field

from finbuzz.memory.places import places
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.studio.common import SERVICE, library, only_you, original, seen
from finbuzz.skills import package, store
from finbuzz.skills.package import BadPackage, Package
from finbuzz.skills.store import BadSkill
from finbuzz.upstream import source

SHOWN = 40_000
BY_HAND = "You can upload a .skill file on the Skills page"
NO_FILE = f"These letters are not a .skill file. {BY_HAND}"
NEXT = "It waits in quarantine. Read it on the Skills page and release it there, or refuse it."


class SkillsInput(Given):
    only_mine: bool = Field(False, description="Leave out the 81 originals")


@capability(
    id="studio.skills", service=SERVICE, title="Your skills",
    does="Lists all written methods with version and state: the originals, yours, and those in "
    "quarantine",
    private=True,
)  # fmt: skip
def skills(ctx: Context, given: SkillsInput) -> Answer:
    ctx.own("your skills")
    with ctx.space() as conn:
        mine = store.newest(conn)
    tables = [
        Table(
            title="Yours", columns=["Name", "Version", "State", "In use", "Warnings", "Line"],
            rows=[[r["name"], r["version"], r["state"], "yes" if r["in_use"] else "",
                   len(r["warnings"]), r["line"]] for r in seen(ctx, mine)],
        )
    ]  # fmt: skip
    held = library(ctx)
    if not given.only_mine:
        original(ctx)
        tables.append(
            Table(
                title="Originals", columns=["Name", "Version", "Line"],
                rows=[[n, held.read(n).version, held.lines()[n]] for n in source.names()],
            )
        )  # fmt: skip
    waiting = sum(r["state"] == "quarantine" for r in mine)
    return Answer(
        headline=f"{len(held.lines())} skills can be used, {waiting} wait in quarantine.",
        facts=[Fact(label="Usable", value=len(held.lines())),
               Fact(label="In quarantine", value=waiting)],
        tables=[t for t in tables if t.rows], output_class="data",
    )  # fmt: skip


class NameInput(Given):
    name: str = Field(max_length=64, description="Name of the skill, such as position-sizer")


@capability(
    id="studio.skill", service=SERVICE, title="Look at a skill",
    does="Which version of a method is in use and every version, with the way to its text and to "
    "what is changed for India",
    private=True, example={"name": "position-sizer"},
)  # fmt: skip
def skill(ctx: Context, given: NameInput) -> Answer:
    held = library(ctx).read(given.name)
    with ctx.space() as conn:
        rows = seen(ctx, store.versions(conn, given.name))
    if held is None and not rows:
        raise CannotDo("There is no skill with this name", "no_skill")
    if given.name in source.names():
        original(ctx)
    if rows or given.name not in source.names():
        ctx.own("your skills")
    shown = held.text if held else rows[0]["body"]
    tables = [Table(
        title="Your versions", columns=["Version", "State", "In use", "Fingerprint", "Warnings"],
        rows=[[r["version"], r["state"], "yes" if r["in_use"] else "", r["hash"][:12],
               "; ".join(r["warnings"])] for r in rows],
    )] if rows else []  # fmt: skip
    return Answer(
        headline=f"{given.name}, {held.version if held else 'not released'}.",
        facts=[
            Fact(
                label="Skill",
                value=given.name,
                how="Its page has the whole text and what is changed for India",
            ),
            Fact(label="In use", value=held.version if held else "nothing"),
            Fact(label="Length", value=len(shown), unit="characters"),
        ],
        tables=tables,
        notes=["The text is information. It gives no agent any right."],
        data={"text": shown[:SHOWN], "difference": held.difference()[:SHOWN] if held else ""},
        output_class="data",
    )


def _example() -> str:
    text = (
        "---\nname: note-taking\ndescription: Use when a short note is to be written.\n---\n"
        "Write the date first, then one fact in each line, each with its source.\n"
    )
    return base64.b64encode(package.write(Package("note-taking", text))).decode()


class ImportInput(Given):
    package: str = Field(
        max_length=package.MOST_BYTES * 2,
        description="The .skill file as base64 letters, for programs. A person uploads the "
        "file on the Skills page",
    )


@capability(
    id="studio.import_skill", service=SERVICE, title="Bring a skill in",
    does="Reads a .skill file into quarantine and lists what to look at. Nothing in it runs",
    writes=True, private=True, items=("X-PF-06",), example={"package": _example()},
)  # fmt: skip
def import_skill(ctx: Context, given: ImportInput) -> Answer:
    ctx.own("a skill you brought in")
    try:
        content = base64.b64decode(given.package, validate=True)
    except binascii.Error:
        raise CannotDo(NO_FILE, "bad_skill") from None
    try:
        row = bring_in(ctx.run.db, ctx.run.tenant_id, content, ctx.run.id)
    except (BadPackage, BadSkill) as problem:
        raise CannotDo(f"This skill was not taken in: {problem}. {BY_HAND}", "bad_skill") from None
    return _kept(ctx, row)


def bring_in(db, tenant_id, content: bytes, run_id=None) -> dict:
    """Raises BadPackage or BadSkill."""
    made = package.read(content)
    if made.name in source.names() and made == package.original(made.name):
        raise BadSkill("this is an original, and you have it already")
    return store.add(
        db, tenant_id, made.name, made.line, made.text, "imported", made.files, run_id
    )  # fmt: skip


def _kept(ctx: Context, row: dict) -> Answer:
    # A warning names files and hosts of the skill, so it is a stranger's text as well.
    look = [f"Look at this: {w}." for w in row["warnings"]] if only_you(ctx) else []
    return Answer(
        headline=f"{row['name']}, version {row['version']}, is in quarantine.",
        facts=[Fact(label="Fingerprint", value=row["hash"][:12]),
               Fact(label="Warnings", value=len(row["warnings"]))],
        notes=[*look, NEXT],
        data={"name": row["name"], "version": row["version"], "hash": row["hash"]},
        output_class="data",
    )  # fmt: skip


@capability(
    id="studio.export_skill", service=SERVICE, title="Save a skill as a file",
    does="Writes a method into one .skill file that other programs can read",
    writes=True, private=True, items=("X-PF-06",), example={"name": "position-sizer"},
)  # fmt: skip
def export_skill(ctx: Context, given: NameInput) -> Answer:
    held = library(ctx).read(given.name)
    if held is None:
        raise CannotDo("There is no released skill with this name", "no_skill")
    if held.origin == "original":
        original(ctx)
        made, note = package.original(given.name), "The part for India is not in the file."
    else:
        ctx.own("your skills")
        made, note = as_package(held.name, held.line, held.body, held.files), ""
    file = _save(ctx, f"{given.name}.skill", package.write(made))
    return Answer(
        headline="The skill is saved as a file.",
        facts=[Fact(label="File", value=str(file)),
               Fact(label="Files in it", value=len(made.files) + 1)],
        notes=[note] if note else [], output_class="data",
    )  # fmt: skip


def as_package(name: str, line: str, body: str, files) -> Package:
    front = (
        ""
        if body.startswith("---\n")
        else f"---\nname: {name}\ndescription: {_quoted(line)}\n---\n\n"
    )
    return Package(name, front + body, files)


def _quoted(line: str) -> str:
    import json

    return json.dumps(line, ensure_ascii=False)


def _save(ctx: Context, name: str, content: bytes) -> Path:
    folder = places().exports / str(ctx.run.tenant_id) / "skills"
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    handle, part = tempfile.mkstemp(dir=folder, prefix="writing-")
    with os.fdopen(handle, "wb") as out:
        out.write(content)
    os.replace(part, folder / name)
    return folder / name
