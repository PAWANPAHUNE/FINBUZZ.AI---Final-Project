"""The app of serve.py on a market that does not exist, filled with a made-up person.

    python frontend/tests/made_up.py --port 8743

It says READY when everything is saved. Shares carry real symbols, because the services know their
sectors, but every price, event and headline here is invented and marked so. Nothing goes outside.
"""

from __future__ import annotations

import sys
import threading
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx  # noqa: E402
import serve  # noqa: E402

from finbuzz.data import engine  # noqa: E402
from tests.app.fake_data import FakeData, weekdays  # noqa: E402

DAYS = 900
OPEN = {"queued", "running", "paused"}
WAIT_SECONDS = 60
IT, BANKS, GOODS, HEALTH = (
    "Information Technology", "Financial Services", "Fast Moving Consumer Goods", "Healthcare",
)  # fmt: skip
# symbol, first price, trend and usual move of a day in percent, sector, industry
SHARES = [
    ("INFY", 1500, -0.03, 1.3, IT, "Software"), ("TCS", 3600, 0.03, 1.1, IT, "Software"),
    ("HDFCBANK", 700, 0.06, 1.0, BANKS, "Private Sector Bank"),
    ("ICICIBANK", 900, 0.07, 1.1, BANKS, "Private Sector Bank"),
    ("SBIN", 600, 0.05, 1.5, BANKS, "Public Sector Bank"),
    ("AXISBANK", 980, 0.02, 1.4, BANKS, "Private Sector Bank"),
    ("ITC", 420, 0.04, 0.8, GOODS, "Diversified FMCG"),
    ("BRITANNIA", 4800, 0.02, 0.9, GOODS, "Packaged Foods"),
    ("SUNPHARMA", 1500, 0.05, 1.1, HEALTH, "Pharmaceuticals"),
    ("LT", 3400, 0.05, 1.2, "Construction", "Civil Construction"),
    ("BHARTIARTL", 1500, 0.06, 1.1, "Telecommunication", "Telecom Services"),
    ("M&M", 2600, 0.06, 1.4, "Automobile and Auto Components", "Passenger Cars"),
]  # fmt: skip
INDICES = [
    ("NIFTY50", 21000, 0.03), ("NIFTYBANK", 47000, 0.04), ("SENSEX", 70000, 0.03),
    ("INDIAVIX", 14, 0.0), ("NIFTYIT", 36000, -0.02), ("NIFTYPHARMA", 18000, 0.05),
    ("NIFTYFMCG", 54000, 0.01), ("NIFTYAUTO", 21000, 0.05), ("NIFTYMETAL", 9000, 0.02),
]  # fmt: skip
HELD = [
    ("ICICIBANK", 90, 900), ("HDFCBANK", 80, 720), ("INFY", 40, 1480), ("ITC", 150, 430),
    ("SUNPHARMA", 20, 1550), ("LT", 8, 3500), ("BHARTIARTL", 15, 1560), ("M&M", 12, 2650),
]  # fmt: skip


def market() -> FakeData:
    today = date.today()
    start = today - timedelta(DAYS * 7 // 5)
    count = len([d for d in weekdays(start, DAYS + 60) if d <= today])
    data = FakeData()
    for seed, (symbol, price, trend, wiggle, sector, industry) in enumerate(SHARES, 1):
        data.share(symbol, start=start, days=count, price=price, trend=trend, wiggle=wiggle,
                   seed=seed, sector=sector, industry=industry)  # fmt: skip
    for seed, (symbol, price, trend) in enumerate(INDICES, 50):
        data.share(symbol, start=start, days=count, price=price, trend=trend, wiggle=0.7,
                   seed=seed, kind="index")  # fmt: skip
    data.index("NIFTY50", [s[0] for s in SHARES], since=start)
    data.index("NIFTYBANK", ["HDFCBANK", "ICICIBANK", "SBIN", "AXISBANK"], since=start)
    known = today - timedelta(5)
    data.event("dividend", today + timedelta(4), "Interim dividend of ₹6.50 (made up)", "ITC",
               known_on=known)  # fmt: skip
    data.event("results", today + timedelta(8), "Results for the quarter (made up)", "INFY",
               known_on=known)  # fmt: skip
    told = datetime.now(UTC) - timedelta(hours=20)
    data.headline("INFY wins a contract that does not exist (made up)", told, "INFY")
    data.headline("ITC opens a made-up factory", told - timedelta(days=2), "ITC")
    return data


class Person:
    """Uses the app through the same doors as somebody at the screen."""

    def __init__(self, port: int) -> None:
        base = f"http://127.0.0.1:{port}"
        self.http = httpx.Client(base_url=base, headers={"origin": base}, timeout=30)
        until = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < until:
            try:
                self.http.get("/health").raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(0.1)
        sign_in = {"email": serve.PEOPLE[0], "password": serve.PASSWORD}
        assert self.http.post("/sign-in", data=sign_in).status_code == httpx.codes.SEE_OTHER

    def use(self, capability: str, given: dict) -> dict:
        reply = self.http.post(f"/api/capabilities/{capability}/runs", json={"given": given})
        assert reply.is_success, reply.text
        until = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < until:
            run = self.http.get(f"/api/runs/{reply.json()['id']}").json()
            if run["status"] not in OPEN:
                break
            for asked in self.http.get("/api/approvals").json()["waiting"]:
                self.http.post(f"/api/approvals/{asked['id']}", json={"yes": True})
            time.sleep(0.05)
        assert (run["result"] or {}).get("payload"), (capability, run["reason"])
        return run["result"]["payload"]["data"]


def last_close(data: FakeData, symbol: str) -> float:
    return data.bars(symbol, date.today() - timedelta(20)).last.close


def fill(port: int, data: FakeData) -> None:
    one = Person(port)
    one.use("risk.set_limits", {"account": 500000, "risk_per_trade": 1})
    one.use("portfolio.save", {
        "name": "Made up", "cash": "15000",
        "holdings": [{"symbol": s, "quantity": q, "average_cost": c} for s, q, c in HELD],
        "limits": [{"what": "one_holding", "most": "20"}, {"what": "one_sector", "most": "40"}],
    })  # fmt: skip
    # A stop above the last close is passed, and that is what the morning has to show.
    infy, itc = last_close(data, "INFY"), last_close(data, "ITC")
    one.use("journal.new_idea", {
        "symbol": "INFY", "statement": "Turns up after a long fall (made up)", "kind": "pullback",
        "planned_entry": round(infy * 1.1), "stop": round(infy * 1.04),
        "target": round(infy * 1.3), "reasons": ["Orders grew two quarters in a row"],
        "wrong_if": ["A close under the last low"],
    })  # fmt: skip
    held = one.use("journal.new_idea", {
        "symbol": "ITC", "statement": "Base of four months (made up)", "kind": "breakout",
        "planned_entry": round(itc * 0.95), "stop": round(itc * 0.9), "target": round(itc * 1.2),
        "reasons": ["Volumes grew"], "wrong_if": ["A close back inside the base"],
    })["id"]  # fmt: skip
    bought = data.bars("ITC", date.today() - timedelta(60)).rows[0].day
    deal = {"quantity": 100, "price": round(itc * 0.95), "day": bought.isoformat(), "charges": 60}
    one.use("journal.entry", {"idea": held, "deal": deal})
    # One trade that is over: the portfolio shows what it brought after charges.
    then, later = (data.bars("SUNPHARMA", date.today() - timedelta(n)).rows[0] for n in (90, 30))
    over = one.use("journal.new_idea", {
        "symbol": "SUNPHARMA", "statement": "A pause in a rise (made up)", "kind": "breakout",
        "planned_entry": round(then.close), "stop": round(then.close * 0.9),
        "target": round(then.close * 1.2),
    })["id"]  # fmt: skip
    for step, bar, more in (("entry", then, {}), ("exit", later, {"reason": "time"})):
        one.use(f"journal.{step}", {"idea": over, **more, "deal": {
            "quantity": 20, "price": round(bar.close), "day": bar.day.isoformat(),
            "charges": 45}})  # fmt: skip
    one.use("memory.save", {"text": "I never add to a losing trade", "kind": "lesson"})
    one.use("memory.save", {"text": "I never risk more than 1% on one trade",
                            "kind": "goal, limit or preference"})  # fmt: skip
    print("READY", flush=True)


def main() -> None:
    data = market()
    engine.open_data = lambda *_: data
    port = int(sys.argv[sys.argv.index("--port") + 1])
    threading.Thread(target=fill, args=(port, data), daemon=True).start()
    serve.main()


if __name__ == "__main__":
    main()
