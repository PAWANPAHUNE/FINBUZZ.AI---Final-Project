"""Every original screener beside Finbuzz's screen, on the same saved real prices.

    PYTHONPATH=src:. python experiments/e11_originals/compare.py <folder> <screen> [day ...]

`folder` holds prices.csv, actions.csv and members.csv (Yahoo, saved once, never in Git). Screens:
burst, hammer, strength, vcp, study, parabolic. The original runs three ways: with its own floors,
with ours, and through Finbuzz. No database and no request to the outside.
"""

from __future__ import annotations

import csv
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from finbuzz.data.contracts import Bar
from finbuzz.services.charts import short
from finbuzz.services.screens import stockbee, strength, study, vcp
from tests.app import originals_direct as direct
from tests.app import originals_side as side
from tests.app.fake_data import FakeData


class Desk:
    """What a screen asks of its context, without a database."""

    def __init__(self, data: FakeData) -> None:
        self.data = data

    def progress(self, text: str) -> None: ...

    def own(self, what: str) -> None: ...


def saved(folder: Path) -> tuple[dict, dict, list, list[str]]:
    """Prices as traded, splits, the index, and the members of today."""

    def rows(name: str) -> list[dict]:
        with (folder / name).open(encoding="utf-8", newline="") as f:
            return [r for r in csv.DictReader(f) if not r.get("replaced_at")]

    members = sorted(r["symbol"] for r in rows("members.csv")
                     if r["index_name"] == "NIFTY50" and not r["until"])  # fmt: skip
    prices: dict[str, list] = {}
    for r in rows("prices.csv"):
        if r["market"] == "IN" and (r["symbol"] in members or r["symbol"] == "NIFTY50"):
            values = (float(r[k] or 0) for k in ("open", "high", "low", "close", "volume"))
            prices.setdefault(r["symbol"], []).append((date.fromisoformat(r["day"]), *values))
    splits: dict[str, list] = {}
    for r in rows("actions.csv"):
        if r["market"] == "IN" and r["kind"] in ("split", "bonus"):
            splits.setdefault(r["symbol"], []).append(
                (date.fromisoformat(r["ex_day"]), float(r["value"])))  # fmt: skip
    index = sorted(prices.pop("NIFTY50"))
    return {s: traded(sorted(p)) for s, p in prices.items()}, splits, index, members


def traded(rows: list) -> list:
    """Without the days on which Yahoo only repeats the last close, with no share traded. The file
    was saved before Finbuzz's adapter left them out."""
    made: list = []
    for day, *prices, volume in rows:
        if volume or not made or {*prices} != {made[-1][4]}:
            made.append((day, *prices, volume))
    return made


def world(prices: dict, splits: dict, index: list, members: list[str], today: date) -> FakeData:
    fake = FakeData(today=today)
    for symbol, rows in {**prices, "NIFTY50": index}.items():
        fake.share(symbol, start=rows[0][0], closes=[1.0],
                   kind="index" if symbol == "NIFTY50" else "share")  # fmt: skip
        fake.bars_of(symbol, [
            Bar(day=d, open=o, high=h, low=lo, close=c, volume=v) for d, o, h, lo, c, v in rows
        ])  # fmt: skip
        for on, factor in splits.get(symbol, []):
            fake._act("split", symbol, on, factor, "IN")
    fake.index("NIFTY50", members, since=index[0][0])
    open_days = {r[0] for r in index} | {r[0] for p in prices.values() for r in p}
    day = index[0][0]
    while day <= index[-1][0]:
        if day.weekday() < 5 and day not in open_days:
            fake.holiday(day)
        day += timedelta(1)
    return fake


def show(name: str, held: list[tuple], shares: int, figures: int) -> None:
    print(f"  {name}: {shares} shares, {figures} figures compared, {len(held)} differ")
    for one in held[:12]:
        print("    ", *one)


def main() -> None:
    folder, screen = Path(sys.argv[1]), sys.argv[2]
    held = saved(folder)
    desk = Desk(world(*held, date(2026, 12, 25)))
    for day in map(date.fromisoformat, sys.argv[3:] or [held[2][-1][0].isoformat()]):
        beside(screen, day, desk, *held[:3])


def beside(screen: str, day: date, desk: Desk, prices: dict, splits: dict, index: list) -> None:
    known = {s: [x for x in splits.get(s, []) if x[0] <= day] for s in prices}
    cut = {s: direct.corrected([r for r in p if r[0] <= day], known[s]) for s, p in prices.items()}
    before = [r for r in index if r[0] <= day]
    given = {"index": "NIFTY50", "on": day}
    print(f"{screen} on {day}, {len(cut)} members")
    if screen in ("burst", "hammer"):
        title, columns = "Shares that fit, best grade first", side.BURST
        if screen == "burst":
            ours = stockbee.momentum_burst(desk, stockbee.StockbeeInput(**given, top=100))
            run = lambda floors: direct.burst(cut, day, floors)  # noqa: E731
        else:
            ours, columns = stockbee.exhaustion_hammer(
                desk, stockbee.StockbeeInput(**given, top=100)), side.HAMMER  # fmt: skip
            run = lambda floors: direct.hammer(cut, floors)  # noqa: E731
        payload = ours.model_dump(mode="json")
        rows = side.table(payload, title)
        for name, floors in (("their floors", None),
                             ("our floors", stockbee.OUR_FLOORS[screen]["IN"])):  # fmt: skip
            theirs = run(floors)
            fits = side.fitting(theirs)
            print("  states with", name, dict(Counter(r["state"] for r in theirs.values())))
            show(f"original with {name}", side.differences(fits, rows, columns), len(theirs),
                 len(fits) * len(columns))  # fmt: skip
            print(
                "    reasons differ:",
                {
                    k: (side.reasons(theirs).get(k), side.told(payload).get(k))
                    for k in {*side.reasons(theirs), *side.told(payload)}
                    if side.reasons(theirs).get(k) != side.told(payload).get(k)
                },
            )
    elif screen == "strength":
        ours = strength.relative_strength(desk, strength.StrengthInput(**given, top=100))
        payload = ours.model_dump(mode="json")
        # The original refuses a symbol with an &, so it gets plain names, in the same order.
        plain = {f"P{n:03}": s for n, s in enumerate(sorted(cut))}
        theirs = {
            plain[a]: r
            for a, r in direct.strength({a: cut[s] for a, s in plain.items()}, before, day).items()
        }
        show("original", side.differences(theirs, side.table(payload, "Strongest first"),
                                          side.STRENGTH), len(theirs),
             len(theirs) * len(side.STRENGTH))  # fmt: skip
    elif screen == "vcp":
        payload = vcp.vcp(desk, vcp.VcpInput(**given, top=100)).model_dump(mode="json")
        # The original drops the & of M&M and the - of BAJAJ-AUTO, so it gets plain names.
        plain = {f"P{n:03}": s for n, s in enumerate(sorted(cut))}
        theirs = {
            plain[a]: r
            for a, r in direct.contraction({a: cut[s] for a, s in plain.items()}, before).items()
        }
        show("original", side.differences(
            theirs, side.table(payload, "Graded shares, best first"), side.CONTRACTION),
            len(theirs), len(theirs) * len(side.CONTRACTION))  # fmt: skip
        print("   ", payload["headline"], side.table(payload, "How the list got smaller"))
    elif screen == "parabolic":
        rules = {"account": 1_000_000, "short_now": 0, "least_rise": 5}
        ours = short.short_plans(desk, short.ShortInput(**given, **rules))
        print("   ", ours.headline)
        for parts, name in ((1, "their floors"), (short.IN_RUPEES, "our floors")):
            theirs = direct.parabolic(cut, day, parts=parts)
            show(f"original with {name}", side.differences(
                theirs, side.table(ours.model_dump(mode="json"),
                                   "Shares that rose far, best grade first"), side.PARABOLIC),
                 len(theirs), len(theirs) * len(side.PARABOLIC))  # fmt: skip
    elif screen == "study":
        few = {s: cut[s] for s in sorted(cut)[::5]}
        ours = study.big_movers(desk, study.StudyInput(symbols=[*few], on=day, years=1))
        payload = ours.model_dump(mode="json")
        days = sorted({r[0] for p in few.values() for r in p})
        theirs = direct.study(few, days[-study.YEAR], day, study.FLOORS["IN"])
        first = {k: r for k, r in theirs.items() if r["event_day_index"] == 1}
        way = {"rise": "UP", "fall": "DOWN"}
        show("original with our floors", side.differences(
            first, side.table(payload, "Newest moves"), side.STUDY,
            key=lambda r: (r["Share"], r["Day"], way[r["Move"]])),
            len(few), len(first) * len(side.STUDY))  # fmt: skip
        print(
            "   ",
            payload["headline"],
            len(theirs),
            "days above the limit in the original,",
            sum(g["Days"] for g in side.table(payload, side.GROUPS)),
            "in Finbuzz",
        )


if __name__ == "__main__":
    main()
