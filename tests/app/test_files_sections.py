"""Cutting by section compared with cutting by length, on made-up reports with known answers."""

from __future__ import annotations

import math
import re
from collections import Counter

import pytest

from finbuzz import sandbox
from finbuzz.files import reader, sections

from . import file_samples as make

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
FILL = "The company works in many places and keeps to its values in all that it does every day. "


def _report(company: str, year: str, n: dict[str, str]) -> bytes:
    return make.pdf([
        [("head", f"{company} Annual Report {year}"), FILL * 2],
        [
            ("head", "Management discussion"), FILL * 4,
            f"Demand was {n['demand']} in the home market. " + FILL,
            ("head", "Risk factors"), f"The largest risk is {n['risk']}. " + FILL * 3,
        ],
        [
            ("head", "Balance sheet"),
            [["Rs crore", "Amount"], ["Inventory", n["inventory"]], ["Total debt", n["debt"]]],
            ("head", "Related parties"),
            f"Sales to related parties were {n['related']} crore. " + FILL,
            ("head", "Auditor's report"), f"The auditor {n['auditor']}. " + FILL * 2,
        ],
    ])  # fmt: skip


FACTS = {
    ("Alpha Motors Limited", "2024-25"): {
        "demand": "steady", "risk": "the price of steel", "inventory": "611.5", "debt": "1,250.0",
        "related": "42.1", "auditor": "has no reservation"},
    ("Alpha Motors Limited", "2023-24"): {
        "demand": "weak", "risk": "a strike", "inventory": "587.2", "debt": "1,410.0",
        "related": "39.9", "auditor": "drew attention to a tax claim"},
    ("Beta Foods Limited", "2024-25"): {
        "demand": "rising", "risk": "a poor monsoon", "inventory": "98.4", "debt": "77.0",
        "related": "3.3", "auditor": "has a reservation about stock"},
}  # fmt: skip
ASKED = {
    "demand": "How was demand in the home market for {}?",
    "risk": "What is the largest risk of {}?",
    "inventory": "What was the inventory of {}?", "debt": "What was the total debt of {}?",
    "related": "How much were sales to related parties of {}?",
    "auditor": "What does the auditor say in the report of {}?",
}  # fmt: skip


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _best(question: str, pieces: list[tuple[tuple, str]]) -> tuple[tuple, str]:
    """BM25, the usual search by words."""
    bags = [Counter(_words(text)) for _, text in pieces]
    usual = sum(b.total() for b in bags) / len(bags)
    scores = []
    for bag in bags:
        score = 0.0
        for word in set(_words(question)):
            having = sum(word in b for b in bags)
            rare = math.log(1 + (len(bags) - having + 0.5) / (having + 0.5))
            score += (
                rare * bag[word] * 2.5 / (bag[word] + 1.5 * (0.25 + 0.75 * bag.total() / usual))
            )
        scores.append(score)
    return pieces[scores.index(max(scores))]


@pytest.fixture(scope="module")
def reports():
    return {key: reader.read(_report(*key, facts)) for key, facts in FACTS.items()}


def _hits(reports, cut) -> int:
    pieces = [(key, text) for key, document in reports.items() for text in cut(document)]
    hits = 0
    for key, facts in FACTS.items():
        for name, question in ASKED.items():
            year = key[1][:2] + key[1][-2:]
            found, text = _best(question.format(f"{key[0]} in FY{year}"), pieces)
            hits += found == key and facts[name] in text
    return hits


def test_cutting_by_section_finds_more_answers_than_cutting_by_length(reports):
    """18 made-up questions. The third way shows how much is due to the name and year alone."""

    def named(document):
        about = next(iter(sections.split(document)))
        pieces = sections.split_by_length(document, 600)
        return [f"{about.company} | {about.period}\n{p.text}" for p in pieces]

    by_section = _hits(reports, lambda d: [p.full for p in sections.split(d)])
    by_length = _hits(reports, lambda d: [p.text for p in sections.split_by_length(d, 600)])
    by_length_named = _hits(reports, named)
    print(f"of 18: by section {by_section}, by length {by_length}, with name {by_length_named}")
    assert by_section >= 16
    assert by_section > by_length_named > by_length


def test_every_piece_keeps_company_period_section_and_page(reports):
    pieces = sections.split(reports["Alpha Motors Limited", "2024-25"])
    assert {(p.company, p.period) for p in pieces} == {("Alpha Motors Limited", "FY2025")}
    table = next(p for p in pieces if p.kind == "table")
    assert (table.section, table.page) == ("Balance sheet", 3)
    assert "Inventory | 611.5" in table.text
    risk = next(p for p in pieces if "price of steel" in p.text)
    assert (risk.section, risk.page) == ("Risk factors", 2)


def test_nothing_is_lost_and_long_parts_are_cut_at_sentences():
    text = "NOTES\n" + " ".join(f"Sentence number {i} says something." for i in range(200))
    pieces = sections.split(reader.read(text.encode()), "X", "FY2025", most=500)
    assert all(len(p.text) <= 500 and p.text.endswith(".") for p in pieces)
    assert " ".join(p.text.replace("\n", " ") for p in pieces) == text.removeprefix("NOTES\n")


def test_a_long_table_keeps_its_header_in_every_piece():
    rows = [["Name", "Amount"], *([f"Item {i}", i] for i in range(300))]
    pieces = sections.split(reader.read(make.csv(rows)), most=400)
    assert len(pieces) > 5 and all(p.text.startswith("Name | Amount\n") for p in pieces)
    assert sum(p.text.count("Item") for p in pieces) == 300


def _quarters() -> list:
    rows = [["Particulars", "Quarter ended", ""], ["", "31 March 2025", "31 December 2024"]]
    return rows + [
        [f"Expense item number {i} of the company", 1000 + i, 900 + i] for i in range(40)
    ]


@pytest.fixture(scope="module")
def quarterly():
    front = "Orion Foods Limited Annual Report 2023-24 highlights"
    document = reader.read(make.pdf([[front], ["(Rs in lakh)", _quarters(), "(1) Restated."]]))
    return [p for p in sections.split(document, most=600) if p.kind == "table"]


def test_every_piece_of_a_table_keeps_all_header_rows(quarterly):
    assert len(quarterly) > 3
    head = "Particulars | Quarter ended | \n | 31 March 2025 | 31 December 2024\n"
    assert all(head in p.text for p in quarterly)
    assert sum(p.text.count("Expense item") for p in quarterly) == 40


def test_every_piece_of_a_table_keeps_the_line_with_the_unit(quarterly):
    assert all(p.text.startswith("(Rs in lakh)\n") for p in quarterly)


def test_a_table_has_the_periods_of_its_own_columns_not_of_the_front_page(quarterly):
    assert {p.period for p in quarterly} == {"Q4 FY2025, Q3 FY2025"}


def test_a_section_with_a_period_in_its_heading_keeps_that_period():
    document = reader.read(make.pdf([
        [("head", "Orion Foods Limited Annual Report 2023-24"), FILL],
        [("head", "Results for the quarter ended 30 June 2024"), FILL, ("head", "Outlook"), FILL],
    ]))  # fmt: skip
    assert [(p.section, p.period) for p in sections.split(document)][1:] == [
        ("Results for the quarter ended 30 June 2024", "Q1 FY2025"), ("Outlook", "FY2024"),
    ]  # fmt: skip


def test_a_table_whose_columns_cannot_be_told_apart_names_no_period():
    head = [["Particulars", "", "Quarter ended", "Year ended"]]
    dates = [["", "31 March 2025", "31 March 2024", "31 March 2025"]]
    front = "Orion Foods Limited Annual Report 2023-24"
    pieces = sections.split(
        reader.read(make.pdf([[front], [[*head, *dates, ["Revenue", 1, 2, 3]]]]))
    )
    assert next(p.period for p in pieces if p.kind == "table") == ""


def test_a_title_inside_a_table_is_not_repeated_over_the_rows_of_the_next_one():
    rows = [["", "MR. ANIL SHAH"], ["Age", "50"], ["", "MR. BINOD RAO"], ["Age", "39"]]
    table = reader.Table(page=1, place="table 1", rows=list(enumerate(rows, 1)))
    pieces = sections.split(reader.Document(kind="pdf", tables=[table]), "A", "FY2025", most=30)
    assert len(pieces) > 1
    assert not any("ANIL" in p.text and "39" in p.text for p in pieces)
