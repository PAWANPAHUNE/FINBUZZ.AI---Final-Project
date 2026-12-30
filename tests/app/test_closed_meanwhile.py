"""A file that its owner closes while a task is at work or waits: from then on no model gets what
was read from it, and what an agent writes down keeps the rule. Made-up statements, scripted
models."""

from __future__ import annotations

import json
import threading

import pytest

from finbuzz import sandbox
from finbuzz.files import kinds
from finbuzz.files import store as files
from finbuzz.harness import approvals
from finbuzz.models.contracts import ProviderError
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities

from .conftest import HOME
from .fake_data import LOCAL_ONLY
from .fakes import Fake
from .gym_help import call, go_on, move, play, use
from .service_help import decide
from .test_base_holds import Nothing
from .test_gym_holds import seen
from .test_pages_work import user_of
from .test_rights_travel import (  # noqa: F401
    TELLING,
    asked_about,
    do,
    market,
    payload,
    upload,
    web,
)

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
AWAY = ProviderError("bad_output", "nothing that could be used")
NOTE = {"text": "The figure to remember is 4321", "kind": "fact"}


def leaks(*models: Fake) -> list[str]:
    return [t for t in TELLING if t in seen(*models)]


def holdings(file: str) -> tuple[str, dict]:
    return use("files.holdings", file=file)


@pytest.mark.parametrize("engine", ["groq", "claude"])
@pytest.mark.parametrize("end", ["closed", "closed and deleted", "stays open"])
def test_a_task_that_goes_on_asks_no_model_with_a_closed_file(
    db, founder, upload, web, engine, end  # noqa: F811
) -> None:  # fmt: skip
    file = upload("model")
    say = move if engine == "claude" else call
    first = Fake(say(holdings(file)), AWAY)
    run = play(db, founder, "How many do I hold?", engine=engine, files=[file], **{engine: first})
    assert run["status"] == "paused" and leaks(first), "it was open, so the model read it"
    if end != "stays open":
        files.set_privacy(web, founder, file, "local")
    if end == "closed and deleted":
        assert files.delete(web, founder, file)
    answer = "You hold them."
    then = Fake(*[move(answer=answer) if engine == "claude" else answer] * 3)
    run = go_on(db, founder, run["id"], **{engine: then})
    assert run["status"] == "done"
    if end == "stays open":
        assert leaks(then)
    else:
        assert not then.seen and "closed since" in run["reason"]


def test_a_file_that_only_a_helper_read_counts_too(db, founder, upload, web, do) -> None:  # noqa: F811
    """The helper reads it from the journal, which holds what came from the file."""
    file = upload("model")
    payload(do("journal.from_file", file=file))
    ask = ("helper", {"agent": "trade-journal", "task": "What is in my journal?"})
    first = Fake(move(ask), move(use("journal.ideas")), move(answer="It is in [r1]."), AWAY)
    run = play(db, founder, "How many do I hold?", claude=first, engine="claude",
               agent="master-orchestrator", effort="deep")  # fmt: skip
    assert run["status"] == "paused" and leaks(first), run["reason"]
    files.set_privacy(web, founder, file, "local")
    then = Fake(*[move(answer="Done.")] * 3)
    run = go_on(db, founder, run["id"], claude=then)
    assert not then.seen and "closed since" in run["reason"]


def _saved_by_an_agent(settings, db, founder, *turns, agent="master-orchestrator") -> dict:
    """A task that wants to remember something. The person says yes."""
    groq = Fake(*(call(t) for t in turns), "Saved.")
    run = play(db, founder, "Remember how many I hold", groq, agent=agent)
    [asked] = _waiting(db, founder)
    decide(settings, db, founder, run)
    assert go_on(db, founder, run["id"], groq=groq)["status"] == "done"
    return asked


def _waiting(db, founder) -> list[dict]:
    with db.space(founder.tenant_id) as conn:
        return approvals.waiting(conn)


def _privacy(db, founder) -> str:
    with db.space(founder.tenant_id) as conn:
        [row] = conn.execute(
            "SELECT DISTINCT m.privacy FROM memories m "
            "JOIN memory_versions v ON v.memory_id = m.id WHERE v.text LIKE '%4321%'"
        ).fetchall()
    return row["privacy"]


@pytest.mark.parametrize("reads", [True, False])
def test_a_note_that_a_model_made_of_an_open_file_stays_with_you(
    settings, db, founder, upload, reads  # noqa: F811
) -> None:  # fmt: skip
    turns = [holdings(upload("model"))] if reads else []
    asked = _saved_by_an_agent(settings, db, founder, *turns, use("memory.save", **NOTE))
    assert ("from a file of yours" in asked["says"]) is reads
    assert _privacy(db, founder) == ("holdings" if reads else "personal")


def test_a_journal_entry_that_a_model_made_of_an_open_file_follows_it(
    settings, db, founder, upload, web, do  # noqa: F811
) -> None:  # fmt: skip
    """The agent reads the idea that came from the file and makes another one of it."""
    file = upload("model")
    payload(do("journal.from_file", file=file))
    idea = use("journal.new_idea", symbol="TCS", statement="As INFY, of which I hold 4321")
    _saved_by_an_agent(settings, db, founder, use("journal.ideas"), idea, agent="trade-journal")
    assert "4321" in asked_about(do, "journal.ideas") + _idea(db, founder, do)
    files.set_privacy(web, founder, file, "local")
    assert "4321" not in asked_about(do, "journal.ideas") + _idea(db, founder, do)


def _idea(db, founder, do) -> str:  # noqa: F811
    with db.space(founder.tenant_id) as conn:
        [row] = conn.execute("SELECT id FROM theses WHERE symbol = 'TCS'").fetchall()
    return asked_about(do, "journal.idea", idea=str(row["id"]))


def test_what_cannot_be_kept_closed_is_said_in_the_question(
    settings, db, founder, upload  # noqa: F811
) -> None:  # fmt: skip
    link = use("memory.link", first="A. Promoter", relation="promoter of", second="Example Mills")
    asked = _saved_by_an_agent(settings, db, founder, holdings(upload("model")), link)
    assert "also when you close the file later" in asked["says"]


CLOSED = {"provider": "nse", "dataset": "prices", "retrieved_at": "2026-01-05T00:00:00Z",
          "licence_id": "nse", "rights": {"ai_process": False}}  # fmt: skip


def test_a_file_that_finbuzz_made_is_never_more_open_than_what_it_rests_on(
    db, founder, upload, web  # noqa: F811
) -> None:  # fmt: skip
    first = upload("model")
    ref = files.source(files.read(db, founder.tenant_id, first).about).model_dump(mode="json")

    def make(*sources: dict) -> str:
        return str(files.save(db, founder, "report.csv", b"a,b\n4321,1\n", made_from=sources).id)

    def privacy(file: str) -> str:
        return files.read(db, founder.tenant_id, file).about.privacy

    shut, mine = make(ref, CLOSED), make(ref)
    with pytest.raises(kinds.Refused, match="made from nse"):
        files.set_privacy(web, founder, shut, "model")
    assert files.set_privacy(web, founder, mine, "model") and privacy(mine) == "model"
    files.set_privacy(web, founder, first, "local")
    assert (privacy(mine), privacy(shut)) == ("local", "local"), "it closes with its file"
    with pytest.raises(kinds.Refused, match="your csv file"):
        files.set_privacy(web, founder, mine, "model")
    files.set_privacy(web, founder, first, "model")
    assert privacy(mine) == "local" and files.set_privacy(web, founder, mine, "model")


def test_a_file_is_not_opened_while_the_one_it_rests_on_closes(
    db, founder, upload, web, monkeypatch  # noqa: F811
) -> None:  # fmt: skip
    first = upload("model")
    ref = files.source(files.read(db, founder.tenant_id, first).about).model_dump(mode="json")
    mine = files.save(db, founder, "report.csv", b"a,b\n4321,1\n", made_from=[ref]).id
    closing = threading.Thread(target=files.set_privacy, args=(web, founder, first, "local"))
    asks = files._closed_in

    def closed_in(conn, file_id):
        found = asks(conn, file_id)
        closing.start()
        closing.join(1.0)
        return found

    monkeypatch.setattr(files, "_closed_in", closed_in)
    files.set_privacy(web, founder, mine, "model")
    closing.join(10)
    assert not closing.is_alive()
    assert files.read(db, founder.tenant_id, mine).about.privacy == "local"


def test_the_files_of_a_backtest_say_what_they_rest_on(db, founder, web) -> None:  # noqa: F811
    from .test_backtest_service import backtested
    from .test_backtest_service import market as prices

    run = backtested(db, founder, data=prices(rights=LOCAL_ONLY))
    assert run["result"]["payload"], run["reason"]
    made = [f for f in files.recent(db, founder.tenant_id) if f.run_id == run["id"]]
    assert len(made) == 3
    for one in made:
        with pytest.raises(kinds.Refused, match="no model may read"):
            files.set_privacy(web, founder, one.id, "model")


def test_the_page_says_why_a_file_stays_here(asha, owner, db, settings) -> None:
    files.use(settings.finbuzz_data_dir)
    me = user_of(owner, "asha@example.com")
    file = files.save(db, me, "report.csv", b"a,b\n1,1\n", made_from=[CLOSED]).id
    reply = asha.post(f"/files/{file}/privacy", data={"wanted": "model"}, headers={"Origin": HOME})
    assert reply.status_code == 409 and "Not opened: this file was made from nse" in reply.text
    program = asha.put(f"/api/files/{file}/privacy", json={"wanted": "model"},
                       headers={"Origin": HOME})  # fmt: skip
    assert program.status_code == 409 and program.json()["detail"].startswith("this file was made")
    kept = asha.put(f"/api/files/{file}/privacy", json={"wanted": "local"},
                    headers={"Origin": HOME})  # fmt: skip
    assert kept.json() == {"ok": True}


def test_a_file_closed_at_the_very_moment_of_saving_closes_the_row(
    db, founder, upload, web, do, monkeypatch  # noqa: F811
) -> None:  # fmt: skip
    """The one who saves asked for the rule, and has not finished when the owner closes the file."""
    file = upload("model")
    closing = threading.Thread(target=files.set_privacy, args=(web, founder, file, "local"))

    def saves(ctx, given):
        ctx.call("files.holdings", file=file)
        with ctx.space() as conn:
            conn.execute(
                "INSERT INTO theses (tenant_id, symbol, market, kind, statement, made_on, "
                "fingerprint) VALUES (%s, 'INFY', 'IN', 'position', 'I hold 4321', "
                "current_date, 'a')",
                (ctx.tenant_id,),
            )  # fmt: skip
            closing.start()
            closing.join(1.0)
        return kit.Answer(headline="Kept.")

    made = kit.Capability(id="t.saves", service="Data & Rulebook", title="It", does="Does it",
                          takes=Nothing, run=saves, writes=True, private=True)  # fmt: skip
    monkeypatch.setitem(all_capabilities(), "t.saves", made)
    payload(do("t.saves"))
    closing.join(10)
    assert not closing.is_alive()
    with db.space(founder.tenant_id) as conn:
        [row] = conn.execute("SELECT made_from FROM theses").fetchall()
    assert [s["rights"]["ai_process"] for s in row["made_from"]] == [False], json.dumps(row)
