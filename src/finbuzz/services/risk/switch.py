"""The stop switch. While it is on, no order may be sent, also not a paper one.

Code that sends orders must ask `orders_allowed` inside its own transaction, the one in which it
saves the order. Any answer but True, and any error, means: no order.
"""

from __future__ import annotations

from uuid import UUID

import psycopg
from pydantic import Field

from finbuzz.harness import approvals
from finbuzz.models.contracts import Paused
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, capability
from finbuzz.services.risk.common import SERVICE
from finbuzz.services.saving import readable, save

ACTION = "risk.allow_orders"
LONGEST_CHECK_MS = 5000
"""A transaction that asked may live this long. A stop waits for it, so it must end."""
ABOUT = {"service": SERVICE, "items": ("X-AT-061",), "private": True}


def newest(conn: psycopg.Connection) -> dict | None:
    return conn.execute("SELECT * FROM risk_switch ORDER BY version DESC LIMIT 1").fetchone()


def orders_allowed(conn: psycopg.Connection) -> tuple[bool, str]:
    """Never set counts as stopped.

    Code that sends an order must call this inside its own transaction and save the order in that
    same transaction. It waits for a stop that is being saved, and a stop waits until the order is
    saved, so no order goes out on an answer from before the stop.

    The transaction must end within `LONGEST_CHECK_MS`: after that the database closes the
    connection and saves nothing. So never wait for a broker or a model inside it.
    """
    conn.execute("SELECT set_config('transaction_timeout', %s, true)", (f"{LONGEST_CHECK_MS}ms",))
    # The lock that the trigger guard_switch takes. In a statement of its own: the next one then
    # sees what was saved while this one waited.
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended('risk_switch:' || current_tenant(), 0))"
    )
    return _said(newest(conn))


def _said(row: dict | None) -> tuple[bool, str]:
    if row is None:
        return False, "nobody has allowed orders yet"
    return (False, row["reason"]) if row["stopped"] else (True, "")


def stop(conn: psycopg.Connection, reason: str, key: str) -> dict:
    """Any program or person may do this at any time. The same key twice stops once."""
    conn.execute(
        "INSERT INTO risk_switch (tenant_id, key, stopped, reason) "
        "VALUES (current_tenant(), %s, true, %s) ON CONFLICT (tenant_id, key) DO NOTHING",
        (key, reason),
    )
    return conn.execute("SELECT * FROM risk_switch WHERE key = %s", (key,)).fetchone()


class Reason(Given):
    reason: str = Field(min_length=1, max_length=500, description="Why, in a few words")


@capability(
    id="risk.stop_orders", title="Stop all orders",
    does="Turns the stop switch on: no program may send an order until you allow it again",
    writes=True, example={"reason": "Something looks wrong"}, **ABOUT,
)  # fmt: skip
def stop_orders(ctx: Context, given: Reason) -> Answer:
    row = save(ctx, "stop", lambda c, key: stop(c, given.reason, key))
    return _told(ctx, row, "All orders are stopped.")


@capability(
    id="risk.allow_orders", title="Allow orders again",
    does="Turns the stop switch off, after a person has said yes to exactly this",
    writes=True, example={"reason": "Checked, all is well"}, **ABOUT,
)  # fmt: skip
def allow_orders(ctx: Context, given: Reason) -> Answer:
    asked = save(ctx, "ask", lambda c, key: _ask(ctx, c, given.reason))
    approval, about = UUID(asked["id"]), asked["given"]
    with ctx.space() as conn:
        now = approvals.state(conn, approval)
    if now == "waiting":
        raise Paused("approval", "Finbuzz waits for your yes or no", None)
    if now not in ("approved", "used"):
        why = "you said no" if now == "refused" else "the question got too old"
        raise CannotDo(f"orders stay stopped: {why}", "not_approved")
    row = save(ctx, "allow", lambda c, key: _allow(c, key, approval, about))
    return _told(ctx, row, "Orders are allowed again.")


def _ask(ctx: Context, conn: psycopg.Connection, reason: str) -> dict:
    row = newest(conn)
    about = {"reason": reason, "version": row["version"] if row else 0}
    was = f" You stopped them because: {row['reason']}." if row and row["stopped"] else ""
    asked = approvals.request(
        conn, ctx.tenant_id, ACTION,
        f"Allow orders again? This turns the stop switch off, and programs may send practice "
        f"orders. Finbuzz sends no real orders.{was} "
        f"Your reason: {reason}",
        about, ctx.run.id,
    )  # fmt: skip
    return {"id": asked, "given": about}


def _allow(conn: psycopg.Connection, key: str, approval: UUID, about: dict) -> dict:
    held = conn.execute("SELECT * FROM risk_switch WHERE key = %s", (key,)).fetchone()
    if held:
        return held
    row = newest(conn)
    if (row["version"] if row else 0) != about["version"]:
        raise CannotDo("the switch was used again after you were asked, so ask once more", "newer")
    try:
        approvals.use(conn, approval, ACTION, about)
    except approvals.NotApproved as problem:
        raise CannotDo(f"orders stay stopped: {problem}", "not_approved") from None
    return conn.execute(
        "INSERT INTO risk_switch (tenant_id, key, stopped, reason, approval_id) "
        "VALUES (current_tenant(), %s, false, %s, %s) RETURNING *",
        (key, about["reason"], approval),
    ).fetchone()


def _told(ctx: Context, row: dict, headline: str) -> Answer:
    ctx.own("your stop switch")
    return Answer(
        headline=headline,
        facts=[Fact(label="Orders stopped", value=row["stopped"]),
               Fact(label="Reason", value=row["reason"]), Fact(label="Since", value=row["at"])],
        notes=["Finbuzz sends no real orders. The switch also holds for practice orders."],
        data=readable(row),
    )  # fmt: skip


@capability(
    id="risk.switch", title="Stop switch",
    does="Shows whether programs may send orders now, and why not", example={}, **ABOUT,
)  # fmt: skip
def switch(ctx: Context, given: Given) -> Answer:
    with ctx.space() as conn:
        row = newest(conn)
    allowed, why = _said(row)
    ctx.own("your stop switch")
    return Answer(
        headline="Orders are allowed." if allowed else f"Orders are stopped: {why}.",
        facts=[Fact(label="Orders stopped", value=not allowed),
               Fact(label="Since", value=row["at"] if row else "never set")],
        data={"allowed": allowed, "reason": why, "ever_set": row is not None},
    )  # fmt: skip
