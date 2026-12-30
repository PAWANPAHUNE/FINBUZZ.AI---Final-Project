"""A strategy goes out as a file with its digest and comes in only unchanged."""

from __future__ import annotations

import pytest

from finbuzz.files import store as files
from finbuzz.quant import spec
from finbuzz.services.strategy import shown

from .conftest import member
from .service_help import run_capability
from .test_strategy_saved import LONGER, NAME, TEXT, listed, rows, saved, shown_one
from .test_strategy_words import told


def exported(db, user, **more) -> tuple[dict, str]:
    seen = told(run_capability(db, user, "strategy.export", {"name": NAME, **more}))
    held = files.read(db, user.tenant_id, seen["data"]["file"])
    return seen, held.content.decode()


def taken(db, user, **given) -> dict:
    return run_capability(db, user, "strategy.import", given)


@pytest.fixture
def ravi(settings, owner):
    return member(settings, owner, "ravi@example.com")


def test_a_file_comes_back_as_the_same_strategy(db, founder, ravi) -> None:
    saved(db, founder)
    saved(db, founder, LONGER)
    seen, text = exported(db, founder)
    assert seen["files"] == [seen["data"]["file"]] and f"# name: {NAME}" in text
    assert spec.digest(spec.read(text)) == spec.digest(spec.read(LONGER))
    _, first = exported(db, founder, version=1)
    assert spec.digest(spec.read(first)) == spec.digest(spec.read(TEXT))

    made = told(taken(db, ravi, text=text))
    assert made["data"]["name"] == NAME and made["data"]["digest_fits"]
    assert shown_one(db, ravi)["data"]["versions"][0]["made_by"] == "import"
    assert shown_one(db, ravi)["data"]["digest"] == shown_one(db, founder)["data"]["digest"]


def test_a_file_that_was_added_is_taken_in(db, founder) -> None:
    saved(db, founder)
    _, text = exported(db, founder)
    # As Windows and Excel would save it.
    content = b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode()
    held = files.save(db, founder, "mine.yaml", content)
    made = told(taken(db, founder, file=str(held.id), name="From the file"))
    assert made["data"]["digest_fits"] and made["data"]["version"] == 1
    assert {s["name"] for s in listed(db, founder)["strategies"]} == {NAME, "From the file"}


@pytest.mark.parametrize(
    ("old", "new"),
    [("weight_percent: 40", "weight_percent: 39"), ("weight_percent: 40", "weight_percent: 41"),
     ("sma(close, 50)", "sma(close, 51)"),
     ("NIFTY50", "NIFTY500"), ("title: Above", "title: Under"), ("positions: 2", "positions: 3")],
)  # fmt: skip
def test_one_changed_figure_is_found(db, founder, ravi, old, new) -> None:
    saved(db, founder)
    _, text = exported(db, founder)
    assert old in text
    run = taken(db, ravi, text=text.replace(old, new))
    assert run["result"]["payload"] is None and "was changed after it was exported" in run["reason"]
    assert rows(db, ravi, "strategies") == 0


def test_a_damaged_or_double_digest_is_not_passed_over(db, founder) -> None:
    saved(db, founder)
    _, text = exported(db, founder)
    [line] = [x for x in text.splitlines() if "digest" in x]
    for bad in ("# digest:", "# digest: none", line[:-1], f"{line}\n{line}", f"{line} "[:-9]):
        run = taken(db, founder, text=text.replace(line, bad), name="Other")
        assert "digest in this file is damaged" in run["reason"], bad
    assert rows(db, founder, "strategies") == 1


@pytest.mark.parametrize("before", ["---\n", "\ufeff", "\n---\n", "%YAML 1.1\n---\n"])
def test_nothing_put_before_the_digest_hides_it(db, founder, before) -> None:
    saved(db, founder)
    _, text = exported(db, founder)
    run = taken(db, founder, text=before + text.replace("weight_percent: 40", "weight_percent: 39"))
    assert run["result"]["payload"] is None, told(run)["headline"]
    assert rows(db, founder, "strategy_versions") == 1


def test_our_own_lines_do_not_make_a_file_too_long(db, founder) -> None:
    saved(db, founder)
    _, text = exported(db, founder)
    head = "".join(line for line in text.splitlines(keepends=True) if line.startswith("#"))
    rules = text.removeprefix(head)
    full = head + rules + "#" * (spec.MOST_TEXT - len(rules))
    assert len(full) > spec.MOST_TEXT
    assert told(taken(db, founder, text=full, name="Again"))["data"]["digest_fits"]


def test_a_file_without_a_digest_says_that_nobody_can_tell(db, founder) -> None:
    made = told(taken(db, founder, text=shown.EXAMPLE, name="Dips"))
    assert "could not be checked for changes" in made["headline"]
    assert not made["data"]["digest_fits"] and "nobody can tell" in made["notes"][0]


def test_what_is_no_strategy_file_is_refused_in_plain_words(db, founder, ravi) -> None:
    pdf = files.save(db, founder, "a.pdf", b"%PDF-1.4 nothing")
    assert "no strategy file" in taken(db, founder, file=str(pdf.id))["reason"]
    assert "no such file" in taken(db, ravi, file=str(pdf.id))["reason"]
    words = files.save(db, founder, "a.txt", b"Dear diary, nothing here")
    assert "these rules cannot be used" in taken(db, founder, file=str(words.id))["reason"]
    for given in ({}, {"text": "x", "file": str(pdf.id)}):
        with pytest.raises(ValueError, match="one of the two"):
            taken(db, founder, **given)


def test_a_name_in_the_file_cannot_bring_a_rule_in(db, founder, owner) -> None:
    """A name with a line break of another alphabet stays inside its remark."""
    saved(db, founder, name="Plan")
    # The app itself cannot rename a strategy, so the owner of the database does.
    owner.execute("UPDATE strategies SET name = %s", ("Plan\u0085enter: close > open",))
    seen = told(run_capability(db, founder, "strategy.export",
                               {"name": "Plan\u0085enter: close > open"}))  # fmt: skip
    text = files.read(db, founder.tenant_id, seen["data"]["file"]).content.decode()
    assert spec.digest(spec.read(text)) == seen["data"]["digest"]
