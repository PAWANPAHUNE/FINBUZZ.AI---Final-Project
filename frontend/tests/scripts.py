"""What the made-up models say in a journey, word for word. The services they use are the real ones.

A story is chosen by words of the task. Each turn is an answer, or a thought and the actions that go
with it, and is given in the shape that the engine asks for. The turn is counted from the saved
steps, so a run that goes on after a pause goes on in its story as well.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable
from uuid import UUID

from finbuzz.core.db import Database
from finbuzz.models.contracts import Model, ProviderError, Reply, Request, ToolCall, Usage

Turn = str | tuple[str, list[tuple[str, dict]]]
PIECES = 4


def use(name: str, **values: object) -> tuple[str, dict]:
    return "use", {"name": name, "values": values}


def find(words: str) -> tuple[str, dict]:
    return "find", {"words": words}


def cost(segment: str) -> tuple[str, dict]:
    return use("risk.true_cost", price=1500, quantity=100, exit_price=1600, segment=segment)


TRADES = (
    "symbol,date,side,quantity,price\nINFY,2025-04-28,buy,100,1500\nINFY,2026-03-27,sell,100,1600"
)
COMPARE: list[Turn] = [
    (
        "I need the charges of both kinds of trade first.",
        [find("what a trade costs with all charges, delivery and intraday")],
    ),
    ("The same trade twice, once for each kind.", [cost("delivery"), cost("intraday")]),
    (
        "Eleven months is less than a year, so I ask for the tax on such a sale.",
        [
            use(
                "tax.india",
                trades=TRADES,
                year="2025-26",
                resident=True,
                securities=[{"symbol": "INFY", "kind": "share"}],
            )
        ],
    ),
    "**Delivery costs {{r2.2}} in charges, intraday {{r2b.2}}.** [r2] [r2b]\n\n"
    "- Delivery leaves {{r2.5}} after all charges.\n"
    "- Sold after eleven months, the gain is short-term: {{r3.1}}. "
    "The tax on it is {{r3.0}} [r3].\n\n"
    "You gave no price, so I chose one to buy and one to sell.",
]
NOTE = use("memory.save", text="Long loans cost more than they look", kind="lesson")
KEEP: list[Turn] = [
    ("You asked me to keep this, so I ask for your yes.", [NOTE]),
    "It is saved. From now on I think of it when you ask about loans.",
]
LOAN = {"amount": 5000000, "yearly_rate": 8.5}
LONG: list[Turn] = [
    ("First I look for what works out a loan.", [find("monthly payment of a loan")]),
    ("I read what it needs.", [("open", {"name": "sums.loan"})]),
    ("Now with your figures.", [use("sums.loan", **LOAN, months=-240)]),
    ("The months were wrong. Once more.", [use("sums.loan", **LOAN, months=240)]),
    (
        "What five years less would change.",
        [use("sums.loan", **LOAN, months=180), ("calculate", {"expression": "240 - 180"})],
    ),
    (
        "I settle on the comparison.",
        [("decide", {"what": "Compare 20 years with 15 years", "why": "Both fit the task"})],
    ),
    ("You want to keep the lesson, so I ask for your yes.", [NOTE]),
    "**Over 240 months you pay {{r4.0}} a month, over 180 months {{r5.0}}.** [r4] [r5]\n\n"
    "The interest falls from {{r4.1}} to {{r5.1}}.",
]
OFF = "the made-up model is switched off"
"""Said once in each run, at the third turn of the story "waits"."""
WAITS: list[Turn] = [
    ("First the payment.", [use("sums.loan", **LOAN, months=240)]),
    ("Now a shorter loan.", [use("sums.loan", **LOAN, months=180)]),
    "Over 240 months you pay {{r1.0}} a month [r1], over 180 months {{r2.0}} [r2].",
]
MANY: list[Turn] = [
    *((f"Loan number {n}.", [use("sums.loan", **LOAN, months=60 + 12 * n)]) for n in range(1, 9)),
    "Eight loans were compared [r1].",
]
SHORT: list[Turn] = [
    ("A sum, so I let code do it.", [("calculate", {"expression": "1500 * 100"})]),
    "100 shares at ₹1,500 cost **₹1,50,000** before charges.",
]
HINDI = "**मासिक किस्त {{r1.0}} है।** [r1]"
STORIES: dict[str, list[Turn]] = {
    r"delivery and intraday": COMPARE,
    r"twelve steps": LONG,
    r"keep|remember": KEEP,
    r"waits": WAITS,
    r"many loans": MANY,
    r"what do 100 shares": SHORT,
    r"किस्त": [("Loan.", [use("sums.loan", **LOAN, months=240)]), HINDI],
    r"no answer": [""],
}
PLAIN: list[Turn] = ["A made-up answer."]


class Scripted:
    """Both providers of one run."""

    stopped: set[UUID] = set()

    def __init__(
        self,
        db: Database,
        tenant_id: UUID,
        run_id: UUID,
        wait: Callable[[float], object],
        pace: float,
    ) -> None:
        self._db, self._tenant, self._run, self._wait, self._pace = (
            db,
            tenant_id,
            run_id,
            wait,
            pace,
        )

    def call(self, request: Request, model: Model, on_text: Callable[[str], None]) -> Reply:
        with self._db.space(self._tenant) as conn:
            title = conn.execute("SELECT title FROM runs WHERE id = %s", (self._run,)).fetchone()[
                "title"
            ]
            turn = conn.execute(
                "SELECT count(*) AS n FROM run_steps WHERE run_id = %s AND kind = 'model'",
                (self._run,),
            ).fetchone()["n"]
        story = next((s for words, s in STORIES.items() if re.search(words, title, re.I)), PLAIN)
        if story is WAITS and turn == 2 and self._run not in self.stopped:
            self.stopped.add(self._run)
            raise ProviderError("setup", OFF)
        said = story[min(turn, len(story) - 1)]
        if isinstance(said, str) and self._refused(request):
            said = "It was not saved, because you said no."
        why, actions = (said, []) if isinstance(said, str) else said
        self._write(why, on_text)
        usage = Usage(input_tokens=1200 + 300 * turn, output_tokens=len(why) // 4 + 20)
        if request.answer and "sell_when" in request.answer.model_fields:
            data = _form(str(request.messages))
            return Reply(text=json.dumps(data), data=data, usage=usage, ms=round(self._pace * 1000))
        if request.answer:
            data = {"answer": why} if "actions" not in request.answer.model_fields else {
                "thought": "I have what the task needs." if not actions else why,
                "actions": [{"tool": n, "arguments": json.dumps(g)} for n, g in actions],
                "answer": "" if actions else why,
            }  # fmt: skip
            return Reply(text=json.dumps(data), data=data, usage=usage, ms=round(self._pace * 1000))
        calls = tuple(
            ToolCall(id=f"x{n}", name=name, arguments=json.dumps(g))
            for n, (name, g) in enumerate(actions)
        )
        return Reply(
            text="" if calls else why, tool_calls=calls, usage=usage, ms=round(self._pace * 1000)
        )

    def _refused(self, request: Request) -> bool:
        return "the user said no" in str(request.messages)

    def _write(self, text: str, on_text: Callable[[str], None]) -> None:
        """As it comes from a real one: piece by piece."""
        for n in range(1, PIECES + 1):
            self._wait(self._pace / PIECES)
            on_text(text[: len(text) * n // PIECES])


def _form(asked: str) -> dict:
    """For Strategy from words: the form that the tests hold for the same description."""
    from finbuzz.services.strategy.words import Draft
    from tests.app.strategy_words_check import FORMS, FREE

    held = next((FORMS[id] for id in FORMS if FREE[id]["words"] in asked), {})
    return Draft.model_validate(held).model_dump(mode="json")


def models(
    db: Database, tenant_id: UUID, run_id: UUID, stop: threading.Event, pace: float = 0.6
) -> dict:
    both = Scripted(db, tenant_id, run_id, stop.wait, pace)
    return {"groq": both, "claude": both}
