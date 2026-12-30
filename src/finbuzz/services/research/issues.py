"""Public issues you follow: what is known of each, since when, and where it was read."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal, Self
from uuid import NAMESPACE_URL, UUID, uuid5

import psycopg
from pydantic import Field, model_validator

from finbuzz.core.contracts import SourceRef
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.research import offer
from finbuzz.services.research.common import SERVICE, Saved, cite, one, pieces
from finbuzz.services.research.offer import NAMES, PEER, USE
from finbuzz.services.saving import TYPED, ask_first, local_day, save
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

CRORE = 10**7
DAYS = ("opens", "closes", "lists")
MONEY = ("price_low", "price_high", "price", "face", "fresh", "sale", "eps")
BOARDS = {"main board": "main", "small companies": "small"}
BOARD_NAMES = {"": "not said", **{v: k for k, v in BOARDS.items()}}
LOT_COSTS = (Decimal(10_000), Decimal(15_000))
"""What one lot costs on the main board as a rule. Only used to ask about a slip."""
TIMES = ("times", "times_institutions", "times_wealthy", "times_retail")
NEEDED = ("opens", "closes", "price_low", "price_high", "lot", "eps", "times")
WHOLE = "the whole list"
Money = Decimal


class IssueInput(Given):
    company: str = Field(
        min_length=2, max_length=120, description="Name of the company. The same name adds to what "
        "is saved",
    )  # fmt: skip
    where: str = Field(
        min_length=3, max_length=200, description="Where you read these figures, such as: NSE page "
        "of the issue",
    )  # fmt: skip
    read_on: date | None = Field(None, description="The day you read them. Empty: today")
    symbol: Symbol | None = Field(None, description="Exchange symbol, once it has one")
    board: Literal["main board", "small companies"] | None = Field(
        None, description="Main board, or the exchange for small companies (SME)"
    )
    opens: date | None = Field(None, description="First day to apply")
    closes: date | None = Field(None, description="Last day to apply")
    lists_on: date | None = Field(None, description="Day the share is listed")
    price_low: Money | None = Field(None, gt=0, le=10**6, description="Lower end of the band")
    price_high: Money | None = Field(None, gt=0, le=10**6, description="Upper end of the band")
    price: Money | None = Field(None, gt=0, le=10**6, description="The price it was issued at")
    lot: int | None = Field(None, gt=0, le=10**6, description="Shares in one lot")
    fresh_crore: Money | None = Field(
        None, ge=0, le=10**7, description="New shares, in crore of rupees: this money goes to the "
        "company",
    )  # fmt: skip
    sale_crore: Money | None = Field(
        None, ge=0, le=10**7, description="Offer for sale, in crore of rupees: this money goes to "
        "the owners who sell",
    )  # fmt: skip
    eps: Money | None = Field(
        None, ge=-(10**6), le=10**6, description="Profit for one share in the last full year"
    )
    times: Money | None = Field(None, ge=0, le=10**5, description="Times subscribed, all together")
    times_institutions: Money | None = Field(
        None, ge=0, le=10**5, description="Times subscribed by institutions"
    )
    times_wealthy: Money | None = Field(
        None, ge=0, le=10**5, description="Times subscribed by large investors who are no "
        "institution",
    )  # fmt: skip
    times_retail: Money | None = Field(
        None, ge=0, le=10**5, description="Times subscribed by small investors"
    )

    def facts(self) -> dict[str, str]:
        made = {}
        for what in ("opens", "closes", "price_low", "price_high", "price", "lot", "eps", *TIMES):
            if (value := getattr(self, what)) is not None:
                made[what] = plain(value)
        if self.lists_on:
            made["lists"] = plain(self.lists_on)
        for what, value in (("fresh", self.fresh_crore), ("sale", self.sale_crore)):
            if value is not None:
                made[what] = plain(value * CRORE)
        return made


def plain(value: object) -> str:
    if isinstance(value, Decimal):
        return format(value.normalize(), "f") if value else "0"
    return value.isoformat() if isinstance(value, date) else str(value)


@capability(
    id="research.save_issue", service=SERVICE, title="Save a public issue", writes=True,
    private=True, keeps_rights=True,
    does="Keeps the dates, price band, size and subscription of an IPO with the place and the "
    "day you read each. Figures you leave empty stay unknown",
    items=("X-AF-12",), example={"company": "Alpha Pumps Limited", "where": "NSE page of the issue",
                                 "opens": "2025-12-15", "closes": "2025-12-17"},
)  # fmt: skip
def save_issue(ctx: Context, given: IssueInput) -> Answer:
    today = local_day("IN")
    read_on = given.read_on or today
    if read_on > today:
        raise CannotDo("the day you read it lies in the future", "read_on")
    facts = given.facts()
    if not facts and not given.symbol and not given.board:
        raise CannotDo("there is nothing to save: give at least one figure or day", "empty")
    before = find(ctx, given.company, exact=True)
    known = {k: f["value"] for k, f in before["facts"].items()} if before else {}
    cited(ctx, [before] if before else [])
    both = {**known, **facts}
    _fits(both)
    if any(t in facts for t in TIMES) and "opens" in both:
        opens = date.fromisoformat(both["opens"])
        if read_on < opens:
            raise CannotDo(f"it opens on {opens:%d %b %Y}, so nobody can have subscribed by "
                           f"{read_on:%d %b %Y}", "times")  # fmt: skip
    ask_first(ctx, "issue", lambda _: (_doubts(given, known, facts, before), ""))
    place = f"{given.where.strip()}, read by you"
    saved = _keep(ctx, given.company, facts, place, read_on, symbol=given.symbol or "",
                  board=BOARDS.get(given.board or "", ""))  # fmt: skip
    ctx.own("the figures you typed")
    rows = [[title(k), read(k, v), known.get(k) and read(k, known[k])] for k, v in facts.items()]
    new = "A new issue" if not before else f"{len(rows)} figures"
    return Answer(
        headline=f"{new} saved: {given.company}.",
        tables=[Table(title="Saved now", columns=["What", "Value", "Before"], rows=rows)]
        if rows else [],
        output_class="data", data={"issue": saved["issue"], "facts": facts},
    )  # fmt: skip


def _fits(facts: Mapping[str, str]) -> None:
    """What cannot be true at the same time is refused, whatever was saved before."""
    day = {k: date.fromisoformat(facts[k]) for k in DAYS if k in facts}
    if day.get("closes", date.max) < day.get("opens", date.min):
        raise CannotDo("it cannot close before it opens", "closes")
    if day.get("lists", date.max) <= day.get("closes", date.min):
        raise CannotDo("it cannot be listed before it has closed", "lists_on")
    low, high, price = (Decimal(facts[k]) if k in facts else None
                        for k in ("price_low", "price_high", "price"))  # fmt: skip
    if low and high and low > high:
        raise CannotDo("the lower end of the price band is above the upper end", "price_low")
    if price and ((low and price < low) or (high and price > high)):
        raise CannotDo("the issue price lies outside the price band", "price")


def _doubts(
    given: IssueInput, known: Mapping[str, str], facts: Mapping[str, str], before: dict | None
) -> dict[str, str]:
    said = []
    for k, v in facts.items():
        if k in known and k not in TIMES and _same(known[k]) != _same(v):
            said.append(f"{title(k)} was saved as {read(k, known[k])}, and now it is {read(k, v)}")
    if before and given.symbol and before["symbol"] not in ("", given.symbol):
        said.append(f"the symbol was saved as {before['symbol']}, and now it is {given.symbol}")
    small = (given.board or "") == "small companies" or (before or {}).get("board") == "small"
    both = {**known, **facts}
    if not small and "lot" in facts and "price_high" in both:
        cost = Decimal(both["lot"]) * Decimal(both["price_high"])
        if not LOT_COSTS[0] * Decimal("0.9") <= cost <= LOT_COSTS[1]:
            said.append(f"one lot would cost {show(float(cost), 'INR')}, and on the main board it "
                        "is mostly between ₹10,000 and ₹15,000")  # fmt: skip
    return {s: s[0].upper() + s[1:] for s in said}


def _same(value: str) -> object:
    try:
        return Decimal(value)
    except InvalidOperation:
        return value


def title(what: str) -> str:
    for mark, name in ((USE, "Use of the money: "), (PEER, "P/E of ")):
        if what.startswith(mark):
            return name + what.removeprefix(mark)
    return NAMES[what]


def read(what: str, value: str) -> str:
    """The value as a person reads it."""
    if what in DAYS:
        return f"{date.fromisoformat(value):%d %b %Y}"
    if what in ("fresh", "sale", "size") or what.startswith(USE):
        return f"₹{show(float(value) / CRORE)} crore"
    if what in MONEY:
        return show(float(value), "INR")
    return f"{show(float(value))} times" if what in TIMES else show(float(value))


def _keep(
    ctx: Context, company: str, facts: Mapping[str, str], place: str, known_on: date, *,
    symbol: str = "", board: str = "", quotes: Mapping[str, tuple[str, str]] | None = None,
    document: UUID | None = None,
) -> dict:  # fmt: skip
    """`quotes`: for a figure from a document, its words and its place."""

    def do(conn: psycopg.Connection, key: str) -> dict:
        issue = _issue(ctx, conn, company, symbol, board)
        for what, value in facts.items():
            quote, at = (quotes or {}).get(what, ("", place))
            _fact(ctx, conn, key, issue, (what, value, at, quote, document, known_on))
        return {"issue": str(issue)}

    # What the person typed does not rest on what was saved of this issue before.
    return save(ctx, "issue", do, None if document else TYPED)


def _issue(ctx: Context, conn: psycopg.Connection, company: str, symbol: str, board: str) -> UUID:
    company = " ".join(company.split())
    issue = uuid5(NAMESPACE_URL, f"{ctx.tenant_id}:issue:{company.lower()}")
    conn.execute(
        "INSERT INTO issues (tenant_id, id, company) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
        (ctx.tenant_id, issue, company),
    )
    conn.execute(
        "UPDATE issues SET symbol = coalesce(nullif(%s, ''), symbol), "
        "board = coalesce(nullif(%s, ''), board) WHERE id = %s", (symbol, board, issue),
    )  # fmt: skip
    return issue


def _fact(ctx: Context, conn: psycopg.Connection, key: str, issue: UUID, fact: tuple) -> None:
    """The key makes the id, so a run that starts again saves nothing twice."""
    conn.execute(
        "INSERT INTO issue_facts (tenant_id, id, issue_id, what, value, place, quote, document_id, "
        "known_on) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (ctx.tenant_id, uuid5(issue, f"{key}:{fact[0]}"), issue, *fact),
    )


# Looking them up


def held(
    ctx: Context, known_on: date | None = None, *, part: str = "",
    names: Sequence[str] | None = None,
) -> list[dict]:  # fmt: skip
    """Every issue with the newest value of each figure that was known on that day. `part` of a
    name or a symbol, and whole `names`, in small letters, choose some: no other is read, so its
    sources do not count for the answer."""
    day = known_on or local_day("IN")
    with ctx.space() as conn:
        issues = conn.execute(
            "SELECT id, company, symbol, board, made_from FROM issues "
            "WHERE (position(%(part)s in lower(company)) > 0 OR lower(symbol) = %(part)s) "
            "AND (%(names)s::text[] IS NULL OR lower(company) = ANY(%(names)s)) ORDER BY company",
            {"part": part, "names": None if names is None else list(names)},
        ).fetchall()
        facts = conn.execute(
            "SELECT DISTINCT ON (issue_id, what) issue_id, what, value, place, quote, known_on, "
            "document_id, made_from FROM issue_facts WHERE known_on <= %s AND issue_id = ANY(%s) "
            "ORDER BY issue_id, what, known_on DESC, saved_at DESC",
            (day, [i["id"] for i in issues]),
        ).fetchall()  # fmt: skip
    mine: dict[UUID, dict] = {i["id"]: {} for i in issues}
    for f in facts:
        mine[f["issue_id"]][f["what"]] = f
    # Without a figure left, its document was deleted or nothing was known of it on that day.
    return [{**i, "facts": mine[i["id"]]} for i in issues if mine[i["id"]]]


def find(
    ctx: Context, asked: str, known_on: date | None = None, *, exact: bool = False
) -> dict | None:
    wanted = " ".join(asked.lower().split())
    rows = held(ctx, known_on, names=[wanted]) if exact else held(ctx, known_on, part=wanted)
    found = [r for r in rows if wanted in (r["company"].lower(), r["symbol"].lower())]
    if exact:
        return next((r for r in found if r["company"].lower() == wanted), None)
    found = found or [r for r in rows if wanted in r["company"].lower()]
    if len(found) == 1:
        return found[0]
    rows = rows or held(ctx, known_on)
    if not rows:
        raise CannotDo("no public issue is saved yet. Start with Save a public issue", "no_issue")
    named = "; ".join(r["company"] for r in (found or rows)[:8])
    raise CannotDo(f"{'no' if not found else 'more than one'} saved issue is called {asked}. Saved "
                   f"are: {named}", "no_issue")  # fmt: skip


def number(issue: dict, what: str) -> float | None:
    fact = issue["facts"].get(what)
    return float(fact["value"]) if fact else None


def day_of(issue: dict, what: str) -> date | None:
    fact = issue["facts"].get(what)
    return date.fromisoformat(fact["value"]) if fact else None


def size(issue: dict) -> float | None:
    """The whole issue in rupees. One part alone is not the size: the other may be large."""
    if (whole := number(issue, "size")) is not None:
        return whole
    fresh, sale = number(issue, "fresh"), number(issue, "sale")
    return None if fresh is None or sale is None else fresh + sale


def missing(issue: dict) -> list[str]:
    lacks = [NAMES[w] for w in NEEDED if w not in issue["facts"]]
    return [*lacks, *([] if size(issue) is not None else ["Size of the issue"])]


def cited(ctx: Context, issues: Sequence[dict]) -> None:
    """Notes the sources of these figures: the documents with their rights, and the person."""
    ids = {f["document_id"] for i in issues for f in i["facts"].values() if f["document_id"]}
    if any(not f["document_id"] for i in issues for f in i["facts"].values()):
        ctx.own("the figures you typed")
    if ids:
        with ctx.space() as conn:
            rows = conn.execute(
                "SELECT source, ai_process FROM documents WHERE id = ANY(%s)", (list(ids),)
            ).fetchall()
        for r in rows:
            cite(ctx, SourceRef.model_validate(r["source"]), r["ai_process"])


# From an offer document


class OfferInput(Given):
    filing: Saved
    company: str = Field(
        "", max_length=120, description="The saved issue it belongs to, if its name differs from "
        "that of the document",
    )  # fmt: skip


@capability(
    id="research.read_offer", service=SERVICE, title="Read an offer document",
    does="Finds the size, price band, days, profit for one share, use of the money and similar "
    "companies in a saved offer document. Each with its own words and page; nothing is filled in",
    items=("X-AF-12",), writes=True, private=True, keeps_rights=True, slow=True,
    example={"filing": "Alpha Pumps Limited offer document"},
)  # fmt: skip
def read_offer(ctx: Context, given: OfferInput) -> Answer:
    document = one(ctx, given.filing)
    if document["kind"] != "offer_document":
        raise CannotDo("this is no offer document. Save it again with that kind", "wrong_kind")
    name = given.company or document["company"] or document["title"]
    ctx.progress("Reading every page")
    found = offer.read(pieces(ctx, document["id"]))
    if not found.found and not found.differ:
        raise CannotDo("none of the figures was found in this document. A scanned one has no text "
                       "to read", "nothing_found")  # fmt: skip
    facts, quotes, shown = {}, {}, []
    for s in found.found:
        at = ", ".join(x for x in (document["title"], s.section, f"page {s.page}") if x)[:400]
        facts[s.what], quotes[s.what] = s.value, (s.quote, at)
        shown.append([title(s.what), read(s.what, s.value), s.quote, at])
    _fits(facts)
    saved = _keep(ctx, name, facts, document["title"], document["known_from"], quotes=quotes,
                  symbol=document["symbol"], document=document["id"])  # fmt: skip
    tables = [Table(title="Found, each with its page", rows=shown,
                    columns=["What", "Value", "Words of the document", "Where"])]  # fmt: skip
    if found.differ:
        tables.append(Table(
            title="Two places differ, so none is saved", columns=["What", "Value", "Words", "Page"],
            rows=[[title(s.what), read(s.what, s.value), s.quote, s.page]
                  for held in found.differ.values() for s in held],
        ))  # fmt: skip
    lacks = {"Left open by the document": found.left_open, "Not found": found.missing}
    if any(lacks.values()):
        tables.append(Table(title="What you must look up", columns=["What", "Why"], rows=[
            [NAMES[w], why] for why, names in lacks.items() for w in names]))  # fmt: skip
    count = len(found.left_open) + len(found.missing) + len(found.differ)
    return Answer(
        headline=f"{len(facts)} figures were found in the document of {name}."
        + (f" {count} are missing or not clear: look them up." if count else ""),
        facts=[Fact(label="Found", value=len(facts)),
               Fact(label="Left open by the document", value=len(found.left_open)),
               Fact(label="Not found", value=len(found.missing)),
               Fact(label="Not clear", value=len(found.differ))],
        tables=tables if shown else tables[1:], output_class="data",
        notes=[*found.notes, "Read by exact patterns and not by a model. Check the words beside "
               "each figure: a table may be laid out in a way that is misread."],
        status="partial" if count else "ok", reason_code="not_all_found" if count else "",
        data={"issue": saved["issue"], "found": facts, "missing": found.missing,
              "left_open": found.left_open, "differ": sorted(found.differ)},
    )  # fmt: skip


# The calendar


class CalendarInput(Given):
    known_on: date | None = Field(None, description="As it was known on this day. Empty: today")
    show: Literal["all", "open or coming", "listed"] = Field(
        "open or coming", description="Which issues to show"
    )


@capability(
    id="research.issues", service=SERVICE, title="IPO calendar", private=True,
    does="The public issues you follow in the order of their days: open now, coming, waiting for "
    "listing, and what is still unknown of each", items=("X-AF-12",), example={},
)  # fmt: skip
def issues(ctx: Context, given: CalendarInput) -> Answer:
    day = given.known_on or local_day("IN")
    rows = [(*state(i, day), i) for i in held(ctx, given.known_on)]
    if given.show != "all":
        listed = given.show == "listed"
        rows = [r for r in rows if (r[1] == "listed") == listed]
    if not rows:
        return Answer(headline="No such issue is saved. Finbuzz has no free source that lists "
                      "them, so you add each with Save a public issue or its offer document.",
                      output_class="data", data={"issues": []})  # fmt: skip
    rows.sort(key=lambda r: (r[0], r[2]["company"]))
    cited(ctx, [i for *_, i in rows])
    count = {name: sum(r[1] == name for r in rows) for name in ("open now", "coming")}
    lacking = sum(bool(missing(i)) for *_, i in rows)
    return Answer(
        headline=f"{count['open now']} open now, {count['coming']} coming, of {len(rows)} shown."
        + (f" For {lacking} some figures are missing." if lacking else ""),
        tables=[Table(
            title="Public issues", rows=[_line(name, i) for _, name, i in rows],
            columns=["Company", "State", "Opens", "Closes", "Lists", "Price band",
                     "One lot costs", "Size", "Times subscribed", "Board", "Not known"],
        )],
        output_class="data", as_of=day, status="partial" if lacking else "ok",
        reason_code="figures_missing" if lacking else "",
        data={"issues": [{"company": i["company"], "state": name, "missing": missing(i)}
                         for _, name, i in rows]},
    )  # fmt: skip


def state(issue: dict, day: date) -> tuple[int, str]:
    opens, closes, lists = (day_of(issue, d) for d in DAYS)
    if lists and lists <= day:
        return 5, "listed"
    if closes and closes < day:
        return 3, "closed, waits for listing"
    if opens and opens > day:
        return 2, "coming"
    if opens and closes:
        return 1, "open now"
    return 4, "days not known"


def _line(name: str, issue: dict) -> list:
    facts = issue["facts"]
    low, high, lot = (number(issue, w) for w in ("price_low", "price_high", "lot"))
    band = f"₹{show(low)} to ₹{show(high)}" if low and high else None
    times = facts.get("times")
    whole = size(issue)
    return [
        issue["company"], name, *(day_of(issue, d) for d in DAYS), band,
        show(lot * high, "INR") if lot and high else None,
        read("fresh", str(whole)) if whole is not None else None,
        f"{show(float(times['value']))} on {times['known_on']:%d %b}" if times else None,
        BOARD_NAMES[issue["board"]], "; ".join(missing(issue)),
    ]  # fmt: skip


# Past issues


class Past(Given):
    company: str = Field(min_length=2, max_length=60, description="Company")
    symbol: Symbol = Field(description="Symbol")
    listed_on: date = Field(description="Listed on")
    price: Decimal = Field(gt=0, le=10**6, description="Issue price")
    size_crore: Decimal | None = Field(None, gt=0, le=10**7, description="Size in crore")
    times: Decimal | None = Field(None, ge=0, le=10**5, description="Times subscribed")


class PastInput(Given):
    issues: list[Past] = Field(
        min_length=1, max_length=300, description="One past issue on each line. You can paste them "
        "from a table",
    )  # fmt: skip
    where: str = Field(min_length=3, max_length=200, description="Where the list comes from")
    whole: bool = Field(
        description="Is it every issue of that time, also those that failed or left the exchange?"
    )
    board: Literal["main board", "small companies"] = Field(description="Which board they are on")

    @model_validator(mode="after")
    def _once(self) -> Self:
        names = [p.company.lower() for p in self.issues]
        if twice := sorted({n for n in names if names.count(n) > 1}):
            raise ValueError(f"these companies stand in the list twice: {', '.join(twice[:5])}")
        return self


@capability(
    id="research.save_past_issues", service=SERVICE, title="Save past public issues", writes=True,
    private=True, keeps_rights=True,
    does="Keeps a list of past IPOs with issue price and listing day, so that a new "
    "one can be compared with how those did", items=("N-37",),
    example={"issues": [{"company": "Beta Foods", "symbol": "BETA", "listed_on": "2024-05-10",
                         "price": 120, "size_crore": 800, "times": 14.2}],
             "where": "NSE list of past issues", "whole": True, "board": "main board"},
)  # fmt: skip
def save_past(ctx: Context, given: PastInput) -> Answer:
    today = local_day("IN")
    if late := [p.company for p in given.issues if p.listed_on > today]:
        raise CannotDo(f"these are not listed yet: {', '.join(late[:5])}", "listed_on")
    names = [" ".join(p.company.lower().split()) for p in given.issues]
    known = {i["company"].lower(): i for i in held(ctx, names=names)}
    changed = [
        p.company for p in given.issues
        if (i := known.get(" ".join(p.company.lower().split())))
        and (old := i["facts"].get("price"))
        and Decimal(old["value"]) != p.price
    ]  # fmt: skip
    if changed:
        said = f"{len(changed)} of them were saved with another price, such as {changed[0]}"
        ask_first(ctx, "past", lambda _: ({said: said}, ""))
    place = f"{given.where.strip()}, " + (WHOLE if given.whole else "a part of the list")

    def do(conn: psycopg.Connection, key: str) -> dict:
        for p in given.issues:
            issue = _issue(ctx, conn, p.company, p.symbol, BOARDS[given.board])
            facts = {"lists": p.listed_on, "price": p.price, "times": p.times,
                     "size": p.size_crore and p.size_crore * CRORE}  # fmt: skip
            # They count from the day they were public, not from the day you typed them.
            since = min(p.listed_on + timedelta(1), today)
            for what, value in facts.items():
                if value is not None:
                    _fact(ctx, conn, key, issue, (what, plain(value), place, "", None, since))
        return {"saved": len(given.issues)}

    save(ctx, "past", do, TYPED)
    ctx.own("the list you gave")
    return Answer(
        headline=f"{len(given.issues)} past issues saved."
        + ("" if given.whole else " As it is a part of the list, the result may look too good."),
        output_class="data", data={"saved": len(given.issues), "whole": given.whole},
    )  # fmt: skip
