"""Finbuzz's answer and the original's own report, share by share and figure by figure."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping

Row = Mapping[str, object]


def table(payload: dict, title: str) -> list[dict]:
    """The rows of one table, each as column and value."""
    held = next((t for t in payload["tables"] if t["title"] == title), None)
    return (
        [] if held is None else [dict(zip(held["columns"], r, strict=True)) for r in held["rows"]]
    )


def same(a: object, b: object, room: float = 0.0) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(a - b) <= room + 1e-9
    return a == b


def differences(
    direct: Mapping[str, dict], rows: list[dict], columns: Mapping[str, Callable[[dict], object]],
    room: float = 0.0, key: Callable[[Row], object] = lambda r: r["Share"],
) -> list[tuple]:  # fmt: skip
    """(share, column, the original's, Finbuzz's) for each figure that is not the same."""
    ours = {key(r): r for r in rows}
    made: list[tuple] = [(s, "in the list", s in direct, s in ours)
                         for s in sorted({*direct} ^ {*ours}, key=str)]  # fmt: skip
    for share in sorted({*direct} & {*ours}, key=str):
        for column, read in columns.items():
            theirs, our = read(direct[share]), ours[share][column]
            if not same(theirs, our, room):
                made.append((share, column, theirs, our))
    return made


def plain(text: object) -> object:
    return text.replace("_", " ").lower() if isinstance(text, str) else text


def two(value: object) -> object:
    return round(value, 2) if isinstance(value, float) else value


_BOTH = {
    "State": lambda r: plain(r["state"]), "Grade": lambda r: r["rating"],
    "Score": lambda r: r["setup_score"], "Close": lambda r: r["close"],
    "Stop": lambda r: r["stop_reference"], "Loss to the stop %": lambda r: r["risk_pct_to_stop"],
    "Weak points": lambda r: ", ".join(map(plain, r["soft_failure_tags"])),
    "Volume on 20 days x": lambda r: r["volume_ratio_20d"],
}  # fmt: skip
BURST = {
    **_BOTH, "Trigger": lambda r: plain(r["primary_trigger"]),
    "Rise %": lambda r: r["day_gain_pct"], "Quiet days before": lambda r: r["prior_base_days"],
}  # fmt: skip
HAMMER = {
    **_BOTH, "Below the high %": lambda r: r["pullback_pct_from_high"],
    "Days since the high": lambda r: r["days_since_recent_high"],
    "Lower wick % of the day": lambda r: r["lower_wick_pct_of_range"],
}  # fmt: skip
STRENGTH = {
    "Rank": lambda r: r["rank"], "Close": lambda r: r["close"],
    "Stronger than % of the list": lambda r: two(r["rs_percentile"]),
    "Weighted rise %": lambda r: two(r["weighted_return_pct"]),
    "Points above the index": lambda r: two(r["weighted_excess_pp"]),
    "Above its 200 days": lambda r: r["diagnostics"]["above_sma200"],
    "Below its best close of a year %": lambda r: two(r["diagnostics"]["pct_below_52w_high_close"]),
}  # fmt: skip
CONTRACTION = {
    "Score": lambda r: r["composite_score"], "Grade": lambda r: r["rating"],
    "Valid pattern": lambda r: r["valid_vcp"], "State": lambda r: plain(r["execution_state"]),
    "Contractions": lambda r: len(r["vcp_pattern"].get("contractions") or []),
    "Pivot": lambda r: r["vcp_pattern"].get("pivot_price"),
    "From the pivot %": lambda r: r["distance_from_pivot_pct"],
}  # fmt: skip
CANSLIM = {
    "Score": lambda r: r["composite_score"], "Grade": lambda r: r["rating"],
    **{name: lambda r, p=part: r[f"{p}_component"]["score"] for name, part in (
        ("Quarter", "c"), ("Years", "a"), ("New high", "n"), ("Demand", "s"), ("Leader", "l"),
        ("Institutions", "i"))},
}  # fmt: skip
PARABOLIC = {
    "Grade": lambda r: r["rank"], "Points": lambda r: two(r["score"]),
    "Close": lambda r: two(r["metrics"]["close"]),
    "Rise in 5 days %": lambda r: two(r["metrics"]["return_5d_pct"]),
    "Above the 20-day average %": lambda r: two(r["metrics"]["ext_20dma_pct"]),
    "The same in daily ranges": lambda r: two(r["metrics"]["ext_20dma_atr"]),
    "First target": lambda r: two(r["key_levels"]["dma_10"]),
    "Second target": lambda r: two(r["key_levels"]["dma_20"]),
}  # fmt: skip
PIVOT = {
    "Grade": lambda r: r["rating"], "Score": lambda r: r["composite_score"],
    "Gap": lambda r: r["gap_pct"], "Move": lambda r: r["day_gain_pct"],
    "Volume, times": lambda r: r["volume_ratio_50"], "Close": lambda r: r["close"],
    "Low, the stop": lambda r: r["low"], "Risk to it": lambda r: r["risk_pct_to_low"],
}  # fmt: skip

GROUPS = "Groups of the original, every day above the limit counted"


def _after(record: dict) -> float | None:
    held = record["outcomes"]["5d"]
    return two(held["close_return_pct"]) if held["status"] == "MATURED" else None


STUDY = {
    "In five days": lambda r: round(r["price_snapshot"]["return_pct"], 1),
    "Close": lambda r: r["price_snapshot"]["close"], "5 days later": _after,
}  # fmt: skip


def fitting(direct: Mapping[str, dict]) -> dict[str, dict]:
    return {s: r for s, r in direct.items() if r["state"] != "REJECTED"}


def reasons(direct: Mapping[str, dict]) -> dict[str, int]:
    """How often each reason was given against a share."""
    return dict(Counter(plain(x) for r in direct.values() for x in r["reject_reasons"]))


def told(payload: dict) -> dict[str, int]:
    return {r["Reason"]: r["Shares"] for r in table(payload, "Why the others do not fit")}
