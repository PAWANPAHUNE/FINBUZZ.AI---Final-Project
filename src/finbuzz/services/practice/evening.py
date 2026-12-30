"""Where a practice account stands: in the present, or on an evening of the past."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

import psycopg

from finbuzz.quant.practice import account as accounts
from finbuzz.quant.practice import replay
from finbuzz.quant.practice.replay import Replay
from finbuzz.services.kit import Answer, Context, Fact
from finbuzz.services.practice.shown import on

REMEMBER = (
    "This is a replay of days that have been. You may remember how it went on, so its result "
    "proves nothing about a way to trade, and it is never counted with your other accounts."
)
HIDDEN = (
    "This is a replay with the names and the time hidden: shares are letters, prices begin at 100 "
    "and the dates are made up. You are told all of it when you end the replay."
)
ENDED = "This replay has ended."


@dataclass(frozen=True)
class Stand:
    account: dict
    held: Replay | None
    """None in the present."""
    day: date | None
    """The last finished day, as the person sees it."""

    @property
    def is_told(self) -> bool:
        """Whether the names and the time of a hidden replay may be shown."""
        return self.held is not None and self.held.is_hidden and self.held.ended_at is not None

    @contextmanager
    def evening(self, ctx: Context, day: date | None = None) -> Iterator[None]:
        with replay.evening(ctx, self.held, day or self.day):
            yield

    def marked(self, answer: Answer, day: date | None = None) -> Answer:
        """A replay says on every answer that it is one, and of which evening."""
        if self.held is None:
            return answer
        day = day or self.day
        hidden = self.held.is_hidden
        what = "Hidden replay" if hidden else "Replay"
        return answer.model_copy(update={
            "headline": f"{what}, evening of {on(day)}: {answer.headline}",
            "facts": [Fact(label="Evening of", value=day, how="made-up date" if hidden else ""),
                      *answer.facts],
            "notes": [*([ENDED] if self.held.ended_at else []), HIDDEN if hidden and not
                      self.is_told else REMEMBER, *answer.notes],
            "data": {**answer.data, "replay": {
                "is_hidden": hidden, "evening": f"{day}", "begins": f"{self.held.begins}",
                "has_ended": self.held.ended_at is not None,
            }},
            # A symbol under the name "Symbol" leads to its prices of today.
            "tables": [t.model_copy(update={"columns": [
                "Share" if c == "Symbol" else c for c in t.columns]}) for t in answer.tables],
            # A date that is made up must not date the answer.
            "as_of": None if hidden else day,
        })  # fmt: skip


def stand(conn: psycopg.Connection, account: dict) -> Stand:
    return Stand(account, replay.of(conn, account), accounts.last_day(conn, account["id"]))
