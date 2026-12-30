"""The original screeners, run as their own instructions say, on input prepared here.

Nothing of Finbuzz's screens is used, so a mistake in how they prepare prices shows as a
difference. Used by test_screens_originals.py on made-up shares and by
experiments/e11_originals/compare.py on saved real prices.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date

from finbuzz import upstream

Day = tuple[date, float, float, float, float, float]
"""Day, open, high, low, close, volume, as the exchange printed them."""
Prices = Mapping[str, Sequence[Day]]
FMP = "https://financialmodelingprep.com"
FILES = upstream.IN


def corrected(rows: Sequence[Day], splits: Sequence[tuple[date, float]]) -> list[Day]:
    """Prices before a split divided by its factor, volumes multiplied."""
    made = []
    for day, *prices, volume in rows:
        by = 1.0
        for on, factor in splits:
            if day < on:
                by *= factor
        made.append((day, *(p / by for p in prices), volume * by))
    return made


def _json(rows: Sequence[Day], volumes: float = 1.0) -> list[dict]:
    names = ("open", "high", "low", "close", "volume")
    return [
        {"date": day.isoformat(), **dict(zip(names, (o, h, lo, c, v * volumes), strict=True))}
        for day, o, h, lo, c, v in rows
    ]


def _run(skill: str, script: str, args: list, files: dict | None = None, replies=None,
         begin=None) -> dict[str, bytes]:  # fmt: skip
    given = {name: json.dumps(held).encode() for name, held in (files or {}).items()}
    ran = upstream.run(skill, script, [str(a) for a in args], given, replies, timeout=600,
                       begin=begin)  # fmt: skip
    if ran.code:
        raise RuntimeError(f"{script} ended with {ran.code}: {ran.reason} {ran.stderr[-400:]}")
    if ran.unanswered:
        raise RuntimeError(f"{script} asked for more: {ran.unanswered}")
    return {name.rsplit("/", 1)[-1]: held for name, held in ran.files.items()}


def _report(made: dict[str, bytes], starts: str) -> dict:
    [name] = [n for n in made if n.startswith(starts) and n.endswith(".json")]
    return json.loads(made[name])


def burst(prices: Prices, day: date | None, floors: tuple | None = None) -> dict[str, dict]:
    """`floors`: price, shares on the day, move in money. None: those of the original."""
    more = [] if floors is None else [
        "--min-price", floors[0], "--min-volume", floors[1], "--dollar-threshold", floors[2]
    ]  # fmt: skip
    asked = [] if day is None else ["--as-of", day.isoformat()]
    made = _run("stockbee-momentum-burst-screener", "screen_momentum_burst.py",
                ["--prices-json", f"{FILES}/p.json", *asked, *more, "--output-dir", "."],
                {"p.json": {s: _json(r) for s, r in prices.items()}})  # fmt: skip
    return {c["symbol"]: c for c in _report(made, "stockbee_momentum_burst")["candidates"]}


def hammer(prices: Prices, floors: tuple | None = None) -> dict[str, dict]:
    """`floors`: price, shares on the day, money traded a day."""
    more = [] if floors is None else [
        "--min-price", floors[0], "--min-volume", floors[1], "--min-avg-dollar-volume", floors[2]
    ]  # fmt: skip
    made = _run("stockbee-exhaustion-hammer-screener", "screen_exhaustion_hammer.py",
                ["--prices-json", f"{FILES}/p.json", *more, "--output-dir", "."],
                {"p.json": {s: _json(r) for s, r in prices.items()}})  # fmt: skip
    return {c["symbol"]: c for c in _report(made, "stockbee_exhaustion_hammer")["candidates"]}


def strength(prices: Prices, index: Sequence[Day], day: date, method: str = "weighted") -> dict:
    """The ranking by symbol."""
    snapshot = {
        "schema_version": 1, "as_of": day.isoformat(), "benchmark": "SPY",
        "price_basis": "split_adjusted", "data_source": "a file",
        "universe": {"name": "custom", "symbols": sorted(prices),
                     "membership_as_of": day.isoformat(),
                     "point_in_time": False, "complete": True, "selection_notes": []},
        "prices": {**{s: _json(r) for s, r in prices.items()}, "SPY": _json(index)},
        "fetch_errors": [], "provenance": {},
    }  # fmt: skip
    made = _run("relative-strength-ranker", "rank_rs.py",
                ["--input", f"{FILES}/s.json", "--method", method, "--output-dir", "."],
                {"s.json": snapshot})  # fmt: skip
    return {r["symbol"]: r for r in _report(made, "rs_ranking")["ranking"]}


def pivot(prices: Prices, events: Sequence[dict]) -> dict[tuple[str, str], dict]:
    made = _run("stockbee-episodic-pivot-analyzer", "analyze_ep.py",
                ["--events-json", f"{FILES}/e.json", "--prices-json", f"{FILES}/p.json",
                 "--output-dir", "."],
                {"e.json": list(events), "p.json": {s: _json(r) for s, r in prices.items()}},
                replies=[])  # fmt: skip
    held = _report(made, "stockbee_episodic_pivot")["results"]
    return {(r["symbol"], r["event_date"]): r for r in held}


def study(prices: Prices, first: date, last: date, floors: tuple | None = None) -> dict:
    """Every big move with what came after it, by share, day and direction."""
    more = [] if floors is None else ["--min-price", floors[0], "--min-dollar-volume", floors[1]]
    files = {"p.json": {s: _json(r) for s, r in prices.items()}}
    skill, script, state = "stockbee-20pct-study", "run_20pct_study.py", "s.jsonl"
    end = ["--prices-json", f"{FILES}/p.json", "--state-file", state, "--output-dir", "."]
    made = _run(skill, script, ["backfill", "--from", first, "--to", last, "--include-down-movers",
                                *more, *end], files)  # fmt: skip
    if not made.get(state):
        return {}
    made = _run(skill, script, ["update-outcomes", *end], files, begin={state: made[state]})
    held = _report(made, "stockbee_20pct_outcome_update")["records"]
    return {(r["symbol"], r["event_date"], r["direction"]): r for r in held}


def _answers(name: str, rows: Sequence[Day]) -> list[dict]:
    """What the American data service answers for one share."""
    year, last50 = rows[-252:], rows[-50:]
    quote = {"symbol": name, "name": name, "price": rows[-1][4], "volume": rows[-1][5],
             "avgVolume": sum(r[5] for r in last50) / len(last50),
             "yearHigh": max(r[2] for r in year), "yearLow": min(r[3] for r in year)}  # fmt: skip
    return [
        {"url": f"{FMP}/stable/quote", "params": {"symbol": name}, "body": [quote]},
        {"url": f"{FMP}/stable/historical-price-eod/full", "params": {"symbol": name},
         "body": [{"symbol": name, **r} for r in reversed(_json(rows))]},
    ]  # fmt: skip


def contraction(prices: Prices, index: Sequence[Day]) -> dict[str, dict]:
    asked = sorted(prices)
    made = _run("vcp-screener", "screen_vcp.py",
                ["--universe", *asked, "--max-candidates", len(asked), "--top", len(asked),
                 "--output-dir", "."],
                replies=[a for s, r in [("SPY", index), *prices.items()] for a in _answers(s, r)],
                )  # fmt: skip
    return {r["symbol"]: r for r in _report(made, "vcp_screener")["results"]}


def canslim(prices: Prices, index: Sequence[Day], fear: float, results: Mapping[str, dict],
            owners: Mapping[str, tuple[int, float]]) -> dict[str, dict]:  # fmt: skip
    """`results`: for each share `quarter` and `annual`, newest first, as the service gives them."""
    asked = sorted(prices)
    replies = [*_answers("^GSPC", index),
               {"url": f"{FMP}/stable/quote", "params": {"symbol": "^VIX"},
                "body": [{"symbol": "^VIX", "price": fear}]}]  # fmt: skip
    for s in asked:
        replies += _answers(s, prices[s])
        only = {"symbol": s}
        held, percent = owners[s]
        replies += [
            {"url": f"{FMP}/stable/profile", "params": only,
             "body": [{"symbol": s, "companyName": s, "sector": "Made up", "mktCap": 1e9}]},
            {"url": f"{FMP}/stable/institutional-ownership/symbol-positions-summary",
             "params": only,
             "body": [{"investorsHolding": held, "ownershipPercent": percent}]},
            {"url": f"{FMP}/stable/institutional-ownership/extract-analytics/holder",
             "params": only, "body": []},
            *({"url": f"{FMP}/stable/income-statement", "params": {**only, "period": p},
               "body": results[s][p]} for p in ("quarter", "annual")),
        ]  # fmt: skip
    made = _run("canslim-screener", "screen_canslim.py",
                ["--universe", *asked, "--max-candidates", len(asked), "--top", len(asked),
                 "--output-dir", "."], replies=replies)  # fmt: skip
    return {r["symbol"]: r for r in _report(made, "canslim_screener")["results"]}


def parabolic(prices: Prices, day: date, mode: str = "safe_largecap", parts: float = 1) -> dict:
    """`parts`: shares traded are divided by it, for a floor in another currency."""
    given = [{"ticker": s, "bars": _json(list(reversed(r)), 1 / parts), "quote": {}, "profile": {}}
             for s, r in prices.items()]  # fmt: skip
    made = _run("parabolic-short-trade-planner", "screen_parabolic.py",
                ["--dry-run", "--fixture", f"{FILES}/b.json", "--mode", mode, "--as-of",
                 day.isoformat(), "--top", len(given), "--output-dir", "."],
                {"b.json": {"symbols": given}})  # fmt: skip
    return {c["ticker"]: c for c in _report(made, "parabolic_short")["candidates"]}


def finviz(filters: Sequence[str]) -> str:
    """The address the original opens for these filters."""
    ran = upstream.run("finviz-screener", "open_finviz_screener.py",
                       ["--filters", ",".join(filters), "--url-only"])  # fmt: skip
    if ran.code:
        raise RuntimeError(ran.stderr[-300:])
    return ran.stdout.strip()
