"""How much two funds hold the same shares, from share lists you saved. No list is guessed."""

from __future__ import annotations

import re
from decimal import Decimal
from uuid import UUID

from pydantic import Field

from finbuzz.files import cells
from finbuzz.files.reader import Document
from finbuzz.files.reader import Table as Sheet
from finbuzz.finance import funds
from finbuzz.services.files import FileInput, open_file
from finbuzz.services.funds import shares
from finbuzz.services.funds.common import SERVICE
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import Percent
from finbuzz.services.rows import Money, lines, rows_of
from finbuzz.services.words import show

FILE = {"widget": "file"}
MOST_FUNDS = 8
TOO_MUCH = Decimal("101")
"""A list may add up to a little more than 100 by rounding."""
LITTLE = 60
ISIN = re.compile(r"^INE[0-9A-Z]{9}$")
_PART = re.compile(r"(%|per\s*cent|percent).*(nav|net asset|aum|portfolio|assets)|weight", re.I)
_NAME = re.compile(r"name|instrument|company|issuer", re.I)


class Part(Given):
    fund: str = Field(min_length=1, max_length=60, description="Your short name for the fund")
    share: str = Field(min_length=1, max_length=80, description="The share, as INFY or its ISIN")
    percent: Percent = Field(description="Its part of the fund in percent")


class Sum(Given):
    fund: str = Field(min_length=1, max_length=60, description="The same name as in the list")
    amount: Money = Field(gt=0, description="Your money in it, in rupees")


PARTS = rows_of(Part, "fund", "share", "percent")
SUMS = rows_of(Sum, "fund", "amount")


class OverlapInput(Given):
    lists: PARTS = lines(
        "The share lists, one share on each line, as: Fund A, INFY, 7.2. The fund house publishes "
        "the whole list each month", 2000
    )  # fmt: skip
    first_file: UUID | None = Field(None, json_schema_extra=FILE, description="Or: the monthly "
                                    "share list of the first fund, saved under Files")  # fmt: skip
    first_sheet: str = Field("", max_length=80, description="Its sheet, if the file has several "
                             "funds: the number or the name")  # fmt: skip
    second_file: UUID | None = Field(None, json_schema_extra=FILE, description="The share list of "
                                     "the second fund. It may be the same file")  # fmt: skip
    second_sheet: str = Field("", max_length=80, description="Its sheet")
    amounts: SUMS = lines("Your money in each fund, one on each line, as: Fund A, 200000. For "
                          "files the names are First and Second", MOST_FUNDS)  # fmt: skip


@capability(
    id="funds.overlap", service=SERVICE, title="Do your funds hold the same shares?",
    does="What part of two funds is in the same shares, and how much of your money is in each "
    "share through all of them", items=("X-AF-9",), private=True,
    example={"lists": "Fund A, HDFCBANK, 9.1\nFund A, INFY, 6.4\nFund A, ITC, 5\nFund B, "
             "HDFCBANK, 8\nFund B, INFY, 7.5\nFund B, TCS, 4", "amounts": "Fund A, 200000\nFund "
             "B, 100000"},
)  # fmt: skip
def overlap(ctx: Context, given: OverlapInput) -> Answer:
    lists, called, strange = shares.same_names(ctx, _lists(ctx, given))
    names = list(lists)
    pairs = [
        (a, b, *funds.overlap(lists[a], lists[b]))
        for n, a in enumerate(names) for b in names[n + 1 :]
    ]  # fmt: skip
    most = max(pairs, key=lambda p: p[2])
    listed = {n: sum(held.values()) for n, held in lists.items()}
    thin = [n for n, whole in listed.items() if whole < LITTLE]
    through = _through(ctx, given, lists, called)
    return Answer(
        headline=f"{most[0]} and {most[1]} have {'at least ' if thin or strange else ''}"
        f"{show(_two(most[2]), '%')} of their money in the same shares."
        + (f" Finbuzz does not know {_some(strange)}, and the other list may hold it under another "
           "name." if strange else "")
        + (f" The list of {', '.join(thin)} is not complete." if thin else ""),
        facts=[
            Fact(label="Largest overlap", value=_two(most[2]), unit="%",
                 how="for each share both hold, the smaller of the two parts, added up"),
            Fact(label="Shares both hold", value=len(most[3])),
        ],
        tables=[
            Table(title="Every pair", columns=["Fund", "Fund ", "Overlap", "Same shares"],
                  units=["", "", "%", ""],
                  rows=[[a, b, _two(whole), len(rows)] for a, b, whole, rows in pairs]),
            Table(title="Shares in both, the pair with most",
                  columns=["Share", "In the first", "In the second", "Counts"],
                  units=["", "%", "%", "%"],
                  rows=[[shares.said(ctx, called, s), _two(x), _two(y), _two(z)]
                        for s, x, y, z in most[3]]),
            *through,
            Table(title="The lists", columns=["Fund", "Shares", "Add up to"], units=["", "", "%"],
                  rows=[[n, len(held), _two(listed[n])] for n, held in lists.items()]),
        ],
        notes=[
            "Only the lists you gave are counted. They show one month end; the fund may hold "
            "something else today.",
            "A low overlap does not mean that two funds fall at different times: other shares of "
            "the same kind move together too.",
            *([f"The list of {', '.join(thin)} adds up to less than {LITTLE}%, so the real overlap "
               "can be higher."] if thin else []),
            *(["Write the ISIN of a share that is not known, as the fund house does, and it is "
               "found in every list."] if strange else []),
        ],
        data={"pairs": [[a, b, float(w)] for a, b, w, _ in pairs]},
        status="partial" if thin or strange else "ok",
        reason_code="short_list" if thin else "share_not_known" if strange else "", market="IN",
    )  # fmt: skip


def _some(names: list[str]) -> str:
    more = f" and {len(names) - 3} more" if len(names) > 3 else ""
    return ", ".join(names[:3]) + more


def _two(value: float) -> float:
    return round(float(value), 2)


def _lists(ctx: Context, given: OverlapInput) -> dict[str, dict[str, float]]:
    files = [("First", given.first_file, given.first_sheet),
             ("Second", given.second_file, given.second_sheet)]  # fmt: skip
    used = [f for f in files if f[1]]
    if bool(given.lists) == bool(used) or len(used) == 1:
        raise CannotDo("type the share lists, or choose two files, and leave the other empty")
    found: dict[str, dict[str, float]] = {}
    if used:
        for name, file, sheet in used:
            found[name] = from_file(open_file(ctx, FileInput(file=file)), sheet)
    else:
        ctx.own("the share lists you entered")
        for p in given.lists:
            held = found.setdefault(p.fund, {})
            share = p.share.upper()
            if share in held:
                raise CannotDo(f"{share} is twice in the list of {p.fund}")
            held[share] = float(p.percent)
    if not 2 <= len(found) <= MOST_FUNDS:
        raise CannotDo(f"give the lists of two to {MOST_FUNDS} funds. There is {len(found)}")
    if over := [n for n, held in found.items() if sum(held.values()) > TOO_MUCH]:
        raise CannotDo(f"the parts of {over[0]} add up to more than 100%", "above_hundred")
    return found


def from_file(document: Document, sheet: str) -> dict[str, float]:
    """ISIN to percent, from the one table that has a column with each fund part."""
    wanted = sheet.strip().lower()
    held = [
        (t, found) for t in document.tables
        if (not wanted or wanted in (str(t.page), t.place.lower())) and (found := _shares(t))
    ]  # fmt: skip
    if not held:
        raise CannotDo("the file has no table of Indian shares with their ISIN and their part of "
                       "the fund in percent", "no_list")  # fmt: skip
    if len({t.page for t, _ in held}) > 1:
        some = ", ".join(sorted({t.place or str(t.page) for t, _ in held})[:12])
        raise CannotDo(f"the file holds the lists of several funds. Name the sheet: {some}",
                       "which_sheet")  # fmt: skip
    made: dict[str, float] = {}
    for _, found in held:
        for isin, part in found.items():
            made[isin] = made.get(isin, 0.0) + part
    # Some fund houses write 0.0812 and show it as 8.12%.
    return {k: v * 100 for k, v in made.items()} if sum(made.values()) <= 1.01 else made


def _shares(table: Sheet) -> dict[str, float]:
    place = next(
        (at for _, row in table.rows for at, text in enumerate(row) if _PART.search(text)), None
    )
    if place is None:
        return {}
    found: dict[str, float] = {}
    for _, row in table.rows:
        isin = next((c.strip().upper() for c in row if ISIN.match(c.strip().upper())), "")
        part = cells.number(row[place].replace("%", "")) if place < len(row) else None
        if isin and part is not None and part > 0:
            found[isin] = found.get(isin, 0.0) + float(part)
    return found


def _through(
    ctx: Context, given: OverlapInput, lists: dict[str, dict[str, float]], called: dict[str, str]
) -> list[Table]:
    if not given.amounts:
        return []
    ours = {a.fund: float(a.amount) for a in given.amounts}
    if strange := sorted(ours.keys() ^ lists.keys()):
        raise CannotDo(f"{strange[0]} is not in both the lists and the amounts")
    whole, sums = sum(ours.values()), {}
    for name, held in lists.items():
        for share, part in held.items():
            sums[share] = sums.get(share, 0.0) + ours[name] * part / 100
    top = sorted(sums.items(), key=lambda s: -s[1])[:15]
    return [Table(title="Your money in each share, through all funds",
                  columns=["Share", "Money", "Part of all"], units=["", "INR", "%"],
                  rows=[[shares.said(ctx, called, s), _two(m), _two(m / whole * 100)]
                        for s, m in top])]  # fmt: skip
