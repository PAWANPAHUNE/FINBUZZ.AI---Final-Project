"""A strategy as a file for yourself: out with its digest, in only when the digest still fits.

The digest finds a figure that was changed by a slip or on the way. It is no signature: whoever
changes a file on purpose can work out a new one. Giving strategies to other people is not here.
"""

from __future__ import annotations

import re
from typing import Self
from uuid import UUID

from pydantic import Field, model_validator

from finbuzz.core.identity import User
from finbuzz.files import kinds
from finbuzz.files import store as files
from finbuzz.quant import spec
from finbuzz.services import rights
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.strategy import saved, shown
from finbuzz.services.words import signs

ITEMS = ("X-PF-02",)
_DIGEST = re.compile(r"#\s*digest\b\s*:?\s*(.*)", re.IGNORECASE)
_NAME = re.compile(r"#\s*name\s*:\s*(.+)", re.IGNORECASE)
_WHOLE = re.compile(r"[0-9a-f]{64}")


def with_digest(name: str, version: int, strategy: spec.Strategy) -> str:
    return (
        "# Finbuzz strategy file. To take it in: Import a strategy.\n"
        f"# name: {signs(name)}\n# version: {version}\n# digest: {spec.digest(strategy)}\n"
        f"{spec.write(strategy)}"
    )


@capability(
    id="strategy.export", title="Export a strategy",
    does="Writes a saved strategy into a file with a digest, which shows later whether the rules "
         "in it were changed",
    items=ITEMS, example={"name": "Dips in a rise"}, **saved.ABOUT,
)  # fmt: skip
def export(ctx: Context, given: saved.ShowInput) -> Answer:
    row, strategy, _ = saved.one(ctx, given.name, given.version)
    text = with_digest(row["name"], row["version"], strategy)
    file = ctx.step("file", lambda: {"id": _keep(ctx, row, text)})["id"]
    return Answer(
        headline=f"{row['name']}, version {row['version']}, is in a file.",
        facts=[Fact(label="Version", value=row["version"])],
        tables=[Table(title="File", columns=["What", "Address"],
                      rows=[["The strategy with its digest", f"/files/{file}"]]),
                shown.rules(strategy)],
        files=[file],
        notes=["The import refuses the file when a rule or a figure in it was changed. The digest "
               "is no signature: it does not prove who wrote the file."],
        data={"file": file, "strategy": shown.as_text(strategy), "name": row["name"],
              "version": row["version"], "digest": row["digest"]},
        market=strategy.market,
    )  # fmt: skip


def _keep(ctx: Context, row: dict, text: str) -> str:
    """Saved once. A run that goes on after a stop finds the file that it already saved."""
    name = files.clean_name(f"{ctx.prefix.replace(':', '-')}{row['spec']['id']}-"
                            f"v{row['version']}.yaml")  # fmt: skip
    with ctx.space() as conn:
        old = conn.execute(
            "SELECT id FROM files WHERE run_id = %s AND name = %s LIMIT 1", (ctx.run.id, name)
        ).fetchone()
    if old:
        return str(old["id"])
    owner = User(ctx.user_id, ctx.tenant_id, "", ctx.user_class)
    try:
        return str(files.save(ctx.db, owner, name, text.encode(), run_id=ctx.run.id,
                              made_from=rights.saved(ctx.sources.values())).id)  # fmt: skip
    except kinds.Refused as full:
        raise CannotDo(str(full), "no_room") from None


class ImportInput(Given):
    file: UUID | None = Field(
        None, json_schema_extra={"widget": "file"}, description="A strategy file you added"
    )
    text: str = Field(
        "", max_length=spec.MOST_TEXT + 1000, json_schema_extra={"widget": "long"},
        description="Or the whole text of the file, with the lines that begin with #",
    )  # fmt: skip
    name: str = Field(
        "", max_length=shown.MOST_NAME,
        description="The name to save it under. Left empty, the name in the file",
    )  # fmt: skip
    note: str = Field("", max_length=2000, description="Where it comes from")

    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.file is None) == (not self.text):
            raise ValueError("give a file or its text, one of the two")
        return self


@capability(
    id="strategy.import", title="Import a strategy",
    does="Saves a strategy from an exported file, after checking that nothing in its rules was "
         "changed since",
    items=ITEMS, writes=True, keeps_rights=True,
    example={"text": shown.EXAMPLE, "name": "Dips in a rise"}, **saved.ABOUT,
)  # fmt: skip
def import_(ctx: Context, given: ImportInput) -> Answer:
    text = _text(ctx, given)
    digest, named = _head(text)
    try:
        strategy = shown.read(_without_head(text))
    except CannotDo as bad:
        # Only rules that can be used are ever exported, so somebody changed these.
        raise (_was_changed(f" As they are now, {bad.reason}.") if digest else bad) from None
    if digest and digest != spec.digest(strategy):
        raise _was_changed()
    name = given.name or named or strategy.title
    made = saved.keep(ctx, name, strategy, given.note, "import")
    checked, said = "The digest fits: no rule in it was changed since the export.", made.headline
    if not digest:
        checked = "This file has no digest, so nobody can tell whether it was changed. Read its "\
                  "sentences."  # fmt: skip
        said += " It could not be checked for changes."
    return made.model_copy(
        update={
            "headline": said, "notes": [checked, *made.notes],
            "data": {**made.data, "digest_fits": bool(digest)},
        }
    )  # fmt: skip


def _was_changed(more: str = "") -> CannotDo:
    return CannotDo(
        "this file was changed after it was exported: its digest does not fit its rules. Nothing "
        f"was saved.{more} If you changed it yourself, take out the line with the digest, check "
        "the rules and save them", "changed",
    )  # fmt: skip


def _text(ctx: Context, given: ImportInput) -> str:
    if given.file is None:
        ctx.own("the file you entered")
        return given.text
    try:
        held = files.read(ctx.db, ctx.tenant_id, given.file)
    except files.NoFile as error:
        raise CannotDo(str(error), "no_file") from None
    ctx.source(files.source(held.about))
    text = None if held.about.kind in ("pdf", "xlsx", "image") else kinds.as_text(held.content)
    if text is None:
        raise CannotDo("this is no strategy file: it holds no plain text", "unreadable")
    if len(text) > spec.MOST_TEXT + 1000:
        raise CannotDo("this is no strategy file: it is too long for one", "unreadable")
    return text


def _without_head(text: str) -> str:
    """Our own lines are no part of the rules, and do not count for the size of a file."""
    lines = text.lstrip("\ufeff").splitlines(keepends=True)
    first = next((n for n, line in enumerate(lines) if not line.startswith("#")), len(lines))
    return "".join(lines[first:])


def _head(text: str) -> tuple[str, str]:
    """The digest and the name in the lines that begin with #, wherever they stand: a line put
    before them must not hide them. A digest that is damaged or there twice is refused."""
    digests, name = [], ""
    for line in text.splitlines():
        line = line.strip(" \t\ufeff")
        if hit := _DIGEST.fullmatch(line):
            digests.append(hit[1].strip().lower())
        elif not name and (hit := _NAME.fullmatch(line)):
            name = hit[1].strip()
    if len(digests) > 1 or (digests and not _WHOLE.fullmatch(digests[0])):
        raise CannotDo("the digest in this file is damaged, so nobody can tell whether the rules "
                       "were changed. Nothing was saved", "changed")  # fmt: skip
    return (digests[0] if digests else ""), name
