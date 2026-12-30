# ruff: noqa: F811
"""Which companies share a promoter, on the labelled set, against the normal search."""

from __future__ import annotations

from datetime import date

import pytest

from finbuzz import sandbox
from finbuzz.memory import Space, evidence, search

from .conftest import member
from .memory_help import home  # noqa: F401
from .promoter_cases import FILINGS, NO_PROMOTER, NOT_READ, PERHAPS, SHARED
from .research_help import do, put, rows, world  # noqa: F401
from .service_help import run_capability

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
NAME = "research.same_promoter"


@pytest.fixture
def filed(do, put, world):
    """All filings of the set, saved like a person saves them."""

    def save(*symbols: str) -> None:
        for f in FILINGS:
            if symbols and f["symbol"] not in symbols:
                continue
            world.share(f["symbol"], name=f["name"])
            given = {"file": put(f["pages"]), "symbol": f["symbol"], "kind": f["kind"],
                     "period": f["period"], "published_on": f["published_on"]}  # fmt: skip
            run = do("research.save_filing", given, yes=True)
            assert run["result"]["payload"], (f["symbol"], run["reason"])

    return save


def _data(run: dict) -> dict:
    assert run["result"]["payload"], run["reason"]
    return run["result"]["payload"]["data"]


def test_the_labelled_set_and_the_normal_search(do, db, founder, filed, capsys):
    filed()
    found = {"service": [], "words and meaning": [], "with links": []}
    me = Space(db, founder.tenant_id)
    for question, asked, day, right in SHARED:
        run = do(NAME, {"asked": asked, **({"known_on": day} if day else {})})
        got = set(_data(run)["companies"])
        assert got == right, (question, day, got, run["result"]["payload"]["headline"])
        found["service"].append((got, right))
        own = {asked}
        for way, ways in (("words and meaning", ("words", "meaning")), ("with links", search.WAYS)):
            held = search.recall(
                me, question, date.fromisoformat(day) if day else None, budget_tokens=100_000,
                kind="evidence", for_model=False, ways=ways,
            )  # fmt: skip
            symbols = _symbols(db, founder, [str(f.id) for f in held.found[:5]])
            found[way].append((symbols - own, right))
    with capsys.disabled():
        for way, each in found.items():
            hit = sum(len(got & right) for got, right in each)
            print(f"\n{way}: {hit} of {sum(len(r) for _, r in each)} right companies, "
                  f"{sum(len(got - right) for got, right in each)} wrong ones, "
                  f"{sum(got == right for got, right in each)} of {len(each)} exact")  # fmt: skip


def _symbols(db, user, ids: list[str]) -> set[str]:
    with db.space(user.tenant_id) as conn:
        held = conn.execute("SELECT symbol FROM documents WHERE id = ANY(%s::uuid[])", (ids,))
        return {r["symbol"] for r in held.fetchall()}


def test_what_may_be_the_same_is_said_apart(do, filed):
    filed()
    for symbol, wanted in PERHAPS.items():
        run = do(NAME, {"asked": symbol})
        assert wanted <= set(_data(run)["perhaps"]), symbol
        assert "may be the same or not" in run["result"]["payload"]["headline"]
        assert not wanted - {"THETA"} & set(_data(run)["companies"])
    sold = rows(do(NAME, {"asked": "Anil Shah"}), "May be the same or not")
    assert any(r[4] == "ZETA" and "holds no shares any more" in r[5] for r in sold)


def test_a_filing_without_promoters_is_named_in_the_first_line(do, filed):
    filed("ALPHA", "BETA", "ETA", "IOTA")
    run = do(NAME, {"asked": "ALPHA"})
    payload = run["result"]["payload"]
    assert run["result"]["status"] == "partial" and set(_data(run)["not_read"]) == NOT_READ
    assert "Not compared: IOTA" in payload["headline"]
    assert set(_data(run)["none"]) == NO_PROMOTER
    none = do(NAME, {"asked": "ETA"})
    assert "says that it has no promoter: page 3" in none["result"]["payload"]["headline"]
    lost = do(NAME, {"asked": "IOTA"})
    assert lost["result"]["payload"] is None and "names its promoters" in lost["reason"]


def test_every_line_has_its_page_and_words(do, filed):
    filed("ALPHA", "BETA", "GAMMA")
    run = do(NAME, {"asked": "Alpha Motors"})
    held = {(r[0], r[2]): r for r in rows(run, "Promoters, each with its page")}
    beta, gamma = (
        held["Rajesh Kumar Mehta", "BETA"],
        held["Mehta Holdings Private Limited", "GAMMA"],
    )
    assert (beta[6], gamma[3], gamma[4], gamma[6]) == (1, "promoter group", "45.00%", 1)
    assert "MEHTA HOLDINGS PVT LTD" in gamma[7]
    alone = do(NAME, {})
    assert "2 promoters stand behind more than one of 3 companies" in (
        alone["result"]["payload"]["headline"])  # fmt: skip


def test_the_way_through_a_third_company(do, filed):
    filed("ALPHA", "BETA", "GAMMA")
    run = do(NAME, {"asked": "GAMMA"})
    assert _data(run)["further"] == ["BETA"]
    assert rows(run, "One company further")[0][2:] == ["Alpha Motors Limited", "Rajesh Kumar Mehta"]


def test_an_old_filing_is_said_first(do, filed):
    filed("ZETA")
    run = do(NAME, {"known_on": "2025-06-10"})
    assert run["result"]["status"] == "ok"
    # The world of the tests stands still, but the day asked for may be long after the filing.
    old = do(NAME, {"asked": "Gopal Iyer"})
    said = old["result"]["payload"]["headline"]
    late = (date.today() - date(2025, 6, 16)).days > 400
    assert ("Old filings" in said) == late == (old["result"]["status"] == "stale")


def test_nobody_else_sees_it(do, filed, db, settings, owner):
    filed("ALPHA")
    other = member(settings, owner, "ravi@example.com")
    run = run_capability(db, other, NAME, {"asked": "ALPHA"})
    assert run["result"]["payload"] is None and "saved" in run["reason"]


def test_the_promoter_leads_the_normal_search_to_both_filings(do, db, founder, filed):
    filed("ALPHA", "BETA")
    held = evidence.search(Space(db, founder.tenant_id), "What does Rajesh Kumar Mehta promote?",
                           for_model=False)  # fmt: skip
    assert {"ALPHA", "BETA"} <= _symbols(db, founder, [str(f.id) for f in held.found])
