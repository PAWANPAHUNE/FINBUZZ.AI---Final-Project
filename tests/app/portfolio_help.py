"""Made-up people, portfolios and prices for the tests of part 5. Nothing here is real."""

from __future__ import annotations

from datetime import date, timedelta

import psycopg

from finbuzz.core.identity import User
from finbuzz.files import store
from finbuzz.harness import approvals

from .fake_data import FakeData, weekdays
from .service_help import go_on, run_capability
from .statements import isin

TYPED = [
    {"symbol": "INFY", "quantity": "10", "average_cost": "1400"},
    {"symbol": "HDFCBANK", "quantity": "20", "average_cost": "1500"},
]

ISIN = {s: isin(f"INE99{n}Z0101") for n, s in enumerate(
    ("INFY", "HDFCBANK", "SBIN", "ITC", "SUNPHARMA")
)}  # fmt: skip
NOBODY = isin("INE999Z0101")


def market(days: int = 300, **more) -> FakeData:
    """Four shares of three sectors, a bank ETF whose contents nobody states, and an index."""
    today = date.today()
    start = today - timedelta(days * 7 // 5 + 4)
    count = len([d for d in weekdays(start, days + 60) if d <= today])
    data = FakeData(**more)
    about = (
        ("INFY", 1500, 0.05, 1.2, "Information Technology", "Software"),
        ("HDFCBANK", 1700, 0.04, 1.0, "Financial Services", "Private Sector Bank"),
        ("SBIN", 800, 0.03, 1.5, "Financial Services", "Public Sector Bank"),
        ("ITC", 450, 0.02, 0.8, "Fast Moving Consumer Goods", "Diversified FMCG"),
        ("SUNPHARMA", 1600, 0.04, 1.1, "Healthcare", "Pharmaceuticals"),
    )
    for seed, (symbol, price, trend, wiggle, sector, industry) in enumerate(about, 1):
        data.share(
            symbol, start=start, days=count, price=price, trend=trend, wiggle=wiggle, seed=seed,
            sector=sector, industry=industry, isin=ISIN[symbol],
        )  # fmt: skip
    data.share("MIXETF", start=start, days=count, price=100, wiggle=0.7, seed=9, kind="etf")
    data.share("NIFTY50", start=start, days=count, price=24000, trend=0.03, wiggle=0.7, seed=10,
               kind="index")  # fmt: skip
    data.index("NIFTYBANK", ["HDFCBANK", "SBIN"], since=start)
    return data


def waiting(db, user: User) -> list[dict]:
    with db.space(user.tenant_id) as conn:
        return approvals.waiting(conn)


def answer(db, web, user: User, run: dict, yes: bool = True, **more) -> dict:
    """A person says yes or no to what the run waits for, and the run goes on."""
    (asked,) = [w for w in waiting(db, user) if w["run_id"] == run["id"]]
    assert approvals.decide(web, user, asked["id"], yes)
    return go_on(db, user, run["id"], **more)


def saved(db, web, user: User, name: str = "Main", *, data=None, **given) -> dict:
    """A portfolio that a person said yes to."""
    data = data or market()
    run = run_capability(db, user, "portfolio.save", {"name": name, **given}, data=data)
    assert run["status"] == "paused", run["reason"]
    done = answer(db, web, user, run, data=data)
    assert done["status"] == "done", done["reason"]
    return done


def payload(run: dict) -> dict:
    assert run["result"] and run["result"]["payload"], (run["status"], run["reason"])
    return run["result"]["payload"]


def facts(run: dict) -> dict:
    return {f["label"]: f["value"] for f in payload(run)["facts"]}


def table(run: dict, title: str) -> list[list]:
    return next(t["rows"] for t in payload(run)["tables"] if t["title"] == title)


def versions(owner: psycopg.Connection) -> list[dict]:
    rows = owner.execute(
        "SELECT name, version, kind, tenant_id, content FROM portfolio_versions ORDER BY id"
    ).fetchall()
    return [{"name": name, "version": version, "kind": kind, "content": store.opened(whose, held)}
            for name, version, kind, whose, held in rows]  # fmt: skip


class Stopped(BaseException):
    """The computer went off. Nothing in Finbuzz may catch it."""


def stop_at(monkeypatch, number: int, *, before: bool) -> None:
    """The run breaks off at its n-th saved step: just before it is saved, or just after."""
    from finbuzz.harness.engine import Run

    real, seen = Run._save, []

    def save(self, *asked, **more):
        seen.append(asked[0])
        if before and len(seen) == number:
            raise Stopped
        row = real(self, *asked, **more)
        if len(seen) == number:
            raise Stopped
        return row

    monkeypatch.setattr(Run, "_save", save)


def flow(db, user: User, workflow_id: str, given: dict, *, data=None, **models) -> dict:
    """Starts a ready workflow and works on it until it is over or waits."""
    from finbuzz.workflows import engine
    from finbuzz.workflows.library import ready

    return flow_on(db, user, engine.start(db, user, ready()[workflow_id], given), data=data,
                   **models)  # fmt: skip


def flow_on(db, user: User, run_id, *, data=None, **models) -> dict:
    from finbuzz.harness import runs
    from finbuzz.harness.engine import advance
    from finbuzz.workflows import engine

    from .fakes import Fake

    held = {"groq": Fake("no model was expected"), "claude": Fake("none"), **models}
    known = data or market()
    advance(db, user.tenant_id, run_id, held, lambda run: engine.carry(run, known),
            sleep=lambda _: None)  # fmt: skip
    return runs.read(db, user, run_id)


def parts(run: dict) -> dict:
    """The answers of a workflow by step."""
    return {p["step"]: p for p in run["result"]["payload"]["parts"]}
