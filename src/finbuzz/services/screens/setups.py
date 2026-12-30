"""The model book: setups kept on their day, and what came of each, judged by the original."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import Field

from finbuzz.core.contracts import SourceRef
from finbuzz.data.contracts import Bars, DataGap
from finbuzz.services import saving
from finbuzz.services.kit import (
    BY_RIGHTS,
    Answer,
    CannotDo,
    Context,
    Fact,
    Given,
    Table,
    capability,
)
from finbuzz.services.priced import corrected_only
from finbuzz.services.screens import original, stockbee, vcp
from finbuzz.services.screens.common import (
    SERVICE,
    US_TUNED,
    ListInput,
    Market,
    World,
    last_day,
    load,
)
from finbuzz.services.theses.store import Symbol

SKILL, SCRIPT, BOOK = "stockbee-setup-fluency-trainer", "build_model_book.py", "book.jsonl"
ITEMS = ("skill:stockbee-setup-fluency-trainer", "X-AT-050")
SHOWN = 60
GROUPS = {"rating": "grade", "primary_trigger": "trigger", "setup_tags": "sign"}
WORDS = {
    "STRONG_WINNER": "strong", "WORKED": "worked", "NEUTRAL": "neither",
    "FAILED_STOP": "stopped out", "FAILED_FADE": "faded", "CHOPPY_FAILURE": "went nowhere",
}  # fmt: skip


class Choice(Given):
    symbol: Symbol = Field(description="Share")
    decision: Literal["enter", "wait", "pass"] = Field(description="enter, wait or pass")
    why: str = Field(min_length=1, max_length=200, description="Why, in one line")


class KeepInput(ListInput):
    pattern: Literal["momentum burst", "contraction"] = Field(
        description="momentum burst: a jump out of a quiet stretch. contraction: swings that get "
        "smaller below one price"
    )
    decisions: list[Choice] = Field(
        [], max_length=100, description="What you decide about each share that fits, before the "
        "next session opens. Needed for contraction. Run the screen first to see which fit",
    )  # fmt: skip
    market_allows: bool | None = Field(
        None, description="Does your own check of the whole market allow new trades? Needed with "
        "decisions",
    )  # fmt: skip


@capability(
    id="screens.keep_setups", service=SERVICE, title="Keep setups to study",
    does="Saves the shares that fit a pattern on one day, with what you decided about them, so "
    "that you can later see what came of each and practise on them", items=ITEMS, writes=True,
    private=True, keeps_rights=True, slow=True,
    example={"index": "NIFTY50", "pattern": "momentum burst"},
)  # fmt: skip
def keep(ctx: Context, given: KeepInput) -> Answer:
    world = load(ctx, given, 80, least=25) if given.pattern == "momentum burst" else load(
        ctx, given, vcp.SESSIONS, least=vcp.LEAST, whole=vcp.WHOLE
    )  # fmt: skip
    found = _bursts(ctx, world) if given.pattern == "momentum burst" else _contractions(ctx, world)
    if not found:
        return Answer(
            headline=f"No share of the list fits on {world.day:%d %b %Y}, so nothing was kept."
            f"{world.rest}",
            facts=world.facts(0), tables=world.tables(), notes=world.notes, as_of=world.day,
            output_class="data", market=world.market, data={"new": 0, "fits": []}, **world.limits,
        )  # fmt: skip
    said = _decisions(ctx, given, world, sorted(found))
    if barred := sorted({s.provider for s in ctx.sources.values() if not s.rights.store}):
        raise CannotDo(f"the terms of {', '.join(barred)} do not allow keeping its figures",
                       BY_RIGHTS)  # fmt: skip
    new = _save(ctx, given, world, found, said)
    old = len(found) - len(new)
    notes = [*world.notes]
    if old:
        notes.insert(0, f"{old} of them were kept before. What you decided then stays as it was.")
    if not said:
        notes.append("Without decisions of yours these are examples to study. Practise again works "
                     "with your own decisions on contractions only.")  # fmt: skip
    return Answer(
        headline=f"{len(new)} setups of {world.day:%d %b %Y} were kept.{world.rest}",
        facts=[Fact(label="Kept now", value=len(new)), Fact(label="Kept before", value=old),
               *world.facts()],
        tables=[Table(
            title="Shares that fit", columns=["Share", "Your decision", "Why"],
            rows=[[s, *(said.get(s) or ("none", ""))] for s in sorted(found)],
        ), *world.tables()],
        notes=notes, output_class="data", as_of=world.day, market=world.market,
        data={"new": len(new), "fits": sorted(found), "day": world.day}, **world.limits,
    )  # fmt: skip


def _bursts(ctx: Context, world: World) -> dict[str, dict]:
    report = stockbee.bursts(ctx, world)
    return {r["symbol"]: {**r, "date": world.day.isoformat()}
            for r in report["candidates"] if r["state"] != "REJECTED"}  # fmt: skip


def _contractions(ctx: Context, world: World) -> dict[str, dict]:
    return {r["symbol"]: seen(r) for r in vcp.judge(ctx, world)["results"]}


def seen(result: dict) -> dict:
    """The figures of one contraction as the original keeps them for a later look."""
    pattern, near = result.get("vcp_pattern") or {}, result.get("pivot_proximity") or {}
    pivot = near.get("pivot_price")
    turns = ("label", "high_date", "high_price", "low_date", "low_price", "depth_pct")
    same = ("sector", "price", "composite_score", "rating", "quality_rating", "valid_vcp",
            "execution_state", "pattern_type", "wide_and_loose", "distance_from_pivot_pct",
            "sma200_distance_pct", "entry_ready")  # fmt: skip
    return {
        "symbol": result["symbol"], **{k: result.get(k) for k in same},
        "pivot_price": pattern.get("pivot_price") if pivot is None else pivot,
        "num_contractions": pattern.get("num_contractions"),
        "contractions": [{k: c.get(k) for k in turns} for c in pattern.get("contractions") or []],
        "stop_loss_price": near.get("stop_loss_price"), "risk_pct": near.get("risk_pct"),
        "dry_up_ratio": (result.get("volume_pattern") or {}).get("dry_up_ratio"),
        "rs_rank_estimate": (result.get("relative_strength") or {}).get("rs_rank_estimate"),
        "trend_template_score": (result.get("trend_template") or {}).get("score"),
    }  # fmt: skip


def _decisions(
    ctx: Context, given: KeepInput, world: World, fits: list[str]
) -> dict[str, tuple[str, str]]:
    if not given.decisions and given.pattern == "momentum burst":
        return {}
    if given.market_allows is None:
        raise CannotDo("say whether your check of the whole market allows new trades", "market")
    said = {c.symbol: (c.decision, " ".join(c.why.split())) for c in given.decisions}
    if len(said) < len(given.decisions):
        raise CannotDo("one share has two decisions", "decisions")
    if other := sorted(set(said) - set(fits)):
        raise CannotDo(f"these do not fit the pattern on that day: {', '.join(other)}", "decisions")
    if lost := sorted(set(fits) - set(said)):
        # Leaving out the hard ones would make the later result look better than you were.
        raise CannotDo(f"a decision is missing for: {', '.join(lost)}. Decide about every share "
                       "that fits", "decisions")  # fmt: skip
    opens = _next_opening(ctx, world)
    if saving.now(world.market) >= opens:
        raise CannotDo(
            f"the market opened again on {opens:%d %b %Y}. A decision written down now could know "
            "what came after", "too_late"
        )  # fmt: skip
    ctx.own("your decisions")
    return said


def _next_opening(ctx: Context, world: World) -> datetime:
    days = ctx.data.trading_days(
        world.day + timedelta(1), world.day + timedelta(14), market=world.market
    )
    if not days:
        raise DataGap("no_trading_day", "the next trading day is not known, so it is not certain "
                      "that your decision came in time")  # fmt: skip
    return datetime.combine(days[0], saving.OPENS[world.market], saving.ZONES[world.market])


def _save(
    ctx: Context, given: KeepInput, world: World, found: dict[str, dict],
    said: dict[str, tuple[str, str]],
) -> list[str]:  # fmt: skip
    sources = [s.model_dump(mode="json") for s in ctx.sources.values() if s.licence_id != "own"]

    def do(conn, key: str) -> dict:
        new = []
        for symbol, facts in sorted(found.items()):
            decision, why = said.get(symbol, ("", ""))
            row = conn.execute(
                "INSERT INTO setups (tenant_id, pattern, symbol, market, setup_day, facts, "
                "sources, decision, why, market_allows, kept_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING "
                "RETURNING symbol, made_from",
                (ctx.tenant_id, given.pattern, symbol, world.market, world.day, Jsonb(facts),
                 Jsonb(sources), decision, why, given.market_allows if decision else None,
                 saving.now(world.market)),
            ).fetchone()  # fmt: skip
            if row:
                new.append(row["symbol"])
        return {"new": new}

    return saving.save(ctx, "setups", do)["new"]


def kept(ctx: Context, market: str, pattern: str, ids: Sequence[UUID] | None = None) -> list[dict]:
    """Your setups, oldest first. The rights of the figures in them come along."""
    with ctx.space() as conn:
        found = conn.execute(
            "SELECT id, symbol, setup_day, facts, sources, decision, why, market_allows, kept_at, "
            "made_from "
            "FROM setups WHERE market = %s AND pattern = %s "
            "AND (%s::uuid[] IS NULL OR id = ANY(%s)) ORDER BY setup_day, symbol",
            (market, pattern, ids, ids),
        ).fetchall()
    for row in found:
        for source in row.pop("sources"):
            ctx.source(SourceRef.model_validate(source))
    return found


# What came of them


class ResultsInput(Given):
    after: Literal[3, 5, 10] = Field(5, description="Judge each setup this many trading days later")
    least: int = Field(5, ge=1, le=100, description="Show a group only with this many setups")
    on: date | None = Field(
        None, description="As it stood on this day. Empty: the last finished day"
    )
    market: Market = Field("IN", description="IN for India, US for the United States")


@capability(
    id="screens.setup_results", service=SERVICE, title="What came of my setups",
    does="Shows how far each momentum burst you kept rose and fell afterwards, whether its stop "
    "was hit, and which kinds worked, with the original Stockbee trainer", items=ITEMS,
    private=True, slow=True, example={"after": 5},
)  # fmt: skip
def results(ctx: Context, given: ResultsInput) -> Answer:
    held = kept(ctx, given.market, "momentum burst")
    if not held:
        raise DataGap("nothing_kept", "no momentum burst is kept yet. Use Keep setups to study")
    today, _ = last_day(ctx, given.on, given.market)
    held = [r for r in held if r["setup_day"] <= today]
    if not held:
        raise DataGap("nothing_kept", f"no momentum burst was kept up to {today:%d %b %Y}")
    ready, left = later(ctx, held, today, given.after, given.market)
    young = [r for r in held if left.get(r["id"]) == YOUNG]
    lost = [[r["symbol"], r["setup_day"], left[r["id"]]] for r in held
            if r["id"] in left and left[r["id"]] != YOUNG]  # fmt: skip
    if not ready:
        return Answer(
            headline=f"No setup can be judged yet: {len(young)} are too young and {len(lost)} have "
            "no usable prices.",
            facts=[Fact(label="Kept", value=len(held)), Fact(label="Too young", value=len(young))],
            tables=_left(lost), output_class="calculation", as_of=today, market=given.market,
            status="partial", reason_code="none_judged",
            data={"judged": 0, "young": len(young), "left_out": len(lost)},
        )  # fmt: skip
    records, summary = _judge(ctx, ready, given)
    return _answer(given, today, ready, records, summary, len(young), lost)


YOUNG = "too young"


def later(
    ctx: Context, held: list[dict], today: date, days: int, market: str
) -> tuple[list[dict], dict[UUID, str]]:
    """Each setup with its prices up to now, in today's share count, and why others have none."""
    first = min(r["setup_day"] for r in held)
    sessions = list(ctx.data.trading_days(first, today, market=market))
    symbols = sorted({r["symbol"] for r in held})
    ctx.progress("Getting the prices since then")
    bars, gaps = corrected_only(
        *ctx.data.many_bars(symbols, first - timedelta(10), today, market=market, known_on=today)
    )
    ready, left = [], {}
    for row in held:
        due = [d for d in sessions if d > row["setup_day"]][:days]
        if len(due) < days:
            left[row["id"]] = YOUNG
        elif row["symbol"] in gaps:
            left[row["id"]] = gaps[row["symbol"]].reason
        elif missing := _missing(bars[row["symbol"]], [row["setup_day"], *due]):
            left[row["id"]] = f"no price of {missing:%d %b %Y}"
        else:
            shares = _shares(ctx, row, today, market)
            ready.append({**row, "bars": bars[row["symbol"]], "due": due, "shares": shares})
    return ready, left


def _missing(bars: Bars, due: list[date]) -> date | None:
    there = {r.day for r in bars.rows}
    return next((d for d in due if d not in there), None)


def _shares(ctx: Context, row: dict, today: date, market: str) -> float:
    """Shares held now for each one of then."""
    actions = ctx.data.actions(row["symbol"], market=market, known_on=today)
    return math.prod(a.value for a in actions if a.kind in ("split", "bonus")
                     and row["setup_day"] < a.ex_day <= today)  # fmt: skip


def _judge(ctx: Context, ready: list[dict], given: ResultsInput) -> tuple[list[dict], dict]:
    """Records of the original's own book, in the order of `ready`, and its summary."""
    alias = {f"S{n:04}": r for n, r in enumerate(ready)}
    candidates = [
        {**r["facts"], "symbol": a, "date": r["setup_day"].isoformat(),
         **{k: r["facts"][k] / r["shares"] for k in ("entry_reference", "stop_reference")}}
        for a, r in alias.items()
    ]  # fmt: skip
    prices = {a: original.rows(r["bars"]) for a, r in alias.items()}
    files = {"kept.json": {"candidates": candidates}, "prices.json": prices}
    where = ["--model-book", BOOK, "--output-dir", "."]
    ctx.progress("Judging each with the original")
    made = original.written(
        SKILL, SCRIPT, ["ingest", "--screener-json", f"{original.FILES}/kept.json", *where], files
    )
    days = sorted({3, given.after})
    made = original.written(
        SKILL, SCRIPT, ["update", "--prices-json", f"{original.FILES}/prices.json", "--horizons",
                        ",".join(map(str, days)), *where], files, begin={BOOK: made[BOOK]},
    )  # fmt: skip
    records = [json.loads(line) for line in made[BOOK].decode().splitlines()]
    # Its summary always reads the result after five days, so the chosen one is given that name.
    chosen = [{**r, "outcomes": {**r["outcomes"], "5d": r["outcomes"][f"{given.after}d"]}}
              for r in records]  # fmt: skip
    book = "\n".join(json.dumps(r) for r in chosen).encode()
    made = original.written(
        SKILL, SCRIPT, ["summarize", "--group-by", ",".join(GROUPS), "--min-sample",
                        str(given.least), *where], {}, begin={BOOK: book},
    )  # fmt: skip
    by_name = {r["symbol"]: r for r in chosen}
    return [by_name[a] for a in alias], original.read(made, "stockbee_setup_fluency_summary")


def sold_at(row: dict, stop: float) -> float | None:
    """At the stop, or at the opening when that was already below it."""
    after = (b for b in row["bars"].rows if b.day in row["due"])
    hit = next((b for b in after if b.low <= stop), None)
    return None if hit is None else round(min(hit.open, stop), 2)


def _answer(
    given: ResultsInput, today: date, ready: list[dict], records: list[dict], summary: dict,
    young: int, lost: list[list],
) -> Answer:  # fmt: skip
    rows = []
    for row, record in zip(ready, records, strict=True):
        end = record["outcomes"]["5d"]
        rows.append([
            row["symbol"], row["setup_day"], record["rating"], round(record["entry_reference"], 2),
            round(record["stop_reference"], 2), end["forward_return_pct"], end["mfe_pct"],
            end["mae_pct"], sold_at(row, record["stop_reference"]), row["decision"] or "none",
            WORDS[record["overall_outcome"]],
        ])  # fmt: skip
    rows.sort(key=lambda r: (r[1], r[0]), reverse=True)
    whole, money = summary["overall"], ready[0]["bars"].currency
    groups = [[GROUPS[kind], _plain(g["group"]), g["sample_size"], g["win_rate_pct"],
               g["avg_5d_return_pct"], g["avg_5d_mae_pct"], g["stop_hit_rate_pct"]]
              for kind, held in summary["groups"].items() for g in held]  # fmt: skip
    ideas = [[_plain(c["group"]), "looks better" if c["action"] == "promote" else "looks worse",
              c["evidence"]["sample_size"]] for c in summary["rule_candidates"]]  # fmt: skip
    after = f"After {given.after} days"
    tables = [
        Table(title="Your setups, newest first", rows=rows[:SHOWN],
              columns=["Share", "Day", "Grade", "Close that day", "Stop", after, "Best on the way",
                       "Worst on the way", "Sold at, if stopped", "Your decision", "Outcome"],
              units=["", "", "", money, money, "%", "%", "%", money, "", ""]),
        Table(title="Which kinds worked", rows=groups,
              columns=["Kind", "Group", "Setups", "Worked", after, "Worst on the way",
                       "Stopped out"], units=["", "", "", "%", "%", "%", "%"]),
        Table(title="Groups to look at by hand", columns=["Group", "The original says", "Setups"],
              rows=ideas),
        *_left(lost),
    ]  # fmt: skip
    notes = [
        "Measured from the close of the day of the setup, without charges. After a stop the share "
        "is counted as stopped out, whatever it did later.",
        "A few setups show nothing: a group of five can look good by chance. Look at the charts "
        "of a group before you change a rule.", US_TUNED,
    ]  # fmt: skip
    if len(rows) > SHOWN:
        notes.insert(0, f"{len(rows) - SHOWN} older setups are counted and not shown.")
    won = sum(r[-1] in ("worked", "strong") for r in rows)
    part = f" {young} more are too young." if young else ""
    part += f" {len(lost)} could not be judged." if lost else ""
    return Answer(
        headline=f"{won} of {len(rows)} setups worked after {given.after} trading days.{part}",
        facts=[
            Fact(label="Judged", value=len(rows)), Fact(label="Worked", value=won),
            Fact(label="Average result", value=whole["avg_5d_return_pct"], unit="%", how=after),
            Fact(label="Middle result", value=whole["median_5d_return_pct"], unit="%", how=after),
            Fact(label="Stopped out", value=whole["stop_hit_rate_pct"], unit="%"),
            Fact(label="Too young", value=young), Fact(label="Could not be judged",
                                                       value=len(lost)),
        ],
        tables=[t for t in tables if t.rows], notes=notes, output_class="calculation",
        as_of=today, market=given.market,
        data={"judged": len(rows), "worked": won, "young": young, "left_out": len(lost),
              "outcomes": {f"{r[0]} {r[1]}": r[-1] for r in rows}, "ideas": ideas},
        status="partial" if lost else "ok", reason_code="not_all_judged" if lost else "",
    )  # fmt: skip


def _left(lost: list[list]) -> list[Table]:
    return [Table(title="Not judged and why", columns=["Share", "Day", "Why"],
                  rows=lost)] if lost else []  # fmt: skip


def _plain(text: str) -> str:
    return text.replace("_", " ").lower() if "_" in text else text
