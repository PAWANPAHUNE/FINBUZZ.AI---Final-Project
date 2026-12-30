"""Makes a report with its proof file from a saved run."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid5

import psycopg
from pydantic import Field

from finbuzz.core.identity import User
from finbuzz.files import kinds, store
from finbuzz.services import rights
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Limits, Table, capability
from finbuzz.services.reports import content, evidence, found, letters, page, pdf, words
from finbuzz.services.reports.hindi import English, Hindi, stay_english
from finbuzz.services.reports.verify import canonical, check

SERVICE = "Reports & Evidence"
FLAT = re.compile(r"[^A-Za-z0-9]+")
MOST_FIGURES = 6000
Language = Literal["en", "hi"]


class ReportInput(Given):
    run: UUID | None = Field(
        None, description="Id of a finished run. The page of a result has a link that fills it in"
    )
    languages: list[Language] = Field(
        default=["en", "hi"],
        min_length=1,
        max_length=2,
        description="English, Hindi or both",
        json_schema_extra={"names": {"en": "English", "hi": "Hindi"}},
    )
    pdf: bool = Field(True, description="Also as PDF")


@capability(
    id="report.make", service=SERVICE, title="Make a report",
    does="Makes a report of a finished run as a page and a PDF, in English and Hindi, with a proof "
         "file. Every figure links to its source",
    items=("X-DIV-19", "X-ER", "X-AF-7", "N-58", "X-AT-070"), private=True,
    example={"run": "00000000-0000-0000-0000-000000000000", "languages": ["en", "hi"]},
)  # fmt: skip
def make(ctx: Context, given: ReportInput) -> Answer:
    plan = ctx.step("what", lambda: _what(ctx, given))
    got = get(ctx, plan)
    result = got.result
    ctx.take_over(result["sources"], [Limits(
        result["status"], result["reason_code"], result["output_class"],
        datetime.fromisoformat(result["as_of"]),
    ).saved()])  # fmt: skip
    if barred := sorted({s.provider for s in got.sources if not s.rights.store}):
        raise CannotDo(
            f"the terms of {', '.join(barred)} do not allow keeping its data, and a report is a "
            "copy that stays. Look at the run itself within a day", "right_missing:store",
            "not_entitled",
        )  # fmt: skip
    made = content.build(got)
    if len(made.figures) > MOST_FIGURES:
        raise CannotDo(f"this result has more than {MOST_FIGURES} figures", "too_much")
    files, notes = _files(ctx, given, plan, got, made)
    return Answer(
        headline=f"The report is ready: {len(files)} files with {len(made.figures)} figures.",
        facts=[
            Fact(label="Figures", value=len(made.figures), how="each links to its source"),
            Fact(label="Sources", value=len(got.sources)),
            Fact(label="Run", value=str(got.run["id"])),
        ],
        tables=[Table(
            title="Files", columns=["File", "Language", "Size in kB", "Address", "Fingerprint"],
            rows=[[f["name"], f["language"] or "none", round(f["size"] / 1000, 1),
                   f"/files/{f['id']}", f["sha256"]] for f in files],
        )],
        notes=[*notes, "Open a file in this browser to read or save it."],
        files=[f["id"] for f in files],
        data={"files": files, "proof": files[-1]["id"], "run": plan["run"]},
        market=result["market"],
    )  # fmt: skip


def _what(ctx: Context, given: ReportInput) -> dict:
    """Fixed once: what is in it and when it was made. The check of the report starts from this."""
    wanted = given.run
    scope: tuple[str, ...] = ()
    run_id = wanted or ctx.run.id
    if wanted is None and ctx.run.row["kind"] != "workflow":
        raise CannotDo("enter the id of the run. It is in the address of its page", "no_run")
    with ctx.space() as conn:
        row, steps = found.read(conn, run_id)
    if wanted is None:
        scope = found.scope(row, steps)
    return {"run": str(run_id), "scope": list(scope), "last_step": max((s["id"] for s in steps),
            default=0), "languages": sorted(set(given.languages)),
            "made_at": datetime.now(UTC).isoformat(),
            "id": str(uuid5(ctx.run.id, f"{ctx.prefix}report"))}  # fmt: skip


def get(ctx: Context, plan: dict) -> found.Found:
    """The run as it was when the report was planned. A workflow may have gone on since."""
    with ctx.space() as conn:
        row, steps = found.read(conn, UUID(plan["run"]))
    steps = [s for s in steps if s["id"] <= plan["last_step"]]
    scope = plan["scope"]
    return found.so_far(row, steps, scope) if scope else found.finished(row, steps)


def assemble(conn: psycopg.Connection, got: found.Found, plan: dict, files: list[dict]) -> dict:
    """The proof of a report, always from the saved run and never from an older proof."""
    made_at = datetime.fromisoformat(plan["made_at"])
    asked = evidence.approvals(conn, got, made_at)
    return evidence.record(got, content.build(got), _tongues(plan), files, asked, made_at,
                           plan["id"])  # fmt: skip


def _tongues(plan: dict) -> list[English]:
    return [{"en": English(), "hi": Hindi()}[c] for c in plan["languages"]]


def _files(
    ctx: Context, given: ReportInput, plan: dict, got: found.Found, made: content.Report
) -> tuple[list[dict], list[str]]:  # fmt: skip
    made_at = datetime.fromisoformat(plan["made_at"])
    ctx.progress("Writing the report")
    stay = stay_english(made.lines, made.labels) if "hi" in given.languages else 0
    stem = f"{FLAT.sub('-', made.title).strip('-') or 'report'}-{got.day}"
    stem = f"{stem[:60]}-{plan['id'][:8]}"
    proof = f"{stem}-proof.json"
    warned = words.codes(got, sum(s.charts for s in made.sections))
    about = words.about(got, warned, evidence.void_when(got), made_at, proof, stay)
    files, notes = [], []
    for tongue in _tongues(plan):
        name = f"{stem}-{tongue.code}"
        text = page.render(made, about, tongue).encode()
        files.append(_keep(ctx, f"{name}.html", text, "html", tongue.code))
        if given.pdf:
            try:
                drawn, lost = pdf.render(made, about, tongue, made_at)
            except letters.NoLetters as gap:
                notes.append(f"The PDF is missing: {gap}.")
                continue
            files.append(_keep(ctx, f"{name}.pdf", drawn, "pdf", tongue.code))
            if lost:
                notes.append("Some letters of names have no picture in the font of the PDF and "
                             "are shown as boxes. The page has them.")  # fmt: skip
    if stay:
        notes.append(
            f"{stay} texts of the Hindi report stayed in English: there is no Hindi for them yet."
        )
    known = [{k: v for k, v in f.items() if k != "id"} for f in files]
    with ctx.space() as conn:
        record = assemble(conn, got, plan, known)
    # What does not pass its own check is never handed out.
    if wrong := check(record, {}):
        raise CannotDo(f"this report could not prove its own figures, so it is not handed out: "
                       f"{wrong[0][:120]}", "no_proof")  # fmt: skip
    files.append(_keep(ctx, proof, canonical(record), "proof", ""))
    return files, list(dict.fromkeys(notes))


def _keep(ctx: Context, name: str, made: bytes, kind: str, language: str) -> dict:
    """Saved once. A run that goes on finds the file that it already saved."""
    old = find(ctx, ctx.run.id, name)
    if old is None:
        owner = User(ctx.user_id, ctx.tenant_id, "", ctx.user_class)
        try:
            kept = store.save(ctx.db, owner, name, made, run_id=ctx.run.id,
                              made_from=rights.saved(ctx.sources.values()))  # fmt: skip
        except kinds.Refused as full:
            raise CannotDo(str(full), "no_room") from None
        old = {"id": kept.id, "name": kept.name, "size": kept.size, "sha256": kept.sha256}
    return {**old, "id": str(old["id"]), "kind": kind, "language": language}


def find(ctx: Context, run_id: UUID, name: str) -> dict | None:
    with ctx.space() as conn:
        return conn.execute(
            "SELECT id, name, size, sha256 FROM files WHERE run_id = %s AND name = %s "
            "ORDER BY created_at LIMIT 1",
            (run_id, name),
        ).fetchone()
