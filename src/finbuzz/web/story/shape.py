"""The one shape in which every run tells its story: docs/architecture/harness-view.md.

Every value is read from what was saved with the run. `None` means: it was not recorded, or it may
not be shown to this person, and `not_recorded` or `held_back` says which. It never means zero.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

State = Literal["next", "now", "done", "failed", "refused", "skipped"]
Kind = Literal[
    "service", "source", "program", "model", "helper", "sum", "search", "decision", "code"
]
Saw = Literal["figures", "places", "nothing"]
"""What a model was shown of a result: its figures, only their places, or nothing at all."""


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Role(Shape):
    id: str
    name: str


class Head(Shape):
    id: UUID
    kind: str
    title: str
    """What was asked, in the person's words, or the title of the service."""
    does: str | None = None
    """The service or workflow by its plain name. None for an open task or a question."""
    uses: str | None = None
    role: Role | None = None
    effort: str | None = None
    mission: str | None = None
    status: str
    state: str
    over: bool
    progress: str = ""
    reason: str = ""
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    made_up: bool = False
    example: bool = False
    """Started with Try it: the values in it are the example's, not the person's."""


class MadeBy(Shape):
    by: Literal["code", "model", "both"]
    says: str
    models: list[str] = []
    sources: list[str] = []


class Window(Shape):
    turn: str
    model: str
    used: int
    of: int | None
    """The most that this call was allowed. None in runs from before it was recorded."""


class Part(Shape):
    what: str
    about_tokens: int
    """Counted from the length of the saved text, so it is near and not exact."""


class Note(Shape):
    id: str
    kind: str
    text: str


class LeftOut(Shape):
    what: str
    why: str


class File(Shape):
    id: str
    name: str | None = None
    kind: str
    model_saw: Saw


class Holdings(Shape):
    used: bool
    model_saw: Saw
    turns: list[str] = []
    says: str


class Offered(Shape):
    id: str
    title: str
    kind: str
    why: str | None = None


class Page(Shape):
    turn: str
    at: datetime
    says: str


class Context(Shape):
    says: str
    window: list[Window] | None = None
    parts: list[Part] | None = None
    entered: list[dict] = []
    notes: list[Note] | None = None
    limits: list[str] | None = None
    files: list[File] | None = None
    holdings: Holdings | None = None
    offered: list[Offered] | None = None
    left_out: list[LeftOut] = []
    pages: list[Page] = []


class Planned(Shape):
    id: str
    part: str
    who: Role | None = None
    state: State | None
    turn: str | None = None
    after: list[str] = []
    asks_you: bool = False


class Tokens(Shape):
    read: int
    written: int
    from_store: int = 0


class Source(Shape):
    name: str
    what: str
    fetched_at: datetime
    model_may_read: bool


class Turn(Shape):
    id: str
    step: int | None = None
    parent: str | None = None
    state: State | None
    """None: how it ended is not shown to this reader."""
    kind: Kind
    agent: Role | None = None
    title: str
    asked: str | None = None
    came: str | None = None
    why: str | None = None
    """Words of the model that chose this. Shown as such."""
    found_by: str | None = None
    """How Finbuzz's search came to offer this service. Written by code."""
    uses: str | None = None
    ref: str | None = None
    sources: list[Source] = []
    day: date | None = None
    at: datetime | None = None
    ms: int | None = None
    model: str | None = None
    tokens: Tokens | None = None
    paid_by: Literal["free", "plan", "paid"] | None = None
    model_saw: Saw | None = None


class Check(Shape):
    name: str
    result: Literal["passed", "found", "not_checked"]
    says: str
    turn: str | None = None
    at: datetime | None = None


class Round(Shape):
    turn: str
    """The turn whose answer was sent back."""
    found: list[str]
    at: datetime | None = None
    repaired_by: str | None = None


class Exam(Shape):
    model: str
    work: str
    state: Literal["passed", "not passed"]
    says: str


class Checks(Shape):
    says: str
    proven: int | None = None
    corrected: int | None = None
    removed: int | None = None
    not_checked: int | None = None
    checks: list[Check] = []
    rounds: list[Round] = []
    exams: list[Exam] = []


class Yours(Shape):
    id: UUID
    says: str
    state: Literal["waiting", "yes", "no", "too old"]
    asked_at: datetime
    decided_at: datetime | None = None
    turn: str | None = None


class Ref(Shape):
    where: str
    """`text`, `headline` or `facts.0`: the place in the payload of the result."""
    start: int
    end: int
    """Counted as JavaScript counts, so `text.slice(start, end)` is the figure."""
    text: str | None
    """None when the figure may not leave this computer: cut it from the answer yourself."""
    proof: Literal["service", "sum", "you", "read", "none"]
    turns: list[str] = []
    label: str | None = None
    how: str | None = None


class View(Shape):
    version: Literal[1] = 1
    run: Head
    made_by: MadeBy | None = None
    context: Context
    plan: list[Planned] = []
    work: list[Turn] = []
    checks: Checks
    yours: list[Yours] = []
    answer_refs: list[Ref] = []
    not_recorded: list[str] = []
    held_back: str | None = None
