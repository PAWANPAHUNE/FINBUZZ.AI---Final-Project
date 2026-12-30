"""One share over time: joined where the exchange's files prove it, and never by a guess."""

from __future__ import annotations

from datetime import date, timedelta

from finbuzz.data.papers import Changed, Paper, Papers

FIRST = date(2020, 1, 6)
DAYS = [d for n in range(60) if (d := FIRST + timedelta(n)).weekday() < 5]


def paper(id: int, symbol: str, isin: str, first: int, last: int) -> Paper:
    return Paper(id, symbol, isin, "share", DAYS[first], DAYS[last])


def names(found, symbol: str) -> list[int]:
    return [p.id for p in found.line(symbol).papers]


def test_an_isin_joins_two_names_and_a_name_joins_two_isins() -> None:
    held = [
        paper(1, "OLD", "INE001A01011", 0, 9), paper(2, "NEW", "INE001A01011", 10, 19),
        paper(3, "NEW", "INE001A01029", 25, 39),  # after a split, and some days without trading
    ]  # fmt: skip
    found = Papers(held, [], DAYS)
    assert names(found, "NEW") == [1, 2, 3] == names(found, "OLD")
    assert found.line("NEW").apart == ()


def test_another_company_with_the_same_name_stays_apart_and_is_named() -> None:
    held = [paper(1, "ABC", "INE001A01011", 0, 9), paper(2, "ABC", "INE777Z01011", 20, 39)]
    line = Papers(held, [], DAYS).line("ABC")
    assert [p.id for p in line.papers] == [2]
    assert "INE001A01011" in line.apart[0] and "left out" in line.apart[0]
    # Traded without a break: the exchange does not give a name away overnight.
    held[1] = paper(2, "ABC", "INE777Z01011", 10, 39)
    assert names(Papers(held, [], DAYS), "ABC") == [1, 2]
    # The same two days are no neighbours when we do not hold the files between them.
    assert names(Papers(held, [], [*DAYS[:10], DAYS[9] + timedelta(1), *DAYS[10:]]), "ABC") == [2]


def test_the_list_of_changed_names_joins_when_name_and_isin_change_on_one_day() -> None:
    held = [paper(1, "TWO", "INE002B01011", 0, 9), paper(2, "THREE", "INE002B01029", 10, 39)]
    assert names(Papers(held, [], DAYS), "THREE") == [2]
    changed = [Changed("TWO", "THREE", DAYS[10])]
    assert names(Papers(held, changed, DAYS), "THREE") == [1, 2]
    # A change of the name in another year proves nothing.
    far = [Changed("TWO", "THREE", DAYS[10] + timedelta(400))]
    assert names(Papers(held, far, DAYS), "THREE") == [2]


def test_files_that_end_before_the_new_name_are_found_under_the_old_one() -> None:
    held = [paper(1, "TATAMOTORS", "INE155A01022", 0, 39)]
    changed = [Changed("TATAMOTORS", "TMPV", DAYS[-1] + timedelta(900))]
    assert names(Papers(held, changed, DAYS), "TMPV") == [1]
    assert names(Papers(held, [], DAYS), "TMPV") == []


def test_a_paper_that_traded_beside_the_share_is_not_part_of_it() -> None:
    held = [
        paper(1, "TATASTEEL", "INE081A01012", 0, 39),
        paper(2, "TATASTLPP", "IN9081A01010", 5, 9),
    ]
    assert names(Papers(held, [], DAYS), "TATASTEEL") == [1]
