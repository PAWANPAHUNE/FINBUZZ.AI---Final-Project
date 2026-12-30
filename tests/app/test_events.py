"""An open page hears each step of its own run, and of no other."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime

import httpx2
import psycopg
import pytest
import uvicorn

from finbuzz.core.identity import User
from finbuzz.harness import live, runs
from finbuzz.harness.engine import Run
from finbuzz.web import events
from finbuzz.web.app import create_app

from .conftest import PASSWORD, member

SOON = 10


class Server(uvicorn.Server):
    def install_signal_handlers(self) -> None: ...


@pytest.fixture
def served(settings, owner) -> Iterator[tuple[str, events.Hub]]:
    """A real server: only there does a page really leave and a stream really end."""
    app = create_app(settings)
    server = Server(
        uvicorn.Config(app, "127.0.0.1", 0, log_level="warning", timeout_graceful_shutdown=1)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    until(lambda: server.started)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}", app.state.hub
    server.should_exit = True
    thread.join(SOON)
    assert not thread.is_alive(), "an open page must not keep Finbuzz from stopping"


def until(true, seconds: float = SOON) -> None:
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(0.02)


def browser(home: str, user: User) -> httpx2.Client:
    made = httpx2.Client(base_url=home, timeout=SOON)
    reply = made.post(
        "/sign-in", data={"email": user.email, "password": PASSWORD}, headers={"Origin": home}
    )
    assert reply.status_code == 303
    return made


class Stream:
    """Reads the events of one run."""

    def __init__(self, client: httpx2.Client, run_id, more: str = "") -> None:
        self._open = client.stream("GET", f"/api/runs/{run_id}/events{more}")
        self.reply = self._open.__enter__()
        self._lines = self.reply.iter_lines()

    def next(self, *wanted: str) -> tuple[str, dict]:
        """The next event, or the next one of these kinds."""
        while True:
            name, data = "", None
            for line in self._lines:
                if line.startswith("event: "):
                    name = line[7:]
                elif line.startswith("data: "):
                    data = json.loads(line[6:])
                elif not line and name:
                    break
            assert name, "the stream ended"
            if not wanted or name in wanted:
                return name, data

    def over(self) -> bool:
        return not any(line.startswith("event: ") for line in self._lines)

    def close(self) -> None:
        self._open.__exit__(None, None, None)


@pytest.fixture
def other(settings, owner, founder) -> User:
    return member(settings, owner, "ravi@example.com")


def started(db, user) -> Run:
    run = Run(db, user.tenant_id, runs.ask(db, user, "What is a bond?"), {})
    run.update(status="running")
    return run


def save(run: Run, name: str) -> int:
    return run.note(name, "tool", name, {"asked": name}, lambda: {"value": "3.50"})["id"]


def test_the_saved_state_comes_first_then_each_step_then_the_end(served, db, founder) -> None:
    home, _ = served
    run = started(db, founder)
    first = save(run, "one")
    client = browser(home, founder)
    stream = Stream(client, run.id)
    assert stream.reply.headers["content-type"].startswith("text/event-stream")
    name, state = stream.next()
    assert name == "state" and [s["id"] for s in state["steps"]] == [first]
    assert state == client.get(f"/api/runs/{run.id}").json()

    at = time.monotonic()
    second = save(run, "two")
    assert stream.next("step")[1] == {"id": second}
    assert time.monotonic() - at < 0.5, "a step is announced, not found by looking"
    step = client.get(f"/api/runs/{run.id}/steps/{second}").json()
    assert step == client.get(f"/api/runs/{run.id}").json()["steps"][1]

    run.update(progress="Reading prices")
    assert stream.next("status")[1]["progress"] == "Reading prices"
    run.update(status="done")
    # The end is one event, not two that a page could take for each other.
    assert stream.next() == ("done", {"status": "done"})
    assert stream.over()
    stream.close()


def test_the_story_comes_again_whole_with_each_step(served, db, founder) -> None:
    home, _ = served
    run = started(db, founder)
    plain, told = Stream(browser(home, founder), run.id), None
    page = Stream(browser(home, founder), run.id, "?harness=true")
    assert [page.next()[0], (told := page.next())[0]] == ["state", "harness"]
    assert told[1]["work"] == [] and not told[1]["run"]["over"]
    run.note("tool:0:0", "tool", "calculate", {"arguments": '{"expression": "7*8"}'},
             lambda: {"expression": "7*8", "result": "56"})  # fmt: skip
    _, now = page.next("harness")
    assert [(t["title"], t["came"]) for t in now["work"]] == [("Calculated", "56")]
    run.update(status="done", reason="It was only a test", finished_at=datetime.now(UTC))
    _, end = page.next("harness")
    assert end["run"]["over"] and end["made_by"]["by"] == "code"
    assert page.next()[0] == "done"
    assert plain.next()[0] == "state" and plain.next()[0] == "step"
    assert plain.next()[0] == "done", "a page that did not ask for the story does not get it"
    page.close()
    plain.close()


def test_a_lost_connection_misses_nothing(served, db, founder) -> None:
    home, hub = served
    run = started(db, founder)
    client = browser(home, founder)
    stream = Stream(client, run.id)
    stream.next("state")
    save(run, "one")
    stream.next("step")
    stream.close()
    until(lambda: hub.streams == 0)
    made = {save(run, name) for name in ("two", "three")}
    again = Stream(client, run.id)
    assert made < {s["id"] for s in again.next("state")[1]["steps"]}
    after = save(run, "four")
    assert again.next("step")[1] == {"id": after}
    again.close()


def test_a_step_whose_word_got_lost_is_found_all_the_same(served, db, founder, monkeypatch) -> None:
    home, _ = served
    run = started(db, founder)
    stream = Stream(browser(home, founder), run.id)
    stream.next("state")
    monkeypatch.setattr(live, "step", lambda *_: None)
    quiet = save(run, "quiet")
    assert stream.next("step")[1] == {"id": quiet}
    stream.close()


def test_the_listener_comes_back_after_the_database_dropped_it(
    served, db, founder, owner: psycopg.Connection, monkeypatch
) -> None:
    home, _ = served
    run = started(db, founder)
    stream = Stream(browser(home, founder), run.id)
    stream.next("state")
    ear = "SELECT pid FROM pg_stat_activity WHERE query LIKE 'LISTEN run_text%'"
    until(lambda: owner.execute(ear).fetchone())
    [old] = owner.execute(ear).fetchone()
    owner.execute("SELECT pg_terminate_backend(%s)", (old,))
    until(lambda: (row := owner.execute(ear).fetchone()) and row[0] != old)
    live.say(db, run.id, "after")
    assert stream.next("text")[1] == {"more": "after"}
    stream.close()


def test_nobody_hears_the_run_of_another(served, db, founder, other) -> None:
    home, hub = served
    mine, theirs = started(db, other), started(db, founder)
    client = browser(home, other)
    for place in (f"{theirs.id}/events", f"{theirs.id}/steps/{save(theirs, 'closed')}"):
        assert client.get(f"/api/runs/{place}").status_code == 404
    assert client.get(f"/api/runs/{mine.id}/steps/{save(theirs, 'x')}").status_code == 404
    assert httpx2.get(f"{home}/api/runs/{mine.id}/events").status_code == 401

    stream = Stream(client, mine.id)
    stream.next("state")
    save(theirs, "secret")
    own = save(mine, "own")
    assert stream.next()[1] == {"id": own}
    stream.close()
    until(lambda: hub.streams == 0)


def test_unchecked_words_reach_a_founder_only(served, db, founder, other) -> None:
    home, _ = served
    long = "₹" * 3000  # 9,000 bytes: more than one message holds
    for user, sees in ((founder, True), (other, False)):
        run = started(db, user)
        stream = Stream(browser(home, user), run.id)
        stream.next("state")
        run.update(partial="A bond is")
        if sees:
            assert stream.next("text")[1] == {"whole": "A bond is"}
        live.say(db, run.id, long)
        if sees:
            said = ""
            while len(said) < len(long):
                said += stream.next("text")[1]["more"]
            assert said == long
        time.sleep(events.LOOK_SECONDS + 0.3)
        after = save(run, "after")
        assert stream.next() == ("step", {"id": after})
        stream.close()


def test_the_words_of_a_step_are_held_back_from_a_tester(served, db, other) -> None:
    run = Run(db, other.tenant_id, runs.start_work(db, other, "service", "x", "x", {}), {})
    made = save(run, "figures")
    step = browser(served[0], other).get(f"/api/runs/{run.id}/steps/{made}").json()
    assert step["name"] == "figures" and step["response"] == {} and step["request"] == {}


def test_who_signs_out_hears_nothing_more(served, db, founder, monkeypatch) -> None:
    home, hub = served
    monkeypatch.setattr(events, "BEAT_SECONDS", 0.1)
    run = started(db, founder)
    client = browser(home, founder)
    stream = Stream(client, run.id)
    stream.next("state")
    client.post("/sign-out", headers={"Origin": home})
    assert stream.over()
    until(lambda: hub.streams == 0)


def test_one_connection_listens_for_all_and_none_when_nobody_does(
    served, db, founder, owner: psycopg.Connection
) -> None:
    home, hub = served
    run = started(db, founder)
    ears = "SELECT count(*) FROM pg_stat_activity WHERE query LIKE 'LISTEN run_text%'"
    count = lambda: owner.execute(ears).fetchone()[0]  # noqa: E731
    streams = [Stream(browser(home, founder), run.id) for _ in range(3)]
    for stream in streams:
        stream.next("state")
    until(lambda: count() == 1)
    assert hub.streams == 3
    for stream in streams:
        stream.close()
    until(lambda: count() == 0)
