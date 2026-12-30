"""Your own trading rules in your own words. The gate asks for each one before a trade."""

from __future__ import annotations

from datetime import date
from typing import Annotated

import psycopg
from pydantic import Field, StringConstraints

from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import SERVICE
from finbuzz.services.saving import local_day, readable, save

RuleId = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,59}$"),
    Field(
        json_schema_extra={
            "shape": "may have small letters, digits and - only, such as no-trade-first-15-minutes"
        }
    ),
]
APPLIES = ("in force", "review due")


def state_of(row: dict, latest: date, earliest: date) -> str:
    """A rule past its review day still applies: dropping it silently would open a gap.

    Two days, because days are Indian days, and another market can be on the day before at the
    same moment. A rule holds while it is in force on either of them.
    """
    if row["stopped"]:
        return "stopped"
    if latest < row["from_day"]:
        return "not yet in force"
    if row["ends_on"] and earliest > row["ends_on"]:
        return "ended"
    return "review due" if row["review_after"] and latest > row["review_after"] else "in force"


def newest(conn: psycopg.Connection, market: str = "IN") -> list[dict]:
    """The version of each rule that holds at this moment, and those that begin later.

    A change with a later first day leaves the version before it in force until then.
    """
    here, there = local_day("IN"), local_day(market)
    latest, earliest = max(here, there), min(here, there)
    rows = conn.execute("SELECT * FROM risk_rules ORDER BY rule_id, version DESC").fetchall()
    found, decided = [], set()
    for row in rows:
        if row["rule_id"] in decided:
            continue
        state = state_of(row, latest, earliest)
        if state != "not yet in force":
            decided.add(row["rule_id"])
        found.append({**row, "state": state})
    return sorted(found, key=lambda r: (r["rule_id"], r["version"]))


class NewRule(Given):
    rule_id: RuleId = Field(description="Short name, such as no-trade-first-15-minutes")
    text: str = Field(min_length=1, max_length=1000, description="The rule in your own words")
    from_day: date | None = Field(None, description="First day it applies; empty for today")
    review_after: date | None = Field(None, description="Look at it again after this day")
    ends_on: date | None = Field(None, description="Last day it applies; empty for no end")


class OneRule(Given):
    rule_id: RuleId = Field(description="Short name of the rule")


def _add(conn, key: str, rule_id: str, make) -> dict:
    """One more version. Two at the same time cannot get the same number."""
    done = conn.execute("SELECT * FROM risk_rules WHERE key = %s", (key,)).fetchone()
    if done:
        return done
    old = conn.execute(
        "SELECT * FROM risk_rules WHERE rule_id = %s ORDER BY version DESC LIMIT 1", (rule_id,)
    ).fetchone()
    new = make(old)
    return conn.execute(
        "INSERT INTO risk_rules (tenant_id, key, rule_id, version, text, from_day, review_after, "
        "ends_on, stopped) VALUES (current_tenant(), %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
        (key, rule_id, (old["version"] if old else 0) + 1, new["text"], new["from_day"],
         new["review_after"], new["ends_on"], new["stopped"]),
    ).fetchone()  # fmt: skip


@capability(
    id="risk.set_rule", service=SERVICE, title="Add or change a trading rule",
    does="Saves one of your own rules, which the check before a trade then asks about",
    items=("skill:pre-trade-discipline-gate",), writes=True, private=True,
    example={"rule_id": "no-averaging-down", "text": "I never add to a losing trade"},
)  # fmt: skip
def set_rule(ctx: Context, given: NewRule) -> Answer:
    start = given.from_day or local_day("IN")
    if given.ends_on and given.ends_on < start:
        raise CannotDo("the last day is before the first", "bad_day")
    new = {**given.model_dump(), "from_day": start, "stopped": False}
    row = save(ctx, "rule", lambda c, key: _add(c, key, given.rule_id, lambda old: new))
    return _told(ctx, row, "Your rule is saved.")


@capability(
    id="risk.stop_rule", service=SERVICE, title="Stop a trading rule",
    does="Ends one of your own rules; its history stays",
    items=("skill:pre-trade-discipline-gate",), writes=True, private=True,
    example={"rule_id": "no-averaging-down"},
)  # fmt: skip
def stop_rule(ctx: Context, given: OneRule) -> Answer:
    def ended(old: dict | None) -> dict:
        if old is None or old["stopped"]:
            raise CannotDo("there is no such rule in force", "no_rule")
        return {**old, "from_day": local_day("IN"), "ends_on": None, "stopped": True}

    row = save(ctx, "rule", lambda c, key: _add(c, key, given.rule_id, ended))
    return _told(ctx, row, "Your rule is stopped.")


def _told(ctx: Context, row: dict, headline: str) -> Answer:
    ctx.own("your trading rules")
    return Answer(
        headline=headline, facts=[Fact(label="Version", value=row["version"])],
        tables=[Table(title="Rule", columns=["Name", "Rule", "From"],
                      rows=[[row["rule_id"], row["text"], row["from_day"]]])],
        data=row,
    )  # fmt: skip


@capability(
    id="risk.rules", service=SERVICE, title="Your trading rules",
    does="Lists your own rules, which are in force and how often you kept them",
    items=("skill:pre-trade-discipline-gate",), private=True, example={},
)  # fmt: skip
def rules(ctx: Context, given: Given) -> Answer:
    with ctx.space() as conn:
        rows = [readable(r) for r in newest(conn)]
        answers = conn.execute(
            "SELECT a ->> 'rule' AS rule, a ->> 'answer' AS answer, count(*) AS times "
            "FROM risk_checks, jsonb_array_elements(details -> 'orders') o, "
            "jsonb_array_elements(o -> 'answers') a WHERE kind = 'gate' "
            "AND NOT details ? 'practice' GROUP BY 1, 2"
        ).fetchall()
    ctx.own("your trading rules")
    count = {(a["rule"], a["answer"]): a["times"] for a in answers}
    kinds = ("followed", "exception", "not_applicable")
    return Answer(
        headline=f"{sum(r['state'] in APPLIES for r in rows)} rules are in force.",
        facts=[Fact(label="Rules in force", value=sum(r["state"] in APPLIES for r in rows)),
               Fact(label="Rules due for a review",
                    value=sum(r["state"] == "review due" for r in rows))],
        tables=[Table(title="Rules", columns=["Name", "Rule", "State", "Kept", "Exceptions",
                                              "Did not apply"],
                      rows=[[r["rule_id"], r["text"], r["state"],
                             *(count.get((r["rule_id"], k), 0) for k in kinds)] for r in rows])],
        notes=["Kept means you said so before the trade. Nobody has checked it."],
        data={"rules": rows},
    )  # fmt: skip
