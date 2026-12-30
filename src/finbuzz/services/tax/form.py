"""What the tax page asks for."""

from __future__ import annotations

from decimal import Decimal
from typing import Self
from uuid import UUID

from pydantic import Field, model_validator

from finbuzz.services.kit import Given
from finbuzz.services.risk.common import Percent
from finbuzz.services.rows import Money, lines, rows_of
from finbuzz.services.tax.person import resident_field, top_rate_field
from finbuzz.services.tax.trades import HAPPENINGS, KINDS, SECURITIES


class OldLoss(Given):
    year: str = Field(max_length=12, description="Financial year of the loss, such as 2023-24")
    short: Decimal = Field(Decimal(0), ge=0, le=Decimal("1e12"), description="Short-term loss left")
    long: Decimal = Field(Decimal(0), ge=0, le=Decimal("1e12"), description="Long-term loss left")


OLD_LOSSES = rows_of(OldLoss, "year", "short", "long")


class TaxInput(Given):
    file: UUID | None = Field(
        None, json_schema_extra={"widget": "file"}, description="Your broker's trade history from "
        "the first purchase on, uploaded under Files. Or paste the trades below"
    )  # fmt: skip
    trades: str = Field(
        "", max_length=1_900_000, json_schema_extra={"widget": "long"},
        description="Trades as text, one on each line, with symbol, date, side (buy or sell), "
        "quantity and price in the first line. Also used when there: charges, stt, account, "
        "held_from",
    )  # fmt: skip
    year: str = Field("", max_length=12, description="Financial year, such as 2025-26. Empty: now")
    securities: SECURITIES = lines(
        "What each symbol is, one on each line, as: GOLDBEES, gold_etf. Shares known to the data "
        f"can be left out. Kinds: {KINDS}. For a gold bond add bought_at_issue: yes or no"
    )  # fmt: skip
    happened: HAPPENINGS = lines(
        "What companies did, one on each line, as: bonus, ABC, 2024-06-03, new: 1, held: 1. Also "
        "split, rights, merger, demerger, buyback, repay (capital a REIT gave back), redeemed (a "
        "gold bond paid back; add kept_to_end: yes or no), move (to another account of yours)"
    )  # fmt: skip
    old_losses: OLD_LOSSES = lines(
        "Losses that your returns carry forward, one on each line: year, short-term, long-term, "
        "as: 2022-23, 40000, 0. Such a line stands for all losses of that year", 20
    )  # fmt: skip
    filed_in_time: bool | None = Field(
        None, description="Were the returns of years with a loss in these trades filed in time? "
        "Only then may the loss be used later. Not given: it is not used"
    )  # fmt: skip
    resident: bool | None = resident_field()
    dividends: Money | None = Field(
        None, description="Dividends of the year before tax, INR; 0 if there were none. Empty: "
        "what the price data knows of the shares in your trades counts"
    )  # fmt: skip
    taken_off: Money | None = Field(
        None, description="Tax that was already taken off (TDS), as in your Form 26AS, INR"
    )
    top_rate: Percent | None = top_rate_field()
    income: Money | None = Field(None, description="Your other income of the year, INR")

    @model_validator(mode="after")
    def _one_way(self) -> Self:
        if bool(self.file) == bool(self.trades):
            raise ValueError("choose a file or paste your trades, and empty the other box")
        return self


EXAMPLE = {
    "trades": "symbol,date,side,quantity,price\nINFY,2023-06-01,buy,100,1300\n"
              "INFY,2025-08-01,sell,60,1500\nTCS,2025-05-02,buy,10,3500\n"
              "TCS,2025-09-01,sell,10,3100",
    "year": "2025-26", "resident": True, "dividends": 0,
}  # fmt: skip
