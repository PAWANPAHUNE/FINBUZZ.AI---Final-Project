"""The cases of the independent review of the portfolio maths. Each one failed before its fix."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from finbuzz.core.db import Database

from .fake_data import FakeData, weekdays
from .portfolio_help import TYPED, answer, facts, market, payload, saved, table, versions
from .service_help import run_capability

D = Decimal


def _count(back):
    return len([d for d in weekdays(date.today() - timedelta(back), back) if d <= date.today()])


def _run(db, user, cid, given, data):
    run = run_capability(db, user, cid, given, data=data)
    assert run["result"] and run["result"]["payload"], (run["status"], run["reason"])
    return run


def _limit_rows(run, title="Your limits"):
    return table(run, title)


def test_symbol_limit_with_a_fund_of_unknown_contents(db, founder, web):
    data = market()
    held = [{"symbol": "INFY", "quantity": "1"}, {"symbol": "MIXETF", "quantity": "1000"}]
    saved(db, web, founder, data=data, holdings=held)
    lim = [{"what": "symbol", "name": "INFY", "most": 10}]
    run = _run(db, founder, "portfolio.health", {"limits": lim}, data)
    row = _limit_rows(run)[0]
    assert row[1] == "not verified", row


def test_fmcg_and_private_banks_count_nothing(db, founder, web):
    data = market()
    data.share(
        "HINDUNILVR",
        start=date.today() - timedelta(420),
        days=_count(420),
        price=2400,
        sector="Fast Moving Consumer Goods",
        industry="Personal Care",
    )
    held = [{"symbol": "HINDUNILVR", "quantity": "10"}, {"symbol": "HDFCBANK", "quantity": "10"}]
    saved(db, web, founder, data=data, holdings=held)
    lim = [
        {"what": "group", "name": "FMCG", "most": 10},
        {"what": "group", "name": "private banks", "most": 10},
        {"what": "group", "name": "PSU", "most": 10},
    ]
    run = _run(db, founder, "portfolio.health", {"limits": lim}, data)
    rows = _limit_rows(run)
    assert [r[1] for r in rows[:2]] == ["broken", "broken"], rows


def test_preview_says_yes_to_limits_that_are_not_verified(db, founder, web):
    data = market()
    held = [{"symbol": "INFY", "quantity": "10"}, {"symbol": "MIXETF", "quantity": "1000"}]
    saved(db, web, founder, data=data, holdings=held)
    saved(
        db,
        web,
        founder,
        "Plan",
        data=data,
        holdings=held,
        limits=[{"what": "group", "name": "banks", "most": 20}],
    )
    run = _run(db, founder, "portfolio.preview", {}, data)
    fine = {r[0]: r[1] for r in table(run, "Before you order")}
    assert fine["Limits after it"] != "yes", fine


def test_all_together_drops_saved_limits_and_says_this_portfolio(db, founder, web):
    data = market()
    lim = [{"what": "one_holding", "most": 5}]
    saved(db, web, founder, "Main", data=data, holdings=[TYPED[0]], limits=lim)
    saved(db, web, founder, "Mother", data=data, holdings=[TYPED[1]], limits=lim)
    run = _run(db, founder, "portfolio.health", {"portfolio": ""}, data)
    notes = payload(run)["notes"]
    assert not any("You have set no limits" in n for n in notes), notes


def test_all_together_words(db, founder, web):
    data = market()
    saved(db, web, founder, "Main", data=data, holdings=[TYPED[0]])
    saved(db, web, founder, "Mother", data=data, holdings=[TYPED[1]])
    run = _run(db, founder, "portfolio.health", {"portfolio": ""}, data)
    words = table(run, "In words")
    assert not words[0][0].startswith("This portfolio"), words[0]


def test_build_cannot_reach_a_saved_cash_target(db, founder, web):
    data = market()
    saved(
        db,
        web,
        founder,
        data=data,
        holdings=TYPED,
        targets=[
            {"what": "cash", "percent": 30},
            {"what": "symbol", "name": "INFY", "percent": 35},
            {"what": "symbol", "name": "HDFCBANK", "percent": 35},
        ],
    )
    run = _run(db, founder, "portfolio.build", {}, data)
    p = payload(run)["data"]["plans"][0]
    assert D(p["shares"]["cash"]) > 20, p["shares"]


def test_hidden_states_zero_when_it_could_not_measure(db, founder, web):
    data = market(days=30)
    saved(db, web, founder, data=data, holdings=TYPED)
    run = _run(db, founder, "portfolio.hidden", {}, data)
    r = run["result"]
    assert r["status"] == "partial"


def test_hidden_tata_after_demerger(db, founder, web):
    data = market()
    for s in ("TCS", "TMPV"):
        data.share(
            s,
            start=date.today() - timedelta(420),
            days=_count(420),
            price=500,
            wiggle=1,
            seed=len(s) + ord(s[1]),
            sector="x",
            industry="y",
        )
    saved(
        db,
        web,
        founder,
        data=data,
        holdings=[{"symbol": s, "quantity": "10"} for s in ("TCS", "TMPV")],
    )
    run = _run(db, founder, "portfolio.hidden", {}, data)
    assert payload(run)["data"]["groups"], payload(run)["headline"]


def _ups():
    start = date.today() - timedelta(400)
    days = [d for d in weekdays(start, 280) if d <= date.today()]
    data = FakeData()
    data.share("UPCO", start=days[0], closes=[100.0] * len(days))
    return data, days


def _buy(day, q=10, price=100):
    return {
        "day": str(day),
        "side": "buy",
        "symbol": "UPCO",
        "quantity": q,
        "price": price,
        "charges": 0,
    }


def test_one_entered_dividend_hides_a_second_one(db, founder, web):
    data, days = _ups()
    data.dividend("UPCO", days[50], 3)
    data.dividend("UPCO", days[80], 5)
    saved(
        db,
        web,
        founder,
        data=data,
        trades=[_buy(days[5])],
        holdings=[{"symbol": "UPCO", "quantity": 10}],
        income=[{"day": str(days[90]), "symbol": "UPCO", "amount": 50}],
    )
    run = _run(db, founder, "portfolio.returns", {}, data)
    assert D(facts(run)["Dividends"]) == 80


def test_split_bonus_partial_sell_dividend_by_hand(db, founder, web):
    data, days = _ups()
    data.split("UPCO", days[60], 5)  # 100 -> 20
    data.bonus("UPCO", days[120], 2)  # 20 -> 10
    data.dividend("UPCO", days[150], 1)
    trades = [
        _buy(days[5]),
        _buy(days[90], 30, 20),
        {
            "day": str(days[130]),
            "side": "sell",
            "symbol": "UPCO",
            "quantity": 60,
            "price": 10,
            "charges": 0,
        },
    ]
    saved(
        db, web, founder, data=data, trades=trades, holdings=[{"symbol": "UPCO", "quantity": 100}]
    )
    run = _run(db, founder, "portfolio.returns", {}, data)
    f = facts(run)
    assert D(f["Money put in"]) == 1600 and D(f["Value now"]) == 1000 and D(f["Dividends"]) == 100
    assert D(f["Gain"]) == 100
    flows = [
        (days[5], -1000),
        (days[90], -600),
        (days[130], 600),
        (days[150], 100),
        (days[-1], 1000),
    ]
    lo, hi = -0.99, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2
        v = sum(a / (1 + mid) ** ((d - days[5]).days / 365) for d, a in flows)
        lo, hi = (mid, hi) if v > 0 else (lo, mid)
    assert abs(payload(run)["data"]["xirr"] - lo) < 1e-5
    # price flat, so only the dividend of 100 on 1000 held: twr = 10%
    assert abs(payload(run)["data"]["twr"] - 0.10) < 1e-9
    assert float(f["Worst fall from a high"]) == 0


def test_save_plan_over_main_does_not_say_it_is_a_plan(db, founder, web):
    data = market()
    saved(
        db,
        web,
        founder,
        data=data,
        holdings=TYPED,
        trades=[
            {
                "day": str(date.today() - timedelta(100)),
                "side": "buy",
                "symbol": "INFY",
                "quantity": 10,
                "price": 1400,
            }
        ],
    )
    built = _run(
        db, founder, "portfolio.build", {"limits": [{"what": "one_holding", "most": 60}]}, data
    )
    run = run_capability(
        db, founder, "portfolio.save_plan", {"run": str(built["id"]), "name": "Main"}, data=data
    )
    from .portfolio_help import waiting

    (asked,) = [w for w in waiting(db, founder) if w["run_id"] == run["id"]]
    says = str(asked.get("says") or asked)
    assert "plan" in says.split("with")[0].lower() or "own" in says.lower(), asked.get("says")


def test_what_if_on_a_holding_without_price(db, founder, web):
    data = market()
    data.share("NOPX", start=date.today() - timedelta(900), days=100, price=10)
    saved(db, web, founder, data=data, holdings=[TYPED[0], {"symbol": "NOPX", "quantity": "5"}])
    run = run_capability(
        db,
        founder,
        "portfolio.what_if",
        {"changes": [{"symbol": "NOPX", "quantity": -1}]},
        data=data,
    )
    assert "Error" not in str(run["reason"]) and run["status"] == "done"


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def test_what_if_on_typed_row_without_price(db, founder, web):
    data = market()
    held = [TYPED[0], {"name": "Unlisted thing", "quantity": "5"}]
    saved(db, web, founder, data=data, holdings=held)
    run = run_capability(
        db, founder, "portfolio.what_if", {"falls": [{"what": "all", "percent": 50}]}, data=data
    )
    assert "Unlisted" in str(payload(run)["tables"])


def test_fall_of_a_recent_split_without_action_coverage_note(db, founder, web):
    data, days = _ups()
    real = data.actions

    def actions(symbol, **more):
        found = real(symbol, **more)
        return type(found)(
            found,
            notes=("Only the files you saved name splits of UPCO, so some may be missing.",),
        )

    data.actions = actions
    saved(
        db,
        web,
        founder,
        data=data,
        trades=[_buy(days[5])],
        holdings=[{"symbol": "UPCO", "quantity": 10}],
    )
    run = _run(db, founder, "portfolio.returns", {}, data)
    assert any("may be missing" in n for n in payload(run)["notes"])


def test_another_user_sees_nothing(db, founder, web, settings, owner):
    from .conftest import member

    data = market()
    saved(db, web, founder, data=data, holdings=TYPED)
    built = _run(
        db, founder, "portfolio.build", {"limits": [{"what": "one_holding", "most": 60}]}, data
    )
    other = member(settings, owner, "other@example.com")
    for cid, given in (
        ("portfolio.show", {}),
        ("portfolio.health", {"portfolio": ""}),
        ("portfolio.save_plan", {"run": str(built["id"])}),
    ):
        run = run_capability(db, other, cid, given, data=data)
        assert run["status"] != "paused" and not (run["result"] or {}).get("payload"), (
            cid,
            run["status"],
        )


def test_hidden_when_no_holding_has_a_market_price(db, founder, web):
    data = market()
    data.share("OLDCO", start=date.today() - timedelta(900), days=100, price=10)
    saved(
        db, web, founder, data=data, holdings=[{"symbol": "OLDCO", "quantity": "5", "price": "12"}]
    )
    run = run_capability(db, founder, "portfolio.hidden", {}, data=data)
    assert run["status"] == "done"


def test_count_unknown_with_no_known_sector(db, founder, web):
    data = market()
    held = [{"symbol": "MIXETF", "quantity": "1000"}]
    saved(db, web, founder, data=data, holdings=held, cash="100000")
    run = _run(
        db,
        founder,
        "portfolio.build",
        {
            "limits": [{"what": "one_sector", "most": 20}],
            "count_unknown": True,
            "goal": "least_change",
        },
        data,
    )
    p = payload(run)["data"]["plans"][0]
    assert D(p["shares"]["MIXETF"]) <= 20


def test_shift_drops_the_saved_maximum(db, founder, web):
    data = market()
    saved(
        db,
        web,
        founder,
        data=data,
        holdings=[{"symbol": "INFY", "quantity": "10"}],
        cash="100000",
        limits=[{"what": "all_holdings", "most": 50}],
    )
    run = _run(db, founder, "portfolio.shift", {"calm": 95, "careful": 95}, data)
    d = payload(run)["data"]
    assert D(d["plans"][0]["shares"]["cash"]) >= 50


def test_brute_force_small_cases():
    import itertools
    import random
    from decimal import ROUND_HALF_UP

    from finbuzz.finance import allocate as al

    def charge(side, price, n):
        v = price * n
        brokerage = min(D(20), (v * D("0.025")).quantize(D("0.01")))
        stt = (v * D("0.001")).quantize(D(1), ROUND_HALF_UP)
        flat = D("18.5") if side == "sell" else (v * D("0.00015")).quantize(D(1), ROUND_HALF_UP)
        gst = (brokerage * D("0.18")).quantize(D("0.01"))
        return brokerage + stt + flat + gst

    rng, bad = random.Random(5), []
    for number in range(160):
        n = rng.choice((2, 3))
        assets = tuple(al.Asset(k, D(rng.randint(200, 3000)), rng.randint(0, 8)) for k in "ABC"[:n])
        cash = D(rng.randint(0, 15000))
        rules = [
            al.Rule(f"one{a.key}", frozenset({a.key}), D(rng.choice((30, 40, 50, 60))))
            for a in assets
        ]
        rules.append(al.Rule("cash", frozenset({al.CASH}), D(rng.choice((2, 5, 10, 25)))))
        case = al.Case(assets, {}, cash, tuple(rules), charge)
        if case.total <= 0:
            continue
        ranges = [range(int(case.total / a.price) + 1) for a in assets]
        if len(list(itertools.product(*ranges))) > 60000:
            continue
        best = None
        for q in itertools.product(*ranges):
            held = al.settle(case, dict(zip("ABC", q, strict=False)))
            if not al.broken(case, held) and (best is None or held.turnover < best):
                best = held.turnover
        try:
            got = al.solve(case, "least_change", seconds=3)
        except al.Clash:
            if best is not None:
                bad.append(
                    (
                        number,
                        "clash but plan exists",
                        best,
                        case.assets,
                        cash,
                        [str(r.most) for r in rules],
                    )
                )
            continue
        except al.NoTime:
            continue
        turn = al.settle(case, got.quantities).turnover
        assert not al.broken(case, al.settle(case, got.quantities))
        if best is None:
            bad.append((number, "plan though none", got.quantities))
        elif got.proven and turn > best:
            bad.append((number, "proven but not best", float(turn), float(best)))
        elif float(turn - best) > got.gap + 0.01:
            bad.append((number, "gap too small", float(turn), float(best), got.gap))
    assert not bad


def test_shift_finds_no_plan_when_the_limit_is_already_kept(db, founder, web):
    data = market()
    saved(
        db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": "10"}], cash="100000"
    )
    run = _run(db, founder, "portfolio.shift", {"calm": 60, "careful": 60}, data)
    assert not payload(run)["data"].get("clash"), payload(run)["headline"]


def test_x_two_savings_at_once(db, founder, web, owner):
    from .portfolio_help import waiting
    from .service_help import go_on

    data = market()
    runs_ = [
        run_capability(db, founder, "portfolio.save", {"name": "Main", "holdings": [h]}, data=data)
        for h in TYPED
    ]
    for w in waiting(db, founder):
        from finbuzz.harness import approvals

        approvals.decide(web, founder, w["id"], True)
    done = [go_on(db, founder, r["id"], data=data) for r in runs_]
    # The second one is told that the portfolio changed, and saves nothing.
    assert [bool(d["result"]["payload"]) for d in done] == [True, False]
    assert "changed after you were asked" in done[1]["reason"]
    assert [v["version"] for v in versions(owner)] == [1]


def test_x_stale_plan_saved_after_holdings_changed(db, founder, web):
    data = market()
    saved(db, web, founder, data=data, holdings=TYPED)
    built = _run(
        db, founder, "portfolio.build", {"limits": [{"what": "one_holding", "most": 60}]}, data
    )
    saved(db, web, founder, data=data, holdings=[{"symbol": "ITC", "quantity": "1"}])
    done = answer(
        db,
        web,
        founder,
        run_capability(db, founder, "portfolio.save_plan", {"run": str(built["id"])}, data=data),
        data=data,
    )
    assert "changed after this plan was built" in " ".join(payload(done)["notes"])
    assert done["result"]["status"] == "partial"


def test_x_one_for_three_bonus(db, founder, web):
    data, days = _ups()
    data.bonus("UPCO", days[60], 4 / 3)
    saved(
        db,
        web,
        founder,
        data=data,
        trades=[_buy(days[5], 30)],
        holdings=[{"symbol": "UPCO", "quantity": 40}],
    )
    run = run_capability(db, founder, "portfolio.returns", {}, data=data)
    assert D(facts(run)["Value now"]) == 4000 * D("0.75"), run["reason"]


def test_x_dividend_of_a_mistyped_symbol(db, founder, web):
    data, days = _ups()
    saved(
        db,
        web,
        founder,
        data=data,
        trades=[_buy(days[5])],
        holdings=[{"symbol": "UPCO", "quantity": 10}],
        income=[{"day": str(days[50]), "symbol": "UPC0", "amount": 500}],
    )
    run = _run(db, founder, "portfolio.returns", {}, data)
    r = payload(run)
    assert "UPC0" in str(r)


def test_x_brute_targets_and_group(db):
    import itertools
    import random

    from finbuzz.finance import allocate as al

    def charge(side, price, n):
        return (
            min(D(20), price * n * D("0.025"))
            + (price * n * D("0.001")).quantize(D(1))
            + (D("18.5") if side == "sell" else D(0))
        ).quantize(D("0.01"))

    rng, bad, ran = random.Random(11), [], 0
    for number in range(60):
        assets = tuple(al.Asset(k, D(rng.randint(300, 3000)), rng.randint(0, 7)) for k in "ABC")
        case = al.Case(
            assets,
            {},
            D(rng.randint(0, 9000)),
            (
                al.Rule("g", frozenset("AB"), D(rng.choice((30, 50, 70)))),
                al.Rule("cash", frozenset({al.CASH}), D(rng.choice((5, 10, 25)))),
            ),
            charge,
        )
        if not case.total:
            continue
        ranges = [range(int(case.total / a.price) + 1) for a in assets]
        if len(list(itertools.product(*ranges))) > 20000:
            continue
        ran += 1
        aims = [al.Aim(frozenset("A"), D(30)), al.Aim(frozenset("C"), D(50))]

        def value(q, case=case, aims=aims):
            return al.measure(case, al.settle(case, q), q, "targets", aims)

        ok = [
            value(q)
            for t in itertools.product(*ranges)
            if not al.broken(case, al.settle(case, q := dict(zip("ABC", t, strict=False))))
        ]
        best = min(ok, default=None)
        try:
            got = al.solve(case, "targets", aims=aims, seconds=2)
        except al.Clash:
            if best is not None:
                bad.append((number, "false clash", best))
            continue
        except al.NoTime:
            continue
        v = value(got.quantities)
        if best is None or (got.proven and v > best + 0.05) or v - best > got.gap + 0.05:
            bad.append((number, v, best, got.proven, got.gap))
    assert not bad
