# ruff: noqa: F811
"""Two versions of a report: what code finds, with both pages."""

from __future__ import annotations

import pytest

from finbuzz import sandbox
from finbuzz.services.research import sentences

from .memory_help import home  # noqa: F401
from .research_help import FILL, do, put, rows, saved, world  # noqa: F401


def _piece(text: str, page: int = 1, section: str = "Risk factors") -> dict:
    return {"text": text, "page": page, "section": section}


OLD = [
    _piece("Demand stayed steady in the home market. Our largest customer brings 31% of sales. "
           "A fire at one plant is a risk to our sales."),
    _piece("Particulars | FY2024 | FY2023\nTotal debt for the group | 1,410.0 | 1,300.0", 5),
]  # fmt: skip
NEW = [
    _piece("Our largest customer brings 38% of sales. "
           "The auditor drew attention to a tax claim.", 3),
    _piece("Demand stayed steady in the home market.", 9, "Outlook"),
    _piece("Particulars | FY2024 | FY2023\nTotal debt for the group | 1,410.0 | 1,300.0", 6),
]  # fmt: skip


def test_changed_new_and_gone_sentences_with_their_pages():
    found = sentences.compare(sentences.lines(OLD), sentences.lines(NEW))
    by_kind = {d.kind: d for d in found}
    assert len(found) == 3
    assert by_kind["changed"].figures and by_kind["changed"].watched
    assert (by_kind["changed"].old.page, by_kind["changed"].new.page) == (1, 3)
    assert "auditor drew attention" in by_kind["new"].new.text
    assert "fire at one plant" in by_kind["gone"].old.text
    assert not found[-1].watched  # What deserves a look stands first.


def test_the_same_document_has_no_differences():
    assert sentences.compare(sentences.lines(OLD), sentences.lines(OLD)) == []


def test_a_sentence_that_is_there_twice_and_then_once_is_seen():
    twice = [_piece("The company paid a penalty to the regulator.")] * 2
    [found] = sentences.compare(sentences.lines(twice), sentences.lines(twice[:1]))
    assert found.kind == "gone"


def _report(year: str, debt: list, risk: str) -> list:
    return [
        [("head", f"Alpha Motors Limited Annual Report {year}"), FILL],
        [("head", "Risk factors"), risk],
        [("head", "Consolidated balance sheet"), "(Rs in crore)", debt],
    ]  # fmt: skip


@pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
class TestSaved:
    LAST = _report("2023-24", [
        ["Particulars", "31 March 2024", "31 March 2023"], ["Total debt", "1,410.0", "1,300.0"],
        ["Total assets", "9,000.0", "8,500.0"],
    ], "Our largest customer brings 31% of sales in the home market.")  # fmt: skip
    THIS = _report("2024-25", [
        ["Particulars", "31 March 2025", "31 March 2024"], ["Total debt", "1,250.0", "1,610.0"],
        ["Total assets", "9,400.0", "9,000.0"],
    ], "Our largest customer brings 38% of sales in the home market.")  # fmt: skip

    def test_an_earlier_figure_that_was_changed_afterwards_is_found(self, do, put):
        a = saved(do, put(self.LAST), published_on="2024-06-10")["payload"]["data"]["document"]
        b = saved(do, put(self.THIS))["payload"]["data"]["document"]
        run = do("research.compare_filings", {"old": a[:8], "new": b[:8]})
        [row] = rows(run, "Earlier figures that were changed afterwards")
        assert row[0] == "Total debt" and (row[3], row[4]) == ("1410.0", "1610.0")
        assert run["result"]["status"] == "ok"
        texts = [r[2] + r[4] for r in rows(run, "Differences, those that deserve a look first")]
        assert any("31%" in t and "38%" in t for t in texts)

    def test_without_tables_nothing_is_said_to_be_unchanged(self, do, put):
        a = saved(do, put(self.LAST[:2]), published_on="2024-06-10")["payload"]["data"]["document"]
        b = saved(do, put(self.THIS))["payload"]["data"]["document"]
        result = do("research.compare_filings", {"old": a, "new": b})["result"]
        assert (result["status"], result["reason_code"]) == ("partial", "figures_not_read")
        fact = next(f for f in result["payload"]["facts"] if f["label"].startswith("Earlier"))
        assert fact["value"] is None

    def test_two_companies_are_not_compared(self, do, put):
        a = saved(do, put(self.LAST), published_on="2024-06-10")["payload"]["data"]["document"]
        other = [[("head", "Beta Foods Limited Annual Report 2024-25"), FILL]]
        b = saved(do, put(other), symbol="BETA")["payload"]["data"]["document"]
        run = do("research.compare_filings", {"old": a, "new": b})
        assert "different companies" in run["reason"]

    def test_the_timeline_puts_filings_and_ideas_in_order(self, do, put, founder):
        saved(do, put(self.THIS), published_on=None)
        idea = {"symbol": "ALPHA", "statement": "Debt falls each year", "planned_entry": 100}
        assert do("journal.new_idea", idea)["result"]["payload"]
        run = do("research.timeline", {"symbol": "ALPHA"})
        kinds = [r[1] for r in rows(run, "Oldest first")]
        assert "filing" in kinds and "idea made" in kinds
        assert run["result"]["reason_code"] == "day_not_known"
        assert do("research.timeline", {"symbol": "BETA"})["result"]["payload"] is None
