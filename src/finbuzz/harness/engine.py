"""Carries a run forward from wherever it stopped.

Each finished step is saved under a name of its own. Going on means running the same code again:
steps that are already saved are read back, so no model is asked twice for the same thing.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.core.contracts import NotHere
from finbuzz.core.db import Database, storable
from finbuzz.core.secrets import redact_all
from finbuzz.harness import live
from finbuzz.models import prompts
from finbuzz.models.contracts import (
    ONLY_YOU,
    Model,
    Paused,
    Provider,
    ProviderError,
    Reply,
    Request,
)
from finbuzz.models.gateway import Gateway

log = logging.getLogger("finbuzz")
SHOW_EVERY_SECONDS = 0.3
MOST_FAILURES = 9
DOWN = ("provider:busy", "provider:resting")
UNUSABLE = ("provider:bad_output", "provider:refused", "provider:too_long")


class Cancelled(Exception):
    """The user stopped this run."""


class Run:
    """One run, as the code that does the work sees it."""

    def __init__(
        self,
        db: Database,
        tenant_id: UUID,
        run_id: UUID,
        providers: Mapping[str, Provider],
        sleep: Callable[[float], None] = time.sleep,
        cap_usd: float = 0.0,
    ) -> None:
        self.db, self.tenant_id, self.id = db, tenant_id, run_id
        with db.space(tenant_id) as conn:
            self.row = conn.execute("SELECT * FROM runs WHERE id = %s", (run_id,)).fetchone()
            saved = conn.execute(
                "SELECT * FROM run_steps WHERE run_id = %s ORDER BY id", (run_id,)
            ).fetchall()
        self.saved: dict[str, dict] = {s["key"]: s for s in saved}
        self._shown = 0.0
        # Steps of a workflow run side by side and share this record.
        self._lock = threading.RLock()
        self._gateway = Gateway(
            db, dict(providers), sleep=sleep, cap_usd=cap_usd, spent_usd=self._spent,
            qualified=lambda *k: self._exam(*k) is True, failed=lambda *k: self._exam(*k) is False,
            on_failure=self._note_failure, on_text=self._show,
        )  # fmt: skip

    @property
    def steps(self) -> list[dict]:
        """Everything on record so far, in the order it happened."""
        return sorted(self.saved.values(), key=lambda s: s["id"])

    # What a run may do

    def model(self, key: str, request: Request, prompt: prompts.Prompt | None = None) -> dict:
        if done := self._done(key):
            return done
        self._stop_if_cancelled()
        if self.row["input"].get("by_itself"):
            raise Paused("only_you", ONLY_YOU, None)
        reply = self._gateway.call(request)
        return self._save(
            key, "model", reply.model,
            {"system": request.system, "messages": request.messages,
             "tools": [t.name for t in request.tools], "window": reply.window},
            _reply_for_record(reply),
            ms=reply.ms, task_class=request.task_class, provider=reply.provider,
            prompt_name=prompt and prompt.name, prompt_digest=prompt and prompt.digest,
            qualified=reply.qualified, first_token_ms=reply.first_token_ms, basis=reply.basis,
            input_tokens=reply.usage.input_tokens, cached_tokens=reply.usage.cached_tokens,
            output_tokens=reply.usage.output_tokens, list_price_usd=reply.list_price_usd,
            charged_usd=reply.list_price_usd if reply.basis == "paid" else 0,
        )  # fmt: skip

    def model_or_none(
        self, key: str, request: Request, prompt: prompts.Prompt | None = None
    ) -> dict | None:
        """For exams: an answer that cannot be used is a result, not a reason to wait."""
        lost = f"{key}:lost"
        if self._done(lost):
            return None
        try:
            return self.model(key, request, prompt)
        except Paused as stop:
            if stop.reason_code not in UNUSABLE:
                raise
            why = str(stop)
            self.note(lost, "check", "no usable answer", {}, lambda: {"why": why})
            return None

    def keeps_failing(self) -> bool:
        """True when a provider has not answered for so long that waiting is no plan."""
        since = 0
        for step in self.steps:
            if step["kind"] == "model":
                since = 0
            elif step["kind"] == "failure" and step["response"]["problem"] == "busy":
                since += 1
        return since >= MOST_FAILURES

    def note(self, key: str, kind: str, name: str, asked: dict, do: Callable[[], dict]) -> dict:
        """A step done by code: a tool or a check."""
        if done := self._done(key):
            return done
        started = time.monotonic()
        found = do()
        return self._save(key, kind, name, asked, found, ms=_ms(started))

    def prompt(self, name: str) -> prompts.Prompt:
        with self.db.space(self.tenant_id) as conn:
            return prompts.current(conn, self.tenant_id, name)

    def progress(self, text: str) -> None:
        self.update(progress=text)

    def update(self, **values: object) -> None:
        names = ", ".join(f"{n} = %s" for n in values)
        given = [Jsonb(v) if isinstance(v, dict) else v for v in storable(list(values.values()))]
        with self.db.space(self.tenant_id) as conn:
            conn.execute(
                f"UPDATE runs SET {names} WHERE id = %s AND status <> 'cancelled'",
                (*given, self.id),
            )

    def begin(self) -> None:
        """Written down once: a run that goes on after a stop began when it began."""
        with self.db.space(self.tenant_id) as conn:
            conn.execute(
                "UPDATE runs SET started_at = now() WHERE id = %s AND started_at IS NULL",
                (self.id,),
            )

    # Inside

    def _done(self, key: str) -> dict | None:
        return self.saved.get(key)

    def _save(
        self, key: str, kind: str, name: str, asked: dict, found: dict, **more: object
    ) -> dict:
        values = {
            "tenant_id": self.tenant_id, "run_id": self.id, "key": key, "kind": kind, "name": name,
            "request": Jsonb(redact_all(storable(asked))),
            "response": Jsonb(redact_all(storable(found))), **more,
        }  # fmt: skip
        with self._lock, self.db.space(self.tenant_id) as conn:
            row = conn.execute(
                f"INSERT INTO run_steps ({', '.join(values)}) "
                f"VALUES ({', '.join(['%s'] * len(values))}) RETURNING *",
                tuple(values.values()),
            ).fetchone()
            live.step(conn, self.id)
        self.saved[key] = row
        return row

    def _note_failure(self, model: Model, error: ProviderError) -> None:
        if error.problem == "limit":
            self.progress(f"Waiting for the free limit of {model.id}")
        with self._lock:
            number = sum(1 for s in self.saved.values() if s["kind"] == "failure")
            self._save(
                f"failure:{number}", "failure", model.id, {},
                {"problem": error.problem, "detail": error.detail}, provider=model.provider,
            )  # fmt: skip

    def _exam(self, provider: str, model: str, task_class: str) -> bool | None:
        with self.db.space(self.tenant_id) as conn:
            row = conn.execute(
                "SELECT passed FROM exam_results WHERE provider = %s AND model = %s "
                "AND task_class = %s ORDER BY id DESC LIMIT 1",
                (provider, model, task_class),
            ).fetchone()
        return row["passed"] if row else None

    def _spent(self) -> float:
        with self.db.space(self.tenant_id) as conn:
            row = conn.execute(
                "SELECT coalesce(sum(charged_usd), 0) AS usd FROM run_steps "
                "WHERE at >= date_trunc('month', now())"
            ).fetchone()
        return float(row["usd"])

    def _show(self, text: str) -> None:
        """The answer so far, for the page. Unchecked, so it is replaced when the check is done."""
        if time.monotonic() - self._shown >= SHOW_EVERY_SECONDS:
            self._shown = time.monotonic()
            self.update(partial=str(redact_all(text)))

    def _stop_if_cancelled(self) -> None:
        with self.db.space(self.tenant_id) as conn:
            row = conn.execute("SELECT status FROM runs WHERE id = %s", (self.id,)).fetchone()
        if row["status"] == "cancelled":
            raise Cancelled


def _reply_for_record(reply: Reply) -> dict:
    return {
        "text": reply.text,
        "data": reply.data,
        "tool_calls": [c.model_dump() for c in reply.tool_calls],
    }


def _ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def advance(
    db: Database,
    tenant_id: UUID,
    run_id: UUID,
    providers: Mapping[str, Provider],
    work: Callable[[Run], None] | None = None,
    **more: object,
) -> str:
    """Goes on until the run is over or has to wait. Returns its status."""
    if work is None:
        from finbuzz.harness.ask import work
    run = Run(db, tenant_id, run_id, providers, **more)
    if run.row["status"] not in ("queued", "running", "paused"):
        return run.row["status"]
    run.update(status="running", reason="", reason_code="", resume_at=None)
    run.begin()
    try:
        work(run)
    except Paused as stop:
        reason, resume_at = str(stop), stop.resume_at
        if stop.reason_code in DOWN and run.keeps_failing():
            resume_at = None
            reason = f"{reason}. It failed {MOST_FAILURES} times, so press Go on now to try again"
        run.update(
            status="paused", reason=reason, reason_code=stop.reason_code, resume_at=resume_at,
            partial="",
        )  # fmt: skip
        return "paused"
    except Cancelled:
        return "cancelled"
    except psycopg.OperationalError:
        raise  # The database is away. That says nothing about the run, so it may try again.
    except NotHere:
        log.exception("run %s needs the original skills", run_id)
        run.update(
            status="failed", reason_code="no_original", partial="",
            reason="The original skills are missing on this computer, and this work needs them. "
            "Put their folder back as upstream/claude-trading-skills, then ask again.",
        )  # fmt: skip
        _stamp(run)
        return "failed"
    except Exception:
        log.exception("run %s failed", run_id)
        run.update(
            status="failed", reason_code="error", partial="",
            reason="Something went wrong inside Finbuzz. Its log has the details.",
        )  # fmt: skip
        _stamp(run)
        return "failed"
    run.update(status="done", progress="", partial="")
    _stamp(run)
    return "done"


def _stamp(run: Run) -> None:
    with run.db.space(run.tenant_id) as conn:
        conn.execute("UPDATE runs SET finished_at = now() WHERE id = %s", (run.id,))
