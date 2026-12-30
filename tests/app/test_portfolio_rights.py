"""The repairs of the joined parts hold for saved portfolios too: the rule of a file, the key,
deletion, the limit of the account, and the words of a statement. Made-up holdings and prices."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from psycopg.types.json import Jsonb

from finbuzz import sandbox
from finbuzz.core.db import Database
from finbuzz.files import store as files
from finbuzz.harness import approvals, forget
from finbuzz.quant import store as quant
from finbuzz.services import kit
from finbuzz.services.portfolio import book
from finbuzz.services.registry import all_capabilities
from finbuzz.services.risk import own

from .conftest import HOME
from .fakes import Fake
from .portfolio_help import (
    TYPED,
    answer,
    facts,
    flow,
    flow_on,
    market,
    payload,
    saved,
    table,
    waiting,
)
from .service_help import run_capability
from .test_base_holds import Nothing, source
from .test_gym_holds import seen
from .test_words_out import Spy

boxed = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
STATEMENT = (
    "Holdings as on 05-01-2026\nSymbol,ISIN,Quantity,Average Price (Rs)\n"
    "INFY,,4321,1357.25\nHDFCBANK,,8642,1234.5\n"
)
TELLING = ("4321", "4,321", "1357", "1,357", "8642", "8,642")
ASKED = [("portfolio.show", {"portfolio": "Main"}), ("portfolio.list", {}),
         ("portfolio.health", {"portfolio": "Main"}), ("risk.exposure", {"portfolio": "Main"}),
         ("risk.center", {"portfolio": "Main"})]  # fmt: skip


@pytest.fixture
def web(settings):
    files.use(settings.finbuzz_data_dir)
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def _told(db, founder, name: str, given: dict) -> str:
    """What a model gets to see when a person asks for an explanation."""
    groq = Fake("ok")
    payload(run_capability(db, founder, name, given, data=market(), groq=groq, explain=True))
    assert groq.seen, "the test must reach the model"
    return seen(groq)


def _from(db, web, founder, privacy: str) -> str:
    file = files.save(db, founder, "made-up.csv", STATEMENT.encode(), privacy=privacy).id
    saved(db, web, founder, file=str(file))
    return str(file)


@boxed
@pytest.mark.parametrize(("name", "given"), ASKED)
def test_a_portfolio_from_a_local_file_reaches_no_model(db, web, founder, name, given) -> None:
    _from(db, web, founder, "local")
    told = _told(db, founder, name, given)
    assert not [t for t in TELLING if t in told]
    assert "2 holdings" not in told and "2 saved" not in told


@boxed
def test_it_follows_the_file_when_that_is_closed_and_opened(db, web, founder) -> None:
    file = _from(db, web, founder, "model")
    show = ASKED[0]
    assert "4321" in _told(db, founder, *show)
    assert files.set_privacy(web, founder, file, "local")
    for name, given in ASKED:
        assert not [t for t in TELLING if t in _told(db, founder, name, given)], name
    assert files.set_privacy(web, founder, file, "model")
    assert "4321" in _told(db, founder, *show)
    assert files.delete(web, founder, file)
    assert "4321" in _told(db, founder, *show), "it keeps the last rule of its owner"


@boxed
def test_a_file_that_is_closed_while_the_question_waits_stays_closed(db, web, founder) -> None:
    file = files.save(db, founder, "made-up.csv", STATEMENT.encode(), privacy="model").id
    run = run_capability(db, founder, "portfolio.save", {"file": str(file)}, data=market())
    assert run["status"] == "paused"
    files.set_privacy(web, founder, file, "local")
    assert answer(db, web, founder, run, data=market())["status"] == "done"
    assert "4321" not in _told(db, founder, *ASKED[0])


@boxed
@pytest.mark.parametrize("privacy", ["local", "model"])
def test_a_file_that_is_deleted_while_the_question_waits_keeps_its_last_rule(
    db, web, founder, privacy
) -> None:
    file = files.save(db, founder, "made-up.csv", STATEMENT.encode(), privacy="model").id
    groq = Fake("ok")
    run = run_capability(db, founder, "portfolio.save", {"file": str(file)}, data=market(),
                         groq=groq, explain=True)  # fmt: skip
    files.set_privacy(web, founder, file, privacy)
    assert files.delete(web, founder, file)
    assert answer(db, web, founder, run, data=market(), groq=groq)["status"] == "done"
    is_open = privacy == "model"
    assert ("4321" in seen(groq)) is is_open, "the answer of the run itself"
    assert ("4321" in _told(db, founder, *ASKED[0])) is is_open
    saved(db, web, founder, holdings=[{"symbol": "ITC", "quantity": 77}])
    saved(db, web, founder, bring_back=1)
    assert ("4321" in _told(db, founder, *ASKED[0])) is is_open


def test_a_rule_that_only_the_row_knows_comes_back_with_it(db, web, founder, owner) -> None:
    saved(db, web, founder, holdings=[{"symbol": "ITC", "quantity": 4321}])
    owner.execute("UPDATE portfolio_versions SET made_from = %s",
                  (Jsonb([source().model_dump(mode="json")]),))  # fmt: skip
    saved(db, web, founder, holdings=[{"symbol": "ITC", "quantity": 77}])
    saved(db, web, founder, bring_back=1)
    [kept] = owner.execute(
        "SELECT made_from FROM portfolio_versions WHERE version = 3").fetchone()  # fmt: skip
    assert "nse" in [s["provider"] for s in kept]
    assert "4321" not in _told(db, founder, *ASKED[0])


@boxed
def test_an_older_version_that_comes_back_keeps_its_rule(db, web, founder) -> None:
    _from(db, web, founder, "local")
    saved(db, web, founder, holdings=[{"symbol": "ITC", "quantity": 77}])
    typed = run_capability(db, founder, "portfolio.health", {"portfolio": "Main"}, data=market())
    assert all(s["rights"]["ai_process"] for s in typed["result"]["sources"]), "typed is open"
    saved(db, web, founder, bring_back=1)
    assert not [t for t in TELLING if t in _told(db, founder, *ASKED[0])]


@boxed
def test_a_local_file_goes_through_the_workflow_and_stays_closed(db, web, founder) -> None:
    file = files.save(db, founder, "made-up.csv", STATEMENT.encode()).id
    run = flow(db, founder, "portfolio-import", {"file": str(file)})
    assert run["status"] == "paused", run["reason"]
    [asked] = waiting(db, founder)
    assert approvals.decide(web, founder, asked["id"], True)
    assert flow_on(db, founder, run["id"])["status"] == "done"
    for name, given in ASKED:
        assert not [t for t in TELLING if t in _told(db, founder, name, given)], name


# The key and deletion


def test_a_lost_key_is_not_replaced_while_portfolios_are_saved(db, web, founder, settings) -> None:
    key = settings.finbuzz_data_dir / files.KEY_FILE
    key.unlink(missing_ok=True)  # Of another test.
    files._load.cache_clear()
    saved(db, web, founder, holdings=TYPED)
    old = key.read_bytes()
    key.unlink()
    files._load.cache_clear()
    run = run_capability(db, founder, "portfolio.save", {"name": "Two", "holdings": TYPED},
                         data=market())  # fmt: skip
    assert run["result"]["payload"] is None and "backup" in run["reason"]
    with pytest.raises(files.KeyLost), db.space(founder.tenant_id) as conn:
        files.need_key(conn, make=True)
    assert not key.exists()
    key.write_bytes(old)
    files._load.cache_clear()
    assert payload(run_capability(db, founder, *ASKED[0], data=market()))


def test_a_run_that_saved_a_portfolio_can_be_deleted(db, web, founder, owner) -> None:
    done = saved(db, web, founder, holdings=TYPED)
    assert forget.run(web, founder, done["id"])
    assert owner.execute("SELECT count(*) FROM approvals").fetchone() == (0,)
    shown = run_capability(db, founder, *ASKED[0], data=market())
    assert facts(shown)["Holdings"] == 2


@boxed
def test_deleting_a_file_names_the_portfolios_that_stay(db, web, founder) -> None:
    file = _from(db, web, founder, "local")
    saved(db, web, founder, "Typed", holdings=TYPED)
    assert forget.left_of(web, founder, file).portfolios == ("Main",)


# The limit of the account


def _limit(db, web, founder, percent: int, account: int = 100_000) -> None:
    given = {"account": account, "most_position": percent}
    run = run_capability(db, founder, "risk.set_limits", given, data=market())
    if run["status"] == "paused":  # A looser limit asks first.
        run = answer(db, web, founder, run, data=market())
    payload(run)


def test_the_limit_of_the_account_is_compared_with_a_portfolio(db, web, founder) -> None:
    """20 HDFCBANK at about 1,700 are about 34% of ₹1,00,000."""
    saved(db, web, founder, holdings=TYPED)
    _limit(db, web, founder, 25)
    for name in ("portfolio.health", "portfolio.what_if"):
        more = {"changes": [{"symbol": "INFY", "quantity": -1}]} if "if" in name else {}
        run = run_capability(db, founder, name, {"portfolio": "Main", **more}, data=market())
        said = " ".join(payload(run)["notes"])
        assert "Above it: HDFCBANK" in said and "25% for one share" in said, name
        assert "You have set no limits" not in said, name
    day = run_capability(db, founder, "report.daily", {}, data=market())
    assert facts(day)["Portfolios with a broken limit"] == 1
    _limit(db, web, founder, 90)
    run = run_capability(db, founder, "portfolio.health", {"portfolio": "Main"}, data=market())
    assert "No holding is above it" in " ".join(payload(run)["notes"])


def test_the_same_share_in_two_portfolios_counts_together(db, web, founder) -> None:
    """20 HDFCBANK at about 1,660 are about 33% in each, and 66% of the one account. 10 INFY at
    about 2,620 are 52% together."""
    for name in ("Main", "Second"):
        saved(db, web, founder, name, holdings=TYPED)
    _limit(db, web, founder, 60)
    day = run_capability(db, founder, "report.daily", {}, data=market())
    assert facts(day)["Portfolios with a broken limit"] == 0
    assert facts(day)["Limit for one share, all portfolios together"] == "broken"
    assert "Together they break the limit" in payload(day)["headline"]
    assert "Above it: HDFCBANK" in " ".join(payload(day)["notes"])
    twice = run_capability(db, founder, "report.daily", {"portfolios": ["Main", "Main"]},
                           data=market())  # fmt: skip
    assert "Together" not in payload(twice)["headline"], "one portfolio named twice is one"
    for name, count in (("Main", 0), ("*", 1)):
        run = run_capability(db, founder, "portfolio.health", {"portfolio": name}, data=market())
        assert facts(run)["Shares above the limit under Risk limits"] == count
        assert ("It breaks the limit for one share" in payload(run)["headline"]) is bool(count)
        assert "hold it elsewhere" in " ".join(payload(run)["notes"])


def test_a_change_that_breaks_the_limit_of_the_account_says_so(db, web, founder) -> None:
    saved(db, web, founder, holdings=TYPED, cash=1_000_000)
    _limit(db, web, founder, 50)
    for more, breaks in ((5, False), (30, True)):
        given = {"changes": [{"symbol": "HDFCBANK", "quantity": more}]}
        run = run_capability(db, founder, "portfolio.what_if", given, data=market())
        assert ("It breaks the limit for one share" in payload(run)["headline"]) is breaks


@pytest.mark.parametrize("where", ["one portfolio", "two portfolios", "one that cannot be read"])
def test_the_preview_of_orders_counts_the_share_in_every_portfolio(
    db, web, founder, monkeypatch, where
) -> None:
    """Each portfolio alone keeps the limit. Together they break it."""
    more = [{"symbol": "HDFCBANK", "quantity": 10}]
    saved(db, web, founder, holdings=TYPED, cash=1_000_000)
    saved(db, web, founder, "Plan", holdings=more, cash=1_000_000)
    if where != "one portfolio":
        saved(db, web, founder, "Mother", holdings=more)
    _limit(db, web, founder, 40)
    if where == "one that cannot be read":
        real = book.load

        def load(ctx, name="", *more, **others):
            if name == "Mother":
                raise kit.CannotDo("not now")
            return real(ctx, name, *more, **others)

        monkeypatch.setattr(book, "load", load)
    run = run_capability(db, founder, "portfolio.preview", {"portfolio": "Main"}, data=market())
    fine = {r[0]: r[1] for r in table(run, "Before you order")}
    want = {"one portfolio": "yes", "two portfolios": "no", "one that cannot be read": "not known"}
    assert fine["Limit for one share under Risk limits"] == want[where]
    assert "all your saved portfolios together" in " ".join(payload(run)["notes"])


def _position(key: str, value: int | None = 10, why: str = "") -> book.Position:
    price = None if value is None else Decimal(value)
    return book.Position(key, key, key, "share", Decimal(1), price=price, why=why)


@pytest.mark.parametrize(
    ("held", "more", "state"),
    [([_position("A")], {}, "kept"), ([_position("A", 21)], {}, "broken"),
     ([_position("A", 20)], {}, "kept"), ([], {}, "kept"),
     ([_position("A"), _position("B", None)], {}, "not verified"),
     ([_position("A"), _position("row 2", 5, "nobody knows it")], {}, "not verified"),
     ([_position("A", 21), _position("B", None)], {}, "broken"),
     ([_position("A")], {"holes": "rows_missing"}, "not verified"),
     ([_position("A")], {"moved": "splits_unknown"}, "not verified"),
     ([_position("A", 90)], {"on": date(2026, 1, 1)}, "")],
)  # fmt: skip
def test_the_limit_is_kept_only_when_everything_is_known(monkeypatch, held, more, state) -> None:
    limit = own.Saved(Decimal(20), Decimal(100), "IN")
    monkeypatch.setattr(own, "saved", lambda *_: limit)
    one = book.Book("IN", tuple(held), **more)
    made = own.of_books(None, one)
    assert made.state == state and made.notes and bool(made.facts) is bool(state)
    if state == "kept" and held:
        assert own.of_books(None, one, one, one).is_broken, "30 of 100, or 60"
    twice = own.of_books(None, *[book.Book("IN", (_position("row 1", 15, "nobody"),))] * 2)
    assert twice.state == "not verified", "two rows that nobody knows are not one share"


def test_an_earlier_day_is_not_compared_with_the_account_of_today(db, web, founder) -> None:
    then = str(date.today() - timedelta(5))
    saved(db, web, founder, holdings=TYPED, counted_on=str(date.today() - timedelta(20)))
    _limit(db, web, founder, 5)
    for name in ("portfolio.health", "risk.exposure"):
        run = run_capability(db, founder, name, {"portfolio": "Main", "on": then}, data=market())
        said = " ".join(payload(run)["notes"])
        assert "not compared when you choose a day" in said, name
        assert "It breaks" not in payload(run)["headline"], name
        assert "all your limits" not in payload(run)["headline"], name


@pytest.mark.parametrize(
    ("kept", "head"),
    [([], "You are inside the usual marks. You have set no limits of your own."),
     ([{"what": "group", "name": "banks", "most": 90}], "You are inside all your limits."),
     ([{"what": "one_holding", "most": 90}], "You are inside all your limits.")],
)  # fmt: skip
def test_the_exposure_calls_only_real_limits_yours(db, web, founder, kept, head) -> None:
    saved(db, web, founder, holdings=TYPED, cash=10_000_000, limits=kept)
    run = run_capability(db, founder, "risk.exposure", {"portfolio": "Main"}, data=market())
    assert payload(run)["headline"] == head


def test_the_exposure_names_both_limits(db, web, founder) -> None:
    saved(db, web, founder, holdings=TYPED, cash=10_000_000,
          limits=[{"what": "one_holding", "most": 30}])  # fmt: skip
    _limit(db, web, founder, 30)
    run = run_capability(db, founder, "risk.exposure", {"portfolio": "Main"}, data=market())
    [row] = table(run, "Limits broken and marks exceeded")
    assert row[1] == "HDFCBANK" and row[4:] == ["yours", "your account"]
    _limit(db, web, founder, 30, 10_000_000)
    run = run_capability(db, founder, "risk.exposure", {"portfolio": "Main"}, data=market())
    head = payload(run)["headline"]
    assert "holding 30% of your account" in head and "holding 30% of everything" in head
    assert "not checked here" in head and "all your limits" not in head
    assert "saved with the portfolio" not in head, "it is named already"


def test_a_plan_never_says_that_it_keeps_every_limit_when_it_breaks_one(db, web, founder) -> None:
    saved(db, web, founder, holdings=TYPED, cash=20_000)
    given = {"portfolio": "Main", "limits": [{"what": "one_holding", "most": 70}]}
    run = run_capability(db, founder, "portfolio.build", given, data=market())
    assert "You are inside your limits" in payload(run)["headline"]
    _limit(db, web, founder, 5)
    given["keep"] = ["HDFCBANK"]  # Kept as it is, it stays above the saved limit.
    run = run_capability(db, founder, "portfolio.build", given, data=market())
    assert "It breaks the limit for one share" in payload(run)["headline"]
    assert "It keeps every limit" not in payload(run)["headline"]
    assert "inside your limits" not in payload(run)["headline"]
    plan = {"run": str(run["id"]), "plan": 1}
    asked = run_capability(db, founder, "portfolio.save_plan", plan, data=market())
    [question] = [w for w in waiting(db, founder) if w["run_id"] == asked["id"]]
    assert "Plan: it breaks the limit for one share" in question["says"]
    _limit(db, web, founder, 95)
    run = run_capability(db, founder, "portfolio.build", given, data=market())
    assert "It keeps the limits that were checked" in payload(run)["headline"]
    assert "calm hours" in " ".join(payload(run)["notes"]), "what was not compared is named"


# Words, tries and two presses


@boxed
@pytest.mark.parametrize("lets", [False, True])
def test_names_of_a_statement_go_outside_only_when_the_person_says_so(
    db, web, founder, lets
) -> None:
    data = Spy(today=date.today())
    data.share("AAPL", market="US", start=date(2026, 1, 1), days=30, price=200, name="Apple Inc")
    text = "Symbol,Name,Quantity,Average Price (USD)\n,Wombat Private Holdings,4321,12.5\n"
    file = files.save(db, founder, "us.csv", text.encode()).id
    given = {"name": "Abroad", "market": "US", "file": str(file), "names_outside": lets}
    run = run_capability(db, founder, "portfolio.draft", given, data=data)
    assert facts(run)["Not matched"] == 1
    assert ("Wombat Private Holdings" in data.sent) is lets
    assert not [w for w in data.sent if "4321" in w]


def test_a_try_keeps_the_rule_of_its_prices(db, founder, monkeypatch) -> None:
    def tries(ctx, given):
        ctx.source(source())
        with ctx.space() as conn:
            made = quant.count_try(conn, "k", None, "study", {}, date(2026, 1, 1),
                                   date(2026, 1, 2), {}, None, ctx.run.id)  # fmt: skip
        assert [s["provider"] for s in made["made_from"]] == ["nse"]
        return kit.Answer(headline="Counted.")

    made = kit.Capability(id="t.tries", service="Data & Rulebook", title="It", does="Does it",
                          takes=Nothing, run=tries)  # fmt: skip
    monkeypatch.setitem(all_capabilities(), "t.tries", made)
    assert payload(run_capability(db, founder, "t.tries", {}))["headline"] == "Counted."


def test_a_second_press_starts_no_second_workflow(asha, owner) -> None:
    page = asha.get("/workflows/portfolio-holdings-review").text
    key = page.split('name="_key" value="')[1].split('"')[0]
    sent = {"portfolio": "Main", "_key": key}
    where = [
        asha.post("/workflows/portfolio-holdings-review", data=sent, headers={"Origin": HOME})
        for _ in range(2)
    ]
    assert [w.status_code for w in where] == [303, 303]
    assert where[1].headers["location"] == where[0].headers["location"] + "?twice=1"
    assert owner.execute("SELECT count(*) FROM runs").fetchone() == (1,)
