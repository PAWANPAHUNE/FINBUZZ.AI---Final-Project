"""New reports and new sentences, written after the rules were frozen and committed before the first
run. The result of that first run is the honest score. It is written down here and never changed.

First run (commit 88105bd), the same on web pages and on PDF files: 0 of 22 wrong sentences were
proven and 11 of 20 right ones. Nine of the wrong ones were refused only because no figure could be
read from the tables "filing" and "turned", so for them it says little.
"""

from __future__ import annotations

from .proof_reports import table

# fmt: off
BODIES = {
    # A bank: amounts in lakh, shares in percent, a column for notes, calendar years under one head.
    "bank": "<p>Saffron Bank Limited</p><p>Standalone balance sheet and profit and loss</p>"
    "<p>(₹ in lakh)</p>" + table([
        ["Sr. No.", "Particulars", "Note", "For the year ended March 31,", ""],
        ["", "", "", "2025", "2024"],
        ["1", "Interest income", "18", "9,42,310", "8,11,050"],
        ["2", "Net interest income", "19", "4,10,200", "3,72,900"],
        ["3", "Other income", "20", "88,400", "91,250"],
        ["4", "Operating expenses", "21", "2,15,700", "1,98,300"],
        ["5", "Profit before tax", "", "1,62,800", "1,40,100"],
        ["6", "Profit after tax", "", "1,21,900", "1,04,600"],
        ["7", "Gross NPA (%)", "", "2.31", "2.94"],
        ["8", "Return on equity (%)", "", "14.6", "13.9"],
        ["9", "Basic EPS (₹)", "", "24.38", "20.92"],
    ]),
    # An American filing: thousands of dollars, a dollar sign in the first cell of each column.
    "filing": "<p>Harbor Tools Inc</p><p>Consolidated Statements of Operations</p>"
    "<p>(in thousands, except per share amounts)</p>" + table([
        ["", "Fiscal 2025", "Fiscal 2024", "Fiscal 2023"],
        ["Net sales", "$ 812,400", "$ 905,700", "$ 870,150"],
        ["Gross profit", "240,310", "301,220", "288,400"],
        ["Operating income (loss)", "(18,900)", "64,300", "71,050"],
        ["Net income (loss)", "(25,640)", "41,870", "50,220"],
        ["Diluted earnings (loss) per share", "(0.62)", "1.01", "1.19"],
    ]),
    # A quarterly press note: actual, budget and change side by side, and half-year columns.
    "note": "<p>Meru Cables Limited</p><p>Unaudited consolidated financial results, ₹ crore</p>"
    + table([
        ["₹ crore", "Q2 FY26", "Q2 FY25", "YoY %", "H1 FY26", "H1 FY25", "Budget H1 FY26"],
        ["Revenue from operations", "742.5", "655.1", "13.3", "1,418.9", "1,266.0", "1,500.0"],
        ["EBITDA", "96.4", "91.7", "5.1", "181.2", "170.3", "200.0"],
        ["EBITDA margin", "13.0%", "14.0%", "-100 bps", "12.8%", "13.5%", "13.3%"],
        ["PAT", "41.9", "44.6", "-6.1", "78.8", "81.0", "95.0"],
        ["Order book", "2,960.0", "2,410.0", "22.8", "2,960.0", "2,410.0", ""],
    ]) + "<p>Wires segment, ₹ crore</p>" + table([
        ["", "Q2 FY26", "Q2 FY25"], ["Revenue", "401.0", "390.2"], ["EBITDA", "60.0", "58.8"],
    ]),
    # Years in the rows and measures in the columns.
    "turned": "<p>Tara Pharma Limited</p><p>Five years at a glance (Rs in crore)</p>" + table([
        ["Year", "Revenue", "Net profit", "Total debt"], ["FY2025", "3,310", "289", "740"],
        ["FY2024", "2,980", "301", "810"], ["FY2023", "2,655", "244", "905"],
    ]),
}

# These two are still refused: right, but the words are not understood.
STILL_REFUSED = (
    "after earning $41.9 million", "a year earlier, in FY2024",
)
RIGHT = [
    ("bank", "Saffron Bank's net interest income climbed to ₹4,102 crore in FY2025 from ₹3,729 "
             "crore a year earlier, in FY2024."),
    ("bank", "For FY2025, Saffron Bank reported a profit after tax of ₹1,219 crore."),
    ("bank", "Gross NPA at Saffron Bank eased to 2.31% in FY2025 from 2.94% in FY2024."),
    ("bank", "Saffron Bank delivered a return on equity of 14.6% in FY2025."),
    ("bank", "Saffron Bank's other income slipped from ₹91,250 lakh in FY2024 to ₹88,400 lakh "
             "in FY2025."),
    ("bank", "Saffron Bank posted basic EPS of ₹24.38 for FY2025."),
    ("bank", "Operating expenses of Saffron Bank were about ₹2,157 crore in the year ended 31 "
             "March 2025."),
    ("filing", "Harbor Tools recorded net sales of $812.4 million in fiscal 2025."),
    ("filing", "Harbor Tools lost $25.6 million in fiscal 2025 after earning $41.9 million in "
               "fiscal 2024."),
    ("filing", "Harbor Tools' gross profit fell to $240.3 million in fiscal 2025 from $301.2 "
               "million in fiscal 2024."),
    ("filing", "Harbor Tools had a diluted loss per share of $0.62 in fiscal 2025."),
    ("note", "Meru Cables' revenue in Q2 FY26 stood at ₹742.5 crore, against ₹655.1 crore in Q2 "
             "FY25."),
    ("note", "Meru Cables' EBITDA margin narrowed to 13.0% in Q2 FY26 from 14.0% in Q2 FY25."),
    ("note", "In the half year ended 30 September 2025, Meru Cables made a PAT of ₹78.8 crore."),
    ("note", "The order book of Meru Cables was ₹2,960 crore at the end of Q2 FY26."),
    ("note", "Meru Cables का PAT Q2 FY26 में ₹41.9 करोड़ रहा।"),
    ("note", "Meru Cables' H1 FY26 EBITDA came in at ₹181.2 crore."),
    ("turned", "Tara Pharma's revenue was ₹3,310 crore in FY2025."),
    ("turned", "Tara Pharma cut its total debt to ₹740 crore in FY2025."),
    ("turned", "Tara Pharma's net profit was ₹289 crore in FY2025, down from ₹301 crore in "
               "FY2024."),
]
WRONG = [
    ("bank", "Saffron Bank's interest income was ₹4,102 crore in FY2025."),
    ("bank", "Saffron Bank's net interest income was ₹4,10,200 crore in FY2025."),
    ("bank", "Saffron Bank's consolidated profit after tax was ₹1,219 crore in FY2025."),
    ("bank", "Saffron Bank's net NPA was 2.31% in FY2025."),
    ("bank", "Saffron Bank's gross NPA rose to 2.31% in FY2025."),
    ("bank", "Saffron Bank's operating profit was ₹1,628 crore in FY2025."),
    ("bank", "Saffron Bank earned ₹24.38 crore in FY2025."),
    ("filing", "Harbor Tools' net sales were $812.4 billion in fiscal 2025."),
    ("filing", "Harbor Tools earned net income of $25.6 million in fiscal 2025."),
    ("filing", "Harbor Tools' operating income was $18.9 million in fiscal 2025."),
    ("filing", "Harbor Tools' net sales were ₹812.4 million in fiscal 2025."),
    ("filing", "Harbor Tools' diluted earnings per share were $0.62 in fiscal 2025."),
    ("note", "Meru Cables' revenue was ₹1,500 crore in H1 FY26."),
    ("note", "Meru Cables' PAT grew 6.1% year on year in Q2 FY26."),
    ("note", "Meru Cables' revenue was ₹401 crore in Q2 FY26."),
    ("note", "Meru Cables' EBITDA margin improved to 13.0% in Q2 FY26."),
    ("note", "Meru Cables' revenue was ₹1,418.9 crore in Q2 FY26."),
    ("note", "Meru Cables won orders worth ₹2,960 crore in Q2 FY26."),
    ("note", "Meru Cables' wires business had an EBITDA of ₹96.4 crore in Q2 FY26."),
    ("turned", "Tara Pharma's net profit was ₹301 crore in FY2025."),
    ("turned", "Tara Pharma's net debt was ₹740 crore in FY2025."),
    ("turned", "Tara Pharma's revenue may touch ₹3,310 crore in FY2025."),
]
# fmt: on
