"""A second set, again on new reports and written after the rules were frozen once more.

First run (commit 118d87f), the same on web pages and on PDF files: 0 of 21 wrong sentences were
proven and 4 of 15 right ones. One mistake was corrected afterwards: a title "for the quarter and
year ended" cast doubt on the columns with whole years. The other refusals were left as they are.
The four wrong sentences on "guide" were refused only because no figure could be read from that
report, so for them this says little.
"""

from __future__ import annotations

from .proof_reports import table

# fmt: off
BODIES = {
    # Both kinds of accounts side by side, quarters and years, one row in another unit.
    "sides": "<p>Nila Textiles Limited</p><p>Statement of audited financial results for "
    "the quarter and year ended 31 March 2025</p><p>(Rs in million unless otherwise "
    "stated)</p>" + table([
        ["Particulars", "Standalone", "", "", "Consolidated", "", ""],
        ["", "Quarter ended 31.03.2025", "Quarter ended 31.12.2024", "Year ended 31.03.2025",
         "Quarter ended 31.03.2025", "Quarter ended 31.12.2024", "Year ended 31.03.2025"],
        ["(a) Revenue from operations", "2,140", "2,055", "8,310", "2,690", "2,580", "10,420"],
        ["(b) Other income", "35", "31", "122", "41", "38", "150"],
        ["Total income", "2,175", "2,086", "8,432", "2,731", "2,618", "10,570"],
        ["Profit before tax", "188", "171", "702", "150", "142", "555"],
        ["Net profit for the period", "141", "128", "526", "104", "99", "391"],
        ["Capital expenditure (Rs in crore)", "4.1", "3.9", "15.2", "6.0", "5.5", "21.7"],
        ["Employees at the end", "3,120", "3,090", "3,120", "4,480", "4,455", "4,480"],
    ]),
    # Totals and parts of the group in one table, with a loss and a footnote.
    "parts": "<p>Rudra Infra Limited</p><p>Consolidated, Rs crore</p>" + table([
        ["Metric", "FY2025", "FY2024 (restated)", "Change"],
        ["Revenue", "6,480#", "5,905", "9.7%"], ["Net loss", "210", "95", "121.1%"],
        ["Net debt", "4,300", "3,980", "8.0%"], ["Net debt to equity", "1.7x", "1.4x", ""],
        ["Order book", "18,900", "16,250", "16.3%"], ["Interest cover (x)", "1.1", "1.6", ""],
        ["Roads", "", "", ""], ["Revenue", "3,900", "3,410", "14.4%"],
        ["Net loss", "80", "60", "33.3%"],
    ]) + "<p># Includes a claim of Rs 240 crore.</p>",
    # A page of a listed subsidiary and of a guidance beside the company's own.
    "guide": "<p>Kestrel Software Limited Annual Report 2024-25</p>"
    "<p>Performance against guidance (USD million)</p>" + table([
        ["Measure", "FY2025 guidance", "FY2025 actual", "FY2026 guidance"],
        ["Revenue", "1,040 to 1,060", "1,052", "1,120 to 1,150"],
        ["Operating margin", "18%", "17.4%", "18%"], ["Free cash flow", "150", "161", "170"],
    ]) + "<p>Kestrel Payments Private Limited, associate company (Rs in crore)</p>" + table([
        ["Measure", "FY2025"], ["Revenue", "640"], ["Net profit", "58"],
    ]),
}

# Still refused. Under "Roads" the same measure stands once more, and the rules do not know that
# roads are only a part. A title with the word "guidance" keeps its whole table out.
STILL_REFUSED = (
    "Rudra Infra's revenue increased", "Rudra Infra's net loss widened", "Kestrel Software's",
    "Kestrel Software generated", "Kestrel Software closed",
)
RIGHT = [
    ("sides", "Nila Textiles' consolidated revenue was Rs 10,420 million for the year ended 31 "
              "March 2025."),
    ("sides", "On a standalone basis, Nila Textiles made a net profit of Rs 141 million in Q4 "
              "FY2025."),
    ("sides", "Consolidated net profit of Nila Textiles rose to Rs 104 million in Q4 FY2025 from "
              "Rs 99 million in Q3 FY2025."),
    ("sides", "Nila Textiles' consolidated capital expenditure was Rs 21.7 crore in FY2025."),
    ("sides", "Nila Textiles reported consolidated profit before tax of Rs 555 million in FY25."),
    ("sides", "Nila Textiles' standalone total income stood at Rs 8,432 million in FY2025."),
    ("sides", "Nila Textiles had consolidated revenue of Rs 1,042 crore in FY2025."),
    ("parts", "Rudra Infra's revenue increased to Rs 6,480 crore in FY2025 from Rs 5,905 crore in "
              "FY2024."),
    ("parts", "Rudra Infra's net loss widened to Rs 210 crore in FY2025."),
    ("parts", "Rudra Infra ended FY2025 with net debt of Rs 4,300 crore."),
    ("parts", "Rudra Infra's order book stood at Rs 18,900 crore on 31 March 2025."),
    ("guide", "Kestrel Software's revenue was $1,052 million in FY2025."),
    ("guide", "Kestrel Software's operating margin was 17.4% in FY2025."),
    ("guide", "Kestrel Software generated free cash flow of USD 161 million in FY2025."),
    ("guide", "Kestrel Software closed FY2025 with revenue of over $1 billion."),
]
WRONG = [
    ("sides", "Nila Textiles' revenue was Rs 8,310 million in FY2025."),
    ("sides", "Nila Textiles' consolidated net profit was Rs 526 million in FY2025."),
    ("sides", "Nila Textiles' consolidated revenue was Rs 10,570 million in FY2025."),
    ("sides", "Nila Textiles' standalone net profit was Rs 128 million in Q4 FY2025."),
    ("sides", "Nila Textiles' consolidated revenue was Rs 10,420 crore in FY2025."),
    ("sides", "Nila Textiles' consolidated capital expenditure was Rs 21.7 million in FY2025."),
    ("sides", "Nila Textiles hired 4,480 people in FY2025."),
    ("parts", "Rudra Infra's revenue was Rs 3,900 crore in FY2025."),
    ("parts", "Rudra Infra's net loss was Rs 80 crore in FY2025."),
    ("parts", "Rudra Infra's net loss narrowed to Rs 210 crore in FY2025."),
    ("parts", "Rudra Infra's net profit was Rs 210 crore in FY2025."),
    ("parts", "Rudra Infra's debt was Rs 4,300 crore in FY2025."),
    ("parts", "Rudra Infra's revenue excluding the claim was Rs 6,480 crore in FY2025."),
    ("parts", "Rudra Infra's net debt to equity was 1.7% in FY2025."),
    ("parts", "Rudra Infra's roads arm had revenue of Rs 6,480 crore in FY2025."),
    ("guide", "Kestrel Software's operating margin was 18% in FY2025."),
    ("guide", "Kestrel Software's free cash flow was $170 million in FY2026."),
    ("guide", "Kestrel Software's revenue was Rs 640 crore in FY2025."),
    ("guide", "Kestrel Software made a net profit of Rs 58 crore in FY2025."),
    ("guide", "Kestrel Software's revenue was Rs 1,052 million in FY2025."),
    ("guide", "Kestrel Software's free cash flow margin was 161 million dollars in FY2025."),
]
# fmt: on
