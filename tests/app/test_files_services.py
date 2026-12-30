"""The four things that can be done with a file, from upload to saved answer."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from finbuzz import sandbox
from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.data.contracts import Instrument
from finbuzz.files import store
from finbuzz.files.holdings import Holding

from . import file_samples as make
from .conftest import member
from .fakes import Fake
from .service_help import run_capability
from .statements import SAMPLES, A, B
from .statements import F as FUND

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
REPORT = [
    [("head", "Alpha Motors Limited Annual Report 2024-25"), "Cars and buses."],
    [("head", "Consolidated results"), "Demand stayed steady in the home market.\n(Rs in crore)",
     [["Particulars", "FY2025", "FY2024"], ["Revenue from operations", "5,234.60", "4,812.30"],
      ["Net profit", "412.50", "380.10"], ["EBITDA margin", "14.2%", "13.5%"],
      ["Earnings per share", "41.25", "38.01"]]],
]  # fmt: skip

ONLY = "only its figures and quotes are proven"


class Known:
    """A data engine that knows two securities."""

    def find(self, text, market=None):
        source = SourceRef(
            provider="synthetic", dataset="made up", retrieved_at=datetime(2026, 4, 1, tzinfo=UTC),
            licence_id="none", rights=Rights(store=True, display_owner=True, ai_process=True),
        )  # fmt: skip
        both = (("TESTA", "Test A Limited", A), ("TESTB", "Test B Limited", B))
        return [
            Instrument(symbol=s, market="IN", kind="share", name=n, isin=i, source=source)
            for s, n, i in both
            if text in (s, i) or text.lower().startswith(n[:6].lower())
        ]

    find_here = find


@pytest.fixture
def put(db, founder, settings):
    store.use(settings.finbuzz_data_dir)

    def save(content: bytes, **more) -> str:
        return str(store.save(db, founder, "file", content, **more).id)

    return save


def _answer(run: dict) -> dict:
    assert run["status"] == "done", run["result"]
    return run["result"]["payload"]


def _sample(name: str) -> bytes:
    return next(s.content for s in SAMPLES if s.layout == name)


def test_read_shows_cells_and_text_with_their_place(db, founder, put):
    run = run_capability(db, founder, "files.read", {"file": put(make.pdf(REPORT)), "page": 2})
    tables = _answer(run)["tables"]
    assert tables[0]["rows"][1] == [2, 2, "Revenue from operations", "5,234.60", "4,812.30"]
    assert [2, "heading", "Consolidated results"] in tables[1]["rows"]


def test_import_matches_reconciles_and_can_be_read_back(db, founder, put):
    file = put(_sample("Groww holdings"))
    run = run_capability(db, founder, "files.holdings", {"file": file}, data=Known())
    answer = _answer(run)
    assert run["result"]["status"] == "ok"
    assert [m["match"]["symbol"] for m in answer["data"]["matches"]] == ["TESTA", "TESTB"]
    held = [Holding.model_validate(h) for h in answer["data"]["holdings"]]
    assert [(h.isin, h.quantity) for h in held] == [(A, 10), (B, 3)]


def test_without_a_list_of_securities_every_row_stays_and_is_listed(db, founder, put):
    run = run_capability(db, founder, "files.holdings", {"file": put(_sample("Groww holdings"))})
    answer = _answer(run)
    assert (run["result"]["status"], run["result"]["reason_code"]) == ("partial", "not_matched")
    assert len(answer["data"]["holdings"]) == 2
    open_rows = next(t for t in answer["tables"] if t["title"] == "Securities not matched")
    assert len(open_rows["rows"]) == 2 and "could not be asked" in open_rows["rows"][0][3]


def test_a_total_that_differs_makes_the_import_partial(db, founder, put):
    content = make.csv([
        ["Stock Name", "ISIN", "Quantity", "Current Value"], ["TEST A", A, 10, 1200],
        ["Total", "", "", 9999],
    ])  # fmt: skip
    run = run_capability(db, founder, "files.holdings", {"file": put(content)}, data=Known())
    assert (run["result"]["status"], run["result"]["reason_code"]) == ("partial", "total_differs")
    assert _answer(run)["tables"][0]["title"] == "Totals that do not agree"


def test_a_wrong_number_is_blocked_and_right_ones_pass(db, founder, put):
    text = (
        "Alpha Motors had consolidated revenue of ₹5,234.6 crore in FY2025, against ₹4,812.3 crore "
        "in FY2024. Its consolidated net profit was ₹512.5 crore in FY2025. "
        'It says "Demand stayed steady in the home market" (page 2).'
    )
    given = {"file": put(make.pdf(REPORT)), "text": text}
    answer = _answer(run_capability(db, founder, "files.check_text", given))
    checked, closest, left = (t["rows"] for t in answer["tables"])
    assert [r[2] for r in checked] == [
        "differs from the file", "proven", "proven", "proven",
    ]  # fmt: skip
    assert "512.5" in checked[0][0] and "412.50" in checked[0][3]
    assert closest[0][:5] == ["₹512.5 crore", "INR 412.50 crore", "Net profit", "FY2025",
                              "consolidated"]  # fmt: skip
    assert "row 3, column 2" in closest[0][5]
    assert [r[1] for r in left] == [ONLY, "differs from the file", ONLY]
    assert "net profit was ₹512.5 crore" in left[1][0] and "412.50" in left[1][2]
    assert "1 differs from the file" in answer["headline"]


def test_a_value_that_no_accounts_have_differs(db, founder, put):
    """The use check of 25 December: 1,350 crore instead of 1,250.40 "could not be checked"."""
    text = "Alpha Motors opened three mills. Its revenue was ₹5,900 crore in FY2025."
    answer = _answer(run_capability(
        db, founder, "files.check_text", {"file": put(make.pdf(REPORT)), "text": text}
    ))  # fmt: skip
    [row] = answer["tables"][0]["rows"]
    assert row[2] == "differs from the file" and "5234.60" in row[3] and "consolidated" in row[3]
    assert "1 differs from the file" in answer["headline"]
    assert "how many plants" in str(answer["notes"])
    assert [r[1] for r in answer["tables"][-1]["rows"]] == [
        "nothing in it was checked", "differs from the file",
    ]  # fmt: skip


def test_a_text_that_names_no_company_is_read_as_about_the_chosen_file(db, founder, put):
    """Stranger, 30 December: a false figure was not called false although the file was chosen."""
    text = "Revenue was ₹5,234.6 crore in FY2025. Net profit was ₹512.5 crore in FY2025."
    given = {"file": put(make.pdf(REPORT)), "text": text}
    answer = _answer(run_capability(db, founder, "files.check_text", given))
    assert [r[2] for r in answer["tables"][0]["rows"]] == ["differs from the file", "proven"]
    assert "about Alpha Motors Limited" in str(answer["notes"])


def test_a_figure_that_no_period_of_the_file_has_differs_without_a_year(db, founder, put):
    given = {"file": put(make.pdf(REPORT)), "text": "Net profit was ₹712.3 crore."}
    [row] = _answer(run_capability(db, founder, "files.check_text", given))["tables"][0]["rows"]
    assert row[2] == "differs from the file" and "no period" in row[3]
    # A value of one of the years may be meant: that stays open.
    given["text"] = "Net profit was ₹380.1 crore."
    [row] = _answer(run_capability(db, founder, "files.check_text", given))["tables"][0]["rows"]
    assert row[2] == "could not check"


def test_another_organisation_in_the_text_is_not_read_as_the_company_of_the_file(db, founder, put):
    text = "Zenith Plastics did well. Its revenue was ₹5,234.6 crore in FY2025."
    given = {"file": put(make.pdf(REPORT)), "text": text}
    [row] = _answer(run_capability(db, founder, "files.check_text", given))["tables"][0]["rows"]
    assert row[2] == "could not check"


def test_a_right_figure_does_not_prove_the_sentence_around_it(db, founder, put):
    """Revenue rose. The figure is right and the sentence is false."""
    text = "Alpha Motors had revenue of ₹5,234.6 crore in FY2025, below the revenue of FY2024."
    given = {"file": put(make.pdf(REPORT)), "text": text}
    answer = _answer(run_capability(db, founder, "files.check_text", given))
    assert answer["tables"][-1]["rows"][0][1] == ONLY
    assert "not what the words around" in str(answer["notes"])


def test_the_typed_company_counts_and_another_name_stops_it(db, founder, put):
    right = "Revenue was ₹5,234.6 crore in FY2025."
    text = f"{right} Demand was steady. Zenith Plastics did well. Demand was steady. {right}"
    given = {"file": put(make.pdf(REPORT)), "text": text, "company": "Alpha Motors Limited"}
    rows = _answer(run_capability(db, founder, "files.check_text", given))["tables"][0]["rows"]
    assert [r[2] for r in rows] == ["could not check", "proven"]
    assert "another organisation" in rows[0][3]


def test_a_figure_comes_with_its_cell_and_an_unknown_one_says_what_is_missing(db, founder, put):
    given = {"file": put(make.pdf(REPORT)), "metric": "turnover", "period": "FY25"}
    answer = _answer(run_capability(db, founder, "files.figure", given))
    assert answer["data"]["figure"]["value"] == "5234.60"
    assert "row 2, column 2" in answer["data"]["figure"]["place"]
    run = run_capability(db, founder, "files.figure", {**given, "period": "FY2022"})
    assert run["result"]["reason_code"] == "not_known"
    assert "I do not know" in _answer(run)["headline"]
    assert "Known periods: FY2024, FY2025" in _answer(run)["headline"]


@pytest.mark.parametrize(("privacy", "told"), [("local", False), ("model", True)])
def test_a_model_sees_what_is_in_a_file_only_when_the_owner_allows_it(
    db, founder, put, privacy, told
):
    model = Fake("Here is what the file shows.")
    file = put(_sample("ICICI Direct holdings"), privacy=privacy)
    run = run_capability(
        db, founder, "files.holdings", {"file": file}, data=Known(), groq=model, claude=model,
        explain=True,
    )  # fmt: skip
    assert run["status"] == "done"
    asked = "".join(repr(request) for _, request in model.seen)
    assert (A in asked or "TEST A" in asked) == told


def test_a_file_of_somebody_else_is_not_there(db, settings, owner, put):
    other = member(settings, owner, "other@example.com")
    run = run_capability(db, other, "files.read", {"file": put(b"a,b\n1,2\n")})
    assert run["result"]["reason_code"] == "no_file"


def test_a_password_is_never_in_the_run(db, founder, put):
    content = make.pdf(REPORT, password="MADEUP1234")
    run = run_capability(db, founder, "files.read", {"file": put(content, password="MADEUP1234")})
    assert _answer(run) and "MADEUP1234" not in json.dumps(run, default=str)


DEMAT = "1200990000001234"
PRIVATE = [
    ["Holdings as on 31-03-2026"], [f"BO ID: {DEMAT}", "PAN: ABCPE1234F"],
    ["ISIN", "Security", "Current Bal", "Value", "Demat Account"],
    [A, "TEST A", 10, 1200, DEMAT], [B, "TEST B", "x", 5, DEMAT],
]  # fmt: skip


@pytest.mark.parametrize("capability", ["files.holdings", "files.read"])
def test_a_full_account_number_is_never_kept_with_a_result(db, founder, put, capability):
    run = run_capability(db, founder, capability, {"file": put(make.csv(PRIVATE))}, data=Known())
    kept = json.dumps(run, default=str)
    assert _answer(run) and DEMAT not in kept and "ABCPE1234F" not in kept
    with db.space(founder.tenant_id) as conn:
        rows = conn.execute("SELECT * FROM run_steps WHERE run_id = %s", (run["id"],)).fetchall()
    assert DEMAT not in json.dumps(rows, default=str) and "...1234" in kept


def test_the_account_of_a_fund_statement_is_masked_in_its_lines_too(db, founder, put):
    text = (
        f"CAMS statement\nFolio No: 9911223344 / 55\nX1-First Fund - Growth - ISIN: {FUND}\n"
        "Opening Unit Balance: 5.000\nClosing Unit Balance: 5.000\n"
        f"9911223344 / 55 {FUND} X1-Second Fund 50.00 0.000 31-Mar-2026 10.0 0.00 CAMS\n"
    )
    run = run_capability(db, founder, "files.holdings", {"file": put(text.encode())}, data=Known())
    assert "9911223344" not in json.dumps(run["result"], default=str)


def test_a_statement_with_too_many_rows_is_refused_at_once(db, founder, put, monkeypatch):
    monkeypatch.setattr("finbuzz.services.files.MOST_ROWS", 3)
    content = make.csv([["Stock Name", "ISIN", "Quantity"], *[["TEST A", A, 10]] * 3])
    run = run_capability(db, founder, "files.holdings", {"file": put(content)}, data=Known())
    assert run["result"]["reason_code"] == "too_long"


def test_an_import_says_that_the_day_is_not_known(db, founder, put):
    content = make.csv([["Stock Name", "ISIN", "Quantity"], ["TEST A", A, 10]])
    run = run_capability(db, founder, "files.holdings", {"file": put(content)}, data=Known())
    answer = _answer(run)
    assert (run["result"]["status"], run["result"]["reason_code"]) == ("partial", "date_unknown")
    assert {f["label"]: f["value"] for f in answer["facts"]}["Counted on"] == "not stated"


def test_dollars_are_shown_as_dollars_and_an_unread_cell_is_listed(db, founder, put):
    content = make.csv([
        ["Holdings as on 31-03-2026"], ["Name", "ISIN", "Quantity", "Avg Price ($)", "Value ($)"],
        ["TEST A", A, 10, 150, "17x0"],
    ])  # fmt: skip
    run = run_capability(db, founder, "files.holdings", {"file": put(content)}, data=Known())
    tables = {t["title"]: t for t in _answer(run)["tables"]}
    held = tables["Holdings"]
    row = dict(zip(held["columns"], held["rows"][0], strict=True))
    assert row["Currency"] == "USD" and "INR" not in held["units"]
    assert tables["Cells that could not be read"]["rows"][0][2] == "17x0"
    assert run["result"]["reason_code"] == "cells_not_read"


@pytest.mark.parametrize(("service", "more"), [
    ("files.check_text", {"text": "Consolidated revenue was ₹5,234.6 crore in FY2025."}),
    ("files.figure", {"metric": "revenue", "period": "FY2025"}),
    ("files.explain", {"question": "How did revenue change?"}),
])  # fmt: skip
def test_the_figures_of_a_file_are_never_those_of_another_company(db, founder, put, service, more):
    report = [[*REPORT[0], "Our rival Alpha Trucks is larger."], [*REPORT[1], "Zenith Plastics"]]
    given = {"file": put(make.pdf(report)), "company": "Zenith Plastics Limited", **more}
    run = run_capability(db, founder, service, given)
    assert run["result"]["reason_code"] == "another_company", run
    assert "names Alpha Motors Limited and not Zenith Plastics Limited" in run["reason"]


@pytest.mark.parametrize("typed", ["alpha motors", "Alpha  Motors Ltd"])
def test_the_name_of_the_file_may_be_typed_in_another_way(db, founder, put, typed):
    given = {"file": put(make.pdf(REPORT)), "metric": "revenue", "period": "FY2025"}
    run = run_capability(db, founder, "files.figure", {**given, "company": typed})
    assert _answer(run)["data"]["figure"]["value"] == "5234.60"


@pytest.mark.parametrize("value", ["9" * 40, "9" * 15])
def test_a_very_long_number_does_not_break_the_import(db, founder, put, value):
    content = make.csv([["Stock Name", "ISIN", "Quantity", "Price"], ["TEST A", A, value, value]])
    run = run_capability(db, founder, "files.holdings", {"file": put(content)}, data=Known())
    assert run["result"]["reason_code"] != "error", run


def test_a_small_count_is_shown_as_not_checked(db, founder, put):
    text = "Alpha Motors had revenue of ₹5,234.6 crore in FY2025. It sells cars in 6 states."
    given = {"file": put(make.pdf(REPORT)), "text": text}
    run = run_capability(db, founder, "files.check_text", given)
    answer = _answer(run)
    assert answer["headline"].startswith("1 of 1 numbers and quotes are proven")
    assert "1 more was seen but not checked" in answer["headline"]
    assert [r[2] for r in answer["tables"][0]["rows"]] == ["proven", "not checked"]
    assert answer["tables"][-1]["rows"][1][:2] == ["It sells cars in 6 states.", "not checked"]
    # Not everything was checked, so nobody may read this as "all of it is right".
    assert (run["result"]["status"], run["result"]["reason_code"]) == ("partial", "not_all_checked")


@pytest.mark.parametrize("text", ["Alpha Motors has 3 plants.", "Alpha Motors did well."])
def test_a_text_of_which_nothing_was_checked_is_not_ok(db, founder, put, text):
    run = run_capability(
        db, founder, "files.check_text", {"file": put(make.pdf(REPORT)), "text": text}
    )
    assert (run["result"]["status"], run["result"]["reason_code"]) == ("partial", "nothing_checked")


@pytest.mark.parametrize(("text", "reason"), [
    ("Alpha Motors' consolidated EPS was 9 rupees in FY2025.", "differs"),
    ("EPS was 9 rupees in FY2025.", "differs"),  # The file was chosen: it is about its company.
    ("Its plants made 9 things worth ₹44 crore.", "not_proven"),
])  # fmt: skip
def test_a_text_with_an_unproven_number_is_not_ok(db, founder, put, text, reason):
    given = {"file": put(make.pdf(REPORT)), "text": text}
    run = run_capability(db, founder, "files.check_text", given)
    assert run["result"]["reason_code"] == reason
    assert _answer(run)["headline"].startswith("0 of 1")
