"""The summary of a day: what your portfolios did, what waits for you, and what went wrong."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from pydantic import Field

from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.harness import approvals
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability, plain
from finbuzz.services.portfolio import limits, store
from finbuzz.services.portfolio.book import Book, load
from finbuzz.services.portfolio.health import notes as doubts
from finbuzz.services.portfolio.told import SOURCES, TITLE, Sentence, tell
from finbuzz.services.priced import corrected_only
from finbuzz.services.risk.common import MONEY
from finbuzz.services.risk.own import Compared, of_books
from finbuzz.services.saving import local_day

SERVICE = "Reports & Evidence"
UNSURE = Rights(store=True, display_owner=True, derive=True, ai_process=False)
"""For words that may quote a private file: they are for the owner and never for a model."""
LOOK_BACK = 20
MOST_MOVES = 10
HUNDRED = Decimal(100)
TOGETHER = "Together they break the limit for one share that you saved under Risk limits."
IN_WORDS: tuple[Sentence, ...] = (
    ("This portfolio is worth {}.", ["Value"]),
    ("The change since the close before is {}.", ["Change since the close before"]),
)


class DailyInput(Given):
    portfolios: list[str] = Field(
        default=[], max_length=20, description="Names of portfolios; empty for all"
    )


@capability(
    id="report.daily", service=SERVICE, title="Daily summary",
    does="The last day of your portfolios, limits that broke, questions that wait for you, and "
         "work that failed",
    items=("X-AT-065",), private=True, example={"portfolios": ["Main"]},
)  # fmt: skip
def daily(ctx: Context, given: DailyInput) -> Answer:
    names = list(dict.fromkeys(given.portfolios)) or _names(ctx)
    books = [load(ctx, name) for name in names]
    moved = {m: _moves(ctx, [b for b in books if b.market == m], m)
             for m in sorted({b.market for b in books})}  # fmt: skip
    asked, runs = _open(ctx)
    rows: dict[str, list[list]] = {}
    movers, broken, told, above = [], 0, [], []
    for book in books:
        change = _change(book, moved[book.market])
        checked = limits.check(book, book.limits)
        _, bad, unknown = limits.counts(checked)
        account = of_books(ctx, book)
        bad += account.is_broken
        unknown += account.state == "not verified"
        above += [f"{book.title}: {account.says}"] if account.is_broken else []
        broken += bad > 0
        rows.setdefault(MONEY[book.market], []).append(
            [book.title, limits.two(book.total), change, book.as_of, bad, unknown]
        )
        movers += _largest(book, moved[book.market])
        told.append((book, _told(book, change)))
    movers.sort(key=lambda r: -abs(r[2]))
    all_ = _all_of_one(ctx, books)
    above += [f"All of these portfolios together: {one.says}" for one in all_ if one.is_broken]
    unsure = next((b.unsure for b in books if b.unsure), "")
    unsure = unsure or (
        "no_prices" if any(r[2] is None for held in rows.values() for r in held) else ""
    )
    failed = [r for r in runs if r["status"] == "failed"]
    return Answer(
        headline=_headline(books, broken, len(asked), len(failed))
        + (f" {TOGETHER}" if not broken and any(one.is_broken for one in all_) else ""),
        facts=[
            Fact(label="Portfolios with a broken limit", value=broken),
            *([Fact(label="Limit for one share, all portfolios together", value=_worst(all_))]
              if all_ else []),
            Fact(label="Waits for your yes", value=len(asked)),
            Fact(label="Runs of the last day", value=len(runs)),
            Fact(label="Failed or stopped", value=len(failed)),
        ],
        tables=[
            *_together(told),
            *(Table(title="Your portfolios today", rows=held, units=["", money, money, "", "", ""],
                    columns=["Portfolio", "Value", "Change since the close before", "Last close",
                             "Limits broken", "Limits not verified"])
              for money, held in rows.items()),
            *([Table(title="Largest moves", units=["", "", "%", ""], rows=movers[:MOST_MOVES],
                     columns=["Portfolio", "Symbol", "Move", "Day"])] if movers else []),
            *([Table(title="Questions", columns=["Question", "Asked at"],
                     rows=[[a["says"], a["asked_at"][:16]] for a in asked])] if asked else []),
            *([Table(title="Failed or stopped", columns=["What", "Reason"],
                     rows=[[r["title"], r["reason"]] for r in failed])] if failed else []),
        ],
        notes=[
            "The change compares the last two closing prices, corrected for splits. Dividends are "
            "not counted.", *above,
            *(["Some portfolios have no limits of their own, so none of those can break."]
              if any(not b.limits for b in books) else []),
            *dict.fromkeys(n for b in books for n in doubts(b)),
        ],
        status="partial" if unsure else "ok", reason_code=unsure,
        as_of=min((b.as_of for b in books if b.as_of), default=None),
        market=books[0].market,
        data={"broken": broken, "waiting": len(asked), "failed": len(failed)},
    )  # fmt: skip


def _names(ctx: Context) -> list[str]:
    def read() -> dict:
        with ctx.space() as conn:
            return {"names": [r["name"] for r in store.current(conn)
                              if not r["content"].get("plan")]}  # fmt: skip

    names = ctx.step("names", read)["names"]
    if not names:
        raise CannotDo("there is no saved portfolio yet", "no_portfolio")
    return names


def _all_of_one(ctx: Context, books: list[Book]) -> list[Compared]:
    """The limit under Risk limits is one for the whole account, so the same share in several
    portfolios counts together. Each market has an account of its own, and a plan is not owned."""
    owned = [b for b in books if not any(d.plan for d in b.drafts)]
    several = [[b for b in owned if b.market == m] for m in sorted({b.market for b in owned})]
    found = [of_books(ctx, *held) for held in several if len(held) > 1]
    return [one for one in found if one.state]


def _worst(found: list[Compared]) -> str:
    return max((one.state for one in found), key=("kept", "not verified", "broken").index)


def _headline(books: list[Book], broken: int, asked: int, failed: int) -> str:
    return (f"Portfolios: {len(books)}. With a broken limit: {broken}. Questions that wait for "
            f"you: {asked}. Work that failed: {failed}.")  # fmt: skip


def _moves(ctx: Context, books: list[Book], market: str) -> dict[str, dict]:
    """The move of each share between its last two closes, in percent."""
    names = sorted({p.symbol for b in books for p in b.positions if p.live and p.kind != "fund"})

    def read() -> dict:
        since = local_day(market) - timedelta(LOOK_BACK)
        bars, _ = corrected_only(*ctx.data.many_bars(names, since, market=market, adjusted=True))
        return {
            s: {"day": b.rows[-1].day, "percent": 100 * (b.rows[-1].close / b.rows[-2].close - 1)}
            for s, b in bars.items() if len(b.rows) > 1
        }  # fmt: skip

    return ctx.step("moves", read) if names else {}


def _change(book: Book, moved: dict[str, dict]) -> Decimal | None:
    """Money gained or lost since the close before. Nothing when one holding is missing in it."""
    change = Decimal(0)
    for p in book.positions:
        move = moved.get(p.symbol) if not p.why else None
        if p.value is None or move is None or move["day"] != str(p.price_day):
            return None
        before = p.value / (1 + Decimal(str(move["percent"])) / HUNDRED)
        change += p.value - before
    return change.quantize(Decimal("0.01"))


def _told(book: Book, change: Decimal | None) -> list[Table]:
    money = MONEY[book.market]
    return tell(book.as_of, [
        Fact(label="Value", value=limits.two(book.total), unit=money),
        Fact(label="Change since the close before", value=change, unit=money),
    ], IN_WORDS)  # fmt: skip


def _together(told: list[tuple[Book, list[Table]]]) -> list[Table]:
    """The texts of all portfolios as one table, and their sources as another."""
    made = []
    for title in (TITLE, SOURCES):
        held = [(b, t) for b, tables in told for t in tables if t.title == title]
        if held:
            made.append(Table(
                title=title, columns=["Portfolio", *held[0][1].columns],
                rows=[[b.title, *row] for b, t in held for row in t.rows],
            ))  # fmt: skip
    return made


def _largest(book: Book, moved: dict[str, dict]) -> list[list]:
    return [[book.title, p.symbol, round(m["percent"], 2), m["day"]]
            for p in book.positions if not p.why and (m := moved.get(p.symbol))]  # fmt: skip


def _open(ctx: Context) -> tuple[list[dict], list[dict]]:
    """Read once, so that a run that goes on tells the same day."""

    def read() -> dict:
        with ctx.space() as conn:
            asked = approvals.waiting(conn)
            runs = conn.execute(
                "SELECT title, status, reason FROM runs WHERE created_at > now() - interval "
                "'1 day' AND id <> %s AND kind <> 'exam' ORDER BY created_at DESC LIMIT 500",
                (ctx.run.id,),
            ).fetchall()
        _whose(ctx, asked, runs)
        # What a question covers was opened to see whose it is. Only its name is kept here.
        asked = [a | {"given": {"name": a["given"].get("name", "")}} for a in asked]
        return plain({"asked": asked, "runs": runs})

    held = ctx.step("open", read)
    return held["asked"], held["runs"]


def _whose(ctx: Context, asked: list[dict], runs: list[dict]) -> None:
    """The rights of what is named. What cannot be followed back may be anything."""
    drafts = [a["given"].get("draft") for a in asked]
    for draft in drafts:
        if isinstance(draft, dict):
            ctx.take_over(draft.get("sources") or [], [])
    if any(r["status"] == "failed" for r in runs) or not all(isinstance(d, dict) for d in drafts):
        ctx.source(SourceRef(
            provider="you", dataset="your open questions and failed work",
            retrieved_at=datetime.now(UTC), licence_id="own", rights=UNSURE,
        ))  # fmt: skip
