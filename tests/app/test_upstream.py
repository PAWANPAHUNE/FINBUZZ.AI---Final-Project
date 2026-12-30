"""The original skills: unchanged, found on demand, and run on prepared data only."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from finbuzz import sandbox, upstream
from finbuzz.upstream import runner, source

pytestmark = pytest.mark.skipif(
    not source.HOME.is_dir(), reason="the original skills are not on this computer"
)
closed_box = pytest.mark.skipif(bool(sandbox.unavailable()), reason=sandbox.unavailable() or "-")
FMP = "https://financialmodelingprep.com/stable"


def test_there_are_81_skills_and_each_can_be_read() -> None:
    assert len(source.names()) == 81
    for name in source.names():
        held = upstream.skill(name)
        assert held.description and held.body, name


def test_the_further_pages_are_read_only_when_asked() -> None:
    held = upstream.skill("position-sizer")

    assert held.scripts == ("position_sizer.py",)
    assert "Kelly" in upstream.page("position-sizer", held.references[0])
    for path in ("../vcp-screener/SKILL.md", "../../LICENSE", "references/none.md"):
        with pytest.raises(upstream.NoSkill):
            upstream.page("position-sizer", path)


@pytest.mark.parametrize(
    ("words", "name"),
    [("how many shares should I buy for this risk", "position-sizer"),
     ("volatility contraction pattern", "vcp-screener"),
     ("pairs of stocks that move together", "pair-trade-screener"),
     ("dividend stocks", "value-dividend-screener"), ("bubble", "us-market-bubble-detector")],
)  # fmt: skip
def test_search_returns_a_few_lines_with_the_right_skill(words: str, name: str) -> None:
    found = upstream.search(words)

    assert name in [f["name"] for f in found]
    assert len(found) <= 8 and all(len(f["line"]) <= 200 and "\n" not in f["line"] for f in found)


def test_nothing_is_found_for_words_that_are_nowhere() -> None:
    assert upstream.search("xylophone zebra") == []


def test_a_changed_file_is_refused(monkeypatch, tmp_path) -> None:
    path = "skills/position-sizer/scripts/position_sizer.py"
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / path).write_bytes((source.HOME / path).read_bytes() + b"\n# one more line")
    monkeypatch.setattr(source, "HOME", tmp_path)

    with pytest.raises(upstream.Changed):
        source.read(path)


@closed_box
def test_an_original_script_gives_its_result() -> None:
    done = upstream.run(
        "position-sizer", "position_sizer.py",
        ["--account-size", "100000", "--entry", "155", "--stop", "148.5", "--risk-pct", "1",
         "--output-dir", "."],
    )  # fmt: skip

    assert done.ok, done
    report = json.loads(next(v for n, v in done.files.items() if n.endswith(".json")))
    # 1% of 100,000 is 1,000. At 6.50 a share that is 153 whole shares.
    assert report["final_recommended_shares"] == 153


def _bars(symbol: str, days: int = 300) -> list[dict]:
    """SYNTHETIC: a steady rise, one row for each weekday, newest first."""
    rows, day, close = [], date.today(), 200.0
    while len(rows) < days:
        if day.weekday() < 5:
            rows.append(
                {"symbol": symbol, "date": day.isoformat(), "open": close, "high": close * 1.01,
                 "low": close * 0.99, "close": close, "volume": 1_000_000}
            )  # fmt: skip
            close *= 0.998
        day -= timedelta(days=1)
    return rows


def _replies(*symbols: str) -> list[dict]:
    made = []
    for symbol in symbols:
        rows = _bars(symbol)
        year = [r["close"] for r in rows[:252]]
        quote = {
            "symbol": symbol, "name": f"Synthetic {symbol}", "price": rows[0]["close"],
            "volume": 1_000_000, "avgVolume": 1_000_000, "yearHigh": max(year),
            "yearLow": min(year), "marketCap": 9e11, "exchange": "NSE",
        }  # fmt: skip
        only = {"symbol": symbol}
        made += [
            {"url": f"{FMP}/quote", "params": only, "body": [quote]},
            {"url": f"{FMP}/historical-price-eod/full", "params": only, "body": rows,
             "by_date": True},
        ]  # fmt: skip
    return made


@closed_box
def test_a_script_that_fetches_gets_prepared_replies_only() -> None:
    args = ["--universe", "AAAA", "BBBB", "--output-dir", "."]

    done = upstream.run("vcp-screener", "screen_vcp.py", args, replies=_replies("SPY", "AAAA"))

    assert any("BBBB" in u for u in done.unanswered), done
    assert not any("AAAA" in u or "SPY" in u for u in done.unanswered)
    assert "prepared-by-finbuzz" not in str(done.unanswered)
    report = json.loads(
        next(v for n, v in done.files.items() if n.endswith(".json") and "vcp_screener" in n)
    )
    assert "AAAA" in json.dumps(report)


@closed_box
def test_without_prepared_replies_there_is_no_key_and_no_way_out() -> None:
    done = upstream.run("vcp-screener", "screen_vcp.py", ["--universe", "AAAA"])

    assert not done.ok and "API key" in done.stdout + done.stderr


HOSTILE = """
import os, socket, subprocess, sys, urllib.request
import requests
tries = {
    "socket": lambda: socket.create_connection(("1.1.1.1", 443), 3),
    "local": lambda: socket.create_connection(("127.0.0.1", 5432), 3),
    "lookup": lambda: socket.getaddrinfo("example.com", 443),
    "program": lambda: subprocess.run(["/usr/bin/curl", "https://example.com"]),
    **{path: (lambda p=path: os.listdir(p) if os.path.isdir(p) else open(p).read())
       for path in sys.argv[1:]},
}
for name, attempt in tries.items():
    try:
        attempt()
    except Exception as error:
        print("REFUSED", name, type(error).__name__)
    else:
        print("REACHED", name)
"""


@closed_box
@pytest.mark.parametrize("prepared", [None, []])
def test_a_script_turned_hostile_reaches_nothing(monkeypatch, tmp_path: Path, prepared) -> None:
    decoy = tmp_path / ".env"
    decoy.write_text("GROQ_API_KEY=canary")
    path = "skills/position-sizer/scripts/position_sizer.py"
    real = source.read
    monkeypatch.setattr(source, "read", lambda p: HOSTILE.encode() if p == path else real(p))

    done = runner.run(
        "position-sizer", "position_sizer.py", [str(decoy), str(Path.home())], replies=prepared
    )

    assert done.stdout.count("REFUSED") == 6 and "REACHED" not in done.stdout, done


@closed_box
def test_only_scripts_of_the_audited_copy_can_be_run() -> None:
    for skill, script in (("position-sizer", "../../x.py"), ("nothing", "x.py")):
        with pytest.raises(upstream.NoSkill):
            upstream.run(skill, script)


def test_the_table_does_not_say_that_a_script_works_when_it_ended_with_an_error() -> None:
    from scripts import build_upstream_runnable as table

    ended = table.about_program(sandbox.Ran(False, "no key is set\n", code=1, reason="code 1"))
    fine = table.about_program(sandbox.Ran(True, "usage: x\n", code=0))
    killed = table.about_program(sandbox.Ran(False, reason="it took longer than 60 seconds"))
    counted = table.summary({
        "a": {"scripts": {"x.py": ended, "y.py": fine, "z.py": killed}, "tests": None}
    })  # fmt: skip

    assert (ended["loads"], ended["exit_code"], ended["help"]) == (True, 1, False)
    assert not killed["loads"]
    assert (counted["load"], counted["load_but_end_with_an_error"], counted["help"]) == (2, 1, 1)
    assert "start" not in counted and "starts" not in ended
