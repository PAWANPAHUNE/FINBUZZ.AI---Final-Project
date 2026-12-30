"""A question from start to finish, with a scripted model and the real database."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

import psycopg

from finbuzz.core.config import Settings
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.harness import runs
from finbuzz.harness.ask import to_correct
from finbuzz.harness.engine import advance
from finbuzz.models.contracts import ProviderError, Reply, ToolCall

from .conftest import member
from .fakes import Fake

DOWN = ProviderError("busy", "down")


def use(expression: str, number: int = 1) -> Reply:
    call = ToolCall(
        id=f"c{number}", name="calculate", arguments=json.dumps({"expression": expression})
    )
    return Reply(tool_calls=(call,))


def go(db: Database, user: User, question: str, groq: Fake, claude: Fake, **more) -> dict:
    run_id = runs.ask(db, user, question, **more)
    return again(db, user, run_id, groq, claude)


def again(db: Database, user: User, run_id: UUID, groq: Fake, claude: Fake) -> dict:
    providers = {"groq": groq, "claude": claude}
    advance(db, user.tenant_id, run_id, providers, sleep=lambda _: None)
    return runs.read(db, user, run_id)


def test_an_answer_uses_a_tool_and_shows_its_proof(db: Database, founder: User) -> None:
    groq = Fake(use("0.175 * 84200"), "17.5% of 84,200 is 14,735.")

    run = go(db, founder, "What is 17.5% of 84,200?", groq, Fake("no"))

    assert run["status"] == "done"
    assert run["result"]["payload"]["text"] == "17.5% of 84,200 is 14,735."
    assert run["result"]["payload"]["removed"] == 0
    assert [s["kind"] for s in run["steps"]] == ["model", "tool", "model", "check"]
    assert run["steps"][0]["provider"] == "groq"


def test_an_invented_number_is_repaired_or_taken_out(db: Database, founder: User) -> None:
    fixed = go(
        db,
        founder,
        "What is 2% of 500?",
        Fake("It is 11.", use("0.02*500"), "It is 10."),
        Fake("no"),
    )
    assert fixed["result"]["payload"]["text"] == "It is 10."

    stubborn = Fake("The P/E is 24.5.")
    run = go(db, founder, "Explain the P/E of a company", stubborn, Fake("no"))
    assert "24.5" not in run["result"]["payload"]["text"]
    assert run["result"]["payload"]["removed"] == 1
    assert len(stubborn.seen) == 3, "one try and two repairs, then it stops"


def test_a_number_the_model_made_up_for_a_sum_is_named_as_its_assumption(
    db: Database, founder: User
) -> None:
    groq = Fake(use("10000 * 1.1"), "₹10,000 at 10% becomes ₹11,000.")

    payload = go(db, founder, "Explain interest", groq, Fake("no"))["result"]["payload"]

    assert payload["assumed"] == ["10000", "1.1"]


def test_a_correction_names_each_number_once() -> None:
    [_, asked] = to_correct("9% and 9% and 8%", ["9%", "9%", "8%"])

    assert "no proof: 9%, 8%." in asked["content"]


def test_a_correction_without_tools_does_not_send_the_model_to_a_tool() -> None:
    [_, asked] = to_correct("It is 9%.", ["9%"], tools=False)

    assert "calculate" not in asked["content"]
    assert "Use only the numbers you were given" in asked["content"]


def test_a_judgement_goes_to_claude_and_never_to_groq(db: Database, founder: User) -> None:
    groq, claude = Fake("weak"), Fake("I would not. The strongest case for it is growth.")

    run = go(db, founder, "Should I buy Reliance?", groq, claude, depth="quick")

    assert groq.seen == []
    assert run["result"]["output_class"] == "security_opinion"


def test_groq_giving_an_opinion_is_replaced_by_claude(db: Database, founder: User) -> None:
    groq, claude = Fake("Reliance is undervalued. Buy it."), Fake("There is no data to judge it.")

    run = go(db, founder, "Tell me about Reliance", groq, claude)

    assert run["result"]["payload"]["text"] == "There is no data to judge it."
    assert run["steps"][-2]["provider"] == "claude"


def test_an_opinion_is_kept_from_other_people(
    db: Database, founder: User, settings: Settings, owner: psycopg.Connection
) -> None:
    guest = member(settings, owner, "guest@example.com")

    run = go(db, guest, "Should I buy Reliance?", Fake("x"), Fake("Yes, buy Reliance."))

    assert run["result"]["status"] == "blocked_policy"
    assert run["result"]["payload"] is None
    assert "Yes, buy" not in json.dumps(run, default=str)
    assert runs.read(db, founder, run["id"]) is None


def test_a_critical_question_pauses_then_goes_on_without_repeating_work(
    db: Database, founder: User, owner: psycopg.Connection
) -> None:
    groq = Fake(use("1000 * 3"), "Reliance is undervalued, buy it.")
    question = "What is 1000 * 3 and how does it relate to Reliance"
    paused = go(db, founder, question, groq, Fake(DOWN))

    assert paused["status"] == "paused"
    assert paused["reason_code"] == "provider:busy"
    assert paused["resume_at"] > datetime.now(UTC)
    before = [s["id"] for s in paused["steps"] if s["kind"] != "failure"]

    owner.execute("TRUNCATE provider_state")  # The minute of rest has passed.
    done = again(
        db, founder, paused["id"], Fake(AssertionError()), Fake("3,000. I have no data on it.")
    )
    assert done["status"] == "done", done["reason"]
    assert [s["id"] for s in done["steps"] if s["kind"] != "failure"][: len(before)] == before


def test_a_loop_stops_when_nothing_new_happens(db: Database, founder: User) -> None:
    def stuck(request):
        return use("1+1") if request.tools else Reply(text="It is 2.")

    groq = Fake(stuck)

    run = go(db, founder, "What is 1+1?", groq, Fake("no"))

    assert run["result"]["payload"]["text"] == "It is 2."
    assert len(groq.seen) == 3


def test_a_tool_with_wrong_values_tells_the_model_and_does_nothing(
    db: Database, founder: User
) -> None:
    bad = Reply(tool_calls=(ToolCall(id="1", name="calculate", arguments="{}"),
                            ToolCall(id="2", name="place_order", arguments="{}")))  # fmt: skip
    groq = Fake(bad, "I could not work it out.")

    run = go(db, founder, "What is that?", groq, Fake("no"))

    errors = [s["response"]["error"] for s in run["steps"] if s["kind"] == "tool"]
    assert len(errors) == 2 and "no tool" in errors[1]
    assert run["status"] == "done"


def test_a_cancelled_run_asks_no_model(
    db: Database, founder: User, owner: psycopg.Connection
) -> None:
    run_id = runs.ask(db, founder, "What is 2+2?")
    owner.execute("UPDATE runs SET status = 'cancelled' WHERE id = %s", (run_id,))
    groq = Fake("4")

    assert again(db, founder, run_id, groq, Fake("no"))["status"] == "cancelled"
    assert groq.seen == []


def test_a_fault_of_ours_is_reported_and_never_looks_like_an_answer(
    db: Database, founder: User
) -> None:
    run = go(db, founder, "What is 2+2?", Fake(ValueError("secret detail")), Fake("no"))

    assert (run["status"], run["result"]) == ("failed", None)
    assert "secret detail" not in run["reason"]


def test_missing_original_skills_are_named_and_not_a_blind_failure(
    db: Database, founder: User, monkeypatch, tmp_path
) -> None:
    from finbuzz.upstream import source

    source._index.cache_clear()
    monkeypatch.setattr(source, "HOME", tmp_path / "gone")
    run_id = runs.ask(db, founder, "Anything")

    ended = advance(db, founder.tenant_id, run_id, {}, work=lambda run: source._index())

    row = runs.read(db, founder, run_id)
    assert ended == row["status"] == "failed" and row["reason_code"] == "no_original"
    assert "upstream/claude-trading-skills" in row["reason"] and str(tmp_path) not in row["reason"]


def test_the_answer_can_be_repeated_from_the_record(db: Database, founder: User) -> None:
    groq = Fake(use("0.175 * 84200"), "It is 14,735 and the P/E is 9.9.")
    run = go(db, founder, "What is 17.5% of 84,200?", groq, Fake("no"))

    repeated = runs.replay(run)

    assert repeated == {"same": True, "differences": []}
    changed = {**run, "steps": [dict(s) for s in run["steps"]]}
    changed["steps"][1]["response"] = {"result": "1"}
    assert runs.replay(changed)["same"] is False


def test_the_prompt_of_an_old_run_can_still_be_read(db: Database, founder: User) -> None:
    run = go(db, founder, "What is 2+2?", Fake("It is 4."), Fake("no"))
    step = run["steps"][0]

    with db.space(founder.tenant_id) as conn:
        text = conn.execute(
            "SELECT text FROM prompts WHERE name = %s AND digest = %s",
            (step["prompt_name"], step["prompt_digest"]),
        ).fetchone()["text"]
    assert text == step["request"]["system"]


def test_a_key_in_a_question_is_not_stored(db: Database, founder: User) -> None:
    key = "gsk_" + "a1B2" * 12
    run = go(db, founder, f"Is {key} safe?", Fake("No."), Fake("no"))

    assert key not in json.dumps(run, default=str)


def test_turning_a_share_into_a_percent_is_not_an_assumed_number(
    db: Database, founder: User
) -> None:
    groq = Fake(use("round((752 / 640 - 1) * 100, 1)"), "It rose 17.5%.")

    run = go(db, founder, "What is the rise from 640 to 752 in percent?", groq, Fake("no"))

    assert run["result"]["payload"]["assumed"] == []


def test_a_provider_that_stays_down_is_not_tried_for_ever(
    db: Database, founder: User, owner: psycopg.Connection
) -> None:
    claude = Fake(DOWN)
    run = go(db, founder, "Should I buy Reliance?", Fake("no"), claude)
    for _ in range(5):
        if run["resume_at"] is None:
            break
        owner.execute("TRUNCATE provider_state")
        run = again(db, founder, run["id"], Fake("no"), claude)

    assert run["status"] == "paused" and run["resume_at"] is None
    assert "Go on now" in run["reason"]
    assert len(claude.seen) <= 9


def test_the_page_says_when_it_waits_for_a_free_limit(db: Database, founder: User) -> None:
    seen = []
    soon = ProviderError("limit", "too many", until=datetime.now(UTC) + timedelta(seconds=5))
    run_id = runs.ask(db, founder, "What is a bond?")

    def look(_: float) -> None:
        seen.append(runs.read(db, founder, run_id)["progress"])

    advance(
        db, founder.tenant_id, run_id, {"groq": Fake(soon, "A loan."), "claude": Fake("no")},
        sleep=look,
    )  # fmt: skip

    assert seen == ["Waiting for the free limit of openai/gpt-oss-120b"]


HOME_LOAN = "Home loan 50 lakh, 8.5%, 20 years: payment and total interest?"
TOTAL_PAID = "5000000*(8.5/1200)*(1+8.5/1200)**240/((1+8.5/1200)**240-1)*240"


def test_a_total_paid_that_is_called_interest_is_sent_back(db: Database, founder: User) -> None:
    interest = use(f"{TOTAL_PAID}-5000000", 2)
    groq = Fake(
        use(TOTAL_PAID), "Total interest ₹1,04,13,879.", interest, "Total interest ₹54,13,879."
    )

    fixed = go(db, founder, HOME_LOAN, groq, Fake("no"))

    assert fixed["result"]["payload"]["text"] == "Total interest ₹54,13,879."
    assert "not the total interest" in groq.seen[2][1].messages[-1]["content"]

    stubborn = Fake(use(TOTAL_PAID), "Total interest ₹1,04,13,879.")
    kept = go(db, founder, HOME_LOAN, stubborn, Fake("no"))["result"]["payload"]
    assert "1,04,13,879" not in kept["text"] and kept["removed"] == 1
