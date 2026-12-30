"""The real engine and the made-up data of the tests obey the same rules, so a service that was
tested on one works on the other. Each test plants a future value and asks as of an earlier day."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from psycopg.rows import dict_row

from finbuzz.core.contracts import SourceRef
from finbuzz.data.contracts import Bar, Contract, Data, DataGap
from finbuzz.data.engine import Engine
from finbuzz.data.found import (
    ActionRow,
    ContractRow,
    EventRow,
    FigureRow,
    Found,
    InstrumentRow,
    MemberRow,
    NewsRow,
    PriceRow,
)
from finbuzz.data.keep import keep

from .data_help import market  # noqa: F401
from .fake_data import FakeData, weekdays

START = date.today() - timedelta(120)
DAYS = [d for d in weekdays(START, 120) if d < date.today()]
SEEN = DAYS[-20]
EXPIRY = date.today() + timedelta(20)


def _made_up() -> FakeData:
    data = FakeData()
    data.share("UPCO", start=START, closes=[100.0] * len(DAYS))
    data.split("UPCO", DAYS[-10], 2)
    data.share("GONE", start=START, closes=[50.0] * len(DAYS))
    data.figure("UPCO", "revenue", date(2025, 3, 31), 5e9, known_on=date(2025, 5, 20))
    data.figure("UPCO", "revenue", date(2025, 3, 31), 4e9, known_on=DAYS[-5])
    data.point("in.made_up", DAYS[-30], 1.0)
    data.point("in.made_up", DAYS[-3], 2.0)
    data.index("NIFTY50", ["UPCO"], since=START)
    data.index("NIFTY50", ["GONE"], since=START, until=DAYS[-15])
    data.event("results", DAYS[-1], "Results", "UPCO", known_on=DAYS[-4])
    data.event("results", DAYS[-25], "Results", "UPCO", known_on=DAYS[-28])
    data.headline("Old", datetime.combine(DAYS[-21], datetime.min.time(), UTC), "UPCO")
    data.headline("New", datetime.combine(DAYS[-2], datetime.min.time(), UTC), "UPCO")
    for day in (DAYS[-25], DAYS[-2]):
        data.options("UPCO", day, 100, EXPIRY, [100])
    return data


def _bar(day: date, price: float) -> Bar:
    return Bar(day=day, open=price, high=price, low=price, close=price, volume=1)


def _figure(subject: str, name: str, end: date, value: float, known: date, where: str) -> FigureRow:
    return FigureRow(market=where, subject=subject, name=name, period="year", period_end=end,
                     value=value, unit="INR", known_on=known)  # fmt: skip


def _event(day: date, known: date) -> EventRow:
    return EventRow(market="IN", kind="results", day=day, title="Results", symbol="UPCO",
                    known_on=known)  # fmt: skip


def _real(owner, db) -> Engine:
    """The same facts, as if the user had saved the exchange's files."""
    line = Contract(kind="call", expiry=EXPIRY, strike=100, open=5, high=5, low=5, close=5,
                    settle=5, volume=1, open_interest=1, oi_change=0)  # fmt: skip
    prices = [("UPCO", d, 50.0 if d >= DAYS[-10] else 100.0) for d in DAYS]
    prices += [("GONE", d, 50.0) for d in DAYS]
    found = Found(
        prices=[PriceRow(market="IN", symbol=s, bar=_bar(d, p)) for s, d, p in prices],
        actions=[ActionRow(market="IN", symbol="UPCO", kind="split", ex_day=DAYS[-10], value=2)],
        instruments=[InstrumentRow(symbol=s, market="IN", kind="share", name=s)
                     for s in ("UPCO", "GONE")],
        figures=[
            _figure("UPCO", "revenue", date(2025, 3, 31), 5e9, date(2025, 5, 20), "IN"),
            _figure("UPCO", "revenue", date(2025, 3, 31), 4e9, DAYS[-5], "IN"),
            _figure("in.made_up", "in.made_up", DAYS[-30], 1, DAYS[-30], ""),
            _figure("in.made_up", "in.made_up", DAYS[-3], 2, DAYS[-3], ""),
        ],
        members=[
            MemberRow(index="NIFTY50", symbol="UPCO", since=START, known_to=date.today()),
            MemberRow(index="NIFTY50", symbol="GONE", since=START, until=DAYS[-15],
                      known_to=date.today()),
        ],
        events=[_event(DAYS[-1], DAYS[-4]), _event(DAYS[-25], DAYS[-28])],
        news=[NewsRow(id=t, title=t, link="https://news.example/", symbols=("UPCO",),
                      published_at=datetime.combine(d, datetime.min.time(), UTC))
              for t, d in (("Old", DAYS[-21]), ("New", DAYS[-2]))],
        contracts=[ContractRow(symbol="UPCO", day=d, spot=100, contract=line)
                   for d in (DAYS[-25], DAYS[-2])],
    )  # fmt: skip
    owner.row_factory = dict_row
    keep(owner, "nse_files", found)
    # Yahoo was asked before, so an empty list of splits is an answer and not a guess.
    owner.execute(
        "INSERT INTO market.coverage (source, dataset, market, key, first_day, up_to) "
        "VALUES ('yahoo', 'prices', 'IN', 'UPCO', '1990-01-01', current_date)"
    )
    return Engine(db, wait=1)


@pytest.fixture(params=["made up", "real"])
def data(request, market, db) -> Data:
    return _made_up() if request.param == "made up" else _real(market, db)


def test_prices_end_on_the_day_of_the_reader_and_know_no_later_split(data) -> None:
    then = data.bars("UPCO", START, known_on=SEEN)
    now = data.bars("UPCO", START)
    assert then.last.day == SEEN and {r.close for r in then.rows} == {100}
    assert now.last.day == DAYS[-1] and {r.close for r in now.rows} == {50}
    assert data.actions("UPCO", known_on=SEEN) == []
    assert [a.value for a in data.actions("UPCO")] == [2]


def test_a_figure_that_was_corrected_later(data) -> None:
    then = data.figures("UPCO", ["revenue"], known_on=SEEN)
    now = data.figures("UPCO", ["revenue"])
    assert ([f.value for f in then], [f.value for f in now]) == ([5e9], [4e9])
    with pytest.raises(DataGap):
        data.figures("UPCO", ["revenue"], known_on=date(2025, 4, 30))


def test_series_members_events_news_and_options_of_a_past_day(data) -> None:
    assert [p.value for p in data.series("in.made_up", known_on=SEEN)] == [1]
    assert {i.symbol for i in data.members("NIFTY50", SEEN)} == {"UPCO", "GONE"}
    assert {i.symbol for i in data.members("NIFTY50")} == {"UPCO"}
    seen = data.events(START, date.today(), symbols=["UPCO"], known_on=SEEN)
    assert [e.day for e in seen if e.kind == "results"] == [DAYS[-25]]
    assert [n.title for n in data.news(["UPCO"], known_on=SEEN)] == ["Old"]
    assert data.chain("UPCO", known_on=SEEN).day == DAYS[-25]
    assert data.chain("UPCO").day == DAYS[-2]


def test_what_is_not_there_is_a_gap_and_everything_else_has_a_source(data) -> None:
    for ask in (
        lambda: data.bars("NOSUCH", START), lambda: data.series("in.nosuch"),
        lambda: data.members("NOSUCH"), lambda: data.chain("NOSUCH"),
        lambda: data.figures("NOSUCH"), lambda: data.rule("no.such"),
    ):  # fmt: skip
        with pytest.raises(DataGap) as gap:
            ask()
        assert gap.value.reason_code and gap.value.reason
    given = [
        data.bars("UPCO", START), data.instrument("UPCO"), *data.figures("UPCO"),
        *data.series("in.made_up"), *data.members("NIFTY50"), data.chain("UPCO"),
        *data.events(START, date.today(), symbols=["UPCO"]), *data.actions("UPCO"),
        *data.by_source("UPCO", START)[0].values(), data.rule("stt.delivery.buy"),
    ]  # fmt: skip
    assert all(isinstance(g.source, SourceRef) for g in given)


def test_an_older_database_gets_a_password_for_the_new_program(tmp_path) -> None:
    """Only the missing one is made, and nobody else on the computer can read the file."""
    import json

    from finbuzz.core.cluster import Cluster

    held = {"finbuzz_owner": "a", "finbuzz_app": "b", "finbuzz_worker": "c"}
    file = tmp_path / "passwords.json"
    file.write_text(json.dumps(held))
    Cluster(tmp_path).add_passwords()
    now = json.loads(file.read_text())
    assert held.items() <= now.items() and len(now["finbuzz_fetcher"]) > 30
    assert file.stat().st_mode & 0o777 == 0o600
