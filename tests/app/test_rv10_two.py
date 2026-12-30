"""Attack: two services, one question."""

# ruff: noqa: F811
from __future__ import annotations

from uuid import uuid4

import pytest

from finbuzz.services.risk import limits

from .service_help import run_capability
from .test_rv10_more import data, facts


@pytest.fixture(autouse=True)
def _day(monkeypatch):
    pass


@pytest.mark.parametrize("percent", [2, None])
def test_three_sizes(db, founder, percent):
    """Account 50 lakh, box empty, 2% saved, no cap of position in the way (small future)."""
    if percent:
        with db.space(founder.tenant_id) as conn:
            limits._put(
                conn,
                str(uuid4()),
                limits.RiskLimits(account=5_000_000, risk_per_trade=percent, most_position=100),
            )
    a = facts(
        run_capability(
            db,
            founder,
            "positioning.futures_size",
            {
                "contract": "own",
                "own_size": 10,
                "own_step": 1,
                "entry": 1000,
                "stop": 900,
                "account": 5_000_000,
            },
            data=data(),
        )
    )
    b = facts(
        run_capability(
            db,
            founder,
            "risk.futures_size",
            {"lot_size": 10, "entry": 1000, "stop": 900, "account": 5_000_000},
            data=data(),
        )
    )
    facts(
        run_capability(
            db,
            founder,
            "risk.position_size",
            {"entry": 1000, "stop": 900, "account": 5_000_000},
            data=data(),
        )
    )
    assert a["Contracts"] == b["Contracts"]
