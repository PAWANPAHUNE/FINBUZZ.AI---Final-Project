"""What can be done with an uploaded file. The file is opened in the closed box only."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import UTC, date, datetime
from decimal import localcontext
from uuid import UUID

from pydantic import Field

from finbuzz.files import apart, match, private, reader, sections, store
from finbuzz.files.holdings import Holding, Import, Trade, asset_class
from finbuzz.finance.trades import by_time
from finbuzz.harness import proof, proof_figures, proof_text
from finbuzz.harness.proof_sentence import NO_COMPANY
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability

SERVICE = "Data & Rulebook"
MOST_ROWS = 20_000
"""In a statement. More would hold up the other work of Finbuzz for minutes."""
SOME_ID = "00000000-0000-0000-0000-000000000000"
_FILE = {"widget": "file"}
MOST_NAMED = 10
_TABLES, _ROWS, _COLUMNS, _TEXTS = 5, 50, 12, 40
# Rows that every statement has and that nobody misses.
NORMAL = {
    "the order was not carried out", "the quantity is zero",
    "the same trade is already in this file", "a total of trades, which is not checked",
    "a line of the statement that moves no units",
    "a sum carried from or to another page, not a holding",
}  # fmt: skip


NAMES_OUTSIDE = Field(
    False, description="Look up names that no list on this computer has at Yahoo Finance. "
    "Only the name, symbol or ISIN goes there, never a quantity, price or account",
)  # fmt: skip


class FileInput(Given):
    file: UUID = Field(description="One of your uploaded files", json_schema_extra=_FILE)
    pages: str = Field(
        "", max_length=20,
        description="Only these pages of a long PDF, such as 1-400. Empty: all, up to 1,000",
    )  # fmt: skip


class ReadInput(FileInput):
    page: int | None = Field(None, ge=1, description="Only this page or sheet")


class HoldingsInput(FileInput):
    names_outside: bool = NAMES_OUTSIDE


class ReportInput(FileInput):
    company: str = Field(
        "",
        max_length=120,
        description="The company the file is about, if its first page does not say",
    )
    year_ends: int = Field(3, ge=1, le=12, description="Last month of its financial year")


class CheckInput(ReportInput):
    text: str = Field(
        min_length=1, max_length=20_000, description="The text whose numbers and quotes to check"
    )


class FigureInput(ReportInput):
    metric: str = Field(min_length=2, max_length=80, description="What to look up, such as revenue")
    period: str = Field(max_length=40, description="For example FY2025, Q1 FY2026 or 31 March 2025")
    basis: str = Field(
        "", pattern="^(|consolidated|standalone)$", description="consolidated, standalone or empty"
    )


def open_file(ctx: Context, given: FileInput) -> reader.Document:
    ctx.progress("Reading the file in a closed box")
    try:
        held = store.read(ctx.db, ctx.tenant_id, given.file)
    except store.NoFile as error:
        raise CannotDo(str(error), "no_file") from None
    except store.KeyLost as error:
        raise CannotDo(str(error), "key_lost") from None
    ctx.source(store.source(held.about))
    try:
        return reader.read(held.content, held.password, pages=given.pages, said=ctx.progress)
    except reader.Unreadable as error:
        raise CannotDo(str(error), "unreadable") from None


def _figures(document: reader.Document, given: ReportInput) -> list[proof.Known]:
    """Never under the name of another company: its text would then be proven by this file."""
    if found := sections.another_company(document, given.company):
        raise CannotDo(
            f"the first page of this file names {found} and not {given.company.strip()}. Type the "
            "name as the page writes it, or leave it empty", "another_company"
        )  # fmt: skip
    return proof_figures.read(document, "your file", given.company, year_ends=given.year_ends)


def figures_in(document: reader.Document, given: ReportInput) -> list[proof.Known]:
    known = _figures(document, given)
    if not known:
        raise CannotDo(
            "no figures could be taken from the tables of this file. A table must name its "
            "periods, and the file its company", "no_figures"
        )  # fmt: skip
    return known


# Reading


@capability(
    id="files.read", service=SERVICE, title="Read a file",
    does="Shows the text and the cells of an uploaded file with their page, row and column",
    items=(), private=True, example={"file": SOME_ID},
)  # fmt: skip
def read(ctx: Context, given: ReadInput) -> Answer:
    document = open_file(ctx, given)
    if given.page and given.page not in document.numbers:
        raise CannotDo("the file has no such page")
    tables = [t for t in document.tables if given.page in (None, t.page)]
    texts = [p for p in document.paragraphs if given.page in (None, p.page)]
    notes = document.said()
    if len(tables) > _TABLES or len(texts) > _TEXTS or any(len(t.rows) > _ROWS for t in tables):
        notes.append("Only the first tables, rows and paragraphs are shown.")
    return Answer(
        headline=f"The file has {len(document.numbers)} pages or sheets, {len(document.tables)} "
        f"tables and {len(document.paragraphs)} paragraphs.",
        facts=[
            Fact(label="Pages or sheets", value=len(document.numbers)),
            Fact(label="Tables", value=len(document.tables)),
            Fact(label="Paragraphs", value=len(document.paragraphs)),
        ],
        tables=[*(_cells(t) for t in tables[:_TABLES]), *_texts(texts[:_TEXTS])],
        notes=notes, output_class="data",
    )  # fmt: skip


def _cells(table: reader.Table) -> Table:
    width = min(_COLUMNS, max(len(row) for _, row in table.rows))
    safe = private.hide_table([row for _, row in table.rows])
    return Table(
        title="Cells", columns=["Page", "Row", *(str(i + 1) for i in range(width))],
        rows=[
            [table.page, n, *(row[:width] + [""] * (width - len(row)))]
            for (n, _), row in zip(table.rows[:_ROWS], safe, strict=False)
        ],
    )  # fmt: skip


def _texts(texts: list[reader.Paragraph]) -> list[Table]:
    rows = [[p.page, "heading" if p.heading else "text", private.hide(p.text)[:600]] for p in texts]
    return [Table(title="Text", columns=["Page", "Kind", "Text"], rows=rows)] if rows else []


# Holdings and trades


@capability(
    id="files.holdings", service=SERVICE, title="Import holdings and trades",
    does="Finds the holdings and trades in a statement, matches each security, and compares the "
    "totals of quantity, value and cost that the file states",
    items=(), private=True, example={"file": SOME_ID},
)  # fmt: skip
def import_holdings(ctx: Context, given: HoldingsInput) -> Answer:
    found = holdings_in(ctx, given)
    known = matched(ctx, (*found.holdings, *found.trades), given.names_outside)
    sure = sum(m.by != "none" for m in known.values())
    status, why = _state(found, len(known) - sure)
    days = sorted({h.as_of for h in found.holdings if h.as_of})
    accounts = {r.account for r in (*found.holdings, *found.trades)}
    return Answer(
        headline=f"{len(found.holdings)} holdings and {len(found.trades)} trades were read. "
        f"{sure} of {len(known)} securities were matched.",
        facts=[
            Fact(label="Holdings", value=len(found.holdings)),
            Fact(label="Trades", value=len(found.trades)),
            Fact(label="Securities matched", value=sure),
            Fact(label="Securities not matched", value=len(known) - sure),
            Fact(label="Rows not used", value=len(found.left_out)),
            Fact(label="Cells not read", value=len(found.unread)),
            *([Fact(label="Counted on", value=days[0] if days else "not stated")]
              if found.holdings else []),
            *([Fact(label="Into the journal", value=str(given.file),
                    how="Leads to Holdings into the journal, where you choose which")]
              if found.holdings else []),
        ],
        tables=[
            t.model_copy(update={"rows": private.hide(t.rows, accounts)})
            for t in _import_tables(found, known) if t.rows
        ],
        notes=[
            *found.notes, *unknown_here(known), "No layout has been tried on a real statement "
            "yet. Compare the figures with your statement before you rely on them.",
        ],
        data=private.hide({
            **found.model_dump(mode="json"),
            "matches": [
                {"isin": i, "symbol": s, "name": n, "match": m.model_dump()}
                for (i, s, n), m in known.items()
            ],
        }, accounts),
        status=status, reason_code=why, output_class="data",
        as_of=days[0] if days else None,
    )  # fmt: skip


def holdings_in(ctx: Context, given: FileInput) -> Import:
    return rows_of(open_file(ctx, given))


def rows_of(document: reader.Document) -> Import:
    if sum(len(t.rows) for t in document.tables) > MOST_ROWS:
        raise CannotDo(f"the file has more than {MOST_ROWS:,} rows. Split it first", "too_long")
    try:
        found = apart.holdings(document)
    except apart.TooLong as error:
        raise CannotDo(f"{error}. Split the file and try again", "too_long") from None
    if not found.holdings and not found.trades:
        raise CannotDo(
            "no holdings or trades were found. The file needs a table with a name, symbol or ISIN "
            "and a quantity", "not_recognised"
        )  # fmt: skip
    return found


def matched(
    ctx: Context, rows: Iterable[Holding | Trade], outside: bool = False
) -> dict[tuple, match.Match]:
    """The security of each row, by its ISIN, symbol and name. They are looked up on this computer.
    `outside`: the person lets what is not found there go to a search."""
    ctx.progress("Finding each security")
    asked = dict.fromkeys((r.isin, r.symbol, r.name) for r in rows)

    def look(who: tuple) -> dict:
        found = match.match(lambda text: ctx.data.find_here(text, "IN"), *who)
        if outside and found.by == "none":
            may_go = let_out(ctx, who)
            found = match.match(lambda text: ctx.data.find(text, "IN"), *may_go)
        return found.model_dump()

    def find() -> list[dict]:
        return [look(who) for who in asked]

    matches = ctx.step("match", find)
    return {who: match.Match(**m) for who, m in zip(asked, matches, strict=True)}


def let_out(ctx: Context, who: Iterable[str]) -> list[str]:
    """The person lets these words of a file go to a search. Those with an account number stay."""
    may_go = [text if private.hide(text) == text else "" for text in who]
    ctx.outgoing.let_out(may_go)
    return may_go


def unknown_here(known: dict[tuple, match.Match]) -> list[str]:
    """Says which words would leave this computer, before the person lets them."""
    names = [name or symbol or isin for (isin, symbol, name), m in known.items()
             if m.why == match.NOT_HERE]  # fmt: skip
    if not names:
        return []
    shown = "; ".join(str(private.hide(n)) for n in names[:MOST_NAMED])
    more = f" and {len(names) - MOST_NAMED} more" if len(names) > MOST_NAMED else ""
    return [
        f"No list on this computer has {shown}{more}. Nothing of them was sent out. Tick the field "
        "for names to look up these names, their symbols and ISINs at Yahoo Finance."
    ]


def as_they_happened(trades: list[dict]) -> list[dict]:
    """The trades of `files.holdings` in the order of their days and times. Who uses them keeps
    the day only, so their place says what came first. A file that begins with the newest is
    turned."""
    if trades and trades[0]["at"][:10] > trades[-1]["at"][:10]:
        trades = trades[::-1]
    return by_time(
        trades, lambda t: t["at"][:10],
        lambda t: None if t["at"][11:19] in ("", "00:00:00") else t["at"][11:19],
    )  # fmt: skip


def is_contract(isin: str, name: str, segment: str, expiry: date | str | None) -> bool:
    """An option or a future. It may have the name and the ISIN of its share."""
    return bool(expiry) or asset_class(isin, name, segment) == "derivative"


def _state(found: Import, unmatched: int) -> tuple[str, str]:
    if not found.reconciled:
        return "partial", "total_differs"
    if any(x.why not in NORMAL for x in found.left_out):
        return "partial", "rows_not_used"
    if found.unread:
        return "partial", "cells_not_read"
    if found.doubts:
        return "partial", found.doubts[0]
    if any(h.as_of is None for h in found.holdings):
        return "partial", "date_unknown"
    return ("partial", "not_matched") if unmatched else ("ok", "")


def _import_tables(found: Import, known: dict[tuple, match.Match]) -> list[Table]:
    def about(row) -> list:
        m = known[row.isin, row.symbol, row.name]
        return [row.currency or "not stated", m.symbol or "not matched", m.by, m.score]

    return [
        Table(
            title="Totals that do not agree",
            columns=["Of", "In the file", "Sum of the rows", "Where"],
            rows=[[t.of, t.stated, t.counted, t.where] for t in found.totals if not t.agrees],
        ),
        Table(
            title="Holdings",
            columns=["Name", "ISIN", "Quantity", "Average cost", "Value", "Kind", "Account",
                     "Currency", "Matched to", "By", "Score", "Cell"],
            rows=[
                [h.name or h.symbol, h.isin, h.quantity, _short(h.average_cost), _short(h.value),
                 h.asset_class, h.account, *about(h), h.source.where]
                for h in found.holdings
            ],
        ),
        Table(
            title="Trades",
            columns=["Day", "Side", "Name", "ISIN", "Quantity", "Price", "Currency",
                     "Matched to", "By", "Score", "Cell"],
            rows=[
                [t.at, t.side, t.name or t.symbol, t.isin, t.quantity, _short(t.price), *about(t),
                 t.source.where]
                for t in found.trades
            ],
        ),
        Table(
            title="Securities not matched", columns=["Name", "Symbol", "ISIN", "Why"],
            rows=[[n, s, i, m.why] for (i, s, n), m in known.items() if m.by == "none"],
        ),
        Table(
            title="Rows not used", columns=["Where", "Why", "Row"],
            rows=[[x.where, x.why, x.text] for x in found.left_out],
        ),
        Table(
            title="Cells that could not be read", columns=["Where", "Why", "Cell"],
            rows=[[x.where, x.why, x.text] for x in found.unread],
        ),
    ]  # fmt: skip


def _short(value):
    with localcontext(prec=60):  # A long number times a long number has more than 28 digits.
        return None if value is None else round(value, 4)


# Proof


@capability(
    id="files.check_text", service=SERVICE, title="Check a text against a document",
    does="Checks every number and quote of a text against the tables and pages of a file", items=(),
    private=True, example={"file": SOME_ID, "text": "Revenue was ₹500 crore in FY2025."},
    remade=datetime(2026, 12, 30, 5, tzinfo=UTC),
)  # fmt: skip
def check_text(ctx: Context, given: CheckInput) -> Answer:
    document = open_file(ctx, given)
    known = _figures(document, given)
    pages = {"your file": {n: document.page_text(n) for n in document.numbers}}
    # The person chose the file, so a text that names nobody speaks of the file's company.
    own = {k.company for k in known}
    meant = given.company or (own.pop() if len(own) == 1 else "")
    found = proof.check(
        given.text, known, pages, company=meant, year_ends=given.year_ends
    )  # fmt: skip
    many = Counter(
        "differs" if f.nowhere else f.result for f in found if f.kind != "count"
    )  # fmt: skip
    checked, proven = many.total(), many["proven"]
    passed_over = len(found) - checked
    notes = document.said()
    if meant and not given.company:
        notes.append(
            f"Where the text names no company, it was read as about {meant}, "
            "the company of this file."
        )
    if not known:
        notes.append(
            "No figures could be taken from the tables of this file. A table must name its "
            "periods, and the file its company. Without that no number can be proven. A file "
            f"with more than {proof_figures.MOST_FIGURES:,} figures or "
            "200,000 cells is not read either."
        )
    missing = "differs" if many["differs"] else "not_proven" if many["unchecked"] else ""
    if not missing and passed_over:
        missing = "not_all_checked"
    if not checked:
        missing = "nothing_checked"
    if not found:
        notes.append("The text has no numbers and no quotes to check.")
    notes.append(
        "Only figures of the accounts and quotes are checked, not what the words around them say, "
        "such as 'below last year' or 'a profit'. Anything else the text says, such as "
        "how many plants there are, stays in it unchecked."
    )
    if not given.company and any(f.why == NO_COMPANY for f in found):
        notes.append(
            "A sentence does not say which company it is about. Write it in the box Company, then "
            "it can be checked too."
        )
    return Answer(
        headline=f"{proven} of {checked} numbers and quotes are proven by the file."
        + (f" {many['differs']} differ{'s' if many['differs'] == 1 else ''} from the file."
           if many["differs"] else "")
        + (f" {many['unchecked']} could not be checked." if many["unchecked"] else "")
        + (f" {passed_over} more {'was' if passed_over == 1 else 'were'} seen but not checked."
           if passed_over else ""),
        facts=[
            Fact(label="Numbers and quotes", value=checked),
            Fact(label="Differ from the file", value=many["differs"]),
            Fact(label="Could not be checked", value=many["unchecked"]),
            Fact(label="Proven", value=proven),
            Fact(label="Seen but not checked", value=passed_over),
            Fact(label="Figures in the file", value=len(known)),
        ],
        tables=[
            Table(
                title="What was checked", columns=["Text", "Kind", "Result", "Why or where"],
                rows=[
                    [f.text, f.kind, _verdict(f), _why(f)]
                    for f in sorted(found, key=lambda f: _CARE.index(_verdict(f)))
                ],
            ),
            *([Table(
                title="Closest figures in the file, to compare",
                columns=["Text", "In the file", "Measure", "Period", "Accounts", "Where", "Open"],
                rows=[
                    [f.text, _value(k), k.called or k.metric, k.period, k.basis, k.place, k.open]
                    for f in found for k in f.closest
                ],
            )] if any(f.closest for f in found) else []),
            Table(
                title="Sentence by sentence", columns=["Sentence", "Result", "Why"],
                rows=_sentences(given.text, found),
            ),
        ],
        notes=notes, data={"findings": [f.model_dump(mode="json") for f in found]},
        output_class="data", status="partial" if missing else "ok", reason_code=missing,
    )  # fmt: skip


_CARE = ["differs from the file", "could not check", "proven", "not checked"]
"""What a person should look at first stands first."""


def _verdict(f: proof.Finding) -> str:
    if f.kind == "count":
        return "not checked"
    if f.nowhere:
        return _CARE[0]
    return {"differs": _CARE[0], "unchecked": _CARE[1], "proven": _CARE[2]}[f.result]


def _sentences(text: str, found: list[proof.Finding]) -> list[list[str]]:
    """What each sentence is worth as a whole. One with nothing to check has not passed."""
    rows = []
    for start, sentence in proof_text.whole(text):
        if not sentence.strip():
            continue
        here = [f for f in found if start <= f.start < start + len(sentence)]
        worst = min((_CARE.index(_verdict(f)) for f in here), default=None)
        if worst is None:
            result, why = "nothing in it was checked", ""
        else:
            result = _CARE[worst]
            why = "; ".join(dict.fromkeys(_why(f) for f in here if _verdict(f) == result))
        if result == "proven" and any(f.kind == "count" for f in here):
            result = "only a part of its figures is proven"
            why = "not checked: " + ", ".join(f.text for f in here if f.kind == "count")
        elif result == "proven":
            result = "only its figures and quotes are proven"
        rows.append([proof.label(sentence.strip()), result, why])
    return rows


def _why(f: proof.Finding) -> str:
    if f.result == "differs" and f.known:
        return f"the file has {_value(f.known)} ({f.known.place})"
    if f.nowhere and f.known:
        return f"the file has {_value(f.known)}, {f.known.basis} ({f.known.place})"
    return f.why or (f.known.place if f.known else f"page {f.page}")


def _value(k: proof.Known) -> str:
    return " ".join(str(x) for x in (k.currency, k.value, k.unit) if x != "")


@capability(
    id="files.figure", service=SERVICE, title="Look up one figure in a report",
    does="Finds one figure in the tables of a file, or says what is missing", items=(),
    private=True,
    example={"file": SOME_ID, "metric": "revenue", "period": "FY2025"},
)  # fmt: skip
def figure(ctx: Context, given: FigureInput) -> Answer:
    document = open_file(ctx, given)
    known = figures_in(document, given)
    found = proof.look_up(
        known, given.company or known[0].company, given.metric, given.period, given.basis,
        year_ends=given.year_ends,
    )  # fmt: skip
    if isinstance(found, proof.Missing):
        return Answer(
            headline=found.said, notes=document.said(), status="partial", reason_code="not_known",
            output_class="data",
        )  # fmt: skip
    unit = " ".join(x for x in (found.currency, found.unit) if x)
    shown = f"{found.metric.capitalize()} in {found.period}: {found.value} {unit}".strip()
    return Answer(
        headline=f"{shown}.",
        facts=[
            Fact(label="Figure", value=found.value, unit=unit, how="read from a cell of the file")
        ],
        tables=[Table(
            title="Proof", columns=["Company", "What", "Period", "Accounts", "Cell"],
            rows=[[found.company, found.metric, found.period, found.basis, found.place]],
        )],
        notes=document.said(), data={"figure": found.model_dump(mode="json")}, output_class="data",
    )  # fmt: skip
