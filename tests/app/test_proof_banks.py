"""Bank ratios and balances, and tables whose title says "(%)"."""

from __future__ import annotations

import pytest

from finbuzz import sandbox
from finbuzz.files import reader
from finbuzz.harness import proof_figures

from .file_samples import pdf

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
BANK = "Godavari Bank Limited"
HEAD = ["Particulars", "30.09.2026"]
OPEN = "open"


def _read(title: str, *rows: list[str], head: list[str] = HEAD) -> list[tuple[str, str, str]]:
    """Measure, value and unit of each figure. The unit is "open" when the file leaves it open."""
    document = reader.read(pdf([[BANK, title, [head, *rows]]]))
    return [
        (k.metric, str(k.value), OPEN if k.open else k.unit)
        for k in proof_figures.read(document, "f", BANK)
    ]


# fmt: off
@pytest.mark.parametrize(("title", "row", "wanted"), [
    ("Asset quality (Rs in crore)", ["Gross NPA", "1,894"], ("gross npa", "1894", "crore")),
    ("Asset quality (Rs in crore)", ["Gross NPA", "2.25%"], ("gross npa ratio", "2.25", "%")),
    ("Asset quality (Rs in crore)", ["Net NPA (%)", "0.61"], ("net npa ratio", "0.61", "%")),
    ("Asset quality (Rs in crore)", ["GNPA ratio", "2.25"], ("gross npa ratio", "2.25", OPEN)),
    ("Asset quality (Rs in crore)", ["Deposits", "99,100"], ("deposits", "99100", "crore")),
    ("Asset quality (%)", ["Gross NPA", "2.25"], ("gross npa ratio", "2.25", "%")),
    ("Asset quality (%)", ["CRAR", "16.80"], ("capital adequacy", "16.80", "%")),
    ("Asset quality (%)", ["Advances", "84,200"], ("advances", "84200", OPEN)),
    # Both units in one title and none at the row: 2.25 crore or 2.25 percent?
    ("Key figures (Rs in crore, except %)", ["Gross NPA", "2.25"], ("gross npa", "2.25", OPEN)),
    ("Key figures (Rs in crore, except %)", ["Gross NPA (%)", "2.25"],
     ("gross npa ratio", "2.25", "%")),
])
def test_the_percent_sign_tells_the_share_from_the_amount(title, row, wanted):
    assert _read(title, row) == [wanted]


def test_the_nearest_heading_with_a_unit_counts():
    assert _read(
        "Key figures (Rs in crore)", ["Deposits", "99,100"], ["Ratios (%)", ""],
        ["Gross NPA", "2.25"], ["Deposits", "9.1"],
    ) == [("deposits", "99100", "crore"), ("gross npa ratio", "2.25", "%"),
          ("deposits", "9.1", OPEN)]


def test_each_column_keeps_its_own_unit():
    head = ["Particulars", "30.09.2026 (Rs crore)", "30.06.2026 (%)"]
    assert _read("Key figures", ["Gross NPA", "1,894", "2.2"], head=head) == [
        ("gross npa", "1894", "crore"), ("gross npa ratio", "2.2", "%")]
# fmt: on
