"""Who may answer, what happens when a provider fails, and that nothing can be charged."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from finbuzz.core.db import Database
from finbuzz.models import catalog, state
from finbuzz.models.claude import Claude
from finbuzz.models.contracts import (
    LOCKED,
    NO_KEY,
    Limits,
    Model,
    Paused,
    ProviderError,
    Reply,
    Request,
)  # fmt: skip
from finbuzz.models.gateway import Gateway
from finbuzz.models.groq import Groq

from .fakes import Fake


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)
        self.slept: list[float] = []

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += timedelta(seconds=seconds)


def gateway(db: Database, groq: Fake, claude: Fake, clock: Clock | None = None, **more) -> Gateway:
    clock = clock or Clock()
    return Gateway(db, {"groq": groq, "claude": claude}, now=clock, sleep=clock.sleep, **more)


def ask(task_class: str = "explain", **more) -> Request:
    return Request(
        task_class=task_class, system="Explain.",
        messages=[{"role": "user", "content": "What is 2+2?"}], **more,
    )  # fmt: skip


DOWN = ProviderError("busy", "the service is down")


def test_each_kind_of_work_goes_to_its_first_choice(db: Database) -> None:
    groq, claude = Fake("g"), Fake("c")
    way = gateway(db, groq, claude)

    assert way.call(ask("explain")).provider == "groq"
    assert way.call(ask("critical")).provider == "claude"
    assert way.call(ask("improve")).provider == "claude"


def test_critical_work_pauses_and_is_never_given_to_a_weaker_model(db: Database) -> None:
    groq, claude = Fake("weak answer"), Fake(DOWN)

    with pytest.raises(Paused) as stop:
        gateway(db, groq, claude).call(ask("critical"))

    assert groq.seen == []
    assert stop.value.reason_code == "provider:busy"
    assert stop.value.resume_at is not None


@pytest.mark.parametrize("task_class", ["critical", "improve", "research"])
def test_no_weaker_model_is_listed_for_hard_work(task_class: str) -> None:
    assert {m.provider for m in catalog.ROUTES[task_class]} == {"claude"}


def test_routine_work_moves_to_the_backup_when_the_first_choice_is_down(db: Database) -> None:
    groq, claude = Fake(DOWN), Fake("from the backup")
    clock = Clock()

    reply = gateway(db, groq, claude, clock).call(ask("explain"))

    assert (reply.provider, reply.text) == ("claude", "from the backup")
    assert len(groq.seen) == 3
    assert clock.slept == sorted(clock.slept) and len(clock.slept) == 2


def test_a_provider_that_keeps_failing_is_rested_then_tried_again(db: Database) -> None:
    groq, claude, clock = Fake(DOWN, DOWN, DOWN, "back"), Fake("backup"), Clock()
    way = gateway(db, groq, claude, clock)
    way.call(ask())

    way.call(ask())
    assert len(groq.seen) == 3, "a resting provider must not be asked"
    clock.sleep(3600)
    assert way.call(ask()).text == "back"


def test_too_many_requests_is_obeyed_not_worked_around(db: Database) -> None:
    clock = Clock()
    until = clock.now + timedelta(hours=2)
    groq, claude = Fake(ProviderError("limit", "daily limit", until=until)), Fake(DOWN)

    with pytest.raises(Paused) as stop:
        gateway(db, groq, claude, clock).call(ask("check"))

    assert len([m for m, _ in groq.seen]) == 1
    assert stop.value.resume_at <= until


def test_a_short_limit_is_waited_out_and_a_long_one_is_not(db: Database) -> None:
    clock = Clock()
    soon = ProviderError("limit", "too many", until=clock.now + timedelta(seconds=7))
    groq = Fake(soon, "after the wait")

    assert gateway(db, groq, Fake("no"), clock).call(ask()).text == "after the wait"
    assert 6 < sum(clock.slept) <= 10


def test_a_badly_filled_form_is_asked_for_once_more_on_the_free_provider_only(
    db: Database,
) -> None:
    bad = ProviderError("bad_output", "did not fit")
    assert gateway(db, Fake(bad, "fits"), Fake("no")).call(ask()).text == "fits"

    claude = Fake(bad, "fits")
    with pytest.raises(Paused):
        gateway(db, Fake("no"), claude).call(ask("critical"))
    assert len(claude.seen) == 1


def test_a_run_that_could_be_charged_stays_stopped_until_the_user_says_so(db: Database) -> None:
    clock = Clock()
    claude = Fake(ProviderError("billing", "credits are on"), "answer")
    way = gateway(db, Fake("g"), claude, clock)
    with pytest.raises(Paused) as stop:
        way.call(ask("critical"))
    assert stop.value.resume_at is None, "it must not wake by itself"

    clock.sleep(30 * 86_400)
    with pytest.raises(Paused, match="credits are on"):
        way.call(ask("critical"))
    assert len(claude.seen) == 1
    with db.shared() as conn:
        state.allow_again(conn)
    assert way.call(ask("critical")).text == "answer"


def test_an_account_that_is_free_again_can_be_used_again(db: Database) -> None:
    big = Limits(requests_left=9999, requests_limit=10000, tokens_left=9000, tokens_limit=9000)
    way = gateway(db, Fake(Reply(text="one", limits=big), "two"), Fake("backup"))
    way.call(ask())
    assert way.call(ask()).provider == "claude"

    with db.shared() as conn:
        state.allow_again(conn)
    assert way.call(ask()).provider == "groq"


def test_a_short_wait_for_tokens_happens_in_place(db: Database) -> None:
    clock = Clock()
    low = Limits(requests_left=50, requests_limit=100, tokens_left=0, tokens_limit=8000)
    groq = Fake(Reply(text="one", limits=low), "two")
    way = gateway(db, groq, Fake("no"), clock)
    way.call(ask())

    assert way.call(ask()).text == "two"
    assert 0 < sum(clock.slept) <= 60


def test_background_work_leaves_requests_for_the_user(db: Database) -> None:
    few = Limits(requests_left=20, requests_limit=100, tokens_left=8000, tokens_limit=8000)
    way = gateway(db, Fake(Reply(text="x", limits=few)), Fake("no"))
    way.call(ask("sort_extract"))

    with pytest.raises(Paused, match="kept for your own questions"):
        way.call(ask("sort_extract", background=True, only=catalog.GPT_SMALL.id))
    assert way.call(ask("sort_extract")).text == "x"


def test_personal_data_goes_only_to_providers_that_may_see_it(
    db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    public_only = Model(id="p", provider="groq", basis="free", sees={"public"})
    monkeypatch.setitem(catalog.ROUTES, "explain", (public_only,))
    groq = Fake("leak")

    with pytest.raises(Paused, match="may not see"):
        gateway(db, groq, Fake("x")).call(ask(privacy="personal"))
    assert groq.seen == []


def test_a_paid_provider_is_refused_at_the_cap(
    db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    paid = Model(id="p", provider="groq", basis="paid", sees={"public"}, max_call_usd=0.01)
    monkeypatch.setitem(catalog.ROUTES, "explain", (paid,))
    spend = Fake("spent")

    with pytest.raises(Paused, match="spending limit"):
        gateway(db, spend, Fake("x")).call(ask())
    assert spend.seen == []
    with pytest.raises(Paused, match="spending limit"):
        gateway(db, spend, Fake("x"), cap_usd=1.0, spent_usd=lambda: 0.995).call(ask())
    assert gateway(db, spend, Fake("x"), cap_usd=1.0).call(ask()).text == "spent"


def test_a_groq_account_that_is_no_longer_free_is_refused(db: Database) -> None:
    big = Limits(requests_left=9999, requests_limit=10000, tokens_left=1, tokens_limit=1)
    groq, claude = Fake(Reply(text="one", limits=big), "two"), Fake("backup")
    way = gateway(db, groq, claude)
    way.call(ask())

    assert way.call(ask()).provider == "claude"
    assert len(groq.seen) == 1


def test_a_request_too_long_for_groq_goes_to_claude(db: Database) -> None:
    groq, claude = Fake("g"), Fake("c")
    long = ask()
    long = long.model_copy(update={"messages": [{"role": "user", "content": "word " * 9000}]})

    assert gateway(db, groq, claude).call(long).provider == "claude"
    assert groq.seen == []


def test_an_answer_says_whether_its_model_passed_the_exam(db: Database) -> None:
    passed = {("groq", "openai/gpt-oss-120b", "explain")}
    way = gateway(db, Fake("g"), Fake("c"), qualified=lambda *k: k in passed)

    assert way.call(ask("explain")).qualified is True
    assert way.call(ask("critical")).qualified is False


def test_a_backup_that_failed_the_exam_is_not_used(db: Database) -> None:
    way = gateway(db, Fake(DOWN), Fake("c"), failed=lambda p, *_: p == "claude")

    with pytest.raises(Paused, match="failed the exam"):
        way.call(ask("explain"))


def test_a_wrong_key_is_a_clear_stop_without_retries(db: Database) -> None:
    groq = Fake(ProviderError("bad_key", "invalid api key"))

    with pytest.raises(Paused) as stop:
        gateway(db, groq, Fake(ProviderError("billing", "credits on"))).call(ask())
    assert len(groq.seen) == 1
    assert "invalid api key. Claude Sonnet: credits on" in str(stop.value)


def test_what_no_key_and_no_model_can_do_is_said_for_a_person(db: Database, monkeypatch) -> None:
    monkeypatch.setenv("FINBUZZ_NO_MODELS", "1")
    with pytest.raises(Paused) as stop:
        gateway(db, Groq(""), Claude()).call(ask("explain"))
    said = str(stop.value)
    assert said == f"{NO_KEY}. {LOCKED}"
    with pytest.raises(Paused) as stop:
        gateway(db, Groq("made-up"), Claude()).call(ask("explain"))
    # Both models are locked for the same reason, and it is said once.
    assert str(stop.value) == LOCKED
    for words in ("FINBUZZ", ".env", "GROQ_", "shell", "sonnet"):
        assert words not in said


@pytest.mark.parametrize(
    ("name", "says"),
    [
        ("openai/gpt-oss-120b", "GPT-OSS 120B"), ("qwen/qwen3.8-27b", "Qwen 3.8 27B"),
        ("sonnet", "Claude Sonnet"), ("claude-opus-5-6", "Claude Opus 5.6"),
        ("claude-haiku-5-5-20261001", "Claude Haiku 5.5"), ("another-model", "another-model"),
    ],
)  # fmt: skip
def test_a_model_has_a_name_for_people(name: str, says: str) -> None:
    assert catalog.called(name) == says
