"""What an agent can say about a result that it may not see, and who is asked for a ready task."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from finbuzz.gym import missions, results, talk, work
from finbuzz.gym import run as gym
from finbuzz.harness.ask import wants_judgement
from finbuzz.models.catalog import CLAUDE_STRONG
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities
from finbuzz.web import after
from finbuzz.web.tour import features

from .fake_data import LOCAL_ONLY, FakeData
from .fakes import Fake
from .gym_help import call, go_on, held, play, text, use
from .test_base_holds import Nothing

RISK = kit.Table(
    title="Where the risk comes from", columns=["Symbol", "Share of the risk"],
    units=["", "%"], rows=[["HDFCBANK", 18.28], ["LT", 14.73], ["ITC", 9.0], ["INFY", 4.0]],
)  # fmt: skip
NONE = RISK.model_copy(update={"rows": []})


def answer_with(table: kit.Table, value: float) -> kit.Answer:
    return kit.Answer(
        headline=f"The worst day took {value}.", tables=[table],
        facts=[kit.Fact(label="Worst day", value=value, unit="INR")],
    )  # fmt: skip


@pytest.fixture
def service(monkeypatch):
    """A service whose answer rests on prices that no model may see."""
    made = {"answer": answer_with(RISK, 5412.89)}

    def run(ctx: kit.Context, given) -> kit.Answer:
        ctx.data.bars("INFY", start=date.today() - timedelta(60))
        return made["answer"]

    about = {"service": "Data & Rulebook", "title": "Risk", "does": "Does it"}
    held_ = kit.Capability(id="test.risk", takes=Nothing, run=run, **about)
    monkeypatch.setitem(all_capabilities(), "test.risk", held_)
    return made


def go(db, user, *turns, last="Done.") -> tuple[dict, str]:
    data = FakeData(rights=LOCAL_ONLY)
    data.share("INFY", start=date.today() - timedelta(60), closes=[1500.0] * 30)
    model = Fake(*(call(*t) for t in turns), *[last] * 3)
    run = play(db, user, "Look at my risk", groq=model, data=data, agent="master-orchestrator")
    assert run["status"] == "done", run["reason"]
    return run, json.dumps([r.messages for _, r in model.seen], ensure_ascii=False)


ASK = use("test.risk", x=1)


def places(run: dict) -> dict[str, str]:
    [told] = [s["response"]["told"] for s in run["steps"] if s["name"] == "use"]
    return {line.split("}} ", 1)[1]: line.split(" ", 1)[0] for line in told["facts"]}


def test_the_answer_names_what_the_model_could_not_see(db, founder, service) -> None:
    said = "{{r1.1}} Most of the risk: {{r1.2}}"
    run, sent = go(db, founder, [ASK], last=said)

    assert "The worst day took 5412.89." in text(run)
    assert "HDFCBANK: share of the risk 18.28%; LT: share of the risk 14.73%" in text(run)
    assert "INFY" not in text(run), "three rows are enough"
    assert "HDFCBANK" not in sent and "18.28" not in sent and "5412" not in sent


def test_a_model_cannot_tell_a_full_table_from_an_empty_one(db, founder, service) -> None:
    first, _ = go(db, founder, [ASK])
    service["answer"] = answer_with(NONE, 7.5)
    second, _ = go(db, founder, [ASK], last="Most of the risk: {{r1.2}}.")

    assert places(first) == places(second)
    assert text(second) == "Most of the risk: nothing in “Where the risk comes from”."


def test_the_page_shows_each_figure_once(db, founder, service) -> None:
    run, _ = go(db, founder, [ASK])
    [part] = held(run)["parts"]
    assert [f["label"] for f in part["facts"]] == ["Worst day"] and part["tables"]


def test_the_places_of_an_old_result_can_be_read_again(db, founder, service) -> None:
    run, _ = go(db, founder, [ASK], [("open", {"name": "r1"})])
    [again] = [s["response"]["told"] for s in run["steps"] if s["name"] == "open"]
    assert "error" not in again and again["facts"] == [
        f"{slot} {what}" for what, slot in places(run).items()
    ]


@pytest.mark.parametrize("wanted", [
    ("calculate", {"expression": "{{r1.2}} + 1"}), use("test.risk", x="{{r1.2}}"),
])  # fmt: skip
def test_rows_go_only_into_the_answer(db, founder, service, wanted) -> None:
    run, sent = go(db, founder, [ASK], [wanted])
    last = [s for s in run["steps"] if s["kind"] == "tool"][-1]["response"]["told"]
    assert "only for your answer" in last["error"] and "HDFCBANK" not in sent


def test_one_page_on_older_work_keeps_the_sentence_of_each_result(db, founder, service) -> None:
    found = answer_with(RISK, 5412.89)
    facts = [*found.facts, *results.in_words(found)]
    kept = {
        "ref": "r1", "title": "Risk", "open": False, "own_facts": 1,
        "answer": found.model_copy(update={"facts": facts}).model_dump(mode="json"),
    }  # fmt: skip
    line = talk._line(kept)
    assert "it says {{r1.1}}" in line.what and "5412" not in line.what
    assert facts[1].value == found.headline


def test_a_row_reads_like_a_sentence_and_not_like_code() -> None:
    marks = kit.Table(
        title="Against your marks", columns=["Mark", "State", "Known part", "PE"],
        units=["", "", "%", ""], rows=[["Largest holding", "not_known", 16.25, None]],
    )  # fmt: skip
    said = results.in_words(answer_with(marks, 1))[1].value
    assert said == "Largest holding: state not known, known part 16.25%"
    marks = marks.model_copy(update={"rows": [["", "broken", None, 20]]})
    assert results.in_words(answer_with(marks, 1))[1].value == "State broken, PE 20"


def test_a_table_of_headlines_has_no_place() -> None:
    news = RISK.model_copy(update={"title": "News", "told": True})
    assert not any("News" in f.label for f in results.in_words(answer_with(news, 1)))


# Who is asked


def test_no_job_that_stands_ready_after_an_answer_is_taken_for_a_wish_for_advice() -> None:
    for feature in features():
        task = after.task_shown(feature.agent_task)["example"]
        assert not wants_judgement(task), feature.key


def test_no_ready_job_is_taken_for_a_wish_for_advice() -> None:
    for mission in missions.all_missions().values():
        task, limits = missions.fill(mission, {b.name: b.value for b in mission.asks_for})
        kind = work.kind_for(work.Order(task, mission.role, mission.effort, limits=tuple(limits)))
        assert CLAUDE_STRONG not in kind.models, mission.id


def test_words_of_two_sentences_are_not_read_as_one_wish() -> None:
    task = "Say what I should watch. Describe; do not tell me to buy or sell."
    assert not wants_judgement(task)
    assert work.kind_for(work.Order(task, "portfolio-management", engine="groq")) is work.GROQ


@pytest.mark.parametrize("task", [
    "Look at INFY. Should I buy it?", "Read my holdings.\nWhich share is the best",
    "How much of Rs. 50,000 should go into ITC?", "Do not tell me to sell. Is ITC worth holding?",
])  # fmt: skip
def test_a_wish_for_advice_is_still_found_in_a_long_task(task) -> None:
    assert wants_judgement(task)


# A ready job is done as a whole


def job(db, user, *turns, name="my-trades") -> dict:
    mission = missions.all_missions()[name]
    task, _ = missions.fill(mission, {})
    run_id = gym.start(
        db, user, {"task": task, "agent": mission.role, "engine": "groq"}, mission=name
    )
    run = go_on(db, user, run_id, Fake(*turns))
    assert run["status"] == "done", run["reason"]
    return run


def looked(run: dict) -> list[dict]:
    return [s["response"] for s in run["steps"] if s["name"] == work.WHOLE]


def test_an_answer_that_skipped_half_of_the_job_is_sent_back_once(db, founder) -> None:
    run = job(db, founder, call(use("risk.rules")), "Early.", call(use("journal.ideas")), "Whole.")
    [check] = looked(run)
    assert "Your trading rules" not in check["why"] and "Your trade ideas" in check["why"]
    assert text(run) == "Whole."


def test_a_job_that_used_every_service_is_not_sent_back(db, founder) -> None:
    wanted = [use(s.id) for s in missions.all_missions()["my-trades"].services]
    run = job(db, founder, call(*wanted[:3]), call(*wanted[3:]), "Whole.")
    assert [c["missing"] for c in looked(run)] == [[]] and text(run) == "Whole."


def test_a_ready_job_brings_the_input_fields_of_its_services(db, founder) -> None:
    mission = missions.all_missions()["my-trades"]
    task, _ = missions.fill(mission, {})
    given = {"task": task, "agent": mission.role, "engine": "groq", "effort": "quick"}
    groq = Fake("Done.")
    go_on(db, founder, gym.start(db, founder, given, mission=mission.id), groq)
    said = groq.seen[0][1].messages[0]["content"]
    assert all(f'"service": "{s.id}"' in said for s in mission.services)
    assert talk.FOR_THE_JOB in said


def test_a_task_of_your_own_words_has_no_list_to_go_through(db, founder) -> None:
    run = play(db, founder, "Say hello", groq=Fake("Hello."))
    assert not looked(run)


def test_a_field_that_a_model_left_empty_counts_as_not_given(db, founder) -> None:
    ask = use("journal.results", start="", end="", market="IN")
    run = play(db, founder, "How did I trade?", groq=Fake(call(ask), "Done."),
               agent="performance-coach")  # fmt: skip
    [told] = [s["response"]["told"] for s in run["steps"] if s["name"] == "use"]
    assert "Input should be" not in told.get("error", "")


def test_your_own_words_bring_the_fields_of_every_service_that_fits(db, founder) -> None:
    groq = Fake("Done.")
    task = "What is the monthly payment of my loan, and what does a monthly investment grow to?"
    play(db, founder, task, groq=groq, agent="master-orchestrator")
    said = groq.seen[0][1].messages[0]["content"]
    assert '"service": "sums.loan"' in said and '"service": "sums.sip"' in said
    assert talk.FIELDS in said and talk.FOR_THE_JOB not in said


def test_an_agent_knows_what_it_may_save_and_that_finbuzz_asks_for_the_yes(db, founder) -> None:
    lead, other = Fake("Done."), Fake("Done.")
    task = "Save my goal as a note, but ask me first."
    play(db, founder, task, groq=lead, agent="master-orchestrator")
    play(db, founder, task, groq=other, agent="backtesting")
    assert talk.WITH_A_YES.format("memory.save, memory.link") in seen(lead)
    assert talk.WITH_A_YES[:20] not in seen(other)


def seen(model: Fake) -> str:
    return model.seen[0][1].messages[0]["content"]
