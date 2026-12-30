"""Filings as evidence: pieces, pages, dates and who may read them. Made-up reports only."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date, timedelta
from uuid import UUID

import pytest

from finbuzz import sandbox
from finbuzz.core.db import Database
from finbuzz.files import store
from finbuzz.harness import approvals
from finbuzz.memory import Space, evidence
from finbuzz.memory import store as memory
from finbuzz.memory.search import recall

from .fake_data import LOCAL_ONLY, FakeData
from .memory_help import home  # noqa: F401
from .research_help import FILL, REPORT, do, put, rows, saved, world  # noqa: F401

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")


def test_each_piece_keeps_company_period_section_and_page(do, put, db, founder):
    result = saved(do, put(REPORT))
    data = result["payload"]["data"]
    assert (data["company"], data["symbol"], data["period"]) == (
        "Alpha Motors Limited", "ALPHA", "FY2025")  # fmt: skip
    assert result["status"] == "ok"
    with db.space(founder.tenant_id) as conn:
        held = conn.execute("SELECT section, page, heading, text FROM chunks ORDER BY number")
        found = {r["section"]: r for r in held.fetchall()}
    assert found["Risk factors"]["page"] == 2
    table = found["Balance sheet · 2025-03-31, 2024-03-31"]
    assert table["page"] == 3
    assert "Total debt | 1,250.0" in table["text"]
    assert all(r["heading"].startswith("ALPHA · Alpha Motors Limited annual report FY2025")
               for r in found.values())  # fmt: skip


def test_a_question_finds_the_passage_with_its_page(do, put):
    saved(do, put(REPORT))
    run = do("research.find_in_filings", {"question": "largest customer", "symbols": ["ALPHA"]})
    text, title, section, page, known, _, printed, also = rows(run, "Best first")[0]
    assert text == "Our largest customer accounted for 38% of revenue in FY2025."
    assert (section, page, printed, also) == ("Risk factors", "2", "the same", "")
    assert (title, known) == ("Alpha Motors Limited annual report FY2025", "2025-06-10")
    assert run["result"]["payload"]["headline"].startswith(text[:-1])


def test_a_row_of_a_table_comes_with_its_unit_and_its_periods(do, put):
    """The figure and not half a page: what was asked for, in which unit, for which day."""
    saved(do, put(REPORT))
    run = do("research.find_in_filings", {"question": "What is the total debt?"})
    text = rows(run, "Best first")[0][0]
    assert text == "Total debt (Rs in crore) — 31 March 2025: 1,250.0; 31 March 2024: 1,410.0"


def test_a_filing_says_itself_what_it_is(do, put):
    """Without a symbol, a kind or a period: all three stand on the first page."""
    run = do("research.save_filing", {"file": put(REPORT)})
    data = run["result"]["payload"]["data"]
    assert (data["kind"], data["period"], data["symbol"]) == ("annual report", "FY2025", "ALPHA")


NEW_ISSUE = [
    [("head", "Gamma Threads Limited"), "Red Herring Prospectus dated February 11, 2026. " + FILL,
     "The equity shares are proposed to be listed on BSE Limited and National Stock Exchange of "
     "India Limited."],
    [("head", "Our Promoters"), "Our Promoters are Anil Shah and Bina Shah. " + FILL],
]  # fmt: skip


def test_a_company_that_is_not_listed_yet_is_saved_by_its_name(do, put):
    run = do("research.save_filing", {"file": put(NEW_ISSUE)})
    data = run["result"]["payload"]["data"]
    assert (data["company"], data["symbol"]) == ("Gamma Threads Limited", "")
    assert data["kind"] == "offer document"
    assert [p["name"] for p in data["promoters"]] == ["Anil Shah", "Bina Shah"]
    listed = rows(do("research.filings", {}), "Newest first")
    assert listed[0][:3] == ["Gamma Threads Limited offer document 2026-02-11", "not listed",
                             "offer document"]  # fmt: skip


def test_only_some_pages_of_a_long_file(do, put):
    said = saved(do, put(REPORT), pages="2-3", kind="annual report", period="FY2025")["payload"]
    assert "pages 2-3" in said["headline"]
    assert {f["label"]: f["value"] for f in said["facts"]}["Pages with text"] == 2


def test_a_kind_that_the_first_pages_deny_is_said(do, put):
    result = saved(do, put(REPORT), kind="results")
    assert "read like: annual report" in " ".join(result["payload"]["notes"])


def test_the_same_filing_is_saved_once(do, put):
    file = put(REPORT)
    first, second = saved(do, file), saved(do, file)
    assert (first["payload"]["data"]["new"], second["payload"]["data"]["new"]) == (True, False)
    run = do("research.filings", {"symbols": ["ALPHA", "BETA"]})
    assert len(rows(run, "Newest first")) == 1
    assert run["result"]["status"] == "partial"
    assert "BETA" in run["result"]["payload"]["headline"]


def test_a_look_at_the_past_does_not_see_what_came_later(do, put):
    saved(do, put(REPORT))
    before = do("research.find_in_filings", {"question": "customer", "known_on": "2025-06-09"})
    assert before["result"]["payload"] is None and "on that day" in before["reason"]
    after = do("research.find_in_filings", {"question": "customer", "known_on": "2025-06-10"})
    assert after["result"]["payload"]


def test_without_a_day_it_counts_from_today_and_says_so(do, put):
    result = saved(do, put(REPORT), published_on=None)
    assert "counts as known from the day you saved it" in " ".join(result["payload"]["notes"])
    yesterday = (date.today() - timedelta(2)).isoformat()
    run = do("research.find_in_filings", {"question": "customer", "known_on": yesterday})
    assert run["result"]["payload"] is None


@pytest.mark.parametrize(
    ("more", "said"),
    [
        ({"symbol": "BETA"}, "names Alpha Motors Limited and not Beta Foods Limited"),
        ({"published_on": "2025-03-31"}, "FY2025 ends on 31 Mar 2025"),
        ({"published_on": (date.today() + timedelta(9)).isoformat()}, "in the future"),
        ({"period": "last year"}, "period is not clear"),
    ],
)
def test_a_wrong_company_or_day_is_refused(do, put, more, said):
    given = {"file": put(REPORT), "symbol": "ALPHA", **more}
    run = do("research.save_filing", given)
    assert run["result"]["payload"] is None and said in run["reason"]


def test_what_nobody_can_confirm_is_said_and_never_counts_as_fine(do, put):
    nameless = [[("head", "Annual Report 2024-25"), FILL], *REPORT[1:]]
    result = saved(do, put(nameless))
    assert (result["status"], result["reason_code"]) == ("partial", "company_not_confirmed")
    unknown = saved(do, put(REPORT), symbol="NOBODY")
    assert unknown["reason_code"] == "company_not_confirmed"


def test_a_doubtful_filing_is_saved_only_after_a_yes(do, put, db, founder):
    given = {"file": put(REPORT), "symbol": "NOBODY"}

    def pieces() -> int:
        with db.space(founder.tenant_id) as conn:
            return conn.execute("SELECT count(*) AS n FROM chunks").fetchone()["n"]

    asked = do("research.save_filing", given)
    assert asked["status"] == "paused" and pieces() == 0
    with db.space(founder.tenant_id) as conn:
        [question] = [a["says"] for a in approvals.waiting(conn) if a["run_id"] == asked["id"]]
    assert "does not know NOBODY" in question
    no = do("research.save_filing", {**given, "kind": "other"}, yes=False)
    assert "you said no" in no["reason"] and pieces() == 0
    assert do("research.save_filing", given, yes=True)["result"]["payload"] and pieces()


def test_the_terms_of_a_name_do_not_close_a_text_of_your_own(do, put, db, founder):
    """The name of the company comes from Yahoo, the text does not."""
    fake = FakeData(rights=LOCAL_ONLY)
    fake.share("ALPHA", name="Alpha Motors Limited")
    given = {"file": put(REPORT, "model"), "symbol": "ALPHA"}
    assert do("research.save_filing", given, data=fake)["result"]["payload"]
    assert evidence.search(Space(db, founder.tenant_id), "largest customer").found


def test_a_file_that_is_closed_to_models_closes_its_text_too(do, put, db, founder, settings):
    file = put(REPORT, "model")
    saved(do, file)
    where = Space(db, founder.tenant_id)
    held = evidence.search(where, "largest customer").found[0]
    note = memory.remember(
        where, "semantic", "It leans on one customer.", origin="model",
        from_documents=[held.id], source=held.source,
    )  # fmt: skip
    page = Database(settings.app_url)
    page.open()
    try:
        for privacy in ("local", "model"):  # Opening the file again does not open the text.
            assert store.set_privacy(page, founder, UUID(file), privacy)
            assert not evidence.search(where, "largest customer").found
            assert not recall(where, "leans on one customer").found
    finally:
        page.close()
    assert evidence.search(where, "largest customer", for_model=False).found
    run = do("research.find_in_filings", {"question": "largest customer"})
    assert not any(s["rights"]["ai_process"] for s in run["result"]["sources"])
    assert note.id


def test_a_filing_is_chosen_by_name(do, put):
    file = put(REPORT, "model")
    saved(do, file)
    held = do("research.find_promises", {"filing": "alpha fy2025"})
    assert "future" in held["reason"]
    wrong = do("research.find_promises", {"filing": "BETA FY2025"})
    assert "Saved are: Alpha Motors" in wrong["reason"]


def test_a_question_to_one_filing_leaves_the_others_out(do, put):
    saved(do, put(REPORT, "model"))
    question = {"question": "largest customer"}
    found = do("research.find_in_filings", question | {"filing": "alpha fy2025"})
    assert found["result"], found["reason"]
    assert "FY2025" in found["result"]["payload"]["headline"]
    wrong = do("research.find_in_filings", question | {"filing": "BETA FY2025"})
    assert "Saved are: Alpha Motors" in wrong["reason"]
