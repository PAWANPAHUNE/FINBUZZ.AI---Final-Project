"""Holdings from a statement go into the journal only as the file gives them. Made-up statements."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from finbuzz import sandbox
from finbuzz.files import store as files
from finbuzz.services import saving

from . import file_samples as make
from .conftest import member
from .fake_data import FakeData
from .form_help import open_form
from .service_help import decide, go_on, run_capability
from .test_pages_work import me  # noqa: F401

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
HEAD = ["Symbol", "ISIN", "Quantity", "Average Price (Rs)", "Current Value (Rs)"]
NAMES = {"INFY": "Infosys", "TCS": "Tata Consultancy", "ITC": "ITC", "HAL": "Hindustan Aero"}


@pytest.fixture
def data(monkeypatch) -> FakeData:
    evening = datetime(2026, 1, 16, 20, tzinfo=saving.ZONES["IN"])
    monkeypatch.setattr(saving, "now", lambda market: evening)
    made = FakeData(today=date(2026, 1, 16))
    for symbol, name in NAMES.items():
        made.share(symbol, start=date(2026, 1, 1), days=10, price=100, name=name)
    return made


@pytest.fixture
def put(db, founder, settings):
    files.use(settings.finbuzz_data_dir)

    def save(rows: list, *, day: str = "Holdings as on 31-12-2025", head: bool = True) -> str:
        top = [[day]] if day else []
        return str(
            files.save(
                db, founder, "made-up.csv", make.csv([*top, *([HEAD] if head else []), *rows])
            ).id
        )

    return save


@pytest.fixture
def take(db, founder, data):
    return lambda user=founder, **given: run_capability(
        db, user, "journal.from_file", given, data=data
    )


def paid(run: dict) -> dict:
    assert run["status"] == "done" and run["result"]["payload"], run["reason"] or run["result"]
    return run["result"]["payload"]


def table(run: dict, title: str) -> list[list]:
    return next((t["rows"] for t in paid(run)["tables"] if t["title"] == title), [])


def journal(db, user, data) -> dict[str, dict]:
    made = run_capability(db, user, "journal.ideas", {}, data=data)
    names = made["result"]["payload"]["tables"][0]["columns"] if paid(made)["tables"] else []
    return {r[names.index("Symbol")]: dict(zip(names, r, strict=True))
            for t in paid(made)["tables"] for r in t["rows"]}  # fmt: skip


def test_holdings_are_open_trades_at_what_was_paid(db, founder, data, put, take) -> None:
    run = take(file=put([["INFY", "", 10, "1,400.50", 15000], ["TCS", "", 5, 3000, 16000]]))
    rows = table(run, "In your journal now")
    assert [r[:3] for r in rows] == [["INFY", 10, 1400.5], ["TCS", 5, 3000]]
    said = " ".join(paid(run)["notes"])
    assert "31 Dec 2025" in said and "does not say when you bought" in said and "No stop" in said
    seen = run_capability(db, founder, "journal.idea", {"idea": rows[0][-1]}, data=data)
    facts = {f["label"]: f["value"] for f in paid(seen)["facts"]}
    assert (facts["Held now"], facts["Average entry"]) == (10, 1400.5)


def test_twice_the_same_file_and_what_is_open_already_change_nothing(put, take, db, data, founder):
    file = put([["INFY", "", 10, 1400, 15000]])
    take(file=file)
    again = take(file=file)
    assert table(again, "In your journal now") == []
    assert table(again, "Left out") == [["INFY", "it is open in your journal already"]]
    other = take(file=put([["INFY", "", 99, 1300, 15000], ["ITC", "", 3, 400, 1200]]))
    assert [r[0] for r in table(other, "In your journal now")] == ["ITC"]
    assert journal(db, founder, data)["INFY"]["Held"] == 10


def test_what_the_file_does_not_say_is_left_out_with_the_reason(put, take) -> None:
    run = take(file=put([
        ["INFY", "", 10, "", 15000], ["TCS", "", "2.5", 3000, 7500], ["NOBODYKNOWS", "", 5, 10, 50],
        ["ITC", "", 3, 400, 1200],
    ]))  # fmt: skip
    why = dict(table(run, "Left out"))
    assert "what you paid" in why["INFY"] and "whole" in why["TCS"]
    assert "NOBODYKNOWS" in why and run["result"]["status"] == "partial"
    assert [r[0] for r in table(run, "In your journal now")] == ["ITC"]


def test_one_share_in_two_rows_is_one_trade_at_the_average(put, take) -> None:
    run = take(file=put([["INFY", "", 10, 1400, 15000], ["INFY", "", 30, 1500, 45000]]))
    assert [r[:3] for r in table(run, "In your journal now")] == [["INFY", 40, 1475]]


def test_you_choose_which_and_from_which_day(put, take) -> None:
    file = put([["INFY", "", 10, 1400, 15000], ["TCS", "", 5, 3000, 16000]])
    run = take(file=file, only=["infy"], held_since="2025-06-02")
    assert [r[0] for r in table(run, "In your journal now")] == ["INFY"]
    assert "2 Jun 2025" in " ".join(paid(run)["notes"])
    assert "WIPRO" in take(file=file, only=["WIPRO"])["reason"]
    assert "future" in take(file=file, held_since="2027-01-01")["reason"]


def test_without_a_day_in_the_file_it_asks_for_one(put, take) -> None:
    file = put([["INFY", "", 10, 1400, 15000]], day="")
    assert "does not say of which day" in take(file=file)["reason"]
    # A bonus between the purchase and the statement would count twice.
    assert "Give the day of the statement" in take(file=file, held_since="2025-06-02")["reason"]
    assert table(
        take(file=file, as_of="2025-12-31", held_since="2025-06-02"), "In your journal now"
    )


def test_a_total_that_does_not_agree_is_asked_about(put, take, db, founder, data, settings) -> None:
    rows = [
        ["INFY", "", 10, 1400, 15000],
        ["TCS", "", 5, 3000, 16000],
        ["Total", "", "", "", 99000],
    ]
    run = take(file=put(rows))
    assert run["status"] == "paused" and "Not saved yet" in run["reason"]
    assert journal(db, founder, data) == {}
    decide(settings, db, founder, run, False)
    assert "you said no" in go_on(db, founder, run["id"], data=data)["reason"]
    assert journal(db, founder, data) == {}


def test_a_file_without_a_currency_is_asked_about(put, take) -> None:
    plain = [name.removesuffix(" (Rs)") for name in HEAD]
    run = take(file=put([plain, ["INFY", "", 10, 1400, 15000]], head=False))
    assert run["status"] == "paused", run["reason"]


def test_nobody_can_take_the_file_of_another(settings, owner, put, take) -> None:
    file = put([["INFY", "", 10, 1400, 15000]])
    assert (
        "no such file"
        in take(user=member(settings, owner, "ravi@example.com"), file=file)["reason"].lower()
    )


def test_the_way_from_the_file_to_the_journal(asha, me, db, data, settings) -> None:  # noqa: F811
    files.use(settings.finbuzz_data_dir)
    rows = make.csv([["Holdings as on 31-12-2025"], HEAD, ["INFY", "", 10, 1400, 15000]])
    file = str(files.save(db, me, "made-up.csv", rows).id)
    run = run_capability(db, me, "files.holdings", {"file": file}, data=data)
    page = asha.get(f"/runs/{run['id']}").text
    assert f'href="/capabilities/journal.from_file?file={file}"' in page
    assert open_form(asha, "journal.from_file", file=file).now["file"] == file
