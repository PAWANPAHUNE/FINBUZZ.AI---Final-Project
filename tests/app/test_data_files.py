"""Files saved by hand: known by their columns, taken in whole or refused with a reason. All rows
here are made up; only the columns are those of the exchange's files."""

# ruff: noqa: F811
from __future__ import annotations

import os
import zipfile
from datetime import date, datetime, timedelta

import psycopg
import pytest
from psycopg.rows import dict_row

from finbuzz.data.contracts import DataGap
from finbuzz.data.engine import Engine
from finbuzz.data.found import Problem
from finbuzz.data.nse_formats import read
from finbuzz.data.purposes import read_purpose
from finbuzz.data.saved_files import read_series, take_in

from .data_help import Web, fetching, market, web  # noqa: F401

DAY = date(2024, 8, 1)
UDIFF = (
    "TradDt,Sgmt,FinInstrmTp,ISIN,TckrSymb,SctySrs,XpryDt,StrkPric,OptnTp,OpnPric,HghPric,LwPric,"
    "ClsPric,UndrlygPric,SttlmPric,OpnIntrst,ChngInOpnIntrst,TtlTradgVol,TtlTrfVal,NewBrdLotQty\n"
)
CASH = UDIFF + (
    "2024-08-01,CM,STK,INE000A01010,MADE&UP,EQ,,,,100,110,95,105,,105,,,1000,105000,1\n"
    "2024-08-01,CM,STK,INE000A01010,MADE&UP,BL,,,,1,1,1,1,,1,,,5,5,1\n"
    "2024-08-01,CM,STK,INE000B01010,OLDNAME,EQ,,,,10,11,9,10,,10,,,50,500,1\n"
)


def contracts(volume: int) -> str:
    money = 40 * 25 * 100
    return UDIFF + (
        f"2024-08-01,FO,IDF,,NIFTY,,2024-08-29,,,100,110,95,100,99,100,5000,250,{volume},{money},25\n"
        f"2024-08-01,FO,IDO,,NIFTY,,2024-08-29,90.00,CE,12,13,11,12,99,12,750,-25,{volume},1,25\n"
    )


@pytest.fixture
def folder(settings):
    made = settings.import_dir / "nse"
    made.mkdir(parents=True, exist_ok=True)
    yield made
    for path in sorted(settings.import_dir.rglob("*"), reverse=True):
        path.rmdir() if path.is_dir() else path.unlink()


def files(market) -> dict[str, tuple]:
    rows = market.execute("SELECT name, status, kind, reason, rows FROM market.files")
    return {r[0]: r[1:] for r in rows}


def test_a_folder_is_taken_in_once_and_nothing_in_it_changes(settings, market, folder, db) -> None:
    (folder / "prices.csv").write_text(CASH)
    (folder / "holiday-notes.txt").write_text("hello\nworld")
    with zipfile.ZipFile(folder / "fo.zip", "w") as packed:
        packed.writestr("../../fo.csv", contracts(40))
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    market.execute("INSERT INTO market.renames VALUES ('OLDNAME', 'NEWNAME', '2025-01-01', 'x')")

    from psycopg import connect
    from psycopg.rows import dict_row

    with connect(settings.fetcher_url, autocommit=True, row_factory=dict_row) as conn:
        first, second = take_in(conn, settings.import_dir), take_in(conn, settings.import_dir)

    told = files(market)
    assert first > 0 and second == 0
    assert told["prices.csv"][:2] == ("read", "daily prices")
    assert told["fo.csv"][0] == "read"
    assert told["holiday-notes.txt"][0] == "refused" and "columns" in told["holiday-notes.txt"][2]
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before

    engine = Engine(db, wait=1)
    share = engine.bars("MADE&UP", DAY, DAY, adjusted=False)
    assert (share.last.close, share.source.provider) == (105, "nse_files")
    assert not share.source.rights.ai_process
    assert engine.bars("NEWNAME", DAY, DAY).last.close == 10
    chain = engine.chain("NIFTY")
    assert (chain.symbol, chain.day, chain.spot, len(chain.contracts)) == ("NIFTY50", DAY, 99, 2)
    with pytest.raises(DataGap, match="Finbuzz fetches NSE's daily files by itself"):
        engine.chain("NIFTY", known_on=date(2024, 7, 31))


@pytest.mark.parametrize("volume", [40, 1000])
def test_the_volume_of_a_contract_is_always_in_shares(volume: int) -> None:
    """The column holds lots in some files and shares in others."""
    _, found = read(contracts(volume), "fo.csv", DAY)
    assert found.contracts[0].contract.volume == 1000


def test_the_old_format_names_no_lot_so_it_is_worked_out() -> None:
    text = (
        "INSTRUMENT,SYMBOL,EXPIRY_DT,STRIKE_PR,OPTION_TYP,OPEN,HIGH,LOW,CLOSE,SETTLE_PR,CONTRACTS,"
        "VAL_INLAKH,OPEN_INT,CHG_IN_OI,TIMESTAMP\n"
        "FUTIDX,BANKNIFTY,30-Nov-2023,0,XX,100,101,99,100,100,200,3.01,4500,15,01-NOV-2023\n"
        "OPTIDX,BANKNIFTY,30-Nov-2023,90,PE,1,2,1,1,1,10,1,1065,15,01-NOV-2023\n"
    )
    _, found = read(text, "fo01NOV2023bhav.csv", DAY)
    put = found.contracts[1].contract
    assert (found.contracts[1].symbol, put.lot_size, put.volume) == ("NIFTYBANK", 15, 150)


def test_who_traded_needs_a_day() -> None:
    text = (
        "Client Type,Future Index Long,Future Index Short,Option Index Call Long\n"
        "FII,10,40,5\nTOTAL,50,50,5\n"
    )
    titled = '"Participant wise Open Interest (no. of contracts) as on Aug 01, 2024"\n' + text
    _, found = read(titled, "oi.csv", date(2026, 1, 1))
    held = {f.name: (f.value, f.period_end) for f in found.figures}
    assert (
        held["in.fii_index_futures_net"] == (-30, DAY) and "in.total_future_index_long" not in held
    )
    with pytest.raises(Problem, match="for which day"):
        read(text, "oi.csv", date(2026, 1, 1))


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Bonus 1:2", [("bonus", 1.5)]),
        ("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share",
         [("split", 5)]),
        ("Face Value Split From Rs. 2 To Re. 1", [("split", 2)]),
        ("Final Dividend - Rs 7.50 Per Share/Special Dividend - Re 1 Per Share",
         [("dividend", 8.5)]),
        ("Annual General Meeting", []),
    ],
)  # fmt: skip
def test_the_purpose_of_a_corporate_action(text: str, found: list) -> None:
    assert read_purpose(text) == found


def test_an_impossible_price_file_is_refused() -> None:
    with pytest.raises(Problem, match="impossible"):
        read(CASH.replace("100,110,95,105", "100,90,95,105"), "x.csv", DAY)


def test_a_list_of_members_and_a_holiday_list(settings, market, folder, db) -> None:
    today = date.today()
    (folder / "ind_nifty50list.csv").write_text(
        "Company Name,Industry,Symbol,Series,ISIN Code\nMade Up Ltd.,Chemicals,MADE,EQ,INE0\n"
    )
    (folder / "holidays.csv").write_text(
        f'"Sr. No ","Date ","Day ","Description "\n1,26-Jan-{today.year + 3},Monday,Made up day\n'
    )
    own = folder.parent / "series"
    own.mkdir()
    (own / "in.made_up.csv").write_text("date,value\n2024-05-01,3.5\n2024-06-01,4\n")
    (own / "in.published.csv").write_text("date,value,known_on\n2024-05-01,3.5,2024-05-14\n")
    saved = datetime.combine(today - timedelta(9), datetime.min.time()).timestamp() + 43_200
    os.utime(own / "in.made_up.csv", (saved, saved))
    engine = Engine(db, wait=20)
    with fetching(settings, Web()) as fetcher, fetcher.connect() as conn:
        conn.execute("INSERT INTO market.requests (source, dataset) VALUES ('nse_files', 'import')")
        conn.execute("NOTIFY market_wanted")
        assert [i.sector for i in _until(lambda: engine.members("NIFTY50"))] == ["Chemicals"]
    with pytest.raises(DataGap):
        engine.series("in.made_up", known_on=today - timedelta(10))
    found = engine.series("in.made_up")
    assert {(f.known_on, f.known_on_guessed) for f in found} == {(today - timedelta(9), True)}
    with pytest.raises(DataGap):
        engine.series("in.published", known_on=date(2024, 5, 13))
    assert not engine.series("in.published", known_on=date(2024, 5, 14))[0].known_on_guessed
    assert engine.series("in.made_up")[0].source.provider == "you"
    days = engine.trading_days(date(today.year + 3, 1, 22), date(today.year + 3, 1, 31))
    assert date(today.year + 3, 1, 26) not in days and len(days) >= 5


def test_one_bad_file_is_named_and_the_others_are_read(settings, market, folder) -> None:
    """Each of these once stopped the import of all files after it."""
    (folder / "a_huge_field.csv").write_text("date,value\n" + "9" * 200_000 + ",1\n")
    (folder / "b_nul.csv").write_text(CASH.replace("OLDNAME", "OLD\0NAME"))
    (folder / "c_no_zip.zip").write_bytes(b"PK\x03\x04 nothing")
    with zipfile.ZipFile(folder / "d_half.zip", "w", zipfile.ZIP_DEFLATED) as packed:
        packed.writestr("one.csv", CASH)
        packed.writestr("two.csv", CASH.replace("2024-08-01", "2024-08-02"))
    raw = bytearray((folder / "d_half.zip").read_bytes())
    raw[60:90] = bytes(30)
    (folder / "d_half.zip").write_bytes(raw)
    (folder / "e_closed.csv").write_text(CASH)
    (folder / "e_closed.csv").chmod(0)
    (folder / "z_good.csv").write_text(CASH.replace("2024-08-01", "2024-08-05"))
    try:
        with psycopg.connect(settings.fetcher_url, autocommit=True, row_factory=dict_row) as conn:
            take_in(conn, folder.parent)
    finally:
        (folder / "e_closed.csv").chmod(0o600)
    held = dict(market.execute("SELECT name, status FROM market.files").fetchall())
    assert held.pop("two.csv") == held.pop("z_good.csv") == "read"
    assert held == dict.fromkeys(
        ("a_huge_field.csv", "b_nul.csv", "c_no_zip.zip", "one.csv", "e_closed.csv"), "refused"
    )
    why = market.execute("SELECT string_agg(reason, ' ') FROM market.files").fetchone()[0]
    assert "99999999999999999999999" not in why


def test_a_value_known_before_its_own_day_is_refused() -> None:
    with pytest.raises(Problem, match="cannot be known"):
        read_series("date,value,known_on\n2024-05-01,3.5,2024-04-14\n", "in.made_up.csv", DAY)


def _until(ask):
    import time

    for _ in range(40):
        try:
            return ask()
        except DataGap:
            time.sleep(0.25)
    return ask()
