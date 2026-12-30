"""A bank statement sorted by code on this computer. No model ever sees what is in it."""

from __future__ import annotations

import calendar
import re
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from statistics import median

from pydantic import Field

from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.files import bank, bank_words, private
from finbuzz.files.bank import Line, Statement
from finbuzz.files.bank_words import NOT_SORTED, NOT_SPENT, OWN, SAVED
from finbuzz.services.files import MOST_ROWS, SOME_ID, FileInput, open_file
from finbuzz.services.goals.common import SERVICE, two
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.rows import lines, rows_of
from finbuzz.services.words import show

SHOWN, WIDE = 40, 90
EARLY, LATE = 5, 3
"""A month counts as whole when its lines begin by the 5th, or end three days before its last."""
_LONG = re.compile(r"\d(?:[ -]?\d){6,}")
"""Also in groups: a bank breaks a long number over two lines."""


class Word(Given):
    part: str = Field(min_length=2, max_length=80, description="Words of the payment, as: RAMESH")
    sort: str = Field(min_length=2, max_length=40, description="What it is, as: Rent")


WORDS = rows_of(Word, "part", "sort")


class StatementInput(FileInput):
    own_words: WORDS = lines(
        "Your own sorting, one on each line: words of the payment, what it is, as: RAMESH KUMAR, "
        f"Rent. Write '{OWN}' for a transfer to yourself and '{SAVED}' for money you invest", 200
    )  # fmt: skip


@capability(
    id="goals.statement", service=SERVICE, title="Bank statement",
    does="Sorts the payments of a bank statement on this computer, checks that no line is missing, "
    "and shows what is left each month to invest", items=("N-47", "X-AF-15"), private=True,
    example={"file": SOME_ID, "own_words": f"RAMESH KUMAR, Rent\nSELF HDFC, {OWN}"},
)  # fmt: skip
def statement(ctx: Context, given: StatementInput) -> Answer:
    document = open_file(ctx, given)
    ctx.source(_closed(str(given.file)))
    if sum(len(t.rows) for t in document.tables) > MOST_ROWS:
        raise CannotDo(f"the file has more than {MOST_ROWS:,} rows. Split it first", "too_long")
    try:
        found = bank.read(document)
    except bank.NoStatement as error:
        raise CannotDo(
            f"{error}. Download the statement as an Excel or CSV file from your bank and try that",
            "not_recognised",
        ) from None
    yours = [(w.part, _known(w.sort)) for w in given.own_words]
    sorted_ = [(x, bank_words.sort(x, yours)) for x in found.lines]
    months = _months(sorted_)
    whole = _whole(found.lines)
    usual = {k: median(months[m][k] for m in whole) for k in ("in", "spent", "saved")} if whole \
        else {}  # fmt: skip
    left = usual["in"] - usual["spent"] if usual else None
    loose = [x for x, name in sorted_ if name == NOT_SORTED]
    first, last = found.lines[0].day, found.lines[-1].day
    status, why = _state(found, loose)
    return Answer(
        headline=(
            f"In a usual month {show(two(usual['in']), 'INR')} came in and "
            f"{show(two(usual['spent']), 'INR')} was spent. {show(two(left), 'INR')} was left."
            if left is not None else
            f"{len(found.lines)} payments were read. The file holds no whole month."
        ) + _doubts(found, loose),
        facts=[
            Fact(label="Came in, usual month", value=two(usual["in"]) if usual else None,
                 unit="INR", how="the middle one of all whole months, without own transfers and "
                 "without what is not sorted"),
            Fact(label="Came in, not sorted", unit="INR",
                 value=two(sum(x.amount for x in loose if x.amount > 0)),
                 how="not counted as income until you name it"),
            Fact(label="Spent, usual month", value=two(usual["spent"]) if usual else None,
                 unit="INR", how="without what was invested and own transfers"),
            Fact(label="Left to invest, usual month", unit="INR",
                 value=None if left is None else two(left), how="came in - spent"),
            Fact(label="Really invested, usual month",
                 value=two(usual["saved"]) if usual else None, unit="INR"),
            Fact(label="Payments read", value=len(found.lines)),
            Fact(label="Payments not sorted", value=len(loose)),
            Fact(label="Balances that follow from the line before", value=found.checked
                 - len(found.gaps), how="each balance = the one before + in - out"),
            Fact(label="Balances that do not", value=len(found.gaps)),
        ],
        tables=[
            Table(title="By month", columns=["Month", "In", "Spent", "Invested", "Left", "Whole",
                                                 "Came in, not sorted"],
                  units=["", "INR", "INR", "INR", "INR", "", "INR"],
                  rows=[[f"{date(*m, 1):%b %Y}", two(x["in"]), two(x["spent"]), two(x["saved"]),
                         two(x["in"] - x["spent"]), m in whole, two(x["loose"])]
                        for m, x in months.items()]),
            _kinds(sorted_),
            Table(title="Where the balance does not fit", columns=["Where", "Day", "Missing"],
                  units=["", "", "INR"], rows=[[g.where, g.day, two(g.missing)]
                                               for g in found.gaps[:SHOWN]]),
            Table(title="Rows that could not be read", columns=["Where"],
                  rows=[[w] for w in found.unread[:SHOWN]]),
            _largest("Not sorted, largest first", loose),
            _largest("Largest payments", [x for x, name in sorted_ if x.amount < 0
                                          and name not in NOT_SPENT], 10),
        ],
        charts=[Chart(title="In and spent by month", kind="bar", unit="INR",
                      x=[f"{date(*m, 1):%b %Y}" for m in months],
                      series={"In": [two(x["in"]) for x in months.values()],
                              "Spent": [two(x["spent"]) for x in months.values()]})],
        notes=_notes(found, loose),
        data={"in": None if not usual else two(usual["in"]),
              "spent": None if not usual else two(usual["spent"]),
              "left": None if left is None else two(left), "first": first, "last": last,
              "payments": len(found.lines), "gaps": len(found.gaps)},
        output_class="data", status=status, reason_code=why, as_of=last, market="IN",
    )  # fmt: skip


def _closed(file: str) -> SourceRef:
    """Whatever the mark of the file says: a bank statement never goes to a hosted model."""
    return SourceRef(
        provider="you", dataset=f"your bank statement {file[:8]}", licence_id="own",
        retrieved_at=datetime.now(UTC),
        rights=Rights(store=True, display_owner=True, derive=True, ai_process=False),
    )  # fmt: skip


def _known(name: str) -> str:
    """Your word for one of the fixed kinds, whatever its capitals."""
    fixed = {k.lower(): k for k in (OWN, SAVED)}
    return fixed.get(name.lower(), name[:1].upper() + name[1:])


def _months(sorted_: list[tuple[Line, str]]) -> dict[tuple[int, int], dict[str, Decimal]]:
    made: dict = defaultdict(lambda: dict.fromkeys(("in", "spent", "saved", "loose"), Decimal(0)))
    for line, name in sorted_:
        month = made[line.day.year, line.day.month]
        if name == OWN:
            continue
        if name == SAVED:
            month["saved"] -= line.amount
        elif name in ("Money back", "Sold investments") and line.amount > 0:
            # Neither is earned: one makes the spending smaller, the other what was invested.
            month["spent" if name == "Money back" else "saved"] -= line.amount
        elif line.amount > 0:
            # It may be a loan or your own money from elsewhere, so it is no income unasked.
            month["loose" if name == NOT_SORTED else "in"] += line.amount
        else:
            month["spent"] -= line.amount
    return dict(sorted(made.items()))


def _whole(all_lines: tuple[Line, ...]) -> set[tuple[int, int]]:
    first, last = all_lines[0].day, all_lines[-1].day
    found = {(x.day.year, x.day.month) for x in all_lines}
    if first.day > EARLY:
        found.discard((first.year, first.month))
    if last.day < calendar.monthrange(last.year, last.month)[1] - LATE:
        found.discard((last.year, last.month))
    return found


def _kinds(sorted_: list[tuple[Line, str]]) -> Table:
    sums: dict[tuple[str, bool], list[Decimal]] = defaultdict(list)
    for line, name in sorted_:
        sums[name, line.amount > 0].append(abs(line.amount))
    out = sum(sum(v) for (_, into), v in sums.items() if not into) or Decimal(1)
    return Table(
        title="By kind", columns=["Kind", "In or out", "Payments", "Sum", "Part of all that went "
                                  "out"], units=["", "", "", "INR", "%"],
        rows=[[name, "in" if into else "out", len(v), two(sum(v)),
               "" if into else two(sum(v) / out * 100)]
              for (name, into), v in sorted(sums.items(), key=lambda s: (s[0][1], -sum(s[1])))],
    )  # fmt: skip


def _largest(title: str, found: list[Line], most: int = SHOWN) -> Table:
    top = sorted(found, key=lambda x: -abs(x.amount))[:most]
    return Table(title=title, columns=["Day", "What it says", "Amount"], units=["", "", "INR"],
                 rows=[[x.day, _covered(x.words), two(x.amount)] for x in top])  # fmt: skip


def _covered(words: str) -> str:
    """Without phone, card and account numbers."""
    cut = _LONG.sub(lambda m: private.short(re.sub(r"\D", "", m[0])), words)
    return private.hide(cut)[:WIDE]


def _doubts(found: Statement, loose: list[Line]) -> str:
    """What the sums do not hold, in the first line, because nobody reads the notes first."""
    said = []
    if found.gaps:
        many = len(found.gaps)
        off = show(two(sum(abs(g.missing) for g in found.gaps)), "INR")
        said.append(f"But the balance does not fit in {many} place{'s' * (many > 1)}: lines are "
                    f"missing or were misread there, {off} in all")  # fmt: skip
    if found.unread:
        many = len(found.unread)
        rows, verb = ("rows", "are") if many > 1 else ("row", "is")
        said.append(f"{many} {rows} could not be read and {verb} not counted")
    if found.twice:
        said.append(f"{found.twice[0].capitalize()} is twice in the file and was counted once")
    if not found.checked:
        said.append("The file has no balance, so a missing or repeated line cannot be seen")
    into, out = (sum(abs(x.amount) for x in loose if (x.amount > 0) is side) for side in
                 (True, False))  # fmt: skip
    if into:
        said.append(f"{show(two(into), 'INR')} more came in that is not sorted and not counted")
    if out:
        said.append(f"{show(two(out), 'INR')} of all that went out is not sorted and counts as "
                    "spent")  # fmt: skip
    return "".join(f" {x}." for x in said)


def _state(found: Statement, loose: list[Line]) -> tuple[str, str]:
    if found.gaps:
        return "partial", "balance_has_gaps"
    if found.twice:
        return "partial", "page_twice"
    if found.unread:
        return "partial", "rows_not_read"
    if not found.checked:
        return "partial", "balance_not_checked"
    return ("partial", "not_all_sorted") if loose else ("ok", "")


def _notes(found: Statement, loose: list[Line]) -> list[str]:
    said = [
        "This was sorted on your computer by fixed words. No AI model has seen it or will see it. "
        "Nothing that a payment says is done; it only picks a kind from a fixed list.",
        "Whoever sends you money by UPI or IMPS writes its words. Of these only a refund is read; "
        "the others stay unsorted until you name them.",
        f"A month is whole when the file has a line by its {EARLY}th and one in its last days.",
    ]
    if found.gaps:
        said.append("The balance does not run through: a line is missing or was misread there. The "
                    "sums are wrong by that much.")  # fmt: skip
    if not found.checked:
        said.append("The file has no balance next to the payments, so nobody can tell whether a "
                    "line is missing.")  # fmt: skip
    if loose:
        said.append("What went out and is not sorted counts as spending; what came in and is not "
                    "sorted counts as nothing, because it can be a loan or your own money. Name "
                    "them in your own words above, most of all transfers to yourself.")  # fmt: skip
    if found.day_first_guessed:
        said.append("The days were read as day first, as in India. The file itself does not say.")
    said.append("No statement of a real bank has been tried yet. Compare the sums with your own.")
    return said
