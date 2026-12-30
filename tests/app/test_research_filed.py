"""The figures of a results page in the accounts: named, compared, and never mixed. Made up."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date

import pytest

from finbuzz import sandbox
from finbuzz.files import store
from finbuzz.services.research import filed

from .fake_data import FakeData
from .memory_help import home  # noqa: F401
from .research_help import do, put, rows, world  # noqa: F401
from .test_files_results_page import page

END = date(2025, 3, 31)
needs_box = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")


@pytest.mark.parametrize(
    ("statement", "label", "name"),
    [
        ("Balance sheet", "Trade  receivables, current", "receivables"),
        ("Balance sheet", "Trade receivables, non-current", ""),
        ("Financial results", "Total Assets", ""),
        ("Financial results", "Total profit (loss) for period", "net_profit"),
        ("Cash flow statement", "Net cash flows from (used in) operating activities",
         "operating_cash_flow"),
    ],
)  # fmt: skip
def test_a_row_counts_only_under_its_own_name_in_its_own_statement(statement, label, name):
    assert filed._name(statement, label)[0] == name


def test_what_differs_by_more_than_one_percent_is_named():
    pages = filed.FromPages(years={END: {"revenue": 100e7, "net_profit": 9e7, "equity": 50e7}})
    held = {END: {"revenue": 100.5e7, "net_profit": 8e7}}
    table, compared, differ = filed.beside(pages, held, {"net_profit": "profit of the year"})
    assert (compared, differ) == (2, 1)
    assert table.rows == [["Profit of the year", "2025-03-31", 9.0, 8.0, 12.5]]
    assert filed.beside(pages, {}, {}) == (None, 0, 0)


@pytest.fixture
def toys() -> FakeData:
    """The data has sales of 36,000 crore, as the page has, and a profit of 800 crore."""
    fake = FakeData()
    fake.share("MADEUP", name="Made Up Toys Limited", sector="Consumer Cyclical")
    for name, value in (("revenue", 36e10), ("net_profit", 8e9)):
        fake.figure("MADEUP", name, END, value, known_on=date(2025, 5, 30))
    return fake


@pytest.fixture
def results(db, founder, put):
    def save(basis: str) -> str:
        text = page(basis, "Fourth quarter", "Audited", "01-04-2024", "31-03-2025", "01-01-2025",
                    "31-03-2025").replace(b"28-01-2026", b"28-05-2025")  # fmt: skip
        return str(store.save(db, founder, "r.html", text, privacy="local").id)

    return save


def _report(do, toys, results, basis: str) -> tuple[list, str]:
    made = do("research.save_filing", {"file": results(basis)}, data=toys)
    assert made["result"]["payload"]["data"]["figures"] > 0, made["reason"]
    run = do("research.company", {"symbol": "MADEUP", "known_on": "2025-06-20"}, data=toys)
    differ = rows(run, "Where your results page and the data differ")
    return differ, " ".join(run["result"]["payload"]["notes"])


@needs_box
def test_the_page_of_the_group_is_compared_and_each_difference_named(do, toys, results):
    differ, notes = _report(do, toys, results, "Consolidated")
    assert len(differ) == 1 and differ[0][1:] == ["2025-03-31", 900.0, 800.0, 12.5]
    assert "2 yearly figures were compared" in notes and "1 differ" in notes


@needs_box
def test_a_page_of_the_company_alone_is_never_put_into_the_accounts_of_the_group(
    do, toys, results
):  # fmt: skip
    del toys._figures[-1]
    _, notes = _report(do, toys, results, "Standalone")
    assert "because the data does not have them" not in notes


@needs_box
def test_what_the_data_lacks_comes_from_the_page_of_the_group(do, toys, results):
    del toys._figures[-1]
    _, notes = _report(do, toys, results, "Consolidated")
    assert "because the data does not have them" in notes and "Mar 2025" in notes


@needs_box
def test_a_day_before_the_page_was_public_does_not_see_it(do, toys, results):
    do("research.save_filing", {"file": results("Consolidated")}, data=toys)
    day = date(2025, 5, 20)
    for name, value in (("revenue", 36e10), ("net_profit", 8e9)):
        toys.figure("MADEUP", name, END, value, known_on=day)
    run = do("research.company", {"symbol": "MADEUP", "known_on": day.isoformat()}, data=toys)
    assert not rows(run, "Where your results page and the data differ")
