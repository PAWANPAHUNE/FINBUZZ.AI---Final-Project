"""The Sources page: what it says, and who may turn a switch."""

# ruff: noqa: F811
from __future__ import annotations

import pytest

from finbuzz.data.engine import open_data
from finbuzz.data.registry import sources

from .conftest import HOME
from .data_help import market  # noqa: F401
from .test_pages_work import user_of

ORIGIN = {"Origin": HOME}


def _turn(browser, source: str, switch: str, on: str):
    return browser.post(f"/sources/{source}/{switch}", data={"on": on}, headers=ORIGIN)


def test_every_source_is_listed_with_its_terms(market, asha) -> None:
    text = asha.get("/sources").text
    for source in sources().values():
        assert source.terms.replace("&", "&amp;") in text and f'id="{source.name}"' in text
    assert "not running" in text
    assert "What a provider learns" in text and "the share, fund or coin you asked about" in text


def test_a_switch_counts_from_then_on_and_can_be_taken_back(market, owner, asha, db) -> None:
    me = user_of(owner, "asha@example.com")

    def allowed() -> bool:
        return open_data(db, me.tenant_id)._ref("yahoo", "x", me_at).rights.ai_process

    from datetime import UTC, datetime

    me_at = datetime.now(UTC)
    assert not allowed()
    assert _turn(asha, "yahoo", "ai_process", "true").status_code == 303
    assert allowed() and "allowed by you" in asha.get("/sources").text
    _turn(asha, "yahoo", "ai_process", "false")
    assert not allowed()
    done = [r[0] for r in owner.execute("SELECT action FROM audit_log ORDER BY id").fetchall()]
    assert done[-2:] == ["source.ai_process.on", "source.ai_process.off"]


@pytest.mark.parametrize(
    ("source", "switch", "code"),
    [("treasury", "ai_process", 404), ("yahoo", "use", 404), ("fred", "ai_process", 404),
     ("nosuch", "use", 404), ("yahoo", "store", 422), ("nse_feed", "use", 404),
     ("nse_feed", "ai_process", 303)],
)  # fmt: skip
def test_only_switches_that_exist(market, asha, source, switch, code) -> None:
    assert _turn(asha, source, switch, "true").status_code == code


def test_a_tester_cannot_take_on_the_founders_risk(market, owner, asha) -> None:
    owner.execute("UPDATE auth.users SET user_class = 'tester'")
    assert _turn(asha, "yahoo", "ai_process", "true").status_code == 403
    assert "<button" not in asha.get("/sources").text.split("<main>")[1]


def test_a_switch_from_another_page_is_refused(market, asha) -> None:
    sent = asha.post("/sources/yahoo/ai_process", data={"on": "true"},
                     headers={"Origin": "https://elsewhere.example"})  # fmt: skip
    assert sent.status_code == 403
