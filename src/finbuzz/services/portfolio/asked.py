"""What every service asks that works on what you hold. No other module of this package is needed
to read it, so the risk services can use it as well."""

from __future__ import annotations

from pydantic import Field

ONE = {"widget": "portfolio"}
"""A form shows the saved portfolios to choose from."""
PLAN = {**ONE, "plan": True}
"""The same, and the form starts with a plan and never with what the person owns."""
_NAMES = {**ONE, "all": True}
WHICH = Field(
    "Main", max_length=60, description="Name of the saved portfolio, or * for all together",
    json_schema_extra=_NAMES,
)  # fmt: skip
OR_WHICH = Field(
    "", max_length=60, description="Or a saved portfolio by its name, or * for all together",
    json_schema_extra=_NAMES,
)  # fmt: skip
ACCOUNT = Field(
    "", max_length=40, description="Only this account of it. Left empty, all of its accounts",
    json_schema_extra={"widget": "account"},
)  # fmt: skip
ON = Field(None, description="An earlier day: what you held then, at the prices of then")
