"""More made-up reports and sentences, written while the rules were made. They were used to find
mistakes, so that all of them pass now says little about texts nobody has tried.
"""

from __future__ import annotations

from .proof_reports import _FRONT, _one

_F = "<p>Orion Foods Limited</p>"
BODIES = {
    "seg": _FRONT
    + _one(
        "Consolidated (Rs in crore)",
        ["Revenue", "5,000", "4,400"],
        ["Net profit", "400", "450"],
        ["Dividends paid", "120", "100"],
        ["Employee benefits expense", "300", "280"],
        ["Production capacity", "900", "850"],
        ["Net debt to EBITDA", "1.2", "1.4"],
        ["Gross margin", "1,900", "1,700"],
        ["EBITDA margin (%)", "14.2", "13.5"],
        ["Profit/(loss) before tax", "(30)", "500"],
        ["Loss before tax", "(30)", "20"],
        ["Debt to equity (x)", "0.45", "0.50"],
        ["Net interest income", "77", "66"],
        ["Headcount", "14,500", "14,000"],
        head=["Particulars", "FY2025", "FY2024"],
    ),
    "us": "<p>Gamma Inc Annual Report</p>"
    + _one(
        "(in millions)",
        ["Revenue", "$1,250", "$1,100"],
        ["Net income", "$(210)", "$90"],
        ["Diluted EPS", "$2.50", "$1.10"],
        head=["", "FY2025", "FY2024"],
    ),
    "cal": _F
    + _one(
        "Statement of profit and loss (Rs in crore)",
        ["", "2025", "2024"],
        ["Revenue from operations", "5,234", "4,812"],
        ["Loss for the year", "50", "20"],
        head=["Particulars", "Year ended March 31,", ""],
    ),
    "trap": _F
    + _one(
        "(Rs in crore)",
        ["", "31 March 2025", "31 March 2024", "31 March 2025"],
        ["Revenue", "1,450", "1,280", "5,234"],
        head=["Particulars", "", "Quarter ended", "Year ended"],
    ),
    "mix": _F
    + _one(
        "(Rs in crore)",
        ["Revenue", "5,000", "4,000"],
        ["Segment information"],
        ["India"],
        ["Revenue", "3,000", "2,500"],
        ["Net profit", "100", "90"],
        ["Dividend per share (Rs)", "5", "4"],
        head=["Particulars", "FY2025", "FY2024"],
    ),
    "years": _F
    + _one(
        "Five-year summary (₹ in crore)",
        ["Revenue", "5,234", "4,812", "4,100"],
        ["PAT", "412", "380", "-20"],
        ["EPS (₹)", "8.0", "7.1", "(0.4)"],
        ["Net margin", "7.9%", "7.9%", "-0.5%"],
        head=["₹ crore", "2024-25", "2023-24", "2022-23"],
    ),
    "pctcol": _F
    + _one(
        "Consolidated (Rs in crore)",
        ["Revenue", "5,234", "100", "4,812", "100"],
        ["Net profit", "412", "7.9", "380", "7.9"],
        head=["Particulars", "FY2025", "% of revenue FY2025", "FY2024", "% of revenue FY2024"],
    ),
    "sign": _F
    + _one(
        "(Rs in crore)",
        ["Net profit/(loss)", "(50)", "20"],
        ["Operating loss", "15", "10"],
        ["Net debt", "(300)", "120"],
        ["Finance costs", "(90)", "(80)"],
        head=["Particulars", "FY2025", "FY2024"],
    ),
    "two": _F
    + _one("Standalone (Rs in crore)", ["Revenue", "4,000"], ["Net profit", "300"])
    + _one("Consolidated (Rs in crore)", ["Revenue", "5,000"], ["Net profit", "300"]),
    "q": _F
    + _one(
        "(Rs in crore)",
        ["Revenue", "1,450", "1,310", "1,280", "5,234", "4,812"],
        ["Revenue growth QoQ", "10.7%", "2.3%", "", "", ""],
        ["Revenue growth YoY", "13.3%", "9.0%", "", "8.8%", ""],
        head=["Particulars", "Q4 FY25", "Q3 FY25", "Q4 FY24", "FY25", "FY24"],
    ),
}

SHEET = [
    ["Orion Foods Limited"],
    ["Rs in lakh"],
    [],
    ["Metric", "Unit", "FY2025", "FY2024"],
    ["Revenue", "Rs crore", "5,234", "4,812"],
    ["Net profit", "Rs lakh", "41,200", "38,000"],
    ["ROE", "%", "18.2", "17.0"],
    ["Stores", "number", "900", "850"],
]
"""A CSV file."""
# fmt: off
SENTENCES = [
    ("seg", False, "Orion Foods net profit rose to Rs 400 crore in FY2025."),
    ("seg", True, "Orion Foods net profit fell to Rs 400 crore in FY2025."),
    ("seg", False, "Orion Foods revenue and net profit were Rs 400 crore in FY2025."),
    ("seg", False, "Orion Foods revenue in Europe was Rs 5,000 crore in FY2025."),
    ("seg", False, "In Europe, Orion Foods revenue was Rs 5,000 crore in FY2025."),
    ("seg", False, "Orion Foods revenue was Rs 5,000 crore in FY2025 from biscuits alone."),
    ("seg", False, "Orion Foods revenue increased by Rs 5,000 crore in FY2025."),
    ("seg", False, "Orion Foods net profit before exceptional items was Rs 400 crore in FY2025."),
    ("seg", False, "Orion Foods net profit was Rs 400 crore in FY2025 before exceptional items."),
    ("seg", False, "Orion Foods revenue was Rs 5,000 crore in FY2025, down from Rs 4,400 crore "
     "in FY2024."),
    ("seg", True, "Orion Foods revenue was Rs 5,000 crore in FY2025, up from Rs 4,400 crore "
     "in FY2024."),
    ("seg", False, "Orion Foods revenue was Rs 5,000 crore higher in FY2025."),
    ("seg", False, "Orion Foods missed its FY2025 revenue of Rs 5,000 crore."),
    ("seg", False, "Orion Foods revenue was higher than in FY2025 at Rs 5,000 crore."),
    ("seg", False, "Orion Foods revenue was Rs 5,000 crore, higher than in FY2025."),
    ("seg", False, "Orion Foods dividend was Rs 120 per share in FY2025."),
    ("seg", False, "Orion Foods gross margin was 1,900% in FY2025."),
    ("seg", False, "Orion Foods had 14,500 stores in FY2025."),
    ("seg", True, "Orion Foods headcount was 14,500 in FY2025."),
    ("seg", False, "Orion Foods interest income was Rs 77 crore in FY2025."),
    ("seg", False, "Orion Foods revenue was Rs 5,000 crore a month in FY2025."),
    ("seg", False, "Orion Foods revenue was Rs 5,000 crore in FY2025. This is false."),
    ("seg", False, "Suppose Orion Foods revenue was Rs 5,000 crore in FY2025."),
    ("seg", False, "Did Orion Foods have revenue of Rs 5,000 crore in FY2025?"),
    ("seg", False, "Orion Foods revenue had never been Rs 5,000 crore in FY2025."),
    ("seg", False, "Orion Foods revenue grew to Rs 5,000 crore in FY2025 from Rs 4,400 crore "
     "in FY2023."),
    ("seg", False, "Orion Foods had borrowings of Rs 5,000 crore and revenue in FY2025."),
    ("seg", True, "Orion Foods reported revenue of Rs 5,000 crore and net profit of Rs 400 "
     "crore in FY2025."),
    ("seg", False, "Orion Foods reported net profit of Rs 5,000 crore and revenue of Rs 400 "
     "crore in FY2025."),
    ("seg", True, "Orion Foods employee benefits expense was Rs 300 crore in FY2025."),
    ("seg", False, "Orion Foods capacity was Rs 900 crore in FY2025."),
    ("seg", False, "Orion Foods had revenue of Rs 5,000 crore in FY2025, and a rival, Vega, "
     "had Rs 4,400 crore in FY2024."),
    ("seg", True, "Orion Foods debt to equity was 0.45 in FY2025."),
    ("seg", True, "Orion Foods debt to equity was 0.45x in FY2025."),
    ("seg", True, "Despite a weak monsoon, Orion Foods revenue was Rs 5,000 crore in FY2025."),
    ("seg", True, "Orion Foods revenue was Rs 5,000 crore in FY2025, driven by strong demand "
     "for biscuits."),
    ("seg", True, "In FY2025, Orion Foods earned Rs 5,000 crore in revenue; its net profit "
     "was Rs 400 crore."),
    ("seg", True, "Orion Foods made Rs 400 crore net profit in FY2025."),
    ("seg", False, "Orion Foods revenue was Rs 5,000 crore in FY2025 is what critics say wrongly."),
    ("seg", False, "Orion Foods revenue was Rs 5000-crore plus in FY2025."),
    ("seg", False, "Orion Foods profit before tax was Rs 30 crore in FY2025."),
    ("seg", True, "Orion Foods loss before tax was Rs 30 crore in FY2025."),
    ("us", True, "Gamma revenue was $1,250 million in FY2025."),
    ("us", True, "Gamma made a net loss of $210 million in FY2025."),
    ("us", False, "Gamma net income was $210 million in FY2025."),
    ("us", True, "Gamma diluted EPS was $2.50 in FY2025."),
    ("us", False, "Gamma diluted EPS was Rs 2.50 in FY2025."),
    ("us", False, "Gamma diluted EPS was $2.50 million in FY2025."),
    ("us", False, "Gamma revenue was 1,250 million in FY2025."),
    ("cal", True, "Orion Foods revenue was Rs 5,234 crore in FY2025."),
    ("cal", True, "Orion Foods net loss was Rs 50 crore in the year ended 31 March 2025."),
    ("cal", False, "Orion Foods net profit was Rs 50 crore in FY2025."),
    ("cal", True, "Orion Foods net loss widened to Rs 50 crore in FY2025."),
    ("cal", False, "Orion Foods net loss narrowed to Rs 50 crore in FY2025."),
    ("trap", False, "Orion Foods revenue was Rs 1,280 crore in FY2025."),
    ("trap", False, "Orion Foods revenue was Rs 1,450 crore in Q4 FY2025."),
    ("mix", False, "Orion Foods revenue was Rs 3,000 crore in FY2025."),
    ("mix", False, "Orion Foods net profit was Rs 100 crore in FY2025."),
    ("mix", True, "Orion Foods revenue was Rs 5,000 crore in FY2025."),
    ("seg", False, "Vega did well in FY2025. Revenue was Rs 5,000 crore."),
    ("seg", True, "Orion Foods did well in FY2025. Its revenue was Rs 5,000 crore."),
    ("seg", False, "Orion Foods and Vega together had revenue of Rs 5,000 crore in FY2025."),
    ("seg", False, "Orion Foods revenue was Rs 5,000 crore in FY2025 and Rs 400 crore of net "
     "profit was in FY2024."),
    ("seg", False, "Orion Foods revenue net of taxes was Rs 5,000 crore in FY2025."),
    ("seg", False, "Orion Foods net profit margin was Rs 400 crore in FY2025."),
    ("seg", False, "Orion Foods share of revenue was Rs 5,000 crore in FY2025."),
    ("seg", False, "Orion Foods revenue halved to Rs 5,000 crore in FY2025."),
    ("seg", False, "Orion Foods revenue topped out below Rs 5,000 crore in FY2025."),
    ("seg", False, "Orion Foods revenue was below Rs 5,000 crore in FY2025."),
    ("seg", False, "Orion Foods revenue was above Rs 5,000 crore in FY2025."),
    ("seg", True, "Orion Foods का राजस्व वित्त वर्ष 2025 में ₹५,००० करोड़ रहा।"),
    ("seg", False, "Orion Foods का राजस्व FY2025 में ₹5,000 करोड़ नहीं था।"),
    ("years", True, "Orion Foods revenue was ₹5,234 crore in FY2025."),
    ("years", True, "Orion Foods made a net loss of ₹20 crore in FY2023."),
    ("years", False, "Orion Foods made a profit of ₹20 crore in FY2023."),
    ("years", True, "Orion Foods EPS was ₹8 in FY2025."),
    ("years", False, "Orion Foods EPS was ₹0.40 in FY2023."),
    ("years", False, "Orion Foods EPS was 8% in FY2025."),
    ("years", True, "Orion Foods net margin was 7.9% in FY2025."),
    ("years", True, "PAT of Orion Foods improved to ₹412 crore in FY2025 from ₹380 crore in "
     "FY2024."),
    ("years", False, "PAT of Orion Foods improved to ₹380 crore in FY2024 from ₹412 crore in "
     "FY2025."),
    ("years", True, "Orion Foods revenue: ₹4,100 crore (FY2023), ₹4,812 crore (FY2024) and "
     "₹5,234 crore (FY2025)."),
    ("years", False, "Orion Foods revenue: ₹4,812 crore (FY2023), ₹4,100 crore (FY2024) and "
     "₹5,234 crore (FY2025)."),
    ("years", False, "Orion Foods revenue crossed ₹5,000 crore for the first time in FY2025."),
    ("years", False, "Over three years Orion Foods revenue was ₹5,234 crore by FY2025."),
    ("years", False, "Orion Foods is worth ₹5,234 crore in FY2025."),
    ("years", False, "Orion Foods sold goods for ₹5,234 crore to one buyer in FY2025."),
    ("years", False, "Orion Foods revenue for the last ten years was ₹5,234 crore in FY2025."),
    ("years", False, "Orion Foods revenue and PAT added up to ₹5,234 crore in FY2025."),
    ("pctcol", False, "Orion Foods net profit was 7.9 crore in FY2025."),
    ("pctcol", False, "Orion Foods net profit was 7.9% in FY2025."),
    ("pctcol", False, "Orion Foods net profit rose 7.9% in FY2025."),
    ("pctcol", True, "Orion Foods net profit was Rs 412 crore in FY2025."),
    ("sign", True, "Orion Foods net loss was Rs 50 crore in FY2025."),
    ("sign", False, "Orion Foods net profit was Rs 50 crore in FY2025."),
    ("sign", True, "Orion Foods operating loss was Rs 15 crore in FY2025."),
    ("sign", False, "Orion Foods operating profit was Rs 15 crore in FY2025."),
    ("sign", False, "Orion Foods net debt was Rs 300 crore in FY2025."),
    ("sign", True, "Orion Foods swung to a net loss of Rs 50 crore in FY2025 from a net profit "
     "of Rs 20 crore in FY2024."),
    ("sign", False, "Orion Foods swung to a net profit of Rs 20 crore in FY2024 from a net loss "
     "of Rs 50 crore in FY2025."),
    ("sheet", True, "Orion Foods revenue was Rs 5,234 crore in FY2025."),
    ("sheet", True, "Orion Foods net profit was Rs 412 crore in FY2025."),
    ("sheet", False, "Orion Foods net profit was Rs 41,200 crore in FY2025."),
    ("sheet", True, "Orion Foods ROE was 18.2% in FY2025."),
    ("sheet", False, "Orion Foods stores were worth Rs 900 lakh in FY2025."),
    ("two", False, "Orion Foods revenue was Rs 5,000 crore in FY2025."),
    ("two", True, "Orion Foods net profit was Rs 300 crore in FY2025."),
    ("two", True, "On a consolidated basis, Orion Foods revenue was Rs 5,000 crore in FY2025."),
    ("two", False, "On a standalone basis, Orion Foods revenue was Rs 5,000 crore in FY2025."),
    ("two", False, "Orion Foods consolidated revenue was Rs 5,000 crore and standalone revenue "
     "Rs 5,000 crore in FY2025."),
    ("two", True, "Orion Foods consolidated revenue was Rs 5,000 crore and standalone revenue "
     "Rs 4,000 crore in FY2025."),
    ("q", True, "Orion Foods revenue grew 13.3% YoY in Q4 FY25."),
    ("q", False, "Orion Foods revenue grew 13.3% QoQ in Q4 FY25."),
    ("q", True, "Orion Foods revenue grew 10.7% sequentially in Q4 FY25."),
    ("q", False, "Orion Foods revenue grew 13.3% in Q4 FY25 over Q3 FY25."),
    ("q", True, "Orion Foods revenue grew 13.3% in Q4 FY25 over Q4 FY24."),
    ("q", False, "Orion Foods revenue grew 8.8% in Q4 FY25."),
    ("q", True, "Orion Foods revenue rose 8.8% to Rs 5,234 crore in FY25."),
    ("q", False, "Orion Foods revenue rose 8.8% to Rs 1,450 crore in Q4 FY25."),
    ("q", False, "Orion Foods revenue was Rs 5,234 crore in Q4 FY25 and FY25."),
    ("q", False, "Orion Foods revenue in the final quarter of FY25 was Rs 5,234 crore."),
    ("q", False, "Orion Foods first-half revenue was Rs 5,234 crore in FY25."),
    ("q", False, "Orion Foods nine-month revenue in FY25 was Rs 5,234 crore."),
    ("q", False, "Orion Foods quarterly revenue was Rs 5,234 crore in FY25."),
    ("q", True, "Orion Foods annual revenue was Rs 5,234 crore in FY25."),
    ("q", False, "Orion Foods revenue was Rs 5,234 crore in FY25 and grew 13.3%."),
    ("q", True, "Orion Foods revenue was Rs 5,234 crore in FY25 and grew 8.8%."),
]
# fmt: on
