"""The text checker, also against the original script on the same English reports."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

from finbuzz.data.text_checks import check

ORIGINAL = Path(__file__).parents[2].joinpath(
    "upstream/claude-trading-skills/skills/data-quality-checker/scripts/check_data_quality.py"
)  # fmt: skip
WRITTEN = date(2026, 2, 15)
REPORTS = {
    "clean": "# Week ahead\nFeb 20 (Fri): jobs report.\nGLD at $265.\n",
    "wrong instrument": "GLD: $2,650 is near its high.\n",
    "wrong ratio": "GLD: $265 today\n\nGC: $265 today\n",
    "weekday": "The meeting is on February 28, 2026 (Friday).\nNext: Mar 3 (Mon)\n",
    "numeric date": "2026-02-18 (Thu) and 2/20 (Fri)\n",
    "year before": "On Dec 25 (Thu) markets were closed.\n",
    "weights": "## Asset Allocation\n- Stocks 60%\n- Bonds 30%\n- Cash 20%\n\n## Next\n12%\n",
    "weight ranges": "| Asset | Weight |\n|---|---|\n| Stocks | 50-55% |\n| Bonds | 20–25% |\n",
    "good ranges": "## Allocation\n- Stocks 50-60%\n- Bonds 40-50%\n",
    "units": "Gold rose 25 today.\nThe yield is 4.2% after a cut of 25 bp.\nOil fell 3%.\n",
    "names": "Gold and GLD, S&P 500 and SPY.\n",
}


def _original():
    spec = importlib.util.spec_from_file_location("upstream_text_checks", ORIGINAL)
    made = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = made
    spec.loader.exec_module(made)
    return made


@pytest.mark.skipif(not ORIGINAL.exists(), reason="the upstream copy is not here")
@pytest.mark.parametrize("name", REPORTS)
def test_the_same_slips_as_the_original_script(name):
    theirs = _original().run_checks(REPORTS[name], as_of=WRITTEN)
    ours = check(REPORTS[name], WRITTEN)
    # The original gives no line for weights.
    assert sorted((s.level, s.kind, s.line if s.kind != "allocations" else None) for s in ours) == (
        sorted((f.severity, f.category, f.line_number) for f in theirs)
    )
    assert bool(ours) == (name not in ("clean", "good ranges", "year before"))


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("NIFTY50 closed at 2,480.50 today", "price_scale"),
        ("NIFTYBEES at ₹25,100 and NIFTY50 at 25,100", "price_scale"),
        ("Results on Friday, 24 December 2026", "dates"),
        ("Results on 24 Dec 2026 (Fri)", "dates"),
        ("Revenue of ₹500 crore, or 60 million dollars", "units"),
        ("Bank Nifty and BANKNIFTY fell 1%", "notation"),
    ],
)
def test_indian_slips(text, kind):
    found = {s.kind for s in check(text, date(2026, 12, 20))}
    assert found - {"notation"} == {kind} - {"notation"} and kind in found


def test_what_is_right_in_india_is_left_alone():
    text = (
        "Results on Thursday, 24 December 2026. NIFTY50 closed at 25,100.40, NIFTYBEES at ₹285.\n"
        "Expiry on 29/12 (Tue). USDINR: 90.10. Nifty 50 fell 120 points."
    )
    assert [s for s in check(text, date(2026, 12, 20)) if s.kind != "notation"] == []


@pytest.mark.parametrize(
    ("text", "total"),
    [
        ("Portfolio allocation: equity 60%, gold 20%, cash 30%. Total 110%.", "110%"),
        ("Weights: IT 40%, Banks 40%, Pharma 30%", "110%"),
        ("My asset mix today: equity 50%, debt 20% and gold 10%.", "80%"),
        ("Weights: IT 40-45%, Banks 70%, total 100%", "110% to 115%"),
        ("My portfolio is 40% IT, 40% banks and 30% pharma.", "110%"),
        ("Weights:\nIT 40%\nBanks 40%\nPharma 30%\n\nSales rose 5%", "110%"),
        ("Weights: small and mid caps 50%, large caps 70%", "120%"),
    ],
)
def test_weights_in_one_sentence_are_added_up(text, total):
    [slip] = [s for s in check(text, WRITTEN) if s.kind == "allocations"]
    assert f"add up to {total}, not 100%" in slip.text


@pytest.mark.parametrize(
    "text",
    [
        "Weights: IT 40%, Banks 40%, Pharma 20%.",
        "Top Nifty weights: HDFC Bank 13%, ICICI Bank 9%, Reliance 8%",
        "Weights: IT 40%, Banks 40%, the rest in cash",
        "My portfolio is up 5%, the Nifty 3%",
        "Our portfolio has 12% in cash and 20% in gold.",
        "The portfolio is 12% larger and 5% safer",
        "Weights:\nsee page 4\nSales rose 60%\nCosts rose 70%",
        "Weights: IT 40% (up 5%), Banks 30%",
        "Change of weights: IT up 5%, Banks down 3%",
        "The allocation is wrong: see page 3, and page 4",
        "## Allocation\nWeights: IT 40%, Banks 60%\n",
    ],
)
def test_other_sentences_with_percentages_are_left_alone(text):
    assert [s for s in check(text, WRITTEN) if s.kind == "allocations"] == []
