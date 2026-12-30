"""What the research capabilities share: saved filings and their pieces."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from typing import Annotated
from uuid import UUID

from pydantic import Field

from finbuzz.core.contracts import SourceRef
from finbuzz.data.contracts import DataGap
from finbuzz.files import store
from finbuzz.harness.claims import Passage
from finbuzz.memory import evidence
from finbuzz.memory.records import Found, today
from finbuzz.memory.search import Recall
from finbuzz.services.kit import CannotDo, Context

SERVICE = "Company & IPO Research"
KINDS = {
    "annual report": "annual_report", "results": "results", "call transcript": "transcript",
    "offer document": "offer_document", "exchange notice": "notice", "other": "filing",
}  # fmt: skip
"""What a user chooses, and what the evidence store calls it."""
FILINGS = tuple(KINDS.values())
NAMES = {v: k for k, v in KINDS.items()}
Saved = Annotated[str, Field(
    min_length=2, max_length=200,
    description="The saved filing: symbol and period, such as INFY FY2025, its title, or its id",
)]  # fmt: skip
_ABOUT = (
    "SELECT d.id, d.kind, d.title, d.symbol, d.market, d.period, d.source, d.ai_process, "
    "d.published_on, d.known_from, "
    "(SELECT count(*) FROM chunks c WHERE c.document_id = d.id) AS pieces, "
    "(SELECT count(DISTINCT c.page) FROM chunks c WHERE c.document_id = d.id) AS pages, "
    "(SELECT e.name FROM mentions m JOIN entities e ON e.id = m.entity_id "
    " WHERE m.document_id = d.id AND e.kind = 'company' "
    " AND starts_with(lower(d.title), lower(e.name)) "
    " ORDER BY length(e.name) DESC LIMIT 1) AS company FROM documents d"
)


def cite(ctx: Context, source: SourceRef, ai_process: bool) -> None:
    """The rights as they are now. A copy may have become stricter since it was saved."""
    ctx.source(store.text_of(source, ai_process))


def cited(ctx: Context, rows: Sequence[dict]) -> None:
    """Also when no more than their titles are shown: a title holds what the filing says."""
    for row in rows:
        cite(ctx, SourceRef.model_validate(row["source"]), row["ai_process"])


def listed(
    ctx: Context, symbols: Sequence[str] = (), known_on: date | None = None
) -> list[dict]:  # fmt: skip
    """The saved filings, newest first."""
    with ctx.space() as conn:
        return conn.execute(
            f"{_ABOUT} WHERE d.kind = ANY(%s) AND (%s::text[] IS NULL OR d.symbol = ANY(%s)) "
            "AND d.known_from <= %s ORDER BY d.known_from DESC, d.title, d.id",
            (list(FILINGS), list(symbols) or None, list(symbols), known_on or today()),
        ).fetchall()


def one(ctx: Context, asked: str, known_on: date | None = None) -> dict:
    """The filing with this title, symbol and period, or start of an id. Its source is noted."""
    words = asked.casefold().split()
    held = listed(ctx)
    rows = [d for d in held if str(d["id"]).startswith("".join(words))]
    rows = rows or [d for d in held if " ".join(words) == d["title"].casefold()]
    rows = rows or [d for d in held if set(words) <= _called(d)]
    if len(rows) != 1:
        named = "; ".join(d["title"] for d in (rows or held)[:5])
        cited(ctx, (rows or held)[:5])
        if not held:
            why = "no filing is saved yet. Add the file, then use Save a filing as evidence"
        elif not rows:
            why = f"no saved filing is called {asked}. Saved are: {named}"
        else:
            why = f"more than one saved filing fits {asked}: {named}. Write more of the title"
        raise CannotDo(why, "no_filing")
    if known_on and rows[0]["known_from"] > known_on:
        raise DataGap(
            "not_yet_known", f"this filing was not known on {known_on:%d %b %Y}: it counts from "
            f"{rows[0]['known_from']:%d %b %Y}"
        )  # fmt: skip
    cite(ctx, SourceRef.model_validate(rows[0]["source"]), rows[0]["ai_process"])
    return rows[0]


def _called(row: dict) -> set[str]:
    about = f"{row['title']} {row['symbol']} {row['period']} {NAMES[row['kind']]}"
    return set(about.casefold().split())


def pieces(ctx: Context, document_id: UUID) -> list[dict]:
    """number, section, page and text, in the order of the document."""
    with ctx.space() as conn:
        return conn.execute(
            "SELECT number, section, page, text FROM chunks WHERE document_id = %s ORDER BY number",
            (document_id,),
        ).fetchall()


def pages(rows: Sequence[dict]) -> dict[int, str]:
    """The text of each page, to look a quote up in."""
    found: dict[int, str] = {}
    for row in rows:
        if row["page"]:
            found[row["page"]] = f"{found.get(row['page'], '')} {row['text']}".strip()
    return found


def look(
    ctx: Context, question: str, *, symbols: Sequence[str] = (), known_on: date | None = None,
    kinds: Sequence[str] = FILINGS, room: int = 3000, for_model: bool = False,
    only: UUID | None = None,
) -> Recall:  # fmt: skip
    """The passages that fit a question best, also those that no model may read. `only`: of this
    filing."""
    held = evidence.search(
        ctx, question, known_on, kinds=kinds, symbols=symbols or None, budget_tokens=room,
        for_model=for_model,
    )  # fmt: skip
    if only:
        held = replace(held, found=[f for f in held.found if f.id == only],
                       left_out=[f for f in held.left_out if f.id == only])  # fmt: skip
    for found in held.found:
        cite(ctx, found.source, found.ai_process)
    return held


def passages(ctx: Context, found: Sequence[Found]) -> list[Passage]:
    """Search results as something a statement may rest on, each under a short name."""
    known = {str(d["id"]): d for d in listed(ctx)}
    made = []
    for n, f in enumerate(found, 1):
        about = known.get(str(f.id), {})
        names = (about.get("company") or "", about.get("symbol", ""))
        made.append(Passage(
            ref=f"p{n}", text=f.text, page=int(f.page) if f.page else None, title=f.title,
            section=f.section, period=about.get("period", ""), names=tuple(n for n in names if n),
        ))  # fmt: skip
    return made
