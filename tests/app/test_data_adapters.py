"""Each source's reply, in its documented shape but with made-up values, becomes the right rows."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from finbuzz.core.config import Settings
from finbuzz.data.adapters import (
    adapters,
    america,
    feeds,
    funds,
    india,
    indices,
    keyed,
    money,
    sec,
    yahoo,
)
from finbuzz.data.found import Ask, Found, Problem

from .data_help import Web, outside

KEYS = {
    name: f"made-up-{name}"
    for name in ("sec_user_agent", "upstox_analytics_token", "fyers_app_id", "fyers_access_token",
                 "angel_api_key", "angel_access_token", "alpaca_api_key", "alpaca_secret_key",
                 "fmp_api_key", "tavily_api_key")
}  # fmt: skip
DAY = date(2024, 5, 2)


@pytest.fixture
def web() -> Web:
    return Web()


def ask(web: Web, tmp_path: Path, source: str, dataset: str, key: str = "", **more) -> Found:
    settings = Settings(_env_file=None, finbuzz_data_dir=tmp_path, **KEYS)
    return adapters()[source, dataset](
        Ask(source, dataset, key=key, **more), outside(settings, web)
    )


# India


def month(year: int, name: str, **values) -> dict:
    return {"year": year, "month": name, **values}


def test_inflation_joins_growth_but_never_two_index_bases() -> None:
    old = [month(2025, "December", index="198.0", inflation="1.3")]
    new = [month(2025, "December", index=103.0, inflation=9.9),
           month(2026, "January", index=104.0, inflation=2.7),
           month(2025, "January", index=101.0, inflation=None)]  # fmt: skip
    found = {(f.name, f.period_end): f for f in india.read_cpi(old, new, "")}

    assert found["in.cpi_yoy", date(2025, 12, 31)].value == 1.3
    assert found["in.cpi_yoy", date(2026, 1, 31)].value == 2.7
    assert found["in.cpi_index_2012", date(2025, 12, 31)].unit == "2012=100"
    assert ("in.cpi_index_2024", date(2025, 1, 31)) in found
    january = found["in.cpi_yoy", date(2026, 1, 31)]
    assert january.known_on == date(2026, 2, 20) and january.guessed


def test_gdp_quarters_are_those_of_the_indian_year() -> None:
    def quarter(year: str, name: str, real: str) -> dict:
        return {"year": year, "quarter": name, "unit": "₹ Crore", "current_price": "1",
                "constant_price": real}  # fmt: skip

    rows = india.read_gdp([quarter("2024-25", "Q4", "100"), quarter("2025-26", "Q4", "108")])
    grown = next(r for r in rows if r.name == "in.gdp_real_yoy")
    assert (grown.period_end, grown.value) == (date(2026, 3, 31), 8.0)


def test_the_first_year_of_a_new_base_never_replaces_a_true_rate_of_the_old_one(
    web, tmp_path
) -> None:
    # A reply saved on 24 Dec 2026 gave, on the 2022-23 base, "index minus 100" as the growth of
    # every month from April 2023 to March 2024: there is no index a year before to compare.
    def rows(*each: tuple[int, str, str, str]) -> dict:
        return {"data": [month(y, m, index=i, growth_rate=g) for y, m, i, g in each]}

    old = rows((2023, "April", "140.0", "4.6"))  # made-up values of the old base
    new = rows((2023, "April", "100.4", "0.4"), (2024, "April", "107.5", "7.1"))
    web.on(
        "api.mospi.gov.in/api/iip/getIipData",
        lambda request: old if request.url.params["base_year"] == "2011-12" else new,
    )
    found = ask(web, tmp_path, "mospi", "iip").figures
    rates = {f.period_end: f.value for f in found if f.name == "in.iip_yoy"}
    assert rates == {date(2023, 4, 30): 4.6, date(2024, 4, 30): 7.1}
    assert {f.value for f in found if f.name == "in.iip_index_2022_23"} == {100.4, 107.5}


def test_two_rows_for_one_month_are_a_broken_contract() -> None:
    rows = [month(2024, "May", index="150.0", growth_rate="5.0"),
            month(2024, "May", index="170.0", growth_rate="9.0")]  # fmt: skip
    with pytest.raises(Problem, match="two rows"):
        india.read_iip(rows, "2022-23")


def test_a_missing_column_is_a_broken_contract() -> None:
    with pytest.raises(Problem) as problem:
        india.read_iip([{"year": 2024, "month": "May", "growth": 1}], "2022-23")
    assert problem.value.code == "contract_broken" and problem.value.counts


def test_fund_columns_are_found_by_their_titles() -> None:
    text = (
        "Scheme Code;ISIN Growth;Scheme Name;Plan;Option;Net Asset Value;Date\n\n"
        "Open Ended Schemes(Equity)\n\nMade Up Mutual Fund\n"
        "100;INF000000001;Made Up Midcap Fund;Direct Plan;Growth;12.5;01-May-2024\n"
        "101;INF000000002;Made Up Midcap Fund;Regular Plan;Growth;11.5;01-May-2024\n"
    )
    found = funds.read_schemes(text, "midcap direct")
    assert [(f.symbol, f.isin) for f in found] == [("100", "INF000000001")]
    assert found[0].name == "Made Up Midcap Fund - Direct Plan - Growth"
    with pytest.raises(Problem, match="other columns"):
        funds.read_schemes("Code;Name\n1;x", "x")


def test_fund_values_are_asked_year_by_year(web, tmp_path) -> None:
    def answer(request) -> dict:
        day = request.url.params["from_date"]
        records = [{"date": day, "nav": "10.5"}]
        return {"data": {"nav_groups": [{"nav_name": "Made Up", "historical_records": records}]}}

    web.on("www.amfiindia.com/api/nav-history", answer)
    start = date.today() - timedelta(400)
    found = ask(web, tmp_path, "amfi", "values", "100", start=start)
    assert len(web.asked) == 2 and found.prices[0].bar.day == start
    assert found.prices[0].market == "FUND" and found.prices[0].bar.high == 10.5


def test_a_fund_number_is_looked_up_without_the_list_of_all_funds(web, tmp_path) -> None:
    # Seen on 26 December 2026: the list came at 10 KB a second and took over two minutes.
    group = {"nav_name": "Made Up - Direct Plan",
             "historical_records": [{"date": date.today().isoformat(), "nav": "10.5"}]}  # fmt: skip
    web.on("www.amfiindia.com/api/nav-history", {"data": {"nav_groups": [group]}})
    [found] = ask(web, tmp_path, "amfi", "search", "122639").instruments
    assert (found.symbol, found.name, found.kind) == ("122639", "Made Up - Direct Plan", "fund")
    assert len(web.asked) == 1


def test_a_fund_number_without_new_values_is_looked_up_in_the_list(web, tmp_path) -> None:
    web.on("www.amfiindia.com/api/nav-history", {"data": None})
    listed = "Scheme Code;ISIN Growth;Scheme Name;Net Asset Value\n100321;INF1;Old Fund;9\n"
    web.on("portal.amfiindia.com/spages/NAVAll.txt", listed)
    funds._list_of.cache_clear()
    [found] = ask(web, tmp_path, "amfi", "search", "100321").instruments
    assert found.name == "Old Fund"


def test_index_members_leave_on_the_day_before_the_end() -> None:
    text = (
        "current_symbol,symbol_at_entry,start,end,company,start_is_index_start\n"
        "OLDCO,OLDCO,2015-01-01,2020-03-19,Old Co,True\nNEWCO,NEWCO,2020-03-19,,New Co,False\n"
        "DUMMYX,DUMMYX,2023-07-20,2023-09-07,Not listed,False\n"
    )
    found = indices.read_members(text, "NIFTY50", date(2026, 12, 2))
    assert [(m.symbol, m.until) for m in found.members] == [
        ("OLDCO", date(2020, 3, 18)), ("NEWCO", None),
    ]  # fmt: skip
    assert found.members[0].known_to == date(2026, 12, 2)


# America


def test_us_yields_and_positions() -> None:
    rows = america.read_yields("Date,2 Yr,10 Yr\n05/02/2024,4.9,4.5\n")
    assert [(r.name, r.value, r.known_on) for r in rows] == [
        ("us.2y", 4.9, date(2024, 5, 3)), ("us.10y", 4.5, date(2024, 5, 3)),
    ]  # fmt: skip
    row = {
        "report_date_as_yyyy_mm_dd": "2024-04-30T00:00:00.000", "open_interest_all": "900",
        "noncomm_positions_long_all": "300", "noncomm_positions_short_all": "100",
        "comm_positions_long_all": "50", "comm_positions_short_all": "260",
        "nonrept_positions_long_all": "30", "nonrept_positions_short_all": "20",
    }  # fmt: skip
    held = {r.name: r for r in america.read_positions([row], "gold")}
    assert held["cot.gold"].value == 200 and held["cot.gold.commercial_net"].value == -210
    # The report of a Tuesday is out on Friday; later in a week with a holiday.
    assert held["cot.gold"].known_on == date(2024, 5, 7) and held["cot.gold"].guessed


def test_a_month_without_a_us_figure_is_left_out() -> None:
    data = [{"year": "2025", "period": "M10", "value": "-"},
            {"year": "2025", "period": "M09", "value": "324.8"}]  # fmt: skip
    raw = {"Results": {"series": [{"data": data}]}}
    assert [r.period_end for r in america.read_labor(raw, "us.cpi_index", "x")] == [
        date(2025, 9, 30)
    ]


def filed(value: float, day: str, end: str = "2023-12-31", form: str = "10-K", **more) -> dict:
    return {"val": value, "filed": day, "end": end, "form": form, **more}


def test_us_figures_keep_the_day_of_each_filing(web, tmp_path) -> None:
    year = {"start": "2023-01-01"}
    facts = {
        "Revenues": {"units": {"USD": [
            filed(100, "2024-02-01", **year), filed(100, "2025-02-01", **year),
            filed(90, "2025-03-01", form="10-K/A", **year),
            filed(75, "2023-11-01", end="2023-09-30", form="10-Q", **year)]}},
        "OperatingIncomeLoss": {"units": {"USD": [filed(20, "2024-02-01", **year)]}},
        "DepreciationDepletionAndAmortization": {"units": {"USD": [
            filed(5, "2024-02-01", **year)]}},
        "StockholdersEquity": {"units": {"USD": [filed(50, "2024-02-01")]}},
    }  # fmt: skip
    web.on("www.sec.gov/files/company_tickers.json",
           {"0": {"cik_str": 7, "ticker": "MADE", "title": "Made Up Inc."}})  # fmt: skip
    web.on("data.sec.gov/api/xbrl/companyfacts/CIK0000000007.json", {"facts": {"us-gaap": facts}})
    sec._companies.cache_clear()
    found = ask(web, tmp_path, "sec", "figures", "MADE")

    revenue = [(f.period, f.value, f.known_on) for f in found.figures if f.name == "revenue"]
    # Nine months are neither a quarter nor a year. An unchanged value is not a correction.
    assert revenue == [("year", 100, date(2024, 2, 1)), ("year", 90, date(2025, 3, 1))]
    assert {f.period for f in found.figures if f.name == "equity"} == {"year", "quarter"}
    assert next(f.value for f in found.figures if f.name == "ebitda") == 25
    assert web.requests[0].headers["user-agent"] == "made-up-sec_user_agent"


# Coins and currencies


def test_a_coin_day_that_is_not_over_is_left_out() -> None:
    def candle(day: date) -> list:
        opened = int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp() * 1000)
        return [opened, "10", "12", "9", "11", "5", opened + 86_399_999]

    rows = money.read_binance([candle(DAY), candle(DAY + timedelta(1))], "BTC-USD",
                              datetime(2024, 5, 3, 12, tzinfo=UTC))  # fmt: skip
    assert [(r.bar.day, r.bar.high) for r in rows] == [(DAY, 12)]


def test_an_exchange_rate_for_another_currency_is_refused() -> None:
    raw = {"amount": 1.0, "base": "USD", "rates": {"2024-05-02": {"INR": 83.4}}}
    assert money.read_rates(raw, "USD")[0].name == "fx.usdinr"
    with pytest.raises(Problem, match="another amount or currency"):
        money.read_rates(raw, "EUR")


# Sources with a key

CANDLE = [1714627800, 10, 12, 9, 11, 500]


def test_brokers_are_asked_only_for_prices(web, tmp_path) -> None:
    listed = ["2024-05-02T00:00:00+05:30", 10, 12, 9, 11, 500]
    web.on("api.upstox.com/v3/historical-candle/NSE_EQ|INE1/days/1/",
           {"data": {"candles": [[*listed, 0]]}})  # fmt: skip
    web.on("api-t1.fyers.in/data/history", {"s": "ok", "candles": [CANDLE]})
    home = "apiconnect.angelone.in/rest/secure/angelbroking"
    web.on(f"{home}/order/v1/searchScrip", {"data": [
        {"tradingsymbol": "MADE-BE", "symboltoken": "1"},
        {"tradingsymbol": "MADE-EQ", "symboltoken": "2"}]})  # fmt: skip
    web.on(f"{home}/historical/v1/getCandleData", {"status": True, "data": [listed]})
    recent = date.today() - timedelta(20)
    for source in ("upstox", "fyers", "angel"):
        found = ask(web, tmp_path, source, "prices", "MADE", start=recent, isin="INE1")
        assert found.as_given and found.prices[0].bar.day == DAY and found.prices[0].bar.close == 11
    with pytest.raises(Problem, match="ISIN"):
        ask(web, tmp_path, "upstox", "prices", "MADE")


def test_us_prices_with_a_key(web, tmp_path) -> None:
    bar = {"t": "2024-05-02T04:00:00Z", "o": 1, "h": 3, "l": 1, "c": 2, "v": 9}

    def pages(request) -> dict:
        more = "page_token" in request.url.params
        return {"bars": [bar], "next_page_token": None if more else "next"}

    web.on("data.alpaca.markets/v2/stocks/MADE/bars", pages)
    found = ask(web, tmp_path, "alpaca", "prices", "MADE")
    assert len(found.prices) == 2 and web.requests[0].url.params["adjustment"] == "raw"
    row = {"date": "2024-05-02", "open": 1, "high": 3, "low": 1, "close": 2, "volume": 9}
    web.on("financialmodelingprep.com/stable/historical-price-eod/full", [row])
    found = ask(web, tmp_path, "fmp", "prices", "MADE")
    assert found.as_given and "made-up" not in str(web.requests[-1].url)


def test_a_plan_without_quarters_still_gives_years(web, tmp_path) -> None:
    about = {"date": "2023-12-31", "filingDate": "2024-02-01", "reportedCurrency": "USD"}
    empty = {k: None for names in keyed.FMP_FIGURES.values() for k in names}

    def answer(request):
        if request.url.params["period"] == "quarter":
            return 402
        return [{**about, **empty, "revenue": 100}]

    web.on("financialmodelingprep.com/stable/", answer)
    found = ask(web, tmp_path, "fmp", "figures", "MADE")
    assert [(f.name, f.known_on) for f in found.figures] == [("revenue", date(2024, 2, 1))]


def test_a_web_page_without_a_day_is_left_out(web, tmp_path) -> None:
    web.on("api.tavily.com/search", {"results": [
        {"title": "Dated", "url": "https://a.example/1", "content": "<b>text</b>",
         "published_date": "Thu, 02 May 2024 08:00:00 GMT"},
        {"title": "No day", "url": "https://a.example/2", "content": "x"}]})  # fmt: skip
    found = ask(web, tmp_path, "tavily", "search", "made up")
    assert [(n.title, n.text) for n in found.news] == [("Dated", "text")]


# Yahoo and feeds


def test_yahoo_names_in_our_form() -> None:
    def quote(symbol: str, exchange: str, kind: str = "EQUITY") -> dict:
        return {"symbol": symbol, "exchange": exchange, "quoteType": kind, "longname": symbol}

    raw = {"quotes": [quote("M&M.NS", "NSI"), quote("M&M.BO", "BSE"),
                      quote("^NSEI", "NSI", "INDEX"),
                      quote("INR=X", "CCY", "CURRENCY"), quote("X.L", "LSE")]}  # fmt: skip
    found = [(i.symbol, i.market, i.kind) for i in yahoo.read_search(raw)]
    assert found[:3] == [("M&M", "IN", "share"), ("M&M.BO", "IN", "share"),
                         ("NIFTY50", "IN", "index")]  # fmt: skip


def test_yahoo_figures_carry_a_late_guess_of_their_day() -> None:
    point = {"asOfDate": "2024-03-31", "currencyCode": "INR", "reportedValue": {"raw": 5}}
    raw = {
        "timeseries": {
            "result": [
                {
                    "meta": {"type": ["annualOperatingRevenue"]},
                    "annualOperatingRevenue": [None, point],
                }
            ]
        }
    }
    row = yahoo.read_figures(raw, "IN", "MADE", date(2026, 1, 1))[0]
    assert (row.name, row.known_on, row.guessed) == ("revenue", date(2024, 6, 4), True)


def test_a_feed_gives_plain_words_and_indian_times() -> None:
    body = b"""<rss><channel><item><title>Rate &amp;amp; &lt;b&gt;order&lt;/b&gt;</title>
      <link>https://a.example/1</link><pubDate>Thu, 02 May 2024 01:00:00</pubDate>
      <description>&lt;script&gt;x()&lt;/script&gt;Text</description></item></channel></rss>"""
    item = feeds.read_feed(body)[0]
    assert (item.title, item.text) == ("Rate & order", "Text")
    assert item.published_at.astimezone(UTC) == datetime(2024, 5, 1, 19, 30, tzinfo=UTC)
    with pytest.raises(Problem, match="cannot be read"):
        feeds.read_feed(b'<!DOCTYPE x [<!ENTITY a "b">]><rss>&a;</rss>')


def test_exchange_rates_are_asked_for_with_a_range_of_days(web: Web, tmp_path: Path) -> None:
    """The two points of the range look like a step upwards in the address, but are none."""
    web.on("api.frankfurter.dev/v1/2024-05-02..",
           {"base": "USD", "amount": 1.0, "rates": {"2024-05-02": {"INR": 83.4}}})  # fmt: skip
    found = ask(web, tmp_path, "frankfurter", "rates", "USD", start=DAY)
    assert [(f.name, f.value) for f in found.figures] == [("fx.usdinr", 83.4)]
