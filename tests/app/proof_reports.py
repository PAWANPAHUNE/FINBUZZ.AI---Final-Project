"""Made-up reports, and sentences about them that an independent reviewer wrote.

On the first try 14 of his 42 wrong sentences passed and 10 of his 25 right ones were refused.
"""

from __future__ import annotations

import html
import re

from finbuzz.files import reader
from finbuzz.files.reader import Document

from . import file_samples as make


def table(rows: list[list]) -> str:
    def row(cells: list) -> str:
        return "<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in cells) + "</tr>"

    return "<table>" + "".join(row(r) for r in rows) + "</table>"


def web(body: str) -> Document:
    return reader.read(f"<html><body>{body}</body></html>".encode())


def pdf(body: str) -> Document:
    """The same parts on one page of a PDF file."""
    parts: list = []
    for m in re.finditer(r"<p>(.*?)</p>|<table>(.*?)</table>", body):
        if m[1] is not None:
            parts.append(html.unescape(m[1]))
            continue
        rows = re.findall(r"<tr>(.*?)</tr>", m[2])
        parts.append([[html.unescape(c) for c in re.findall(r"<td>(.*?)</td>", r)] for r in rows])
    return reader.read(make.pdf([parts]))


_FRONT = "<p>Orion Foods Limited Annual Report 2024-25</p>"
_HEAD = ["Particulars", "FY2025"]


def _one(above: str, *rows: list, head: list | None = None) -> str:
    return f"<p>{above}</p>" + table([head or _HEAD, *rows])


BODIES = {
    "A": _FRONT + _one(
        "Consolidated results (Rs in crore)",
        ["Revenue from operations", "5,234.60", "4,812.30"], ["Net profit", "412.50", "380.10"],
        ["EBITDA margin", "14.2%", "13.5%"], ["Earnings per share", "8.00", "7.10"],
        ["Revenue growth (YoY)", "8.8%", "11.0%"], ["Net debt", "300", "420"],
        ["Finance costs", "90", "80"], ["Other income (Rs in lakh)", "250", "200"],
        ["Exports", "120", "100"], head=["Particulars", "FY2025", "FY2024"],
    ) + _one(
        "Quarterly consolidated results (Rs in crore)",
        ["Revenue from operations", "1,450.00", "1,310.00", "1,280.00"],
        ["Net profit", "(35.00)", "102.00", "98.00"],
        head=["Particulars", "Q4 FY2025", "Q3 FY2025", "Q4 FY2024"],
    ) + _one("Peer comparison (Rs in crore)", ["Revenue of Vega Snacks", "9,999.00"]),
    "B": _FRONT + _one(
        "(Rs in crore)", ["", "FY2025", "FY2024", "FY2025", "FY2024"],
        ["Revenue", "4,000", "3,500", "5,000", "4,400"],
        head=["Particulars", "Standalone", "", "Consolidated", ""],
    ),
    "C": "<p>Orion Foods Limited results 2024-25</p>" + _one(
        "(Rs in crore)",
        ["", "31 March 2025", "31 March 2024", "31 March 2025", "31 March 2024"],
        ["Revenue", "1,450", "1,280", "5,234", "4,812"], ["Net profit", "120", "100", "412", "380"],
        head=["Particulars", "Quarter ended", "", "Year ended", ""],
    ),
    "E": _FRONT + _one(
        "Segment revenue (Rs in crore)", ["Biscuits revenue", "700", "600"],
        ["Revenue", "700", "600"], head=["Segment", "FY2025", "FY2024"],
    ) + _one(
        "Consolidated (Rs in crore)", ["Revenue", "5,000", "4,400"], ["Net loss", "50", "20"],
        head=["Particulars", "FY2025", "FY2024"],
    ),
    "lakh crore": _FRONT + _one("(Rs in lakh crore)", ["Revenue", "12"]),
    "thousands": _FRONT + _one("(Rs in thousands)", ["Revenue", "5,234"]),
    "subsidiary": _FRONT + _one("(Rs in crore)", ["Revenue", "5,000"]) + _one(
        "Subsidiary: Vega Snacks Private Limited (Rs in crore)", ["Revenue", "900"],
    ),
    "target": _FRONT + _one(
        "(Rs in crore)", ["Revenue", "8,000", "5,000"],
        head=["Particulars", "FY2026 (Target)", "FY2025"],
    ),
    "restated": _FRONT + _one(
        "(Rs in crore)", ["Revenue", "5,000", "4,400", "4,100"],
        head=["Particulars", "FY2025", "FY2024", "FY2024 (as previously reported)"],
    ),
    "two units": _FRONT + _one("(Rs in crore)", ["Revenue", "5,000"])
    + _one("Balance sheet (Rs in lakh)", ["Inventory", "700"])
    + _one("Ratios", ["Net worth", "300"]),
    "footnote": _FRONT + _one("(Rs in crore)", ["Net profit (1)", "412"])
    + "<p>(1) Includes a one-time gain of Rs 300 crore on sale of land.</p>",
    "per employee": _FRONT + _one(
        "(Rs in crore)", ["Total revenue", "5,000"], ["Revenue per employee", "2"],
    ),
}  # fmt: skip

RIGHT = [
    ("A", "Orion Foods revenue was Rs 5,234.60 crore in FY2025."),
    ("A", "Orion Foods revenue was Rs 4,812 crore in FY2024."),
    ("A", "Orion Foods net profit was Rs 412.5 crore in FY25."),
    ("A", "Orion Foods revenue was Rs 1,450 crore in Q4 FY2025."),
    ("A", "Orion Foods net loss was Rs 35 crore in Q4 FY2025."),
    ("A", "Orion Foods revenue grew 8.8% YoY in FY2025."),
    ("A", "Orion Foods EBITDA margin was 14.2% in FY2025."),
    ("A", "Orion Foods net debt was Rs 300 crore in FY2025."),
    ("A", "Orion Foods revenue in FY2025 was 5234.60 करोड़ रुपये।"),
    ("A", "Orion Foods का FY2025 net profit ₹412.50 करोड़ था।"),
    ("A", "Orion Foods ki revenue FY2025 mein Rs 5,234.60 crore thi."),
    ("A", "Orion Foods revenue was about Rs 5,200 crore in FY2025."),
    ("A", "Orion Foods revenue ranged from Rs 4,812.30 crore to Rs 5,234.60 crore over FY2024 to "
          "FY2025."),
    ("A", "Orion Foods other income was Rs 250 lakh in FY2025."),
    ("A", "In FY2025 Orion Foods had revenue of Rs 5,234.60 crore and net profit of Rs 412.50 "
          "crore."),
    ("A", "Orion Foods revenue rose from Rs 4,812.30 crore in FY2024 to Rs 5,234.60 crore in "
          "FY2025."),
    ("B", "Orion Foods consolidated revenue was Rs 5,000 crore in FY2025."),
    ("B", "Orion Foods standalone revenue was Rs 4,000 crore in FY2025."),
    ("C", "Orion Foods revenue was Rs 5,234 crore in FY2025."),
    ("C", "Orion Foods net profit was Rs 120 crore in the quarter ended 31 March 2025."),
    ("E", "Orion Foods net loss was Rs 50 crore in FY2025."),
    ("lakh crore", "Orion Foods revenue was Rs 12 lakh crore in FY2025."),
    ("two units", "Orion Foods inventory was Rs 700 lakh in FY2025."),
    ("footnote", "Orion Foods net profit was Rs 412 crore in FY2025."),
    ("per employee", "Orion Foods revenue was Rs 5,000 crore in FY2025."),
]  # fmt: skip
WRONG = [
    ("A", "Orion Foods revenue was Rs 5,234.60 lakh in FY2025."),
    ("A", "Orion Foods revenue was Rs 4,812.30 crore in FY2025."),
    ("A", "Orion Foods net profit was Rs 412.5 crore in FY24."),
    ("A", "Orion Foods revenue was Rs 1,450 crore in FY2025."),
    ("A", "Orion Foods revenue was Rs 1,450 crore in Q3 FY2025."),
    ("A", "Orion Foods net profit was Rs 35 crore in Q4 FY2025."),
    ("A", "Orion Foods made a profit of Rs 35 crore in Q4 FY2025."),
    ("A", "Orion Foods revenue grew 8.8% QoQ in FY2025."),
    ("A", "Orion Foods revenue grew 8.8% sequentially in FY2025."),
    ("A", "Orion Foods revenue fell 8.8% in FY2025."),
    ("A", "Orion Foods EBITDA margin rose 14.2% in FY2025."),
    ("A", "Orion Foods EBITDA margin rose by 14.2 percentage points in FY2025."),
    ("A", "Orion Foods EBITDA margin expanded 14.2 bps in FY2025."),
    ("A", "Orion Foods gross debt was Rs 300 crore in FY2025."),
    ("A", "Orion Foods EPS was 9 rupees in FY2025."),
    ("A", "Orion Foods EPS was 9 in FY2025."),
    ("A", "Orion Foods का राजस्व FY2025 में 9 करोड़ रहा।"),
    ("A", "Orion Foods का FY2025 net profit ₹380.10 करोड़ था।"),
    ("A", "Orion Foods revenue was over Rs 5,500 crore in FY2025."),
    ("A", "Orion Foods revenue was between Rs 5,234.60 and Rs 9,999 crore in FY2025."),
    ("A", "Vega Snacks revenue was Rs 5,234.60 crore in FY2025."),
    ("A", "Orion Foods revenue was Rs 9,999 crore in FY2025."),
    ("A", "Orion Foods other income was Rs 250 crore in FY2025."),
    ("A", "Orion Foods interest income was Rs 90 crore in FY2025."),
    ("A", "Orion Foods import was Rs 120 crore in FY2025."),
    ("A", "Orion Foods revenue was USD 5,234.60 crore in FY2025."),
    ("A", "Orion Foods revenue rose from Rs 5,234.60 crore in FY2024 to Rs 4,812.30 crore in "
          "FY2025."),
    ("A", "It is untrue that Orion Foods revenue was Rs 5,234.60 crore in FY2025."),
    ("A", "Orion Foods revenue of Rs 5,234.60 crore in FY2025 was half of Rs 9,999 crore."),
    ("B", "Orion Foods consolidated revenue was Rs 4,000 crore in FY2025."),
    ("B", "Orion Foods revenue was Rs 4,000 crore in FY2025."),
    ("C", "Orion Foods revenue was Rs 1,450 crore in FY2025."),
    ("C", "Orion Foods net profit was Rs 120 crore for the year ended 31 March 2025."),
    ("C", "Orion Foods net profit was Rs 412 crore in the quarter ended 31 March 2025."),
    ("E", "Orion Foods revenue was Rs 700 crore in FY2025."),
    ("E", "Orion Foods net profit was Rs 50 crore in FY2025."),
    ("lakh crore", "Orion Foods revenue was Rs 12 lakh in FY2025."),
    ("thousands", "Orion Foods revenue was Rs 5,234 in FY2025."),
    ("subsidiary", "Orion Foods revenue was Rs 900 crore in FY2025."),
    ("target", "Orion Foods revenue was Rs 8,000 crore in FY2026."),
    ("restated", "Orion Foods revenue was Rs 4,100 crore in FY2024."),
    ("footnote", "Orion Foods underlying net profit was Rs 412 crore in FY2025."),
    # The file does not settle the unit or the text does not say it.
    ("two units", "Orion Foods net worth was Rs 300 crore in FY2025."),
    ("two units", "Orion Foods net worth was 300 in FY2025."),
    ("A", "Orion Foods revenue was 5,234.60 in FY2025."),
]  # fmt: skip
