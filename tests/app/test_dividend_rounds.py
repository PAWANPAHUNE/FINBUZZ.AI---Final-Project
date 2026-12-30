"""Which dividend took the place of which: made-up payers whose right answer is known.

In India a company pays an interim and a final one, their days move, and a year ends in March.
"""

from __future__ import annotations

import random
from datetime import date as D
from datetime import timedelta
from fractions import Fraction as F

import pytest

from finbuzz.finance import dividends as dv
from finbuzz.finance.dividends import Paid

TODAY = D(2026, 12, 25)
FINALS = [(f"{y}-08-14", a) for y, a in zip(range(2020, 2026), (8, 9, 10, 10.5, 11, 12),
                                            strict=True)]  # fmt: skip


def paid(*rows):
    return sorted((Paid(D.fromisoformat(d), F(str(a))) for d, a in rows), key=lambda p: p.day)


def found(rows, day=TODAY):
    """The state, what counts for a year now, and what counted the year before."""
    seen = dv.lately(paid(*rows), day)
    rate = dv.yearly_rate(paid(*rows), day)
    return seen.state, float(rate), float(seen.before)


INTERIMS = [(f"{y}-11-10", a) for y, a in zip(range(2020, 2027), (3, 3, 4, 4, 5, 5, 5),
                                              strict=True)]  # fmt: skip


def test_the_large_final_that_did_not_come_is_missed_although_the_interim_came():
    # The year before: 12 and 5. In the last 12 months only 5.
    assert found([*FINALS, *INTERIMS]) == ("late", 5, 17)
    # It comes in the end.
    assert found([*FINALS, *INTERIMS, ("2026-08-20", 13)]) == ("fine", 18, 17)


def test_one_of_two_or_of_four_that_stopped_is_missed():
    march = [(f"{y}-03-10", 1.2) for y in range(2020, 2026)]
    assert found([*march, *[(f"{y}-09-10", 1.2) for y in range(2020, 2027)]]) == ("late", 1.2, 2.4)
    four = [(f"{y}-{m}-10", 1.4) for y in range(2021, 2026) for m in ("02", "05", "08", "11")]
    assert found([*four, ("2026-11-10", 1.4)]) == ("late", 1.4, 5.6)


SEPTEMBER = D(2026, 9, 1)


@pytest.mark.parametrize(("interim", "final", "state", "year"), [
    # The first interim ever, beside the final. 18 against 12.
    (5, 13, "fine", 18), (14, 13, "fine", 27),
    # 5 + 6 = 11 against 12: less, and with a new interim nobody knows what comes next.
    (5, 6, "less", 11),
])  # fmt: skip
def test_the_first_interim_counts_beside_the_final(interim, final, state, year):
    rows = [*FINALS, ("2025-11-08", interim), ("2026-08-12", final)]
    assert found(rows, SEPTEMBER) == (state, year, 12)


def test_a_small_payment_before_the_usual_day_is_no_cut_yet():
    rows = [*FINALS, ("2026-07-20", 3)]
    # The final of 14 August may still come: until two weeks after its day it is a question.
    assert found(rows, D(2026, 7, 28)) == ("less", 3, 12)
    assert found(rows, D(2026, 8, 28)) == ("cut", 3, 12)
    assert found([*rows, ("2026-08-14", 12.5)], D(2026, 8, 28)) == ("fine", 15.5, 12)


def test_a_change_from_one_a_year_to_four_is_no_cut_while_they_come():
    rows = [(f"{y}-03-10", 3) for y in range(2020, 2026)]
    quarters = [("2026-03-10", 0.8), ("2026-06-10", 0.8), ("2026-09-10", 0.8), ("2026-12-10", 0.8)]
    assert found(rows + quarters[:2], D(2026, 7, 1))[0] == "less"
    assert found(rows + quarters) == ("fine", 3.2, 3)


def test_a_new_share_has_nothing_to_compare():
    assert found([("2025-11-10", 6), ("2026-08-10", 4)]) == ("fine", 10, 0)


def test_a_meeting_that_moved_by_months_counts_once():
    rows = [*FINALS[:4], ("2024-08-14", 4.8), ("2025-11-20", 5), ("2026-08-12", 5.2)]
    assert found(rows, SEPTEMBER)[:2] == ("fine", 5.2)
    assert found(rows[4:], SEPTEMBER)[:2] == ("fine", 5.2)


def test_twelve_months_are_twelve():
    rows = [(f"2026-{m:02d}-15", 0.5) for m in range(1, 13)]
    assert found(rows) == ("fine", 6, 0)
    before = [(f"2025-{m:02d}-15", 0.5) for m in range(1, 13)]
    assert found(before + rows) == ("fine", 6, 6)


# Years


def test_an_ex_day_at_the_turn_of_the_year_counts_once_in_each():
    # India: an interim in late March, once on 2 April, and a final in August.
    rows = [(f"{y}-03-25", 4 + (y - 2021) * 0.4) for y in range(2021, 2026)]
    rows += [("2026-04-02", 6.5)] + [(f"{y}-08-14", y - 2016) for y in range(2020, 2027)]
    # 2025-26: final of August 2025 (9) and the interim of 2 April 2026 (6.5).
    sums = dv.whole_years(paid(*rows), 4, 2026)
    assert [float(v) for v in sums.values()] == [8, 9.4, 10.8, 12.2, 13.6, 15.5]
    # The United States: 2 January, once on 31 December.
    rows = [(d, 1) for y in range(2022, 2027) for d in (f"{y}-01-02", f"{y}-04-02", f"{y}-07-02",
                                                        f"{y}-10-02")]  # fmt: skip
    rows[rows.index(("2025-01-02", 1))] = ("2024-12-31", 1)
    assert set(dv.whole_years(paid(*rows), 1, 2027).values()) == {4}


def test_the_first_year_counts_only_when_it_is_whole():
    rows = [("2023-02-05", 3), ("2023-08-10", 6), ("2024-02-05", 3), ("2024-08-10", 6.2),
            ("2025-02-05", 3.1), ("2025-08-10", 6.4), ("2026-02-05", 3.2)]  # fmt: skip
    assert [float(v) for v in dv.whole_years(paid(*rows), 4, 2026).values()] == [9, 9.3, 9.6]
    # One a year from the start: the first is as whole as the others.
    assert len(dv.whole_years(paid(*FINALS), 4, 2026)) == 6


# Many payers at random


def payer(chance: random.Random, moves: int):
    """One to four payments a year for six years, each year 2 to 9% more. The days move."""
    count = chance.choice([1, 2, 3, 4])
    first = chance.randrange(0, 365 // count)
    days = [first + k * 365 // count for k in range(count)]
    parts = [chance.choice([1, 2, 3]) for _ in range(count)]
    rate, rows = 1.0, []
    for year in range(2020, 2027):
        for day, part in zip(days, parts, strict=True):
            at = D(year, 1, 1) + timedelta(day + chance.randint(-moves, moves))
            rows.append((at, year, F(str(round(part * rate, 4)))))
        rate *= 1 + chance.uniform(0.02, 0.09)
    return rows, count


def test_a_steady_payer_is_never_called_late_or_cut():
    chance = random.Random(7)
    for _ in range(1500):
        rows, count = payer(chance, 12)
        known = sorted((Paid(d, a) for d, _, a in rows if d <= TODAY), key=lambda p: p.day)
        assert dv.lately(known, TODAY).state == "fine", known
        assert len(dv.last_round(known, TODAY)) == count, known


def test_one_payment_that_stopped_is_always_found():
    """One payment of a year is not paid any more in 2026, and its day is long past."""
    chance, seen_states = random.Random(11), set()
    for _ in range(1500):
        rows, count = payer(chance, 12)
        gone = chance.randrange(count)
        if (TODAY - rows[-count:][gone][0]).days < 110:
            continue
        now = before = F(0)
        for slot in range(count):
            newest, last, older = (rows[-count * k + slot] for k in (1, 2, 3))
            come = slot != gone and newest[0] <= TODAY
            now += newest[2] if come else last[2] * (slot != gone)
            before += last[2] if come or slot == gone else older[2]
        kept = [Paid(d, a) for d, _, a in rows if d <= TODAY and d != rows[-count:][gone][0]]
        seen = dv.lately(sorted(kept, key=lambda p: p.day), TODAY)
        assert (seen.now, seen.before) == (now, before), (count, gone, kept[-9:])
        # Only a rest that rose by as much may hide it, up to the 5% that is no cut.
        assert (seen.state == "fine") == (now >= before * F(95, 100)), (count, gone, seen)
        seen_states.add(seen.state)
    assert seen_states == {"fine", "late"}
