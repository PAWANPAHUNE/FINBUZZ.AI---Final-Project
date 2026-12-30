"""`GET /api/today`: docs/architecture/harness-view.md, "The day"."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

import psycopg
from fastapi import APIRouter

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.gym.missions import all_missions
from finbuzz.harness import approvals, runs
from finbuzz.services import registry
from finbuzz.services.portfolio.book import Position
from finbuzz.services.saving import ZONES
from finbuzz.services.words import many
from finbuzz.web.session import ApiUser, Db
from finbuzz.web.story.said import short
from finbuzz.web.today import rules, saved
from finbuzz.web.today.lots import listed
from finbuzz.web.today.rules import KEPT_BACK, percent, rupees, say_day
from finbuzz.web.today.saved import INDEX, Held

router = APIRouter(prefix="/api/today")
MARKET = ("market.closing_review", "market.breadth", "market.board", "market.regime_daily",
          "market.morning_brief")  # fmt: skip
HEALTH = "portfolio.health"
DRAWN_FROM = (*MARKET, HEALTH, "risk.exposure", "news.calendar")
"""The services whose new answers bring the values of this page."""
FLAT = 0.05
"""Percent. A smaller move is called none. Our own choice."""
A_JUMP = 0.25
"""No plain day moves a share so far without news; an unsaved split does."""
MOVERS, MOST_SINCE, MOST_SAID = 3, 5, 160
MOST_ASKED = 90
"""Letters of a job in a list. The whole of it stands on its own page."""
AS_IF_HELD = "Counted with the number of shares you saved, as if you held them on both days."


@router.get("")
def day(user: ApiUser, db: Db) -> dict:
    return today(db, user, datetime.now(UTC))


def today(db: Database, user: User, now: datetime) -> dict:
    held = saved.read(db, user, now)
    with db.space(user.tenant_id) as conn:
        last = _last_answers(conn)
        since, more_since = _since(conn, held.today)
        waiting = [{"id": w["id"], "says": w["says"], "run": w["run_id"], "asked_at": w["asked_at"]}
                   for w in approvals.waiting(conn)]  # fmt: skip
        renewing = _renewing(conn)
    old = bool(rules.old_data(held).looks)
    first, others, open_ = rules.check(held)
    return {
        "day": held.today,
        "market": _market(held, old, last),
        "money": _money(held, old, last),
        "look_at": [look.shown() for look in first],
        "more": [{"rule": x.rule, "title": x.title, "feature": x.feature, "opens": x.opens,
                  "brings": x.brings} for x in others],
        "not_looked_at": open_,
        "since": since, "more_since": more_since, "waiting": waiting, "renewing": renewing,
    }  # fmt: skip


# The market


def _market(held: Held, old: bool, last: dict[str, dict]) -> dict:
    index = held.closes.get(INDEX)
    # A share may have a newer price than the index.
    old = old or bool(index and held.last and index.day < held.last)
    run = next((last[s]["id"] for s in MARKET if s in last), None)
    made = {"says": "", "day": None, "status": "none", "value": None, "change_percent": None,
            "source": None, "run": run, "feature": "market"}  # fmt: skip
    close = held.closes.get(INDEX)
    if held.kept_back:
        return made | {"says": f"{KEPT_BACK}."}
    if close is None:
        return made | {"says": "No closing price of the Nifty 50 is saved here yet. It comes with "
                               "the first answer about the market."}  # fmt: skip
    ended = f"closed at {float(close.last):,.2f}"
    known = {"day": close.day, "value": float(close.last), "source": close.source}
    if close.before is None:
        return made | known | {
            "status": "stale" if old else "partial",
            "says": f"The Nifty 50 {ended} on {say_day(close.day)}. The close of the day before "
                    "is not saved, so its move is not known.",
        }  # fmt: skip
    change = float(100 * (close.last / close.before - 1))
    return made | known | {
        "status": "stale" if old else "ok", "change_percent": round(change, 2),
        "says": f"The Nifty 50 {_moved(change)} on {say_day(close.day)} and {ended}.",
    }  # fmt: skip


def _moved(change: float) -> str:
    if abs(change) < FLAT:
        return "hardly moved"
    return f"{'rose' if change > 0 else 'fell'} {percent(abs(change), 2)}"


# Your own money


def _money(held: Held, old: bool, last: dict[str, dict]) -> dict | None:
    if held.whole is None and not held.locked and not held.foreign:
        return None
    made: dict = {
        "says": "", "change": None, "change_percent": None, "value": None, "day": None,
        "since": None, "holdings": 0, "not_counted": [], "movers": [], "notes": [],
        "run": last.get(HEALTH, {}).get("id"), "status": "none",
    }  # fmt: skip
    aside = [
        *({"name": n, "why": "this portfolio could not be opened"} for n in held.locked),
        *({"name": n, "why": "this portfolio is in dollars, and only rupees are counted here"}
          for n in held.foreign),
    ]  # fmt: skip
    if held.kept_back or held.whole is None:
        says = f"{KEPT_BACK}." if held.kept_back else "None of your portfolios can be counted here."
        return made | {"says": says, "not_counted": aside}
    positions = [p for p in held.whole.positions if p.quantity > 0]
    made["holdings"] = len(positions)
    if not positions:
        return made | {"says": "Nothing is held in your saved portfolios.", "not_counted": aside}
    moves, out = [], aside
    for one in positions:
        why = _why_not(held, one)
        if why:
            out.append({"name": one.symbol or one.name, "why": why})
        else:
            moves.append((one, *_move(held, one)))
    if not moves:
        return made | {
            "not_counted": out,
            "notes": list(held.whole.notes),
            "says": "What the market did to your holdings is not "
            "known: two closing prices in a row are not saved for any of them.",
        }
    change, before = sum(m[1] for m in moves), sum(m[2] for m in moves)
    part = float(100 * change / before) if before else 0.0
    assert held.last and held.before
    return made | {
        "says": _worded(len(moves), len(positions), change, part, held.last),
        "change": round(float(change), 2), "change_percent": round(part, 2),
        "value": round(float(before + change), 2), "day": held.last, "since": held.before,
        "not_counted": out, "movers": _movers(moves), "notes": _notes(held, moves),
        "status": "stale" if old else "partial" if out or held.unsure else "ok",
    }  # fmt: skip


def _why_not(held: Held, one: Position) -> str:
    """Why this holding has no move, in words. Empty when it has one."""
    close = held.closes.get(one.symbol)
    if one.why:
        return "it was not matched with a share when it was saved"
    if held.whole and one.symbol in held.whole.unknown_count:
        return "how many shares there are after its split or bonus is not known"
    if close is None:
        return "no closing price of these days is saved here"
    if close.day != held.last or close.before is None or held.before is None:
        missing = held.before if close.day == held.last else held.last
        said = f" of {say_day(missing)}" if missing else ""
        return f"its closing price{said} is not saved"
    if any(a["kind"] != "dividend" and held.before < a["ex_day"] <= close.day
           for a in held.actions.get(one.symbol, [])):  # fmt: skip
        return "it had a split or bonus on that day, so the two prices do not compare"
    if abs(close.last / close.before - 1) > A_JUMP:
        return (f"its price went from {rupees(close.before)} to {rupees(close.last)} in one day, "
                "and whether that was a split is not known")  # fmt: skip
    return ""


def _move(held: Held, one: Position) -> tuple[Decimal, Decimal]:
    """The change in rupees, and the worth of the day before."""
    close = held.closes[one.symbol]
    assert close.before is not None
    return one.quantity * (close.last - close.before), one.quantity * close.before


def _worded(counted: int, every: int, change: Decimal, part: float, on: date) -> str:
    whose = f"Your {many(every, 'holding')}" if counted == every else \
        f"{counted} of your {many(every, 'holding')}"  # fmt: skip
    if abs(part) < FLAT:
        return f"{whose} hardly moved on {say_day(on)}: {rupees(change)}."
    did = "gained" if change > 0 else "lost"
    return f"{whose} {did} {rupees(abs(change))} ({percent(abs(part), 2)}) on {say_day(on)}."


def _movers(moves: Sequence[tuple[Position, Decimal, Decimal]]) -> list[dict]:
    large = sorted((m for m in moves if m[1]), key=lambda m: -abs(m[1]))
    return [{"symbol": p.symbol, "name": p.name, "change": round(float(change), 2),
             "change_percent": round(float(100 * change / before), 2)}
            for p, change, before in large[:MOVERS]]  # fmt: skip


def _notes(held: Held, moves: Sequence[tuple[Position, Decimal, Decimal]]) -> list[str]:
    assert held.whole and held.before and held.last
    paid = [p.symbol for p, *_ in moves for a in held.actions.get(p.symbol, [])
            if a["kind"] == "dividend" and held.before < a["ex_day"] <= held.last]  # fmt: skip
    said = [AS_IF_HELD, *held.whole.notes]
    if paid:
        said.append(f"The price of {listed(paid)} left out its dividend from that day on. The "
                    "dividend itself is not counted here.")  # fmt: skip
    if held.unsure:
        said.append(f"Whether {listed(held.unsure)} had a split since you saved the number is not "
                    "known.")  # fmt: skip
    return said


# What was done, and what is being done


def _last_answers(conn: psycopg.Connection) -> dict[str, dict]:
    """The newest answer of each service that stands behind this page, to open it."""
    rows = conn.execute(
        "SELECT DISTINCT ON (ref) id, ref FROM runs WHERE kind = 'service' AND status = 'done' "
        "AND ref = ANY(%s) AND jsonb_typeof(result -> 'payload') = 'object' "
        "ORDER BY ref, created_at DESC",
        ([*MARKET, HEALTH],),
    )
    return {r["ref"]: r for r in rows}


def _since(conn: psycopg.Connection, today: date) -> tuple[list[dict], int]:
    """What agents, workflows and schedules ended since yesterday."""
    begin = datetime.combine(today - timedelta(1), time(), ZONES["IN"])
    rows = conn.execute(
        "SELECT r.id, r.title, r.kind, r.input ->> 'mission' AS mission, "
        "r.status, r.reason, r.reason_code, r.finished_at, "
        "jsonb_typeof(r.result -> 'payload') = 'object' AS has_answer, "
        "r.result #>> '{payload,headline}' AS headline, r.result #>> '{payload,text}' AS text, "
        "s.name IS NOT NULL AS by_schedule, count(*) OVER () AS every "
        "FROM runs r LEFT JOIN schedule_days s ON s.run_id = r.id AND NOT s.is_void "
        "WHERE r.finished_at >= %s AND r.parent_id IS NULL "
        "AND (r.kind IN ('gym', 'workflow', 'ask') OR s.name IS NOT NULL) "
        "ORDER BY r.finished_at DESC LIMIT %s",
        (begin, MOST_SINCE),
    ).fetchall()
    made = [{"run": r["id"], "title": _asked(r),
             "kind": "schedule" if r["by_schedule"] else r["kind"], "state": runs.state(r),
             "at": r["finished_at"], "says": _said(r)} for r in rows]  # fmt: skip
    return made, rows[0]["every"] - len(rows) if rows else 0


def _said(run: dict) -> str:
    if not run["has_answer"]:
        # A job that you stopped may still hold why it waited before that.
        return "" if run["status"] == "cancelled" else short(run["reason"] or "", MOST_SAID)
    # The headline of an agent's answer is only the cut beginning of its text.
    lines = [plain for line in (run["text"] or "").splitlines()
             if (plain := _plain(line)) and not HEADING.search(line)]  # fmt: skip
    return short(_sentence(lines[0]) if lines else run["headline"] or "", MOST_SAID)


def _asked(run: dict) -> str:
    """A ready job by its own name, any other by its first sentence."""
    held = all_missions().get(run["mission"] or "")
    # A name with an amount in it is the name of the example, not of what you entered.
    if held and not re.search(r"\d", held.title):
        return held.title.split(", and ")[0]
    return short(_sentence(_plain(run["title"])), MOST_ASKED)


HEADING = re.compile(r"^\s*(#|\*\*[^*]*[^*.!?]\*\*[:\s]*(\[[^\]]*\]\s*)*$)|:\s*(\*\*)?\s*$")
"""A line that only names what follows. frontend/src/gym/verdict.ts leaves out the same."""


def _plain(line: str) -> str:
    """Without the signs of its layout and the marks of steps, such as [r3]."""
    line = re.sub(r"^\s*(?:(?:[-*•>]|#+)\s+)+", "", line)
    line = re.sub(r"\s*\[r\d[^\]]*\]|\*\*|__|`", "", line)
    return " ".join(line.split())


def _sentence(text: str) -> str:
    """The first. A dot in a figure or before a small letter ends none."""
    return re.split(r"(?<=[.!?])\s+(?=[A-Z₹“])", text, maxsplit=1)[0]


def _renewing(conn: psycopg.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT ref, min(created_at) AS since FROM runs WHERE kind = 'service' AND ref = ANY(%s) "
        "AND status IN ('queued', 'running') GROUP BY ref ORDER BY 2",
        (list(DRAWN_FROM),),
    )
    return [{"what": held.title if (held := registry.get(r["ref"])) else r["ref"],
             "since": r["since"]} for r in rows]  # fmt: skip
