"""What a person saved before, to be filled in where a form asks for it again."""

from __future__ import annotations

from uuid import UUID

from finbuzz.core.db import Database
from finbuzz.quant.practice import account as practice
from finbuzz.services.portfolio import store as portfolios
from finbuzz.services.risk import limits, rules, words
from finbuzz.services.saving import local_day
from finbuzz.services.theses import store


def known(db: Database, tenant_id: UUID, market: str = "IN") -> dict:
    """The names are those that a field gives under `yours` (web/forms.py)."""
    with db.space(tenant_id) as conn:
        said = words.read(conn, market, local_day(market)).broker
        held = limits.newest(conn, market)
        ideas = store.listing(conn)
        own = [r for r in rules.newest(conn, market) if r["state"] in rules.APPLIES]
        saved = portfolios.listed(conn)
        accounts = [a["name"] for a in practice.listed(conn)]
    found = {"ideas": [_idea(i) for i in ideas], "rules": own,
             "portfolios": [_portfolio(p) for p in saved], "practice": accounts}  # fmt: skip
    if said:
        found["broker"] = said.model_dump(mode="json", exclude_none=True)
    if held:
        found["limits"] = held.model_dump(mode="json")
        found |= {f"limits.{name}": value for name, value in found["limits"].items()}
    return found


def _idea(row: dict) -> dict:
    state = row["status"].replace("_", " ")
    return {"id": str(row["id"]), "text": f"{row['symbol']}, {state}, {row['made_on']:%d %b %Y}"}


def _portfolio(row: dict) -> dict:
    day = f"counted on {row['of']:%d %b %Y}" if row["of"] else "which cannot be opened now"
    plan = ", a plan and not what you own" if row["plan"] else ""
    return {"name": row["name"], "plan": row["plan"], "accounts": row["accounts"],
            "text": f"{row['name']}, version {row['version']}, {day}{plan}"}  # fmt: skip
