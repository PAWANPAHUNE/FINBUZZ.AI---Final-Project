"""Which companies have the same promoter, by the names in your saved filings."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from pydantic import Field

from finbuzz.core.contracts import SourceRef
from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.research import owners
from finbuzz.services.research.common import NAMES, SERVICE, cite, listed
from finbuzz.services.research.owners import Owner, Read
from finbuzz.services.saving import local_day
from finbuzz.services.words import show

OLD_AFTER = 400
"""Days. A shareholding pattern comes out each quarter, an annual report each year."""
SAME_NAME = (
    "Promoters are compared by name. Two people can have the same name, and one person can be "
    "written in two ways. The filing holds a tax number that would settle it; Finbuzz does not "
    "read or keep it. Compare the pages before you rely on this."
)


@dataclass(frozen=True)
class Company:
    """What the newest filing that speaks of promoters says."""

    symbol: str
    name: str
    filing: dict
    says: Read

    def row(self, one: Owner) -> list:
        return [
            owners.written(one.name), self.name, self.symbol, one.role,
            f"{one.percent}%" if one.percent else "not given", self.filing["title"], one.page,
            one.quote, self.filing["known_from"],
        ]  # fmt: skip


COLUMNS = ["Promoter", "Company", "Symbol", "Named as", "Part of the shares", "Filing", "Page",
           "Words", "Known from"]  # fmt: skip


class PromoterInput(Given):
    asked: str = Field(
        "", max_length=200, description="A company of your saved filings by its symbol, or the "
        "name of a promoter. Empty: every promoter that two companies share",
    )  # fmt: skip
    known_on: date | None = Field(
        None, description="Only what was public on this day. Empty: today"
    )


@capability(
    id="research.same_promoter", service=SERVICE, title="Companies with the same promoter",
    does="Compares the promoters that your saved annual reports, shareholding patterns and offer "
    "documents name, and shows which companies share one, each with its page", items=(),
    private=True, example={"asked": "INFY"},
)  # fmt: skip
def same_promoter(ctx: Context, given: PromoterInput) -> Answer:
    on = given.known_on or local_day("IN")
    if on > local_day("IN"):
        raise CannotDo("this day lies in the future", "known_on")
    held, silent = companies(ctx, on)
    if not held and not silent:
        raise DataGap("nothing_saved", "no filing that was public on that day is saved. Save an "
                      "annual report or a shareholding pattern first")  # fmt: skip
    asked = given.asked.strip()
    company = next((c for c in held if asked.upper() == c.symbol), None) if asked else None
    company = company or _called(asked, held)
    if asked and asked.upper() in silent:
        raise DataGap(
            "no_promoters_read", f"no saved filing of {asked.upper()} names its promoters in a "
            "form that Finbuzz can read. Save its newest shareholding pattern or annual report"
        )  # fmt: skip
    if company:
        made = _of_company(company, held)
    elif asked:
        made = _of_person(asked, held)
    else:
        made = _every(held)
    return _answer(ctx, made, held, silent, on)


def companies(ctx: Context, on: date) -> tuple[list[Company], list[str]]:
    """Each company by its newest filing that speaks of promoters, and those without one."""
    filings = listed(ctx, known_on=on)
    with ctx.space() as conn:
        rows = conn.execute(
            # A page is read whole: the words before a table say what the table is.
            "SELECT document_id, number, page, section, text FROM chunks c WHERE document_id = "
            "ANY(%s) AND EXISTS (SELECT 1 FROM chunks o WHERE o.document_id = c.document_id AND "
            "o.page IS NOT DISTINCT FROM c.page AND (o.text ~* 'promoter' OR o.section ~* "
            "'promoter')) ORDER BY document_id, number",
            ([f["id"] for f in filings],),
        ).fetchall()
    of: dict = {}
    for row in rows:
        of.setdefault(row["document_id"], []).append(row)
    found: dict[str, Company] = {}
    for filing in filings:  # Newest first.
        if filing["symbol"] in found:
            continue
        says = owners.read(of.get(filing["id"], []))
        if says.says:
            name = filing["company"] or filing["symbol"]
            found[filing["symbol"]] = Company(filing["symbol"], name, filing, says)
    silent = sorted({f["symbol"] for f in filings} - set(found))
    return sorted(found.values(), key=lambda c: c.symbol), silent


def _called(asked: str, held: Sequence[Company]) -> Company | None:
    if not asked:
        return None
    wanted = owners.key(asked)
    fitting = [c for c in held if owners.key(c.name)[: len(wanted)] == wanted]
    return fitting[0] if len(fitting) == 1 else None


# The three questions


@dataclass
class Made:
    headline: str
    shared: list[tuple[Company, Owner]]
    """Every line that proves a shared promoter, on both sides."""
    others: list[str]
    """The symbols that answer the question."""
    perhaps: list[list]
    further: list[list]
    about: str = ""


def _holds(company: Company) -> list[Owner]:
    return [o for o in company.says.owners if not o.holds_none]


def _of_company(company: Company, held: Sequence[Company]) -> Made:
    if company.says.none_said:
        page, words = company.says.none_said
        return Made(
            f"{company.name} says that it has no promoter: page {page or 'not known'}, “{words}”",
            [], [], [], [], company.symbol,
        )  # fmt: skip
    rest = [c for c in held if c is not company]
    shared, others = _shared(company, rest)
    further = []
    for other in others:
        for third in _shared(other, [c for c in rest if c is not other and c not in others])[1]:
            through = [
                owners.written(o.name)
                for o in _holds(other)
                if any(owners.key(o.name) == owners.key(x.name) for x in _holds(third))
            ]
            further.append([third.name, third.symbol, other.name, ", ".join(through)])
    if others:
        said = (f"{len(others)} {'companies share' if len(others) > 1 else 'company shares'} a "
                f"promoter with {company.name}: {_and(c.name for c in others)}.")  # fmt: skip
    else:
        said = f"None of the other {len(rest)} companies names a promoter of {company.name}."
        if not rest:
            said = f"Only {company.name} has a filing that names its promoters, so there is " \
                   "nothing to compare."  # fmt: skip
    mine = [(company, o) for o in company.says.owners]
    own = {id(o) for c, o in shared if c is company}
    return Made(
        said, shared + [x for x in mine if id(x[1]) not in own], [c.symbol for c in others],
        [p for o in company.says.owners for p in _perhaps(o, company, rest)], further,
        company.symbol,
    )  # fmt: skip


def _shared(
    company: Company, rest: Sequence[Company]
) -> tuple[list[tuple[Company, Owner]], list[Company]]:
    lines: list[tuple[Company, Owner]] = []
    others: list[Company] = []
    for one in _holds(company):
        same = [
            (c, o) for c in rest for o in _holds(c) if owners.key(o.name) == owners.key(one.name)
        ]
        if same:
            lines += [(company, one), *same]
            others += [c for c, _ in same if c not in others]
    return lines, others


def _of_person(asked: str, held: Sequence[Company]) -> Made:
    fitting = [(c, o) for c in held for o in _holds(c) if owners.key(o.name) == owners.key(asked)]
    may = [row for c in held for o in c.says.owners if (row := _why(asked, o, c, "what you asked"))]
    name = owners.written(fitting[0][1].name) if fitting else asked
    if fitting:
        said = (f"{name} is named as a promoter of {len(fitting)} "
                f"{'companies' if len(fitting) > 1 else 'company'}: "
                f"{_and(c.name for c, _ in fitting)}.")  # fmt: skip
    else:
        said = f"No saved filing names {asked} as a promoter, written like this."
    return Made(said, fitting, [c.symbol for c, _ in fitting], may, [], name)


def _every(held: Sequence[Company]) -> Made:
    by: dict[tuple[str, ...], list[tuple[Company, Owner]]] = {}
    for company in held:
        for one in _holds(company):
            by.setdefault(owners.key(one.name), []).append((company, one))
    shared = [lines for lines in by.values() if len(lines) > 1]
    may = []
    for n, company in enumerate(held):
        for one in company.says.owners:
            may += _perhaps(one, company, held[n + 1 :])
    others = sorted({c.symbol for lines in shared for c, _ in lines})
    word = "promoters stand" if len(shared) > 1 else "promoter stands"
    said = f"{len(shared)} {word} behind more than one of {len(held)} companies." if shared else (
        f"No promoter is named by more than one of {len(held)} companies.")  # fmt: skip
    return Made(said, [line for lines in shared for line in lines], others, may, [])


# Names that may be the same


def _perhaps(one: Owner, company: Company, rest: Iterable[Company]) -> list[list]:
    return [
        row for c in rest for o in c.says.owners
        if (row := _why(one.name, o, c, company.name, gone=one.holds_none))
    ]  # fmt: skip


def _why(name: str, one: Owner, company: Company, there: str, gone: bool = False) -> list:
    """One line of the table of doubts. Empty: these two have nothing to do with each other."""
    if why := owners.perhaps(name, one.name):
        pass
    elif owners.key(name) == owners.key(one.name) and (gone or one.holds_none):
        why = "the same name, but it holds no shares any more in " + (
            company.name if one.holds_none else there)  # fmt: skip
    else:
        return []
    return [owners.written(name), there, owners.written(one.name), company.name, company.symbol,
            f"{why[0].upper()}{why[1:]}", company.filing["title"], one.page]  # fmt: skip


# The answer


def _and(names: Iterable[str]) -> str:
    names = list(dict.fromkeys(names))
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _answer(
    ctx: Context, made: Made, held: Sequence[Company], silent: Sequence[str], on: date
) -> Answer:
    for company in held:
        cite(ctx, SourceRef.model_validate(company.filing["source"]), company.filing["ai_process"])
    ctx.own("your saved filings")
    old = [c for c in held if (on - c.filing["known_from"]).days > OLD_AFTER]
    unsure = [(c, page) for c in held for page in c.says.unsure]
    said = made.headline
    if silent:
        said += (f" Not compared: {', '.join(silent)}. No saved filing of "
                 f"{'these' if len(silent) > 1 else 'it'} names promoters in a form that can be "
                 "read.")  # fmt: skip
    if old:
        said += f" Old filings, which may have changed since: {', '.join(c.symbol for c in old)}."
    if made.perhaps:
        said += f" {len(made.perhaps)} more names may be the same or not."
    notes = [SAME_NAME]
    notes += [
        f"The newest filing of {c.name} that names promoters is from "
        f"{show(c.filing['known_from'])}. It may have changed since." for c in old
    ]  # fmt: skip
    notes += [
        f"{c.filing['title']}, page {page}: a table there may be about promoters. It was not read, "
        "because another table stands beside it and nothing says which is which."
        for c, page in unsure
    ]  # fmt: skip
    rows = [["Named", c.name, c.symbol, NAMES[c.filing["kind"]], c.filing["known_from"]]
            for c in held if c.says.owners]  # fmt: skip
    rows += [["Says it has none", c.name, c.symbol, NAMES[c.filing["kind"]], c.filing["known_from"]]
             for c in held if c.says.none_said]  # fmt: skip
    rows += [["Not found", "", s, "", None] for s in silent]
    tables = [
        Table(title="Promoters, each with its page", columns=COLUMNS,
              rows=[c.row(o) for c, o in made.shared]),
        Table(title="May be the same or not",
              columns=["Name", "Where", "Other name", "Company", "Symbol", "Why", "Filing", "Page"],
              rows=made.perhaps),
        Table(title="One company further", columns=["Company", "Symbol", "Through", "Promoter"],
              rows=made.further),
        Table(title="What was compared",
              columns=["Promoters", "Company", "Symbol", "Read in", "Known from"], rows=rows),
    ]  # fmt: skip
    return Answer(
        headline=said,
        facts=[
            Fact(label="Companies compared", value=len(held)),
            Fact(label="Companies without readable promoters", value=len(silent)),
        ],
        tables=[t for t in tables if t.rows], notes=notes, output_class="data", market="IN",
        as_of=on,
        status="partial" if silent else "stale" if old else "ok",
        reason_code="no_promoters_read" if silent else "old_filing" if old else "",
        data={"asked": made.about, "companies": made.others,
              "perhaps": sorted({row[4] for row in made.perhaps}),
              "further": sorted({row[1] for row in made.further}), "not_read": list(silent),
              "none": [c.symbol for c in held if c.says.none_said]},
    )  # fmt: skip
