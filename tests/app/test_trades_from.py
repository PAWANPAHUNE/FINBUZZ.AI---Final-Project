"""The habits check takes your trades from a saved file, a saved portfolio or pasted text."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz import sandbox
from finbuzz.core.db import Database
from finbuzz.files import store

from . import file_samples as make
from .fake_data import FakeData
from .portfolio_help import ISIN, facts, market, payload, saved, table
from .service_help import run_capability
from .statements import PASSWORDS, SAMPLES

HEAD = ["symbol", "isin", "trade_date", "segment", "trade_type", "quantity", "price", "trade_id",
        "order_execution_time"]  # fmt: skip
START = date.today() - timedelta(60)
"""Made-up trades of days that the made-up market has."""


def _day(n: int) -> str:
    return (START + timedelta(n)).isoformat()


def _row(symbol: str, n: int, side: str, quantity: float, price: float, trade: str, **more) -> list:
    return [symbol, more.get("isin", ISIN.get(symbol, "")), _day(n), more.get("segment", "EQ"),
            side, quantity, price, trade, f"{_day(n)}T{more.get('at', '10:00:00')}"]  # fmt: skip


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def put(db, founder, settings):
    if why := sandbox.unavailable():
        pytest.skip(why)
    store.use(settings.finbuzz_data_dir)

    def save(rows: list[list] | bytes, user=founder) -> str:
        content = rows if isinstance(rows, bytes) else make.csv(rows)
        return str(store.save(db, user, "made-up-trades.csv", content).id)

    return save


@pytest.fixture
def coach(db, founder):
    def run(data=None, user=founder, **given) -> dict:
        return run_capability(db, user, "risk.trade_coach", given, data=data or market())

    return run


# From a file


def test_a_saved_file_gives_the_same_as_its_text(coach, put) -> None:
    rows = [
        HEAD, _row("INFY", 0, "buy", 10, 1500, "1"), _row("INFY", 3, "sell", 10, 1540, "2"),
        _row("ITC", 4, "buy", 5, 400, "3"), _row("ITC", 4, "sell", 5, 390, "4", at="11:00:00"),
    ]  # fmt: skip
    file, text = coach(file=put(rows)), coach(trades=make.csv(rows).decode())
    assert file["result"]["status"] == "ok", file["reason"]
    for name in ("gross", "trades", "wins", "groups", "broken"):
        assert payload(file)["data"][name] == payload(text)["data"][name], name
    # 10 x 40 less 5 x 10.
    assert facts(file)["Result before charges"] == 350
    assert "before charges" in payload(file)["headline"]


def test_the_charges_of_the_file_count_where_it_has_them(coach, put) -> None:
    rows = [[*HEAD, "Charges"], [*_row("INFY", 0, "buy", 10, 1500, "1"), "12.50"],
            [*_row("INFY", 3, "sell", 10, 1540, "2"), "27.50"]]  # fmt: skip
    run = coach(file=put(rows))
    assert run["result"]["status"] == "ok"
    assert (facts(run)["Charges"], facts(run)["Result after charges"]) == (40, 360)


def test_a_missing_charge_is_no_charge_of_zero(coach, put) -> None:
    rows = [[*HEAD, "Charges"], [*_row("INFY", 0, "buy", 10, 1500, "1"), "12.50"],
            [*_row("INFY", 3, "sell", 10, 1540, "2"), ""]]  # fmt: skip
    run = coach(file=put(rows))
    assert run["result"]["reason_code"] == "charges_missing"
    assert "charges of 1 of 2 purchases and sales are not known" in str(payload(run)["notes"])


def test_the_same_trade_twice_counts_once_and_is_said(coach, put) -> None:
    rows = [HEAD, _row("INFY", 0, "buy", 10, 1500, "1"), _row("INFY", 0, "buy", 10, 1500, "1"),
            _row("INFY", 3, "sell", 10, 1540, "2")]  # fmt: skip
    run = coach(file=put(rows))
    assert facts(run)["Result before charges"] == 400
    assert "1 rows were there twice" in str(payload(run)["notes"])


def test_a_row_that_cannot_be_used_is_listed_and_the_answer_is_partial(coach, put) -> None:
    rows = [HEAD, _row("INFY", 0, "buy", 10, 1500, "1"), _row("INFY", 3, "sell", 10, 1540, "2"),
            _row("ITC", 4, "buy", "many", 400, "3")]  # fmt: skip
    run = coach(file=put(rows))
    assert run["result"]["reason_code"] == "rows_not_used"
    assert len(table(run, "Rows not used")) == 1


OPTION = ["TESTOPT", "11", "FO", "European Call", "31-07-2026", "100"]


def test_options_are_no_shares_and_are_named(coach, put) -> None:
    head = ["Company", "Scrip Code", "Segment", "Instrument Type", "Expiry", "Strike Price", "Side",
            "Quantity", "Price", "Trade Num", "Trade Time", "Date"]  # fmt: skip
    infy = ["INFY", ISIN["INFY"], "EQ", "", "", ""]
    file = put([
        head, [*infy, "Buy", 5, "1,450.00", "1", "09:32:15", "15-07-2026"],
        [*infy, "Sell", 5, "1,460.00", "2", "10:32:15", "15-07-2026"],
        [*OPTION, "Buy", 50, "3.5", "3", "10:00:00", "16-07-2026"],
        [*OPTION, "Sell", 50, "5.5", "4", "11:00:00", "16-07-2026"],
    ])  # fmt: skip
    shares, options = coach(file=file), coach(file=file, kind="futures")
    assert facts(shares)["Result before charges"] == 50
    assert "2 trades of futures and options are not in this" in str(payload(shares)["notes"])
    assert facts(options)["Result before charges"] == 100
    assert "2 trades of shares are not in this" in str(payload(options)["notes"])


@pytest.mark.parametrize(
    "sample", [s for s in SAMPLES if s.trades and s.layout not in PASSWORDS], ids=lambda s: s.layout
)
def test_the_file_of_every_broker_is_read(coach, put, sample) -> None:
    """None of the samples buys and sells one share, so the answer is a refusal that says so."""
    run = coach(file=put(sample.content))
    assert run["result"]["payload"] is None and run["status"] == "done"
    assert "no share was both bought and sold" in run["reason"], run["reason"]


def test_a_file_without_trades_says_so(coach, put) -> None:
    run = coach(file=put([["Symbol", "Quantity"], ["INFY", 3]]))
    assert run["result"]["payload"] is None and "no trades" in run["reason"]


def test_a_file_in_dollars_needs_the_other_market(coach, put) -> None:
    rows = [["Symbol", "Trade Date", "Action", "Qty", "Price (USD)"],
            ["INFY", _day(0), "BUY", 1, 10], ["INFY", _day(1), "SELL", 1, 12]]  # fmt: skip
    run = coach(file=put(rows))
    if run["result"]["payload"]:
        pytest.fail("dollars were counted as rupees")
    assert "USD" in run["reason"]


def test_the_file_of_another_person_does_not_exist(coach, put, settings, owner) -> None:
    from .conftest import member

    file = put([HEAD, _row("INFY", 0, "buy", 10, 1500, "1")])
    run = coach(user=member(settings, owner, "ravi@example.com"), file=file)
    assert run["result"]["payload"] is None and "1500" not in str(run["result"])


def test_only_one_place_may_be_named(coach) -> None:
    from pydantic import ValidationError

    for given in ({}, {"trades": "x" * 20, "portfolio": "Main"}):
        with pytest.raises(ValidationError, match="one of the three"):
            coach(**given)


# A split between buying and selling


def _split() -> FakeData:
    data = market()
    data.split("INFY", START + timedelta(10), 5)
    return data


def test_a_split_in_between_is_no_loss(coach, put) -> None:
    """10 at 1500 become 50 at 300. Sold at 310 they made 500 and did not lose 11,900."""
    rows = [HEAD, _row("INFY", 0, "buy", 10, 1500, "1"), _row("INFY", 20, "sell", 50, 310, "2")]
    for given in ({"file": put(rows)}, {"trades": make.csv(rows).decode()}):
        run = coach(_split(), **given)
        assert facts(run)["Result before charges"] == 500, given.keys()
        assert run["result"]["status"] == "ok"
        assert "INFY: the split on" in str(payload(run)["notes"])


def test_a_trade_on_the_day_of_the_split_is_already_in_new_shares(coach, put) -> None:
    rows = [HEAD, _row("INFY", 0, "buy", 10, 1500, "1"), _row("INFY", 10, "sell", 50, 310, "2")]
    assert facts(coach(_split(), file=put(rows)))["Result before charges"] == 500


def test_a_split_before_or_after_the_trades_changes_nothing(coach, put) -> None:
    rows = [HEAD, _row("INFY", 11, "buy", 10, 300, "1"), _row("INFY", 20, "sell", 10, 310, "2")]
    run = coach(_split(), file=put(rows))
    assert facts(run)["Result before charges"] == 100
    assert "split on" not in str(payload(run)["notes"])


def test_where_no_list_of_splits_is_known_it_is_said(coach, put) -> None:
    rows = [HEAD, _row("NOTLISTED", 0, "buy", 10, 100, "1", isin=""),
            _row("NOTLISTED", 9, "sell", 10, 20, "2", isin="")]  # fmt: skip
    said = str(payload(coach(file=put(rows)))["notes"])
    assert "Whether these had a split or bonus" in said and "NOTLISTED" in said


# From a saved portfolio


TRADES = [
    {"day": _day(0), "side": "buy", "symbol": "INFY", "quantity": 10, "price": 1500, "charges": 10},
    {"day": _day(3), "side": "sell", "symbol": "INFY", "quantity": 4, "price": 1550, "charges": 5},
]


def test_the_trades_of_a_saved_portfolio_are_used_and_the_version_is_named(
    coach, db, web, founder
) -> None:
    saved(db, web, founder, holdings=[{"symbol": "INFY", "quantity": 6}], trades=TRADES)
    run = coach(portfolio="Main")
    assert run["status"] == "done", run["reason"]
    # 4 x 50; of the purchase only its share of the charges, 4, and all 5 of the sale.
    assert facts(run)["Result before charges"] == 200 and facts(run)["Charges"] == 9
    assert facts(run)["Saved portfolio used"].startswith("Main, version 1, counted on")


def test_a_portfolio_without_trades_says_what_to_do(coach, db, web, founder) -> None:
    saved(db, web, founder, holdings=[{"symbol": "INFY", "quantity": 6}])
    run = coach(portfolio="Main")
    assert run["result"]["payload"] is None
    assert "no trades are saved with Main" in run["reason"]
    assert "there is no saved portfolio called Other" in coach(portfolio="Other")["reason"]


# What must not get lost between the file and the portfolio


def test_options_in_a_portfolio_are_no_shares(coach, db, web, founder, put) -> None:
    """An option on INFY bought at 3.5 and a share of INFY sold at 1,460 are no trade."""
    head = ["Company", "Scrip Code", "Segment", "Instrument Type", "Expiry", "Strike Price", "Side",
            "Quantity", "Price", "Trade Num", "Trade Time", "Date"]  # fmt: skip
    infy = ["INFY", ISIN["INFY"], "EQ", "", "", ""]
    option = ["INFY", ISIN["INFY"], "FO", "European Call", "31-07-2026", "1500"]
    file = put([
        head, [*infy, "Buy", 5, "1,450.00", "1", "09:32:15", "15-07-2026"],
        [*option, "Buy", 50, "3.5", "3", "10:00:00", "15-07-2026"],
        [*infy, "Sell", 5, "1,460.00", "2", "10:32:15", "16-07-2026"],
        [*option, "Sell", 50, "5.5", "4", "11:00:00", "16-07-2026"],
    ])  # fmt: skip
    typed = {"day": _day(1), "side": "buy", "symbol": "NIFTY26DEC24000CE", "quantity": 75,
             "price": 90}  # fmt: skip
    saved(db, web, founder, holdings=[{"symbol": "INFY", "quantity": 6}], trades_file=file,
          trades=[typed])  # fmt: skip

    run = coach(portfolio="Main")

    assert facts(run)["Result before charges"] == 50 and payload(run)["data"]["trades"] == 1
    assert "3 trades of futures and options are not in this" in str(payload(run)["notes"])
    assert "NIFTY26DEC24000CE" not in str(payload(run)["data"])
    refused = coach(portfolio="Main", kind="futures")
    assert refused["result"]["payload"] is None
    assert "futures and options" in refused["reason"] and "file" in refused["reason"]


@pytest.mark.parametrize("timed", [True, False])
def test_a_portfolio_keeps_the_order_within_a_day(coach, db, web, founder, put, timed) -> None:
    """Newest first, as many brokers write it: bought twice, and the loss came before the gain."""
    head = HEAD if timed else HEAD[:-1]
    rows = [_row("ITC", 3, "sell", 5, 410, "4", at="15:00:00"),
            _row("ITC", 3, "buy", 5, 400, "3", at="14:00:00"),
            _row("INFY", 3, "sell", 10, 1400, "2", at="11:00:00"),
            _row("INFY", 3, "buy", 10, 1500, "1", at="09:30:00"),
            _row("ITC", 2, "sell", 5, 420, "0", at="09:30:00"),
            _row("ITC", 1, "buy", 5, 400, "9", at="09:30:00")]  # fmt: skip
    file = put([head, *(r[: len(head)] for r in rows)])
    saved(db, web, founder, holdings=[{"symbol": "INFY", "quantity": 6}], trades_file=file)

    kept, straight = coach(portfolio="Main"), coach(file=file)

    groups = payload(kept)["data"]["groups"]
    assert groups == payload(straight)["data"]["groups"]
    first = {g[0]: g[3] for g in groups["First trade of the day or later"]}
    # The first of its day made 100 and lost 1000; the later one made 50.
    assert first == {"first": -900, "later": 50}
    assert ["within a day of a loss", 1, 100.0, 50.0, 50.0] in groups["Soon after a loss"]
