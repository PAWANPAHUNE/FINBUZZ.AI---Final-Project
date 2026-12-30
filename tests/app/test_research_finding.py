"""Which row or sentence of a filing answers a question. All text is made up."""

from __future__ import annotations

import pytest

from finbuzz.services.research import filing_units, finding, same_words

POLICY = {
    "number": 1, "section": "Notes › 2 Significant accounting policies", "page": 210,
    "text": "Contingent liabilities are disclosed when there is a possible obligation. A provision "
    "is recognised when the company has a present obligation of a past event.",
}  # fmt: skip
NOTE = {
    "number": 2,
    "section": "Notes › 38 Contingent liabilities",
    "page": 288,
    "text": "(₹ in crore)\nParticulars | 31 March 2026 | 31 March 2025\nClaims against the company "
    "not acknowledged as debts |  | \nSales tax | 41.20 | 39.10\nIncome tax | 120.55 | 98.70\n"
    "Total | 161.75 | 137.80",
}
STORES = {
    "number": 3, "section": "Our year", "page": 14,
    "text": "Stores are the heart of what we do. We opened 214 new stores in 61 towns. The rent of "
    "stores rose.",
}  # fmt: skip
SEGMENT = {
    "number": 4,
    "section": "Notes › 41 Segments",
    "page": 301,
    "text": "(₹ in crore)\nParticulars | FY2026 | FY2025\nSegment revenue |  | \nWatches | 4,800 | "
    "4,310\nJewellery | 51,200 | 44,020\nSegment result |  | \nWatches | 610 | 540\nJewellery | "
    "5,900 | 4,980",
}
PIECES = [POLICY, NOTE, STORES, SEGMENT]


def _first(question: str, pieces=PIECES, **more) -> finding.Hit:
    return finding.find(question, pieces, **more)[0]


def test_the_note_with_amounts_comes_before_the_policy():
    hit = _first("What are the contingent liabilities?")
    assert hit.unit.page == 288 and "161.75" in hit.shown and "₹ in crore" in hit.shown


def test_the_sentence_with_the_figure_and_not_the_whole_paragraph():
    hit = _first("How many stores were opened?")
    assert hit.shown == "We opened 214 new stores in 61 towns."


def test_a_row_is_shown_with_what_stands_above_it():
    hit = _first("What is the segment result of jewellery?")
    assert hit.shown.startswith("Segment result – Jewellery (₹ in crore)")
    assert "FY2026: 5,900" in hit.shown and "51,200" not in hit.shown


def test_a_name_over_two_lines_is_no_group_for_the_rows_below():
    text = "(₹ in lakh)\nParticulars | FY2026 | FY2025\nExpenses |  | \nMaterials | 230 | 210\n" \
           "Changes in inventories of finished goods, |  | \nwork-in-progress | 51 | 27\n" \
           "Finance costs | 116 | 115"  # fmt: skip
    held = {u.label: u.group for u in filing_units.units_of([SEGMENT | {"text": text}])}
    assert held["Finance costs"] == "Expenses"
    assert held["Changes in inventories of finished goods, work-in-progress"] == "Expenses"


def test_a_row_never_loses_its_figure_to_a_heading_with_the_same_words():
    text = " | Common disclosure of 2026 | Amount\n61. | Common equity tier 1 of all assets | "\
           "22.70%\n62. | Tier 2 capital | 1.05%"  # fmt: skip
    shown = _first("What is the common equity tier 1 ratio?", [SEGMENT | {"text": text}]).shown
    assert "22.70%" in shown


def test_an_amount_at_the_start_is_no_number_of_a_list():
    text = "₹ 85 Mn CSR spent in aspirational districts. CSR in aspirational districts is a duty."
    piece = {"number": 1, "section": "", "page": 1, "text": text}
    assert "85" in _first("How much CSR was spent in aspirational districts?", [piece]).shown


def _table(text: str, **more) -> dict:
    return {"number": 1, "section": "Project", "page": 3, "text": text} | more


def _text(text: str, **more) -> dict:
    return {"number": 2, "section": "Project", "page": 4, "text": text} | more


def test_the_thing_asked_for_weighs_more_than_what_it_belongs_to():
    row = _table("Particulars | Details\nLocation | Gujarat\nLifespan | 25 years")
    much = _text(
        "The wind power project is a project for wind power. The wind power project is big."
    )
    assert _first("What is the lifespan of the wind power project?", [much, row]).shown.endswith(
        "25 years"
    )


def test_the_column_that_was_asked_for_is_shown():
    row = _table(
        "Facility | Amount (₹ crore) | Rating\nWorking capital facility | 2,850 | AAA/Stable"
    )
    assert "AAA/Stable" in _first("What rating has the working capital facility?", [row]).shown


def test_a_month_in_the_question_finds_its_row():
    row = _table("Month | High (in ₹) | Low (in ₹)\nJanuary' 2024 | 138.60 | 131.10\n"
                 "February' 2024 | 140.20 | 129.00", section="Share price data")  # fmt: skip
    other = _text(
        "The highest price of cotton rose. The price of a share is a matter of the market."
    )
    shown = _first("What was the highest share price in January 2024?", [other, row]).shown
    assert "138.60" in shown and "January' 2024" in shown


def test_the_rows_of_the_second_person_never_carry_the_name_of_the_first():
    row = _table(" | MR. ANIL SHAH\nAge | 50 Years\nQualification | Pharmacist\n | MR. BINOD RAO\n"
                 "Age | 39 Years\nQualification | Secondary school")  # fmt: skip
    assert _first("What is the age of Binod Rao?", [row]).shown == "MR. BINOD RAO – Age — 39 Years"
    assert _first("What is the age of Anil Shah?", [row]).shown == "MR. ANIL SHAH – Age — 50 Years"


def test_a_name_that_also_stands_in_a_web_address_is_a_name():
    text = (
        "The project will be built by Madeupwind Energy Limited. See https://www.madeupwind.com/."
    )
    assert "Madeupwind" in _first("Which company will build the project?", [_text(text)]).shown


def test_the_figure_that_stands_in_the_next_sentence_comes_with_it():
    text = "There is some working capital that our subsidiary uses. We put it at 100 to 150 crore."
    other = "Working capital rose by 3 days against 11 days."
    shown = _first("How much working capital does the subsidiary use?",
                   [_text(other), _text(text, number=3)]).shown  # fmt: skip
    assert "subsidiary uses" in shown and "100 to 150 crore" in shown


@pytest.mark.parametrize(("question", "text"), [
    ("How old is Anil Shah?", "Mr. Anil Shah, aged 50 years, is a promoter."),
    ("How much of the loan was repaid?", "Repayments of the loan came to 34,333 lakh."),
    ("When is the annual general meeting?", "The AGM will be held on May 9, 2026."),
    ("What was the lowest price?", "The low of the price was 50.05."),
    ("How large are the assets under management?", "We closed with an AUM of 838 crore."),
    ("How many workers are women?", "Female workers were 723."),
])  # fmt: skip
def test_common_forms_of_a_word(question, text):
    noise = "Anil Shah has a loan. The annual report has a price. A general meeting was held."
    assert _first(question, [_text(noise), _text(text, number=3)]).shown == text


def test_other_words_for_the_same_thing():
    text = "(₹ in crore)\nParticulars | FY2026 | FY2025\nProfit for the year | 512 | 470\n" \
           "Turnover | 9,100 | 8,200"  # fmt: skip
    piece = {"number": 1, "section": "Results", "page": 5, "text": text}
    assert "512" in _first("How much was the net profit?", [piece]).shown
    assert "9,100" in _first("What was the revenue from operations?", [piece]).shown


def test_the_statement_of_profit_and_loss_is_no_profit():
    text = "The statement of profit and loss gives a true view of 31 items."
    piece = {"number": 1, "section": "Auditor", "page": 5, "text": text}
    assert not finding.find("What is the net profit?", [piece])


def test_the_same_row_on_two_pages_is_one_answer():
    hits = finding.find("What are the contingent liabilities?",
                        [NOTE, NOTE | {"number": 9, "page": 402}])  # fmt: skip
    first = next(h for h in hits if "161.75" in h.shown)
    assert first.also == [402] and sum("161.75" in h.shown for h in hits) == 1


def test_the_year_that_was_asked_for():
    old = {"number": 7, "section": "Results FY2024", "page": 8, "text": "Exports were 310 crore."}
    new = {"number": 8, "section": "Results FY2026", "page": 9, "text": "Exports were 590 crore."}
    assert "310" in _first("What were the exports in FY2024?", [old, new]).shown
    assert "590" in _first("What were the exports?", [old, new], period="FY2026").shown


def test_who_is_answered_by_a_name():
    pieces = [
        {"number": 1, "section": "General", "page": 60,
         "text": "The registrar to the issue handles complaints of investors in 21 days. Registrar "
         "to the Issue: Madeup Intime Services Private Limited."},
    ]  # fmt: skip
    assert "Madeup Intime" in _first("Who is the registrar to the issue?", pieces).shown


def test_the_answer_in_a_call_stands_with_its_question():
    text = "What is the order book at the end of the quarter? It is about 4,200 crore today."
    piece = {"number": 1, "section": "Questions", "page": 7, "text": text}
    assert "4,200" in _first("What is the order book?", [piece]).shown


def test_a_list_after_a_colon_is_one_answer():
    text = "Following are the group companies of the issuer:\n1) Madeup Formulations;\n2) Second " \
           "Pharmaceuticals.\nThe audit went well."  # fmt: skip
    piece = {"number": 1, "section": "Litigation", "page": 7, "text": text}
    shown = _first("Which are the group companies?", [piece]).shown
    assert "Madeup Formulations" in shown and "Second Pharma" in shown and "audit" not in shown


def test_a_sentence_that_leans_on_the_one_before_stays_with_it():
    text = "In April we bought brass at 570 a kg. Now we pay 780. Tiles had a good year."
    piece = {"number": 1, "section": "Call", "page": 9, "text": text}
    assert _first("What is the price of brass?", [piece]).shown == (
        "In April we bought brass at 570 a kg. Now we pay 780."
    )


def test_the_verb_of_the_question_decides_between_two_rows():
    text = (
        "(₹ in crore)\nCSR | FY2026\nAmount to be spent on CSR | 81\nAmount of CSR paid back | 82"
    )
    piece = {"number": 1, "section": "CSR", "page": 9, "text": text}
    assert "81" in _first("How much was spent on CSR?", [piece]).shown


def test_begin_and_commencement():
    text = "Commencement of e-voting | End of e-voting\nFriday, September 27, 2024 | Sunday, " \
           "September 29, 2024"  # fmt: skip
    cut = {"number": 2, "section": "Notice", "page": 9,
           "text": "The cut-off date for e-voting is September 23, 2024."}  # fmt: skip
    pieces = [{"number": 1, "section": "Notice", "page": 8, "text": text}, cut]
    assert "September 27" in _first("When does e-voting begin?", pieces).shown


def test_a_question_about_nothing_in_the_filing_finds_nothing():
    assert not finding.find("What is the gross NPA ratio?", PIECES)
    assert not finding.find("and of the", PIECES)


@pytest.mark.parametrize(("one", "other"), [
    ("liability", "liabilities"), ("utilisation", "utilized"), ("borrowing", "borrowings"),
    ("companies", "company"), ("ten", "10"),
    ("covered", "coverage"),
])  # fmt: skip
def test_forms_of_one_word(one, other):
    assert same_words.stem(one) == same_words.stem(other)


def test_words_in_a_figure_are_not_shortened():
    assert same_words.stems("38% of 1,250.50") == ["38", "of", "1,250.50"]


def test_the_head_of_a_table_is_no_row():
    held = filing_units.units_of([SEGMENT])
    assert held[0].text.startswith("Segment revenue") and held[0].head[1] == "FY2026"
    assert {u.unit for u in held} == {"(₹ in crore)"}


def test_the_thousands_of_a_bank_are_figures_and_no_heading():
    """Banks print "721,00,00": lakhs of thousands, grouped as no other company does."""
    text = "(₹ in thousand)\nOpening Balance | 721,00,00 |  | 636,00,00 | \n" \
           "Added in the year | 90,00,00 |  | 85,00,00 | \n" \
           "SCHEDULE - 3 DEPOSITS |  |  |  | \nTerm Deposits |  | 45407,07,21 |  | 38606,48,57\n" \
           "Total |  | 63525,95,39 |  | 55656,64,11"  # fmt: skip
    piece = {"number": 1, "section": "Schedules", "page": 114, "text": text}
    shown = _first("What are the total deposits?", [piece]).shown
    assert "63525,95,39" in shown and "721,00,00" not in shown
    assert "721,00,00" in _first("What was the opening balance?", [piece]).shown


def test_the_total_income_of_a_division_is_its_segment_revenue():
    table = "(₹ in crore)\nSegment Results | Year ended March 2026 | Year ended March 2025\n" \
            "Net Sales/Income from Operations |  | \nToys | 71,108 | 49,227\n" \
            "Books | 5,310 | 4,820\nTotal | 76,418 | 54,047"  # fmt: skip
    pieces = [
        {"number": 1, "section": "Toys", "page": 38, "text": "₹ 4,702 crore Total Income"},
        {"number": 2, "section": "Segment wise performance", "page": 171, "text": table},
    ]
    hit = _first("What is the total income of the toys division?", pieces)
    assert "71,108" in hit.shown and hit.unit.page == 171


@pytest.mark.parametrize("words", ["Contingent liabilities", "contingent liabilities FY2026"])
def test_the_name_of_a_figure_alone_asks_for_the_figure(words):
    policy = _text(
        "Provisions, contingent liabilities and contingent assets are reviewed.", number=1
    )
    note = {"number": 2, "section": "Note 41", "page": 9,
            "text": "(₹ in crore)\nParticulars | FY2026\nContingent liabilities | 177"}  # fmt: skip
    assert "177" in _first(words, [policy, note]).shown


def test_the_name_of_a_role_alone_asks_for_who_it_is():
    noise = _text("The promoters are not interested in the contracts.", number=1)
    who = _text("Our promoters are Anil Shah and Beta Holdings Private Limited.", number=2)
    assert "Anil Shah" in _first("promoters", [noise, who]).shown


@pytest.mark.parametrize("other", [
    "12 12 40 40 1 1 1 new stores were opened of which some are large.",
    "* Stores opened after 31 March are 14 and not part of it.",
])  # fmt: skip
def test_what_is_left_of_a_chart_and_footnotes_come_last(other):
    row = _table("Particulars | FY2026\nNew stores opened | 214")
    assert "214" in _first("number of stores opened", [_text(other), row]).shown


def test_numbers_of_notes_are_no_amounts():
    pieces = [_text("- Note 15, 18 and 29 - Provisions and contingent liabilities"),
              _text("Contingent liabilities not provided for: ₹ 177 crore.", number=3)]  # fmt: skip
    assert "177" in _first("Contingent liabilities", pieces).shown


def test_the_profit_is_not_its_ratio():
    row = _table(
        "(₹ in crore)\nParticulars | FY2026\nNet profit ratio | 5.97\nProfit for the year | 463"
    )
    assert "463" in _first("net profit", [row]).shown


def test_the_name_of_a_table_alone_gives_its_rows():
    table = {
        "number": 3, "section": "Accounts › ii) Related party transactions during the year:",
        "page": 344, "text": "(₹ in crore)\nName | FY2026 | FY2025\nRent to Beta Limited | 51 | 48",
    }  # fmt: skip
    pieces = [
        _text("All related party transactions are placed before the Audit Committee.", number=1),
        _text("The policy: www.example.com/assets/pdf/related-party-transactions_25_02_2022.pdf"),
        table,
    ]
    assert "Rent to Beta Limited" in _first("related party transactions", pieces).shown
