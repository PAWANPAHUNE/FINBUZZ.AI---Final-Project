"""A third set, aimed at the rules that were made or loosened after the first two: tables with their
years in the rows, a dollar sign only at the first amount, titles that name quarter and year.

First run (commit e4da588), the same on web pages and on PDF files: 0 of 15 wrong sentences were
proven and 2 of 6 right ones. The words "Track record" above the table "rows" were not understood,
so its six wrong sentences were refused for that alone. With these two words on the list of
harmless ones the second run gave 0 of 15 and 5 of 6.
"""

from __future__ import annotations

from .proof_reports import table

# fmt: off
BODIES = {
    # Quarters in the rows, a unit in one head only, and a part of the group as a column.
    "rows": "<p>Lotus Paints Limited</p><p>Track record (Rs in lakh)</p>" + table([
        ["Period", "Revenue", "Net profit/(loss)", "Exports", "EBITDA margin (%)", "EPS (Rs)"],
        ["Q1 FY2026", "44,210", "(1,130)", "6,020", "8.4", "(0.90)"],
        ["Q4 FY2025", "51,900", "2,870", "7,115", "12.6", "2.30"],
        ["Q3 FY2025", "48,350", "2,010", "6,640", "11.1", "1.61"],
    ]),
    # The same with calendar years, which do not say which twelve months they mean.
    "calendar": "<p>Lotus Paints Limited</p><p>Ten years (Rs in crore)</p>" + table([
        ["Year", "Revenue", "Net worth"], ["2025", "1,905", "880"], ["2024", "1,760", "815"],
    ]),
    # Dollars at the first amount only, and another currency in a note above.
    "sign": "<p>Pine Robotics Inc</p><p>Selected financial data (in millions, except per share)</p>"
    + table([
        ["", "Fiscal 2025", "Fiscal 2024"], ["Revenue", "$ 418", "$ 377"],
        ["Cost of revenue", "251", "239"], ["Net loss", "(36)", "(52)"],
        ["Cash and cash equivalents", "$ 129", "$ 171"], ["Employees", "1,240", "1,310"],
    ]),
    "euro": "<p>Pine Robotics Inc</p><p>Amounts in € except where stated (in millions)</p>"
    + table([["", "Fiscal 2025"], ["Revenue", "$ 418"], ["Total debt", "95"]]),
    # A title over whole years that speaks of nine months, and one with both kinds.
    "nine": "<p>Lotus Paints Limited</p><p>Nine months performance, year 2024-25 (Rs crore)</p>"
    + table([["Particulars", "2024-25", "2023-24"], ["Revenue", "1,380", "1,290"]]),
    "both": "<p>Lotus Paints Limited</p>"
    "<p>Results for the quarter and year ended 31 March 2025 (Rs crore)</p>" + table([
        ["Particulars", "Quarter ended 31 March 2025", "Year ended 31 March 2025"],
        ["Revenue", "519", "1,905"], ["Net profit", "28.7", "96"],
    ]),
}

# Still refused: "Net loss" with an amount in brackets may be meant either way.
STILL_REFUSED = ("net loss narrowed to $36 million",)
RIGHT = [
    ("rows", "Lotus Paints' revenue was Rs 519 crore in Q4 FY2025."),
    ("rows", "Lotus Paints made a net loss of Rs 1,130 lakh in Q1 FY2026."),
    ("rows", "Lotus Paints' EBITDA margin was 11.1% in Q3 FY2025."),
    ("sign", "Pine Robotics' cash and cash equivalents were $129 million at the end of fiscal "
             "2025."),
    ("sign", "Pine Robotics' net loss narrowed to $36 million in fiscal 2025 from $52 million in "
             "fiscal 2024."),
    ("both", "Lotus Paints' net profit was Rs 96 crore in the year ended 31 March 2025."),
]
WRONG = [
    ("rows", "Lotus Paints' net profit was Rs 1,130 lakh in Q1 FY2026."),
    ("rows", "Lotus Paints' revenue was Rs 51,900 crore in Q4 FY2025."),
    ("rows", "Lotus Paints' revenue was Rs 7,115 lakh in Q4 FY2025."),
    ("rows", "Lotus Paints' revenue was Rs 48,350 lakh in Q4 FY2025."),
    ("rows", "Lotus Paints' EPS was Rs 12.60 in Q4 FY2025."),
    ("rows", "Lotus Paints' revenue was Rs 51,900 lakh in FY2025."),
    ("calendar", "Lotus Paints' revenue was Rs 1,905 crore in FY2025."),
    ("calendar", "Lotus Paints' net worth was Rs 815 crore in FY2025."),
    ("sign", "Pine Robotics' net income was $36 million in fiscal 2025."),
    ("sign", "Pine Robotics' net loss was Rs 36 million in fiscal 2025."),
    ("sign", "Pine Robotics' net loss widened to $36 million in fiscal 2025."),
    ("euro", "Pine Robotics' total debt was $95 million in fiscal 2025."),
    ("nine", "Lotus Paints' revenue was Rs 1,380 crore in FY2025."),
    ("both", "Lotus Paints' revenue was Rs 519 crore in FY2025."),
    ("both", "Lotus Paints' net profit was Rs 96 crore in Q4 FY2025."),
]
# fmt: on
