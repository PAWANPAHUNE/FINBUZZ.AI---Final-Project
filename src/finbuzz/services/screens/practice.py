"""Blind practice on your own setups: decide again, then see the rule and what came of them."""

from __future__ import annotations

import hashlib
import json
import random
import secrets
from datetime import date, timedelta
from typing import Literal
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services import saving
from finbuzz.services.candles import candles, frame
from finbuzz.services.kit import (
    Answer,
    CannotDo,
    Chart,
    Context,
    Fact,
    Given,
    Table,
    capability,
)
from finbuzz.services.priced import corrected
from finbuzz.services.screens import original
from finbuzz.services.screens.common import SERVICE, US_TUNED, Market, last_day
from finbuzz.services.screens.setups import ITEMS, SKILL, kept, later

SCRIPT, DAYS, RALLY = "decision_replay.py", 5, 5.0
CHART_DAYS, LEAST_CHART = 180, 20
RULE = "vcp-checklist-v1"
CHECKLIST = [
    {"id": "market_gate_open", "field": "market_gate", "op": "eq", "value": "open"},
    {"id": "valid_vcp", "field": "valid_vcp", "op": "is_true", "value": None},
    {"id": "execution_state", "field": "execution_state", "op": "not_in",
     "value": ["Invalid", "Damaged", "Overextended", "Extended", "Early-post-breakout"]},
    {"id": "pivot_distance", "field": "distance_from_pivot_pct", "op": "between",
     "value": [-8, 3]},
    {"id": "risk", "field": "risk_pct", "op": "gt_lte", "value": [0, 15]},
    {"id": "volume_dry_up", "field": "dry_up_ratio", "op": "lte", "value": 1.0},
]  # fmt: skip
"""The original's own checklist. A test compares both."""
CHECKS = {
    "market_gate_open": "your check of the market allows new trades",
    "valid_vcp": "the pattern is valid",
    "execution_state": "the price is not broken and not far past the pivot",
    "pivot_distance": "8% below to 3% above the pivot",
    "risk": "the stop is at most 15% away",
    "volume_dry_up": "volume dried up before the pivot",
}
SHOWN = {
    "price": "Close", "rating": "Grade", "execution_state": "State", "pattern_type": "Kind",
    "num_contractions": "Contractions", "pivot_price": "Pivot",
    "distance_from_pivot_pct": "From the pivot %", "stop_loss_price": "Stop",
    "risk_pct": "To the stop %", "dry_up_ratio": "Volume dry-up", "rs_rank_estimate": "Strength",
    "trend_template_score": "Trend score", "sma200_distance_pct": "From the 200-day average %",
}  # fmt: skip
"""Never `entry_ready`: that is nearly the answer. Never your first decision."""
KINDS = {
    "followed_favorable": "Followed the rule, and it went well",
    "followed_adverse": "Followed the rule, and it went badly",
    "deviated_favorable": "Left the rule, and it went well",
    "deviated_adverse": "Left the rule, and it went badly",
}
WHY_NOT = {
    "pending": "its days are not over", "unscorable": "it has no price of that day",
    "as_of_unverified": "its price of that day does not fit today's prices",
    "captured_after_path_start": "it was kept after the next session had begun",
}  # fmt: skip


class PracticeInput(Given):
    cases: int = Field(5, ge=1, le=10, description="How many setups to decide again")
    again: bool = Field(False, description="Also take setups you have practised on before")
    give_up: str = Field(
        "", max_length=200, description="To end the open practice without answers, say why. It is "
        "counted",
    )  # fmt: skip
    market: Market = Field("IN", description="IN for India, US for the United States")


@capability(
    id="screens.practice", service=SERVICE, title="Practise on my setups",
    does="Draws some of the contractions you decided about, as they looked on that day, without "
    "your decision and without what came after", items=ITEMS, writes=True, private=True,
    keeps_rights=True, slow=True,
    example={"cases": 5},
)  # fmt: skip
def practice(ctx: Context, given: PracticeInput) -> Answer:
    if given.give_up.strip():
        return _give_up(ctx, given)
    held = _open(ctx, given.market)
    notes = ["This practice was already open. End it first if you want another."] if held else []
    if not held:
        held = _draw(ctx, given)
    cases = _in_order(ctx, held)
    charts, bare = _charts(ctx, cases, given.market)
    if bare:
        notes.insert(0, f"No chart for {', '.join(bare)}: no prices of that time.")
    rows = [
        [n, c["symbol"], c["setup_day"], c["market_allows"],
         *(_plain(c["facts"].get(k)) for k in SHOWN)]
        for n, c in enumerate(cases, 1)
    ]  # fmt: skip
    return Answer(
        headline=f"{len(cases)} setups to decide again. Write enter, wait or pass and why for each "
        "in Answer the practice.",
        facts=[Fact(label="Drawn from", value=held["out_of"], unit="setups"),
               Fact(label="Seen in a practice before", value=len(held["seen"]))],
        tables=[Table(title="What you knew that evening", rows=rows,
                      columns=["Case", "Share", "Day", "Market allowed trades", *SHOWN.values()])],
        charts=charts,
        notes=[*notes, "Do not look up these shares first: a remembered result is no practice.",
               "The draw is by chance and does not know what came of them."],
        output_class="data", market=given.market, status="partial" if bare else "ok",
        reason_code="no_chart" if bare else "",
        data={"practice": held["id"], "cases": len(cases), "seed": held["seed"]},
    )  # fmt: skip


def _open(ctx: Context, market: str) -> dict | None:
    with ctx.space() as conn:
        return _find(conn, market)


def _find(conn: psycopg.Connection, market: str) -> dict | None:
    return conn.execute(
        "SELECT id, cases, seen, out_of, seed, made_from FROM practices "
        "WHERE market = %s AND answers IS NULL AND given_up = ''", (market,)
    ).fetchone()  # fmt: skip


def _draw(ctx: Context, given: PracticeInput) -> dict:
    today, _ = last_day(ctx, None, given.market)
    decided = [r for r in kept(ctx, given.market, "contraction") if r["decision"]]
    if not decided:
        raise DataGap("nothing_kept", "no contraction with a decision of yours is kept yet. Use "
                      "Keep setups to study on the evening you look at them")  # fmt: skip
    sessions = ctx.data.trading_days(decided[0]["setup_day"], today, market=given.market)
    with ctx.space() as conn:
        done = conn.execute(
            "SELECT DISTINCT unnest(cases) AS id FROM practices WHERE answers IS NOT NULL"
        ).fetchall()
    seen = {r["id"] for r in done}
    old = [r for r in decided if sum(d > r["setup_day"] for d in sessions) >= DAYS]
    ids = sorted(r["id"] for r in old if given.again or r["id"] not in seen)
    if not ids:
        why = ("all of them were practised before. Choose to take them again" if old else
               f"what came of them is known {DAYS} trading days after the setup, and none is that "
               "old")  # fmt: skip
        raise DataGap("no_case", why)

    def do(conn, key: str) -> dict:
        if already := _find(conn, given.market):
            return already
        seed = secrets.randbelow(2**31)
        drawn = random.Random(seed).sample(ids, min(given.cases, len(ids)))
        return conn.execute(
            "INSERT INTO practices (tenant_id, id, market, cases, seen, out_of, seed) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *",
            (ctx.tenant_id, uuid4(), given.market, drawn, [i for i in drawn if i in seen],
             len(ids), seed),
        ).fetchone()  # fmt: skip

    try:
        return saving.save(ctx, "practice", do)
    except psycopg.errors.UniqueViolation:
        raise CannotDo("another practice was opened at this moment. Open the page again",
                       "two_at_once") from None  # fmt: skip


def _in_order(ctx: Context, held: dict) -> list[dict]:
    ids = [UUID(str(i)) for i in held["cases"]]
    found = {r["id"]: r for r in kept(ctx, _market_of(ctx, held["id"]), "contraction", ids)}
    return [found[i] for i in ids]


def _market_of(ctx: Context, practice_id: object) -> str:
    with ctx.space() as conn:
        return conn.execute(
            "SELECT market, made_from FROM practices WHERE id = %s", (str(practice_id),)
        ).fetchone()["market"]


def _charts(ctx: Context, cases: list[dict], market: str) -> tuple[list[Chart], list[str]]:
    """Prices up to the day of the setup, as they were known that day. Nothing after it."""
    made, bare = [], []
    for n, case in enumerate(cases, 1):
        day, symbol = case["setup_day"], case["symbol"]
        try:
            bars = corrected(ctx.data.bars(symbol, day - timedelta(CHART_DAYS), day, market=market,
                                           known_on=day))  # fmt: skip
        except DataGap:
            bare.append(f"case {n}")
            continue
        if len(bars.rows) < LEAST_CHART or bars.last.day != day:
            bare.append(f"case {n}")
            continue
        marks = [{"y": case["facts"][k], "label": name}
                 for k, name in (("pivot_price", "pivot"), ("stop_loss_price", "stop"))
                 if case["facts"].get(k)]  # fmt: skip
        made.append(candles(f"Case {n}: {symbol} up to {day:%d %b %Y}", frame(bars),
                            bars.currency, {}, marks))  # fmt: skip
    return made, bare


def _give_up(ctx: Context, given: PracticeInput) -> Answer:
    def do(conn, key: str) -> dict:
        held = _find(conn, given.market)
        if held:
            conn.execute("UPDATE practices SET given_up = %s WHERE id = %s",
                         (" ".join(given.give_up.split()), held["id"]))  # fmt: skip
        return {"ended": bool(held)}

    if not saving.save(ctx, "given up", do)["ended"]:
        raise DataGap("none_open", "no practice is open")
    return Answer(headline="The practice was ended without answers. It stays in the count.",
                  output_class="data", market=given.market, data={"ended": True})  # fmt: skip


# Your answers


class Again(Given):
    case: int = Field(ge=1, le=10, description="Number of the case")
    decision: Literal["enter", "wait", "pass"] = Field(description="enter, wait or pass")
    why: str = Field(min_length=1, max_length=200, description="Why, in one line")


class AnswerInput(Given):
    answers: list[Again] = Field(
        [], max_length=10, description="One line for each case of the open practice. Leave it "
        "empty to see your last result again",
    )  # fmt: skip
    market: Market = Field("IN", description="IN for India, US for the United States")


@capability(
    id="screens.practice_answer", service=SERVICE, title="Answer the practice",
    does="Keeps your answers, then shows for each case what the rule said, what you decided the "
    "first time and what the price did, scored by the original Stockbee trainer", items=ITEMS,
    writes=True, private=True, keeps_rights=True, slow=True,
    example={"answers": [{"case": 1, "decision": "wait", "why": "too far from the pivot"}]},
)  # fmt: skip
def practice_answer(ctx: Context, given: AnswerInput) -> Answer:
    held = _answered(ctx, given)
    cases = _in_order(ctx, held)
    today, _ = last_day(ctx, None, given.market)
    ready, left = later(ctx, cases, today, DAYS, given.market)
    if not ready:
        raise DataGap("no_prices", "your answers are kept, but no case has prices for the days "
                      "after it. Open this again later")  # fmt: skip
    scored, summary = _score(held, cases, ready)
    return _shown(given.market, today, held, cases, scored, summary, left)


def _answered(ctx: Context, given: AnswerInput) -> dict:
    """The practice with your answers in it. They are kept before anything is shown."""
    held = _open(ctx, given.market)
    said = [{"case": a.case, "decision": a.decision, "why": " ".join(a.why.split())}
            for a in given.answers]  # fmt: skip
    if held:
        cases = list(range(1, len(held["cases"]) + 1))
        if sorted(a["case"] for a in said) != cases:
            raise CannotDo(f"write one line for each of the {len(cases)} cases, 1 to {len(cases)}",
                           "answers")  # fmt: skip

        def do(conn, key: str) -> dict:
            conn.execute(
                "UPDATE practices SET answers = %s, answered_at = now() "
                "WHERE id = %s AND answers IS NULL AND given_up = ''",
                (Jsonb(sorted(said, key=lambda a: a["case"])), held["id"]),
            )
            return {}

        saving.save(ctx, "answers", do)
    with ctx.space() as conn:
        last = conn.execute(
            "SELECT id, cases, seen, out_of, seed, answers, made_from FROM practices "
            "WHERE market = %s AND answers IS NOT NULL ORDER BY answered_at DESC LIMIT 1",
            (given.market,),
        ).fetchone()
        ended = conn.execute(
            "SELECT count(*) AS n FROM practices WHERE market = %s AND given_up <> ''",
            (given.market,),
        ).fetchone()["n"]
    if last is None:
        raise DataGap("none_open", "no practice is open. Start one with Practise on my setups")
    if said and sorted(said, key=lambda a: a["case"]) != last["answers"]:
        raise CannotDo("the last practice is answered already, and answers cannot be changed "
                       "after you saw the result", "answered")  # fmt: skip
    return {**last, "ended": ended}


def _sha(held: object) -> str:
    """As the original writes it, so that its own check of its files passes."""
    text = json.dumps(held, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def _score(held: dict, cases: list[dict], ready: list[dict]) -> tuple[list[dict], dict]:
    """The original's own scores, in the order of the cases."""
    session = f"replay-{UUID(str(held['id'])).hex[:12]}"
    store, names, begin, ledger, prices = "store", [], {}, [], {}
    for n, case in enumerate(cases, 1):
        record = _capture(f"S{n:04}", case)
        names.append(record["cases"][0]["case_id"])
        begin[f"{store}/captures/{record['capture_id']}.json"] = json.dumps(record).encode()
        ledger.append({k: record[k] for k in ("capture_id", "capture_sha256", "captured_at")})
    alias = {c["id"]: f"S{n:04}" for n, c in enumerate(cases, 1)}
    for row in ready:
        # In shares of the day of the setup, as the figures you saw.
        prices[alias[row["id"]]] = [
            {**bar, **{k: bar[k] * row["shares"] for k in ("open", "high", "low", "close")}}
            for bar in original.rows(row["bars"])
        ]
    seen = {str(i) for i in held["seen"]}
    begin[f"{store}/captures/ledger.jsonl"] = "\n".join(map(json.dumps, ledger)).encode()
    begin[f"{store}/sessions/{session}.json"] = json.dumps({
        "schema_version": "1.0", "record_type": "replay_session", "session_id": session,
        "session_index": 1, "seed": held["seed"], "population_size": held["out_of"],
        "selected_case_ids": names, "seen_before_case_ids": [
            name for name, c in zip(names, cases, strict=True) if str(c["id"]) in seen],
    }).encode()  # fmt: skip
    answers = [{"case_id": names[a["case"] - 1], "decision": a["decision"], "reason": a["why"]}
               for a in held["answers"]]  # fmt: skip
    made = original.written(
        SKILL, SCRIPT,
        ["reveal", "--session-id", session, "--answers", f"{original.FILES}/answers.json",
         "--prices-json", f"{original.FILES}/prices.json", "--store-dir", store,
         "--output-dir", "shown"],
        {"answers.json": answers, "prices.json": prices}, begin=begin,
    )  # fmt: skip
    told = original.read(made, "stockbee_setup_fluency_replay_reveal")
    return told["cases"], told["summary"]


def _capture(alias: str, case: dict) -> dict:
    """One setup as a record of the original."""
    snapshot = {**case["facts"], "symbol": alias}
    name = f"vcp-{case['setup_day']}-{case['id'].hex[:12]}"
    record = {
        "schema_version": "1.0", "record_type": "decision_capture", "capture_id": name,
        "setup_type": "vcp", "source_skill": "vcp-screener",
        "decision_date": case["setup_day"].isoformat(),
        "captured_at": case["kept_at"].isoformat(timespec="seconds"),
        "market_gate": "open" if case["market_allows"] else "closed",
        "evaluation": {"horizon_days": DAYS, "rally_threshold_pct": RALLY},
        "rule": {"version": RULE, "items": CHECKLIST},
        "cases": [{
            "case_id": f"{name}:{alias}", "symbol": alias, "snapshot": snapshot,
            "snapshot_sha256": _sha(snapshot), "decision": case["decision"], "reason": case["why"],
        }],
    }  # fmt: skip
    return {**record, "capture_sha256": _sha(record)}


def _shown(
    market: str, today: date, held: dict, cases: list[dict], scored: list[dict], summary: dict,
    left: dict[UUID, str],
) -> Answer:  # fmt: skip
    rows, rules, lost = [], [], []
    for n, (case, mark) in enumerate(zip(cases, scored, strict=True), 1):
        first, now, path = mark["original"], mark["replay"], mark["path"]
        why = left.get(case["id"]) or WHY_NOT.get(mark["exclusion_reason"])
        rises = {"rallied": "yes", "did_not_rally": "no"}.get(mark["path_class"], "not known")
        rows.append([
            n, case["symbol"], case["setup_day"], first["decision"], now["decision"],
            "enter" if mark["rule_expected"] == "enter" else "wait or pass",
            path.get("forward_return_pct"), path.get("mfe_pct"), path.get("mae_pct"),
            path.get("stop_hit"), rises,
        ])  # fmt: skip
        broken = [CHECKS[i["id"]] + (" (not known)" if i["status"] == "missing" else "")
                  for i in mark["rule_items"] if i["status"] != "pass"]  # fmt: skip
        rules.append([n, "; ".join(broken) or "none", first["reason"], now["reason"]])
        if why:
            lost.append([n, case["symbol"], why])
    kinds = [[text, summary["original"]["quadrants"][k], summary["replay"]["quadrants"][k]]
             for k, text in KINDS.items()]  # fmt: skip
    followed = sum(m["replay"]["adherence"] == "followed" for m in scored)
    same = sum(m["replay"]["decision"] == m["original"]["decision"] for m in scored)
    whole = len(scored)
    part = f" The later price of {len(lost)} is not known." if lost else ""
    tables = [
        Table(title="Each case", rows=rows,
              columns=["Case", "Share", "Day", "First decision", "Now", "The rule says",
                       f"After {DAYS} days", "Best on the way", "Worst on the way", "Stop hit",
                       f"Rose {RALLY:g}%"], units=["", "", "", "", "", "", "%", "%", "%", "", ""]),
        Table(title="Why the rule said so", rows=rules,
              columns=["Case", "Not met", "Your first reason", "Your reason now"]),
        Table(title="Rule and result", columns=["Kind", "First time", "Now"], rows=kinds),
        *([Table(title="Not scored and why", columns=["Case", "Share", "Why"], rows=lost)]
          if lost else []),
    ]  # fmt: skip
    notes = [
        "Following the rule and losing is not a mistake. Leaving it and winning is not a proof.",
        f"The rule: {'; '.join(CHECKS.values())}.",
        "Now counts only cases that you had not met in a practice before.", US_TUNED,
    ]  # fmt: skip
    return Answer(
        headline=f"You followed the rule in {followed} of {whole} cases and decided as the first "
        f"time in {same}.{part}",
        facts=[
            Fact(label="Followed the rule now", value=followed, unit=f"of {whole}"),
            Fact(label="Followed it the first time", unit=f"of {whole}",
                 value=sum(m["original"]["adherence"] == "followed" for m in scored)),
            Fact(label="Decided the same again", value=same, unit=f"of {whole}"),
            Fact(label="Practices ended without answers", value=held["ended"]),
        ],
        tables=tables, notes=notes, output_class="calculation", as_of=today, market=market,
        data={"practice": held["id"], "followed": followed, "same": same, "cases": whole,
              "not_scored": len(lost), "kinds": summary["replay"]["quadrants"]},
        status="partial" if lost else "ok", reason_code="not_all_scored" if lost else "",
    )  # fmt: skip


def _plain(value: object) -> object:
    return value.replace("_", " ") if isinstance(value, str) else value
