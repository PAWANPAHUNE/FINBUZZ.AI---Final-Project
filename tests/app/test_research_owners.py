"""Who the promoters are, read out of filings by exact patterns."""

from __future__ import annotations

import pytest

from finbuzz.services.research import owners


def piece(text: str, section: str = "", page: int = 3) -> dict:
    return {"page": page, "section": section, "text": text}


def names(*pieces: dict) -> list[str]:
    return [o.name for o in owners.read(pieces).owners]


HEAD = "S. No | Promoter name | No. of shares | % of total shares | % change during the year"


def test_the_table_of_an_annual_report():
    held = owners.read([piece(f"{HEAD}\n1 | Mr. A. B. Rao | 1,00,000 | 24.90% | 2.1\n"
                              "2 | Rao Holdings Pvt. Ltd. | 50,000 | 12.45% | -\n"
                              "Total | | 1,50,000 | 37.35% |")]).owners  # fmt: skip
    assert [(o.name, o.percent, o.holds_none) for o in held] == [
        ("A. B. Rao", "24.90", False), ("Rao Holdings Pvt. Ltd.", "12.45", False)
    ]  # fmt: skip
    assert held[0].page == 3 and "24.90%" in held[0].quote


def test_the_newest_year_comes_first_and_counts():
    head = "Name of the promoter | No. of shares 2025 | % of total shares 2025 | "
    table = f"{head}No. of shares 2024 | % of total shares 2024\nAnil Shah | 0 | 0.00 | 500 | 5.00"
    [one] = owners.read([piece(table)]).owners
    assert (one.percent, one.holds_none) == ("0.00", True)


def test_a_table_of_other_large_owners_is_not_read():
    other = "Name of the shareholder | No. of shares | % of total shares\nBig Fund Trust | 9 | 6.0"
    before = piece("Shareholders holding more than 5% of the shares", "Share capital")
    assert not owners.read([before, piece(other, "Share capital")]).says


def test_a_table_that_could_be_either_is_said_and_not_read():
    a = "Name | No. of shares | % of total shares\nAnil Shah | 9 | 6.0"
    b = "Name | No. of shares | % of total shares\nBig Fund Trust | 9 | 6.0"
    words = piece("Shares held by promoters at the end of the year", "Share capital")
    held = owners.read([words, piece(a, "Share capital"), piece(b, "Share capital")])
    assert not held.owners and held.unsure == [3, 3]
    alone = owners.read([words, piece(a, "Share capital")])
    assert [o.name for o in alone.owners] == ["Anil Shah"]


def test_the_public_part_of_a_shareholding_pattern_is_left_out():
    table = "Name of the shareholders | No. of shares held | % of shares\nBig Fund Trust | 9 | 6.0"
    section = "Table III - Statement showing shareholding pattern of the Public shareholder"
    assert not owners.read([piece(table, section)]).says


@pytest.mark.parametrize(
    ("text", "wanted"),
    [
        ("Our Promoters are A. B. Rao, Meena Rao and Rao Trust. They hold 60%.",
         ["A. B. Rao", "Meena Rao", "Rao Trust"]),
        ("OUR PROMOTERS: ANIL SHAH AND SHAH FAMILY TRUST\nInitial public offer",
         ["ANIL SHAH", "SHAH FAMILY TRUST"]),
        ("OUR PROMOTERS: ANIL SHAH AND BINA SHAH INITIAL PUBLIC OFFER OF 100 SHARES",
         ["ANIL SHAH", "BINA SHAH"]),
        ("The Promoter of our Company is Mahindra and Mahindra Limited.",
         ["Mahindra and Mahindra Limited"]),
        ("Our Promoters, namely, Anil Shah and Bina Shah, hold 60% of the shares.",
         ["Anil Shah", "Bina Shah"]),
        ("Promoters of our Company: Dr. Anil Shah, Shah Holdings, LLP and Bina Shah.",
         ["Anil Shah", "Shah Holdings LLP", "Bina Shah"]),
        # Sentences that are no list, and other people's promoters.
        ("Our Promoters are entitled to vote.", []),
        ("Our Promoters are not directors of any other company.", []),
        ("Our Promoters are experienced in the food business.", []),
        ("Our largest competitor is owned by its promoter Anil Shah.", []),
        ("He is a promoter of Alpha Motors Limited.", []),
        ("The promoters of Alpha Motors Limited are Anil Shah and Bina Shah.", []),
    ],
)  # fmt: skip
def test_a_list_of_names(text, wanted):
    assert names(piece(text)) == wanted


def test_a_company_without_a_promoter_says_so():
    said = "Ours is a professionally managed company and does not have an identifiable promoter."
    held = owners.read([piece(said, page=9)])
    assert held.none_said == (9, said) and held.says and not held.owners


@pytest.mark.parametrize(
    ("a", "b"),
    [("RAJESH KUMAR MEHTA", "Mr. Rajesh Kumar Mehta"), ("R.K. Mehta", "R K Mehta"),
     ("MEHTA HOLDINGS PVT LTD", "Mehta Holdings Private Limited"),
     ("Shah & Sons LLP", "Shah and Sons LLP")],
)  # fmt: skip
def test_spellings_of_one_name(a, b):
    assert owners.key(a) == owners.key(b) and not owners.perhaps(a, b)
    assert owners.written(a).replace("&", "and") == owners.written(b).replace("&", "and")


@pytest.mark.parametrize(
    ("a", "b", "may_be"),
    [("R. K. Mehta", "Rajesh Kumar Mehta", True), ("Rajesh Mehta", "Rajesh Kumar Mehta", True),
     ("Anil Shah (HUF)", "Anil Shah", True), ("Shah Holdings LLP", "Shah Holdings Limited", True),
     ("Sunita Mehta", "Rajesh Kumar Mehta", False), ("Rajesh Mehta", "Rajesh Rao", False),
     ("Mehta Holdings Limited", "Rajesh Mehta", False), ("Shah Trust", "Anil Shah", False),
     ("K. Mehta", "Rajesh Kumar Mehta", True), ("S. Mehta", "Rajesh Kumar Mehta", False)],
)  # fmt: skip
def test_names_that_may_be_one_owner_are_told_apart(a, b, may_be):
    assert bool(owners.perhaps(a, b)) == may_be == bool(owners.perhaps(b, a))


def test_a_header_over_three_rows_and_a_unit_line():
    table = (
        "₹ in crore\nPromoter | As at 31 March 2026 |  | As at 31 March 2025 |  | % of\n"
        " | No. of shares % of total |  | No. of shares % of total |  | change\n"
        " | held* | Shares | held* | Shares | \n"
        "Northern State Industrial Corporation Limited | 25 | 27.88 | 25 | 27.80 | -\n"
        "Rao Sons Private Limited | 19 | 20.84 | 19 | 20.84 | -\n | 44 | 48.72 | 44 | 48.64 | -"
    )
    held = owners.read([piece(table, "Notes")]).owners
    assert [(o.percent, o.holds_none) for o in held] == [("27.88", False), ("20.84", False)]


def test_a_heading_that_names_the_promoters_is_enough():
    head = " | No. of % of total |  | % of\n | shares held | Shares | change"
    table = f"{head}\nRao Limited | 9 | 6.5 | -"
    [one] = owners.read([piece(table, "Notes › g) Shares held by promoters")]).owners
    assert (one.name, one.percent) == ("Rao Limited", "6.5")


def test_a_scanned_table_whose_cells_ran_together():
    table = (
        "Promoter name No. of Shares shares |  |  | \n"
        "1. ANIL NARANG | [figure not sure] | 10.10% | 0.00%\n"
        "2. KAVITA NARANG [figure not sure] 9.72%) |  |  | 0.00%\n"
        "3. MEENA NARANG 7,100 |  |  | 0.00%"
    )
    held = owners.read([piece(table, "Notes")]).owners
    assert [(o.name, o.percent) for o in held] == [
        ("ANIL NARANG", "10.10"), ("KAVITA NARANG", "9.72"), ("MEENA NARANG", "")
    ]  # fmt: skip


def test_the_note_on_related_parties_names_them_when_nothing_else_does():
    note = (
        "a) | Promoters | Northern State Industrial Corporation Limited\n"
        " |  | Rao Sons Private Limited\nb) | Subsidiaries | Rao Engineering Limited\n"
        " |  | Rao Watches Limited"
    )
    deals = " | Relationship | 2026\nRao Sons Private Limited (Royalty) | Promoter | 80"
    wanted = ["Northern State Industrial Corporation Limited", "Rao Sons Private Limited"]
    assert names(piece(note), piece(deals)) == wanted
    assert names(piece(deals)) == wanted[1:]
    assert names(piece(note), piece(f"{HEAD}\n1 | Anil Shah | 9 | 60 | -")) == ["Anil Shah"]


def test_two_spellings_in_one_offer_document_are_one_promoter():
    said = "Dineshbhai Bhikhubhai Rana, Jay Hasmukhbhai Tila and Nidhi Dineshbhai Kothi are the "
    words = piece(f"{said}Promoters of our Company. For further details, see page 9.", page=30)
    table = piece(
        "Name of the Promoter | Number of equity shares | % of the capital\n"
        "Dineshbhai Bhikhbhai Rana | 60,82,675 | 20.71\nJaybhai Hasmukhbhai Tila | 9 | 4.07\n"
        "Nidhiben Dineshbhai Kothi | 8 | 11.00\nMohit Hasmukhbhai Tila | 7 | 1.86",
        "Shareholding of Promoters and Promoter Group", 31,
    )  # fmt: skip
    held = owners.read([words, table]).owners
    assert [(o.name, o.role, o.percent) for o in held] == [
        ("Dineshbhai Bhikhubhai Rana", "promoter", "20.71"),
        ("Jay Hasmukhbhai Tila", "promoter", "4.07"),
        ("Nidhi Dineshbhai Kothi", "promoter", "11.00"),
        ("Mohit Hasmukhbhai Tila", "promoter or promoter group", "1.86"),
    ]


def test_the_ten_largest_others_are_no_promoters():
    table = piece(
        "Name | Number of Equity Shares | % of capital\nAnil Shah | 9 | 60\nBig Fund Trust | 8 | 5",
        "Shareholding of Promoters, Promoter Group and Additional top 10 Shareholders",
    )
    known = piece("Our Promoters are Anil Shah and Bina Shah.")
    held = owners.read([known, table]).owners
    assert [(o.name, o.percent) for o in held] == [("Anil Shah", "60"), ("Bina Shah", "")]


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [("Jay Tila", "Jaybhai Tila", True), ("Nidhi Rao", "Nidhiben Rao", True),
     ("Bhikhubhai Rana", "Bhikhbhai Rana", True), ("Jayben Tila", "Jaybhai Tila", False),
     ("Dinesh Rana", "Dineshbhai Bhikhubhai Rana", True), ("Anil Shah", "Anil Shah HUF", False),
     ("Rajesh Rao", "Rakesh Rao", False), ("Anil Kumar", "Anil Kumari", False),
     ("Anil Rao", "Sunil Rao", False), ("Rao One Limited", "Rao Two Limited", False)],
)  # fmt: skip
def test_near_spellings(a, b, same):
    assert owners.alike(a, b) == same == owners.alike(b, a)


def test_words_behind_a_table_belong_to_the_next_one():
    head = "Name | No. of shares | % of total shares\n"
    large = piece(f"{head}Big Fund Trust | 9 | 13.0", "Share capital")
    words = piece("(e) Shares held by the promoters at the end of the year", "Share capital")
    assert not owners.read([large, words]).says
    dates = piece(
        "Date of allotment | Number of shares | % held by promoters\nMarch 31, 2020 | 9 | 5"
    )
    assert not owners.read([dates]).says


def test_a_list_in_capitals_ends_where_an_ordinary_line_follows():
    text = "OUR PROMOTERS: RAJESH KUMAR MEHTA AND ANIL SHAH Initial public offer of equity shares."
    held = owners.read([{"page": 1, "section": "", "text": text}]).owners
    assert [o.name for o in held] == ["RAJESH KUMAR MEHTA", "ANIL SHAH"]
