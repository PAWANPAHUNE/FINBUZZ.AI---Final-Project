"""Long statements: read in a time that grows with the rows, and stopped when it takes too long."""

from __future__ import annotations

import time
from decimal import Decimal

import pytest

from finbuzz import sandbox
from finbuzz.files import apart, fund_statement, holdings
from finbuzz.files.reader import Document, Page, Table

from .statements import F

ROWS = 8_000
SECONDS = 8
"""Of this program's own time. Adding up again for each row took 25 seconds and more."""
HEAD = ["Instrument", "Qty.", "Avg. cost", "LTP", "Cur. val"]


def _table(rows: list[list[str]]) -> Document:
    rows = [HEAD, *rows]
    return Document(kind="csv", tables=[Table(page=1, place="", rows=list(enumerate(rows, 1)))])


def _timed(work):
    start = time.process_time()
    found = work()
    assert time.process_time() - start < SECONDS
    return found


@pytest.mark.parametrize("every", [0, 2])
def test_a_long_statement_is_read_quickly(every: int) -> None:
    rows, total = [], 0
    for i in range(ROWS):
        if every and i % every:
            rows.append(["Grand total", "", "", "", str(total)])
        else:
            rows.append([f"S{i}", "1", "1", "1", "1"])
            total += 1
    found = _timed(lambda: holdings.read(_table(rows)))
    assert len(found.holdings) == total and found.reconciled
    assert len(found.totals) == ROWS - total


def test_a_long_fund_statement_is_read_quickly() -> None:
    line = f"1 / 2 {F} X1-Some Fund 50.00 1.000 31-Mar-2026 10.0 10.00 CAMS\nTotal 50.00 10.00"
    text = "\n".join([line] * (ROWS // 2))
    document = Document(kind="text", pages=[Page(number=1, text=text)])
    found = _timed(lambda: fund_statement.read(document))
    assert len(found.holdings) == ROWS // 2 and found.totals[-1].counted == 5 * ROWS


def test_a_total_after_a_repeated_sheet_counts_each_holding_once() -> None:
    first = [HEAD, ["AAA", "2", "5", "6", "12"], ["Total", "", "", "", "12"]]
    second = [*first[:2], ["BBB", "1", "5", "6", "6"], ["Grand total", "", "", "", "18"]]
    tables = [
        Table(page=n, place=f"S{n}", rows=list(enumerate(rows, 1)))
        for n, rows in enumerate((first, second), 1)
    ]
    found = holdings.read(Document(kind="xlsx", tables=tables))
    assert [(t.stated, t.counted) for t in found.totals] == [(12, 12), (18, 18)]


# In a process of its own

needs_box = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")


@needs_box
def test_the_box_gives_the_same_as_reading_it_here() -> None:
    document = _table([["AAA", "2", "5", "6", "12.345678901234567890123"], ["", "", "", "", "9"]])
    assert apart.holdings(document) == holdings.read(document)


@needs_box
def test_a_statement_that_takes_too_long_is_stopped(monkeypatch) -> None:
    monkeypatch.setattr(apart, "_SCRIPT", "while True: pass")
    start = time.monotonic()
    with pytest.raises(apart.TooLong):
        apart.holdings(_table([["AAA", "2", "5", "6", "12"]]), seconds=2)
    assert time.monotonic() - start < 30 and not sandbox.box.running()


# A row of figures without a name


@pytest.mark.parametrize(("row", "agrees"), [
    (["", "", "", "", "30"], True), (["", "", "", "", "31.5"], False),
    (["", "5", "", "", "30"], True), (["", "4", "", "", "30"], False),
])  # fmt: skip
def test_an_unlabelled_total_is_compared(row, agrees) -> None:
    found = holdings.read(_table([["AAA", "2", "5", "6", "12"], ["BBB", "3", "5", "6", "18"], row]))
    assert found.reconciled is agrees and found.totals and not found.left_out
    assert any("does not add up" in n for n in found.notes) is not agrees


def test_a_holding_that_lost_its_name_is_no_total() -> None:
    rows = [["AAA", "2", "5", "6", "12"], ["BBB", "3", "5", "6", "18"], ["", "4", "5", "6", "24"]]
    found = holdings.read(_table(rows))
    assert [x.why for x in found.left_out] == ["the row names no security"]
    assert found.reconciled and sum(h.quantity for h in found.holdings) == Decimal(5)
