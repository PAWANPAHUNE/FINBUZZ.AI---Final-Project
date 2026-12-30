"""How Finbuzz writes a symbol and how each source writes it."""

from __future__ import annotations

import re

from finbuzz.data.found import not_there

SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9&.\-]{0,29}$")

# Finbuzz name -> (title, Yahoo's name, market)
INDICES: dict[str, tuple[str, str, str]] = {
    "NIFTY50": ("Nifty 50", "^NSEI", "IN"),
    "NIFTYBANK": ("Nifty Bank", "^NSEBANK", "IN"),
    "SENSEX": ("BSE Sensex", "^BSESN", "IN"),
    "INDIAVIX": ("India VIX", "^INDIAVIX", "IN"),
    "NIFTYNEXT50": ("Nifty Next 50", "^NSMIDCP", "IN"),
    "NIFTY500": ("Nifty 500", "^CRSLDX", "IN"),
    "NIFTYMIDCAP150": ("Nifty Midcap 150", "NIFTYMIDCAP150.NS", "IN"),
    "NIFTYMIDCAP100": ("Nifty Midcap 100", "NIFTY_MIDCAP_100.NS", "IN"),
    "NIFTYIT": ("Nifty IT", "^CNXIT", "IN"),
    "NIFTYAUTO": ("Nifty Auto", "^CNXAUTO", "IN"),
    "NIFTYPHARMA": ("Nifty Pharma", "^CNXPHARMA", "IN"),
    "NIFTYFMCG": ("Nifty FMCG", "^CNXFMCG", "IN"),
    "NIFTYMETAL": ("Nifty Metal", "^CNXMETAL", "IN"),
    "NIFTYREALTY": ("Nifty Realty", "^CNXREALTY", "IN"),
    "NIFTYPSUBANK": ("Nifty PSU Bank", "^CNXPSUBANK", "IN"),
    "NIFTYENERGY": ("Nifty Energy", "^CNXENERGY", "IN"),
    "NIFTYMEDIA": ("Nifty Media", "^CNXMEDIA", "IN"),
    "NIFTYINFRA": ("Nifty Infrastructure", "^CNXINFRA", "IN"),
    "SP500": ("S&P 500", "^GSPC", "US"),
    "NASDAQ100": ("Nasdaq 100", "^NDX", "US"),
    "DOW30": ("Dow Jones Industrial Average", "^DJI", "US"),
    "RUSSELL2000": ("Russell 2000", "^RUT", "US"),
    "VIX": ("VIX", "^VIX", "US"),
}
# World prices that trade as futures or indices.
GLOBAL: dict[str, tuple[str, str]] = {
    "GOLD": ("Gold future, New York", "GC=F"),
    "SILVER": ("Silver future, New York", "SI=F"),
    "CRUDE": ("Crude oil future (WTI)", "CL=F"),
    "BRENT": ("Crude oil future (Brent)", "BZ=F"),
    "COPPER": ("Copper future, New York", "HG=F"),
    "NATGAS": ("Natural gas future, New York", "NG=F"),
    "DXY": ("US dollar index", "DX-Y.NYB"),
    "NIKKEI225": ("Nikkei 225", "^N225"),
    "HANGSENG": ("Hang Seng", "^HSI"),
    "SHANGHAI": ("Shanghai Composite", "000001.SS"),
    "FTSE100": ("FTSE 100", "^FTSE"),
    "DAX": ("DAX", "^GDAXI"),
}
WORLD_INDICES = {
    "NIKKEI225": "JPY", "HANGSENG": "HKD", "SHANGHAI": "CNY", "FTSE100": "GBP", "DAX": "EUR",
}  # fmt: skip
"""The ones above that are indices, each with its own money. The others are US dollar futures."""
# Other names people use for the same thing.
ALIASES = {
    "NIFTY": "NIFTY50", "BANKNIFTY": "NIFTYBANK", "FINNIFTY": "NIFTYFINSERV",
    "NIFTYFINANCIALSERVICES": "NIFTYFINSERV", "NIFTYMIDCAPSELECT": "NIFTYMIDSELECT",
    "NIFTYINFRASTRUCTURE": "NIFTYINFRA", "MIDCPNIFTY": "NIFTYMIDSELECT", "CNXIT": "NIFTYIT",
    "SPX": "SP500", "NDX": "NASDAQ100",
}  # fmt: skip
FROM_YAHOO = {
    **{yahoo: (market, ours) for ours, (_, yahoo, market) in INDICES.items()},
    **{yahoo: ("GLOBAL", ours) for ours, (_, yahoo) in GLOBAL.items()},
}


def clean(symbol: str) -> str:
    """INFY from ' infy ', NIFTY50 from 'Nifty 50'. Raises when it cannot be a symbol."""
    made = re.sub(r"\s+", "", symbol).upper().removesuffix(".NS")
    if not SYMBOL.match(made):
        raise not_there(f"{symbol[:40]!r} is not a symbol")
    return ALIASES.get(made, made)


def yahoo(symbol: str, market: str) -> str:
    if symbol in INDICES and INDICES[symbol][2] == market:
        return INDICES[symbol][1]
    if market == "GLOBAL":
        if symbol not in GLOBAL:
            raise not_there(f"{symbol} is not a world price we know")
        return GLOBAL[symbol][1]
    if market == "IN":
        return symbol if symbol.endswith(".BO") else f"{symbol}.NS"
    if market == "US":
        return symbol.replace(".", "-")
    return f"{symbol}=X" if market == "FX" else symbol
