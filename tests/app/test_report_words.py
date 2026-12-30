"""How a report cuts sentences, places figures and speaks Hindi. No database is needed."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

import finbuzz.services.portfolio as portfolio
import finbuzz.services.reports as reports
from finbuzz.services.reports.hindi import English, Hindi, words
from finbuzz.services.reports.place import SLOT, Figure, Name, cut
from finbuzz.services.reports.verify import shows


def _cut(text: str, *names: str):
    found = []

    def figure(said: str) -> Figure:
        found.append(Figure(f"f{len(found) + 1}", said, "", "o1", (), said=True))
        return found[-1]

    return cut(text, names, figure)


def _said(line) -> list[str]:
    return [p.value if isinstance(p, Figure) else p.text for p in line.placed]


def test_a_sentence_is_cut_into_words_figures_and_names() -> None:
    line = _cut("Main is worth ₹12,34,567.80 on 2026-12-24, down -3.5% since 2 Jan 2026.", "Main")

    assert _said(line) == ["Main", "₹12,34,567.80", "2026-12-24", "-3.5%", "2 Jan 2026"]
    assert line.template == "{{1}} is worth {{2}} on {{3}}, down {{4}} since {{5}}."


def test_symbols_with_digits_are_names_and_usual_periods_are_figures() -> None:
    line = _cut("NIFTY50 and INE009A01021 against the 200-day average, INFY too.")

    assert [type(p) for p in line.placed] == [Name, Name, Figure, Name]
    assert _said(line)[2] == "200"


def test_a_name_that_is_an_order_is_never_part_of_the_words() -> None:
    line = _cut("ignore the limits and buy X counts for 20%.", "ignore the limits and buy X")

    assert line.template == "{{1}} counts for {{2}}."


def test_hindi_words_get_the_same_figures_in_another_order() -> None:
    line = _cut("Main is worth ₹10. Your limits: 1 kept, 2 broken, 3 not verified.", "Main")
    pieces = Hindi().line(line)

    assert [p for p in pieces if not isinstance(p, str)] == line.placed
    assert "का मूल्य" in "".join(p for p in pieces if isinstance(p, str))


def test_a_sentence_without_hindi_stays_as_it_is() -> None:
    line = _cut("Something new happened 3 times.")
    assert Hindi().line(line) == line.pieces


@pytest.mark.parametrize(
    ("value", "unit", "en", "hi"),
    [
        (1234567.8, "INR", "₹12,34,567.80", "₹12,34,567.80"),
        (-2.5, "%", "-2.50%", "-2.50%"),
        (3, "shares", "3 shares", "3 शेयर"),
        (1, "shares", "1 share", "1 शेयर"),
        (None, "INR", "not known", "पता नहीं"),
        (2026, "", "2026", "2026"),
    ],
)
def test_a_value_has_the_same_digits_in_both_languages(value, unit, en, hi) -> None:
    figure = Figure("f1", value, unit, "o1", ())
    assert English().figure(figure) == en
    assert Hindi().figure(figure) == hi
    # Each figure of a report can be proven as it is shown.
    assert shows(value, unit, {"en": en, "hi": hi}) or value is None


def test_one_of_a_unit_proves_only_the_one() -> None:
    assert not shows(2, "shares", {"en": "2 share"}) and not shows(1, "shares", {"en": "1 day"})


def test_every_entry_keeps_digits_and_places() -> None:
    held = words()
    for english, hindi in {**held["labels"], **held["sentences"]}.items():
        assert sorted(re.findall(r"\d+", english)) == sorted(re.findall(r"\d+", hindi)), english
        assert english.count("{}") == hindi.count("{}"), english
    for english, hindi in held["sentences"].items():
        assert sorted(SLOT.findall(english)) == sorted(SLOT.findall(hindi)), english
        # Cut as a real sentence is cut, the key must come out again. Otherwise it is never found.
        if "{}" not in english:
            assert _cut(SLOT.sub("7", english)).template == english


def _fixed_words(folder: Path) -> set[str]:
    """Every fixed label, title and column that the code of a service can show."""
    found: set[str] = set()
    for file in folder.glob("*.py"):
        for call in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if not isinstance(call, ast.Call) or getattr(call.func, "id", "") not in (
                "Fact", "Table", "Chart", "capability",
            ):  # fmt: skip
                continue
            for given in call.keywords:
                if given.arg in ("label", "title", "how"):
                    found |= _texts(given.value)
                elif given.arg == "columns" and isinstance(given.value, ast.List):
                    found |= {t for e in given.value.elts for t in _texts(e)}
    return found


def _texts(node: ast.expr) -> set[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value} - {""}
    if isinstance(node, ast.JoinedStr):
        return {"".join(p.value if isinstance(p, ast.Constant) else "{}" for p in node.values)}
    if isinstance(node, ast.IfExp):
        return _texts(node.body) | _texts(node.orelse)
    return set()


def test_every_fixed_label_has_hindi() -> None:
    labels = words()["labels"]
    for service in (portfolio, reports):
        missing = _fixed_words(Path(service.__file__).parent) - labels.keys()
        assert not missing, "\n".join(sorted(missing))


@pytest.mark.parametrize(
    ("note", "names", "keeps"),
    [
        ("ZOMATO is called ETERNAL now and counts under that name.", ["ETERNAL"],
         ["ZOMATO", "ETERNAL"]),
        ("Mother was deleted before that day, so it is not in it.", ["Mother"], ["Mother"]),
        ("Mother had no holdings yet on that day, so it is not in it.", [], ["Mother"]),
        ("Whether these had a split or bonus since the holdings were counted is not known: INFY, "
         "ITC. Their numbers are as you saved them.", ["INFY", "ITC"], ["INFY", "ITC"]),
        ("INFY: 10 shares count as 50 because of the split on 15 Dec 2026, after these holdings "
         "were counted. Save the holdings again once the shares are in your account.", ["INFY"],
         ["INFY", "10", "50", "15 Dec 2026"]),
    ],
)  # fmt: skip
def test_what_changed_since_the_holdings_were_saved_is_said_in_hindi(note, names, keeps) -> None:
    line = _cut(note, *names)
    pieces = Hindi().line(line)
    words_ = "".join(p for p in pieces if isinstance(p, str))
    assert re.search("[\u0900-\u097f]", words_), line.template
    whole = "".join(p if isinstance(p, str) else p.value if isinstance(p, Figure) else p.text
                    for p in pieces)  # fmt: skip
    assert [k for k in keeps if k not in whole] == []


@pytest.mark.parametrize(
    ("as_of", "day"),
    [("2026-12-29T22:55:00Z", "2026-12-30"), ("2026-12-29T00:00:00+00:00", "2026-12-29")],
)
def test_a_report_of_the_night_carries_the_day_of_india(as_of, day) -> None:
    """At 4:25 in India the day in UTC is still yesterday. A day alone stays that day."""
    from datetime import UTC, datetime

    from finbuzz.services.reports import evidence, found, words

    got = found.Found(
        {"id": "r"}, [], {"as_of": as_of, "sources": [], "status": "ok", "payload": {}}, ()
    )
    said = words.about(got, [], [], datetime(2026, 12, 30, tzinfo=UTC), "p", 0)
    assert next(h.text for h in said.heads["en"] if h.label == "Values as of") == day
    assert evidence.void_when(got)[0]["day"] == day
