"""One door to every model.

Checks run in a fixed order: privacy, permission, exam, size, capacity, cost. A check can only
block. Work moves to a listed backup or pauses; it never moves to a model that is not listed.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from finbuzz.core.db import Database
from finbuzz.models import catalog
from finbuzz.models.contracts import Model, Paused, Provider, ProviderError, Reply, Request
from finbuzz.models.state import State

TRIES = 3
FIRST_WAIT_SECONDS = 1.0
LONGEST_WAIT_IN_PLACE = 60.0
KEPT_FOR_USER = 25
CHARS_PER_TOKEN = 3.5
RETRY_LATER = timedelta(minutes=15)
_BLOCKED_FOR_GOOD = {
    "privacy",
    "exam_failed",
    "too_long",
    "cost",
    "bad_key",
    "bad_output",
    "refused",
    "billing",
    "setup",
    "locked",
}


@dataclass(frozen=True)
class _No:
    """Why one model could not answer."""

    code: str
    why: str
    until: datetime | None = None


def _never(*_: str) -> bool:
    return False


def estimate_tokens(request: Request) -> int:
    parts = [request.system, *(json.dumps(m, ensure_ascii=False) for m in request.messages)]
    parts += [json.dumps([t.does, t.schema_for_model()]) for t in request.tools]
    if request.answer:
        parts.append(json.dumps(request.answer.model_json_schema()))
    return int(sum(map(len, parts)) / CHARS_PER_TOKEN)


@dataclass
class Gateway:
    db: Database
    providers: dict[str, Provider]
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    sleep: Callable[[float], None] = time.sleep
    qualified: Callable[[str, str, str], bool] = _never
    failed: Callable[[str, str, str], bool] = _never
    cap_usd: float = 0.0
    spent_usd: Callable[[], float] = lambda: 0.0
    on_failure: Callable[[Model, ProviderError], None] = lambda *_: None
    on_text: Callable[[str], None] = field(default=lambda _: None)

    def call(self, request: Request) -> Reply:
        reasons: list[_No] = []
        for model in self._choices(request):
            blocked = self._blocked(request, model)
            answer = blocked or self._try(request, model)
            if isinstance(answer, Reply):
                return answer
            reasons.append(answer)
        raise self._pause(reasons)

    def _choices(self, request: Request) -> list[Model]:
        listed = catalog.ROUTES[request.task_class]
        if request.only is None:
            return list(listed)
        everyone = {m.id: m for m in (*catalog.GROQ_MODELS, catalog.CLAUDE, catalog.CLAUDE_STRONG)}
        return [everyone[request.only]]

    def _blocked(self, request: Request, model: Model) -> _No | None:
        name, now = catalog.called(model.id), self.now()
        if request.privacy not in model.sees:
            return _No("privacy", f"{name} may not see {request.privacy} data")
        if request.only is None and self.failed(model.provider, model.id, request.task_class):
            return _No("exam_failed", f"{name} failed the exam for this kind of work")
        size = estimate_tokens(request)
        if size > model.max_input_tokens:
            return _No("too_long", f"the request is too long for {name}")
        state = State(self.db, model)
        if state.blocked:
            return _No("billing", state.blocked)
        if (rests := state.row["rests_until"]) and rests > now:
            return _No("resting", f"{name} is resting after a failure or limit", rests)
        limit = state.row.get("requests_limit")
        if model.free_requests_a_day and limit and limit > model.free_requests_a_day:
            return _No(
                "cost", f"the {model.provider} account no longer looks free, so it is not used"
            )
        wanted = KEPT_FOR_USER if request.background else 1
        if wait := state.seconds_until_requests(wanted, now):
            kept = " The rest is kept for your own questions." if request.background else ""
            return _No(
                "limit",
                f"{name} has no requests left for now.{kept}",
                now + timedelta(seconds=wait),
            )
        if model.basis == "paid" and self.spent_usd() + float(model.max_call_usd) > self.cap_usd:
            return _No(
                "cost", f"{name} would pass the monthly spending limit of ${self.cap_usd:.2f}"
            )
        wait = state.seconds_until_tokens(size + request.max_output_tokens, now)
        if wait > LONGEST_WAIT_IN_PLACE:
            return _No("limit", f"{name} has no tokens left", now + timedelta(seconds=wait))
        if wait:
            self.sleep(wait)
        return None

    def _try(self, request: Request, model: Model) -> Reply | _No:
        state = State(self.db, model)
        for attempt in range(TRIES):
            try:
                reply = self.providers[model.provider].call(request, model, self.on_text)
            except ProviderError as error:
                self.on_failure(model, error)
                if attempt + 1 < TRIES and self._worth_another_try(model, error, attempt):
                    continue
                if error.problem != "busy":
                    return self._stopped(state, model, error)
                state.failed(self.now())
                if attempt + 1 < TRIES:
                    self.sleep(FIRST_WAIT_SECONDS * 3**attempt)
                continue
            state.worked(reply.limits, self.now())
            return reply.model_copy(
                update={
                    "provider": model.provider,
                    "model": reply.model or model.id,
                    "basis": model.basis,
                    "window": min(request.window or model.max_input_tokens, model.max_input_tokens),
                    "qualified": self.qualified(model.provider, model.id, request.task_class),
                }
            )
        return _No("busy", f"{catalog.called(model.id)} did not answer", state.row["rests_until"])

    def _worth_another_try(self, model: Model, error: ProviderError, attempt: int) -> bool:
        """A limit of a few seconds is waited out. A form filled in badly may go well once more."""
        if error.problem == "limit" and error.until:
            wait = (error.until - self.now()).total_seconds()
            if wait <= LONGEST_WAIT_IN_PLACE:
                self.sleep(max(wait, 0))
                return True
        return error.problem == "bad_output" and model.basis == "free" and attempt == 0

    def _stopped(self, state: State, model: Model, error: ProviderError) -> _No:
        why = f"{catalog.called(model.id)}: {error.detail}"
        if error.problem in ("bad_key", "locked"):
            # It holds for every model of this kind, so it is said without the name of one.
            return _No(error.problem, error.detail)
        if error.problem == "limit":
            until = error.until or self.now() + RETRY_LATER
            state.rest(until)
            return _No("limit", why, until)
        if error.problem == "billing":
            state.block(why)
        return _No(error.problem, why)

    def _pause(self, reasons: list[_No]) -> Paused:
        # The wait ends when the first model that can come back does.
        waits = [r.until for r in reasons if r.until and r.code not in _BLOCKED_FOR_GOOD]
        last = reasons[-1]
        return Paused(
            f"provider:{last.code}",
            ". ".join(dict.fromkeys(r.why.rstrip(".") for r in reasons)),
            min(waits) if waits else None,
        )  # fmt: skip
