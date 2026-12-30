"""A small file that somebody made to hurt the checker must not hold up the worker."""

from __future__ import annotations

import signal
from collections.abc import Callable

import pytest

from finbuzz.files.reader import Document, Table
from finbuzz.harness import proof, proof_figures

COMPANY = "Orion Foods Limited"
SECONDS = 5
MANY = 3_000


def _document(rows: list[list[str]]) -> Document:
    table = Table(page=1, place="", rows=list(enumerate(rows, start=1)))
    return Document(kind="csv", tables=[table])


def _within(seconds: int, work: Callable):
    """Counted in the time of this program, so that a busy machine changes nothing."""

    def late(*_):
        raise TimeoutError

    old = signal.signal(signal.SIGVTALRM, late)
    signal.setitimer(signal.ITIMER_VIRTUAL, seconds)
    try:
        return work()
    finally:
        signal.setitimer(signal.ITIMER_VIRTUAL, 0)
        signal.signal(signal.SIGVTALRM, old)


@pytest.mark.parametrize("rows", [
    [["", "", "x"]] * MANY,
    [["", "FY2025", "x"]] * MANY,
    [*[["Some words of a title"]] * MANY, ["", "FY2025"], *[["Item cost", "5"]] * MANY],
    [["", "FY2025"], *[["Total assets (Rs in crore)"], ["Item cost", "5"]] * MANY],
    [["", "FY2025"], ["Total cost", "5"], *[["India"]] * MANY, *[["Item cost", "5"]] * MANY],
    [["", "FY2025"], *[["Item cost", *["5"] * 99]] * MANY],
    [["", *[f"FY20{i:02}" for i in range(25, 99)]]] + [["Item cost", *["5"] * 74]] * MANY,
], ids=["headers", "dated headers", "titles", "sections", "one long section", "cells",
        "figures"])  # fmt: skip
def test_a_table_of_many_rows_is_read_quickly(rows) -> None:
    _within(SECONDS, lambda: proof_figures.read(_document(rows), "f", COMPANY))


def test_many_labels_do_not_slow_down_a_long_text() -> None:
    rows = [["(Rs in crore)"], ["", "FY2025"], ["Revenue", "5"]]
    rows += [[f"Item number {i} cost", "5"] for i in range(MANY)]
    known = proof_figures.read(_document(rows), "f", COMPANY)
    text = "It rose again. " * 500 + "Orion Foods revenue was Rs 5 crore in FY2025."

    found = _within(SECONDS, lambda: proof.check(text, known))

    assert [f.ok for f in found] == [True]


def test_a_header_that_never_ends_gives_no_figures() -> None:
    rows = [["(Rs in crore)"], *[["", "x"]] * 9, ["", "FY2025"], ["Revenue", "5"]]
    assert proof_figures.read(_document(rows), "f", COMPANY) == []
