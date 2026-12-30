"""The drawings on the page: places worked out by hand, nothing hidden, nothing run."""

from __future__ import annotations

import re

import pytest

from finbuzz.web import draw
from finbuzz.web.draw import BOTTOM, TOP, chart, steps


def test_round_steps_cover_the_range():
    assert steps(3, 97) == [0, 20, 40, 60, 80, 100]
    assert steps(1012, 1055) == [1010, 1020, 1030, 1040, 1050, 1060]
    low, *_, high = steps(5, 5)
    assert low < 5 < high


def test_a_line_starts_and_ends_at_the_right_height():
    made = str(chart({"title": "T", "x": ["2025-01-01", "2025-01-02"], "series": {"a": [0, 100]}}))
    (first, last) = re.search(r'class="line k1" d="M\S+ (\S+)L\S+ (\S+?)"', made).groups()
    assert float(first) == BOTTOM and float(last) == TOP
    assert "1 Jan 2025" in made and made.count("<title>") == 2


def test_a_missing_value_leaves_a_gap():
    made = str(chart({"x": list(range(5)), "series": {"a": [1, 2, None, 3, 4]}}))
    assert made.count('class="line') == 2 and "not known" in made


def test_names_cannot_bring_code_into_the_page():
    bad = "<script>x</script>"
    made = str(chart({"title": bad, "x": [bad], "series": {bad: [1], "b": [2]},
                      "marks": [{"y": 1, "label": bad}]}))  # fmt: skip
    assert "<script" not in made


@pytest.mark.parametrize("held", [
    {"x": [], "series": {}}, {"x": [1], "series": {"a": [None]}},
    {"x": [1, 2], "series": {"a": [1]}},
])  # fmt: skip
def test_what_cannot_be_drawn_is_said(held):
    made = str(chart({"title": "Prices", **held}))
    assert "<svg" not in made and "Prices" in made and "quiet" in made


def test_candles_levels_and_the_other_kinds():
    prices = {"open": [10, 12], "high": [13, 13], "low": [9, 10], "close": [12, 11]}
    made = str(chart({"x": ["a", "b"], "series": {**prices, "average": [11, 11]},
                      "kind": "candles", "marks": [{"y": 14, "label": "Pivot 14"}]}))  # fmt: skip
    assert made.count('<g class="up"') == 1 and made.count('<g class="down"') == 1
    assert '<span class="key k2"></span>average' in made
    assert "Pivot 14" in made and 'class="line k2"' in made
    for kind in ("bar", "area", "scatter", "heat", "pie"):
        assert "<svg" in chart({"x": ["a", "b"], "series": {"s": [1, -2]}, "kind": kind})
    many = {f"s{n}": [n, n] for n in range(draw.MOST_SERIES + 1)}
    assert "Only the first" in chart({"x": ["a", "b"], "series": many})
