"""A run as it goes on, as server-sent events: GET /api/runs/{id}/events.

    state   the whole run as /api/runs/{id} gives it. First, and again after a lost connection, so
            nothing is ever missing
    step    {"id": 12}: a step was saved. The page reads it at /api/runs/{id}/steps/12
    status  {"status", "state", "progress", "reason", "reason_code", "resume_at"} when it changed
            and the run goes on
    text    {"whole": ".."} or {"more": ".."}: what a model is writing. Unchecked, founder only
    harness with ?harness=true: the whole story of the run (docs/architecture/harness-view.md),
            first and after each step and each change
    done    {"status": ..}: the run is over. The page reads the run once more and closes

The database says when a step was saved. The start, a pause and the end of a run are not announced,
so each stream also looks once a second. That finds a step whose message got lost, too.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic_core import to_json
from starlette.concurrency import run_in_threadpool

from finbuzz.core.db import Database
from finbuzz.core.identity import User, read_session
from finbuzz.harness import live, runs
from finbuzz.web import fresh
from finbuzz.web.session import COOKIE, ApiUser, Db
from finbuzz.web.story import build

router = APIRouter(prefix="/api/runs")
log = logging.getLogger("finbuzz")
LOOK_SECONDS = 1.0
BEAT_SECONDS = 15.0
AGAIN_SECONDS = 1.0
MOST_WAITING = 1000
"""Messages kept for a page that reads slowly. What is dropped, the next look finds."""
SHOWN = ("status", "state", "progress", "reason", "reason_code", "resume_at")


class Hub:
    """One database connection that listens for every open stream, while there is one."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._streams: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._ear: asyncio.Task | None = None

    @property
    def streams(self) -> int:
        return sum(map(len, self._streams.values()))

    @asynccontextmanager
    async def of(self, run_id: UUID) -> AsyncIterator[asyncio.Queue]:
        """What is said about this run: (channel, words)."""
        heard: asyncio.Queue = asyncio.Queue(MOST_WAITING)
        self._streams[str(run_id)].add(heard)
        if self._ear is None:
            self._ear = asyncio.create_task(self._listen())
        try:
            yield heard
        finally:
            self._streams[str(run_id)].discard(heard)
            if not self._streams[str(run_id)]:
                del self._streams[str(run_id)]
            if not self._streams and self._ear:
                self._ear.cancel()
                self._ear = None

    async def _listen(self) -> None:
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(
                    self._url, autocommit=True
                ) as conn:
                    await conn.execute(f"LISTEN {live.STEPS}")
                    await conn.execute(f"LISTEN {live.TEXT}")
                    async for message in conn.notifies():
                        self._pass_on(message.channel, *live.heard(message.payload))
            except psycopg.Error:
                log.warning("the pages lost the word of the database and listen again")
            await asyncio.sleep(AGAIN_SECONDS)

    def _pass_on(self, channel: str, run_id: str, text: str) -> None:
        for heard in self._streams.get(run_id, ()):
            with suppress(asyncio.QueueFull):
                heard.put_nowait((channel, text))


@router.get("/{run_id}/events")
async def events(
    request: Request, run_id: UUID, user: ApiUser, db: Db, harness: bool = False
) -> StreamingResponse:
    if await run_in_threadpool(_look, db, user, run_id, 0) is None:
        raise HTTPException(404, "no such run")
    token = request.cookies.get(COOKIE, "")
    told = _tell(request.app.state.hub, db, user, run_id, token, harness)
    return StreamingResponse(told, media_type="text/event-stream")


@router.get("/{run_id}/steps/{step_id}")
def step(run_id: UUID, step_id: int, user: ApiUser, db: Db) -> dict:
    """One step, with the same limits on what is shown as in the whole run."""
    with db.space(user.tenant_id) as conn:
        run = conn.execute("SELECT kind, title FROM runs WHERE id = %s", (run_id,)).fetchone()
        found = conn.execute(
            "SELECT * FROM run_steps WHERE run_id = %s AND id = %s", (run_id, step_id)
        ).fetchone()
    if run is None or found is None:
        raise HTTPException(404, "no such step")
    whole = {**run, "steps": [found]}
    return (whole if user.user_class == "founder" else runs._for_others(whole))["steps"][0]


async def _tell(
    hub: Hub, db: Database, user: User, run_id: UUID, token: str, harness: bool
) -> AsyncIterator[bytes]:
    founder = user.user_class == "founder"

    async def story() -> bytes:
        found = await run_in_threadpool(build.read, db, user, run_id) if harness else None
        return _event("harness", found.model_dump(mode="json")) if found else b""

    async with hub.of(run_id) as heard:
        # The ear may still be opening: a step saved meanwhile is found by the first look.
        first = await run_in_threadpool(fresh.read, db, user, run_id)
        if first is None:
            return
        yield _event("state", first)
        if harness:
            yield await story()
        last = max((s["id"] for s in first["steps"]), default=0)
        said, written = {n: first[n] for n in SHOWN}, first["partial"]
        beat = looked = time.monotonic()
        while said["status"] in runs.OPEN:
            channel, text = await _next(heard, looked + LOOK_SECONDS - time.monotonic())
            if channel == live.TEXT and founder:
                yield _event("text", {"more": text})
            if channel != live.STEPS and time.monotonic() < looked + LOOK_SECONDS:
                continue
            looked = time.monotonic()
            now = await run_in_threadpool(_look, db, user, run_id, last)
            if now is None:
                return
            for step_id in now["new"]:
                yield _event("step", {"id": step_id})
                last = step_id
            line = {n: now[n] for n in SHOWN}
            if harness and (now["new"] or line != said):
                yield await story()
            if line != said:
                said = line
                if said["status"] in runs.OPEN:
                    yield _event("status", said)
            if founder and now["partial"] != written:
                written = now["partial"]
                yield _event("text", {"whole": written})
            if time.monotonic() - beat >= BEAT_SECONDS:
                beat = time.monotonic()
                # Whoever signed out sees nothing more.
                if await run_in_threadpool(read_session, db, token) is None:
                    return
                yield b": still here\n\n"
        yield _event("done", {"status": said["status"]})


async def _next(heard: asyncio.Queue, seconds: float) -> tuple[str, str]:
    try:
        return await asyncio.wait_for(heard.get(), max(seconds, 0.001))
    except TimeoutError:
        return "", ""


def _look(db: Database, user: User, run_id: UUID, last: int) -> dict | None:
    """How the run stands, and the steps after `last`."""
    with db.space(user.tenant_id) as conn:
        run = conn.execute(
            "SELECT kind, status, progress, partial, reason, reason_code, resume_at, "
            "jsonb_typeof(result -> 'payload') = 'object' AS has_answer FROM runs WHERE id = %s",
            (run_id,),
        ).fetchone()
        new = conn.execute(
            "SELECT id FROM run_steps WHERE run_id = %s AND id > %s ORDER BY id", (run_id, last)
        ).fetchall()
    return run and {**run, "state": runs.state(run), "new": [r["id"] for r in new]}


def _event(name: str, data: dict) -> bytes:
    """`to_json` writes no line break, and decimals and days as the other routes do."""
    return b"event: " + name.encode() + b"\ndata: " + to_json(data) + b"\n\n"
