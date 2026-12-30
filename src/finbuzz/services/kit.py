"""How every service is made.

A capability is one typed Python function. From that one definition Finbuzz makes its web form,
its API route, its Gym tool and its MCP tool, saves every run, tracks its sources and, when asked,
has a model explain the result under the number check.

    @capability(
        id="risk.position_size", service="Risk & Position Sizing", title="Position size",
        does="How many shares fit your risk limit", items=("skill:position-sizer",),
        example={"entry": 1500, "stop": 1425, "account": 500000, "risk_percent": 1},
    )
    def position_size(ctx: Context, given: PositionInput) -> Answer: ...
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import TYPE_CHECKING, Annotated, Any, Literal, Self
from uuid import UUID

import psycopg
from pydantic import BaseModel, BeforeValidator, ConfigDict, ValidationError, model_validator

from finbuzz.core import policy
from finbuzz.core.contracts import HAS_VALUE, Gap, OutputClass, Rights, SourceRef, Use, strictest
from finbuzz.core.db import Database
from finbuzz.data.contracts import Data, DataGap
from finbuzz.files.store import is_file
from finbuzz.services import rights
from finbuzz.services.outgoing import Outgoing

if TYPE_CHECKING:
    from finbuzz.harness.engine import Run


def _value(value: object) -> object:
    """numpy and pandas values as plain ones. A number that is no number becomes "not known"."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if hasattr(value, "tolist"):
        value = value.tolist()
    if isinstance(value, (float, Decimal)) and not math.isfinite(value):
        return None
    if isinstance(value, date):
        return None if str(value) == "NaT" else value.isoformat()
    return value


Value = Annotated[str | int | float | Decimal | bool | None, BeforeValidator(_value)]
OWN = Rights(store=True, display_owner=True, ai_process=True, derive=True)


class Given(BaseModel):
    """Base for every capability's input. Unknown fields are refused. Describe each field."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class _Shown(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Fact(_Shown):
    """One labelled figure. Code writes it; a model may only repeat it."""

    label: str
    value: Value
    unit: str = ""
    """INR, USD, %, x, shares, days, or empty."""
    how: str = ""
    """The formula or the place it comes from, in a few words. A label and a `how` hold no data."""


class Table(_Shown):
    title: str
    columns: list[str]
    rows: list[list[Value]]
    units: list[str] = []
    told: bool = False
    """Holds headlines, which are other people's words. No model is shown it."""


class Chart(_Shown):
    title: str
    kind: Literal["line", "bar", "area", "candles", "scatter", "heat", "pie"] = "line"
    x: list[Value]
    series: dict[str, list[Value]]
    """Name to values, each as long as x. For candles: open, high, low, close."""
    unit: str = ""
    marks: Annotated[list[dict], BeforeValidator(lambda v: plain(v))] = []
    """Points or levels to draw: {"x": .., "y": .., "label": ".."}."""


class Answer(_Shown):
    """What a capability returns. Order matters: the first facts and tables are shown first."""

    headline: str
    """One plain sentence that gives the result."""
    facts: list[Fact] = []
    tables: list[Table] = []
    charts: list[Chart] = []
    notes: list[str] = []
    """Limits and assumptions the reader must know."""
    files: list[str] = []
    """Ids from the file store."""
    data: Annotated[dict, BeforeValidator(lambda v: plain(v))] = {}
    """The same result for other code to use. Plain JSON."""
    status: Literal["ok", "partial", "stale"] = "ok"
    reason_code: str = ""
    """Why it is partial or stale."""
    output_class: OutputClass = "calculation"
    as_of: datetime | date | None = None
    market: str = "IN"
    sources: list[SourceRef] = []
    """Leave empty: sources handed out by `ctx.data` and `ctx.source` are added by themselves."""

    @model_validator(mode="after")
    def _say_why(self) -> Self:
        if self.status != "ok" and not self.reason_code:
            self.reason_code = self.status
        return self


@dataclass(frozen=True)
class Limits:
    """What holds for a figure also holds for everything that is made from it."""

    status: Literal["ok", "partial", "stale"] = "ok"
    reason_code: str = ""
    output_class: OutputClass = "data"
    as_of: datetime | None = None

    @classmethod
    def of(cls, a: Answer) -> Self:
        return cls(a.status, a.reason_code, a.output_class, a.as_of and moment(a.as_of))

    def saved(self) -> dict:
        return {**vars(self), "as_of": self.as_of and self.as_of.isoformat()}

    @classmethod
    def read(cls, saved: dict) -> Self:
        at = saved["as_of"]
        return cls(**{**saved, "as_of": at and datetime.fromisoformat(at)})


def moment(at: datetime | date) -> datetime:
    if isinstance(at, datetime):
        return at if at.tzinfo else at.replace(tzinfo=UTC)
    return datetime.combine(at, time(), UTC)


class CannotDo(Exception):
    """The input makes no sense or something is missing. The text is shown to the user."""

    def __init__(
        self, reason: str, reason_code: str = "input", status: Gap = "not_evaluable"
    ) -> None:
        super().__init__(reason)
        self.reason, self.reason_code = reason, reason_code
        self.status: Gap = "not_evaluable" if status in HAS_VALUE else status


@dataclass(frozen=True)
class Capability:
    id: str
    service: str
    title: str
    does: str
    takes: type[Given]
    run: Callable[[Context, Any], Answer]
    items: tuple[str, ...] = ()
    """Keys from the item catalogue that this makes work, fully or in part."""
    sample: dict | Callable[[], dict] = field(default_factory=dict)
    """The example, or what works it out on the day it is shown when it names days ahead."""
    writes: bool = False
    """Changes the user's own records. Never offered to a model or an outside app by itself."""
    private: bool = False
    """Reads or returns holdings, trades or money details. Never offered to outside apps."""
    feature: str = "fact_display"
    """The row of core.policy.FEATURES that decides who may use it."""
    slow: bool = False
    """Takes minutes: it runs in the background queue."""
    explains: bool = True
    """A model may put the result into words if the person asks. Not for the news: a model can
    turn a headline round, and no check of code would see it."""
    kept_closed_by: dict = field(default_factory=dict)
    """For one that writes: the values that keep what it saves from every model. Without them it
    cannot take a figure that no model may see (Context.complete). Such a note does not follow a
    file, so it is closed from the start also when the file is open today."""
    keeps_rights: bool = False
    """For one that writes: every row it saves keeps its sources (services/rights.py), so a figure
    that no model may see stays closed there."""
    not_for_a_model: Callable[[dict], str] | None = None
    """For one that writes: why it refuses these values from a model, or "". Looked at before the
    person is asked, so that nobody says yes to what is then refused."""
    remade: datetime | None = None
    """When it began to say something more, or something else, for the same values. An answer from
    before that is out of date (web/fresh.py), so that no page draws half of it."""

    @property
    def example(self) -> dict:
        return self.sample() if callable(self.sample) else self.sample


CAPABILITIES: dict[str, Capability] = {}
KEPT_WITH = ("store", "display_owner", "display_others", "ai_process", "derive")
BY_RIGHTS = "rights:keep"


def capability(**about: Any) -> Callable:
    """Registers the function. Its second argument's type is the input form."""

    def wrap(run: Callable) -> Callable:
        import typing

        hints = typing.get_type_hints(run)
        takes = about.pop("takes", None) or next(
            t for n, t in hints.items() if n != "return" and isinstance(t, type)
            and issubclass(t, Given)
        )  # fmt: skip
        made = Capability(run=run, takes=takes, sample=about.pop("example", {}), **about)
        if (old := CAPABILITIES.get(made.id)) and _place(old.run) != _place(run):
            raise ValueError(f"two capabilities are called {made.id}")
        CAPABILITIES[made.id] = made
        return run

    return wrap


def _place(run: Callable) -> tuple[str, str]:
    return run.__module__, run.__qualname__


class _Tracked:
    """Hands every question to the data engine and remembers where the answers came from."""

    def __init__(self, data: Any, remember: Callable[[SourceRef], object]) -> None:
        self._data, self._remember = data, remember
        self.was_asked = False

    def __getattr__(self, name: str) -> Any:
        asked = getattr(self._data, name)
        if not callable(asked):
            return asked

        def ask(*args: object, **more: object) -> object:
            self.was_asked = True
            found = asked(*args, **more)
            self._note(found)
            return found

        return ask

    def _note(self, found: object) -> None:
        if isinstance(source := getattr(found, "source", None), SourceRef):
            self._remember(source)
        if isinstance(found, dict):
            for value in found.values():
                self._note(value)
        elif isinstance(found, (list, tuple)):
            for value in found:
                self._note(value)
        elif isinstance(found, BaseModel) and not isinstance(source, SourceRef):
            raise RuntimeError(f"the data engine gave a {type(found).__name__} without a source")


def _name(ref: SourceRef) -> tuple:
    return ref.provider, ref.dataset, ref.hash, ref.rights


class Context:
    """What a capability may use. Made fresh for each run."""

    def __init__(
        self, run: Run, data: Data, prefix: str = "", *, typed: str | None = None
    ) -> None:  # fmt: skip
        """`prefix` keeps the steps of several capabilities in one run apart. `typed`: when an
        agent chooses the values, what the person wrote to it (services/outgoing.py)."""
        self.prefix = prefix
        self.run, self.db, self.tenant_id = run, run.db, run.tenant_id
        self.sources: dict[tuple, SourceRef] = {}
        self.outgoing = Outgoing(data, self, typed)
        self._tracked = _Tracked(self.outgoing, self.source)
        self.data: Data = self._tracked  # type: ignore[assignment]
        self._calls = 0
        self._heard: list[SourceRef] = []
        self.limits: list[Limits] = []
        self._put_in: list[SourceRef] = []
        self.filled = False
        """Code put values of another result into the given ones."""
        self._brought: tuple[SourceRef, ...] = ()
        self._outer: Capability | None = None
        self.practised: Sequence[dict] = ()
        """In a practice account: the purchases it has ordered already, for the check before a
        trade (services/risk/room.py of_practice). Real orders stand in the log of the checks."""

    @property
    def user_id(self):
        return self.run.row["user_id"]

    @property
    def is_practice(self) -> bool:
        """The service that the person started works with virtual money."""
        return self._outer is not None and self._outer.feature == "private_paper_trading"

    @property
    def user_class(self) -> str:
        return self.run.row["input"].get("user_class", "tester")

    @contextmanager
    def space(self, made_from: Iterable[SourceRef] | None = None) -> Iterator[psycopg.Connection]:
        """The user's own tables: `with ctx.space() as conn:`. A row that is read brings its
        sources along. A row that is written keeps those of everything read so far, or, when the
        service says so in `made_from`, only these and the ones its values came with."""
        read = self.sources.values() if made_from is None else (*self._brought, *made_from)
        with (
            self.db.space(self.tenant_id) as conn,
            rights.follow(self.db, conn, self.source, read),
        ):
            yield conn

    def source(self, ref: SourceRef) -> SourceRef:
        self._heard.append(ref)
        self.sources.setdefault(_name(ref), ref)
        return ref

    def own(self, what: str) -> SourceRef:
        """Marks something the user typed or uploaded as a source."""
        return self.source(
            SourceRef(
                provider="you", dataset=what, retrieved_at=datetime.now(UTC), licence_id="own",
                rights=OWN,
            )
        )  # fmt: skip

    def progress(self, text: str) -> None:
        self.run.progress(text)

    def step(self, name: str, do: Callable[[], dict], asked: dict | None = None) -> dict:
        """Work that must not be done twice, such as a web request. Must return plain JSON."""
        self._calls += 1
        key = f"{self.prefix}step:{self._calls}:{name}"

        def once() -> dict:
            heard, limits = len(self._heard), len(self.limits)
            return {
                "value": plain(do()),
                "sources": [plain(s.model_dump()) for s in
                            {_name(s): s for s in self._heard[heard:]}.values()],
                "limits": [m.saved() for m in self.limits[limits:]], "calls": self._calls,
            }  # fmt: skip

        known = len(self.limits)
        saved = self.run.note(key, "tool", name, asked or {}, once)["response"]
        # A run that goes on does not do the work again, but must know the same rights and limits,
        # and count on from the same step.
        del self.limits[known:]
        self.take_over(saved["sources"], saved["limits"])
        self._calls = saved["calls"]
        return saved["value"]

    def take_over(self, sources: list[dict], limits: list[dict]) -> None:
        """What was saved with a value goes along with the value."""
        for source in as_now(self.db, self.tenant_id, sources):
            self.source(source)
        self.limits += [Limits.read(m) for m in limits]

    def put_in(self, sources: list[dict], limits: list[dict]) -> None:
        """A figure of another result was put into the values by code. Its rights hold for all
        that is made from it, and for what is written down with it."""
        self.filled = True
        self._put_in += as_now(self.db, self.tenant_id, sources)
        self.take_over(sources, limits)

    def files_read(self) -> list[dict]:
        """The files among its sources, in the form that is saved."""
        return rights.saved(s for s in self.sources.values() if is_file(s))

    @property
    def from_files(self) -> bool:
        """Something put in comes from a file, whose owner may close it later."""
        return any(is_file(s) for s in self._put_in)

    def saved_as(self) -> SourceRef | None:
        """The source of what is written down with figures that were put in: the strictest rights
        of all. None when nothing was put in."""
        if not self._put_in:
            return None
        first, *_ = self._put_in
        rights = {
            n: all(getattr(s.rights, n) for s in self._put_in) for n in KEPT_WITH
        }  # fmt: skip
        names = ", ".join(sorted({s.provider for s in self._put_in}))
        return first.model_copy(update={"provider": names, "rights": Rights(**rights)})

    def complete(self, held: Capability, given: dict) -> dict:
        """All values that a writing capability will use, also those nobody named. Figures that
        were put in make them stricter, or the capability does not get them."""
        if not held.writes:
            return given
        if source := self.saved_as():
            if not source.rights.store:
                raise CannotDo(
                    f"the terms of {source.provider} do not allow keeping its figures", BY_RIGHTS
                )
            is_shut = not source.rights.ai_process
            if (is_shut or self.from_files) and not held.keeps_rights:
                if is_shut and not held.kept_closed_by:
                    raise CannotDo(
                        f"{held.title} would let a later question show a model a figure that no "
                        f"model may see. If you want it saved, type it in yourself", BY_RIGHTS
                    )  # fmt: skip
                given = {**given, **held.kept_closed_by}
        return self._checked(held, given).model_dump(mode="json")

    def call(self, capability_id: str, **given: object) -> Answer:
        """Uses another capability. Its sources and limits become those of this run too."""
        from finbuzz.services.registry import get

        held = get(capability_id)
        if held is None:
            raise KeyError(capability_id)
        # Checked once for the outer capability, so the inner one may not do more than that.
        outer = self._outer
        if outer is None or (held.writes and not outer.writes):
            raise RuntimeError(f"{capability_id} changes records; it must be a step of its own")
        if held.private and not outer.private:
            raise RuntimeError(f"{outer.id} uses {capability_id}, so it must be private too")
        found = self._do(held, given)
        self.limits.append(Limits.of(found))
        return found

    def set_aside(self) -> None:
        """What the last `call` found is not part of the answer: it was read and left out. Its
        age must not date the answer. Its sources stay listed."""
        self.limits.pop()

    def finish(self, held: Capability, given: dict) -> Answer:
        """The whole answer. Nothing used on the way is forgotten or made to look better."""
        self._outer = held
        found = self._do(held, given)
        if not self.sources:
            nothing = "; nothing was found in the data" if self._tracked.was_asked else ""
            self.own(f"the values you entered{nothing}")
        limits = (Limits.of(found), *self.limits)
        worst = max(limits, key=lambda m: HAS_VALUE.index(m.status))
        days = [m.as_of for m in limits if m.as_of]
        return found.model_copy(
            update={
                "sources": list(self.sources.values()), "status": worst.status,
                "reason_code": worst.reason_code,
                "output_class": strictest(m.output_class for m in limits),
                "as_of": min(days) if days else None,
            }
        )  # fmt: skip

    def _do(self, held: Capability, given: dict) -> Answer:
        if not policy.FEATURES[held.feature]:
            raise CannotDo(
                f"{held.title} is built but switched off until it is legally cleared",
                f"feature:{held.feature}", "blocked_gate",
            )  # fmt: skip
        before, self._brought = self._brought, tuple(self.sources.values())
        try:
            found = held.run(self, self._checked(held, self.complete(held, given)))
        finally:
            self._brought = before
        for source in found.sources:
            self.source(source)
        return found

    def _checked(self, held: Capability, given: dict) -> Given:
        try:
            return held.takes.model_validate(given)
        except ValidationError as error:
            first = error.errors()[0]
            # A rule for the whole input, such as "one of the two", names no field.
            said = [held.title, ".".join(map(str, first["loc"])),
                    first["msg"].removeprefix("Value error, ")]  # fmt: skip
            raise CannotDo(": ".join(filter(None, said)), "bad_nested_input") from None

    def may(self, use: Use) -> bool:
        return all(getattr(s.rights, use) for s in self.sources.values())

    def open_to_a_model(self) -> None:
        """Raises DataGap when a source of this run may not go to a hosted model."""
        if not self.may("ai_process"):
            barred = sorted({s.provider for s in self.sources.values() if not s.rights.ai_process})
            raise DataGap(
                "right_missing:ai_process",
                f"data from {', '.join(barred)} may not be sent to a hosted model. "
                "You can allow it on the Sources page",
                "not_entitled",
            )

    def model(
        self, task_class: str, prompt: str, text: str, *, answer: type[BaseModel] | None = None,
        effort: Literal["low", "medium", "high"] = "low", max_output_tokens: int = 1500,
    ) -> dict:  # fmt: skip
        """One model call on what this run has read so far. Returns {"text":.., "data":..}.

        Refused when a source of this run may not go to a hosted model.
        """
        from finbuzz.models.contracts import ONLY_YOU, Request

        self.open_to_a_model()
        if self.run.row["input"].get("by_itself"):
            raise CannotDo(ONLY_YOU, "only_you")
        self._calls += 1
        words = self.run.prompt(prompt)
        done = self.run.model(
            f"{self.prefix}model:{self._calls}:{digest(prompt, text)}",
            Request(
                task_class=task_class, system=words.text, answer=answer, effort=effort,
                messages=[{"role": "user", "content": text}], privacy=self.run.row["privacy"],
                max_output_tokens=max_output_tokens,
            ),
            words,
        )  # fmt: skip
        return {**done["response"], "model": done["name"], "qualified": done["qualified"]}


def as_now(db: Database, tenant_id: UUID, sources: list[dict]) -> list[SourceRef]:
    """Saved sources with the rule of today: the person may have closed a file since."""
    read = [SourceRef.model_validate(s) for s in sources]
    if not any(is_file(s) for s in read):
        return read
    with db.space(tenant_id) as conn:
        return rights.now(conn, read)


def digest(*asked: object) -> str:
    """Part of a step's name, so that an answer to an older question is never read back."""
    return hashlib.sha256(json.dumps(plain(asked)).encode()).hexdigest()[:12]


def plain(value: object) -> Any:
    """JSON without surprises: exact decimals stay text, dates are ISO, "no number" is null."""
    return json.loads(json.dumps(_clean(value), default=str, allow_nan=False))


def _clean(value: object) -> object:
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    # A numpy array, or one numpy number.
    return _clean(value.tolist()) if hasattr(value, "tolist") else _value(value)
