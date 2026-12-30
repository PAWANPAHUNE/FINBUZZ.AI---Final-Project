"""What is cut short before a result is kept: numbers of a person, and keys. All made up."""

from __future__ import annotations

import pytest

from finbuzz.core.secrets import HIDDEN, redact
from finbuzz.files import private


@pytest.mark.parametrize(
    ("text", "left"),
    [
        ("IN300214 12345678", "...5678"), ("IN30021412345678", "...5678"),
        ("12081600 01234567", "...4567"), ("1208160001234567", "...4567"),
        ("PAN: abcpe1234f", "PAN: ...234f"), ("ABCPE1234F", "...234F"),
        ("2345 6789 0123", "...0123"), ("2345-6789-0123", "...0123"),
        ("Aadhaar 234567890123", "Aadhaar ...0123"), ("4111 1111 1111 1111", "...1111"),
        ("Folio 12345678/90", "Folio ...8/90"), ("9876543210", "...3210"),
        ("+91 98765 43210", "...3210"), ("Folio No: 91234567", "Folio No: ...4567"),
        ("A/c no 00123456789", "A/c no ...6789"), ("me@example.com", "[address]"),
        ("upi someone@okbank", "upi [address]"), ("a@b.com+c@d.com.", "[address]."),
        ("to 9@okbank", "to [address]"),
        ("Client ID: 12345678", "Client ID: ...5678"), ("Mobile 98765 43210", "Mobile ...3210"),
        ("Folio 1234 5678 9012 of Asha", "Folio ...9012 of Asha"),
        ("my number is 2345 6789 0124 today", "my number is ...0124 today"),
        ("HDFC bank 50100123456789", "HDFC bank ...6789"), ("Bank: 001234567", "Bank: ...4567"),
        ("call 9876543210 now", "call ...3210 now"), ("12345678/90 is it", "...8/90 is it"),
        ("98@okaxis and 5@ybl", "[address] and [address]"),
        ("card 4111 1111 1111 1111 is mine", "card ...1111 is mine"),
        # A bank joins whom, the address and what for. Only the address goes.
        ("UPI-ASHA K-9876543210@YBL-RENT", "UPI-ASHA K-[address]-RENT"),
        ("UPI-SHOP-SHOP@AXB", "UPI-SHOP-[address]"), ("UPI-id my-name@ybl", "UPI-id [address]"),
        ("UPI-9876543210-ASHA@YBL", "UPI-...3210-[address]"),
        ("write to first-last@x.com", "write to [address]"),
    ],
)  # fmt: skip
def test_a_number_of_a_person_is_cut_short(text: str, left: str) -> None:
    assert private.hide(text) == left


@pytest.mark.parametrize(
    "text",
    ["INE009A01021", "Quantity 4321", "1,23,456.78", "123456789012", "2024 2025 2026",
     "20260311", "01-04-2025", "Account 2", "Folio 1 of 3", "Nifty 24000", "12345678.90",
     "2025-2026", "INF204KB14I2", "1000000000", "Client list", "Bank of 2 names", "500325",
     "State Bank 500112", "Nifty Bank 512345", "Next of kin 200000", "Client 200000 shares",
     "sold 2345 6789 0123 units", "from 5000 1200 1300 1400 on", "Folio INF204KB14I2",
     "bought 10@1500.50, sold 5@1600.", "Account 31-03-2026",
     "Account 1234567.89", "A/c 12,34,567", "Account 5000 150000",
     "sold 5@1500-1510", "10@1500rs and 10@Rs1500", "10@Rs.1500.50", "100@12.5each",
     "Revenue 6123456789", "Volume 7000000000 shares", "Turnover 1500000/25", "₹ 6123456789",
     "Total income was 9123456789", "7000000000 units", "State Bank 1000000000 shares"],
)  # fmt: skip
def test_an_ordinary_figure_stays(text: str) -> None:
    assert private.hide(text) == text


def test_a_column_of_account_numbers_is_cut_short_by_its_head() -> None:
    rows = [["Made up"], ["Scheme", "Folio No.", "Units", "Amount"],
            ["Index fund", "12345678", "1234567.89", "98765432"],
            ["Other", "7", "5", "1"]]  # fmt: skip
    assert private.hide_table(rows)[2:] == [
        ["Index fund", "...5678", "1234567.89", "98765432"],
        ["Other", "7", "5", "1"],
    ]


def test_a_head_over_two_lines_with_a_date_is_still_a_head() -> None:
    rows = [["Folio no", "Fund", "Value\n31/03/2025"], ["12345678", "Index fund", "100"]]
    assert private.hide_table(rows)[1] == ["...5678", "Index fund", "100"]


@pytest.mark.parametrize(
    "head",
    ["DP charges", "Client holding qty", "Account balance", "Folio units", "PAN status",
     "Traded value"],
)  # fmt: skip
def test_a_column_of_figures_stays_whole(head: str) -> None:
    rows = [["Client", "12345678"], ["Name", head, "Total"], ["INFY", "9876543210", "7000000"]]
    assert private.hide_table(rows)[2] == rows[2]


def test_a_word_at_the_left_says_whose_number_it_is() -> None:
    rows = [
        ["Mobile no", "9876543210"], ["Client", "", "12345678"], ["Turnover", "9876543210"],
        ["Demat account no.:", "12345678"], ["DP Wires", "100000"], ["Pan India", "100000"],
    ]  # fmt: skip
    assert [row[-1] for row in private.hide_table(rows)] == [
        "...3210", "...5678", "9876543210", "...5678", "100000", "100000",
    ]  # fmt: skip


def test_each_table_of_a_sheet_has_its_own_heads() -> None:
    """A head may take two rows, and a line between the rows of a table is none."""
    rows = [
        ["Folio", "Scheme", "Units"], ["no.", "", "held"],
        ["12345678", "Index fund", "1000000"], ["Fund house", "Made up", ""],
        ["12345679", "Index fund", "1000000"], ["Volume", "Scheme", "Mobile"],
        ["12345670", "Index fund", "9876543210"],
    ]  # fmt: skip
    made = private.hide_table(rows)
    assert [made[n][0] for n in (2, 4, 6)] == ["...5678", "...5679", "12345670"]
    assert [made[n][2] for n in (2, 4, 6)] == ["1000000", "1000000", "...3210"]


# Put together here, so that no scanner takes this file for a leak.
KEYS = ["AKIA" + "ABCDEFGH12345678", "ghp_" + "a1" * 18, "github_pat_" + "a1" * 15,
        "gsk_" + "a1" * 15, "sk-" + "ant-" + "a1" * 15, "xoxb-" + "1234567890-ab",
        "hf_" + "aB" * 17, "-----BEGIN RSA " + "PRIVATE KEY-----"]  # fmt: skip


@pytest.mark.parametrize("key", KEYS)
def test_a_key_is_taken_out(key: str) -> None:
    assert redact(f"it is {key} here") == f"it is {HIDDEN} here"


@pytest.mark.parametrize(
    "text",
    ["risk-adjusted-return-of-the-portfolio", "ask-the-broker-about-the-charges-first",
     "task-list-for-the-next-quarter-2026-01", "disk-", "Sk-ill",
     "the-low-risk-bucket-holds-20-percent-of-it"],
)  # fmt: skip
def test_an_ordinary_word_is_no_key(text: str) -> None:
    assert redact(text) == text
