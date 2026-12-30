"""What management said it would do, with the page, and what came of it."""

from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import uuid5

from pydantic import Field

from finbuzz.core.contracts import SourceRef
from finbuzz.data.contracts import DataGap
from finbuzz.harness.claims import Checked, Passage
from finbuzz.models import prompts
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.research import future, stated, targets
from finbuzz.services.research.common import SERVICE, Saved, cite, cited, listed, one, pieces
from finbuzz.services.saving import TYPED, ask_first, local_day, readable, save
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import signs

PROMPT = "research.promises"
prompts.SEEDS[PROMPT] = f"""\
You list what the management of a company says it will do or reach in the future: plants, products,
debt, growth, spending, payments to shareholders. Take only what the company itself undertakes or
aims at, never what has already happened, what others will do, or a general hope. The quote must
hold the promise itself with its amount and date, when it has them. At most eight for each request.
{stated.RULES}"""
AT_ONCE = 9_000
"""Letters of passages in one request. More does not fit the free plan of Groq."""
MOST_REQUESTS = 8
NO_FUTURE = "its quote says nothing about the future"


class DocumentInput(Given):
    filing: Saved
    year_ends: int = Field(3, ge=1, le=12, description="Last month of its financial year")


@capability(
    id="research.find_promises", service=SERVICE, title="Find promises in a filing",
    does="Lists what management said it would do, each with its own words and the page, and saves "
    "it so that later results can be held against it", items=("N-10",), writes=True, private=True,
    keeps_rights=True, slow=True, example={"filing": "INFY FY2025"},
)  # fmt: skip
def find_promises(ctx: Context, given: DocumentInput) -> Answer:
    document = one(ctx, given.filing)
    if not document["ai_process"]:
        raise DataGap(
            "right_missing:ai_process", "no model may read this filing, because its file is marked "
            "for this computer only", "not_entitled"
        )  # fmt: skip
    fitting, formal = future.places(pieces(ctx, document["id"]))
    if not fitting:
        raise DataGap("no_promise", "this filing does not speak of the future anywhere")
    batches, left = _batches(fitting)
    kept, struck, notes, models = [], [], [], set()
    for n, batch in enumerate(batches, 1):
        ctx.progress(f"Reading part {n} of {len(batches)}")
        found = stated.ask(
            ctx, "structured", PROMPT, {"company": document["company"] or document["symbol"]},
            [_passage(document, p) for p in batch], year_ends=given.year_ends, opinions=True,
        )  # fmt: skip
        for c in found.kept:
            says_so = targets.FUTURE.search(c.claim.quote)
            (kept if says_so else struck).append(
                c if says_so else Checked(c.claim, c.passage, (NO_FUTURE,))
            )
        struck += found.struck
        models.add((found.model, found.qualified))
    notes += [f"{m} chose the sentences. It has not passed an exam for this."
              for m, qualified in sorted(models) if not qualified]  # fmt: skip
    if left:
        notes.append(f"{left} parts that speak of the future less clearly were not read: the "
                     "filing is too long for one run.")  # fmt: skip
    if formal:
        notes.append(f"{formal} parts were passed over that the law asks for, such as the notice "
                     "of the meeting and the notes to the accounts.")  # fmt: skip
    saved = _save(ctx, document, kept, given.year_ends)
    judged = stated.Stated(kept, struck)
    rest = f" {len(struck)} sentences were struck out." if struck else ""
    rest += f" {left} parts of the filing were not read." if left else ""
    return Answer(
        headline=(f"{len(kept)} promises were found and saved." if kept
                  else "No promise with proof was found.") + rest,
        facts=[
            Fact(label="Promises saved", value=len(kept)),
            Fact(label="With an amount and a day", value=sum(bool(s["aim"] and s["due_on"])
                 for s in saved), how="only these can be checked by code"),
            Fact(label="Struck out", value=len(struck)),
            Fact(label="Parts not read", value=left),
        ],
        tables=stated.tables(judged, "Promises"), notes=[*judged.note(), *notes],
        output_class="commentary", data={"promises": saved}, market=document["market"],
        status="partial" if left or struck else "ok",
        reason_code="parts_not_read" if left else "struck_out" if struck else "",
    )  # fmt: skip


def _batches(fitting: list[dict]) -> tuple[list[list[dict]], int]:
    batches: list[list[dict]] = [[]]
    for piece in fitting:
        if batches[-1] and sum(len(p["text"]) for p in batches[-1]) + len(piece["text"]) > AT_ONCE:
            batches.append([])
        batches[-1].append(piece)
    return batches[:MOST_REQUESTS], sum(len(b) for b in batches[MOST_REQUESTS:])


def _passage(document: dict, piece: dict) -> Passage:
    return Passage(
        ref=f"p{piece['number'] + 1}", text=piece["text"], page=piece["page"],
        title=document["title"], section=piece["section"], period=document["period"],
        names=tuple(x for x in (document["company"] or "", document["symbol"]) if x),
    )  # fmt: skip


def _save(ctx: Context, document: dict, kept: list[Checked], year_ends: int) -> list[dict]:
    def do(conn, key: str) -> dict:
        rows = []
        for c in kept:
            t = targets.read(c.claim.quote, year_ends)
            row = {
                # The same words of the same filing are one promise, however often they are found.
                "id": uuid5(document["id"], " ".join(c.claim.quote.lower().split())),
                "document_id": document["id"], "symbol": document["symbol"],
                "market": document["market"], "page": c.passage.page, "section": c.passage.section,
                "says": c.claim.says.strip()[:1000], "quote": c.claim.quote.strip()[:2000],
                "due_on": t.due_on, "measure": t.measure, "aim": t.aim, "at_most": t.at_most,
                "target": t.value, "step": t.step,
            }  # fmt: skip
            names = ", ".join(row)
            conn.execute(
                f"INSERT INTO promises (tenant_id, {names}) VALUES (%s{', %s' * len(row)}) "
                "ON CONFLICT DO NOTHING", (ctx.tenant_id, *row.values()),
            )  # fmt: skip
            rows.append(readable(row))
        return {"rows": rows}

    return save(ctx, "promises", do)["rows"]


# What came of them


class PromisesInput(Given):
    symbol: Symbol = Field(description="Exchange symbol of the company, such as INFY")
    known_on: date | None = Field(None, description="As it stood on this day. Empty: today")


@capability(
    id="research.promises", service=SERVICE, title="What came of the promises",
    does="Holds each saved promise of a company against its later figures. Where no figure can "
    "judge it, you decide", items=("N-10",), private=True, example={"symbol": "INFY"},
)  # fmt: skip
def promises(ctx: Context, given: PromisesInput) -> Answer:
    rows = _saved(ctx, given)
    today = given.known_on or local_day(rows[0]["market"])
    figures, gap = _figures(ctx, rows, given)
    judged = [(r, *_judge(r, figures, today, given.known_on)) for r in rows]
    many = {k: sum(j == k for _, j, _ in judged) for k in _ORDER}
    open_ = many["due, not judged"]
    notes = [
        "Whether management is to blame is not judged. A promise in words, such as a new plant, "
        "is judged by you: use Judge a promise.",
    ]
    if gap:
        notes.append(f"No later figure could be used: {gap}.")
    if any(r["figure"] for r, *_ in judged if "figure" in r):
        notes.append("A figure counts for the year that ends on the promised day.")
    return Answer(
        headline=f"{many['reached']} reached, {many['missed']} missed, {open_} due but not judged "
        f"and {many['not yet due']} not yet due, of {len(rows)}.",
        facts=[Fact(label=k.capitalize(), value=many[k]) for k in _ORDER],
        tables=[Table(
            title="Promises, those that are due first",
            columns=["Outcome", "Promise", "Words of the filing", "Page", "Due", "Aim", "Came to",
                     "Why", "Id"],
            rows=[
                [j, r["says"], r["quote"], r["page"] or "not known", r["due_on"] or "no day given",
                 _aim(r), r.get("came_to"), why, str(r["id"])[:8]]
                for r, j, why in sorted(judged, key=lambda x: _ORDER.index(x[1]))
            ],
        )],
        notes=notes, output_class="commentary", market=rows[0]["market"],
        data={"promises": [{"id": str(r["id"]), "outcome": j, "due_on": r["due_on"]}
                           for r, j, _ in judged]},
        status="partial" if open_ else "ok", reason_code="not_all_judged" if open_ else "",
    )  # fmt: skip


_ORDER = ("missed", "due, not judged", "reached", "partly reached", "dropped", "no day given",
          "not yet due")  # fmt: skip
_VERDICTS = {"kept": "reached", "partly": "partly reached", "broken": "missed",
             "dropped": "dropped"}  # fmt: skip


def _saved(ctx: Context, given: PromisesInput) -> list[dict]:
    with ctx.space() as conn:
        rows = conn.execute(
            "SELECT p.*, d.source, d.ai_process, d.known_from FROM promises p "
            "JOIN documents d ON d.id = p.document_id WHERE p.symbol = %s "
            "AND d.known_from <= coalesce(%s::date, 'infinity') ORDER BY p.due_on, p.id",
            (given.symbol, given.known_on),
        ).fetchall()
    if not rows:
        raise DataGap("no_promise", _what_to_do(ctx, given))
    for row in rows:
        cite(ctx, SourceRef.model_validate(row.pop("source")), row["ai_process"])
    return rows


def _what_to_do(ctx: Context, given: PromisesInput) -> str:
    filings = [d for d in listed(ctx) if d["symbol"] == given.symbol
               and not (given.known_on and d["known_from"] > given.known_on)]  # fmt: skip
    begun = f"nothing that the board of {given.symbol} promised is saved here"
    if filings:
        cited(ctx, filings[:1])
        return (f"{begun} yet. What to do: start Find promises in a filing with "
                f"{signs(filings[0]['title'])}, which is saved here")  # fmt: skip
    return (f"{begun}, because no filing of it is. What to do: save its annual report with Save "
            "a filing as evidence, then start Find promises in a filing")  # fmt: skip


def _figures(ctx: Context, rows: list[dict], given: PromisesInput) -> tuple[list, str]:
    names = {n for r in rows for n in targets.needed(r["measure"], r["aim"])}
    if not names:
        return [], ""
    try:
        return ctx.data.figures(
            given.symbol, sorted(names), market=rows[0]["market"], known_on=given.known_on
        ), ""  # fmt: skip
    except DataGap as gap:
        return [], gap.reason


def _judge(row: dict, figures: list, today: date, known_on: date | None) -> tuple[str, str]:
    row["figure"] = False
    if row["verdict"] and (known_on is None or row["verdict_on"] <= known_on):
        return _VERDICTS[row["verdict"]], f"you decided: {row['verdict_why']}"
    if row["due_on"] is None:
        return "no day given", "the words name no day"
    if row["due_on"] > today:
        return "not yet due", ""
    target = targets.Target(
        row["due_on"], row["measure"], row["aim"], row["at_most"], row["target"], row["step"]
    )
    value = targets.reached(target, figures) if row["aim"] else None
    if value is None:
        why = "no figure of that year is known yet" if row["aim"] else "it has no single amount"
        return "due, not judged", why
    row["figure"], row["came_to"] = True, float(round(value, 2))
    return ("reached" if targets.met(target, value) else "missed"), "by the later figure"


def _aim(row: dict) -> str:
    if not row["aim"]:
        return "in words"
    way = "at most" if row["at_most"] else "at least"
    unit = {"level": "", "growth": "% growth", "margin": "%"}[row["aim"]]
    return f"{row['measure']} {way} {row['target'].normalize():f}{unit}"


class JudgeInput(Given):
    promise: str = Field(
        min_length=6, max_length=200, description="Some words of the promise as listed, or its id"
    )
    verdict: Literal["kept", "partly", "broken", "dropped"] = Field(
        description="What came of it. dropped: management no longer speaks of it"
    )
    why: str = Field(min_length=3, max_length=1000, description="What shows it, in your words")


@capability(
    id="research.judge_promise", service=SERVICE, title="Judge a promise",
    does="Saves what came of a promise that no figure can judge", items=("N-10",), writes=True,
    private=True, keeps_rights=True,
    example={"promise": "new plant at Pune", "verdict": "kept", "why": "The plant runs"},
)  # fmt: skip
def judge(ctx: Context, given: JudgeInput) -> Answer:
    with ctx.space() as conn:
        rows = conn.execute(
            "SELECT id, says, market, verdict, verdict_on, made_from FROM promises "
            "WHERE starts_with(id::text, %(it)s) OR position(%(it)s in lower(says)) > 0 LIMIT 2",
            {"it": given.promise.strip().lower()},
        ).fetchall()
    if len(rows) != 1:
        raise CannotDo(
            "no single saved promise has these words. Copy them from What came of the promises"
        )
    [row] = rows
    if row["verdict"] and row["verdict"] != given.verdict:
        before = (f"You judged this promise on {row['verdict_on']:%d %b %Y} as {row['verdict']}, "
                  f"and now as {given.verdict}")  # fmt: skip
        ask_first(ctx, "judgement", lambda _: ({before: before}, ""))

    def do(conn, key: str) -> dict:
        conn.execute(
            "UPDATE promises SET verdict = %s, verdict_why = %s, verdict_on = %s WHERE id = %s",
            (given.verdict, given.why, local_day(row["market"]), row["id"]),
        )
        return {"id": str(row["id"])}

    save(ctx, "judge", do, TYPED)
    ctx.own("your judgement")
    return Answer(headline="Saved.", facts=[Fact(label="Outcome", value=_VERDICTS[given.verdict])],
                  output_class="data", data={"id": str(row["id"])})  # fmt: skip
