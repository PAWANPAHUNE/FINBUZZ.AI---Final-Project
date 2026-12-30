"""Finbuzz fetches NSE's daily files itself: which, when, how often, and what it never touches."""

# ruff: noqa: F811
from __future__ import annotations

import io
import os
import time
import zipfile
from datetime import UTC, date, datetime, timedelta

import psycopg
import pytest
from psycopg.rows import dict_row

from finbuzz.data import collect, power, reading
from finbuzz.data.engine import Engine
from finbuzz.data.saved_files import take_in, take_one

from .data_help import Web, fetching, market, web  # noqa: F401
from .test_data_files import folder  # noqa: F401
from .test_free_files import SAMPLES, sample

NSE = "nsearchives.nseindia.com/"
EVENING = datetime(2026, 12, 24, 14, 0, tzinfo=UTC)  # 19:30 in India
DAY = date(2026, 12, 24)


def packed(**parts: str) -> bytes:
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as made:
        for name, text in parts.items():
            made.writestr(name.replace("__", "."), text)
    return body.getvalue()


def packet(day: str = "24122026") -> bytes:
    end = "\n" * int(day[:2])  # The lists of two days are never the same.
    return packed(**{
        f"an{day}__txt": sample("an.txt") + end, f"bm{day}__txt": sample("bm.txt") + end,
        f"bc{day}__csv": sample("bc.csv") + end, f"mcap{day}__csv": sample("mcap.csv") + end,
        f"pd{day}__csv": "not,read\n1,2\n", "readme__txt": "hello",
    })  # fmt: skip


@pytest.fixture
def exchange(web) -> Web:
    web.on(f"{NSE}content/cm/BhavCopy_NSE_CM_0_0_0_20261224", packed(cm__csv=sample("cm.csv")))
    web.on(f"{NSE}content/fo/BhavCopy_NSE_FO_0_0_0_20261224", packed(fo__csv=sample("fo.csv")))
    web.on(f"{NSE}archives/equities/bhavcopy/pr/PR241226.zip", packet())
    for path, name in {
        "content/indices/ind_close_all_24122026.csv": "idx.csv",
        "products/content/sec_bhavdata_full_24122026.csv": "full.csv",
        "content/nsccl/fao_participant_oi_24122026.csv": "participants.csv",
        "content/fo/fo_secban.csv": "ban.csv", "content/equities/bulk.csv": "bulk.csv",
        "content/equities/block.csv": "block.csv", "content/cm/REG1_IND241226.csv": "reg1.csv",
    }.items():  # fmt: skip
        web.on(NSE + path, (SAMPLES / name).read_bytes())
    return web


@pytest.fixture(autouse=True)
def plugged_in(monkeypatch) -> None:
    monkeypatch.setattr(power, "enough", lambda: True)
    collect._quiet.clear()


@pytest.fixture
def conn(settings, market):
    with psycopg.connect(settings.fetcher_url, autocommit=True, row_factory=dict_row) as held:
        yield held


def finish(conn, status: str, code: str = "", ago: timedelta = timedelta()) -> tuple[str, date]:
    """Answers the open question of the daily pass as if it had been asked some time ago."""
    row = conn.execute(
        "UPDATE market.requests SET status = %s, reason_code = %s, done_at = %s "
        "WHERE status = 'queued' RETURNING key, start_day",
        (status, code, EVENING - ago),
    ).fetchone()
    return row["key"], row["start_day"]


def test_all_files_of_a_day_come_with_one_question(settings, exchange, market, folder, db) -> None:
    engine = Engine(db, wait=20)
    with fetching(settings, exchange):
        with db.shared() as worker:
            asked = "SELECT market.ask('nse_files', 'file', '', 'today', %s)"
            worker.execute(asked, (DAY,))
        for _ in range(200):
            rows = market.execute(
                "SELECT key, status, reason FROM market.requests WHERE done_at IS NOT NULL"
            ).fetchall()
            if any(r[0] == "today" for r in rows):
                break
            time.sleep(0.1)
    assert {r[0]: r[1:] for r in rows} == dict.fromkeys(["today", *collect.FILES], ("done", ""))
    assert {p.name for p in (folder / "auto").iterdir()} >= {"PR241226.zip", "fo_secban.csv"}
    read = {r[0]: r[1] for r in market.execute("SELECT name, status FROM market.files")}
    assert set(read.values()) == {"read"} and "readme.txt" not in read
    # What people see of it: a trust Yahoo does not have, the chain and the dates of companies.
    trust = engine.bars("EMBASSY", DAY, DAY, adjusted=False)
    assert (trust.last.close, trust.source.provider) == (426.69, "nse_files")
    assert engine.chain("NIFTY", DAY).day == DAY
    [meeting] = engine.events(DAY, DAY + timedelta(25), symbols=["TCS"], known_on=DAY)
    assert (meeting.kind, meeting.day) == ("results", date(2027, 1, 12))
    warned = engine.figures("AAATECH", ["warnings", "warning.asm_long"])
    assert {f.name: f.value for f in warned}["warning.asm_long"] == 1


def test_the_newest_day_comes_first_and_one_file_at_a_time(conn) -> None:
    order = []
    while len(order) < 40:
        assert collect.run_if_due(conn, EVENING)
        assert not collect.run_if_due(conn, EVENING)
        order.append(finish(conn, "done"))
    first = len(collect.ALL)
    assert {key for key, _ in order[:first]} == set(collect.ALL)
    assert {day for _, day in order[:first]} == {DAY}
    days = [day for _, day in order[first:]]
    assert days == sorted(days, reverse=True) and days[0] == date(2026, 12, 23)
    # Today's lists of deals, bans and warnings have no older issue under a dated name.
    assert "bulk" not in {key for key, _ in order[first:]}


def test_a_file_that_is_not_out_is_asked_for_three_times_at_most(conn) -> None:
    held = {}
    assert collect._due(held.get("x"), EVENING)
    assert collect.run_if_due(conn, EVENING)
    key = finish(conn, "failed", "not_found", ago=timedelta(hours=1))
    tried = collect._tried(conn)[key]
    assert not collect._due(tried, EVENING) and collect._due(tried, EVENING + timedelta(hours=1))
    assert not collect._due(tried._replace(absent=2), EVENING + timedelta(hours=10))
    assert collect._due(tried._replace(absent=2), EVENING + timedelta(hours=11))
    assert not collect._due(tried._replace(absent=3), EVENING + timedelta(days=30))
    # A lost connection says nothing about the file.
    assert collect._due(tried._replace(absent=0), EVENING + timedelta(minutes=1))


def test_clicks_before_a_file_is_out_do_not_use_up_the_tries_of_the_evening(
    settings, exchange, market, folder
) -> None:  # fmt: skip
    exchange.on(f"{NSE}archives/equities/bhavcopy/pr/PR241226.zip", 404)
    with fetching(settings, exchange) as fetcher, fetcher.connect() as held:
        for _ in range(3):
            collect._all(held, fetcher.web, settings.import_dir, DAY)
        tried = collect._tried(held)[("packet", DAY)]
    assert (tried.done, tried.absent) == (False, 0)
    assert collect._due(tried, tried.at + timedelta(hours=1))


@pytest.mark.parametrize(
    ("key", "body", "old"),
    [
        ("bulk", b"Date,Symbol\n23-DEC-2026,ABC", True), ("bulk", b"Date,Symbol\n24-DEC-2026,ABC",
                                                          False),
        ("block", b"Date,Symbol\nNO RECORDS", True),
        ("ban", b"Securities in Ban For Trade Date 24-DEC-2026:\n1,ABC", True),
        ("ban", b"Securities in Ban For Trade Date 28-DEC-2026:\n1,ABC", False),
    ],
)  # fmt: skip
def test_a_file_without_a_day_in_its_name_must_hold_the_day(key, body, old) -> None:
    assert collect._of_before(body, DAY + timedelta(collect.UNDATED[key])) is old


def test_nothing_is_fetched_while_a_person_waits_or_the_source_rests(conn) -> None:
    conn.execute("INSERT INTO market.requests (source, dataset) VALUES ('yahoo', 'prices')")
    assert not collect.run_if_due(conn, EVENING)
    conn.execute("UPDATE market.requests SET status = 'done', done_at = now()")
    conn.execute("INSERT INTO market.source_state (source, rests_until) VALUES "
                 "('nse_files', now() + interval '1 hour')")  # fmt: skip
    assert not collect.run_if_due(conn, EVENING)


def test_a_persons_question_is_answered_before_the_daily_ones(settings, market, web) -> None:
    from finbuzz.data.fetcher import Fetcher

    from .data_help import outside

    fetcher = Fetcher(settings.fetcher_url, settings, outside(settings, web))
    with fetcher.connect() as conn:
        for daily, key in ((True, "A"), (False, "B"), (True, "C"), (False, "D")):
            conn.execute("INSERT INTO market.requests (source, dataset, market, key, daily) "
                         "VALUES ('yahoo', 'prices', 'IN', %s, %s)", (key, daily))  # fmt: skip
        fetcher.one(conn)
        fetcher.one(conn)
    done = market.execute("SELECT key FROM market.requests WHERE done_at IS NOT NULL").fetchall()
    assert {k for (k,) in done} == {"B", "D"}


def test_only_old_copies_that_finbuzz_fetched_are_removed(conn, settings, folder) -> None:
    auto = folder / "auto"
    auto.mkdir(exist_ok=True)
    ours = ["BhavCopy_NSE_CM_0_0_0_20261201_F_0000.csv.zip", "bulk.csv", "PR011226.zip"]
    for path in (*(auto / n for n in (*ours, "my own.csv")), folder / "bulk.csv"):
        path.write_text("x")
        os.utime(path, (time.time() - 8 * 86400,) * 2)
    (auto / "block.csv").write_text("x")
    assert collect.clear(conn, settings.import_dir, datetime.now(UTC), 90) == 3
    assert {p.name for p in folder.rglob("*") if p.is_file()} == {
        "my own.csv", "bulk.csv", "block.csv"
    }  # fmt: skip


def test_old_contracts_go_only_when_finbuzz_fetched_them_and_the_table_is_large(
    conn, market
) -> None:
    old, saved = date.today() - timedelta(100), date.today() - timedelta(101)
    for day in (old, saved, date.today()):
        market.execute(
            "INSERT INTO market.contracts (source, symbol, day, kind, expiry, open, high, low, "
            "close, settle, volume, open_interest, oi_change) VALUES ('nse_files', 'NIFTY50', %s, "
            "'future', %s, 1, 1, 1, 1, 1, 1, 1, 1)", (day, day),
        )  # fmt: skip
    for day in (old, date.today()):
        market.execute(
            "INSERT INTO market.requests (source, dataset, key, start_day, status, done_at) "
            "VALUES ('nse_files', 'file', 'contracts', %s, 'done', now())", (day,),
        )  # fmt: skip
    clear = "SELECT market.clear_contracts(90, %s) AS n"
    assert conn.execute(clear, (2**30,)).fetchone()["n"] == 0
    assert conn.execute(clear, (0,)).fetchone()["n"] == 1
    left = {r[0] for r in market.execute("SELECT day FROM market.contracts")}
    assert left == {saved, date.today()}


def test_an_older_packet_shows_that_a_date_was_known_earlier(conn, settings, folder) -> None:
    for day in ("24122026", "22122026"):
        (folder / f"PR{day[:4]}26.zip").write_bytes(packet(day))
        take_in(conn, settings.import_dir)
    known = conn.execute("SELECT DISTINCT known_on FROM market.events WHERE symbol = 'TCS'")
    assert [r["known_on"] for r in known] == [date(2026, 12, 22)]
    held = reading.packets(conn, DAY)
    assert (held.first, held.up_to) == (date(2026, 12, 22), DAY)
    assert reading.packets(conn, date(2026, 12, 21)) is None


def test_splits_of_the_packet_correct_prices_yahoo_does_not_have(
    conn, settings, folder, market, db
) -> None:
    head, first, *_ = sample("cm.csv").splitlines()
    for n, day in enumerate(d for d in range(1, 25) if date(2026, 12, d).weekday() < 5):
        cells = first.split(",")
        titles = head.split(",")
        price = "300" if day < 24 else "100"
        for title, value in {"TradDt": f"2026-12-{day:02}", "TckrSymb": "SBCL", "SctySrs": "EQ",
                             "ISIN": "INE000S01010", "OpnPric": price, "HghPric": price,
                             "LwPric": price, "ClsPric": price}.items():  # fmt: skip
            cells[titles.index(title)] = value
        (folder / f"prices{day}.csv").write_text(f"{head}\n{','.join(cells)}")
        if n % 3 == 0 or day == 24:
            (folder / f"PR{day:02}1226.zip").write_bytes(packet(f"{day:02}122026"))
    take_in(conn, settings.import_dir)
    bars = Engine(db, wait=1).bars("SBCL", date(2026, 12, 1), DAY)
    assert bars.adjusted, bars.notes
    assert {round(b.close) for b in bars.rows} == {100}


def test_a_list_holds_for_the_trading_day_before_the_weekend_it_is_fetched_on(
    conn, settings, folder, monkeypatch
) -> None:
    class Saturday(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 26, 3, tzinfo=tz)

    monkeypatch.setattr(collect, "datetime", Saturday)
    assert collect._holds_for(conn, date(2026, 12, 25)) == date(2026, 12, 25)
    assert collect._holds_for(conn, date(2026, 12, 23)) == date(2026, 12, 26)
    path = folder / "ind_nifty50list.csv"
    path.write_text(sample("nifty50.csv"))
    take_one(conn, path, date(2026, 12, 24))
    # The same list a week later: nothing changed in between, and it is not old.
    take_one(conn, path, date(2026, 12, 31))
    rows = reading.members(conn, "nse_files", "NIFTY50", date(2026, 12, 28))
    assert rows and {(r["since"], r["known_to"]) for r in rows} == {
        (date(2026, 12, 24), date(2026, 12, 31))}  # fmt: skip
    path.write_text("\n".join(sample("nifty50.csv").splitlines()[:-1]))
    take_one(conn, path, date(2027, 1, 7))
    assert not reading.members(conn, "nse_files", "NIFTY50", date(2026, 12, 28))
