"""Filings as evidence: saved in pieces with their section and page, listed, and searched."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.files import covers, reader, sections, store
from finbuzz.files import finance_words as words
from finbuzz.memory import evidence
from finbuzz.memory.records import Entity, Link, Refused
from finbuzz.services.files import SOME_ID, FileInput, open_file
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.research import filed, owners
from finbuzz.services.research.common import KINDS, NAMES, SERVICE, cited, listed
from finbuzz.services.saving import ask_first, local_day
from finbuzz.services.theses.store import Symbol

MOST_PIECES = 6000
ITSELF = "as the document says"
Kind = Literal[
    "as the document says", "annual report", "results", "call transcript", "offer document",
    "exchange notice", "other",
]  # fmt: skip


class FilingInput(FileInput):
    symbol: Symbol | None = Field(
        None, description="Exchange symbol of the company, such as INFY. Empty for a company that "
        "is not listed yet: it is saved by its name",
    )  # fmt: skip
    kind: Kind = Field(ITSELF, description="What kind of document it is")
    period: str = Field(
        "", max_length=40,
        description="The period it covers, such as FY2025 or Q1 FY2026. Empty: as its first page "
        "says",
    )  # fmt: skip
    published_on: date | None = Field(
        None,
        description="The day it became public. Empty: the day a results page names, else "
        "it counts as known from today only",
    )
    company: str = Field(
        "", max_length=120,
        description="The company as the first page writes it, if Finbuzz does not find it there",
    )  # fmt: skip
    market: Literal["IN", "US"] = Field("IN", description="IN for India, US for the United States")
    year_ends: int = Field(3, ge=1, le=12, description="Last month of its financial year")


@capability(
    id="research.save_filing", service=SERVICE, title="Save a filing as evidence",
    does="Cuts an uploaded report, results, transcript or offer document into sections, and keeps "
    "each piece with its company, period and page, so that answers can cite the page",
    items=("X-CV-1",), writes=True, private=True, slow=True,
    example={"file": SOME_ID, "symbol": "INFY", "kind": "annual report", "period": "FY2025"},
)  # fmt: skip
def save_filing(ctx: Context, given: FilingInput) -> Answer:
    if given.period and words.period(given.period, given.year_ends) is None:
        raise CannotDo("the period is not clear. Write it like FY2025 or Q1 FY2026", "period")
    document = open_file(ctx, given)
    symbol, company, doubts = _company(ctx, given, document)
    kind, notes = _kind(given, document)
    about = str(words.period(given.period, given.year_ends) or "") or covers.period(
        document, given.year_ends
    )
    cut = sections.split(document, company, about)
    if not cut:
        raise CannotDo("no text was found in this file", "no_text")
    if len(cut) > MOST_PIECES:
        raise CannotDo(
            f"the document is too long: {len(document.numbers)} pages in {len(cut):,} pieces, and "
            f"at most {MOST_PIECES:,} can be saved at once. Give the pages you need, such as "
            f"1-{len(document.numbers) // 2}", "too_long"
        )  # fmt: skip
    given = _public_since(given, document, notes)
    _dates(given, kind, about)
    if doubts:
        said = {d.rstrip("."): d.rstrip(".") for d in doubts}
        ask_first(ctx, "filing", lambda _: (said, ""))
    ctx.progress("Saving each piece with its page")
    part = f"pages {given.pages.strip()}" if given.pages.strip() else ""
    title = " ".join(x for x in (company, kind, about, part) if x)
    held = store.source(_file(ctx, given))
    named = owners.read([{"page": p.page, "section": p.section, "text": p.text} for p in cut])
    try:
        saved = evidence.add(
            ctx,
            evidence.Document(
                kind=KINDS[kind], title=title, symbol=symbol, market=given.market,
                period=about, published_on=given.published_on, source=held,
                about=(Entity("company", company),), links=_links(named, company),
            ),
            [evidence.Chunk(p.text, _place(p, about), p.page, document.printed.get(p.page, ""))
             for p in cut],
        )  # fmt: skip
        filed_too = filed.keep(ctx, saved.id, document.filed) if document.filed else 0
    except Refused as reason:
        raise CannotDo(str(reason).capitalize(), "memory:refused") from None
    notes = [*doubts, *notes, *document.said()]
    if given.published_on is None:
        notes.append(
            "You did not give the day it became public, so it counts as known from the day you "
            "saved it. A look at an earlier day does not see it."
        )
    if not saved.ai_process:
        notes.append(
            "No model reads this text, because the file is marked for this computer only. "
            "Searching and comparing still work."
        )
    notes.append("Deleting the file does not delete this text. Use Delete from memory for that.")
    unread, unsure = (
        {page for code, page in document.notes if code == which} for which in ("no_text", "unsure")
    )
    why = "company_not_confirmed" if doubts else "pages_without_text" if unread else ""
    why = why or ("figures_not_sure" if unsure else "")
    return Answer(
        headline=f"{title} was {'saved' if saved.new else 'already saved'} in {saved.pieces} "
        f"pieces from {len({p.page for p in cut})} pages."
        + (f" {len(unread)} pages have no text that can be read." if unread else "")
        + (f" On {len(unsure)} scanned pages some figures are missing, because they were not clear."
           if unsure else "")
        + (" That it is about this company is not confirmed by the data." if doubts else ""),
        facts=[
            Fact(label="Pieces", value=saved.pieces),
            Fact(label="Pages with text", value=len({p.page for p in cut})),
            Fact(label="Pages without text", value=len(unread)),
            Fact(label="Tables", value=sum(p.kind == "table" for p in cut)),
            *([Fact(label="Figures for the accounts", value=filed_too, how="Fair value, the "
                    "company report and the accounts check can use them")] if filed_too else []),
            Fact(label="Promoters named", value=len(named.owners),
                 how="Companies with the same promoter compares them"),
            Fact(label="Id", value=str(saved.id)[:8], how="Use this to open, compare or delete it"),
        ],
        tables=[_contents(cut)], notes=notes, output_class="data", market=given.market,
        status="partial" if why else "ok", reason_code=why,
        data={"document": str(saved.id), "company": company, "symbol": symbol, "period": about,
              "kind": kind, "figures": filed_too,
              "promoters": [{"name": o.name, "percent": o.percent, "page": o.page}
                            for o in named.owners],
              "pieces": saved.pieces, "new": saved.new},
    )  # fmt: skip


def _links(named: owners.Read, company: str) -> tuple[Link, ...]:
    """So that a search for a promoter also finds the filings of each of their companies."""
    return tuple(
        Link(Entity("company" if owners.is_firm(o.name) else "person", owners.written(o.name)),
             "promoter of", Entity("company", company))
        for o in named.owners if not o.holds_none
    )  # fmt: skip


def _file(ctx: Context, given: FilingInput) -> store.File:
    return store.read(ctx.db, ctx.tenant_id, given.file).about


def _company(
    ctx: Context, given: FilingInput, document: reader.Document
) -> tuple[str, str, list[str]]:
    """The symbol, the name of the company, and what could not be confirmed."""
    front = sections.find_company(document)
    if not given.symbol:
        return _by_name(ctx, given, document, front)
    try:
        known = ctx.data.instrument(given.symbol, given.market)
    except DataGap:
        known = None
    name = given.company.strip() or (known.name if known else front)
    if not name:
        raise CannotDo(
            "neither the data nor the first page says which company this is. Type its name as "
            "the page writes it", "no_company"
        )  # fmt: skip
    if other := sections.another_company(document, name):
        raise CannotDo(
            f"the first page of this file names {other} and not {name}. Choose the right symbol, "
            "or type the company as the page writes it", "another_company"
        )  # fmt: skip
    doubts = []
    if not front:
        doubts.append(
            f"The first page names no company, so that this is about {name} rests on your word."
        )
    if known is None:
        doubts.append(f"The data does not know {given.symbol}, so the symbol was not checked.")
    elif given.company and not _same(given.company, known.name):
        doubts.append(
            f"The data calls {known.symbol} {known.name}. That the file is about the same company "
            "rests on your word."
        )
    return (known.symbol if known else given.symbol), (front or name), doubts


def _by_name(
    ctx: Context, given: FilingInput, document: reader.Document, front: str
) -> tuple[str, str, list[str]]:
    """Without a symbol: that of the results page or of the one share with this name, else none."""
    name = given.company.strip() or front
    if not name:
        raise CannotDo("the first pages do not say which company this is. Type its name as the "
                       "document writes it", "no_company")  # fmt: skip
    if given.company and (other := sections.another_company(document, name)):
        raise CannotDo(f"the first page of this file names {other} and not {name}",
                       "another_company")  # fmt: skip
    if document.filed and document.filed.symbol:
        return document.filed.symbol, front or name, []
    try:
        same = [i for i in ctx.data.find(name, given.market) if _same(i.name, name)]
    except DataGap:
        same = []
    symbol = same[0].symbol if len({i.symbol for i in same}) == 1 else ""
    doubts = [] if front else [f"The first page names no company, so that this is about {name} "
                               "rests on your word."]  # fmt: skip
    return symbol, front or name, doubts


def _kind(given: FilingInput, document: reader.Document) -> tuple[str, list[str]]:
    """What kind it is saved as, and what to say about it."""
    says = covers.kind(document)
    if given.kind == ITSELF:
        return (says, []) if says else ("other", [
            "The first pages do not say what kind of document this is, so it is saved as “other”."
        ])  # fmt: skip
    if says and given.kind != says:
        return given.kind, [f"You chose “{given.kind}”. The first pages read like: {says}."]
    return given.kind, []


def _public_since(given: FilingInput, document: reader.Document, notes: list[str]) -> FilingInput:
    """A company sends its results to the exchange when its board has approved them."""
    day = document.filed.approved_on if document.filed else None
    if given.published_on or day is None or day > local_day(given.market):
        return given
    notes.append(f"Known from {day:%d %b %Y}, the day the board approved the results, as the page "
                 "says.")  # fmt: skip
    return given.model_copy(update={"published_on": day})


def _same(a: str, b: str) -> bool:
    one, two = (" ".join(words.short_name(x).lower().split()) for x in (a, b))
    return one == two


def _dates(given: FilingInput, kind: str, about: str) -> None:
    """A report cannot be public before its period is over."""
    if given.published_on is None:
        return
    if given.published_on > local_day(given.market):
        raise CannotDo("the day it became public lies in the future", "published_on")
    period = words.period(about, given.year_ends) if about else None
    end = period and period.last_day(given.year_ends)
    if end and kind in ("annual report", "results") and given.published_on <= end:
        raise CannotDo(
            f"it cannot have been public on {given.published_on:%d %b %Y}: {about} ends on "
            f"{end:%d %b %Y}", "published_on"
        )  # fmt: skip


def _place(piece: sections.Piece, about: str) -> str:
    """A table can cover other periods than the report. Its piece says so."""
    if piece.period and piece.period != about:
        return " · ".join(x for x in (piece.section, piece.period) if x)
    return piece.section


def _contents(cut: list[sections.Piece]) -> Table:
    first: dict[str, list] = {}
    for p in cut:
        held = first.setdefault(p.section or "without a heading", [p.page, 0])
        held[1] += 1
    return Table(
        title="Sections", columns=["Section", "First page", "Pieces"],
        rows=[[name, page, count] for name, (page, count) in list(first.items())[:200]],
    )  # fmt: skip


# What is saved


class ListInput(Given):
    symbols: list[Symbol] = Field(
        [], max_length=50, description="Only these companies. Empty: all of them"
    )
    known_on: date | None = Field(
        None, description="Only what was public on this day. Empty: today"
    )


@capability(
    id="research.filings", service=SERVICE, title="Saved filings",
    does="Lists the reports, results, transcripts and offer documents you saved", items=(),
    private=True, example={"symbols": ["INFY"]},
)  # fmt: skip
def filings(ctx: Context, given: ListInput) -> Answer:
    rows = listed(ctx, given.symbols, given.known_on)
    cited(ctx, rows)
    ctx.own("your saved filings")
    missing = sorted(set(given.symbols) - {r["symbol"] for r in rows})
    return Answer(
        headline=f"{len(rows)} filing{'' if len(rows) == 1 else 's'} saved."
        + (f" Nothing is saved for {', '.join(missing)}." if missing else "")
        if rows else "No filing is saved. Upload one, then use Save a filing as evidence.",
        tables=[Table(
            title="Newest first",
            columns=["Title", "Symbol", "Kind", "Period", "Known from", "Pages", "Models may read",
                     "Id"],
            rows=[[r["title"], r["symbol"] or "not listed", NAMES[r["kind"]],
                   r["period"] or "not stated", r["known_from"], r["pages"], r["ai_process"],
                   str(r["id"])[:8]] for r in rows],
        )] if rows else [],
        output_class="data",
        data={"filings": [{"id": str(r["id"]), **{k: r[k] for k in ("symbol", "kind", "period",
              "title", "known_from")}} for r in rows], "missing": missing},
        status="partial" if missing else "ok", reason_code="not_saved" if missing else "",
    )  # fmt: skip
