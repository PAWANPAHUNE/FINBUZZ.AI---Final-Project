"""Ready sets of filter rules, after the recipes of the original.

The original counts in dollars and in shares traded a day. In India its sizes are taken at about
₹85 a dollar and rounded, and a floor of shares became one of money, because ₹10 and ₹10,000
shares cannot have the same floor. These floors are our choice and were not tested.
"""

from __future__ import annotations

from dataclasses import dataclass

SMALL, MIDDLE, LARGE = "small", "middle", "large"
# Market value in crore of the currency: 0.3, 2 and 10 billion dollars. An upper end of 2 billion.
SIZE = {
    "IN": {SMALL: 2500, MIDDLE: 17000, LARGE: 85000}, "US": {SMALL: 30, MIDDLE: 200, LARGE: 1000},
}  # fmt: skip
TRADED = {
    "IN": "money traded a day above {crore}",
    "US": "shares traded on a usual day above {shares}",
}


@dataclass(frozen=True)
class Ready:
    original: str
    filters: str
    size: str
    lines: tuple[str, ...]
    traded: tuple[int, int] | None = None
    """Least traded a day: crore rupees in India, shares in the United States."""
    below: str = ""

    def rules(self, market: str) -> str:
        size = SIZE[market]
        made = [f"market value above {size[self.size]}"]
        if self.below:
            made = [f"market value from {size[self.size]} to {size[self.below]}"]
        if self.traded:
            crore, shares = self.traded
            made.append(TRADED[market].format(crore=crore, shares=shares))
        return "\n".join([*made, *self.lines])


SETS = {
    "high dividend": Ready(
        "High Dividend Value", "cap_midover,fa_div_o3,fa_pe_u20,fa_pb_u2,fa_roe_o10,geo_usa",
        MIDDLE, ("dividend yield above 3", "price on profit below 20",
                 "price on book value below 2", "return on equity above 10")),
    "small and growing": Ready(
        "Small-Cap Growth", "cap_small,fa_epsqoq_o25,fa_salesqoq_o15,fa_roe_o15,sh_avgvol_o200",
        SMALL, ("growth of profit for a share in a quarter above 25",
                "growth of sales in a quarter above 15", "return on equity above 15"),
        (5, 200_000), below=MIDDLE),
    "large and oversold": Ready(
        "Oversold Large-Cap",
        "cap_largeover,ta_rsi_os30,ta_sma200_pa,fa_pe_profitable,sh_avgvol_o500",
        LARGE, ("rsi below 30", "above the average of 200 days above 0",
                "price on profit above 0"), (10, 500_000)),
    "near a breakout": Ready(
        "Breakout Candidates",
        "cap_midover,ta_highlow52w_b0to5h,sh_relvol_o1.5,ta_sma50_pa,sh_avgvol_o300",
        MIDDLE, ("below the high of a year at most 5", "volume against its usual above 1.5",
                 "above the average of 50 days above 0"), (7, 300_000)),
    "growing dividend": Ready(
        "Dividend Growth",
        "fa_div_o2,fa_divgrowth_3yo10,fa_payoutratio_u60,fa_roe_o15,cap_midover,geo_usa",
        MIDDLE, ("dividend yield above 2", "growth of the dividend in three years above 10",
                 "part of the profit paid out below 60", "return on equity above 15")),
    "deep value": Ready(
        "Deep Value",
        "fa_pb_u1,fa_pe_u10,fa_curratio_o1.5,fa_netmargin_pos,sh_avgvol_o100,cap_smallover",
        SMALL, ("price on book value below 1", "price on profit below 10",
                "current ratio above 1.5", "net margin above 0"), (2, 100_000)),
    "leaders": Ready(
        "Momentum Leaders",
        "ta_perf_13wup,ta_perf_26wup,ta_sma50_pa,ta_sma200_pa,sh_relvol_o1,cap_midover",
        MIDDLE, ("rise in three months above 0", "rise in half a year above 0",
                 "above the average of 50 days above 0", "above the average of 200 days above 0",
                 "volume against its usual above 1")),
    "fallen and large": Ready(
        "Fallen Angels",
        "cap_largeover,ta_highlow52w_b20h,ta_rsi_os40,fa_pe_profitable,sh_avgvol_o500",
        LARGE, ("below the high of a year above 20", "rsi below 40", "price on profit above 0"),
        (10, 500_000)),
    "cheap on ebitda": Ready(
        "Low EV/EBITDA Value", "fa_evebitda_u10,fa_evebitda_profitable,cap_midover,fa_roe_o10",
        MIDDLE, ("whole value on ebitda below 10", "whole value on ebitda above 0",
                 "return on equity above 10")),
}  # fmt: skip
NOT_POSSIBLE = {
    "Insider Buying": "the exchanges publish these deals, no program may fetch them there, and no "
                      "other free source has them for a whole list",
    "Short Squeeze Candidates": "the exchanges publish what was sold short in a day, not how many "
                                "shares are still short",
    "AI Theme": "nobody sorts Indian shares into these themes for free",
    "AI Cloud + Compute Sub-themes": "nobody sorts Indian shares into these themes for free",
    "Earnings Positive Surprise": "no free source has the forecasts of analysts for India",
    "Near All-Time High": "only a year of prices is loaded for a list, and old prices of the free "
                          "source have faults",
}  # fmt: skip
CHOICE = (
    "The floors for size and trading in this ready set are our choice, taken from the dollars of "
    "the original at about ₹85, and were not tested."
)
