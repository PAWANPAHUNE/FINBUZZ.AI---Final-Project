"""By how much old prices are corrected, and who says so. The prices of NSE around each day are the
real ones, from its files; the days between them are made up."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.data.contracts import Bar
from finbuzz.data.corrections import Said, changes, decide, real_dividends
from finbuzz.data.purposes import kinds_of, read_purpose, rights_of


def bar(day: date, close: float, first: float = 0) -> Bar:
    first = first or close
    return Bar(day=day, open=first, high=max(first, close), low=min(first, close), close=close,
               volume=1000)  # fmt: skip


def around(ex: date, last: float, first: float, count: int = 8) -> list[Bar]:
    """Weekdays before the ex-day that end with `last`, and from it on, beginning with `first`."""
    days = [ex + timedelta(n) for n in range(-3 * count, 3 * count)]
    before = [d for d in days if d < ex and d.weekday() < 5][-count:]
    after = [d for d in days if d >= ex and d.weekday() < 5][:count]
    return [*(bar(d, last * (1 + 0.003 * (n % 2))) for n, d in enumerate(before[:-1])),
            bar(before[-1], last), *(bar(d, first * 1.01, first) for d in after)]  # fmt: skip


def divided(rows: list[Bar], ex: date, by: float) -> list[Bar]:
    """As Yahoo gives them after a correction that it does not name."""
    return [bar(b.day, b.close / by, b.open / by) if b.day < ex else b for b in rows]


def steps(found) -> list[tuple]:
    return [(s.day, round(s.factor, 4), s.kind) for s in found.steps]


BAJAJ = date(2025, 6, 16)


def test_a_bonus_that_yahoo_applied_and_does_not_name() -> None:
    """Bajaj Finance: 9331 on 13 June 2025, 956 on Monday. Yahoo lists 2 for 1 and corrected 10."""
    real = around(BAJAJ, 9331, 956)
    yahoo = divided(real, BAJAJ, 5)
    told = [Said(BAJAJ, "bonus", 5, "nse_files"), Said(BAJAJ, "split", 2, "nse_files"),
            Said(BAJAJ, "split", 2, "yahoo")]  # fmt: skip
    found = decide(real, yahoo, told, "BAJFINANCE")
    assert steps(found) == [(BAJAJ, 10, "split")] and not found.doubts and not found.notes
    # With one day of the exchange, years before, Yahoo's other days get the right level.
    few = decide(real[:1], yahoo, told, "BAJFINANCE")
    assert [round(b.close, 2) for b in few.rows] == [round(b.close, 2) for b in real]
    assert steps(few) == [(BAJAJ, 10, "split")]
    # Without any word of the exchange the relation of the two prices still shows all of it.
    alone = decide(real, yahoo, told[2:], "BAJFINANCE")
    assert steps(alone) == [(BAJAJ, 10, "split")]


def test_a_rights_issue_and_a_demerger() -> None:
    steel, ex = around(date(2018, 1, 31), 775.85, 735.5), date(2018, 1, 31)
    found = decide(steel, divided(steel, ex, 1.0496), [Said(ex, "rights", None, "nse_files")], "T")
    assert steps(found) == [(ex, 1.0496, "rights")]
    # Tata Motors: Yahoo shows the part that left as a loss of 39 percent.
    ex = date(2025, 10, 14)
    motors = around(ex, 660.75, 400)
    found = decide(motors, motors, [Said(ex, "demerger", None, "nse_files")], "TMPV")
    assert (
        steps(found) == [(ex, 1.6519, "demerger")] and "the part that left" in found.steps[0].note
    )
    # Reliance: Yahoo corrected by another number. The exchange's own session counts.
    ex = date(2023, 7, 20)
    oil = around(ex, 2841.85, 2580)
    found = decide(oil, divided(oil, ex, 1.0834), [Said(ex, "demerger", None, "nse_files")], "R")
    assert steps(found) == [(ex, 1.1015, "demerger")]


def test_the_price_of_the_day_decides_between_two_sources() -> None:
    ex = date(2020, 6, 10)
    real = around(ex, 1000, 205)
    told = [Said(ex, "split", 5, "nse_files"), Said(ex + timedelta(1), "split", 2, "yahoo")]
    found = decide(real, real, told, "X")
    assert steps(found) == [(ex, 5, "split")] and "yahoo says 2" in found.steps[0].note
    told = [Said(ex, "split", 2, "nse_files"), Said(ex, "split", 5, "yahoo")]
    assert steps(decide(real, real, told, "X")) == [(ex, 5, "split")]
    # 1.2 against 1.1 cannot be seen in a price that moves by itself.
    small = around(ex, 1000, 870)
    told = [Said(ex, "bonus", 1.2, "nse_files"), Said(ex, "split", 1.1, "yahoo")]
    found = decide(small, small, told, "X")
    assert found.steps == [] and "does not decide it" in found.doubts[0].text


def test_an_event_that_was_called_off_does_not_count() -> None:
    ex = date(2020, 6, 10)
    calm = around(ex, 1000, 1003)
    found = decide(calm, calm, [Said(ex, "bonus", 2, "nse_files")], "X")
    assert found.steps == [] and "no price shows it" in found.notes[0].text


def test_a_share_that_only_the_exchange_knows() -> None:
    """HDFC has no prices at Yahoo any more."""
    ex = date(2020, 6, 10)
    real = around(ex, 1000, 502)
    assert steps(decide(real, [], [Said(ex, "bonus", 2, "nse_files")], "X")) == [(ex, 2, "bonus")]
    small = around(ex, 1000, 960)
    assert steps(decide(small, [], [Said(ex, "bonus", 1.1, "nse_files")], "X")) == [
        (ex, 1.1, "bonus")]  # fmt: skip
    # RIGHTS 1:4 at a premium of 300 on a price of 1000: worth 1000 against 860.4 to 862 after.
    terms = Said(ex, "rights", None, "nse_files", rights_of("RIGHTS 1:4 @PRM RS 300/-"))
    [(_, by, kind)] = steps(decide(small, [], [terms], "X"))
    assert kind == "rights" and by == pytest.approx(1.1614, abs=0.001)
    unread = decide(small, [], [Said(ex, "rights", None, "nse_files")], "X")
    assert unread.steps == [] and "not known" in unread.notes[0].text


def test_a_capital_reduction_without_a_number_stays_in_doubt() -> None:
    ex = date(2020, 6, 10)
    real = around(ex, 2, 40)
    found = decide(real, [], [Said(ex, "capital_reduction", None, "nse_files")], "X")
    assert found.steps == [] and "how old and new shares compare" in found.doubts[0].text


def test_an_unnamed_correction_is_used_and_told() -> None:
    ex = date(2019, 4, 24)
    real = around(ex, 340, 307)
    found = decide(real, divided(real, ex, 1.1096), [], "BHARTIARTL")
    assert steps(found) == [(ex, 1.1096, "unnamed")]
    # The factor is the exchange's price divided by Yahoo's, so both made it.
    assert found.steps[0].sources == ("yahoo", "nse_files")
    assert "No source names a reason" in found.notes[0].text


def test_mistakes_of_yahoo_do_not_become_events() -> None:
    real = around(date(2020, 6, 10), 100, 100)
    one_day = [bar(b.day, b.close * (1.05 if n == 5 else 1)) for n, b in enumerate(real)]
    assert changes(real, one_day)[0] == []
    stretch = [bar(b.day, b.close * (10 if 4 <= n < 8 else 1)) for n, b in enumerate(real)]
    assert changes(real, stretch)[0] == []
    # A jump that the real price did not make.
    for_good = [bar(b.day, b.close / (2 if n < 8 else 1)) for n, b in enumerate(real)]
    found = decide(real, for_good, [], "X")
    assert found.steps == [] and "exchange's prices count" in found.notes[0].text
    assert [b.close for b in found.rows] == [b.close for b in real]


def test_a_split_from_before_the_first_price_is_kept_and_is_no_doubt() -> None:
    real = around(BAJAJ, 1000, 1010)
    old = date(2004, 5, 19)
    found = decide(real, real, [Said(old, "bonus", 2, "yahoo")], "LT")
    assert steps(found) == [(old, 2, "bonus")] and not found.doubts and not found.notes


def test_a_bonus_of_other_papers_is_named_and_adds_no_share() -> None:
    for text in ("SCH AGMT-BONUS NCRPS46:1", "BONUS NCD 1:1"):
        assert kinds_of(text) == {"scheme"}
    ex = date(2026, 9, 8)
    real = around(ex, 1000, 990)
    found = decide(real, real, [Said(ex, "scheme", None, "nse_files")], "TVSHLTD")
    assert not found.steps and "What it was worth is not known" in found.notes[0].text


def test_dividends_are_lifted_to_the_shares_of_their_day() -> None:
    real = around(BAJAJ, 9331, 956)
    paid = date(2025, 6, 5)
    said = [Said(BAJAJ, "bonus", 5, "nse_files"), Said(BAJAJ, "split", 2, "nse_files"),
            Said(BAJAJ, "split", 2, "yahoo")]  # fmt: skip
    found = decide(real, divided(real, BAJAJ, 5), said, "B")
    # 44 rupees for a share of that day. Yahoo says 4.40, lifted by the 2 it names: 8.80.
    assert real_dividends({}, {paid: 8.8}, found)[paid][0] == pytest.approx(44)
    [(amount, sources, note)] = real_dividends({paid: 44}, {paid: 8.8}, found).values()
    assert (amount, sources, note) == (44, ("nse_files",), "")
    [(amount, _, note)] = real_dividends({paid: 44}, {paid: 8}, found).values()
    assert amount == 44 and "disagree" in note


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("BON 1:1/SPLIT RS.10TORS.2", [("split", 5), ("bonus", 2)]),
        ("CNSLDATN RE 1 TO RS 10", [("split", 0.1)]),
        ("BONUS 25:202", [("bonus", 227 / 202)]),
        ("AGMDIV RS 17/- PER SHARE", [("dividend", 17)]),
        ("AGM/DIV RE-0.5 PER SHARE", [("dividend", 0.5)]),
        ("DIV/SPLDV RS 180 &RS 145", [("dividend", 325)]),
        ("AGM/DIV-RS107SPDIV-RS143", [("dividend", 250)]),
        ("AGM/DV/SPDV RS10 & 37.50", [("dividend", 47.5)]),
        ("BONUS 3:2 /DIV-RS 0.50", [("bonus", 2.5), ("dividend", 0.5)]),
        ("AGM/DIV-RS10+SP DIV RS7.5", []),  # 25 signs: 7.50 or 7.55, the end is cut off
        ("RIGHTS 5:41@PRM RS 109/-", []),
        ("INTERIM DIVIDEND", []),
        ("SCH AGMT-BONUS NCRPS 4:1", []),
        ("SCH AGMT-BONUS NCRPS46:1", []),
        ("BONUS DEBENTURES 1:1", []),
    ],
)
def test_the_words_of_the_old_packets(text: str, found: list) -> None:
    assert read_purpose(text) == found


def test_what_happens_is_told_also_without_a_number() -> None:
    told = {t: kinds_of(t) for t in ("DEMERGER", "MERGER", "SCHEME OF ARRANGEMENT", "BUY BACK",
            "CAPITAL REDUCTION", "INTERIM DIVDEND", "RGHTS 1:2 @PRM RE 1.50/-", "EGM")}  # fmt: skip
    assert [*told.values()] == [{"demerger"}, {"merger"}, {"scheme"}, {"buyback"},
                                {"capital_reduction"}, {"dividend"}, {"rights"},
                                {"corporate_action"}]  # fmt: skip
    assert rights_of("RGHTS 1:2 @PRM RE 1.50/-") == (1, 2, 1.5)
    assert rights_of("RIGHTS 4Fully/2Partly") is None


def test_a_split_that_yahoo_names_before_it_corrects_its_prices_counts_once() -> None:
    real = around(BAJAJ, 9331, 933.1)
    # The adapter lifted Yahoo's prices by the 10 it names, and they were real already.
    lifted = divided(real, BAJAJ, 0.1)
    found = decide(real, lifted, [Said(BAJAJ, "split", 10, "yahoo")], "B")
    assert [(s.kind, s.factor) for s in found.steps] == [("split", 10)]
    assert [b.close for b in found.rows] == [b.close for b in real]


def test_a_demerger_changes_old_prices_and_not_the_number_of_shares_traded() -> None:
    ex = date(2025, 10, 14)
    real = around(ex, 660, 400)
    [step] = decide(real, [], [Said(ex, "demerger", None, "nse_files")], "TMPV").steps
    assert step.factor == pytest.approx(1.65)
    # Yahoo corrected for a rights issue on days that are not here. Its volume stays as it was.
    ex, steel = date(2018, 1, 31), around(date(2018, 1, 31), 775.85, 735.5)
    yahoo = divided(steel, ex, 1.0496)
    found = decide(steel[:1] + steel[-1:], yahoo, [Said(ex, "rights", None, "nse_files")], "T")
    assert found.rows[1].close == pytest.approx(steel[1].close)
    assert {b.volume for b in found.rows} == {1000}


def test_an_unnamed_correction_that_the_real_price_never_made_counts_for_nothing() -> None:
    """It would make eleven percent from nothing."""
    ex = date(2019, 4, 24)
    real = around(ex, 340, 339)
    found = decide(real, divided(real, ex, 1.1096), [], "X")
    assert found.steps == [] and "exchange's prices count" in found.notes[0].text
    # With days of Yahoo on both sides the fall itself is Yahoo's word, and it stays.
    few = decide([real[0], *real[-2:]], divided(real, ex, 1.1096), [], "X")
    assert [s.kind for s in few.steps] == ["unnamed"]


@pytest.mark.parametrize(
    ("last", "first", "factor"),
    [(100, 94, 4 / 3), (100, 82, 1.4), (10, 40, 0.1), (1000, 1010, 1.05)],
)
def test_without_yahoo_the_exchange_is_believed_unless_the_price_denies_it(
    last: float, first: float, factor: float
) -> None:
    """AXITA's bonus of 1 for 3 fell by 14 percent instead of 25, and was lost."""
    ex = date(2024, 6, 10)
    first = first if factor < 1 else last / factor * (1.17 if factor > 1.3 else 1.06)
    real = around(ex, last, first)
    told = [Said(ex, "bonus" if factor > 1 else "split", factor, "nse_files")]
    for yahoo in ([], real[-3:]):
        found = decide(real, yahoo, told, "AXITA")
        assert [(s.day, s.factor) for s in found.steps] == [(ex, factor)] and not found.doubts


def test_one_odd_newest_price_of_yahoo_is_no_event() -> None:
    real = around(date(2020, 6, 10), 100, 106)
    stale = [*real[:-1], bar(real[-1].day, real[-1].close * 0.97)]
    assert changes(real, stale)[0] == []
    twice = [*real[:-2], *(bar(b.day, b.close * by) for b, by in
             zip(real[-2:], (0.97, 0.94), strict=True))]  # fmt: skip
    assert changes(real, twice)[0] == []
    # The first day after a correction is a lone one too, and there the two are equal.
    ex = real[-1].day
    assert [round(c.factor, 3) for c in changes(real, divided(real, ex, 2))[0]] == [2]


def test_a_dividend_is_not_lifted_by_what_a_demerger_took() -> None:
    """ITC paid 7.50. Yahoo says 7.50 and corrected the prices for the hotels."""
    ex, paid = date(2025, 1, 6), date(2024, 12, 27)
    real = around(ex, 481.6, 455.6)
    demerger = [Said(ex, "demerger", None, "nse_files")]
    found = decide(real, divided(real, ex, 1.0571), demerger, "ITC")
    assert real_dividends({}, {paid: 7.5}, found) == {paid: (7.5, ("yahoo",), "")}
    # Grasim, 2017: nobody names the reason, and no rights issue is worth 23 percent.
    found = decide(real[:2] + real[-3:], divided(real, ex, 1.291), [], "GRASIM")
    assert [s.kind for s in found.steps] == ["unnamed"]
    assert real_dividends({}, {paid: 22.5}, found)[paid][0] == 22.5
    # Yahoo does take a rights issue out of its dividends, and then two sources made the amount.
    rights = [Said(ex, "rights", None, "nse_files")]
    found = decide(real, divided(real, ex, 1.05), rights, "T")
    [(amount, sources, _)] = real_dividends({}, {paid: 10}, found).values()
    assert amount == pytest.approx(10.5) and sources == ("yahoo", "nse_files")


def test_a_capital_reduction_after_a_long_halt_stays_in_doubt() -> None:
    ex = date(2020, 6, 10)
    real = [b for b in around(ex, 2, 40, 30) if not ex <= b.day < ex + timedelta(30)]
    told = [Said(ex, "capital_reduction", None, "nse_files")]
    assert "how old and new shares compare" in decide(real, [], told, "X").doubts[0].text
    # It has not traded since: nothing here is on the other side of it.
    assert not decide([b for b in real if b.day < ex], [], told, "X").doubts
