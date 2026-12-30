"""A question about a file, answered in words by a model and in figures by code."""

from __future__ import annotations

from pydantic import Field

from finbuzz.core import policy
from finbuzz.harness import proof_text
from finbuzz.harness.figures import PROMPT, Figures, Filled, Refused
from finbuzz.services.files import SERVICE, SOME_ID, ReportInput, figures_in, open_file
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability

_SHOWN = 10


class ExplainInput(ReportInput):
    question: str = Field(
        min_length=3, max_length=500,
        description="What you want to know, such as: how did revenue change?",
    )  # fmt: skip


@capability(
    id="files.explain", service=SERVICE, title="Explain figures from a file",
    does="Answers a question about the figures in a file. A model writes the words, and Finbuzz "
    "puts in each figure with its page and cell", items=(), private=True,
    example={"file": SOME_ID, "question": "How did revenue change from FY2024 to FY2025?"},
)  # fmt: skip
def explain(ctx: Context, given: ExplainInput) -> Answer:
    document = open_file(ctx, given)
    figures = Figures(figures_in(document, given), year_ends=given.year_ends)
    if not figures.refs:
        raise CannotDo(
            "the file leaves the unit, the period or the sign of all its figures open",
            "no_figures",
        )
    ctx.progress("Asking a model for the words")
    asked: list[dict] = []

    def ask(text: str) -> str:
        asked.append(ctx.model("explain", PROMPT, text))
        return asked[-1]["text"]

    notes = [*document.said(), *_limits(figures, given.question)]
    try:
        filled = figures.write(ask, given.question)
    except Refused:
        return _only_figures(figures, given.question, notes)
    decision = policy.check(filled.text, ctx.user_class, given.question)
    if not decision.allowed or policy.classify(filled.text) == "security_opinion":
        raise CannotDo("the answer was held back, because it read like advice", "policy:advice")
    if not all(a["qualified"] for a in asked):
        notes.append(f"{asked[-1]['model']} wrote the words. It has not passed an exam for this.")
    if filled.marks:
        notes.append("A sentence that starts with Check may not fit its figure. Compare it with "
                     "the source of the figure.")  # fmt: skip
    return _answer(filled, notes, decision.output_class)


def _limits(figures: Figures, question: str) -> list[str]:
    notes = []
    if figures.left_out:
        notes.append(
            f"{figures.left_out} figures of the file were not used: it leaves their unit, period "
            "or sign open, or gives two values."
        )
    if hidden := len(figures.refs) - len(figures.near(question)):
        notes.append(f"The model could choose from those that fit the question best. {hidden} more "
                     "were not offered to it.")  # fmt: skip
    return notes


def _answer(filled: Filled, notes: list[str], output_class: policy.OutputClass) -> Answer:
    if not filled.sources:
        notes = [*notes, "The answer uses no figure of the file."]
    missing = "check_sentences" if filled.marks else "" if filled.sources else "no_figure_used"
    return Answer(
        headline=proof_text.sentences(filled.text)[0][1].strip(),
        facts=[
            Fact(label="Figures used", value=len(filled.sources)),
            Fact(label="Sentences to check", value=len(filled.marks)),
        ],
        tables=[
            Table(title="Answer", columns=["Text"], rows=[[filled.text]]),
            Table(
                title="Where each figure comes from", columns=["Figure", "Source"],
                rows=[[s.shown, s.line] for s in filled.sources],
            ),
        ],
        notes=notes, data={"filled": filled.model_dump(mode="json")}, output_class=output_class,
        status="partial" if missing else "ok", reason_code=missing,
    )  # fmt: skip


def _only_figures(figures: Figures, question: str, notes: list[str]) -> Answer:
    """Without the words of the model the figures still help."""
    near = figures.near(question, _SHOWN)
    filled = figures.fill("\n\n".join(f"{{{{{ref}}}}}" for ref in near))
    return Answer(
        headline="The model wrote figures of its own, so its answer was thrown away. These figures "
        "of the file fit your question best.",
        tables=[Table(
            title="Figures of the file", columns=["Figure", "Source"],
            rows=[[s.shown, s.line] for s in filled.sources],
        )],
        notes=notes, output_class="data", status="partial", reason_code="answer_refused",
    )  # fmt: skip
