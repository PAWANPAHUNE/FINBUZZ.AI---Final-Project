"""What each provider last said about its limits, and whether it is resting after failures."""

from __future__ import annotations

from datetime import datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.core.db import Database
from finbuzz.models import catalog
from finbuzz.models.contracts import Limits, Model

FAILURES_BEFORE_REST = 3
REST = timedelta(minutes=1)
LONGEST_REST = timedelta(minutes=30)
DAY_SECONDS = 86_400
MINUTE_SECONDS = 60


class State:
    def __init__(self, db: Database, model: Model) -> None:
        self._db = db
        self._key = (model.provider, model.id)
        with db.shared() as conn:
            self.row = conn.execute(
                "SELECT * FROM provider_state WHERE provider = %s AND model = %s", self._key
            ).fetchone() or {"failures": 0, "rests_until": None, "requests_left": None}
            stopped = conn.execute(
                "SELECT max(blocked) AS why FROM provider_state WHERE provider = %s",
                (model.provider,),
            ).fetchone()
        self.blocked: str | None = stopped["why"]
        """Why nothing of this provider may be used. It ends only when the user says so."""

    def _refilled(self, name: str, now: datetime, period: int) -> float | None:
        """Groq gives allowance back steadily, not at midnight."""
        left, limit = self.row.get(f"{name}_left"), self.row.get(f"{name}_limit")
        if left is None or not limit:
            return None
        gone = (now - self.row["updated_at"]).total_seconds()
        return min(limit, left + gone * limit / period)

    def requests_left(self, now: datetime) -> float | None:
        return self._refilled("requests", now, DAY_SECONDS)

    def seconds_until_tokens(self, wanted: int, now: datetime) -> float:
        left = self._refilled("tokens", now, MINUTE_SECONDS)
        if left is None or left >= wanted:
            return 0.0
        return (min(wanted, self.row["tokens_limit"]) - left) * MINUTE_SECONDS / self.row[
            "tokens_limit"
        ]  # fmt: skip

    def seconds_until_requests(self, wanted: int, now: datetime) -> float:
        left = self.requests_left(now)
        if left is None or left >= wanted:
            return 0.0
        return (wanted - left) * DAY_SECONDS / self.row["requests_limit"]

    def _save(self, values: dict) -> None:
        names = list(values)
        self.row = {**self.row, **values}
        saved = [Jsonb(v) if isinstance(v, dict) else v for v in values.values()]
        with self._db.shared() as conn:
            conn.execute(
                f"INSERT INTO provider_state (provider, model, {', '.join(names)}) "
                f"VALUES (%s, %s, {', '.join(['%s'] * len(names))}) "
                "ON CONFLICT (provider, model) DO UPDATE SET "
                + ", ".join(f"{n} = excluded.{n}" for n in names),
                (*self._key, *saved),
            )

    def worked(self, limits: Limits | None, now: datetime) -> None:
        said = limits.model_dump(exclude_none=True) if limits else {}
        self._save({"failures": 0, "rests_until": None, "updated_at": now, **said})

    def failed(self, now: datetime) -> None:
        failures = self.row["failures"] + 1
        rest = None
        if failures >= FAILURES_BEFORE_REST:
            rest = now + min(REST * 2 ** (failures - FAILURES_BEFORE_REST), LONGEST_REST)
        self._save({"failures": failures, "rests_until": rest})

    def rest(self, until: datetime) -> None:
        self._save({"rests_until": until})

    def block(self, why: str) -> None:
        self._save({"blocked": why})
        self.blocked = why


def allow_again(conn: psycopg.Connection) -> None:
    """The user pressed "Go on now". A limit that a provider named itself is still obeyed."""
    conn.execute(
        "UPDATE provider_state SET blocked = NULL, failures = 0, "
        "rests_until = CASE WHEN failures = 0 THEN rests_until END"
    )
    for model in catalog.GROQ_MODELS:
        conn.execute(
            "UPDATE provider_state SET requests_limit = NULL, requests_left = NULL "
            "WHERE provider = %s AND model = %s AND requests_limit > %s",
            (model.provider, model.id, model.free_requests_a_day),
        )
