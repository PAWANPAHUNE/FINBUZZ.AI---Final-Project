"""Questions about saved filings, answered with the page for every statement."""

from __future__ import annotations

from dataclasses import replace

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.harness.claims import Passage
from finbuzz.memory import evidence
from finbuzz.models import prompts
from finbuzz.services.kit import Answer, Context, Fact, Table, capability
from finbuzz.services.research import stated
from finbuzz.services.research.asking import FindInput, Fit, chosen, fits
from finbuzz.services.research.common import FILINGS, SERVICE, look, passages

ROWS, ROOM = 6, 1500
"""How many rows and sentences a model reads, and tokens of other passages near the question."""
PROMPT = "research.read"
prompts.SEEDS[PROMPT] = f"""\
You answer a question from passages of company filings. You know nothing else. When the passages do
not answer it, give no statement and say in `missing` what is not there. Never recommend, rate or
judge an investment, and give no target and no forecast of your own. At most six statements.
{stated.RULES}"""
CLOSED = (
    "No model may read these filings, because their files are marked for this computer only. So "
    "you see the passages themselves. You can open a file to models on the Files page and save it "
    "again after deleting the old text."
)


class AskInput(FindInput):
    question: str = Field(
        min_length=3, max_length=1000,
        description="What you want to know, such as: what did management say about new plants?",
    )  # fmt: skip


@capability(
    id="research.ask_filings", service=SERVICE, title="Ask your filings",
    does="Answers a question from the annual reports, results and call transcripts you saved. "
    "Each statement stands beside the words and the page that prove it", items=("N-09", "X-CV-1"),
    private=True, example={"question": "What are the largest risks?", "symbols": ["INFY"]},
)  # fmt: skip
def ask(ctx: Context, given: AskInput) -> Answer:
    where = chosen(ctx, given)
    best = fits(ctx, given.question, **where, for_model=True, most=ROWS)
    held = look(ctx, given.question, **where, for_model=True, room=ROOM)
    everything = evidence.search(
        ctx, given.question, given.known_on, kinds=FILINGS, for_model=False,
        symbols=given.symbols or None,
    )  # fmt: skip
    seen = {f.ref for f in (*held.found, *held.left_out)}
    hidden = [f for f in everything.found if f.ref not in seen and not f.ai_process
              and where["only"] in (None, f.id)]  # fmt: skip
    if not held.found and not best:
        if not hidden:
            raise DataGap("nothing_saved", "no saved filing fits this question on that day")
        return _only_passages(ctx, given, CLOSED, "right_missing:ai_process")
    offered = offered_to_model(best, passages(ctx, held.found))
    ctx.progress("Reading the passages that fit")
    found = stated.ask(ctx, "structured", PROMPT, {"question": given.question}, offered)
    notes = [*held.notes, *found.note()]
    if hidden:
        notes.append(
            f"{len(hidden)} more passages fit, but no model may read them. Find in filings shows "
            "them."
        )
    if found.missing:
        notes.append(f"Not in the passages, in the words of the model: {found.missing}")
    if not found.kept:
        return _nothing(found, offered, notes)
    why = "struck_out" if found.struck else "passages_hidden" if hidden else ""
    if not why and (found.missing or not held.close):
        why = "not_all_answered"
    return Answer(
        headline=found.kept[0].claim.says + REST.get(why, ""),
        facts=[
            Fact(label="Statements with proof", value=len(found.kept)),
            Fact(label="Statements struck out", value=len(found.struck)),
            Fact(label="Passages read", value=len(offered)),
        ],
        tables=stated.tables(found), notes=notes, output_class="commentary",
        status="partial" if why else "ok", reason_code=why,
        data={"statements": stated.as_data(found.kept), "missing": found.missing},
    )  # fmt: skip


def offered_to_model(best: list[Fit], near: list[Passage]) -> list[Passage]:
    """The rows and sentences that fit, each with what stands around it, then other passages."""
    made: dict[str, Passage] = {}
    for f in best:
        about = f.filing
        names = tuple(n for n in (about["company"] or "", about["symbol"]) if n)
        made.setdefault(f.around, Passage(
            ref="", text=f.around, page=f.hit.unit.page, title=about["title"],
            section=f.hit.unit.section, period=about["period"], names=names,
        ))  # fmt: skip
    held = " ".join(" ".join(p.text.split()) for p in made.values())
    others = [p for p in near if " ".join(p.text.split())[:300] not in held]
    return [replace(p, ref=f"p{n}") for n, p in enumerate([*made.values(), *others], 1)]


REST = {
    "struck_out": " Other statements had no proof and were struck out.",
    "passages_hidden": " Other passages fit and may not be read by a model.",
    "not_all_answered": " The passages do not answer all of the question.",
}


def _only_passages(ctx: Context, given: AskInput, note: str, why: str) -> Answer:
    held = ctx.call("research.find_in_filings", **given.model_dump())
    said = f"No answer: {held.headline[0].lower()}{held.headline[1:]}"
    return held.model_copy(update={
        "headline": said, "notes": [note, *held.notes], "status": "partial", "reason_code": why,
    })  # fmt: skip


def _nothing(found: stated.Stated, offered: list, notes: list[str]) -> Answer:
    said = "No statement of the model had proof, so none is shown as an answer." if found.struck \
        else "The passages do not answer this question."  # fmt: skip
    return Answer(
        headline=said,
        tables=[
            Table(title="The passages that were read", columns=["Text", "Where"],
                  rows=[[p.text, p.place] for p in offered]),
            *stated.tables(found),
        ],
        notes=notes, output_class="data", status="partial", reason_code="no_answer",
        data={"statements": [], "missing": found.missing},
    )  # fmt: skip
