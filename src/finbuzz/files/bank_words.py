"""What a payment was for, by fixed words and your own. What fits nothing is not guessed.

The words of a payment come from outside. They choose a name from this list and can do nothing else.
Whoever sends money by UPI or IMPS writes its words, so of these only a refund is read.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from finbuzz.files.bank import Line

OWN, SAVED, NOT_SORTED = "Between own accounts", "Invested", "Not sorted"
_IN = [
    ("Salary", r"salary|\bsal\b|payroll|wages"),
    ("Interest and dividends", r"\bint(erest)?\b|int\.?\s*(pd|paid|cr)|dividend|\bdiv\b"),
    ("Money back", r"refund|reversal|\brev\b|cash\s*back|returned|\brtn\b"),
    ("Sold investments", r"redemption|redeem|zerodha|groww|upstox|indian clearing corp|\bnscc?l\b"),
    ("Cash paid in", r"cash\s*dep|by cash|\bcdm\b"),
]
_OUT = [
    ("Cash taken out", r"\batm\b|\batw\b|\bnwd\b|\beaw\b|cash\s*(wdl|withdrawal)|self\s*chq"),
    (SAVED, r"mutual fund|\bsip\b|zerodha|groww|upstox|angel (one|broking)|\bkuvera\b|\bcams\b"
     r"|indian clearing corp|\bnsccl\b|\bnps\b|\bppf\b|fixed deposit|\bfd\b|\brd inst"
     r"|recurring dep"),
    ("Loan payments", r"\bemi\b|loan|\blic hfl\b|bajaj fin|home\s*fin"),
    ("Card bill", r"credit\s*card|card\s*(bill|payment)|\bcred\b|billdesk.*card|\bccpay\b"),
    ("Insurance", r"insurance|\blic\b|premium|policybazaar|star health|hdfc life|icici pru"),
    ("Rent", r"\brent\b|nobroker|landlord"),
    ("Tax", r"income\s*tax|\btds\b|\bgst\b|advance tax|cbdt|\btin\b"),
    ("Bank charges", r"charges?|\bchrg\b|\bfee\b|\bchg\b|\bamc\b|penalty|min(imum)? bal"),
    ("Power, phone and net", r"electric|\bbescom\b|\bmsedcl\b|(tata|adani|torrent) power|\bjio\b"
     r"|airtel|vodafone|\bvi\b|\bbsnl\b|broadband|recharge|\bgas\b|\bdth\b|water bill|\bact fiber"),
    ("Groceries", r"blinkit|zepto|bigbasket|big basket|dmart|d mart|grofers|instamart|supermarket"
     r"|kirana|grocer|\bmilk\b|reliance (fresh|smart)|\bspencers\b"),
    ("Eating out", r"swiggy|zomato|restaurant|\bcafe\b|dominos|pizza|mcdonald|\bkfc\b|starbucks"
     r"|chaayos|\bhotel\b"),
    ("Getting around", r"\buber\b|\bola\b|rapido|\bmetro\b|petrol|\bfuel\b|\b(hp|bp|io)cl\b"
     r"|indian ?oil|fastag|parking"),
    ("Travel", r"irctc|makemytrip|\bmmt\b|goibibo|indigo|air india|cleartrip|redbus|ixigo|\boyo\b"),
    ("Health", r"hospital|clinic|pharm|apollo|medplus|1mg|netmeds|diagnostic|\blab\b"),
    ("School and courses", r"school|college|university|tuition|\bfees\b|udemy|coursera|byju"),
    ("Shopping", r"amazon|flipkart|myntra|ajio|meesho|nykaa|croma|decathlon|\bikea\b|\bpos\b"),
    ("Fun", r"netflix|hotstar|spotify|prime video|bookmyshow|\bpvr\b|\binox\b|youtube|\bsony"),
]  # fmt: skip
NOT_SPENT = {OWN, SAVED}
BACK = "Money back"
_SENDER_WRITES = re.compile(r"\b(upi|imps|p2a|p2p|vpa)\b", re.I)


def _made(table: list[tuple[str, str]]) -> list[tuple[str, re.Pattern]]:
    return [(name, re.compile(words, re.I)) for name, words in table]


_INTO, _FROM = _made(_IN), _made(_OUT)


def sort(line: Line, yours: Sequence[tuple[str, str]] = ()) -> str:
    """Your own words come first, in your order. What fits nothing is not guessed."""
    # A bank glues words together with - / _ and @, and \b does not end at _.
    words = " ".join(re.sub(r"[-_/@*:.|]", " ", line.words).split()).lower()
    for part, name in yours:
        wanted = " ".join(re.sub(r"[-_/@*:.|]", " ", part).split()).lower()
        if wanted and wanted in words:
            return name
    told = line.amount > 0 and _SENDER_WRITES.search(words)
    for name, pattern in _INTO if line.amount > 0 else _FROM:
        if pattern.search(words) and (not told or name == BACK):
            return name
    return NOT_SORTED
