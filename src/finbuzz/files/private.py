"""Cuts account numbers short before a result is kept. The file itself keeps them, encrypted.

It knows numbers by their shape, by the word before them and by the head of their column. A shape
that is also an ordinary figure needs one of the other two, or the check digit of its kind.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from itertools import pairwise
from typing import Any

_SHOWN = 4
HIDDEN = "[address]"
_NEAR = 30
"""Letters before a number that are looked at."""
_STRONG = (
    r"folio|a/?c|acc(?:oun)?t|aadhaa?r|uid(?:ai)?|mobile|phone|telephone|tel|demat|ucc|crn|cif|"
    r"ckyc|kyc|ifsc|pan|gstin"
)
"""Words that stand right before a number of a person."""
_SOFT = r"client|customer|cust|contact|nominee|dp|bo|kin"
"""Words that do so with "no" or "id" behind them. "Client 200000" can be anything."""
_NO = r"\s*+(?:no|nos|number|num|id|code)\b"
_BREAK = r"(?:(?:[^\S\n]|[-–—/|_*#:\\.·•~])++)"
"""What may stand between two pieces of one number."""
_YEARS = r"(?!(?:19|20)\d\d[\s-](?:19|20)\d\d\b)"
_AADHAAR = rf"{_YEARS}[2-9]\d{{3}}{_BREAK}\d{{4}}{_BREAK}\d{{4}}"
_CARD = rf"{_YEARS}\d{{4}}(?:{_BREAK}\d{{4}}){{3}}|\d{{16}}"
_SURE = (
    rf"IN\d{{6}}{_BREAK}?\d{{8}}"  # a demat account at NSDL
    rf"|1[23]\d{{6}}{_BREAK}?\d{{8}}"  # at CDSL
    r"|[A-Z]{3}[ABCFGHJLPT][A-Z]\d{4}[A-Z]"  # PAN, the number of the tax office
    rf"|(?:\+?91{_BREAK}?|0)[6-9]\d{{4}}{_BREAK}?\d{{5}}"  # a mobile phone
)
_LIKELY = r"[6-9]\d{9}|\d{6,}/\d{1,3}"
"""A mobile phone, or a folio with its check digit. Beside a word of money it is a figure."""
_MONEY = re.compile(
    r"(?:\b(?:revenue|turnover|volume|value|amount|sales|profit|income|total|balance|capital|cost|"
    r"debt|assets|cash|price|qty|quantity|rs|inr)(?:\s(?:of|was|is|in|at|for))?|[₹$])[\s.:=-]*\Z",
    re.IGNORECASE,
)
_COUNTED = re.compile(r"\s?(?:shares|units|rupees|crores?|cr|lakhs?|rs|inr|/-|%)(?!\w)", re.I)
_SHAPES = re.compile(
    rf"(?<![\w.,])(?:(?P<sure>{_SURE})|(?P<likely>{_LIKELY})|(?P<card>{_CARD})|(?P<aadhaar>{_AADHAAR}))(?![\w/]|[.,]\d)",
    re.IGNORECASE,
)
_NAMED = re.compile(
    rf"\b((?:(?:{_STRONG})\b(?:{_NO})?|(?:{_SOFT}){_NO})[\s.:#=-]*+)"
    rf"({_YEARS}\d{{4,}}+(?:(?:[^\S\n]|[-–—/|_*#])++\d{{4,}}+)++(?![\w]|[.,]\d)|"
    rf"[6-9]\d{{4}} \d{{5}}|"
    r"[A-Z]{0,6}\d[A-Z0-9]*+"
    r"(?:(?:(?:[^\S\n]|[,.(])*+[/|_–—*#\\-](?:[^\S\n]|[,.(/|_–—*#\\-])*+"
    # Letters and under four digits are no whole number, so digits after spaces go with them.
    r"|(?:(?<=[A-Z]\d)|(?<=[A-Z]\d\d)|(?<=[A-Z]\d{3}))[^\S\n]++(?=\d{3,}+(?!\w|[.,]\d))"
    r"|(?:[^\S\n]|[,.(])++(?=[A-Z]{1,4}\d))[A-Z]{0,4}\d[A-Z0-9]*+)*)(?!\w|[.,]\d)",
    re.IGNORECASE,
)
_BANK = re.compile(r"\b(bank[\s.:#=-]*+)(\d{9,18})(?!\w|[.,]\d)", re.IGNORECASE)
_TRADE = (
    r"\d{1,7}(?:\.\d+)?@(?:rs\.?|inr)?\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?(?:rs|inr|each|per)?\.?"
    r"(?![\w@.-])"
)
_ADDRESS = re.compile(
    rf"(?<![\w.+-])(?!{_TRADE})[\w.+-]++(?:@(?!\d++(?:\.\d++)?+\.?(?![\w.@-]))[\w.+-]*[\w-])+",
    re.IGNORECASE,
)
"""Not "10@1500", which is a trade."""
_PAYMENT = re.compile(r"\s*+UPI-(?!id\b|ID\b)")
"""How a bank writes a payment: whom, the address and what for, all joined by "-"."""
_FIGURE = re.compile(r"\d{1,12}")
_NOT_ONE = re.compile(
    r"IN[A-Z0-9]{9}\d|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2}"
    r"|(?:FY|AY|CY)?\s?(?:19|20)\d\d(?:\s?[-–/]\s?(?:(?:19|20)?\d\d))?", re.I
)  # fmt: skip
"""The number of a security, a day, or years."""
_HEAD = re.compile(rf"\b(?:{_STRONG}|{_SOFT}|holder|e-?mail)\b", re.IGNORECASE)
_NO_HEAD = re.compile(
    r"\b(?:qty|quantity|units?|shares|charges?|fees?|balance|value|amount|amt|price|rate|nav|date|"
    r"type|status|name|holdings?)\b",
    re.IGNORECASE,
)
_LABEL = re.compile(
    rf"\A\s*+(?:[\w-]++\s++)?(?:(?:{_STRONG}|{_SOFT})\b(?:{_NO})?[\s.]*+)+[:#-]?\s*+",
    re.IGNORECASE,
)
"""A whole cell at the left of a number, as "Bank account no." but not as "DP Wires"."""
_NUMBER = re.compile(
    r"\A(?:[\s₹$()+-]*+(?:rs\.?)?\s*+\d[\d,./:\s-]*+%?\)?|(?:[^\d\n]*+\d){6}[^\n]*"
    r"|(?!(?:[FAC]Y|jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[^A-Z])"
    r"[A-Z]{2,6}\d(?:[A-Z ./|_–—-]*+\d){3,}+[A-Z]*)",
    re.IGNORECASE,
)


def short(account: str) -> str:
    return f"...{account[-_SHOWN:]}" if len(account) > _SHOWN else account


_GROUP = re.compile(r"(?:[^\W_]|[\u0300-\u036f\u0900-\u0dff])++")
"""Letters and digits of any script. In those of India the signs for vowels are no letters."""
_INITIALS = 3


def _plain(text: str) -> str:
    """Digits of any script as 0 to 9, wide letters as usual ones and hard spaces as spaces. Every
    sign stays in its place."""
    if text.isascii():
        return text
    return "".join(_plain_sign(c) for c in text)


def _plain_sign(c: str) -> str:
    if (digit := unicodedata.digit(c, None)) is not None:
        return str(digit)
    usual = unicodedata.normalize("NFKC", c)
    return usual if len(usual) == 1 else c


def plain(text: str) -> str:
    return _plain(text)


def name_key(account: str) -> str:
    """A name of an account as it is compared: without case, spaces or signs. A short form keeps
    them, because "...1234" is not the number 1234."""
    text = _plain(account).casefold()
    if text.lstrip().startswith("..."):
        return "".join(text.split())
    return "".join(_GROUP.findall(text))


def in_own_words(account: str) -> str:
    """An account as a person named it, "Zerodha AB123456", with only its number cut short."""
    if account.startswith("..."):
        return account
    for start, end in reversed(numbers(account)):
        whole = "".join(c for c in account[start:end] if c.isalnum())
        digits = sum(c.isdigit() for c in whole)
        # A broker also gives codes such as "ABC123" and "2ABC3D".
        number = digits >= _SHOWN or (digits > 1 and len(whole) > _SHOWN + 1)
        if number and len(whole) > _SHOWN:
            account = account[:start] + short(whole) + account[end:]
    return account


def numbers(text: str) -> list[tuple[int, int]]:
    """Where numbers stand. One may be written in pieces with any signs between them, "AB12-CD34"
    or "AB12 - CD34", which are judged together. A longer word beside it is no piece of it."""
    text, found = _plain(text), []
    run: list[list[re.Match]] = []
    """Pieces that a sign joins, and beside them those with only a space between."""
    end = 0
    for group in (*_GROUP.finditer(text), None):
        between = text[end : group.start()] if group else ""
        word = group is None or group[0].isalpha() and len(group[0]) > _SHOWN
        if word:
            found += _number(run)
            run = []
        if group:
            end = group.end()
        if group and not word:
            if run and between.strip():
                run[-1].append(group)
            else:
                run.append([group])
    return found


def _number(run: list[list[re.Match]]) -> list[tuple[int, int]]:
    """Words before and after the number are left out: "HDFC 2" is a name."""
    while run and _is_word(run[0], run[1:2]):
        run = run[1:]
    while run and _is_word(run[-1], run[-2:-1]):
        run = run[:-1]
    return [(run[0][0].start(), run[-1][-1].end())] if run else []


def _is_word(pieces: list[re.Match], beside: list[list[re.Match]]) -> bool:
    here, there = ("".join(p[0] for p in some) for some in (pieces, *(beside or [[]])))
    if any(c.isdigit() for c in here):
        return False
    # "AB 1234" and "AB12 CDEF" are numbers.
    mixed = there.isalnum() and not there.isalpha() and not there.isdigit()
    return not (there and len(here) <= _INITIALS or mixed and here.isupper())


def shortened(
    accounts: Iterable[str], cut: Callable[[str], str] = short
) -> dict[str, str]:  # fmt: skip
    """Each account cut short. Two that end alike get a number, because they stay two accounts:
    what was bought in one is not sold from the other."""
    alike: dict[str, dict[str, list[str]]] = {}
    for account in sorted(set(accounts)):
        short_form = cut(account)
        alike.setdefault(name_key(short_form), {}).setdefault(name_key(account), []).append(account)
    return {
        a: cut(spelt[0]) if len(same) == 1 else f"{cut(spelt[0])} ({n})"
        for same in alike.values() for n, spelt in enumerate(same.values(), 1) for a in spelt
    }  # fmt: skip


def hide(value: Any, accounts: Iterable[str] = ()) -> Any:
    """The same value with every known account and every number of a person in its texts cut
    short. Inside a list or a table a text of digits only is a figure."""

    def cut(x: str, inside: bool) -> str:
        return x if inside and _FIGURE.fullmatch(x.strip()) else _in_text(x)

    return _each_text(renamed(value, shortened(a for a in accounts if len(a) > _SHOWN)), cut)


def renamed(value: Any, names: Mapping[str, str]) -> Any:
    """The same value with each of these names replaced in all of its texts."""
    longest = sorted(names, key=len, reverse=True)

    def cut(x: str, _: bool) -> str:
        for name in longest:
            x = x.replace(name, names[name])
        return x

    return _each_text(value, cut)


def _each_text(value: Any, change: Callable[[str, bool], str], inside: bool = False) -> Any:
    """`change` gets each text, and whether it stands inside a list or a table."""
    if isinstance(value, str):
        return change(value, inside)
    if isinstance(value, dict):
        return {k: _each_text(v, change, True) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_each_text(v, change, True) for v in value]
    return value


def _in_text(text: str) -> str:
    given, text = text, _plain(text)
    read, alone = text, text.strip()

    def is_figure(m: re.Match) -> bool:
        near = m.string[max(0, m.start() - _NEAR) : m.start()]
        return bool(_MONEY.search(near) or _COUNTED.match(m.string, m.end()))

    def shape(m: re.Match) -> str:
        if m["likely"]:
            return m[0] if is_figure(m) else short(m[0])
        digits = [int(c) for c in m[0] if c.isdigit()]
        sure = m["sure"] or m[0] == alone or (_luhn(digits) if m["card"] else _verhoeff(digits))
        return short(m[0]) if sure else m[0]

    text = _SHAPES.sub(shape, text)
    text = _NAMED.sub(lambda m: m[1] + _figures(m[2]), text)
    text = _BANK.sub(lambda m: m[0] if is_figure(m) else m[1] + short(m[2]), text)
    of_bank = _PAYMENT.match(text)
    text = _ADDRESS.sub(lambda m: _in_payment(m[0]) if of_bank else HIDDEN, text)
    # Where nothing was cut, the digits stay in the script that they are written in.
    return given if text == read else text


def _in_payment(joined: str) -> str:
    """ "UPI-SHOP-shop@bank-RENT" keeps the name of the shop and what it was for."""
    whom, _, rest = joined.partition("@")
    what = rest.rpartition("@")[2].partition("-")[2]
    return "-".join(p for p in (whom.rpartition("-")[0], HIDDEN, what) if p)


def _figures(number: str) -> str:
    # A short one is a count, a year or a day, such as "Account 2" or "Folio 1 of 3".
    digits = sum(c.isdigit() for c in number)
    least = _SHOWN if any(c.isalpha() for c in number) else 6
    # "Account 5000 150000" is two round sums; "folio 123456 789012" is one number.
    round_sums = re.fullmatch(r"\d{1,3}000 \d{1,3}000", number)  # two, and digits only
    if digits < least or round_sums or _NOT_ONE.fullmatch(_plain(number).strip()):
        return number
    return short("".join(c for c in number if c.isalnum()) if " " in number else number)


def _luhn(digits: Sequence[int]) -> bool:
    """The check digit of a card."""
    doubled = (sum(divmod(2 * d, 10)) for d in digits[-2::-2])
    return (sum(digits[-1::-2]) + sum(doubled)) % 10 == 0


def _verhoeff(digits: Sequence[int]) -> bool:
    """The check digit of Aadhaar: turns and mirrored turns of a pentagon, multiplied."""
    held = 0
    for place, digit in enumerate(reversed(digits)):
        for _ in range(place % 8):
            digit = (1, 5, 7, 6, 2, 8, 3, 0, 9, 4)[digit]
        turn = held + (digit if held < 5 else -digit)
        held = turn % 5 + 5 * ((held < 5) != (digit < 5))
    return held == 0


# Tables


def hide_table(rows: Sequence[Sequence[str]]) -> list[list[str]]:
    """The rows with the columns of a person's numbers cut short, by the head above them or the
    word at their left."""
    made, held, run = [], set(), []
    for row, below in pairwise([*rows, []]):
        if any(_NUMBER.fullmatch(c) for c in row):
            run = []
        elif sum(bool(c.strip()) for c in row) > 1:
            run.append(row)
            if any(_NUMBER.fullmatch(c) for c in below):
                held = _heads(run, below, held)
        made.append([
            _figures(c) if n in held or _LABEL.fullmatch(_left(row, n)) else c
            for n, c in enumerate(row)
        ])  # fmt: skip
    return [hide(row) for row in made]


def _heads(run: Sequence[Sequence[str]], below: Sequence[str], before: set[int]) -> set[int]:
    """A head may be written over several rows. Words between the rows of a table are no head."""
    found = {
        n for row in run for n, cell in enumerate(row)
        if _is_head(cell) and not any(_NO_HEAD.search(r[n]) for r in run if n < len(r))
    }  # fmt: skip
    filled, needed = (sum(bool(c.strip()) for c in row) for row in (run[-1], below))
    return found if found or (filled > 2 and filled >= 0.6 * needed) else before


def _is_head(cell: str) -> bool:
    return len(cell) < 40 and bool(_HEAD.search(cell)) and not _NO_HEAD.search(cell)


def _left(row: Sequence[str], n: int) -> str:
    return next((c for c in reversed(row[:n]) if c.strip()), "")
