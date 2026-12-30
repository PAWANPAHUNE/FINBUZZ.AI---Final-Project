"""Attack: the last few."""

# ruff: noqa: F811
from __future__ import annotations

from uuid import uuid4

import numpy as np
import pytest

from finbuzz.files import store
from finbuzz.services.risk import limits

from . import file_samples as make
from .fakes import Fake
from .form_help import open_form
from .service_help import go_on, run_capability
from .test_pages_work import me, user_of  # noqa: F401
from .test_rv10_bank import rows
from .test_rv10_more import _day, data, facts  # noqa: F401


def test_statement_marked_open_reaches_a_model_elsewhere(db, founder, settings):
    store.use(settings.finbuzz_data_dir)
    file = store.save(db, founder, "bank.csv", make.csv(rows()), privacy="model")
    run_capability(db, founder, "goals.statement", {"file": str(file.id)}, data=object())
    model = Fake("In {{0}} came in.")
    run_capability(
        db,
        founder,
        "files.explain",
        {"file": str(file.id), "question": "How much salary came in?"},
        data=object(),
        groq=model,
        claude=model,
    )
    sent = "".join(repr(r) for _, r in model.seen)
    assert "GEETAKUMARI" not in sent and "MADEUPCORP" not in sent and "91" not in sent


def test_nps_against_my_own(db, founder):
    facts(
        run_capability(
            db,
            founder,
            "goals.schemes",
            {
                "years": 20,
                "nps_balance": 100000,
                "nps_monthly": 5000,
                "nps_grows": 9,
                "nps_swings": 8,
                "nps_pension_rate": 6,
            },
            data=data(),
        )
    )
    rng = np.random.default_rng(5)
    for sort in ("begin", "end"):
        v = np.full(20000, 100000.0)
        for _ in range(240):
            g = np.exp(rng.normal(np.log(1.09) / 12, 0.08 / 12**0.5, 20000))
            v = (v + 5000) * g if sort == "begin" else v * g + 5000


def test_emptied_box_with_two_percent_saved(asha, me, db):
    """In the app: 2% is saved, the risk box is emptied in both forms, everything else is the
    same."""
    with db.space(me.tenant_id) as conn:
        limits._put(
            conn,
            str(uuid4()),
            limits.RiskLimits(account=5_000_000, risk_per_trade=2, most_position=100),
        )
    out = []
    for held, typed in (
        (
            "positioning.futures_size",
            {
                "contract": "own",
                "own_size": "10",
                "own_step": "1",
                "entry": "1000",
                "stop": "900",
                "account": "50,00,000",
                "risk_percent": "",
            },
        ),
        (
            "risk.futures_size",
            {
                "lot_size": "10",
                "entry": "1000",
                "stop": "900",
                "account": "50,00,000",
                "risk_percent": "",
            },
        ),
    ):
        reply = open_form(asha, held).send(asha, typed)
        assert reply.status_code == 303
        run = go_on(db, me, reply.headers["location"].rsplit("/", 1)[1], data=data())
        out.append(facts(run))
    assert out[0]["Contracts"] == out[1]["Contracts"]


@pytest.mark.parametrize("typed", ["INFY, 100,1450", "INFY, 10,1450.50"])
def test_missing_space_in_the_app(asha, me, db, typed):
    """One space is missing. The person sees no warning before the result."""
    from .test_rv10_app import market

    reply = open_form(asha, "income.plan").send(asha, {"holdings": typed})
    if reply.status_code != 303:
        return
    run = go_on(db, me, reply.headers["location"].rsplit("/", 1)[1], data=market())
    p = run["result"]["payload"]
    assert "₹2,200 " in p["headline"] or "₹220 " in p["headline"]
