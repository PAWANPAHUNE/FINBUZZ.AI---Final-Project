"""A finished backtest, taken up again: which one is meant, and the same rules on the same days.

Every check of a result starts from here, so that all of them speak of the same test. The prices
are read anew. When their source has corrected them since, the figures differ from the ones that
were shown then, and `Test.changed` says so.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Self
from uuid import UUID

import numpy as np
import psycopg
from pydantic import Field, model_validator

from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.quant import cheats, engine, spec, store, universe
from finbuzz.quant.engine import Tested
from finbuzz.quant.prices import Prices
from finbuzz.quant.robust import Bench, average_share
from finbuzz.quant.spec import Strategy, look_back
from finbuzz.services.kit import CannotDo, Context, Given
from finbuzz.services.saving import readable

NOTHING = "there is no finished backtest"
SAME = 0.005
"""Money. Smaller differences of the account at the end come from rounding."""


class Which(Given):
    run: UUID | None = Field(
        None, description="Id of the run of a backtest. The page of a backtest fills it in"
    )
    strategy: str = Field(
        "", max_length=120,
        description="Or the name of a strategy you saved: the newest test of its newest version",
    )  # fmt: skip
    try_id: int | None = Field(
        None, ge=1, description="Or the number of one test, as its evidence page shows it"
    )

    @model_validator(mode="after")
    def _one(self) -> Self:
        if sum((self.run is not None, bool(self.strategy), self.try_id is not None)) != 1:
            raise ValueError("name one test: by its run, its strategy or its number")
        return self


@dataclass(frozen=True)
class Chosen:
    try_id: int
    version_id: UUID
    strategy_id: UUID
    name: str
    version: int
    family: str
    strategy: Strategy
    start: date
    end: date
    cash: Decimal
    summary: dict
    """What the test showed then. Without figures when their source does not allow keeping any."""
    returns_file: str | None

    @property
    def title(self) -> str:
        return f"{self.name}, version {self.version}"

    @property
    def years(self) -> float:
        return (self.end - self.start).days / 365


def chosen(ctx: Context, given: Which) -> Chosen:
    """Found once, so that a run that goes on after a new test still speaks of the same one."""
    held = ctx.step("which test", lambda: _find(ctx, given))
    return Chosen(
        try_id=held["id"], version_id=UUID(held["version_id"]),
        strategy_id=UUID(held["strategy_id"]), name=held["name"], version=held["version"],
        family=held["family"], strategy=spec.build(held["spec"]),
        start=date.fromisoformat(held["start_day"]), end=date.fromisoformat(held["end_day"]),
        cash=Decimal(str(held["params"]["cash"])), summary=held["summary"],
        returns_file=held["returns_file"],
    )  # fmt: skip


def _find(ctx: Context, given: Which) -> dict:
    with ctx.space() as conn:
        if given.run:
            number = of_run(conn, given.run)
        elif given.strategy:
            newest = store.versions(conn, given.strategy)[-1]
            number = newest_test(conn, newest["id"])
            if number is None:
                raise CannotDo(
                    f"version {newest['version']}, the newest of {newest['name']}, was not tested "
                    "yet. Backtest it first", "not_tested", "missing",
                )  # fmt: skip
        else:
            number = given.try_id
        row = conn.execute(
            "SELECT * FROM quant_tries WHERE id = %s AND kind = 'test'", (number,)
        ).fetchone()
        if row is None:
            raise CannotDo(f"{NOTHING} of yours with this number", "not_found", "missing")
        version, _ = store.read_version(conn, row["version_id"])
    about = {k: version[k] for k in ("name", "version", "spec", "strategy_id")}
    return readable({**row, **about})


def of_run(conn: psycopg.Connection, run_id: UUID) -> int | None:
    """The test that a run made, in a workflow too, or that a check of a test started from."""
    row = conn.execute(
        "SELECT coalesce((SELECT max(id) FROM quant_tries WHERE run_id = %(run)s AND kind = "
        "'test'), (SELECT max((result #>> '{payload,data,try_id}')::bigint) FROM runs "
        "WHERE id = %(run)s AND status = 'done')) AS id", {"run": run_id},
    ).fetchone()  # fmt: skip
    if row["id"] is None:
        raise CannotDo(f"{NOTHING} in this run", "not_found", "missing")
    return row["id"]


def newest_test(conn: psycopg.Connection, version_id: UUID) -> int | None:
    return conn.execute(
        "SELECT max(id) AS id FROM quant_tries WHERE version_id = %s AND kind = 'test'",
        (version_id,),
    ).fetchone()["id"]


@dataclass(frozen=True)
class Test:
    __test__ = False  # Its name looks like a test to pytest.

    bench: Bench
    tested: Tested
    average: np.ndarray
    """The average share on each day of the test, 0 on the first."""
    changed: str
    """What differs from the figures that were shown then. Empty: nothing."""

    @property
    def prices(self) -> Prices:
        return self.bench.prices


def tested(
    ctx: Context, test: Chosen, others: tuple[Strategy, ...] = (),
    on_run: Callable[[], object] | None = None,
) -> Test:  # fmt: skip
    """`others`: the variations that will run on the same prices, so enough older days are read
    for the one that looks back furthest."""
    widest = max((test.strategy, *others), key=look_back)
    prices = universe.load(ctx, widest, test.start, test.end)
    store.allowed(ctx, "derive")
    if found := cheats.same_when_cut(test.strategy, prices):
        raise CannotDo(f"these prices would let the rules see the future, so there is no result: "
                       f"{'; '.join(found)}", "future_data")  # fmt: skip
    bench = Bench(test.strategy, prices, universe.Charges(ctx, test.strategy), cash=test.cash,
                  on_run=on_run)  # fmt: skip
    made = engine.run(test.strategy, prices, cash=test.cash, bill=bench.bill)
    bench.keep(made)
    return Test(bench, made, average_share(prices), _changed(test, made))


def _changed(test: Chosen, made: Tested) -> str:
    then, now = test.summary.get("final"), float(made.value[-1])
    if then is None or abs(then - now) <= SAME:
        return ""
    return ("The prices were corrected by their source after this backtest, so its account ends "
            "at another value now. All figures here rest on the prices of today.")  # fmt: skip


def shut(ctx: Context) -> None:
    """Figures of older tests rest on prices that most sources let no model read. What a table of
    ours holds does not say whose prices they were, so none of it goes to a model."""
    ctx.source(SourceRef(
        provider="your saved tests", dataset="their figures", retrieved_at=datetime.now(UTC),
        licence_id="saved-tests",
        rights=Rights(store=True, display_owner=True, derive=True, ai_process=False),
    ))  # fmt: skip
