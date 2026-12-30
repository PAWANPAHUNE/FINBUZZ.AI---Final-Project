"""A second model that argues against a plan. It sees labels, never a number, a name or an amount.

Claude does it, and no other model quietly takes its place. What it writes is an opinion. Code drops
every reference that does not exist and every number.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from finbuzz.harness import numbers
from finbuzz.models import prompts
from finbuzz.models.contracts import Paused, Request
from finbuzz.services.kit import Context, Table, digest

PROMPT = "portfolio.opponent"
HARD = "critical"
"""Claude's kind of work, and nobody steps in for it. Without Claude the other view is missing."""
MOST = 5
prompts.SEEDS[PROMPT] = """\
You argue against a portfolio plan, so that its owner sees what may be wrong with it. You see how it
was made and what was tested, each line with a reference such as F3. You see no figures.

- Give at most five objections. Each names the references that it rests on.
- Speak about method, missing knowledge, and what could go wrong. Be concrete and short.
- Never write a number, an amount or the name of a security. Never say what to buy or sell.
- If something is marked as not known, say what follows from that."""
_DIGITS = re.compile(r"\S*\d\S*")


class Objection(BaseModel):
    model_config = ConfigDict(extra="ignore")

    about: list[str] = []
    text: str


class Objections(BaseModel):
    model_config = ConfigDict(extra="ignore")

    objections: list[Objection] = []


@dataclass(frozen=True)
class Line:
    label: str
    state: str = ""
    """Known only from the data, so it goes along only if the data may leave this computer."""


def argue(ctx: Context, lines: Sequence[Line]) -> tuple[list[Table], list[str]]:
    """The objections as a table, or a note that says why there are none."""
    may = ctx.may("ai_process")
    refs = {f"F{n}": _DIGITS.sub("..", line.label) for n, line in enumerate(lines, 1)}
    text = "\n".join(
        f"{ref} {label}{f' [state: {line.state}]' if may and line.state else ''}"
        for (ref, label), line in zip(refs.items(), lines, strict=True)
    )
    try:
        words = ctx.run.prompt(PROMPT)
        done = ctx.run.model(
            f"{ctx.prefix}opponent:{digest(PROMPT, text)}",
            Request(task_class=HARD, system=words.text, answer=Objections,
                    messages=[{"role": "user", "content": text}], privacy=ctx.run.row["privacy"],
                    max_output_tokens=900),
            words,
        )  # fmt: skip
    except Paused as stop:
        if stop.reason_code.startswith("privacy"):
            raise
        return [], [f"The other view is missing: {stop}. The figures are complete."]
    found = Objections.model_validate(done["response"]["data"] or {}).objections[:MOST]
    rows = []
    for one in found:
        about = [f"{r}: {refs[r]}" for r in dict.fromkeys(one.about) if r in refs]
        said = numbers.remove(one.text, [])
        said = " ".join(_DIGITS.sub("..", said.replace(numbers.REMOVED, "..")).split())
        # An objection that rests on nothing that was tested is a guess.
        if about and said:
            rows.append(["; ".join(about), said])
    if not rows:
        return [], ["The other view had no objection that rests on something that was tested."]
    note = "The other view is written by a model that saw only labels. It is an opinion."
    return [Table(title="The other view", columns=["About", "Objection"], rows=rows)], [note]
