"""Stand-ins for two Finbuzz tools: a pure calculation and a side effect needing approval."""

import json
import math
import os

from langchain_core.tools import tool

LEDGER = os.environ.get("E3_LEDGER", "orders.jsonl")


@tool
def position_size(account: float, risk_pct: float, entry: float, stop: float) -> dict:
    """Shares to buy so that a stop-out loses `risk_pct` percent of `account`."""
    risk_per_share = entry - stop
    if risk_per_share <= 0:
        raise ValueError("stop must be below entry")
    shares = math.floor(account * risk_pct / 100 / risk_per_share)
    return {"shares": shares, "risk_amount": round(shares * risk_per_share, 2)}


@tool
def place_paper_order(symbol: str, shares: int) -> str:
    """Record a paper order. Needs human approval before it runs."""
    with open(LEDGER, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"symbol": symbol, "shares": shares}) + "\n")
    return f"paper order recorded: {shares} {symbol}"
