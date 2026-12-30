"""Which companies share a promoter? A labelled set, written before the code that answers it.

Nine made-up companies whose made-up filings name their promoters the three ways Indian filings do:
the table "Shares held by promoters" in an annual report, the cover of an offer document, and the
shareholding pattern. Each trap is one that real filings hold: a name in capitals, initials, a
person who is a director only, a competitor's promoter in running text, somebody who sold out, a
company without a promoter, and a filing that says nothing about them.
"""

from __future__ import annotations

FILL = "The company works in many places and keeps to its values in all it does. "


def _report(name: str, year: str, *more) -> list:
    return [[("head", f"{name} Annual Report {year}"), FILL], [("head", "Outlook"), FILL], *more]


def _held(day: str, *rows: tuple[str, str, str]) -> list:
    total = sum(float(r[2]) for r in rows)
    return [
        ("head", "Notes to the financial statements"),
        "Shares held by promoters at the end of the year",
        [["S. No", "Promoter name", f"No. of shares {day}", "% of total shares"],
         *([str(n), *r] for n, r in enumerate(rows, start=1)),
         ["Total", "", "", f"{total:.2f}"]],
    ]  # fmt: skip


FILINGS = [
    {"symbol": "ALPHA", "name": "Alpha Motors Limited", "kind": "annual report",
     "period": "FY2025", "published_on": "2025-06-10",
     "pages": _report("Alpha Motors Limited", "2024-25", _held(
         "31 March 2025", ("Rajesh Kumar Mehta", "1,24,50,000", "24.90"),
         ("Sunita Mehta", "50,00,000", "10.00"),
         ("Mehta Holdings Private Limited", "75,00,000", "15.00")))},
    {"symbol": "BETA", "name": "Beta Foods Limited", "kind": "offer document", "period": "",
     "published_on": "2024-09-02",
     "pages": [
         [("head", "Beta Foods Limited"), "Red Herring Prospectus dated September 2, 2024",
          "OUR PROMOTERS: RAJESH KUMAR MEHTA, ANIL SHAH AND SHAH FAMILY TRUST",
          "Initial public offer of equity shares of face value of Rs 10 each."],
         [("head", "Risk factors"), "We compete with larger food companies. " + FILL],
         [("head", "Our promoters and promoter group"),
          "Our Promoters are Rajesh Kumar Mehta, Anil Shah and Shah Family Trust. As on the date "
          "of this Red Herring Prospectus, our Promoters hold 80.00% of our equity shares."]]},
    {"symbol": "GAMMA", "name": "Gamma Cables Limited", "kind": "exchange notice", "period": "",
     "published_on": "2025-07-15",
     "pages": [[
         ("head", "Gamma Cables Limited"), "Shareholding pattern for the quarter ended June 2025",
         ("head", "Table II - Statement showing shareholding pattern of the Promoter and Promoter "
          "Group"),
         [["Category and name of the shareholders", "Entity type", "No. of shares held",
           "Shareholding as a % of total shares"],
          ["Individuals/Hindu undivided Family", "", "10,00,000", "5.00"],
          ["PRAKASH NAIR", "Promoter", "10,00,000", "5.00"],
          ["Any Other (specify)", "", "90,00,000", "45.00"],
          ["Bodies Corporate", "", "90,00,000", "45.00"],
          ["MEHTA HOLDINGS PVT LTD", "Promoter Group", "90,00,000", "45.00"],
          ["Sub-Total (A)(1)", "", "1,00,00,000", "50.00"]],
     ]]},
    {"symbol": "DELTA", "name": "Delta Paints Limited", "kind": "annual report",
     "period": "FY2025", "published_on": "2025-06-20",
     "pages": _report("Delta Paints Limited", "2024-25", _held(
         "31 March 2025", ("R. K. Mehta", "30,00,000", "30.00"),
         ("Farida Irani", "20,00,000", "20.00")))},
    {"symbol": "EPSI", "name": "Epsilon Chemicals Limited", "kind": "annual report",
     "period": "FY2025", "published_on": "2025-06-25",
     "pages": _report(
         "Epsilon Chemicals Limited", "2024-25",
         [("head", "Board of directors"), "Rajesh Kumar Mehta is an independent director. He is a "
          "promoter of Alpha Motors Limited.",
          ("head", "Competition"), "Our largest competitor is owned by its promoter Anil Shah."],
         _held("31 March 2025", ("Kavita Rao", "60,00,000", "60.00")))},
    {"symbol": "ZETA", "name": "Zeta Tyres Limited", "kind": "annual report", "period": "FY2024",
     "published_on": "2024-06-15",
     "pages": _report("Zeta Tyres Limited", "2023-24", _held(
         "31 March 2024", ("Anil Shah", "25,00,000", "25.00"),
         ("Gopal Iyer", "25,00,000", "25.00")))},
    {"symbol": "ZETA", "name": "Zeta Tyres Limited", "kind": "annual report", "period": "FY2025",
     "published_on": "2025-06-16",
     "pages": _report("Zeta Tyres Limited", "2024-25", _held(
         "31 March 2025", ("Anil Shah", "0", "0.00"), ("Gopal Iyer", "50,00,000", "50.00")))},
    {"symbol": "ETA", "name": "Eta Hotels Limited", "kind": "annual report", "period": "FY2025",
     "published_on": "2025-06-30",
     "pages": _report("Eta Hotels Limited", "2024-25", [
         ("head", "Shareholding"), "Our Company is a professionally managed company and does not "
         "have an identifiable promoter."])},
    {"symbol": "THETA", "name": "Theta Pipes Limited", "kind": "annual report",
     "period": "FY2025", "published_on": "2025-07-01",
     "pages": _report("Theta Pipes Limited", "2024-25", _held(
         "31 March 2025", ("Mr. Anil Shah", "40,00,000", "40.00"),
         ("Anil Shah (HUF)", "10,00,000", "10.00")))},
    {"symbol": "IOTA", "name": "Iota Textiles Limited", "kind": "annual report",
     "period": "FY2025", "published_on": "2025-07-02",
     "pages": _report("Iota Textiles Limited", "2024-25")},
]  # fmt: skip

SHARED = [
    # What is asked, as a person writes it, the company or name, the day, and the right companies.
    ("Which companies share a promoter with Alpha Motors?", "ALPHA", None, {"BETA", "GAMMA"}),
    ("Which companies share a promoter with Beta Foods?", "BETA", None, {"ALPHA", "THETA"}),
    ("Which companies share a promoter with Beta Foods?", "BETA", "2024-12-31", {"ZETA"}),
    ("Which companies share a promoter with Gamma Cables?", "GAMMA", None, {"ALPHA"}),
    ("Which companies share a promoter with Epsilon Chemicals?", "EPSI", None, set()),
    ("Which companies share a promoter with Zeta Tyres?", "ZETA", None, set()),
    ("Which companies share a promoter with Theta Pipes?", "THETA", None, {"BETA"}),
    ("Which companies share a promoter with Delta Paints?", "DELTA", None, set()),
    ("Of which companies is Rajesh Kumar Mehta a promoter?", "Rajesh Kumar Mehta", None,
     {"ALPHA", "BETA"}),
    ("Of which companies is Anil Shah a promoter?", "Anil Shah", None, {"BETA", "THETA"}),
    ("Of which companies is Anil Shah a promoter?", "Anil Shah", "2024-07-01", {"ZETA"}),
    ("Which companies belong to Mehta Holdings?", "Mehta Holdings Private Limited", None,
     {"ALPHA", "GAMMA"}),
    ("Of which companies is Kavita Rao a promoter?", "Kavita Rao", None, {"EPSI"}),
    ("Of which companies is Gopal Iyer a promoter?", "Gopal Iyer", None, {"ZETA"}),
]  # fmt: skip
PERHAPS = {"ALPHA": {"DELTA"}, "DELTA": {"ALPHA", "BETA"}, "BETA": {"DELTA", "THETA"}}
"""Names that may be the same person or not: initials, and a family's joint account. Said apart."""
NO_PROMOTER = {"ETA"}
NOT_READ = {"IOTA"}
"""The filing says nothing. Whoever asks must hear that, and not "it shares none"."""
