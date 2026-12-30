"""Small things of the use check of 25 December 2026: units, names and places in plain words."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from finbuzz import sandbox
from finbuzz.data.dates import SAVE_IT
from finbuzz.data.order import NOW
from finbuzz.files import store as files
from finbuzz.services import saving
from finbuzz.services.registry import all_capabilities

from . import file_samples as make
from .fake_data import FakeData
from .service_help import run_capability
from .test_pages_work import me  # noqa: F401


def payload(run: dict) -> dict:
    assert run["status"] == "done" and run["result"]["payload"], run["reason"] or run["result"]
    return run["result"]["payload"]


@pytest.mark.parametrize(
    ("capital", "says"),
    [(200_000, "Not even one contract fits."), (1_000_000, "1 contract fits."),
     (5_000_000, "5 contracts fit.")],
)  # fmt: skip
def test_the_number_of_contracts_is_a_sentence(db, founder, capital, says) -> None:
    """Six lose ₹45,000 at the stop, and with their charges more than the ₹50,000 allowed."""
    given = {"account": capital, "entry": 24000, "stop": 23900, "lot_size": 75, "margin": 250_000,
             "risk_percent": 1}  # fmt: skip
    run = run_capability(db, founder, "risk.futures_size", given)
    assert payload(run)["headline"] == says


def test_charges_that_nobody_checked_have_their_plain_names(db, founder) -> None:
    data = FakeData()
    given = {"price": 100, "quantity": 10, "day": "2025-06-02"}
    run = run_capability(db, founder, "risk.true_cost", given, data=data)
    [note] = [n for n in payload(run)["notes"] if n.startswith("Not yet checked")]
    assert "Exchange charge" in note and "exchange_charge" not in note


def test_what_is_missing_is_read_in_by_a_service_that_there_is() -> None:
    titles = [c.title for c in all_capabilities().values()]
    assert NOW.split('"')[1] in titles and "Data page" not in SAVE_IT + NOW


def test_broken_limits_have_their_unit(db, founder, monkeypatch) -> None:
    evening = datetime(2026, 1, 16, 20, tzinfo=saving.ZONES["IN"])
    monkeypatch.setattr(saving, "now", lambda market: evening)
    data = FakeData(today=evening.date())
    data.share("INFY", start=date(2026, 1, 1), days=12, price=100)
    held = {"symbol": "INFY", "statement": "Base", "planned_entry": 100, "stop": 90}
    idea = payload(run_capability(db, founder, "journal.new_idea", held, data=data))["data"]["id"]
    deal = {"quantity": 50, "price": 100, "day": "2026-01-05"}
    run_capability(db, founder, "journal.entry", {"idea": idea, "deal": deal}, data=data)
    seen = payload(run_capability(db, founder, "risk.center", {"cash": 1000}, data=data))
    broken = next(t for t in seen["tables"] if t["title"].startswith("Limits broken"))
    assert broken["units"] == ["", "", "%", "%", "", ""]


@pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
def test_a_word_that_stops_a_figure_is_named(db, founder, settings) -> None:
    files.use(settings.finbuzz_data_dir)
    page = [
        [("head", "Alpha Motors Limited Annual Report 2024-25"), "Cars."],
        [("head", "Consolidated results (zebra)"), "(Rs in crore)",
         [["Particulars", "FY2025", "FY2024"],
          ["Revenue from operations", "5,234.60", "4,812.30"]]],
    ]  # fmt: skip
    file = str(files.save(db, founder, "made-up.pdf", make.pdf(page)).id)
    given = {"file": file, "metric": "revenue", "period": "FY2025"}
    run = run_capability(db, founder, "files.figure", given)
    assert "zebra" in str(run["result"]), run["result"]


def test_the_yes_to_orders_shows_no_inner_number(asha, me, db) -> None:  # noqa: F811
    run_capability(db, me, "risk.stop_orders", {"reason": "A test"})
    run = run_capability(db, me, "risk.allow_orders", {"reason": "Checked, all is well"})
    assert run["status"] == "paused"
    page = asha.get("/approvals").text
    assert "Checked, all is well" in page and "version" not in page.split("<main>")[1]
