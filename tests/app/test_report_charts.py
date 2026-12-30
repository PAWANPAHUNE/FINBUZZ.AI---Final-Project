"""The charts of a report: drawn from the saved run, the same on the page and in the PDF."""

from __future__ import annotations

import ctypes
import json
import re
from datetime import date, timedelta

import pypdfium2
import pytest

from finbuzz.core.db import Database
from finbuzz.services.reports import chart
from finbuzz.services.reports.verify import check, in_page

from .portfolio_help import market, payload
from .service_help import run_capability
from .test_report_make import _files, _one, _read, needs_font  # noqa: F401

DAYS = [(date(2026, 1, 1) + timedelta(n)).isoformat() for n in range(5)]


def _chart(**changed) -> dict:
    return {"title": "Value", "kind": "line", "x": DAYS, "unit": "INR", "marks": [],
            "series": {"Mine": [100, 120.5, 90, 95, 110]}, **changed}  # fmt: skip


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def fallen(db, founder):
    """A result with a chart of made-up prices."""
    run = run_capability(db, founder, "risk.drawdown", {"symbol": "INFY", "days": 300},
                         data=market())  # fmt: skip
    assert run["status"] == "done" and payload(run)["charts"], run["reason"]
    return run


# The layout


def test_the_layout_gives_back_the_values_it_was_made_from():
    drawn = chart.lay_out(_chart())
    low, high = (float(t.lstrip("₹").replace(",", "")) for _, t in
                 (drawn.heights[0], drawn.heights[-1]))  # fmt: skip
    ((piece,),) = drawn.lines
    assert [round(low + y * (high - low), 6) for _, y in piece] == [100, 120.5, 90, 95, 110]
    assert [round(x * 4, 6) for x, _ in piece] == [0, 1, 2, 3, 4]


def test_a_day_without_a_value_leaves_a_gap_and_is_not_joined():
    drawn = chart.lay_out(_chart(series={"Mine": [100, None, 90, 95, None]}))
    assert [len(piece) for piece in drawn.lines[0]] == [1, 2]


def test_days_lie_as_far_apart_as_they_are():
    drawn = chart.lay_out(_chart(x=["2026-01-01", "2026-01-02", "2026-01-11"],
                                 series={"Mine": [1, 2, 3]}))  # fmt: skip
    assert [round(x, 6) for x, _ in drawn.lines[0][0]] == [0, 0.1, 1]


def test_an_area_starts_at_zero_and_a_line_does_not_pretend_to():
    under = chart.lay_out(_chart(kind="area", unit="%", series={"Fall": [0, -1, -5, -3, -2]}))
    assert under.zero == 1.0 and under.heights[-1][1] == "0%"
    assert chart.lay_out(_chart(series={"Mine": [1000, 1001, 1002, 1003, 1001]})).heights[0][1] \
        != "₹0"  # fmt: skip


@pytest.mark.parametrize("changed", [
    {"kind": "candles"}, {"kind": "heat"}, {"kind": "bar"}, {"marks": [{"x": DAYS[0], "y": 1}]},
    {"x": ["a", "b", "c", "d", "e"]}, {"x": DAYS[:4]}, {"x": DAYS[::-1]}, {"x": [], "series": {}},
    {"series": {"Mine": [None] * 5}}, {"series": {"Mine": [1, 2, "high", 4, 5]}},
    {"series": {str(n): [1, 2, 3, 4, 5] for n in range(5)}},
])  # fmt: skip
def test_what_cannot_be_drawn_truly_is_not_drawn(changed):
    assert chart.lay_out(_chart(**changed)) is None


def test_the_named_values_are_the_first_the_last_and_both_extremes():
    assert [(e.which, e.at) for e in chart.ends([None, 5, "9.5", 2, None])] == [
        ("First", 1), ("Lowest", 3), ("Highest", 2), ("Last", 3)]  # fmt: skip


def test_two_lines_are_told_apart_by_name():
    drawn = chart.lay_out(_chart(series={"A <b>": [1, 2, 3, 4, 5], "B": [5, 4, 3, 2, 1]}))
    picture = chart.svg(drawn, "Two & more", drawn.names)
    assert picture.count("<polyline") == 2 and "A &lt;b&gt;" in picture and "<b>B</b>" in picture
    assert 'aria-label="Two &amp; more"' in picture


# In a report


def _json(files: dict[str, bytes]) -> dict:
    return json.loads(_one(files, "-proof.json"))


def _reported(db, founder, run) -> tuple[dict, dict[str, bytes]]:
    made = run_capability(db, founder, "report.make", {"run": str(run["id"])}, data=market())
    assert made["status"] == "done" and payload(made), made["reason"]
    return made, _read(db, founder, made)


def _drawn(files: dict[str, bytes], tongue: str) -> str:
    """The picture without its name, which is in the words of the language."""
    picture = re.search(r"<svg.*?</svg>", _one(files, f"{tongue}.html").decode(), re.S)[0]
    return picture.partition("aria-label")[2].partition(">")[2]


@needs_font
def test_a_report_draws_the_chart_of_its_run_with_values_that_lead_to_their_source(
    db, web, founder, fallen
):
    _, files = _reported(db, founder, fallen)
    held = payload(fallen)["charts"][0]
    ((name, values),) = held["series"].items()
    record = _json(files)
    mine = [f for f in record["figures"] if "charts" in f["path"]]
    lowest = min(values)
    assert {f["value"] for f in mine if f["path"][-3] == "series"} >= {values[-1], lowest}
    assert held["x"][values.index(lowest)] in {f["value"] for f in mine}
    for tongue, title in (("en", held["title"]), ("hi", "अब तक के सबसे ऊँचे मूल्य से नीचे")):
        page = _one(files, f"{tongue}.html").decode()
        assert title in page and page.count("<svg") == 1 and "Not every chart" not in page
        points = re.search(r'<polyline class="line"[^>]* points="([^"]+)"', page)[1].split()
        assert len(points) == len(values)
        # The lowest value is drawn lowest, on its own day.
        heights = [float(p.split(",")[1]) for p in points]
        assert heights.index(max(heights)) == values.index(lowest)
        shown = {ref for ref, _ in in_page(page.encode())}
        assert shown == {f["ref"] for f in record["figures"]}
    assert check(record, {n: c for n, c in files.items() if not n.endswith("json")}) == []


def _lines(pdf: bytes) -> list[list[tuple[float, float]]]:
    """The points of every line that a PDF draws, as its pages have them."""
    raw, found = pypdfium2.raw, []
    document = pypdfium2.PdfDocument(pdf)
    for page in document:
        for shape in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH]):
            points = []
            for n in range(raw.FPDFPath_CountSegments(shape)):
                x, y = ctypes.c_float(), ctypes.c_float()
                piece = raw.FPDFPath_GetPathSegment(shape, n)
                assert raw.FPDFPathSegment_GetPoint(piece, x, y)
                points.append((round(x.value, 2), round(y.value, 2)))
            found.append(points)
    return found


@needs_font
def test_the_pdf_draws_it_too_and_both_languages_draw_the_same(db, web, founder, fallen):
    _, files = _reported(db, founder, fallen)
    ((values),) = payload(fallen)["charts"][0]["series"].values()
    drawn = {}
    for tongue in ("en", "hi"):
        # Every value has its point, and the lowest value is the lowest point of the line.
        (drawn[tongue],) = [points for points in _lines(_one(files, f"{tongue}.pdf"))
                            if len(points) == len(values)]  # fmt: skip
        heights = [y for _, y in drawn[tongue]]
        assert heights.index(min(heights)) == values.index(min(values)), tongue
    (x0, y0), (x1, y1) = drawn["en"][0], drawn["hi"][0]
    for (a, b), (c, d) in zip(drawn["en"], drawn["hi"], strict=True):
        assert (a - x0, b - y0) == pytest.approx((c - x1, d - y1), abs=0.05)
    assert _drawn(files, "en") == _drawn(files, "hi")


def test_a_changed_line_is_found_by_the_check(db, web, founder, fallen):
    _, files = _reported(db, founder, fallen)
    name = next(n for n in files if n.endswith("en.html"))
    page = files[name].decode()
    first = re.search(r'<polyline class="line"[^>]* points="[\d.]+,([\d.]+)', page)
    forged = page[: first.start(1)] + "11.11" + page[first.end(1) :]
    assert check(_json(files), {name: forged.encode()}) == [f"{name}: the file was changed"]


def test_a_chart_that_is_not_drawn_is_said(db, owner, founder, fallen):
    owner.execute("UPDATE runs SET result = jsonb_set(result, '{payload,charts,0,kind}', "
                     "'\"candles\"') WHERE id = %s", (fallen["id"],))  # fmt: skip
    _, files = _reported(db, founder, fallen)
    page = _one(files, "en.html").decode()
    assert "<svg" not in page and "Not every chart of this result is in the report" in page
