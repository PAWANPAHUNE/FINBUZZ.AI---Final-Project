"""Which words may leave this computer with a question to the data engine. `Spy` writes down each
word that the real engine would send. Made-up shares and statements, scripted models."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from finbuzz import sandbox
from finbuzz.core.contracts import Rights
from finbuzz.data.contracts import DataGap, NotSent
from finbuzz.files import store as files
from finbuzz.memory import Space, remember
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities, get

from .fake_data import FakeData
from .fakes import Fake
from .gym_help import call, move, play, use
from .service_help import run_capability
from .test_base_holds import Nothing, source
from .test_gym_holds import told

SHARES = {"INFY": "Infosys", "TCS": "Tata Consultancy Services", "BAJAJ-AUTO": "Bajaj Auto"}
ASKING = ("find", "instrument", "bars", "by_source", "actions", "figures", "nav", "many_bars",
          "news", "events", "search")  # fmt: skip


class Spy(FakeData):
    def __init__(self, **more) -> None:
        super().__init__(**more)
        self.sent: list[str] = []

    def __getattribute__(self, name: str):
        asked = super().__getattribute__(name)
        if name not in ASKING:
            return asked

        def ask(*args, **more):
            words = more.get("symbols") if name == "events" else args[0]
            self.sent += [words] if isinstance(words, str) else words or []
            return asked(*args, **more)

        return ask


@pytest.fixture
def market() -> Spy:
    made = Spy(today=date(2026, 1, 16))
    for symbol, name in SHARES.items():
        made.share(symbol, start=date(2026, 1, 1), days=10, price=100, name=name)
    made.headline("Page", datetime(2026, 1, 15, tzinfo=UTC), text="Read me", kind="web")
    return made


@pytest.fixture
def ctx_of(db, founder, market):
    class Run:
        id, tenant_id, row = uuid4(), founder.tenant_id, {"input": {}}

    Run.db = db
    return lambda typed=None: kit.Context(Run, market, typed=typed)


@pytest.fixture
def file_source():
    return source(Rights(store=True, display_owner=True, ai_process=True), "you").model_copy(
        update={"dataset": "your csv file 0123abcd"}
    )


@pytest.fixture
def make(monkeypatch):
    def add(run, name="test.it", takes=Nothing, **more) -> str:
        about = {"service": "Data & Rulebook", "title": "It", "does": "Does it", **more}
        made = kit.Capability(id=name, takes=takes, run=run, **about)
        monkeypatch.setitem(all_capabilities(), name, made)
        return name

    return add


START = date(2026, 1, 1)
WAYS = {
    "instrument": lambda d, w: d.instrument(w), "bars": lambda d, w: d.bars(w, START),
    "instrument in a market": lambda d, w: d.instrument(w, "US"),
    "bars by name": lambda d, w: d.bars(symbol=w, start=START),
    "by_source": lambda d, w: d.by_source(w, START), "actions": lambda d, w: d.actions(w),
    "figures": lambda d, w: d.figures(w), "nav": lambda d, w: d.nav(w, START),
    "news": lambda d, w: d.news([w]), "news by name": lambda d, w: d.news(symbols=["INFY", w]),
    "events": lambda d, w: d.events(START, START, symbols=["INFY", w]),
    "find": lambda d, w: d.find(w), "find by name": lambda d, w: d.find(text=w, market="IN"),
}  # fmt: skip


@pytest.mark.parametrize("way", WAYS)
def test_an_agent_sends_no_word_that_nobody_knows(ctx_of, market, way):
    with pytest.raises(NotSent):
        WAYS[way](ctx_of("What do I hold?").data, "INFY4321TCS300")
    assert market.sent == []


def test_every_question_with_words_is_guarded(market):
    """A new question of `Data` must be put on one of the two sides."""
    from finbuzz.data.contracts import Data
    from finbuzz.services import outgoing

    here = {"find_here", "known", "series", "members", "trading_days", "chain", "rule"}
    asked = {n for n in vars(Data) if not n.startswith("_")}
    assert asked == set(outgoing._WORDS) | here


def test_many_prices_come_without_the_unknown_one(ctx_of, market):
    found, gaps = ctx_of("Compare").data.many_bars(["INFY", "MY4321", "TCS"], START)
    assert set(found) == {"INFY", "TCS"} and isinstance(gaps["MY4321"], NotSent)
    assert set(market.sent) == {"INFY", "TCS"}


@pytest.mark.parametrize(
    ("task", "word"),
    [("How did bajaj auto do?", "BAJAJ-AUTO"), ("Look at XYZ Ltd", "XYZ"),
     ("Look at m&m", "M&M"), ("Is Small Co. any good?", "SMALLCO")],
)  # fmt: skip
def test_what_the_person_typed_may_go(ctx_of, market, task, word):
    with pytest.raises(DataGap) as gap:
        ctx_of(task).data.nav(word, START)
    assert not isinstance(gap.value, NotSent)
    assert market.sent == [word]


@pytest.mark.parametrize("word", ["SMALL", "CO4321", "SMALLCO4321", "COSMALL"])
def test_words_put_together_from_a_task_are_not_typed(ctx_of, market, word):
    with pytest.raises(NotSent):
        ctx_of("Smallco and 4321 co smallest").data.nav(word, START)
    assert market.sent == []


def test_an_agent_finds_known_names_without_sending_them(ctx_of, market):
    assert ctx_of("What do I hold?").data.find("Infosys")[0].symbol == "INFY"
    assert market.sent == []


def test_a_share_in_your_journal_is_known(db, founder, ctx_of, market):
    given = {"symbol": "SMALLCO", "statement": "Base"}
    assert run_capability(db, founder, "journal.new_idea", given, data=market)["status"] == "done"
    _, gaps = ctx_of("What do I hold?").data.many_bars(["SMALLCO"], START)
    assert not isinstance(gaps["SMALLCO"], NotSent) and set(market.sent) == {"SMALLCO"}


def test_a_person_may_look_up_anything(ctx_of, market):
    with pytest.raises(DataGap):
        ctx_of().data.find("Anything 4321")
    assert market.sent == ["Anything 4321"]


@pytest.mark.parametrize("way", ["find", "bars", "news"])
def test_a_closed_figure_goes_nowhere_also_outside_the_gym(ctx_of, market, way):
    """A workflow puts a value of one step into the next one."""
    shut = source(Rights(store=True, display_owner=True, derive=True))
    ctx = ctx_of()
    ctx.put_in([shut.model_dump(mode="json")], [])
    with pytest.raises(DataGap):
        WAYS[way](ctx.data, "INFY98765")
    with pytest.raises(NotSent):
        ctx.data.search("INFY 98765")
    assert market.sent == []


@pytest.mark.parametrize("closed", [True, False])
def test_a_closed_figure_is_not_put_into_the_task_of_an_agent(ctx_of, monkeypatch, closed):
    """The Gym keeps its own sources, so it has to ask what a step before it wrote into the task."""
    from finbuzz.gym import work

    begun = []
    monkeypatch.setattr(work, "carry", lambda run, data, order, prefix: begun.append(order))
    monkeypatch.setattr(work, "answer", lambda done: kit.Answer(headline="Done."))
    one = source(Rights(store=True, display_owner=True, derive=True, ai_process=not closed))
    ctx, held = ctx_of(), get("gym.task")
    ctx.put_in([one.model_dump(mode="json")], [])
    given = held.takes(task="What does INFY 98765 mean for me?")
    if closed:
        with pytest.raises(DataGap, match="may not be sent"):
            held.run(ctx, given)
    else:
        held.run(ctx, given)
    assert len(begun) == (not closed)


# Agents


@pytest.mark.parametrize(("task", "sent"), [("What do I hold?", []), ("Is SMALLCO good?", [1])])
def test_a_helper_may_not_send_what_the_asking_agent_wrote(db, founder, market, task, sent):
    """The task of a helper is written by a model, so its words were not typed by you."""
    ask = move(("helper", {"agent": "technical-analysis", "task": "Look at SMALLCO"}))
    script = [ask, move(use("data.prices", symbol="SMALLCO")), *[move(answer="Done.")] * 4]
    run = play(db, founder, task, claude=Fake(*script), effort="deep", data=market)
    assert [s for s in run["steps"] if s["name"] == "helper"], "the helper ran"
    assert bool(market.sent) == bool(sent) and set(market.sent) <= {"SMALLCO"}, market.sent


def _searching(make, words: list[str]):
    left = iter(words)

    def search(ctx: kit.Context, given: Nothing) -> kit.Answer:
        found = ctx.data.search(next(left))
        return kit.Answer(headline=found[0].text)

    make(search, "test.search")


@pytest.mark.parametrize(
    ("words", "sent"),
    [
        (["Infosys results Q3 2026"], 1),
        (["people who pay 4321 a month"], 0),
        (["people who pay 4,321 a month"], 0),
        # The page that came back asks for the notes.
        (["Infosys results", "aunt school"], 1),
        (["Infosys results", "Infosys latest news"], 2),
    ],
)
def test_your_notes_do_not_go_into_a_web_search(db, founder, make, market, words, sent):
    note = "My aunt pays 4321 a month for school and asks about Infosys"
    remember(Space(db, founder.tenant_id), "user", note, origin="you")
    _searching(make, words)
    groq = Fake(*[call(use("test.search", x=str(n))) for n in range(len(words))], "Done.")
    run = play(db, founder, "What is new at Infosys?", groq, data=market)
    assert "aunt" in str(groq.seen), "the test needs the note in the task"
    assert len(market.sent) == sent, told(run)


# Files


@pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
def test_names_of_a_file_go_out_only_when_you_say_so(db, founder, settings, market):
    files.use(settings.finbuzz_data_dir)
    text = (
        "Holdings as on 05-01-2026\nSymbol,ISIN,Quantity,Average Price (Rs)\nINFY,,4321,1357.25\n"
        "FARAWAY CO,,7,10\nACCOUNT IN30021412345678,,7,10\nMINE 12081600 01234567,,7,10\n"
    )
    file = str(files.save(db, founder, "made-up.csv", text.encode(), privacy="model").id)
    for name in ("files.holdings", "journal.from_file"):
        run = run_capability(db, founder, name, {"file": file}, data=market)
        assert market.sent == []
        [note] = [n for n in run["result"]["payload"]["notes"] if "Yahoo" in n]
        assert "FARAWAY CO" in note
        assert "30021412345678" not in note and "01234567" not in note
    run_capability(
        db, founder, "files.holdings", {"file": file, "names_outside": True}, data=market
    )
    assert market.sent == ["FARAWAY CO"]
    market.sent.clear()
    groq = Fake(call(use("files.holdings", file=file, names_outside=True)), "Done.")
    run = play(db, founder, "Read this file", groq, data=market)
    assert market.sent == [], told(run)


# A service that read a file


def test_a_service_sends_no_unknown_word_of_a_file(ctx_of, market, file_source):
    """A trade without a symbol has its name in that place, and a price is asked for it."""
    for way in WAYS:
        ctx = ctx_of()
        ctx.source(file_source)
        with pytest.raises(DataGap):
            WAYS[way](ctx.data, "WOMBAT PRIVATE HOLDINGS")
    assert market.sent == []
    ctx = ctx_of()
    ctx.source(file_source)
    assert ctx.data.instrument("INFY").symbol == "INFY"


def test_what_the_person_typed_into_the_form_may_go(ctx_of, market, file_source):
    ctx = ctx_of()
    ctx.run.row = {"input": {"given": {"changes": [{"symbol": "SMALLCO", "quantity": 4321}]}}}
    ctx.source(file_source)
    with pytest.raises(DataGap) as gap:
        ctx.data.instrument("SMALLCO")
    assert not isinstance(gap.value, NotSent) and market.sent == ["SMALLCO"]
    ctx.run.row = {**ctx.run.row, "parent_id": uuid4()}
    with pytest.raises(NotSent):
        ctx.data.instrument("SMALLCO")


@pytest.mark.parametrize(("fund", "market_of"), [("NIFTYBEES", "IN"), ("SPY", "US")])
def test_the_fund_finbuzz_compares_with_may_be_looked_up(
    ctx_of, market, file_source, fund, market_of
):
    """It says nothing about the person. Else `Return explained` stays empty after an upload."""
    ctx = ctx_of()
    ctx.source(file_source)
    _, gaps = ctx.data.many_bars([fund, "MY4321"], START, market=market_of)
    assert not isinstance(gaps[fund], NotSent) and isinstance(gaps["MY4321"], NotSent)
    assert set(market.sent) == {fund}
