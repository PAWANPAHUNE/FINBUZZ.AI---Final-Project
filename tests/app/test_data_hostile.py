"""Text and replies made to stop the program. Nothing from outside may take more than a moment,
fill the memory, or be asked for again and again."""

# ruff: noqa: F811
from __future__ import annotations

import gzip
import importlib
import pkgutil
import re
import time
from datetime import date

import httpx
import pytest
from psycopg.rows import dict_row

import finbuzz.data
from finbuzz.data import nse_formats, outside, purposes, rulebook, saved_files, symbols, text_checks
from finbuzz.data.adapters.feeds import MOST_RAW, plain, read_feed
from finbuzz.data.fetcher import MOST_ATTEMPTS, Fetcher
from finbuzz.data.found import Problem
from finbuzz.data.outside import AGENT, Outside, _owner

from .data_help import YAHOO, Web, market, web, yahoo_chart  # noqa: F401
from .data_help import outside as made_web

SECONDS = 1.5
"""While covered lines are counted. A pattern that grows with the square needs minutes."""
MOMENT = 0.1
"""For one pattern and 20,000 characters. The patterns this replaced needed 0.14 to 16 seconds."""
LONG = 200_000
# How much text a pattern of this module is given at most, where that is less.
BOUNDED = {
    "nse_formats": nse_formats.MOST_TEXT,
    "purposes": purposes.MOST_TEXT,
    "saved_files": 255,
    "feeds": MOST_RAW,
}
PIECES = (
    *("1", "1,", "1.", "1 ", "1.1", " ", "\t", "\n", "a", "a ", "<", "<a", "<script", "<style "),
    *("</", "&", "&#", "&#1", "%", "$1 ", "₹1 ", "Rs 1 ", "GLD $5 GC $5 ", "NIFTY50 at 1 "),
    *("jan 1 ", "jan", "1 jan ", "mon ", "monday 1 jan ", "2024-", "1/", "rate ", "yield 1"),
    *("1bp ", "gold up 1\n", "# allocation\n1% ", "|allocation|\n", "from rs 1 ", "bonus 1 "),
    *("bonus 1:", "dividend rs 1 ", "ind_nifty", "ban for trade date ", "as on ", "in.a"),
    *("0101", "gold bond ", "-", "1-", "1 - "),
)  # fmt: skip
STARTS = ("", "rate ", "<script>", "bonus ", "from rs 1")


def _hostile(size: int) -> list[str]:
    return [(start + piece * (size // len(piece) + 1))[:size] + "!"
            for piece in PIECES for start in STARTS]  # fmt: skip


def _patterns() -> list[tuple[str, str, re.Pattern]]:
    """Every pattern that a module of the data engine holds, also those written later."""
    found = []
    for info in pkgutil.walk_packages(finbuzz.data.__path__, "finbuzz.data."):
        for name, held in vars(importlib.import_module(info.name)).items():
            inside = held.values() if isinstance(held, dict) else (
                held if isinstance(held, (list, tuple)) else [held])  # fmt: skip
            found += [(info.name.rsplit(".")[-1], name, p) for p in inside
                      if isinstance(p, re.Pattern)]  # fmt: skip
    return found


def _took(call, *given) -> float:
    """Work done by this thread, so that other programs on a busy machine do not count."""
    begun = time.thread_time()
    call(*given)
    return time.thread_time() - begun


def _all(pattern: re.Pattern, text: str) -> None:
    as_bytes = isinstance(pattern.pattern, bytes)
    for _ in pattern.finditer(text.encode() if as_bytes else text):
        pass


@pytest.mark.parametrize(
    ("module", "pattern"), [pytest.param(m, p, id=f"{m}.{n}.{k}")
                            for k, (m, n, p) in enumerate(_patterns())]
)  # fmt: skip
def test_no_pattern_is_slow_on_text_made_for_it(module, pattern) -> None:
    size = BOUNDED.get(module, 20_000)
    slow = [text for text in _hostile(size) if _took(_all, pattern, text) > MOMENT]
    # Measured again, because a busy machine also makes the work itself slower.
    assert not [t[:30] for t in slow if min(_took(_all, pattern, t) for _ in range(3)) > MOMENT]


def test_a_purpose_of_any_length_takes_a_moment() -> None:
    for text in _hostile(LONG):
        assert _took(purposes.kinds_of, text) + _took(purposes.rights_of, text) < MOMENT


@pytest.mark.parametrize("piece", PIECES)
def test_no_text_holds_up_the_report_check_or_a_feed(piece) -> None:
    rulebook.search("ppf")  # The first call also reads the rule files.
    for start in ("", "# allocation\n"):
        text = start + piece * (LONG // len(piece))
        assert _took(text_checks.check, text, date(2026, 12, 24)) < SECONDS
        assert _took(plain, text) < SECONDS / 5
        assert _took(rulebook.search, text[:2000]) < SECONDS / 5


@pytest.mark.parametrize(
    ("raw", "text"),
    [
        ("<b>Up</b> 5%", "Up 5%"), ("a<script>x > 1</script>b", "a b"), ("a<ScRiPt >x", "a"),
        ("&lt;script&gt;run()&lt;/script&gt; ok", "ok"),
        ("margin < 5% and > 2%", "margin < 5% and > 2%"),
        ("a <img src=x onerror=run()", "a"), ("&#" + "9" * 5000 + "; b", "#" + "9" * 5000 + "; b"),
        ("<style>a</styl</style >b", "b"),
    ],
)  # fmt: skip
def test_only_the_words_of_a_feed_are_kept(raw, text) -> None:
    assert plain(raw, 9999) == text


def test_a_feed_of_many_megabytes_of_open_tags_is_read_at_once() -> None:
    item = (
        "<item><title>T</title><link>https://a.example/1</link><pubDate>24 Dec 2026, 10:00:00"
        "</pubDate><description>" + "&lt;script" * 300_000 + "</description></item>"
    ).replace("24 Dec 2026, 10:00:00", "Thu, 24 Dec 2026 10:00:00 +0530")
    body = f"<rss><channel>{item}</channel></rss>".encode()
    assert _took(read_feed, body) < SECONDS and read_feed(body)[0].text == ""


# Replies


def _gz(body: bytes) -> bytes:
    return gzip.compress(body, 9)


def _packed(raw: bytes, how: str) -> httpx.Response:
    return httpx.Response(200, headers={"Content-Encoding": how}, stream=httpx.ByteStream(raw))


PLACE = "https://query1.finance.yahoo.com/v8/finance/chart/INFY.NS"


def test_plain_replies_are_asked_for_and_a_packed_one_is_opened(settings, web) -> None:
    web.on(YAHOO, _packed(_gz(b'{"a": 1}'), "gzip"))
    assert made_web(settings, web).get(PLACE).json() == {"a": 1}
    assert web.requests[0].headers["accept-encoding"] == "identity"


def test_a_small_reply_cannot_fill_the_memory(settings, web) -> None:
    import tracemalloc

    huge = _gz(b"\0" * 620_000_000)
    twice = _gz(huge)
    assert len(twice) < 10_000
    tracemalloc.start()
    for raw, how in ((huge, "gzip"), (twice, "gzip, gzip"), (twice, "gzip"), (b"x", "br"),
                     (b"no gzip", "gzip"), (huge[:-9000], "gzip")):  # fmt: skip
        web.on(YAHOO, _packed(raw, how))
        if (raw, how) == (twice, "gzip"):
            assert len(made_web(settings, web).get(PLACE).body) == len(huge)
            continue
        with pytest.raises(Problem, match="reply"):
            made_web(settings, web).get(PLACE)
    assert tracemalloc.get_traced_memory()[1] < 3 * outside.MOST_BYTES
    tracemalloc.stop()


def test_a_reply_that_drips_is_given_up(settings, web, monkeypatch) -> None:
    now = [1000.0]
    monkeypatch.setattr(outside.time, "monotonic", lambda: now[0])

    def drip():
        while True:
            now[0] += 20
            yield b" "

    web.on(YAHOO, lambda _: httpx.Response(200, stream=_Stream(drip())))
    with pytest.raises(Problem, match="too long"):
        made_web(settings, web).get(PLACE)
    assert now[0] < 1000 + outside.MOST_SECONDS + 41


class _Stream(httpx.SyncByteStream):
    def __init__(self, parts) -> None:
        self._parts = parts

    def __iter__(self):
        return self._parts


@pytest.mark.parametrize(
    "path",
    ["%2e%2e/x", "a/%2E%2e/x", "a%2fb", "a%5cb", "a\\b", "%252e%252e/x", "a//b", "a%00b",
     "../../v10/x"],
)  # fmt: skip
def test_no_odd_address_is_opened(path) -> None:
    start = "https://query1.finance.yahoo.com/v8/finance/chart/"
    with pytest.raises(PermissionError):
        _owner(httpx.URL(httpx.URL(start).copy_with(raw_path=f"/v8/finance/chart/{path}".encode())))
    with pytest.raises(PermissionError):
        _owner(httpx.URL("https://someone@query1.finance.yahoo.com/v8/finance/chart/INFY.NS"))
    assert _owner(httpx.URL(start + "%5ENSEI")) and _owner(httpx.URL(start + "M%26M.NS"))


def test_a_new_start_waits_like_any_second_question(settings, web) -> None:
    waited: list[float] = []
    web.on(YAHOO, {"a": 1})
    pace = outside.pace("query1.finance.yahoo.com")
    Outside(settings, httpx.MockTransport(web), sleep=waited.append).get(PLACE)
    assert len(waited) == 1 and pace - 1 < waited[0] <= pace


# Requests


def _put(conn, key: str, **more) -> int:
    row = {"source": "yahoo", "dataset": "prices", "market": "IN", "key": key, **more}
    names = ", ".join(row)
    return conn.execute(
        f"INSERT INTO market.requests ({names}) VALUES ({', '.join(['%s'] * len(row))}) "
        "RETURNING id", list(row.values()),
    ).fetchone()["id"]  # fmt: skip


@pytest.fixture
def fetcher(settings, market, web):
    market.row_factory = dict_row
    made = Fetcher(settings.fetcher_url, settings, made_web(settings, web))
    with made.connect() as conn:
        made.begin(conn)
        yield made, conn


def _row(owner, number: int) -> dict:
    return owner.execute("SELECT * FROM market.requests WHERE id = %s", (number,)).fetchone()


def test_a_reason_the_database_cannot_hold_still_ends_the_request(
    market, fetcher, monkeypatch
) -> None:
    made, conn = fetcher
    number = _put(market, "INFY")

    def bad(*_):
        raise Problem("broken", "a\0b \ud800 " + "x" * 6000, counts=True)

    monkeypatch.setattr(made, "_usable", bad)
    assert made.one(conn) and not made.one(conn)
    row = _row(market, number)
    assert row["status"] == "failed" and len(row["reason"]) <= 500 and "\0" not in row["reason"]


@pytest.mark.parametrize("name", ["X" * 6000, "\ud800", "a\0b"])
def test_a_strange_symbol_in_a_reply_ends_the_request(market, web, fetcher, name) -> None:
    made, conn = fetcher
    number = _put(market, "infosys", dataset="search")
    web.on("query1.finance.yahoo.com/v1/finance/search", {
        "quotes": [{"symbol": name, "quoteType": "EQUITY", "exchange": "NSI", "longname": name}]
    })  # fmt: skip
    assert made.one(conn) and not made.one(conn)
    assert _row(market, number)["status"] in ("done", "failed")
    assert not conn.closed


def test_a_small_question_does_not_wait_behind_a_whole_index(market, fetcher, monkeypatch) -> None:
    # Seen on 26 December 2026: the board of nine markets waited behind 250 shares.
    made, conn = fetcher
    answered: list[str] = []
    monkeypatch.setattr(made, "_answer", lambda _, row: answered.append(row["key"]))
    for key in ("OLD1", "OLD2", "OLD3", "OLD4", "NIKKEI"):
        _put(market, key)
    while made.one(conn):
        pass
    assert answered.index("NIKKEI") == 1
    assert [k for k in answered if k in ("OLD1", "OLD2")] == ["OLD1", "OLD2"]
    assert len(answered) == 5


def test_a_request_that_stops_the_program_each_time_is_given_up(market, fetcher) -> None:
    made, conn = fetcher
    number = _put(market, "INFY", status="working", attempts=MOST_ATTEMPTS)
    once = _put(market, "TCS", status="working", attempts=1)
    made.begin(conn)
    assert _row(market, number)["status"] == "failed"
    assert _row(market, once)["status"] == "queued"


def test_only_a_lost_database_stops_the_program(market, web, fetcher, monkeypatch) -> None:
    import psycopg

    made, conn = fetcher
    number = _put(market, "INFY")

    def bad(*_):
        raise psycopg.DataError("no such text")

    monkeypatch.setattr(made, "_answer", bad)
    assert made.one(conn)
    assert _row(market, number)["reason_code"] == "error"
    _put(market, "TCS")
    monkeypatch.setattr(made, "_answer", lambda c, _: (c.close(), c.execute("SELECT 1")))
    with pytest.raises(psycopg.Error):
        made.one(conn)


def test_two_fetch_programs_never_work_at_once(settings, market, fetcher) -> None:
    from finbuzz.data.fetcher import alone

    made, conn = fetcher
    with made.connect() as second:
        assert alone(conn) and not alone(second)
        conn.close()
        for _ in range(50):
            if alone(second):
                return
            time.sleep(0.1)
    raise AssertionError("the lock was not given back")


def test_the_name_patterns_are_the_ones_in_use() -> None:
    assert not symbols.SYMBOL.match("X" * 31) and not saved_files._SERIES.match("in." + "a" * 61)


def test_an_outside_source_hears_of_no_project_and_no_person(settings, web) -> None:
    """data_help.Web refuses the project's name in the address, headers and body of every request
    of every test. Here is what the name says instead."""
    web.on(YAHOO, {"a": 1})
    made_web(settings, web).get(PLACE)
    assert web.requests[0].headers["user-agent"] == AGENT == "personal-research-app/1.0"
