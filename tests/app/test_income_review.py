"""Review of held dividend shares and the five steps, on figures worked out by hand."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import UTC, datetime
from datetime import date as D

import pytest
from pydantic import TypeAdapter, ValidationError

from finbuzz.services.income import review, sop
from finbuzz.services.income.paper import SPECIALS
from finbuzz.services.registry import all_capabilities

from .fake_data import FakeData
from .service_help import run_capability

TODAY = D(2026, 12, 24)


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    for module in (review, sop):
        monkeypatch.setattr(module, "local_day", lambda market: TODAY)


def company(
    fake, name, *, price=100, dividends=(2, 2.2, 2.4, 2.6, 2.8, 3.0, 3.2), sector="Tech",
    free=(400, 420, 440, 460), debt=(300, 290, 280, 270), paid=(200, 210, 220, 230),
):  # fmt: skip
    """One dividend each July from 2020; reports of March 2023 to 2026."""
    fake.share(name, start=D(2019, 1, 1), days=2090, price=price, sector=sector)
    for year, amount in zip(range(2020, 2027), dividends, strict=True):
        fake.dividend(name, D(year, 7, 10), amount)
    for n, year in enumerate(range(2023, 2027)):
        row = {"revenue": 5000 + 200 * n, "net_profit": 400 + 20 * n, "ebit": 600 + 30 * n,
               "interest_expense": 60, "total_debt": debt[n], "cash": 50, "equity": 2000,
               "operating_cash_flow": free[n] + 100, "capex": -100, "dividends_paid": -paid[n],
               "shares": 100}  # fmt: skip
        for figure, value in row.items():
            fake.figure(name, figure, D(year, 3, 31), value, known_on=D(year, 5, 20))


@pytest.fixture
def fake() -> FakeData:
    made = FakeData(today=TODAY)
    company(made, "GOOD")
    company(made, "WEAK", dividends=(4, 4, 4, 4, 4, 3, 3), free=(400, 300, 150, 100),
            debt=(100, 200, 300, 400))  # fmt: skip
    company(made, "BANK", sector="Financial Services")
    made.headline("GOOD opens a plant", datetime(2026, 12, 1, tzinfo=UTC), "GOOD")
    made.headline("SEBI order against WEAK", datetime(2026, 12, 2, tzinfo=UTC), "WEAK")
    return made


def ask(db, founder, name, data, **given):
    run = run_capability(db, founder, f"income.{name}", given, data=data)
    assert run["result"]["payload"], run["reason"]
    return run["result"]


def table(result, title):
    return next(t["rows"] for t in result["payload"]["tables"] if t["title"] == title)


def test_the_review_names_each_warning_and_what_was_not_checked(db, founder, fake):
    result = ask(db, founder, "review", fake, holdings="GOOD, 10\nWEAK, 5\nBANK, 1\nLOST, 3")
    data = result["payload"]["data"]
    assert data["states"] == {"WEAK": "look closer", "BANK": "not checked", "GOOD": "fine"}
    weak = {f["rule"]: f["state"] for f in data["found"]["WEAK"]}
    # July 2024 paid 4 and July 2025 only 3, and these are the last two whole years.
    assert weak == {"cut": "look closer", "cover": "look closer", "debt": "look closer",
                    "news": "look closer", "business": "fine", "policy": "look closer"}  # fmt: skip
    assert "LOST" in data["missing"] and result["status"] == "partial"
    assert [r[0] for r in table(result, "Your dividend shares")] == ["WEAK", "BANK", "GOOD"]
    open_ = [r[:2] for r in table(result, "What was not checked")]
    assert ["BANK", "Debt and interest"] in open_


def test_a_dividend_that_did_not_come_is_not_called_a_cut(db, founder):
    fake = FakeData(today=TODAY)
    fake.share("LATE", start=D(2019, 1, 1), days=2090, sector="Tech")
    for year in (2020, 2021, 2022, 2023, 2024):
        fake.dividend("LATE", D(year, 7, 10), 5)
    found = ask(db, founder, "review", fake, holdings="LATE, 1")["payload"]["data"]["found"]
    assert found["LATE"][0]["state"] == "look closer"
    assert "Look it up before you call it a cut" in found["LATE"][0]["why"]


def test_without_news_the_news_check_is_open(db, founder):
    fake = FakeData(today=TODAY)
    company(fake, "GOOD")
    result = ask(db, founder, "review", fake, holdings="GOOD, 1")
    assert result["payload"]["data"]["states"] == {"GOOD": "not checked"}
    assert result["reason_code"] == "not_all_checked"


# The five steps


def test_no_share_passes_before_a_person_has_read_the_report(db, founder, fake):
    result = ask(db, founder, "five_steps", fake, symbols=["GOOD"], aim="growth first")
    (one,) = result["payload"]["data"]["results"]
    assert one["verdict"] == "look closer" and len(one["open"]) == 2
    assert result["reason_code"] == "must_be_looked_up"


def test_the_five_steps_and_the_price_by_hand(db, founder, fake):
    result = ask(db, founder, "five_steps", fake, symbols=["GOOD", "WEAK", "BANK"],
                 looked_up="GOOD, none, none\nWEAK, none, none\nBANK, none, none")  # fmt: skip
    one = {r["symbol"]: r for r in result["payload"]["data"]["results"]}
    # Yield now 3.2 / 100. Month-ends December 2021 to November 2026 at a price of 100: 7 months
    # of 2.2, then 12 each of 2.4, 2.6, 2.8 and 3.0, and 5 of 3.2.
    usual = (7 * 2.2 + 12 * (2.4 + 2.6 + 2.8 + 3.0) + 5 * 3.2) / 60
    assert one["GOOD"]["current"] == pytest.approx(3.2, abs=1e-6)
    assert one["GOOD"]["usual"] == pytest.approx(usual) and one["GOOD"]["months"] == 60
    assert one["GOOD"]["target"] == pytest.approx(3.2 / (usual + 0.5) * 100)
    # Paid 230 of a profit of 460 and of free cash of 460.
    assert (one["GOOD"]["of_profit"], one["GOOD"]["of_cash"]) == (50, 50)
    # The yield of 3.2 is within 0.2 of the 3% floor.
    assert one["GOOD"]["verdict"] == "check the dividend first"
    assert one["WEAK"]["verdict"] == "fails" and one["BANK"]["verdict"] != "passes"
    growth = ask(db, founder, "five_steps", fake, symbols=["GOOD"], aim="growth first",
                 looked_up="GOOD, none, none")  # fmt: skip
    assert growth["payload"]["data"]["results"][0]["verdict"] == "passes"
    assert growth["status"] == "ok"


def test_a_large_event_stops_a_good_share(db, founder, fake):
    result = ask(db, founder, "five_steps", fake, symbols=["GOOD"], aim="growth first",
                 looked_up="GOOD, none, large")  # fmt: skip
    assert result["payload"]["data"]["results"][0]["verdict"] == "look closer"


def test_nothing_a_person_must_say_is_filled_in_by_the_example():
    held = all_capabilities()["income.five_steps"]
    assert "looked_up" not in held.example


def test_upstream_defect_ud_08_the_word_false_means_no(db, founder, fake):
    """The original reads flags with bool(), for which every text is true, "false" too."""
    assert bool("false") is True
    read = TypeAdapter(SPECIALS).validate_python
    for word, means in (("false", False), ("no", False), ("true", True), ("yes", True)):
        assert read(f"GOOD, 2026-07-10, ordinary: {word}")[0].ordinary is means
        assert (
            read([{"symbol": "GOOD", "day": "2026-07-10", "ordinary": word}])[0].ordinary is means
        )
    with pytest.raises(ValidationError):
        read("GOOD, 2026-07-10, ordinary: maybe")
    # A special dividend inside the last year makes the yield look higher; an ordinary one does not.
    # Only 0.1 of the 3.2 is special: were it all, the ordinary one of this year would be missing.
    for word, warned in (("no", True), ("false", True), ("yes", False)):
        found = ask(db, founder, "review", fake, holdings="GOOD, 10",
                    specials=f"GOOD, 2026-07-10, 0.1, ordinary: {word}")  # fmt: skip
        row = found["payload"]["tables"][0]["rows"][0]
        assert ("special dividend" in row[3]) is warned, row
