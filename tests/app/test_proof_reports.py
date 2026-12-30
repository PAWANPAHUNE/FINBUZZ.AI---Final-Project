"""The checker against whole reports: a wrong pass is much worse than a refusal."""

from __future__ import annotations

from functools import cache

import pytest

from finbuzz import sandbox
from finbuzz.files import reader
from finbuzz.harness import proof, proof_figures
from finbuzz.harness.proof import Known, Missing

from . import file_samples, proof_blind, proof_blind_three, proof_blind_two, proof_probes
from . import proof_reports as made

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
KINDS = {"web": made.web, "pdf": made.pdf}


@cache
def known(kind: str, name: str) -> tuple[Known, ...]:
    return tuple(proof_figures.read(KINDS[kind](made.BODIES[name]), "f"))


def judged(kind: str, name: str, text: str) -> tuple[bool, list]:
    """Whether a reader of this text would be told that all of it is proven."""
    found = [f for f in proof.check(text, known(kind, name)) if f.kind == "number"]
    return bool(found) and all(f.ok for f in found), [(f.text, f.ok, f.why) for f in found]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(("name", "text"), made.WRONG)
def test_no_wrong_sentence_is_proven(kind: str, name: str, text: str) -> None:
    proven, found = judged(kind, name, text)
    assert found and not proven, found


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(("name", "text"), made.RIGHT)
def test_right_sentences_are_proven(kind: str, name: str, text: str) -> None:
    proven, found = judged(kind, name, text)
    assert proven, found


LOOK = [
    ("A", "revenue", "FY2025", "", "5234.60 INR crore"),
    ("A", "net profit", "Q4 FY2025", "", "-35.00 INR crore"),
    ("A", "other income", "FY2025", "", "250 INR lakh"),
    ("A", "net debt", "FY2025", "", "300 INR crore"), ("A", "gross debt", "FY2025", "", None),
    ("B", "revenue", "FY2025", "", None),
    ("B", "revenue", "FY2025", "standalone", "4000 INR crore"),
    ("C", "revenue", "FY2025", "", "5234 INR crore"),
    ("C", "revenue", "Q4 FY2025", "", "1450 INR crore"),
    ("E", "revenue", "FY2025", "", "5000 INR crore"),
    ("E", "net profit", "FY2025", "", "-50 INR crore"),
    ("lakh crore", "revenue", "FY2025", "", "12 INR lakh crore"),
    ("thousands", "revenue", "FY2025", "", "5234 INR thousand"),
    ("subsidiary", "revenue", "FY2025", "", "5000 INR crore"),
    ("target", "revenue", "FY2026", "", None),
    ("restated", "revenue", "FY2024", "", "4400 INR crore"),
    ("two units", "net worth", "FY2025", "", None),
]  # fmt: skip


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(("name", "metric", "when", "basis", "wanted"), LOOK)
def test_the_look_up_follows_the_same_rule(kind, name, metric, when, basis, wanted) -> None:
    found = proof.look_up(known(kind, name), "Orion Foods", metric, when, basis)
    if wanted is None:
        assert isinstance(found, Missing), found
    else:
        assert not isinstance(found, Missing), found
        assert f"{found.value} {found.currency} {found.unit}" == wanted


@cache
def probed(name: str) -> tuple[Known, ...]:
    if name == "sheet":
        document = reader.read(file_samples.csv(proof_probes.SHEET))
    else:
        document = made.web(proof_probes.BODIES[name])
    return tuple(proof_figures.read(document, "f"))


@pytest.mark.parametrize(("name", "right", "text"), proof_probes.SENTENCES)
def test_the_sentences_used_while_the_rules_were_made(name: str, right: bool, text: str) -> None:
    found = [f for f in proof.check(text, probed(name)) if f.kind == "number"]
    assert found and all(f.ok for f in found) == right, found


def test_a_loss_in_brackets_is_not_taken_for_a_footnote() -> None:
    values = {(k.metric, k.period): k.value for k in probed("us")}
    assert values["net profit", "FY2025"] == -210


@cache
def blind(kind: str, name: str) -> tuple[Known, ...]:
    body = next(s.BODIES[name] for s in SETS if name in s.BODIES)
    return tuple(proof_figures.read(KINDS[kind](body.replace("₹", "Rs ").replace("€", "EUR")), "f"))


SETS = (proof_blind, proof_blind_two, proof_blind_three)
REFUSED = tuple(x for s in SETS for x in s.STILL_REFUSED)
BLIND = [
    *((True, *x) for s in SETS for x in s.RIGHT), *((False, *x) for s in SETS for x in s.WRONG),
]  # fmt: skip


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(("right", "name", "text"), BLIND)
def test_the_sentences_written_after_the_rules(kind, right, name, text) -> None:
    right = right and not any(x in text for x in REFUSED)
    found = [f for f in proof.check(text, blind(kind, name)) if f.kind == "number"]
    assert found and all(f.ok for f in found) == right, found


def test_a_figure_of_a_turned_table_names_its_place_in_the_file() -> None:
    figure = next(k for k in blind("web", "turned") if k.metric == "total debt")
    assert (figure.period, figure.place) == ("FY2025", "page 1, table 1, row 2, column 4")


_YEARS = ["Particulars", "2024-25", "2023-24"]
_EXPORTS = [["Revenue", "87,300"], ["Export revenue", "$ 1,052"], ["Net profit", "9,100"]]


@pytest.mark.parametrize(("above", "head", "rows", "text"), [
    (f"{title} (Rs in crore)", _YEARS, [["Revenue", "1,450", "1,280"]],
     "Orion Foods revenue was Rs 1,450 crore in FY2025.")
    for title in ("Quarterly results for the financial year 2024-25", "Q4 FY2025 results",
                  "Results for Q4", "Half-yearly results of the year")
] + [
    ("(in million)", None, _EXPORTS, "Orion Foods net profit was $9,100 million in FY2025."),
    ("(in million)", None, _EXPORTS, "Orion Foods revenue was $87,300 million in FY2025."),
    ("(in million)", None, [["Revenue", "$ 87"], ["Tax", "₹ 5"], ["Net profit", "9"]],
     "Orion Foods net profit was $9 million in FY2025."),
])  # fmt: skip
def test_a_doubt_from_the_title_or_the_currency_stays(above, head, rows, text) -> None:
    body = made._FRONT + made._one(above, *rows, head=head)
    found = proof.check(text, proof_figures.read(made.web(body), "f"))
    assert found and not any(f.ok for f in found), found


def test_a_title_with_quarter_and_year_leaves_each_column_its_own_words() -> None:
    rows = [["Revenue", "1,450", "5,234"]]
    for ends in ("quarter and year", "quarter and the financial year"):
        title = f"Results for the {ends} ended 31 March 2025"
        body = made._FRONT + made._one(
            f"{title} (Rs in crore)", *rows, head=["Particulars", "Q4 FY2025", "FY2025"]
        )
        known = proof_figures.read(made.web(body), "f")
        assert all(not k.open for k in known) and len(known) == 2


def test_a_plain_number_right_behind_a_measure_is_a_figure() -> None:
    text = "Orion Foods revenue was Rs 5,234.60 crore and EPS was 9 apiece in FY2025."
    found = proof.check(text, known("web", "A"))
    assert [(f.text, f.kind, f.ok) for f in found] == [
        ("Rs 5,234.60 crore", "number", True), ("9", "number", False)
    ]  # fmt: skip


def test_a_figure_keeps_the_words_of_its_row() -> None:
    rows = [["Revenue from operations (net)", "5"], ["Net loss for the year", "7"]]
    body = made._FRONT + made._one("Rs in crore", *rows, head=["Particulars", "FY2025"])
    found = proof_figures.read(made.web(body), "f")
    # A loss is saved below zero, so its row would say minus twice.
    assert [(k.called, k.value) for k in found] == [
        ("Revenue from operations (net)", 5), ("net profit", -7)
    ]  # fmt: skip
