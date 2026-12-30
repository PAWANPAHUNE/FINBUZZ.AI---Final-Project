"""How a company is called on a page, from what is stored here."""

from __future__ import annotations

import psycopg
import pytest

from finbuzz.data.company_names import called

from .test_pages_work import ORIGIN


@pytest.fixture
def listed(owner: psycopg.Connection) -> None:
    owner.execute("TRUNCATE market.instruments")
    for symbol, name in (
        ("INFY", "Infosys Limited"),
        ("SUNPHARMA", "Sun Pharmaceutical Industries Limited"),
        ("HDFCBANK", "HDFC Bank Limited"),
        ("HDFCLIFE", "HDFC Life Insurance Company Limited"),
    ):
        owner.execute(
            "INSERT INTO market.instruments (market, symbol, kind, name, currency, source) "
            "VALUES ('IN', %s, 'share', %s, 'INR', 'nse_files')",
            (symbol, name),
        )


def test_the_names_of_symbols_come_in_the_order_asked(asha, listed) -> None:
    said = asha.get("/api/names?symbols=SUNPHARMA,INFY,NOBODY").json()["names"]
    assert [(n["symbol"], n["name"]) for n in said] == [
        ("SUNPHARMA", "Sun Pharma"),
        ("INFY", "Infosys"),
    ]


def test_a_source_that_knows_only_the_symbol_does_not_hide_the_name(asha, listed, owner) -> None:
    for source, name in (("yahoo", "HDFCBANK"), ("index_history", "HDFC Bank Ltd.")):
        owner.execute(
            "INSERT INTO market.instruments (market, symbol, kind, name, currency, source) "
            "VALUES ('IN', 'HDFCBANK', 'share', %s, 'INR', %s)",
            (name, source),
        )
    said = asha.get("/api/names?symbols=HDFCBANK").json()["names"]
    assert [n["name"] for n in said] == ["HDFC Bank"]


def test_a_share_is_found_by_its_name_or_its_symbol(asha, listed) -> None:
    assert [n["symbol"] for n in asha.get("/api/names?find=hdfc").json()["names"]] == [
        "HDFCBANK",
        "HDFCLIFE",
    ]
    assert asha.get("/api/names?find=infosys").json()["names"][0]["symbol"] == "INFY"
    assert asha.get("/api/names?find=infy").json()["names"][0]["name"] == "Infosys"
    assert asha.get("/api/names?find=i").json()["names"] == []


def test_what_begins_like_the_typed_letters_comes_first(asha, listed, owner) -> None:
    """Six shorter symbols of the same family used to push Reliance itself out of the list."""
    for symbol, name in (
        ("RCOM", "Reliance Communications Limited"),
        ("RHFL", "Reliance Home Finance Limited"),
        ("RIIL", "Reliance Industrial Infrastructure Limited"),
        ("RNAVAL", "Reliance Naval and Engineering Limited"),
        ("RPOWER", "Reliance Power Limited"),
        ("RELCAPITAL", "Reliance Capital Limited"),
        ("RELIANCE", "Reliance Industries Limited"),
    ):
        owner.execute(
            "INSERT INTO market.instruments (market, symbol, kind, name, currency, source) "
            "VALUES ('IN', %s, 'share', %s, 'INR', 'nse_files')",
            (symbol, name),
        )
    assert asha.get("/api/names?find=relia").json()["names"][0]["symbol"] == "RELIANCE"
    assert asha.get("/api/names?find=rel%25").json()["names"][0]["symbol"] == "RELIANCE"


def test_a_company_that_is_gone_stands_last_and_none_stands_twice(asha, listed, owner) -> None:
    for symbol, name, source in (
        ("HDFC", "Housing Development Finance Corporation Ltd. (HDFC)", "index_history"),
        ("HDFCBANK.BO", "HDFC Bank Limited", "yahoo"),
    ):
        owner.execute(
            "INSERT INTO market.instruments (market, symbol, kind, name, currency, source) "
            "VALUES ('IN', %s, 'share', %s, 'INR', %s)",
            (symbol, name, source),
        )
    found = [n["symbol"] for n in asha.get("/api/names?find=hdfc").json()["names"]]
    assert found == ["HDFCBANK", "HDFCLIFE", "HDFC"]


def test_only_who_is_signed_in_may_ask(client, listed) -> None:
    client.cookies.clear()
    assert client.get("/api/names?find=infosys").status_code == 401


def test_a_long_name_gets_the_one_people_use() -> None:
    assert called("LT", "Larsen & Toubro Limited") == "Larsen & Toubro"
    assert called("NEWCO", "") == "NEWCO"


def test_the_list_of_runs_can_hold_only_some_kinds(asha) -> None:
    asha.post("/api/runs", json={"question": "What is a bond?"}, headers=ORIGIN)
    said = lambda which: [r["kind"] for r in asha.get(f"/api/runs{which}").json()["runs"]]  # noqa: E731
    assert said("?kind=gym&kind=workflow") == said("") == ["gym"]
    assert said("?kind=service") == []


def test_the_list_of_runs_can_hold_one_service_only(asha) -> None:
    """A page shows the newest answer of its service, however much was asked since."""
    sent = {"given": {"monthly": 1000, "yearly_return": 10, "months": 12}}
    asha.post("/api/capabilities/sums.sip/runs", json=sent, headers=ORIGIN)
    asha.post("/api/runs", json={"question": "What is a bond?", "plain": True}, headers=ORIGIN)
    assert [r["ref"] for r in asha.get("/api/runs?ref=sums.sip").json()["runs"]] == ["sums.sip"]
    assert asha.get("/api/runs?ref=sums.sip&kind=ask").json()["runs"] == []
    assert asha.get("/api/runs?ref=no.such").json()["runs"] == []
