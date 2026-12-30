"""How filings and people name the same thing. Each line is one thing in its usual forms.

Only names that mean the same in an Indian filing stand on one line. A question in one form then
also finds the others: "contingent liabilities" are "claims not acknowledged as debts".
"""

from __future__ import annotations

import re
from functools import lru_cache

# ruff: noqa: E501
LINES = """
contingent liabilities | claims not acknowledged as debts | claims against the company
net profit | profit after tax | pat | profit for the year | profit for the period | profit loss for the year | profit loss for the period | profit loss after tax | net profit loss | net profit after tax | profit for the quarter | net loss | loss after tax | loss for the year
profit before tax | pbt | profit loss before tax
revenue from operations | revenue | net sales | sales | turnover | income from operations
total income | total revenue | revenue including other income | income including other income
segment | division | vertical | business segment
earnings per share | eps | earnings per equity share
employees | headcount | workforce | staff | manpower | personnel | permanent employees
capital adequacy ratio | crar | capital to risk weighted assets ratio | capital adequacy | total capital ratio
gross npa | gross non performing assets | gnpa | gross npas
net npa | net non performing assets | nnpa | net npas
net interest margin | nim
provision coverage ratio | pcr | provision coverage
corporate social responsibility | csr
research and development | r&d
capital expenditure | capex | additions to fixed assets
borrowings | debt | loans | indebtedness
net worth | networth | shareholders funds | total equity
capacity utilisation | utilisation of capacity | capacity used
cash from operating activities | cash from operations | cash generated from operations | cash flow from operations | cash flows from operating activities
finance costs | interest expense | borrowing costs | finance cost
attrition | turnover rate | employee turnover
stores | outlets | showrooms
new shares | fresh issue | equity shares offered | issue of equity shares
advertising | ad spend | brand spend | advertisement
inventories | stock in trade | inventory
trade receivables | receivables | debtors
cost of materials consumed | raw material cost
electric vehicles | evs | ev
cash at the end of the year | cash and cash equivalents at the end of the year | closing cash | cash equivalents as at the end of the period
related party transactions | transactions with related parties | related party disclosures
debt equity ratio | debt to equity | gearing
segment revenue | revenue of the segment | external revenue
segment result | segment profit | profit of the segment | segment results
ebitda margin | ebitda as a percentage
dividend per share | dividend | final dividend | interim dividend
outside debt | external debt
money | net proceeds | objects of the issue | objects of the offer | use of proceeds | issue proceeds
exports | exported
annual general meeting | agm
assets under management | aum
women | female | females
men | male | males
well being | wellbeing
proposed | recommended
begin | start | commencement | commence | opening
"""
NAMES = """
registrar to the issue | registrar to the offer | registrar and share transfer agent
statutory auditors | auditors | auditors of the company | joint statutory auditors
promoters | promoters of our company | co promoter
lead manager | book running lead manager | merchant banker
managing director | chief executive officer | md & ceo
group companies | group entities | group company
"""
"""The same for questions that a name answers."""
_NO_MATTER = """
a an the of in on at for from to by with as and or is are was were be been has have had do does
did what which who whom whose when where why how much many there it its this that these those
any their they he she we our i you me my please show tell give find about into per company
companys not amount amounts value figure figures number total come came comes made make get got
go goes same say said says spent spend offered ratio rate percent percentage share part stake
year quarter half months today now new currently group consolidated standalone declared paid
hold holds held own owns his her him if will would should may can also s
"""
_SMALL = frozenset(_NO_MATTER.split())
VERBS = frozenset(
    (
        "spent",
        "spend",
        "paid",
        "declared",
        "offered",
        "hold",
        "holds",
        "held",
        "own",
        "owns",
        "made",
    )
)
"""Small words that still decide between two rows that name the same thing."""
_NUMBERS = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "ten": "10",
    "twenty": "20",
}  # fmt: skip
_FORMS = {
    "highest": "high", "lowest": "low", "largest": "large", "biggest": "big", "repaid": "repay",
    "repayment": "repay", "repayments": "repay", "payment": "pay", "payments": "pay", "paid": "pay",
    "aged": "age", "old": "age", "bought": "buy", "built": "build", "sold": "sell",
    "grew": "grow", "grown": "grow", "growth": "grow", "spent": "spend", "held": "hold",
    "began": "begin", "begun": "begin", "lent": "lend", "lost": "lose", "given": "give",
}  # fmt: skip
"""Forms that no ending shows."""
_WORD = re.compile(r"[a-z](?:[a-z]|&(?=[a-z]))*|\d[\d,]*(?:\.\d+)?")


@lru_cache(100_000)
def stem(word: str) -> str:
    """Good enough to bring utilisation and utilized, liability and liabilities together."""
    word = _NUMBERS.get(word) or _FORMS.get(word, word)
    if len(word) < 4 or not word.isalpha():
        return word
    word = word.replace("iz", "is")
    for end, put in (
        ("isation", "is"), ("erage", "er"), ("ations", "at"), ("ation", "at"), ("ies", "y"), ("ings", ""),
        ("ing", ""), ("sses", "ss"), ("ers", "er"), ("ed", ""), ("ise", "is"), ("es", "e"),
        ("s", ""),
    ):  # fmt: skip
        if word.endswith(end) and len(word) - len(end) >= 3 and not word.endswith("ss"):
            word = word[: len(word) - len(end)] + put
            break
    return word.rstrip("e") if len(word) > 4 else word


def plain(text: str) -> list[str]:
    return _WORD.findall(text.casefold().replace("’", "").replace("'", ""))


def stems(text: str) -> list[str]:
    return [stem(w) for w in plain(text)]


def is_small(word: str) -> bool:
    return word in _SMALL


def _read() -> list[list[tuple[str, ...]]]:
    both = LINES.strip().splitlines() + NAMES.strip().splitlines()
    return [[tuple(stems(x)) for x in line.split("|")] for line in both]


GROUPS = _read()
OF_NAMES = frozenset(tuple(stems(x)) for x in NAMES.replace("|", "\n").strip().splitlines())
