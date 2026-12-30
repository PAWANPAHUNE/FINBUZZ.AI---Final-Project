"""Sentences whose figures are references to saved values, and what an earlier look saved."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import NamedTuple

from finbuzz.data.contracts import DataGap
from finbuzz.harness.figures import Figures
from finbuzz.harness.proof_known import Known
from finbuzz.services.kit import CannotDo, Context, Table


class Missing(NamedTuple):
    """A source that gave nothing, or only something old."""

    what: str
    why: str
    last_day: date | None = None

    @classmethod
    def of(cls, what: str, gap: DataGap | CannotDo) -> Missing:
        return cls(what, gap.reason)


@dataclass
class Lines:
    """The text of a brief. Sentences hold places; Finbuzz fills in the saved values."""

    said: list[tuple[str, str, tuple[Known, ...]]] = field(default_factory=list)

    def add(self, topic: str, words: str, *figures: Known) -> None:
        """`words` has one {} for each figure and no figure of its own."""
        self.said.append((topic, words, figures))

    def written(self) -> tuple[Table, Table, dict]:
        """The text, where its figures come from, and both for other code."""
        figures = Figures(dict.fromkeys(k for _, _, ks in self.said for k in ks))
        held = [(topic, _placed(figures, words, ks)) for topic, words, ks in self.said]
        # Filled as one text, so that the numbers in brackets run through.
        filled = figures.fill("\n".join(line for _, line in held))
        # With nothing to say there is no line, not one empty line.
        shown = filled.text.split("\n") if held else []
        rows = [[topic, line] for (topic, _), line in zip(held, shown, strict=True)]
        text = Table(title="The brief", columns=["About", "What"], rows=rows)
        sources = Table(title="Where its figures come from", columns=["Figure"],
                        rows=[[s.line] for s in filled.sources])  # fmt: skip
        return text, sources, {"template": [line for _, line in held], "text": filled.text,
                               "marks": list(filled.marks)}  # fmt: skip


def _placed(figures: Figures, words: str, ks: tuple[Known, ...]) -> str:
    try:
        return words.format(*(figures.place(k) for k in ks))
    except KeyError:
        return "Two different values are saved for this, so none is shown."


def known(
    who: str, what: str, value: float, unit: str, day: date | str, source: str, *,
    currency: str = "", digits: int = 2,
) -> Known:  # fmt: skip
    shown = Decimal(str(round(value, digits)))
    return Known(company=who, metric=what, value=shown, unit=unit, currency=currency,
                 period=day if isinstance(day, str) else f"{day:%d %b %Y}",
                 document=source, place="saved value")  # fmt: skip


def last_look(
    ctx: Context, capability_id: str, before: date, index: str | None = None
) -> dict | None:
    """What the newest finished run for an earlier market day saved for others, of that index if
    one is asked for. Where it came from comes with it: what a model may not see of that run, it
    may not see of this one."""
    with ctx.space() as conn:
        row = conn.execute(
            "SELECT result->'payload'->'data' AS data, result->'sources' AS sources FROM runs "
            "WHERE ref = %s AND status = 'done' AND id <> %s "
            "AND result->'payload'->'data'->>'day' < %s "
            "AND (%s::text IS NULL OR result->'payload'->'data'->>'index' = %s) "
            "ORDER BY result->'payload'->'data'->>'day' DESC, finished_at DESC LIMIT 1",
            (capability_id, ctx.run.id, str(before), index, index),
        ).fetchone()
    if not row:
        return None
    ctx.take_over(_newest(row["sources"] or []), [])
    return row["data"]


def _newest(sources: list[dict]) -> list[dict]:
    """One entry for each provider, dataset and licence: the newest read, with the rights it was
    read under. Without this every run would carry the reads of all the runs before it."""
    held = {
        (s["provider"], s["dataset"], s["licence_id"]): s
        for s in sorted(sources, key=lambda s: str(s["retrieved_at"]))
    }
    return list(held.values())


def changed(
    names: Mapping[str, str], now: Mapping[str, object], before: Mapping[str, object] | None
) -> list[list]:
    """[what, before, now] for every state that differs. A state that was not known before, or is
    not known now, is listed as "not known"."""
    if before is None:
        return []
    return [
        [name, _said(before.get(key)), _said(now.get(key))]
        for key, name in names.items() if before.get(key) != now.get(key)
    ]  # fmt: skip


def _said(value: object) -> str:
    return "not known" if value is None else str(value)


def gaps(missing: list[Missing]) -> Table:
    return Table(title="Not there, or old", columns=["What", "Why", "Newest value from"],
                 rows=[[m.what, m.why, m.last_day] for m in missing])  # fmt: skip
