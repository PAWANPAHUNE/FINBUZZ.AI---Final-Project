"""One definition gives a form, an API route and a saved run with sources."""

from __future__ import annotations

from datetime import UTC, date, datetime

import psycopg
import pytest

from finbuzz.core.config import Settings
from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.data.contracts import Bar, Bars
from finbuzz.finance import loans, returns
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities
from finbuzz.services.words import show

from .conftest import HOME, member
from .fakes import Fake
from .service_help import run_capability

ORIGIN = {"Origin": HOME}
SECRET = 98765.4


class PriceInput(kit.Given):
    symbol: str


def price(ctx: kit.Context, given: PriceInput) -> kit.Answer:
    bars = ctx.data.bars(given.symbol, date(2026, 1, 1))
    return kit.Answer(
        headline="Done.", facts=[kit.Fact(label="Last price", value=bars.last.close, unit="INR")]
    )


class OneBar:
    def __init__(self, rights: Rights) -> None:
        self.rights = rights

    def bars(self, symbol, start, end=None, **_):
        day = Bar(day=start, open=1, high=1, low=1, close=SECRET, volume=1)
        source = SourceRef(
            provider="yahoo", dataset="prices", retrieved_at=datetime.now(UTC), licence_id="t",
            rights=self.rights,
        )  # fmt: skip
        return Bars(
            symbol=symbol, market="IN", currency="INR", adjusted=True, rows=(day,), source=source
        )


@pytest.fixture
def priced(monkeypatch):
    held = kit.Capability(
        id="test.price", service="Data & Rulebook", title="Price", does="Shows a price",
        takes=PriceInput, run=price,
    )  # fmt: skip
    monkeypatch.setitem(all_capabilities(), held.id, held)


def test_the_loan_payment_matches_a_hand_worked_example() -> None:
    # 50 lakh at 8.5% for 20 years: 43,391.16 by the standard formula.
    assert round(loans.monthly_payment(5_000_000, 0.085, 240), 2) == 43391.16
    plan = loans.schedule(5_000_000, 0.085, 240)
    assert plan[-1].balance == 0
    assert round(sum(p.principal for p in plan), 2) == 5_000_000
    assert loans.monthly_payment(1200, 0, 12) == 100


def test_a_sip_counts_both_rate_kinds_and_both_payment_times() -> None:
    # 10,000 a month, 1% a month, 12 months. At the start: 1,28,093.28. At the end: 1,26,825.03.
    assert round(returns.sip_value(10000, 0.12, 12, effective=False).value, 2) == 128093.28
    ended = returns.sip_value(10000, 0.12, 12, effective=False, at_start=False)
    assert round(ended.value, 2) == 126825.03
    # Effective: a rupee put in now is worth 1.12 after a year.
    assert round((1 + returns.monthly_rate(0.12)) ** 12, 10) == 1.12


def test_a_run_saves_the_result_with_its_source(db, founder) -> None:
    run = run_capability(db, founder, "sums.loan", all_capabilities()["sums.loan"].example)

    assert run["status"] == "done" and run["kind"] == "service"
    assert run["result"]["status"] == "ok"
    assert run["result"]["payload"]["facts"][0]["value"] == 43391.16
    assert run["result"]["sources"][0]["provider"] == "you"


def test_an_explanation_may_only_use_the_numbers_of_the_result(db, founder) -> None:
    groq = Fake("You pay ₹43,391.16 a month, about ₹77,777 in fees.", "You pay ₹43,391.16 a month.")

    run = run_capability(
        db, founder, "sums.loan", all_capabilities()["sums.loan"].example, groq=groq, explain=True
    )

    assert run["result"]["payload"]["text"] == "You pay ₹43,391.16 a month."
    assert "no proof" in groq.seen[1][1].messages[-1]["content"]


def test_data_that_may_not_go_out_is_filled_in_after_the_model(db, founder, priced) -> None:
    groq = Fake("The last price is {{0}}. It was near 5555.")

    run = run_capability(
        db, founder, "test.price", {"symbol": "INFY"}, groq=groq, explain=True,
        data=OneBar(Rights(store=True, display_owner=True)),
    )  # fmt: skip

    assert "98765" not in str(groq.seen[0][1].messages)
    text = run["result"]["payload"]["text"]
    assert "₹98,765.40" in text and "5555" not in text
    assert run["result"]["sources"][0]["provider"] == "yahoo"


def test_a_tester_does_not_see_data_only_its_owner_may_see(
    db, founder, priced, settings: Settings, owner: psycopg.Connection
) -> None:
    ravi = member(settings, owner, "ravi@example.com")

    run = run_capability(
        db, ravi, "test.price", {"symbol": "INFY"},
        data=OneBar(Rights(store=True, display_owner=True)),
    )  # fmt: skip

    assert run["result"]["status"] == "not_entitled" and run["result"]["payload"] is None
    assert "98765" not in str(run)


def test_missing_data_is_said_and_never_guessed(db, founder, priced) -> None:
    from finbuzz.data.engine import NoData

    run = run_capability(db, founder, "test.price", {"symbol": "INFY"}, data=NoData())

    assert run["status"] == "done"
    assert run["result"]["status"] == "missing" and run["result"]["payload"] is None
    assert run["reason"] == "no data source is set up yet"


def test_the_form_starts_a_run_and_names_what_is_wrong(asha) -> None:
    assert "Loan payment" in asha.get("/services").text
    assert 'name="yearly_rate"' in asha.get("/capabilities/sums.loan").text

    good = {"amount": "100000", "yearly_rate": "10", "months": "12"}
    made = asha.post("/capabilities/sums.loan", data=good, headers=ORIGIN)
    assert made.status_code == 303 and asha.get(made.headers["location"]).status_code == 200

    wrong = asha.post("/capabilities/sums.loan", data={**good, "months": "0"}, headers=ORIGIN)
    assert wrong.status_code == 422 and "months" in wrong.text and 'value="100000"' in wrong.text


def test_the_api_offers_the_same(asha) -> None:
    held = asha.get("/api/capabilities/sums.sip").json()
    assert [f["name"] for f in held["fields"]][:2] == ["monthly", "yearly_return"]

    made = asha.post(
        "/api/capabilities/sums.sip/runs", json={"given": held["example"]}, headers=ORIGIN
    )
    assert made.status_code == 201
    bad = asha.post("/api/capabilities/sums.sip/runs", json={"given": {}}, headers=ORIGIN)
    assert bad.status_code == 422 and bad.json()["detail"][0]["field"] == "monthly"
    assert asha.post("/api/capabilities/no/runs", json={}, headers=ORIGIN).status_code == 404


def test_every_capability_is_described_and_its_example_fits() -> None:
    from finbuzz.capabilities import catalogue

    services = {i.service for i in catalogue.items().values()}
    for held in all_capabilities().values():
        assert held.service in services, held.id
        assert not set(held.items) - catalogue.items().keys(), held.id
        assert not held.does.endswith("."), held.id
        held.takes.model_validate(held.example)
        for name, field in held.takes.model_fields.items():
            assert field.description or name in ("symbol", "symbols"), f"{held.id}.{name}"


def test_only_a_person_can_approve_and_only_once(settings, owner, founder, db) -> None:
    with psycopg.connect(settings.app_url) as app, psycopg.connect(settings.worker_url) as worker:
        for conn in (app, worker):
            conn.execute("SELECT set_config('app.tenant_id', %s, false)", (str(founder.tenant_id),))
            conn.commit()
        made = app.execute(
            "INSERT INTO approvals (tenant_id, action, says, given, given_hash, expires_at) "
            "VALUES (%s, 'x', 'x', '{}', 'h', now() + interval '1 hour') RETURNING id",
            (founder.tenant_id,),
        ).fetchone()[0]
        app.commit()

        def move(conn, to: str) -> None:
            conn.execute("UPDATE approvals SET status = %s WHERE id = %s", (to, made))
            conn.commit()

        worker.execute("SET ROLE finbuzz_app")
        with pytest.raises(psycopg.errors.RaiseException, match="only a person"):
            move(worker, "approved")
        worker.rollback()
        move(app, "approved")
        move(worker, "used")
        with pytest.raises(psycopg.errors.RaiseException):
            move(worker, "used")
        worker.rollback()
        worker.execute("SET ROLE finbuzz_app")
        with pytest.raises(psycopg.errors.RaiseException, match="only a person"):
            worker.execute(
                "INSERT INTO settings (tenant_id, name, value) VALUES (%s, 'a', '1')",
                (founder.tenant_id,),
            )


@pytest.mark.parametrize(
    ("value", "unit", "text"),
    [(1234567.891, "INR", "₹12,34,567.89"), (-1500, "INR", "-₹1,500"), (999, "", "999"),
     (100000, "shares", "1,00,000 shares"), (12.5, "%", "12.50%"), (None, "", "not known"),
     (-0.001, "", "0.00"), (1234567, "USD", "$1,234,567.00"), ("abc", "", "abc"),
     ("no limit", "INR", "no limit"), ("3 to 5", "days", "3 to 5 days")],
)  # fmt: skip
def test_figures_are_written_the_indian_way(value, unit: str, text: str) -> None:
    assert show(value, unit) == text
