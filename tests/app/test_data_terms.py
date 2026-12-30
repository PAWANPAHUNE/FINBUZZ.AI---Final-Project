"""What the terms of a source do not allow to keep leaves the record of a run after a day."""

# ruff: noqa: F811
from __future__ import annotations

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from finbuzz.core.contracts import Rights
from finbuzz.harness import runs

from .conftest import member
from .data_help import market  # noqa: F401
from .fake_data import ALL_RIGHTS, FakeData
from .service_help import run_capability

NOT_STORED = ALL_RIGHTS.model_copy(update={"store": False})
NOT_DERIVED = ALL_RIGHTS.model_copy(update={"derive": False})
MARK = 98765.4


def _data(rights: Rights) -> FakeData:
    made = FakeData(rights=rights)
    made.share("INFY", closes=[MARK] * 3)
    return made


def _look(db, user, rights: Rights) -> dict:
    given = {"symbol": "INFY", "start": "2024-01-01", "end": "2024-01-03"}
    return run_capability(db, user, "data.prices", given, data=_data(rights))


@pytest.fixture
def clear(settings, owner):
    """Runs as the fetch program does, after some days."""

    def go(days: float) -> int:
        owner.execute("UPDATE runs SET finished_at = finished_at - make_interval(hours => %s), "
                      "created_at = created_at - make_interval(hours => %s)",
                      (round(24 * days),) * 2)  # fmt: skip
        with psycopg.connect(settings.fetcher_url, row_factory=dict_row) as conn:
            return conn.execute("SELECT market.clear_unkept() AS n").fetchone()["n"]

    return go


def _all(owner) -> str:
    return str(owner.execute("SELECT result, partial, reason FROM runs").fetchall()) + str(
        owner.execute("SELECT request, response FROM run_steps").fetchall()
    )


def test_figures_that_may_not_be_kept_are_removed_after_a_day(db, founder, owner, clear) -> None:
    kept, gone = _look(db, founder, ALL_RIGHTS), _look(db, founder, NOT_STORED)
    assert "removed after a day" in str(gone["result"]["payload"]["notes"])
    assert "removed after a day" not in str(kept["result"]["payload"]["notes"])
    assert clear(0.5) == 0 and clear(0.6) == 1 and clear(3) == 0
    after = runs.read(db, founder, gone["id"])
    assert after["result"]["payload"] is None and after["result"]["reason_code"] == runs.NOT_KEPT
    assert "do not allow keeping" in after["reason"]
    assert runs.replay(after)["same"] is False
    assert runs.read(db, founder, kept["id"])["result"]["payload"]


def test_a_run_that_holds_such_figures_only_in_a_step_is_emptied_too(
    db, founder, owner, clear
) -> None:
    """A workflow or an agent keeps the answers of its parts in its steps."""
    parent = run_capability(db, founder, "sums.loan", {
        "amount": 100000, "yearly_rate": 9, "months": 60})  # fmt: skip
    source = _data(NOT_STORED).ref("prices:INFY").model_dump(mode="json")
    for kind, held in (("tool", {"value": MARK, "sources": [source]}), ("model", {"text": MARK})):
        owner.execute(
            "INSERT INTO run_steps (tenant_id, run_id, key, kind, name, request, response) "
            "VALUES (%s, %s, %s, %s, 'x', %s, %s)",
            (founder.tenant_id, parent["id"], kind, kind, Jsonb({"messages": [str(MARK)]}),
             Jsonb(held)),
        )  # fmt: skip
    assert clear(2) == 1
    assert str(MARK) not in _all(owner)
    assert runs.read(db, founder, parent["id"])["result"]["payload"] is None


def test_the_fetch_program_still_sees_no_run(settings, db, founder) -> None:
    _look(db, founder, NOT_STORED)
    with psycopg.connect(settings.fetcher_url, autocommit=True) as conn:
        for table in ("runs", "run_steps"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(f"SELECT 1 FROM {table}")


def test_the_page_says_why_the_figures_are_gone(db, owner, asha, clear) -> None:
    from .test_pages_work import user_of

    held = _look(db, user_of(owner, "asha@example.com"), NOT_STORED)
    clear(2)
    page = asha.get(f"/runs/{held['id']}")
    assert page.status_code == 200 and "do not allow keeping" in page.text
    assert "98,765" not in page.text


def test_figures_worked_out_against_the_terms_are_marked_and_not_shown_to_others(
    db, founder, settings, owner
) -> None:
    given = {"symbols": ["INFY"], "years": 3}
    mine = run_capability(db, founder, "data.health", given, data=_data(NOT_DERIVED))
    assert "do not allow working out" in str(mine["result"]["payload"]["notes"])
    ravi = member(settings, owner, "ravi@example.com")
    his = run_capability(db, ravi, "data.health", given, data=_data(NOT_DERIVED))
    assert his["result"]["reason_code"] == "right_missing:derive"
    assert run_capability(db, ravi, "data.health", given, data=_data(ALL_RIGHTS))["result"][
        "payload"
    ]
    # The same data without a calculation needs no such right.
    assert _look(db, ravi, NOT_DERIVED)["result"]["payload"]
