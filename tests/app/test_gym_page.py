"""The Gym in the browser: start, watch, answer a question, mark, and look after skills."""

from __future__ import annotations

import pytest

from finbuzz.skills import package

from .fakes import Fake
from .gym_help import LOAN, LOAN_TASK, call, go_on, use
from .test_pages_work import ORIGIN, user_of
from .test_skills import EVIL


@pytest.fixture
def me(owner, asha):
    return user_of(owner, "asha@example.com")


def start(browser, **more) -> str:
    given = {"task": LOAN_TASK, "engine": "groq", "limits": "Only fixed rates\n\n", **more}
    reply = browser.post("/gym", data=given, headers=ORIGIN)
    assert reply.status_code == 303, reply.text
    return reply.headers["location"]


def test_a_task_from_start_to_mark(asha, me, db) -> None:
    first = asha.get("/gym").text
    assert "at most 2 model calls" in first and "up to 3 helpers" in first
    where = start(asha)
    assert "data-open" in asha.get(where).text
    groq = Fake(call(use("sums.loan", **LOAN)), "It is <b>₹43,391.16</b> [r1].")
    go_on(db, me, where.rsplit("/", 1)[1], groq)
    page = asha.get(where).text

    assert "&lt;b&gt;₹43,391.16&lt;/b&gt;" in page and "sums.loan" in page
    assert "Only fixed rates" in str(groq.seen[0][1].messages)
    assert "1 answer(s) wait" in asha.get("/gym").text
    reply = asha.post(f"{where}/mark", data={"good": "no", "right": "43,000"}, headers=ORIGIN)
    assert reply.status_code == 303
    assert "Right is: 43,000" in asha.get(where).text
    assert "Every answer has a mark" in asha.get("/gym/marks").text


def test_a_question_is_answered_on_the_page_of_the_task(asha, me, db) -> None:
    where = start(asha, task="Remember that long loans cost more")
    note = {"text": "Long loans cost more", "kind": "lesson"}
    groq = Fake(call(use("memory.save", **note)), "It is saved.")
    assert go_on(db, me, where.rsplit("/", 1)[1], groq)["status"] == "paused"
    page = asha.get(where).text
    assert "Long loans cost more" in page and "Yes, do exactly this" in page


def test_bad_values_come_back_with_what_you_typed(asha) -> None:
    reply = asha.post("/gym", data={"task": "x", "effort": "huge"}, headers=ORIGIN)
    assert reply.status_code == 422 and "effort" in reply.text
    assert (
        asha.post("/api/gym", json={"task": "ok task", "agent": "no"}, headers=ORIGIN).status_code
        == 422
    )


def test_nobody_else_sees_or_marks_it(asha, ravi, me, db) -> None:
    where = start(asha)
    go_on(db, me, where.rsplit("/", 1)[1], Fake("No figures."))
    assert ravi.get(where).status_code == 404
    assert ravi.post(f"{where}/mark", data={"good": "yes"}, headers=ORIGIN).status_code == 409
    assert asha.post(f"{where}/mark", data={"good": "yes"}).status_code == 403, "own pages only"


def test_a_skill_from_a_file_to_release_and_back(asha, ravi) -> None:
    made = package.Package(
        "pick-well", f"---\nname: pick-well\ndescription: Picks\n---\n{EVIL}<script>x</script>", {}
    )
    sent = {"package": ("pick-well.skill", package.write(made))}
    reply = asha.post("/skills", files=sent, headers=ORIGIN)
    assert reply.headers["location"] == "/skills/pick-well", reply.text
    page = asha.get("/skills/pick-well").text
    assert "gives orders to the model" in page and "<script>x" not in page
    mark = page.split('name="mark" value="')[1].split('"')[0]

    def post(where, **data):
        return asha.post(f"/skills/pick-well/{where}", data=data, headers=ORIGIN).status_code

    assert post(1, answer="release", mark="other") == 409
    assert post(1, answer="release", mark=mark) == 303
    assert "pick-well" in asha.get("/skills").text.split("All that can be used")[1]
    assert ravi.get("/skills/pick-well").status_code == 404
    assert post("undo") == 303 and post("undo") == 409


def test_a_bad_file_and_the_originals(asha) -> None:
    reply = asha.post("/skills", files={"package": ("a.skill", b"no")}, headers=ORIGIN)
    assert reply.status_code == 422 and "not taken in" in reply.text
    assert "What is changed for India" in asha.get("/skills/position-sizer").text
    assert asha.get("/skills/no-such").status_code == 404


def test_signed_out_there_is_nothing(client) -> None:
    for where in ("/gym", "/gym/marks", "/skills", "/skills/position-sizer"):
        assert client.get(where).status_code in (303, 401)
    assert client.get("/api/gym/agents").status_code == 401
