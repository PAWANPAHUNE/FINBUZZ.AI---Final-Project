"""The real price of a day from the exchange's archive, Yahoo as the check beside it, and a
backtest that has a share in it which Yahoo forgot. The archive here is made up."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date, timedelta

import psycopg
import pytest
from psycopg.rows import dict_row

from finbuzz.data import keep as keeping
from finbuzz.data.contracts import DataGap
from finbuzz.data.engine import Engine
from finbuzz.data.found import ActionRow, EventRow, Found, PaperRow, bar
from finbuzz.data.keep import keep
from finbuzz.data.real_prices import GONE as GONE_AFTER

from .data_help import (  # noqa: F401
    YAHOO,
    Web,
    _days_until,
    fetching,
    market,
    web,
    yahoo_chart,
)
from .quant_help import rules_of
from .service_help import run_capability
from .test_backtest_service import fact, table

COUNT = 330
DAYS = _days_until(date.today() - timedelta(1), COUNT)
EX, GONE = 180, 190
"""The bonus of BAJ, and the first day without HDF. It counts as gone 60 files later, and that must
be before the newest fifth of the period, which the tester keeps back."""


def real(n: int, first: float = 1000) -> float:
    """Up and down in weeks, never the same as the day before."""
    wave = (n % 30) if n % 60 < 30 else 30 - n % 30
    return round(first * (1 + wave / 100 + n / 5000), 2)


@pytest.fixture(autouse=True)
def small(monkeypatch) -> None:
    """The files here hold one or two shares."""
    monkeypatch.setattr(keeping, "FEWEST", 1)


@pytest.fixture
def conn(settings, market):
    with psycopg.connect(settings.fetcher_url, autocommit=True, row_factory=dict_row) as held:
        yield held


def archive(conn, prices: dict[tuple[str, str], dict[int, float]], days: range | list) -> None:
    """What the pass leaves: one file a day with all shares, and a list of actions each day."""
    for n in days:
        rows = [
            PaperRow(symbol=s, isin=isin, value=1e7,
                     bar=bar(DAYS[n], p[n], p[n] * 1.01, p[n] * 0.99, p[n], 1e6))
            for (s, isin), p in prices.items() if n in p
        ]  # fmt: skip
        keep(conn, "nse_files", Found(papers=rows))
        conn.execute("INSERT INTO market.old_files (what, day, status) VALUES ('actions', %s, "
                     "'read')", (DAYS[n],))  # fmt: skip


def baj() -> dict[int, float]:
    """10 for one in the middle: a split of 2 and a bonus of 4 for 1."""
    return {n: round(real(n) / (10 if n >= EX else 1), 2) for n in range(COUNT)}


def named(conn, *rows: tuple) -> None:
    keep(conn, "nse_files", Found(actions=[
        ActionRow(market="IN", symbol=s, kind=k, ex_day=DAYS[n], value=v) for s, k, n, v in rows
    ]))  # fmt: skip


@pytest.fixture
def world(conn, web) -> Web:
    """BAJ at Yahoo with the whole correction and half of the reason. HDF only in the archive."""
    old = baj()
    web.on(
        f"{YAHOO}BAJ.NS",
        yahoo_chart([p / (10 if n < EX else 1) for n, p in old.items()], splits={DAYS[EX]: (2, 1)}),
    )
    web.on(f"{YAHOO}^NSEI", yahoo_chart([real(n, 20_000) for n in range(COUNT)]))  # fmt: skip
    hdf = {n: real(n, 2700) for n in range(GONE)}
    archive(conn, {("BAJ", "INE296A01024"): old, ("HDF", "INE001A01036"): hdf}, range(COUNT))
    named(conn, ("BAJ", "split", EX, 2), ("BAJ", "bonus", EX, 5))
    return web


def test_the_real_price_of_a_day_is_the_exchanges(settings, world, db) -> None:
    held = Engine(db, wait=20)
    with fetching(settings, world):
        plain = held.bars("BAJ", DAYS[0], adjusted=False)
        right = held.bars("BAJ", DAYS[0])
        acts = held.actions("BAJ")
    # Yahoo alone would say a fifth of it: 200 instead of 1000.
    assert [b.close for b in plain.rows] == [*baj().values()]
    assert right.adjusted and right.rows[0].close == pytest.approx(plain.rows[0].close / 10)
    assert right.rows[0].volume == 1e7 and right.source.provider == "nse_files"
    assert [(a.kind, a.ex_day, a.value) for a in acts] == [("split", DAYS[EX], 10)]
    # Seen from a day before the bonus nothing is corrected for it.
    before = held.bars("BAJ", DAYS[0], DAYS[EX - 1], known_on=DAYS[EX - 1])
    assert [b.close for b in before.rows] == [b.close for b in plain.rows[:EX]]
    assert not held.actions("BAJ", known_on=DAYS[EX - 1])


def test_a_few_days_of_the_archive_give_yahoos_days_their_level(settings, conn, web, db) -> None:
    old = baj()
    web.on(
        f"{YAHOO}BAJ.NS",
        yahoo_chart([p / (10 if n < EX else 1) for n, p in old.items()], splits={DAYS[EX]: (2, 1)}),
    )
    archive(conn, {("BAJ", "INE296A01024"): old}, [10, 90])
    held = Engine(db, wait=20)
    with fetching(settings, web):
        plain = held.bars("BAJ", DAYS[0], adjusted=False)
    assert [b.close for b in plain.rows] == pytest.approx([*old.values()], rel=1e-3)
    assert "NSE's own files are here from" in plain.notes[-1]


def test_a_share_that_yahoo_forgot(settings, world, db) -> None:
    held = Engine(db, wait=20)
    with fetching(settings, world):
        bars = held.bars("HDF", DAYS[0])
        acts = held.actions("HDF")
        with pytest.raises(DataGap, match="does not know this"):
            held.bars("NEVER", DAYS[0])
    assert bars.adjusted and bars.ended == DAYS[GONE - 1] and len(bars.rows) == GONE
    assert any("merged, delisted or suspended" in n for n in bars.notes)
    assert not any("may be missing" in n for n in acts.notes_after(DAYS[0]))
    assert not any("The last price" in n for n in bars.notes)
    assert [(a.kind, a.ex_day, a.value) for a in acts] == [
        ("end", DAYS[GONE], real(GONE - 1, 2700))
    ]


def test_the_services_know_the_archive(settings, world, db, founder) -> None:
    def ask(what: str, given: dict) -> dict:
        run = run_capability(db, founder, what, given, data=Engine(db, wait=20))
        assert run["result"], run["reason"]
        return run

    with fetching(settings, world):
        held = table(ask("data.inspect", {"name": "HDF"}), "Datasets")
        health = ask("data.health", {"symbols": ["HDF"], "years": 1})
        apart = ask("data.compare_sources", {"symbol": "BAJ", "days": 600})
    assert held[0][:3] == ["Prices of old days", "NSE (stock exchange)", GONE]
    # A share that ended is no fault of the data, and lacks no day after its end.
    [[_, verdict, _, last, *_]] = table(health, "Each one")
    assert verdict != "do not use" and f"{DAYS[GONE - 1]}" == f"{last}"
    assert "its last day on the exchange" in str(table(health, "What was seen"))
    # Before the bonus Yahoo's prices are a fifth of the real ones.
    assert fact(apart, "Days on which they disagree") == EX


def test_days_before_a_hole_in_the_archive_are_no_answer(settings, conn, web, db) -> None:
    hdf = {n: real(n, 2700) for n in range(GONE)}
    other = dict.fromkeys(range(COUNT), 50.0)
    archive(conn, {("HDF", "INE001A01036"): hdf, ("ALL", "INE666A01011"): other},
            [*range(0, 40), *range(120, COUNT)])  # fmt: skip
    with fetching(settings, web):
        bars = Engine(db, wait=20).bars("HDF", DAYS[0])
        with pytest.raises(DataGap):
            Engine(db, wait=20).bars("HDF", DAYS[0], DAYS[100])
    assert bars.rows[0].day == DAYS[120] and bars.adjusted
    assert any("older days are missing" in n for n in bars.notes)


def test_a_halt_and_a_late_start_are_no_holes(settings, conn, web, db) -> None:
    """The files of those days are here and do not name it: it did not trade."""
    held = {n: round(real(n) / (1.5 if n >= 200 else 1), 2) for n in range(60, COUNT)
            if not 100 <= n < 130}  # fmt: skip
    archive(conn, {("LATE", "INE555A01011"): held, ("ALL", "INE666A01011"): dict.fromkeys(
        range(COUNT), 50.0)}, range(COUNT))  # fmt: skip
    named(conn, ("LATE", "bonus", 200, 1.5))
    with fetching(settings, web):
        engine = Engine(db, wait=20)
        bars, acts = engine.bars("LATE", DAYS[0]), engine.actions("LATE")
    assert len(bars.rows) == len(held) and bars.adjusted and bars.ended is None
    # The prices and the list of its events say the same.
    assert [(a.kind, a.value) for a in acts] == [("bonus", 1.5)]
    assert bars.rows[0].close == pytest.approx(held[60] / 1.5)
    assert any("There is no price of LATE between" in n for n in bars.notes)


def test_nobody_knows_on_the_last_day_that_a_share_is_gone(settings, world, db) -> None:
    held = Engine(db, wait=20)
    with fetching(settings, world):
        soon = held.bars("HDF", DAYS[0], DAYS[GONE + 20], known_on=DAYS[GONE + 20])
        acts = held.actions("HDF", known_on=DAYS[GONE + GONE_AFTER - 2])
        later = held.actions("HDF", known_on=DAYS[GONE + GONE_AFTER - 1])
    assert soon.ended is None and not any("counts as gone" in n for n in soon.notes)
    assert acts == [] and [a.ex_day for a in later] == [DAYS[GONE]]


def test_what_two_sources_say_together_carries_the_rights_of_both(settings, world, db) -> None:
    conn_notes = Engine(db, wait=20)
    with fetching(settings, world):
        acts = conn_notes.actions("BAJ")
        gone = conn_notes.actions("HDF")
    assert acts.source is None and not acts.notes  # each event names its own
    assert gone.notes and gone.source.provider == "nse_files"


def test_a_new_name_and_a_new_isin_are_one_share(settings, conn, web, db) -> None:
    one = {n: real(n) for n in range(100)}
    two = {n: real(n) for n in range(100, 180)}
    three = {n: round(real(n) / 5, 2) for n in range(180, COUNT)}
    archive(conn, {("OLDCO", "INE111A01011"): one, ("NEWCO", "INE111A01011"): two,
                   ("NEWCO", "INE111A01029"): three}, range(COUNT))  # fmt: skip
    named(conn, ("NEWCO", "split", 180, 5))
    with fetching(settings, web):
        bars = Engine(db, wait=20).bars("NEWCO", DAYS[0])
    assert len(bars.rows) == COUNT and bars.adjusted
    assert bars.rows[0].close == pytest.approx(real(0) / 5)


def test_what_cannot_be_decided_is_named_and_not_corrected(settings, conn, web, db) -> None:
    """The exchange says 1 for 5, Yahoo 1 for 10, and the price fell by something between."""
    flat = {n: 1000 + n % 3 for n in range(COUNT)}
    cut = {n: p if n < EX else round(p / 1.15, 2) for n, p in flat.items()}
    web.on(
        f"{YAHOO}ODD.NS",
        yahoo_chart(
            [p / (1.1 if n < EX else 1) for n, p in cut.items()], splits={DAYS[EX]: (11, 10)}
        ),
    )
    archive(conn, {("ODD", "INE222A01011"): cut}, range(COUNT))
    named(conn, ("ODD", "bonus", EX, 1.2))  # fmt: skip
    with fetching(settings, web):
        bars = Engine(db, wait=20).bars("ODD", DAYS[0])
    assert not bars.adjusted and "does not decide it" in bars.notes[-1]


def test_a_dividend_without_an_amount_is_named(settings, conn, web, db) -> None:
    archive(conn, {("PAY", "INE333A01011"): {n: real(n) for n in range(COUNT)}}, range(COUNT))
    paid = EventRow(
        market="IN", kind="dividend", day=DAYS[50], symbol="PAY", title="INTERIM DIVIDEND"
    )
    keep(conn, "nse_files", Found(events=[paid]))
    with fetching(settings, web):
        found = Engine(db, wait=20).actions("PAY")
    assert found == [] and "does not say how much" in " ".join(found.notes)


def test_the_volume_of_old_days_changes_with_a_split_and_not_with_a_demerger(
    settings, conn, web, db
) -> None:
    prices = {n: real(n) / (1.6 if n >= EX else 1) for n in range(COUNT)}
    held = {n: round(p, 2) for n, p in prices.items()}
    archive(conn, {("SPUN", "INE444A01011"): held}, range(COUNT))
    paid = EventRow(market="IN", kind="demerger", day=DAYS[EX], symbol="SPUN", title="DEMERGER")
    keep(conn, "nse_files", Found(events=[paid]))
    with fetching(settings, web):
        bars = Engine(db, wait=20).bars("SPUN", DAYS[0])
    assert bars.adjusted and {b.volume for b in bars.rows} == {1e6}
    assert bars.rows[0].close == pytest.approx(held[0] / (held[EX - 1] / held[EX]))


# The tester on top of it


def test_a_backtest_has_the_share_that_ended_and_the_real_price(
    settings, world, db, founder
) -> None:
    rules = rules_of(
        id="both", title="Both", universe={"symbols": ["BAJ", "HDF"]}, enter="close > 0",
        exit={"after_days": 500}, size={"weight_percent": 45},
        limits={"positions": 2, "most_in_one_percent": 50},
    )  # fmt: skip
    from finbuzz.quant import spec

    given = {"strategy": spec.write(rules), "start": DAYS[60], "end": DAYS[-1], "cash": 1_000_000}
    with fetching(settings, world):
        run = run_capability(db, founder, "backtest.run", given, data=Engine(db, wait=20))
    result = run["result"]
    assert result and result["payload"], (run["reason"], result)
    [sold] = [r for r in table(run, "Trades") if r[0] == "HDF"]
    # Bought at the real price, and sold at the last one there was.
    assert sold[2] == pytest.approx(real(61, 2700), rel=0.002)
    assert sold[4] == real(GONE - 1, 2700) and sold[-1] == "the share is not traded any more"
    [kept] = table(run, "Still held")
    assert kept[0] == "BAJ" and kept[3] % 10 == 0  # ten for each one that was bought
    # Every day of the test has the price of each share that could be bought then.
    assert result["status"] == "ok" or result["reason_code"] != "data_gaps"
    text = str(result["payload"])
    assert "is not traded any more, and it was held" in text and "'left_out': {}" in text
    assert fact(run, "Account at the end") > 0
