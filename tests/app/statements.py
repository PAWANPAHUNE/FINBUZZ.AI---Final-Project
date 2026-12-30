"""SYNTHETIC statements in the shapes of Indian brokers and depositories.

Every company, ISIN, account and figure is made up. The columns follow the public sources named in
`finbuzz.files.layouts`. None of these has been compared with a statement of a real person.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal as D

from finbuzz.files.holdings import is_isin

from . import file_samples as make


def isin(start: str) -> str:
    return next(f"{start}{n}" for n in range(10) if is_isin(f"{start}{n}"))


A, B, C = isin("INE900A0101"), isin("INE900B0101"), isin("INE900C0101")
F, G = isin("INF900F01AA"), isin("INF900G01AB")
Row = tuple[str, str, str, D, D | None]


@dataclass(frozen=True)
class Sample:
    layout: str
    content: bytes
    holdings: list[Row] = field(default_factory=list)
    """ISIN, symbol, name, quantity, average cost."""
    trades: list[tuple[str, str, D, D, str]] = field(default_factory=list)
    """Side, ISIN or symbol or name, quantity, price, time."""
    totals: int = 0
    left_out: int = 0
    account: str = ""
    as_of: str = ""


def _holdings() -> list[Sample]:
    kite = [
        ["Instrument", "Qty.", "Avg. cost", "LTP", "Cur. val", "P&L", "Net chg.", "Day chg."],
        ["TESTA", 10, 100.5, 120, 1200, 195, 19.4, 0.1],
        ["TESTB", 3, 50, 40, 120, -30, -20, 1],
    ]
    console = [
        ["Equity Holdings Statement as on 2026-03-31"], [],
        ["Symbol", "ISIN", "Sector", "Quantity Available", "Quantity Discrepant",
         "Quantity Long Term", "Quantity Pledged (Margin)", "Quantity Pledged (Loan)",
         "Average Price", "Previous Closing Price", "Unrealized P&L"],
        ["TESTA", A, "IT", 10, 0, 10, 5, 0, 100.5, 120, 292.5],
        ["TESTB", B, "BANKS", 3, 0, 0, 0, 0, 50, 40, -30],
    ]  # fmt: skip
    groww = [
        ["Name", "Made Up Person"], ["Holdings statement for stocks as on 31-03-2026"], [],
        ["Stock Name", "ISIN", "Quantity", "Average buy price", "Buy value", "Closing price",
         "Closing value", "Unrealised P&L"],
        ["TEST A LIMITED", A, 10, 100.5, 1005, 120, 1200, 195],
        ["TEST B LTD", B, 3, 50, 150, 40, 120, -30],
    ]  # fmt: skip
    funds = [
        ["Scheme Name", "AMC", "Category", "Sub-category", "Folio No.", "Source", "Units",
         "Invested Value", "Current Value", "Returns", "XIRR"],
        ["Made Up Flexi Cap Fund Direct Growth", "Made Up", "Equity", "Flexi Cap", "123/45",
         "Groww", 200, 9000, 10500, 1500, "12.5%"],
    ]  # fmt: skip
    upstox = [
        ["Instrument", "Net Qty", "Avg Price", "LTP", "Current Value", "P&L"],
        ["TESTA", 10, "100.50", 120, "1,200.00", 195],
    ]
    angel = [
        ["Client", "MADE UP"], ["Equity Holdings as on 31/03/2026"], [],
        ["Company Name", "ISIN", "MarketCap", "Sector", "Total Quantity", "Free Quantity",
         "Avg Trading Price", "LTP", "Invested Value", "Market Value", "Overall Gain/Loss"],
        ["TEST A LTD", A, "Large", "IT", 10, 10, 100.5, 120, 1005, 1200, 195],
        ["TEST C LTD", C, "Small", "FMCG", 7, 7, 20, 30, 140, 210, 70],
        ["Total", None, None, None, None, None, None, None, 1145, 1410, 265],
    ]  # fmt: skip
    icici = [
        ["Stock Symbol", "Company Name", "ISIN Code", "Qty", "Average Cost Price",
         "Current Market Price", "% Change over prev close", "Value At Cost",
         "Value At Market Price", "Realized Profit / Loss", "Unrealized Profit/Loss",
         "Unrealized Profit/Loss %"],
        ["TSTAAA", "TEST A LTD", A, 10, "100.50", "120.00", 0.5, "1,005.00", "1,200.00", 0,
         "195.00", "19.40"],
        ["TSTBBB", "TEST B LTD", B, 3, "50.00", "40.00", "-1", "150.00", "120.00", 0, "(30.00)",
         "(20.00)"],
    ]  # fmt: skip
    demat = [["ISIN", "Security Name", "Current Bal", "Free Bal", "Pledge Bal", "Rate", "Value"],
             [B, "TEST B LTD", 22, 22, 0, 40.64, 894.08]]  # fmt: skip
    usual = [["Scrip", "Quantity", "Buy Price", "Asset Class"], ["TESTA", 10, 100.5, "Equity"]]
    one, two = (A, "TESTA", "", D(15), D("100.5")), (B, "TESTB", "", D(3), D(50))
    named = [(A, "", "TEST A LIMITED", D(10), D("100.5")), (B, "", "TEST B LTD", D(3), D(50))]
    return [
        Sample("Zerodha Kite holdings", make.csv(kite),
               [("", "TESTA", "", D(10), D("100.5")), ("", "TESTB", "", D(3), D(50))]),
        Sample("Zerodha Console holdings", make.xlsx({"Equity": console}), [one, two],
               as_of="2026-03-31"),
        Sample("Groww holdings", make.xlsx({"Sheet1": groww}), named, as_of="2026-03-31"),
        Sample("Groww mutual funds", make.csv(funds),
               [("", "", "Made Up Flexi Cap Fund Direct Growth", D(200), D(45))], account="123/45"),
        Sample("Upstox holdings", make.csv(upstox), [("", "TESTA", "", D(10), D("100.5"))]),
        Sample("Angel One holdings", make.xlsx({"Summary": [["Made up"]], "Equity": angel}),
               [(A, "", "TEST A LTD", D(10), D("100.5")), (C, "", "TEST C LTD", D(7), D(20))],
               totals=2, as_of="2026-03-31"),
        Sample("ICICI Direct holdings", make.csv(icici),
               [(A, "", "TEST A LTD", D(10), D("100.5")), named[1]]),
        Sample("CDSL holdings file", make.csv(demat), [(B, "", "TEST B LTD", D(22), None)]),
        Sample("Table of holdings", make.csv(usual, ";"),
               [("", "TESTA", "", D(10), D("100.5"))]),
    ]  # fmt: skip


def _demat() -> list[Sample]:
    header = [
        "ISIN",
        "Security",
        "Current Bal",
        "Frozen Bal",
        "Pledge Bal",
        "Pledge Setup Bal",
        "Free Bal",
        "Market Price",
        "Value",
    ]
    cdsl = [
        "CONSOLIDATED ACCOUNT STATEMENT\nStatement for the period from 01-03-2026 to 31-03-2026",
        "DP Name : MADE UP BROKING LTD  BO ID : 1200990000001234\n"
        "HOLDING STATEMENT AS ON 31-03-2026",
        [header, [A, "TEST A LIMITED", "10.000", "--", "--", "--", "10.000", "120.00", "1,200.00"],
         [B, "TEST B LTD", "3.000", "--", "1.000", "--", "2.000", "40.00", "120.00"],
         [C, "TEST C RIGHTS", "--", "--", "--", "--", "--", "0.00", "0.00"],
         ["Grand Total", "", "", "", "", "", "", "", "1,320.00"]],
        "MUTUAL FUND UNITS HELD AS ON 31-03-2026",
        [["Scheme Name", "ISIN", "Folio No.", "Closing Bal (Units)", "NAV",
          "Cumulative Amount Invested", "Valuation"],
         ["MU1-Made Up Liquid Fund - Direct Growth", F, "91012345", "50.000", "20.00", "900.00",
          "1,000.00"]],
    ]  # fmt: skip
    nsdl = [
        "NSDL Consolidated Account Statement\nHoldings as on 31-Mar-2026",
        "NSDL Demat Account\nMADE UP BROKER\nDP ID: IN300999 Client ID: 10001234\nEquity Shares",
        [["ISIN / Stock Symbol", "Company Name", "Face Value in Rs.", "No. of Shares",
          "Market Price in Rs.", "Value in Rs."],
         [f"{A} TESTA.NSE", "TEST A LIMITED", "10.00", "10", "120.00", "1,200.00"],
         ["Total", "", "", "", "", "1,200.00"]],
        "Mutual Fund Folios (F)",
        [["ISIN / UCC", "ISIN Description", "Folio No.", "No. of Units",
          "Average Cost Per Units Rs.", "Total Cost Rs.", "Current NAV per unit in Rs.",
          "Current Value in Rs."],
         [G, "Made Up Index Fund Direct Growth", "7001/12", "100.000", "15.0000", "1,500.00",
          "18.0000", "1,800.00"]],
    ]  # fmt: skip
    plain = (
        "NSDL\nDP ID: IN300999 Client ID: 10001234\nHOLDING STATEMENT AS ON 31-03-2026\n"
        f"{A} TEST A LIMITED 10.000 -- 10.000 120.00 1,200.00\n"
        f"{B} TEST B LTD 3.000 -- 3.000 40.00 999.00\n"
    )
    return [
        Sample("CDSL demat statement", make.pdf([cdsl]),
               [(A, "", "TEST A LIMITED", D(10), None), (B, "", "TEST B LTD", D(3), None),
                (F, "", "MU1-Made Up Liquid Fund - Direct Growth", D(50), D(18))],
               totals=1, left_out=1, as_of="2026-03-31"),
        Sample("NSDL equity shares", make.pdf([nsdl], password="MADEUP1234"),
               [(A, "TESTA", "TEST A LIMITED", D(10), None),
                (G, "", "Made Up Index Fund Direct Growth", D(100), D(15))],
               totals=1, as_of="2026-03-31"),
        Sample("Demat statement without table lines", make.pdf([[plain]]),
               [(A, "", "TEST A LIMITED", D(10), None)], left_out=1, account="IN30099910001234",
               as_of="2026-03-31"),
    ]  # fmt: skip


def _funds() -> list[Sample]:
    market = "Market Value on 31-Mar-2026: INR 1,200.00"
    day = "31-Mar-2026"
    detailed = f"""Consolidated Account Statement   CAMSCASWS
01-Apr-2025 To 31-Mar-2026
Made Up Mutual Fund
Folio No: 1234567 / 89   PAN: AAAAA0000A KYC: OK PAN: OK
MU12-Made Up Flexi Cap Fund - Direct Plan - Growth - ISIN: {F}(Advisor: DIRECT) Registrar : CAMS
Opening Unit Balance: 10.000
05-Apr-2025 Purchase - Systematic Instalment 999.95 20.000 49.9975 30.000
05-Apr-2025 *** Stamp Duty *** 0.05
10-Dec-2025 Redemption - less STT (550.00) (10.000) 55.0000 20.000
Closing Unit Balance: 20.000 NAV on 31-Mar-2026: INR 60.0000 Total Cost Value: 950.00 {market}"""
    short = f"""Consolidated Account Summary   KFINTECH
As on 31-Mar-2026
1234567/89 {F} MU12-Made Up Flexi Cap - Direct Growth 950.000 20.000 {day} 60.0000 1,200.00 CAMS
7654321 {G} MU13-Made Up Index - Direct Growth 1,500.000 100.000 {day} 18.0000 1,800.00 KFINTECH
Total 2,450.000 3,000.00"""
    return [
        Sample("CAMS and KFintech statement, with transactions",
               make.pdf([[detailed]], password="Made-up-9"),
               [(F, "", "Made Up Flexi Cap Fund - Direct Plan - Growth", D(20), D("47.5"))],
               [("buy", F, D(20), D("49.9975"), "2025-04-05T00:00:00"),
                ("sell", F, D(10), D(55), "2025-12-10T00:00:00")],
               totals=1, left_out=1, account="1234567 / 89", as_of="2026-03-31"),
        Sample("CAMS and KFintech statement, summary", make.pdf([[short]]),
               [(F, "", "Made Up Flexi Cap - Direct Growth", D(20), D("47.5")),
                (G, "", "Made Up Index - Direct Growth", D(100), D(15))],
               totals=2, as_of="2026-03-31"),
    ]  # fmt: skip


def _trades() -> list[Sample]:
    zerodha = (
        "symbol,isin,trade_date,exchange,segment,series,trade_type,auction,quantity,price,trade_id,"
        "order_id,order_execution_time\n"
        f"TESTA,{A},2025-07-23,NSE,EQ,EQ,buy,false,50.000000,530.000000,T1,O1,2025-07-23T12:20:42\n"
        f"TESTA,{A},2025-07-23,NSE,EQ,EQ,buy,false,5.000000,530.000000,T2,O1,2025-07-23T12:20:42\n"
        f"TESTA,{A},2025-07-23,NSE,EQ,EQ,buy,false,5.000000,530.000000,T2,O1,2025-07-23T12:20:42\n"
        f"TESTB,{B},2025-08-05,BSE,EQ,EQ,sell,false,7.000000,45.500000,T3,O2,2025-08-05T10:00:01\n"
    ).encode()
    groww = [
        ["Name", "Made Up Person"], ["Unique Client Code", "0000"], [],
        ["Order history for stocks from 01-07-2025 to 31-07-2025"], [],
        ["Stock name", "Symbol", "ISIN", "Type", "Quantity", "Value", "Exchange",
         "Exchange Order Id", "Execution date and time", "Order status"],
        ["Test A Ltd", "TESTA", A, "BUY", 10, 15000, "NSE", "13001", "01-07-2025 10:15 AM",
         "Executed"],
        ["Test B Ltd", "TESTB", B, "SELL", 4, 200, "BSE", "13002", "02-07-2025 03:05 PM",
         "Executed"],
        ["Test B Ltd", "TESTB", B, "SELL", 4, 200, "BSE", "13003", "02-07-2025 03:06 PM",
         "Cancelled"],
    ]  # fmt: skip
    upstox = [
        ["Company", "Scrip Code", "Segment", "Instrument Type", "Expiry", "Strike Price", "Side",
         "Quantity", "Price", "Trade Num", "Trade Time", "Date"],
        ["TESTA", A, "EQ", "", "", "", "Buy", 5, "2,450.00", "543210", "09:32:15", "15-07-2025"],
        ["TESTOPT", "11", "FO", "European Call", "31-07-2025", "100", "Sell", 50, "3.5", "543211",
         "10:00:00", "16-07-2025"],
    ]  # fmt: skip
    angel = [
        ["Scrip/Contract", "Segment", "Buy/Sell", "Quantity", "Buy Price", "Sell Price", "Order ID",
         "Date"],
        ["TESTA", "CAPITAL", "Buy", 5, "2450.00", "", "123", "15/07/25 09:32"],
        ["TESTB", "CAPITAL", "Sell", 6, "", "51.25", "124", "16/07/25 14:05"],
    ]  # fmt: skip
    note = [
        "CONTRACT NOTE CUM TAX INVOICE\nTrade Date: 15-07-2025",
        [["Order No.", "Order Time", "Trade No.", "Trade Time", "Security / Contract description",
          "Buy(B) / Sell(S)", "Quantity", "Gross Rate / Trade Price Per Unit (Rs.)"],
         ["1001", "10:00:00", "2001", "10:00:01", f"TEST A LTD - {A}", "B", "5", "2450.00"],
         ["1002", "11:00:00", "2002", "11:00:01", f"TEST B LTD - {B}", "S", "6", "51.25"]],
    ]  # fmt: skip
    usual = [
        ["Trade Date", "Ticker", "Action", "Qty", "Rate"],
        ["3 Apr 2025", "TESTA", "BUY", 4, 99],
    ]
    return [
        Sample("Zerodha tradebook", zerodha, trades=[
            ("buy", A, D(50), D(530), "2025-07-23T12:20:42"),
            ("buy", A, D(5), D(530), "2025-07-23T12:20:42"),
            ("sell", B, D(7), D("45.5"), "2025-08-05T10:00:01"),
        ], left_out=1),
        Sample("Groww order history", make.xlsx({"Sheet1": groww}), trades=[
            ("buy", A, D(10), D(1500), "2025-07-01T10:15:00"),
            ("sell", B, D(4), D(50), "2025-07-02T15:05:00"),
        ], left_out=1),
        Sample("Upstox tradebook", make.csv(upstox), trades=[
            ("buy", A, D(5), D(2450), "2025-07-15T09:32:15"),
            ("sell", "TESTOPT", D(50), D("3.5"), "2025-07-16T10:00:00"),
        ]),
        Sample("Angel One tradebook", make.csv(angel), trades=[
            ("buy", "TESTA", D(5), D(2450), "2025-07-15T09:32:00"),
            ("sell", "TESTB", D(6), D("51.25"), "2025-07-16T14:05:00"),
        ]),
        Sample("Contract note", make.pdf([note]), trades=[
            ("buy", A, D(5), D(2450), "2025-07-15T10:00:01"),
            ("sell", B, D(6), D("51.25"), "2025-07-15T11:00:01"),
        ]),
        Sample("Table of trades", make.csv(usual), trades=[
            ("buy", "TESTA", D(4), D(99), "2025-04-03T00:00:00"),
        ]),
    ]  # fmt: skip


SAMPLES = [*_holdings(), *_demat(), *_funds(), *_trades()]
PASSWORDS = {
    "NSDL equity shares": "MADEUP1234",
    "CAMS and KFintech statement, with transactions": "Made-up-9",
}
