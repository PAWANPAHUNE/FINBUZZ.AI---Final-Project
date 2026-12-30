"""What the studio's services share."""

from __future__ import annotations

from datetime import UTC, datetime

from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.services.kit import CannotDo, Context
from finbuzz.skills.library import Library

SERVICE = "Agent & Skill Studio"
# MIT licence: docs/research/upstream-audit.md.
_MIT = Rights(
    store=True, display_owner=True, display_others=True, ai_process=True, derive=True,
    redistribute=True, paper_trading=True, mcp_deliver=True, external_ai=True,
)  # fmt: skip


def original(ctx: Context, what: str = "original skills") -> SourceRef:
    return ctx.source(
        SourceRef(
            provider="claude-trading-skills", dataset=f"{what}, 314ee8b3",
            retrieved_at=datetime.now(UTC), licence_id="MIT", rights=_MIT,
        )
    )  # fmt: skip


def library(ctx: Context) -> Library:
    return Library(ctx.run.db, ctx.run.tenant_id)


def only_you(ctx: Context) -> bool:
    """You pressed the button yourself, and no model puts the result in words."""
    row = ctx.run.row
    return row["kind"] == "service" and not row["parent_id"] and not row["input"].get("explain")


def seen(ctx: Context, rows: list[dict]) -> list[dict]:
    """A skill that you did not release is a stranger's text, its name and line too. A model gets
    none of it."""
    return rows if only_you(ctx) else [r for r in rows if r["state"] == "released"]


def in_box(ran, what: str) -> None:
    """Stops when an original script did not finish. Its words are not shown: they are data."""
    if not ran.ok:
        raise CannotDo(f"{what} did not finish: {ran.reason or 'it ended with an error'}", "box")
