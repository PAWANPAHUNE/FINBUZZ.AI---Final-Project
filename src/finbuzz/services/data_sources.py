"""Where the data comes from, what may be done with it, and what the archive holds."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import get_args

from pydantic import Field

from finbuzz.core.contracts import Use
from finbuzz.data import canaries, collect, holdings, rulebook, switches
from finbuzz.data.asking import Desk, Want
from finbuzz.data.fetcher import IMPORT
from finbuzz.data.order import COMES, NOW
from finbuzz.data.registry import ref, sources
from finbuzz.data.saved_files import OWN_SERIES
from finbuzz.services.data_look import SERVICE, day
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability

IMPORT_WAIT = 300.0
WANTED = {
    "Index members": ("members", "They come by themselves from an open project, and the exchange's "
                      "own lists of the Nifty 50 and Nifty 500 once a week."),
    "Futures and options": ("", f"{COMES}. {NOW}."),
    "Flows of foreign investors": ("flows", "They come by themselves from the depository NSDL."),
    "Company figures": ("figures", "They are renewed each day for companies you asked about in the "
                        "last 30 days."),
    "Headlines": ("news", "The feeds of the exchange, the regulators and the press are read "
                  "each day."),
}  # fmt: skip
"""What to renew, the dataset whose answer counts as renewed, and how to get it."""
RECENT = timedelta(7)
MAY = {
    "store": "Keep it on this computer", "display_owner": "Show it to you",
    "display_others": "Show it to others", "ai_process": "Give it to a hosted AI model",
    "derive": "Work out figures from it", "redistribute": "Pass it on",
    "paper_trading": "Use it for practice trades", "mcp_deliver": "Give it to other programs",
}  # fmt: skip
"""What a person may do with the data of a source, for each right in its terms."""


def _title(name: str) -> str:
    return sources()[name].title if name in sources() else name


def _founder_only(ctx: Context) -> None:
    """What is stored shows which shares its owner looks at."""
    if ctx.user_class != "founder":
        raise CannotDo("Only the owner of this Finbuzz may see what is stored", "founder_only",
                       "blocked_policy")  # fmt: skip


class Nothing(Given):
    pass


@capability(
    id="data.sources", service=SERVICE, title="Data sources",
    does="Every source with its state, its last answer, what its terms allow and whether a hosted "
    "AI model may read it",
)  # fmt: skip
def source_list(ctx: Context, given: Nothing) -> Answer:
    ctx.source(rulebook.ours("list of sources"))
    doing = switches.overview(ctx.db, ctx.tenant_id)
    count = {s: sum(d.state == s for d in doing) for s in ("works", "resting", "off")}
    return Answer(
        headline=f"{count['works']} sources work, {count['resting']} rest after a problem and "
        f"{count['off']} are off.",
        facts=[Fact(label="Working", value=count["works"]),
               Fact(label="Resting", value=count["resting"]),
               Fact(label="Off", value=count["off"])],
        tables=[Table(
            title="Sources",
            columns=["Source", "Gives", "State", "Why", "Last answer", "Last check",
                     "AI models may read it", "Terms"],
            rows=[[d.source.title, d.source.gives, d.state, d.says, d.last_ok, d.check_result,
                   d.ai, d.source.terms] for d in doing],
        )],
        notes=["The switches are on the Sources page. Only you can turn them."],
        output_class="data",
        data={d.source.name: {"state": d.state, "ai": d.ai} for d in doing},
    )  # fmt: skip


class InspectInput(Given):
    name: str = Field(max_length=80, description="A share, fund number, index or economic series, "
                      "such as INFY, NIFTY50 or in.cpi_yoy")  # fmt: skip


@capability(
    id="data.inspect", service=SERVICE, title="Where does this data come from?",
    does="For one share, fund, index or series: each stored dataset with its source, its days, "
    "when it was received, and what its terms allow", items=("X-AF-2",), example={"name": "INFY"},
)  # fmt: skip
def inspect(ctx: Context, given: InspectInput) -> Answer:
    _founder_only(ctx)
    asked = given.name.strip()
    name = asked.lower() if "." in asked and asked[:1].islower() else asked.upper()
    with ctx.db.shared() as conn:
        found = holdings.held(conn, name)
    if not found:
        raise CannotDo(
            f"Nothing about {name} is stored yet. Ask for its prices or figures first", "not_held",
            "missing",
        )  # fmt: skip
    with ctx.space() as conn:
        allowed = switches.turned_on(conn, "ai_process")
    names = sorted({h.source for h in found})
    for h in found:
        ctx.source(ref(h.source, f"{h.what}:{name}", h.received, ai_allowed=h.source in allowed))
    uses = [u for u in get_args(Use) if u in MAY]
    rights = {s: ref(s, name, datetime.now(UTC), ai_allowed=s in allowed) for s in names}
    return Answer(
        headline=f"{name}: {len(found)} datasets from {', '.join(map(_title, names))}.",
        tables=[
            Table(title="Datasets", columns=["Data", "Source", "Rows", "First day", "Last day",
                                             "Newest row received"],
                  rows=[[h.what, _title(h.source), h.rows, h.first, h.last, h.received]
                        for h in found]),
            Table(title="What the terms of each source allow",
                  columns=["What", *map(_title, names)],
                  rows=[*([MAY[u], *(getattr(rights[s].rights, u) for s in names)] for u in uses),
                        ["Terms read on", *(sources()[s].checked for s in names)],
                        ["Terms", *(sources()[s].terms for s in names)]]),
        ],
        notes=[f"{sources()[s].title}: {sources()[s].says}" for s in names],
        output_class="data", as_of=min(date.today(), *(h.last for h in found)),
        data={"datasets": [h._asdict() for h in found],
              "rights": {s: r.rights.model_dump() for s, r in rights.items()}},
    )  # fmt: skip


@capability(
    id="data.archive", service=SERVICE, title="Daily market archive",
    does="What the archive holds, what was added in the last days, and what is missing and how to "
    "add it",
)  # fmt: skip
def archive(ctx: Context, given: Nothing) -> Answer:
    ctx.source(rulebook.ours("archive"))
    with ctx.db.shared() as conn:
        held, runs = holdings.held(conn), holdings.daily_runs(conn)
        since = datetime.now(UTC) - RECENT
        answered = holdings.answered(conn, since)
    fresh = {h.what for h in held if h.received and h.received >= since}
    missing = [[what, how] for what, (dataset, how) in WANTED.items()
               if what not in fresh and dataset not in answered]  # fmt: skip
    ran = f"It last ran for {day(runs[0]['day'])}." if runs else "It has not run yet."
    return Answer(
        headline=f"{len(WANTED) - len(missing)} of {len(WANTED)} kinds of data were renewed in the "
        f"last 7 days. {ran}",
        facts=[Fact(label="Days on which it ran", value=len(runs), unit="days"),
               Fact(label="Kinds that were renewed", value=len(WANTED) - len(missing))],
        tables=[
            Table(title="Held", columns=["Data", "Source", "Names", "Rows", "First day", "Last day",
                                         "Newest row received"],
                  rows=[[h.what, _title(h.source), *h[2:]] for h in held]),
            Table(title="Missing", columns=["Data", "How to add it"], rows=missing),
        ],
        notes=["The fetch program runs it once a day after 18:30, or at its next start. Every row "
               "keeps the day on which it came."],
        output_class="data", status="partial" if missing else "ok",
        reason_code="not_everything_saved" if missing else "",
        data={"held": [h._asdict() for h in held], "missing": [m[0] for m in missing],
              "days": [r["day"] for r in runs[:60]]},
    )  # fmt: skip


@capability(
    id="data.import", service=SERVICE, title="Read the files you saved",
    does="Reads new files in var/import: holidays, company dates, older days of NSE's files, and "
    "series of your own. What NSE publishes each day Finbuzz fetches by itself",
)  # fmt: skip
def import_files(ctx: Context, given: Nothing) -> Answer:
    _founder_only(ctx)
    begun = datetime.now(UTC)
    ctx.progress("Reading your files")
    reply = Desk(ctx.db, wait=IMPORT_WAIT).one(Want(*IMPORT), begun)
    if not reply.ok:
        raise CannotDo(f"Your files could not be read: {reply.reason}", reply.code,
                       "provider_error")  # fmt: skip
    ctx.source(ref("nse_files", "import", reply.at))
    with ctx.db.shared() as conn:
        new, known = holdings.files(conn, begun), holdings.files(conn)
    if any(f["kind"] == OWN_SERIES for f in (*new, *known)):
        ctx.source(ref("you", "import", reply.at))
    read = [f for f in new if f["status"] == "read"]
    refused = [f for f in new if f["status"] == "refused"]
    return Answer(
        headline=f"{len(read)} new files were read, {len(refused)} were refused."
        if new else f"There was no new file. {len(known)} are known already.",
        facts=[Fact(label="Files read now", value=len(read)),
               Fact(label="Rows read now", value=sum(f["rows"] for f in read)),
               Fact(label="Files refused", value=len(refused))],
        tables=[Table(title="Files", columns=["File", "What it is", "Result", "Why", "First day",
                                              "Last day", "Rows"],
                      rows=[[f["name"], f["kind"], f["status"], f["reason"], f["first_day"],
                             f["last_day"], f["rows"]] for f in (new or known)[:200]])],
        notes=["Files you saved are read where they are. Finbuzz never moves, changes or deletes "
               "them."],
        output_class="data",
        data={"read": len(read), "refused": [f["name"] for f in refused]},
        status="partial" if refused else "ok", reason_code="files_refused" if refused else "",
    )  # fmt: skip


@capability(
    id="data.collect", service=SERVICE, title="Get today's files now",
    does="Fetches the files NSE published for the newest trading day: prices, futures and options, "
    "delivery, positions, notices, dates, large deals and warnings. This also happens by itself "
    "each evening", slow=True,
)  # fmt: skip
def collect_files(ctx: Context, given: Nothing) -> Answer:
    _founder_only(ctx)
    with ctx.db.shared() as conn:
        wanted = collect.day_wanted(conn, datetime.now(UTC))
    ctx.progress(f"Fetching the files of {day(wanted)}, a few seconds apart")
    begun = datetime.now(UTC)
    want = Want(collect.SOURCE, collect.FILE, "", collect.TODAY, wanted)
    reply = Desk(ctx.db, wait=IMPORT_WAIT).one(want, begun)
    if not reply.ok:
        raise CannotDo(f"The files could not be fetched: {reply.reason}", reply.code,
                       "provider_error")  # fmt: skip
    with ctx.db.shared() as conn:
        told = collect.told(conn, wanted)
    ctx.source(ref(collect.SOURCE, collect.FILE, reply.at))
    here = [t for t in told if t.ok]
    late = len(told) - len(here)
    return Answer(
        headline=f"{len(here)} of {len(told)} files of {day(wanted)} are here."
        + (f" {late} are not out yet." if late else ""),
        facts=[Fact(label="Files that are here", value=len(here)),
               Fact(label="Not there yet", value=late)],
        tables=[Table(title="Files", columns=["File", "Result", "Rows", "Fetched"],
                      rows=[[t.title, "here" if t.ok else t.reason, t.rows, t.at] for t in told])],
        notes=["What is not out yet is asked for again by itself, up to three times. The days "
               "before are filled up in the background, newest first."],
        output_class="data", as_of=wanted, data={"here": len(here), "late": late},
        status="partial" if late else "ok", reason_code="not_out_yet" if late else "",
    )  # fmt: skip


@capability(
    id="data.check_sources", service=SERVICE, title="Check the sources now",
    does="Asks each source a question whose answer is roughly known, to notice a lost column, a "
    "changed unit or data that is no longer renewed. It also runs by itself once a week",
    items=("maintainer:provider-contract-canaries",), slow=True,
)  # fmt: skip
def check_sources(ctx: Context, given: Nothing) -> Answer:
    ctx.source(rulebook.ours("checks of the sources"))
    begun = datetime.now(UTC)
    ctx.progress("Asking each source")
    wants = [Want(source, canaries.CHECK) for source in canaries.ALL]
    replies = Desk(ctx.db).get(dict.fromkeys(wants, begun))
    said = {d.source.name: d.check_result for d in switches.overview(ctx.db, ctx.tenant_id)}
    good = [w.source for w, r in replies.items() if r.ok]
    unset = [w.source for w, r in replies.items() if r.code == "no_key"]
    bad = [w.source for w in replies if w.source not in (*good, *unset)]
    if not good and not bad:
        raise CannotDo("No source could be asked", "nothing_asked", "provider_error")
    return Answer(
        headline=f"{len(good)} sources answered as agreed, {len(bad)} did not and {len(unset)} "
        "have no key.",
        facts=[Fact(label="As agreed", value=len(good)),
               Fact(label="Not as agreed", value=len(bad)),
               Fact(label="Without a key", value=len(unset))],
        tables=[Table(title="Checks", columns=["Source", "Result", "What it said"],
                      rows=[[_title(w.source), "as agreed" if r.ok
                             else "no key" if w.source in unset else "not as agreed",
                             said[w.source] if r.ok else r.reason]
                            for w, r in replies.items()])],
        notes=["A source that does not answer as agreed rests for some hours, and the next one in "
               "the order is used."],
        output_class="data", data={"good": good, "bad": bad, "no_key": unset},
        status="partial" if bad else "ok", reason_code="source_changed" if bad else "",
    )  # fmt: skip
