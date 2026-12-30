"""What changed between two filings, and what happened to a company and your idea over time."""

from __future__ import annotations

from collections import defaultdict

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.files import reader, store
from finbuzz.harness import proof_figures
from finbuzz.harness.proof_known import Known, settle
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.research import sentences
from finbuzz.services.research.common import NAMES, SERVICE, Saved, cited, listed, one, pieces
from finbuzz.services.research.sentences import Difference, Line
from finbuzz.services.theses.store import Symbol

MOST_SHOWN = 150
MOST_LINES = 30_000


class CompareInput(Given):
    old: Saved
    new: Saved
    year_ends: int = Field(3, ge=1, le=12, description="Last month of its financial year")


@capability(
    id="research.compare_filings", service=SERVICE, title="Compare two filings",
    does="Shows what a later report says differently: new, changed and missing sentences with "
    "both pages, and figures of earlier years that were changed afterwards. Code finds them",
    items=("X-AF-1",), private=True, slow=True,
    example={"old": "INFY FY2024", "new": "INFY FY2025"},
)  # fmt: skip
def compare_filings(ctx: Context, given: CompareInput) -> Answer:
    old, new = one(ctx, given.old), one(ctx, given.new)
    if old["id"] == new["id"]:
        raise CannotDo("these are the same filing")
    if old["symbol"] != new["symbol"] or old["market"] != new["market"]:
        raise CannotDo("the two filings are about different companies", "another_company")
    before, after = (sentences.lines(pieces(ctx, d["id"])) for d in (old, new))
    if len(before) + len(after) > MOST_LINES:
        raise CannotDo("the two filings are too long to compare", "too_long")
    found = sentences.compare(before, after)
    restated, notes, compared = _restated(ctx, old, new, given.year_ends)
    if old["kind"] != new["kind"]:
        notes.append(
            f"One is {NAMES[old['kind']]} and the other {NAMES[new['kind']]}, so many differences "
            "only come from that."
        )
    if old["known_from"] > new["known_from"]:
        notes.append("The first one became known later than the second one. Is the order right?")
    if len(found) > MOST_SHOWN:
        notes.append(f"The first {MOST_SHOWN} of {len(found)} differences are shown.")
    many = {k: sum(d.kind == k for d in found) for k in ("new", "changed", "gone")}
    watched = sum(d.watched for d in found)
    return Answer(
        headline=f"{many['changed']} sentences or rows changed, {many['new']} are new and "
        f"{many['gone']} are gone. {watched} of them hold words that deserve a look."
        + ("" if compared else " The figures of earlier years could not be compared."),
        facts=[
            Fact(label="Changed", value=many["changed"]), Fact(label="New", value=many["new"]),
            Fact(label="Gone", value=many["gone"]),
            Fact(label="With words that deserve a look", value=watched,
                 how="such as auditor, litigation, pledge, related party or customer"),
            Fact(label="Earlier figures changed afterwards", value=len(restated) if compared
                 else None, how="the same measure and period with another value in the later file"),
        ],
        tables=[t for t in (_figures_table(restated), _table(found[:MOST_SHOWN])) if t.rows],
        notes=notes, output_class="data",
        status="ok" if compared else "partial", reason_code="" if compared else "figures_not_read",
        data={"differences": [_data(d) for d in found[:MOST_SHOWN]],
              "restated": [_pair(a, b) for a, b in restated]},
    )  # fmt: skip


def _table(found: list[Difference]) -> Table:
    def side(line: Line | None) -> list:
        return [line.text, line.page or "not known"] if line else ["", ""]

    return Table(
        title="Differences, those that deserve a look first",
        columns=["What", "Section", "Before", "Page before", "Now", "Page now"],
        rows=[[d.kind, (d.new or d.old).section, *side(d.old), *side(d.new)] for d in found],
    )  # fmt: skip


def _data(d: Difference) -> dict:
    return {
        "kind": d.kind, "watched": d.watched, "figures": d.figures,
        "old": d.old and vars(d.old), "new": d.new and vars(d.new),
    }  # fmt: skip


# Figures of earlier years that a later filing gives differently


def _restated(
    ctx: Context, old: dict, new: dict, year_ends: int
) -> tuple[list[tuple[Known, Known]], list[str], bool]:
    """Pairs of the same figure with two values, notes, and whether they could be compared."""
    ctx.progress("Comparing the figures of both files")
    held = [_figures(ctx, d, year_ends) for d in (old, new)]
    lost = [d["title"] for d, h in zip((old, new), held, strict=True) if not h]
    if lost:
        return [], [
            "Figures were not compared: no settled figure could be read from the tables of "
            f"{' and '.join(lost)}, or the file was deleted."
        ], False  # fmt: skip
    pairs = [(held[0][k], held[1][k]) for k in held[0] if k in held[1]]
    notes = [f"{len(pairs)} figures stand in both files for the same period."]
    if not pairs:
        notes = ["The two files give no figure for the same period, so nothing shows whether "
                 "earlier figures were changed."]  # fmt: skip
    different = [
        (a, b) for a, b in pairs if abs(a.full - b.full) * 2 > max(a.step, b.step)
    ]  # fmt: skip
    return different, notes, bool(pairs)


def _figures(ctx: Context, document: dict, year_ends: int) -> dict[tuple, Known]:
    """The settled figures of its file, by measure, period and basis."""
    with ctx.space() as conn:
        row = conn.execute(
            "SELECT id FROM files WHERE sha256 = %s ORDER BY created_at LIMIT 1",
            (document["source"]["hash"],),
        ).fetchone()
    if row is None:
        return {}
    held = store.read(ctx.db, ctx.tenant_id, row["id"])
    ctx.source(store.source(held.about))
    try:
        read = reader.read(held.content, held.password)
    except reader.Unreadable:
        return {}
    groups = defaultdict(list)
    for k in proof_figures.read(read, document["title"], document["company"] or "the company",
                                year_ends=year_ends):  # fmt: skip
        groups[k.metric, k.versus, k.period, k.basis, k.kind, k.currency].append(k)
    settled = {key: settle(found) for key, found in groups.items()}
    return {key: k for key, k in settled.items() if isinstance(k, Known)}


def _figures_table(pairs: list[tuple[Known, Known]]) -> Table:
    return Table(
        title="Earlier figures that were changed afterwards",
        columns=["Measure", "Period", "Accounts", "Before", "Now", "Unit", "Place before",
                 "Place now"],
        rows=[[a.called or a.metric, a.period, a.basis or "not stated", a.value, b.value,
               " ".join(x for x in (b.currency, b.unit) if x), a.place, b.place]
              for a, b in pairs],
    )  # fmt: skip


def _pair(a: Known, b: Known) -> dict:
    return {
        "metric": a.metric, "period": a.period, "basis": a.basis, "old": str(a.value),
        "new": str(b.value), "unit": b.unit, "old_place": a.place, "new_place": b.place,
    }  # fmt: skip


# The timeline


class TimelineInput(Given):
    symbol: Symbol = Field(description="Exchange symbol, such as INFY")


@capability(
    id="research.timeline", service=SERVICE, title="Your idea beside the filings",
    does="Puts the filings of a company and everything you did with your ideas on it in the order "
    "of their days, so you see what was known when you changed your mind", items=("X-AF-1",),
    private=True, example={"symbol": "INFY"},
)  # fmt: skip
def timeline(ctx: Context, given: TimelineInput) -> Answer:
    saved = listed(ctx, [given.symbol])
    cited(ctx, saved)
    rows = [[d["known_from"], "filing", d["title"], str(d["id"])[:8]] for d in saved]
    guessed = [d["title"] for d in saved if d["published_on"] is None]
    filings = len(rows)
    with ctx.space() as conn:
        ideas = conn.execute(
            "SELECT id, statement, made_from FROM theses WHERE symbol = %s ORDER BY made_on",
            (given.symbol,),
        ).fetchall()
    for idea in ideas:
        held = ctx.call("journal.idea", idea=str(idea["id"]))
        rows += [
            [e["day"], f"idea {e['kind']}", e["note"] or idea["statement"], str(idea["id"])[:8]]
            for e in held.data["history"] if not e["replaced_by"]
        ]  # fmt: skip
    if not rows:
        raise DataGap("nothing_saved", f"you saved no filing and no idea about {given.symbol}")
    ctx.own("your filings and trade journal")
    notes = [
        f"The day on which {title} became public is not known. It stands at the day you saved it."
        for title in guessed
    ]
    return Answer(
        headline=f"{filings} filings and {len(ideas)} ideas on {given.symbol}."
        + (f" For {len(guessed)} filings the day is not known." if guessed else ""),
        tables=[Table(
            title="Oldest first", columns=["Day", "What", "Text", "Id"],
            rows=sorted(rows, key=lambda r: (str(r[0]), r[1])),
        )],
        notes=notes, output_class="data", data={"events": len(rows)},
        status="partial" if guessed else "ok", reason_code="day_not_known" if guessed else "",
    )  # fmt: skip
