"""Saving strategies, their versions, and the way from a saved name to a backtest."""

from __future__ import annotations

import html
import re

import pytest

from finbuzz.agents import profiles
from finbuzz.quant import spec, store
from finbuzz.services.registry import get
from finbuzz.services.strategy import shown

from .conftest import member
from .fakes import Fake
from .form_help import open_form
from .quant_help import rules_of
from .service_help import decide, go_on, run_capability
from .test_backtest_service import END, RULES, START, fact, market
from .test_pages_work import user_of
from .test_strategy_words import FIRST, asked, reply, told

NAME = "Average and RSI"
TEXT = shown.as_text(RULES)
LONGER = TEXT.replace("sma(close, 50)", "sma(close, 60)", 1)


def saved(db, user, text: str = TEXT, name: str = NAME, **more) -> dict:
    return run_capability(db, user, "strategy.save", {"name": name, "strategy": text, **more})


def shown_one(db, user, name: str = NAME, **more) -> dict:
    return told(run_capability(db, user, "strategy.show", {"name": name, **more}))


def listed(db, user) -> dict:
    return told(run_capability(db, user, "strategy.list", {}))["data"]


def table(seen: dict, title: str) -> list[list]:
    return next(t["rows"] for t in seen["tables"] if t["title"] == title)


def rows(db, user, name: str) -> int:
    with db.space(user.tenant_id) as conn:
        return conn.execute(f"SELECT count(*) AS n FROM {name}").fetchone()["n"]


# A person's way through it


def test_from_words_to_two_versions_and_the_one_line_that_differs(db, founder) -> None:
    text = told(asked(db, founder, reply())[0])["data"]["strategy"]
    first = told(saved(db, founder, text))
    assert first["headline"] == f"{NAME} is saved as version 1."
    changed = text.replace("after_days: 20", "after_days: 30")
    second = told(saved(db, founder, changed, note="Give it more time"))
    assert second["headline"] == f"{NAME} is saved as version 2. 1 line changed from version 1."
    assert table(second, "What changed") == [["exit.after_days", "20", "30"]]

    [one] = listed(db, founder)["strategies"]
    assert (one["name"], one["version"]) == (NAME, 2)
    seen = shown_one(db, founder, NAME.upper())
    # The model's rules are the model's until a person changes a line.
    assert [(r[0], r[2], r[4]) for r in table(seen, "All versions")] == [
        (2, "you", "Give it more time"), (1, "from words, by a model", ""),
    ]  # fmt: skip
    assert "exit.after_days: 20 became 30" in str(table(seen, "All versions"))
    assert "Sells 30 days after the purchase." in seen["data"]["says"]
    old = shown_one(db, founder, version=1)
    assert spec.digest(spec.read(old["data"]["strategy"])) == spec.digest(spec.read(text))
    assert "uses version 2" in " ".join(old["notes"])
    with db.space(founder.tenant_id) as conn:
        v1, v2 = store.versions(conn, NAME)
    assert v2["parent_id"] == v1["id"] and v1["parent_id"] is None


def test_the_saved_name_goes_straight_into_the_backtest(db, founder) -> None:
    saved(db, founder)
    newest = told(saved(db, founder, LONGER))["data"]
    given = {"strategy": NAME.lower(), "start": START, "end": END, "cash": 1_000_000}
    run = run_capability(db, founder, "backtest.run", given, data=market())
    made = told(run)["data"]
    assert (made["name"], made["version"]) == (NAME, 2)
    assert made["version_id"] == newest["version_id"]
    assert table(told(run), "The rules that were tested") == [[s] for s in newest["says"]]
    assert fact(run, "Saved as") == f"{NAME}, version 2"
    # The test found the version that was there and added none.
    assert rows(db, founder, "strategy_versions") == 2 and rows(db, founder, "strategies") == 1


def test_the_shown_text_goes_into_the_backtest_as_it_is(db, founder) -> None:
    text = told(asked(db, founder, reply())[0])["data"]["strategy"]
    given = {"strategy": text, "start": START, "end": END, "cash": 1_000_000}
    tested = told(run_capability(db, founder, "backtest.run", given, data=market()))["data"]
    # The test saved it under its title. A name of its own later has the same rules and its days.
    mine = told(saved(db, founder, text))["data"]
    assert mine["is_new"] and mine["version"] == 1
    again = run_capability(
        db, founder, "backtest.run", given | {"strategy": NAME}, data=market()
    )  # fmt: skip
    made = told(again)["data"]
    assert made["held_back"] == tested["held_back"]
    assert made["name"] == tested["name"] != NAME and "days that are held back" in str(again)


def test_the_same_rules_again_save_nothing_and_say_which_is_used(db, founder) -> None:
    saved(db, founder)
    again = told(saved(db, founder, note="A second note"))
    assert "Nothing new was saved" in again["headline"] and not again["data"]["is_new"]
    assert "note was not saved" in " ".join(again["notes"])
    saved(db, founder, LONGER)
    back = told(saved(db, founder))
    assert "already version 1" in back["headline"]
    assert "a test by name uses the newest" in back["headline"]
    assert rows(db, founder, "strategy_versions") == 2


def test_a_run_that_starts_again_saves_once_and_says_the_same(db, founder, owner) -> None:
    run = saved(db, founder)
    # The computer stopped after the version was saved and before the step was.
    owner.execute("DELETE FROM run_steps WHERE run_id = %s", (run["id"],))
    owner.execute("UPDATE runs SET status = 'queued', result = NULL WHERE id = %s", (run["id"],))
    again = go_on(db, founder, run["id"])
    assert told(again)["headline"] == told(run)["headline"]
    assert rows(db, founder, "strategy_versions") == 1


# What must not happen


def test_nobody_else_sees_a_strategy(db, founder, settings, owner) -> None:
    ravi = member(settings, owner, "ravi@example.com")
    saved(db, founder)
    assert listed(db, ravi)["strategies"] == []
    for name in ("show", "drop", "export"):
        run = run_capability(db, ravi, f"strategy.{name}", {"name": NAME})
        assert run["result"]["payload"] is None, name
    assert told(saved(db, ravi, LONGER))["data"]["version"] == 1
    assert [v["version"] for v in shown_one(db, founder)["data"]["versions"]] == [1]


@pytest.mark.parametrize(
    "name",
    ["9876543210", "Plan 98765 43210", "me@home", "{half", "Plan\u202e gnihton", "a\u200bb", " "],
)  # fmt: skip
def test_a_name_that_is_no_label_is_refused(db, founder, name) -> None:
    try:
        run = saved(db, founder, name=name)
    except ValueError:  # Refused while the form is open.
        assert not name.strip()
    else:
        assert run["result"]["payload"] is None and run["result"]["reason_code"] == "bad_name"
    assert rows(db, founder, "strategies") == 0


def test_the_title_in_the_file_is_a_label_too(db, founder) -> None:
    text = TEXT.replace("Above the average", "Ask 9876543210")
    assert "the title in the file" in saved(db, founder, text)["reason"]
    assert rows(db, founder, "strategies") == 0


def test_another_strategy_under_the_same_name_needs_a_yes(db, founder, settings) -> None:
    saved(db, founder)
    other = shown.as_text(rules_of())
    run = saved(db, founder, other)
    assert run["status"] == "paused" and rows(db, founder, "strategy_versions") == 1
    decide(settings, db, founder, run, yes=False)
    run = go_on(db, founder, run["id"])
    assert "you said no" in run["reason"] and rows(db, founder, "strategy_versions") == 1

    run = saved(db, founder, other)
    decide(settings, db, founder, run)
    run = go_on(db, founder, run["id"])
    assert told(run)["data"]["version"] == 2


def test_a_save_that_waited_does_not_claim_what_another_one_saved(db, founder, settings) -> None:
    saved(db, founder)
    other = shown.as_text(rules_of())
    waits = saved(db, founder, other, note="My reason")
    quicker = saved(db, founder, other)
    decide(settings, db, founder, quicker)
    assert told(go_on(db, founder, quicker["id"]))["data"]["is_new"]
    decide(settings, db, founder, waits)
    seen = told(go_on(db, founder, waits["id"]))
    assert "Nothing new was saved" in seen["headline"] and not seen["data"]["is_new"]
    assert "note was not saved" in " ".join(seen["notes"])


def test_a_dropped_strategy_leaves_the_list_and_loses_nothing(db, founder) -> None:
    saved(db, founder)
    done = told(run_capability(db, founder, "strategy.drop", {"name": NAME}))
    assert "off your list" in done["headline"]
    assert listed(db, founder) == {"strategies": [], "dropped": [NAME]}
    assert shown_one(db, founder)["data"]["is_gone"]
    back = told(saved(db, founder, LONGER))
    assert back["data"]["version"] == 2 and "had been dropped" in " ".join(back["notes"])
    assert len(listed(db, founder)["strategies"]) == 1
    run = run_capability(db, founder, "strategy.drop", {"name": "Never saved"})
    assert "you have no strategy called Never saved" in run["reason"]


def test_a_version_that_is_not_there_is_named(db, founder) -> None:
    saved(db, founder)
    run = run_capability(db, founder, "strategy.show", {"name": NAME, "version": 7})
    assert run["reason"] == f"{NAME} has 1 version, and no version 7"


# Agents


def test_an_agent_may_write_and_check_but_never_save(db) -> None:
    writes = ["save", "drop", "import"]
    for made in profiles.all_profiles().values():
        assert not [n for n in writes if made.may_use(get(f"strategy.{n}"))], made.id
    designer = profiles.get("strategy-designer")
    assert all(designer.may_use(get(n)) for n in
               ("strategy.from_words", "strategy.check", "backtest.run"))  # fmt: skip


# The same way through the pages of the app


def _table(page: str, title: str) -> list[list[str]]:
    """The rows of one table as a person reads or copies them: spaces run together."""
    part = page.split(f"<h2>{title}</h2>", 1)[1].split("</table>", 1)[0]
    return [
        [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", cell)).split())
         for cell in re.findall(r"<td.*?>(.*?)</td>", row, re.DOTALL)]
        for row in part.split("<tr")[2:]
    ]  # fmt: skip


def test_a_person_goes_from_words_to_two_versions_and_a_file_in_the_app(asha, owner, db) -> None:
    me = user_of(owner, "asha@example.com")

    def page(form: str, /, *script, **typed: str) -> str:
        sent = open_form(asha, form).send(asha, typed)
        assert sent.status_code == 303, sent.text
        where = sent.headers["location"]
        go_on(db, me, where.rsplit("/", 1)[1], groq=Fake(*script))
        return asha.get(where).text

    # 1. The words become sentences, a file and what was assumed.
    seen = page("strategy.from_words", reply(), words=FIRST["words"])
    assert ["Sells 20 days after the purchase."] in _table(seen, "The rules in words")
    assumed = str(_table(seen, "Assumed, because your words do not say it"))
    assert "5 basis points" in assumed
    assert "At most 5% of a day's volume" in assumed
    copied = "\n".join(row[0] for row in _table(seen, "The rules as a file, to copy and change"))

    # 2. One changed line changes its sentence.
    longer = copied.replace("after_days: 20", "after_days: 30")
    assert longer != copied
    looked = page("strategy.check", strategy=longer)
    assert ["Sells 30 days after the purchase."] in _table(looked, "The rules in words")

    # 3. Two versions and the line that differs.
    page("strategy.save", name=NAME, strategy=copied)
    assert _table(page("strategy.list"), "Your strategies")[0][3] == "1"
    second = page("strategy.save", name=NAME, strategy=longer)
    assert _table(second, "What changed") == [["exit.after_days", "20", "30"]]
    assert _table(page("strategy.list"), "Your strategies")[0][3] == "2"

    # 4. What daily prices cannot say.
    refused = page("strategy.from_words", words="buy when the 9:20 candle is green")
    assert "daily prices only" in refused

    # 5. The file goes out, and a changed one does not come in.
    out = page("strategy.export", name=NAME)
    where = re.search(r'href="(/files/[0-9a-f-]+)"', out)[1]
    text = asha.get(where).content.decode()
    assert "was changed after it was exported" in page(
        "strategy.import", text=text.replace("after_days: 30", "after_days: 31"), name="Copy"
    )
    assert "Copy" not in page("strategy.list")
    assert "The digest fits" in page("strategy.import", text=text, name="Copy")
