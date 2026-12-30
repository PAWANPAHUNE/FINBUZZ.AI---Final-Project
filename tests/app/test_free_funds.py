"""Fund values from mfapi.in, checked with AMFI, where they come from."""

# ruff: noqa: F811
from __future__ import annotations

import time
from datetime import date, timedelta

import pytest

from finbuzz.data.contracts import DataGap
from finbuzz.data.engine import Engine
from finbuzz.data.found import Problem

from .data_help import Web, fetching, market, web  # noqa: F401
from .fake_data import FakeData, weekdays
from .market_data import START, index_prices, run_on_last_day
from .test_data_adapters import ask
from .test_free_files import sample
from .test_news import answer

COPY, ORIGIN = "api.mfapi.in/mf/", "www.amfiindia.com/api/nav-history"
FUND = "122639"
NAME = "Parag Parikh Flexi Cap Fund - Direct Plan - Growth"
DAYS = [d for d in weekdays(date.today() - timedelta(40), 40) if d < date.today()][-20:]


def copy(values: dict[date, float]) -> dict:
    return {"meta": {"scheme_code": int(FUND), "scheme_name": NAME, "isin_growth": "INF879O01027"},
            "data": [{"date": f"{d:%d-%m-%Y}", "nav": f"{v:.5f}"}
                     for d, v in sorted(values.items(), reverse=True)]}  # fmt: skip


def origin(values: dict[date, float]):
    def said(request):
        first, last = (request.url.params[n] for n in ("from_date", "to_date"))
        held = [{"date": str(d), "nav": str(v)} for d, v in values.items()
                if first <= str(d) <= last]  # fmt: skip
        return {"data": {"nav_groups": [{"nav_name": NAME, "historical_records": held}]}}

    return said


def values(**changed: float) -> dict[date, float]:
    made = {d: 90 + n / 10 for n, d in enumerate(DAYS)}
    return made | {DAYS[int(at[1:]) - 20]: v for at, v in changed.items()}


def nav(db, wait: float = 10):
    return Engine(db, wait=wait).nav(FUND, DAYS[0])


def test_all_values_of_a_scheme_come_in_one_reply(web, tmp_path) -> None:
    web.on(f"{COPY}{FUND}", sample("mfapi.json"))
    found = ask(web, tmp_path, "mfapi", "values", FUND, start=date(2026, 12, 18))
    held = {p.bar.day: p.bar.close for p in found.prices}
    assert held[date(2026, 12, 24)] == 95.6431 and min(held) == date(2026, 12, 18)
    assert (found.instruments[0].name, found.instruments[0].isin) == (NAME, "INF879O01027")


def test_an_unknown_number_and_another_fund_are_no_answer(web, tmp_path) -> None:
    web.on(COPY, {"meta": {"scheme_code": 0, "scheme_name": ""}, "data": [], "status": "SUCCESS"})
    with pytest.raises(Problem):
        ask(web, tmp_path, "mfapi", "values", "999999")
    assert not ask(web, tmp_path, "mfapi", "search", "999999").instruments
    web.on(COPY, sample("mfapi.json"))
    with pytest.raises(Problem, match="another fund"):
        ask(web, tmp_path, "mfapi", "values", "100001")


def test_equal_values_need_no_words(db, settings, market, web) -> None:
    web.on(COPY, copy(values()))
    web.on(ORIGIN, origin(values()))
    with fetching(settings, web):
        bars = nav(db)
    assert [b.close for b in bars.rows] == list(values().values())
    assert bars.source.provider == "mfapi" and not [n for n in bars.notes if "AMFI" in n]


def test_a_newest_value_that_differs_is_amfis_and_is_said(db, settings, market, web) -> None:
    web.on(COPY, copy(values(d19=77.0)))
    web.on(ORIGIN, origin(values()))
    with fetching(settings, web):
        bars = nav(db)
    assert bars.rows[-1].close == values()[DAYS[-1]]
    assert f"mfapi.in gives 77 for {DAYS[-1]:%d %b %Y} where AMFI has 91.9" in " ".join(bars.notes)


def test_a_day_that_only_amfi_has_is_shown(db, settings, market, web) -> None:
    all_days = values()
    web.on(COPY, copy({d: v for d, v in all_days.items() if d < DAYS[-2]}))
    web.on(ORIGIN, origin(all_days))
    with fetching(settings, web):
        found = nav(db)
    assert [b.day for b in found.rows][-2:] == DAYS[-2:]
    assert found.last.close == all_days[DAYS[-1]]


def test_a_copy_that_differs_on_many_days_is_not_used(db, settings, market, web) -> None:
    web.on(COPY, copy({d: v + 5 for d, v in values().items()}))
    web.on(ORIGIN, origin(values()))
    with fetching(settings, web):
        bars = nav(db)
    assert bars.source.provider == "amfi"
    assert [b.close for b in bars.rows] == list(values().values())


def test_without_the_origin_the_copy_answers_and_says_it_was_not_compared(
    db, settings, market, web
) -> None:
    web.on(COPY, copy(values()))
    web.on(ORIGIN, 500)
    with fetching(settings, web):
        bars = nav(db)
    assert len(bars.rows) == 20
    assert "could not be compared with AMFI" in " ".join(bars.notes)


def test_a_slow_check_does_not_hold_up_the_answer(db, settings, market, web) -> None:
    def slow(request):
        time.sleep(3)
        return origin(values())(request)

    web.on(COPY, copy(values()))
    web.on(ORIGIN, slow)
    with fetching(settings, web):
        began = time.monotonic()
        nav(db, wait=0.5)
        assert time.monotonic() - began < 2.8


def test_without_the_copy_amfi_answers_and_without_both_there_is_a_gap(
    db, settings, market, web
) -> None:
    web.on(COPY, 500)
    web.on(ORIGIN, origin(values()))
    with fetching(settings, web):
        assert nav(db).source.provider == "amfi"
    market.execute("TRUNCATE market.prices, market.requests, market.coverage, market.source_state")
    web.on(ORIGIN, 500)
    with fetching(settings, web), pytest.raises(DataGap) as gap:
        nav(db)
    assert "mfapi.in" in gap.value.reason and "AMFI" in gap.value.reason


def test_a_fund_is_found_by_name_and_by_number_without_amfi(db, settings, market, web) -> None:
    web.on(f"{COPY}search", [{"schemeCode": 122639, "schemeName": NAME},
                             {"schemeCode": 1, "schemeName": "Something else"}])  # fmt: skip
    web.on(f"{COPY}{FUND}/latest", sample("mfapi.json"))
    with fetching(settings, web):
        engine = Engine(db, wait=10)
        [found] = engine.find("parag flexi cap fund", "IN")
        market.execute("TRUNCATE market.instruments")
        assert found.symbol == FUND and engine.instrument(FUND).name == NAME
    assert not any("amfi" in a for a in web.asked)


# Another index stands for one that no free source has for a year


def test_a_near_index_stands_for_that_of_middle_sized_companies(db, founder) -> None:
    fake = FakeData(today=weekdays(START, 700)[-1])
    for n, name in enumerate(("NIFTY50", "NIFTYNEXT50", "LTGILTBEES", "NIFTYAUTO", "NIFTYFMCG",
                              "NIFTYMIDCAP150")):  # fmt: skip
        index_prices(fake, name, 700, n)
    found = answer(run_on_last_day(db, founder, "macro.regime", {}, data=fake))
    assert found["data"]["missing"] == ["curve", "credit"]
    assert "NIFTYMIDCAP150 stands for it" in " ".join(found["notes"])
