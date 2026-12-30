"""The base keeps its promises when a service on top of it is careless or a run is stopped."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, date, datetime
from typing import Literal

import psycopg
import pytest
from pydantic import Field, ValidationError

from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.data.contracts import DataGap, Instrument
from finbuzz.harness.engine import Run
from finbuzz.models.contracts import Paused
from finbuzz.services import kit
from finbuzz.services import run as service_run
from finbuzz.services.registry import all_capabilities
from finbuzz.services.words import show
from finbuzz.web import forms

from .conftest import HOME, member
from .fakes import Fake
from .service_help import go_on, run_capability

ORIGIN = {"Origin": HOME}
SECRET = 98765.4
OWNER_ONLY = Rights(store=True, display_owner=True)
OPEN = Rights(store=True, display_owner=True, display_others=True, ai_process=True, derive=True)


class Nothing(kit.Given):
    x: float = Field(0, description="A number")


def source(rights: Rights = OWNER_ONLY, provider: str = "nse") -> SourceRef:
    return SourceRef(
        provider=provider, dataset="prices", retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
        licence_id="t", rights=rights,
    )  # fmt: skip


class Shop:
    """A data engine with one share in it."""

    def find(self, text, market=None):
        return [Instrument(symbol="INFY", market="IN", kind="share", name=text, source=source())]

    def events(self, start, end):
        return []


@pytest.fixture
def make(monkeypatch):
    def add(run, name="test.it", takes=Nothing, **more) -> str:
        about = {"service": "Data & Rulebook", "title": "It", "does": "Does it", **more}
        held = kit.Capability(id=name, takes=takes, run=run, **about)
        monkeypatch.setitem(all_capabilities(), name, held)
        return name

    return add


@pytest.fixture
def ravi(settings, owner, founder):
    return member(settings, owner, "ravi@example.com")


# Rights


def test_a_run_that_goes_on_still_knows_what_may_not_leave(db, founder, make) -> None:
    stop = {"now": True}

    def work(ctx: kit.Context, given: Nothing) -> kit.Answer:
        def fetch() -> dict:
            ctx.source(source())
            return {"close": SECRET}

        got = ctx.step("fetch", fetch)
        if stop["now"]:
            raise Paused("test", "stopped", None)
        ctx.model("explain", "explain.result", f"close is {got['close']}")
        return kit.Answer(headline="Done")

    run_id = service_run.start(db, founder, make(work), {})
    assert go_on(db, founder, run_id, data=Shop())["status"] == "paused"
    stop["now"] = False
    groq = Fake("Fine")
    run = go_on(db, founder, run_id, data=Shop(), groq=groq)

    assert run["result"]["status"] == "not_entitled" and not groq.seen


def test_a_search_result_is_a_source_too(db, ravi, make) -> None:
    def work(ctx: kit.Context, given: Nothing) -> kit.Answer:
        return kit.Answer(headline=ctx.data.find("Licensed Name")[0].name)

    run = run_capability(db, ravi, make(work), {}, data=Shop())
    assert run["result"]["status"] == "not_entitled" and "Licensed" not in str(run)


def test_data_without_a_source_is_a_fault_and_nothing_found_is_said(db, founder, make) -> None:
    class Bad(Shop):
        def find(self, text, market=None):
            return [Nothing()]

    def work(ctx: kit.Context, given: Nothing) -> kit.Answer:
        return kit.Answer(headline=f"{len(ctx.data.find('x'))} found")

    assert run_capability(db, founder, make(work), {}, data=Bad())["status"] == "failed"

    def none(ctx: kit.Context, given: Nothing) -> kit.Answer:
        return kit.Answer(headline=f"{len(ctx.data.events(1, 2))} events")

    run = run_capability(db, founder, make(none, "test.none"), {}, data=Shop())
    assert "nothing" in run["result"]["sources"][0]["dataset"]


def test_the_stricter_of_two_records_of_one_source_counts(db, founder) -> None:
    ctx = _context(db, founder)
    ctx.source(source(OPEN))
    ctx.source(source(OWNER_ONLY))
    assert not ctx.may("ai_process")


def _context(db, founder) -> kit.Context:
    run_id = service_run.start(db, founder, "sums.loan", all_capabilities()["sums.loan"].example)
    return kit.Context(Run(db, founder.tenant_id, run_id, {}), Shop())


def test_a_capability_inside_another_hides_nothing(db, founder, ravi, make) -> None:
    def inner(ctx: kit.Context, given: Nothing) -> kit.Answer:
        return kit.Answer(
            headline="Buy INFY, target 2000", output_class="security_opinion", status="stale",
            reason_code="old", sources=[source(OPEN)],
        )  # fmt: skip

    def outer(ctx: kit.Context, given: Nothing) -> kit.Answer:
        return kit.Answer(headline=ctx.call("test.inner").headline)

    make(inner, "test.inner")
    name = make(outer, "test.outer")
    mine = run_capability(db, founder, name, {}, data=Shop())["result"]
    assert (mine["status"], mine["output_class"]) == ("stale", "security_opinion")
    assert mine["reason_code"] == "old" and mine["sources"][0]["provider"] == "nse"
    theirs = run_capability(db, ravi, name, {}, data=Shop())
    assert theirs["result"]["status"] == "blocked_policy" and "Buy" not in str(theirs)

    make(inner, "test.inner", feature="live_order")
    assert run_capability(db, founder, name, {}, data=Shop())["result"]["status"] == "blocked_gate"


def test_a_reason_may_not_give_away_what_the_result_may_not(db, founder, ravi, make) -> None:
    def work(ctx: kit.Context, given: Nothing) -> kit.Answer:
        ctx.source(source())
        raise kit.CannotDo(f"price {SECRET} is below the stop")

    name = make(work)
    assert str(SECRET) in run_capability(db, founder, name, {}, data=Shop())["reason"]
    assert str(SECRET) not in str(run_capability(db, ravi, name, {}, data=Shop()))


def test_a_tester_gets_their_own_numbers_beside_open_data(db, ravi, make) -> None:
    def work(ctx: kit.Context, given: Nothing) -> kit.Answer:
        ctx.own("your number")
        ctx.source(source(OPEN))
        return kit.Answer(headline="Done")

    assert run_capability(db, ravi, make(work), {}, data=Shop())["result"]["status"] == "ok"


# People and the worker


def test_the_worker_cannot_sign_in_as_a_person(settings, founder) -> None:
    with psycopg.connect(settings.worker_url) as conn:
        conn.execute("SET ROLE finbuzz_app")
        with pytest.raises(psycopg.errors.RaiseException, match="only a person"):
            conn.execute(
                "SELECT auth.open_session(%s, %s, '1 day')",
                (founder.id, hashlib.sha256(b"forged").digest()),
            )


def test_a_run_cannot_hang_under_someone_elses(db, founder, ravi) -> None:
    given = all_capabilities()["sums.loan"].example
    mine = service_run.start(db, founder, "sums.loan", given)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        service_run.start(db, ravi, "sums.loan", given, parent_id=mine)


# Explaining


def test_a_judgement_question_makes_the_reply_an_opinion(db, founder, ravi) -> None:
    given = all_capabilities()["sums.loan"].example
    ask = {"explain": True, "question": "Should I buy this stock?"}

    theirs = run_capability(db, ravi, "sums.loan", given, groq=Fake("Yes, I would."), **ask)
    assert "I would" not in str(theirs["result"])
    mine = run_capability(db, founder, "sums.loan", given, groq=Fake("Yes, I would."), **ask)
    assert mine["result"]["output_class"] == "security_opinion"


def test_a_model_that_may_not_see_figures_sees_none_and_makes_none(db, founder, make) -> None:
    def work(ctx: kit.Context, given: Nothing) -> kit.Answer:
        ctx.source(source())
        facts = [
            kit.Fact(label=f"Gain over your price of {SECRET}", value=5, how=f"x / {SECRET}"),
            *(kit.Fact(label=f"The 200-day average, {n}", value=n) for n in "abcdefghijklm"),
        ]
        return kit.Answer(headline="Done", facts=facts)

    groq = Fake("It rose 12% to {{0}} over the 200-day average {{99}}, slot {{123}}.")
    run = run_capability(db, founder, make(work), {}, data=Shop(), groq=groq, explain=True)

    sent = groq.seen[0][1].messages[0]["content"]
    assert "98765" not in sent and "200-day" in sent
    said = run["result"]["payload"]
    assert "12%" not in said["text"] and said["removed"] == 1
    assert "{{" not in said["text"] and "200-day" in said["text"]


def test_two_results_in_one_run_do_not_share_an_explanation(db, founder) -> None:
    held = all_capabilities()["sums.loan"]
    run_id = service_run.start(db, founder, held.id, held.example, explain=True)
    run = Run(db, founder.tenant_id, run_id, {"groq": Fake("One.", "Two.")}, lambda _: None)

    one = service_run.perform(run, held, Shop(), prefix="a:")
    two = service_run.perform(run, held, Shop(), given={**held.example, "months": 12}, prefix="b:")
    assert (one.payload["text"], two.payload["text"]) == ("One.", "Two.")
    assert one.payload["facts"] != two.payload["facts"]


def test_an_old_model_answer_is_not_used_for_new_data(db, founder, make) -> None:
    now = {"value": 100, "stop": True}

    def work(ctx: kit.Context, given: Nothing) -> kit.Answer:
        ctx.own("x")
        said = ctx.model("explain", "explain.result", f"value {now['value']}")["text"]
        if now["stop"]:
            raise Paused("test", "stopped", None)
        return kit.Answer(headline=said)

    run_id = service_run.start(db, founder, make(work), {})
    go_on(db, founder, run_id, data=Shop(), groq=Fake("saw 100"))
    now.update(value=200, stop=False)
    run = go_on(db, founder, run_id, data=Shop(), groq=Fake("saw 200"))
    assert run["result"]["payload"]["headline"] == "saw 200"


# Results


def test_every_ending_a_service_can_name_gives_a_result(db, founder, make) -> None:
    def gap(ctx: kit.Context, given: Nothing) -> kit.Answer:
        raise DataGap("old", "the price is from last week", "stale")

    def cannot(ctx: kit.Context, given: Nothing) -> kit.Answer:
        raise kit.CannotDo("no", status="ok")

    def stale(ctx: kit.Context, given: Nothing) -> kit.Answer:
        return kit.Answer(headline="Old", status="stale")

    def nan(ctx: kit.Context, given: Nothing) -> kit.Answer:
        import numpy as np

        return kit.Answer(
            headline="Gap", facts=[kit.Fact(label="a", value=math.nan)],
            tables=[kit.Table(title="t", columns=["a"], rows=[[np.float64("inf")], [np.int64(5)]])],
            data={"x": [math.nan, np.int64(3), date(2026, 1, 2)]},
        )  # fmt: skip

    def result(run) -> dict:
        return run_capability(db, founder, make(run), {}, data=Shop())["result"]

    assert result(gap)["status"] == "missing"
    assert result(cannot)["status"] == "not_evaluable"
    assert result(stale)["reason_code"] == "stale"
    made = result(nan)["payload"]
    assert made["facts"][0]["value"] is None and made["tables"][0]["rows"] == [[None], [5]]
    assert made["data"] == {"x": [None, 3, "2026-01-02"]}


@pytest.mark.parametrize(
    ("value", "unit", "text"),
    [("nan", "", "nan"), ("Infinity", "INR", "not known"), (math.nan, "", "not known"),
     ("500325", "", "500325"), ("007", "", "007"), (2026, "", "2026"), ("1500.50", "INR",
     "₹1,500.50"), (2026, "INR", "₹2,026")],
)  # fmt: skip
def test_codes_and_years_are_not_written_as_amounts(value, unit, text) -> None:
    assert show(value, unit) == text


# Input


class Shapes(kit.Given):
    amounts: list[float] = Field([], description="Amounts")
    codes: list[str] = Field([], description="Codes")
    size: Literal[1, 3, 5] = Field(3, description="Size")
    kind: Literal["a", "b"] | None = Field(None, description="Kind")
    known: bool | None = Field(None, description="Known")
    more: dict = Field({}, description="More")


def shaped(**sent: str) -> Shapes:
    held = kit.Capability("t", "s", "t", "d", Shapes, lambda *_: None)  # type: ignore[arg-type]
    return Shapes.model_validate(forms.read(held, sent))


def test_a_form_gives_the_values_that_were_typed() -> None:
    assert shaped(amounts="5").amounts == [5]
    assert shaped(amounts="5, 10\n2.5").amounts == [5, 10, 2.5]
    assert shaped(amounts="[1, 2]").amounts == [1, 2]
    assert shaped(codes="500325").codes == ["500325"]
    assert shaped(codes="INFY,TCS\nM&M").codes == ["INFY", "TCS", "M&M"]
    assert shaped(size="5").size == 5
    assert shaped().known is None and shaped(known="false").known is False
    assert shaped(kind="").kind is None
    with pytest.raises(ValidationError):
        shaped(amounts="1,00,000")


@pytest.mark.parametrize("text", ["9" * 5000, "[" * 100_000, "{"])
def test_a_box_full_of_nonsense_is_an_input_error(text: str) -> None:
    with pytest.raises(ValidationError):
        shaped(more=text)


def test_odd_characters_and_numbers_are_no_server_error(asha, monkeypatch, make) -> None:
    good = all_capabilities()["sums.loan"].example
    for odd in ("a\\u0000b", "a\\ud800b"):
        body = f'{{"question": "{odd}", "given": {json.dumps(good)}}}'
        sent = asha.post(
            "/api/capabilities/sums.loan/runs", content=body,
            headers={**ORIGIN, "Content-Type": "application/json"},
        )  # fmt: skip
        assert sent.status_code in (201, 422)
    make(lambda ctx, given: None, "test.free")
    for number in ("NaN", "1e400"):
        sent = asha.post(
            "/api/capabilities/test.free/runs", content=f'{{"given": {{"x": {number}}}}}',
            headers={**ORIGIN, "Content-Type": "application/json"},
        )  # fmt: skip
        assert sent.status_code == 422, number
