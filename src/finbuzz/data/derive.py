"""Figures that follow from others of the same report, when the source does not give them itself."""

from __future__ import annotations

from collections.abc import Callable

# Name -> what it needs, and the sum. Capital spending comes as a negative or a positive number.
SUMS: dict[str, tuple[tuple[str, ...], Callable[..., float]]] = {
    "free_cash_flow": (("operating_cash_flow", "capex"), lambda cash, spent: cash - abs(spent)),
    "eps": (("net_profit", "shares"), lambda profit, shares: profit / shares),
    "book_value": (("equity", "shares"), lambda equity, shares: equity / shares),
    "net_debt": (("total_debt", "cash"), lambda debt, cash: debt - cash),
}


def derived(rows: list[dict]) -> list[dict]:
    """Each is known on the day the last of its parts was known."""
    periods: dict[tuple, dict[str, dict]] = {}
    for row in rows:
        periods.setdefault((row["period_end"], row["period"]), {})[row["name"]] = row
    # The number of shares is often given only for one day, not for a period.
    points = {end: held["shares"] for (end, _), held in periods.items() if "shares" in held}
    made = []
    for (end, period), held in periods.items():
        if period == "point":
            continue
        parts = {"shares": points[end], **held} if end in points else held
        for name, (needs, add_up) in SUMS.items():
            if name in held or not all(n in parts for n in needs):
                continue
            used = [parts[n] for n in needs]
            if "shares" in needs and not used[-1]["value"]:
                continue
            money = [u["unit"] for u, n in zip(used, needs, strict=True) if n != "shares"]
            if len(set(money)) > 1:
                continue
            made.append(
                {
                    "name": name, "period_end": end, "period": period,
                    "value": add_up(*(u["value"] for u in used)),
                    "unit": money[0],
                    "known_on": max(u["known_on"] for u in used),
                    "known_on_guessed": any(u["known_on_guessed"] for u in used),
                    "received_at": max(u["received_at"] for u in used),
                }
            )  # fmt: skip
    return made
