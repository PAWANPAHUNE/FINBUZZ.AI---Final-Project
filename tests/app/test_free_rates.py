"""RBI's rates and NSDL's report of foreign investors, read from cut-outs of the real pages."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.data.adapters.flows import SERIES, read_flows
from finbuzz.data.adapters.rbi import read_rates
from finbuzz.data.adapters.tables import read_tables
from finbuzz.data.engine import Engine
from finbuzz.data.found import Problem
from finbuzz.data.order import months, series

from .data_help import Web, fetching, market, web  # noqa: F401
from .fake_data import FakeData, weekdays
from .market_data import START, index_prices, run_on_last_day
from .test_data_adapters import ask
from .test_free_files import sample
from .test_news import answer

READ = date(2026, 12, 26)
REPORTS = "www.fpi.nsdl.co.in/web/Reports/"


def test_every_rate_is_found_by_its_name_and_keeps_its_own_day() -> None:
    held = {f.name: f for f in read_rates(sample("rbi.html"), READ)}
    values = {n: f.value for n, f in held.items()}
    assert (values["in.rbi_repo"], values["in.crr"], values["in.slr"]) == (6.0, 3.0, 18.0)
    assert (values["in.10y"], values["in.10y_coupon"], values["in.10y_year"]) == (
        7.2472,
        6.94,
        2036,
    )
    assert (values["in.bill_91d"], values["in.call_low"], values["in.call_high"]) == (
        6.1077,
        4.8,
        6.3,
    )
    assert held["in.10y"].period_end == date(2026, 12, 23)
    assert held["in.10y"].known_on == date(2026, 12, 24)
    assert held["in.rbi_repo"].known_on == READ, "the page gives no day for it"
    assert held["in.bill_91d"].period_end == READ, "the page says only: at the last auction"
    assert values["in.reference_usd"] == 92.8311
    # No auction of these bills that week: a gap, and never a zero.
    assert not {"in.bill_182d", "in.bill_364d"} & set(held)
    assert not any("2y" in n for n in held)


def test_a_bond_far_from_ten_years_is_not_called_the_ten_year_bond() -> None:
    page = sample("rbi.html")
    for year in ("2034", "2035", "2036", "2037", "2038"):
        page = page.replace(f"GS {year}", "GS 2041")
    assert "in.10y" not in {f.name for f in read_rates(page, READ)}


@pytest.mark.parametrize("page", ["<html></html>", "<table><tr><th>Bank Rate</th></tr></table>"])
def test_another_page_is_an_error_and_not_an_empty_answer(page: str) -> None:
    with pytest.raises(Problem):
        read_rates(page, READ)
    with pytest.raises(Problem):
        read_flows(page)


def test_a_rate_dated_in_the_future_is_refused() -> None:
    with pytest.raises(Problem, match="future"):
        read_rates(sample("rbi.html"), date(2026, 12, 20))


def test_flows_are_found_by_the_title_of_the_row() -> None:
    [(day, parts)] = read_flows(sample("fpi.html")).items()
    assert day == date(2026, 12, 24)
    assert parts["equity", "stock exchange"] == (10783.78, 10355.33, 428.45)
    assert parts["equity", "primary market & others"][2] == 751.77
    assert parts["total", "sub-total"][2] == 6013.51


def test_the_archive_gives_each_day_once_without_sums_of_the_month() -> None:
    held = read_flows(sample("fpi_archive.html"))
    assert sorted(held) == [date(2026, 12, 17), date(2026, 12, 18)]
    assert held[date(2026, 12, 18)]["equity", "stock exchange"][2] == 1812.46
    assert held[date(2026, 12, 18)]["hybrid", "sub-total"][2] == -22.28, "(22.28) is minus"
    assert held[date(2026, 12, 17)]["debt-general limit", "sub-total"][2] < 0


def test_a_sum_that_does_not_add_up_is_refused() -> None:
    with pytest.raises(Problem, match="difference"):
        read_flows(sample("fpi.html").replace("10355.33", "10455.33"))


def of_month(request) -> str:
    """The archive as it answers: the days of the month that was asked for, here December."""
    if request.method == "GET" or "-Dec-2026" in request.content.decode():
        return sample("fpi_archive.html")
    return "<html><table></table></html>"


def test_the_form_of_the_archive_is_sent_with_the_last_day_of_the_month(web, tmp_path) -> None:
    web.on(f"{REPORTS}Archive.aspx", sample("fpi_archive.html"))
    found = ask(web, tmp_path, "nsdl", "flows", "2026-12")
    assert {f.name for f in found.figures} == set(SERIES)
    assert {f.unit for f in found.figures} == {"INR crore"}
    [_, post] = web.requests
    last = min(date(2026, 12, 31), date.today())
    assert f"txtDate={last:%d-%b-%Y}" in post.content.decode()
    assert "__VIEWSTATE=abc" in post.content.decode()
    with pytest.raises(Problem, match="another month"):
        ask(web, tmp_path, "nsdl", "flows", "2026-11")


def test_a_month_that_is_over_is_asked_for_once() -> None:
    held = months(date(2027, 1, 3))
    assert held == {"2027-01": None, "2026-12": date(2027, 1, 9), "2026-11": date(2026, 12, 9)}


def reports(web: Web) -> None:
    web.on(f"{REPORTS}Latest.aspx", sample("fpi.html"))
    web.on(f"{REPORTS}Archive.aspx", of_month)
    web.on("www.rbi.org.in/", sample("rbi.html"))


def test_both_can_be_asked_for_as_series_and_are_kept(
    db, settings, market, web, monkeypatch
) -> None:
    monkeypatch.setattr("finbuzz.data.engine.months", lambda _: {"2026-12": None})
    reports(web)
    with fetching(settings, web):
        engine = Engine(db, wait=10)
        found = engine.series("in.fpi_equity_net")
        [ten] = engine.series("in.10y")
        first = len(web.requests)
        engine.series("in.fpi_debt_net")
        engine.series("in.bill_91d")
    net = {f.period_end: f.value for f in found}
    assert net[date(2026, 12, 24)] == 428.45 and len(net) == 3 and not found.notes
    assert ten.value == 7.2472 and ten.unit == "%"
    assert len(web.requests) == first, "one page answers all of its series"


def test_a_month_that_did_not_come_is_said(db, settings, market, web, monkeypatch) -> None:
    monkeypatch.setattr("finbuzz.data.engine.months", lambda _: {"2026-12": None})
    reports(web)
    web.on(f"{REPORTS}Archive.aspx", 500)
    with fetching(settings, web):
        found = Engine(db, wait=10).series("in.fpi_equity_net")
    assert [f.value for f in found] == [428.45]
    assert "did not answer for 2026-12" in found.notes[0]


def test_no_series_is_called_two_years_of_india() -> None:
    assert "in.2y" not in series() and "in.10y" in series()


def test_tables_keep_the_words_of_each_cell() -> None:
    rows, text = read_tables("<table><tr><th>A<br>b</th><td> 1 </td></tr></table><p># as on</p>")
    assert rows == [["A b", "1"]] and "# as on" in text


# What the services make of them


def foreign(days: int = 40) -> FakeData:
    fake = FakeData(today=weekdays(START, 100)[-1])
    index_prices(fake, "NIFTY50", 100, 1)
    for n, on in enumerate(weekdays(START, 100)[-days:]):
        net = -100.0 if n % 4 else 20.0
        fake.point("in.fpi_equity_net", on, net, period="day", unit="INR crore")
        fake.point("in.fpi_debt_net", on, 7.0, period="day", unit="INR crore")
    return fake


def test_foreign_flows_answer_alone_and_name_the_depository(db, founder) -> None:
    run = run_on_last_day(db, founder, "sectors.flows", {}, data=foreign())
    found = answer(run)
    assert run["result"]["status"] == "ok" and found["data"]["final"]
    assert found["data"]["score"] == 20 and set(found["data"]["flows"]) == {"fii"}
    said = " ".join(found["notes"])
    assert "NSDL" in said and "Indian institutions are left out" in said
    assert "reports at first" not in said
    [elsewhere] = [t for t in found["tables"] if t["title"] == "Foreign investors elsewhere"]
    assert [r[0] for r in elsewhere["rows"]] == ["Debt"], "a missing row is a gap, not a zero"


def test_no_sum_goes_over_days_that_did_not_come(db, founder) -> None:
    fake = foreign()
    held = fake._points["in.fpi_equity_net"]
    fake._points["in.fpi_equity_net"] = held[:20] + held[-10:]
    run = run_on_last_day(db, founder, "sectors.flows", {}, data=fake)
    flow = answer(run)["data"]["flows"]["fii"]
    assert flow["month"] is None and flow["week"] is not None
    assert run["result"]["status"] == "partial"


def test_a_saved_file_of_both_groups_still_gives_the_score_of_both(db, founder) -> None:
    fake = foreign()
    for on in weekdays(START, 100)[-40:]:
        fake.point("in.fii_cash_net", on, 50.0, period="day", unit="INR crore")
        fake.point("in.dii_cash_net", on, 150.0, period="day", unit="INR crore")
    found = answer(run_on_last_day(db, founder, "sectors.flows", {}, data=fake))
    assert not found["data"]["final"] and found["data"]["score"] == 90
    assert "Buying by both, 0 to 100" in {f["label"] for f in found["facts"]}


def test_the_depository_and_a_saved_file_are_never_added_up(db, founder) -> None:
    """They count different days."""
    fake = foreign()
    for on in weekdays(START, 100)[-40:]:
        fake.point("in.dii_cash_net", on, 150.0, period="day", unit="INR crore")
    found = answer(run_on_last_day(db, founder, "sectors.flows", {}, data=fake))
    assert found["data"]["score"] == 20
    assert "Buying by foreign funds, 0 to 100" in {f["label"] for f in found["facts"]}


def test_the_board_names_the_bond_and_doubts_its_own_repo_rate(db, founder) -> None:
    fake = foreign()
    on = fake.today - timedelta(1)
    fake.set_rule("in.repo_rate", 5.25)
    for name, value in {
        "in.10y": 7.25,
        "in.10y_coupon": 6.94,
        "in.10y_year": 2036,
        "in.bill_91d": 6.1,
        "in.rbi_repo": 6.0,
        "in.repo_rate": 5.25,
    }.items():
        fake.point(name, on, value, unit="%")  # fmt: skip
    found = answer(run_on_last_day(db, founder, "macro.board", {}, data=fake))
    said = " ".join(found["notes"])
    assert "6.94% government bond of 2036" in said
    assert "repo rate of 6%, the rule book of Finbuzz 5.25%" in said
    assert "no free source" not in said
    assert found["data"]["figures"]["in.10y"]["value"] == 7.25
