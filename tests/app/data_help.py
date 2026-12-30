"""A made-up internet for the fetch program, and the program itself in threads.

    with fetching(settings, web):  # answers requests until the block ends
        Engine(db, wait=5).bars(...)

Nothing here copies a real reply: only the shape is the same.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from urllib.parse import unquote

import httpx
import psycopg
import pytest

from finbuzz.core.config import Settings
from finbuzz.data.fetcher import Fetcher, _work
from finbuzz.data.outside import Outside

from .fake_data import weekdays

TABLES = (
    "papers, old_prices, old_files, old_stop, "
    "requests, source_state, fetch_beat, instruments, renames, members, prices, actions, figures, "
    "contracts, news, events, special_days, files, daily, coverage, slots"
)
Answer = httpx.Response | dict | list | str | bytes | int | Callable[[httpx.Request], object]


class Web:
    """Answers by the beginning of the address. What was not set up is 404."""

    def __init__(self) -> None:
        self._answers: dict[str, Answer] = {}
        self.asked: list[str] = []
        self.requests: list[httpx.Request] = []

    def on(self, address: str, answer: Answer) -> None:
        self._answers[address] = answer

    def __call__(self, request: httpx.Request) -> httpx.Response:
        # Whatever a test asks for: no source learns the name of this project.
        said = f"{request.url} {dict(request.headers)} {request.content!r}".lower()
        assert "finbuzz" not in said, "a request names the project"
        address = f"{request.url.host}{unquote(request.url.path)}"
        self.asked.append(address)
        self.requests.append(request)
        best = max((a for a in self._answers if address.startswith(a)), key=len, default=None)
        return _reply(404 if best is None else self._answers[best], request)


def _reply(answer: object, request: httpx.Request) -> httpx.Response:
    if callable(answer):
        answer = answer(request)
    if isinstance(answer, int):
        answer = httpx.Response(answer)
    elif isinstance(answer, (dict, list)):
        answer = httpx.Response(200, json=answer)
    elif not isinstance(answer, httpx.Response):
        answer = httpx.Response(200, content=answer)
    if not answer.is_stream_consumed:
        return answer
    # As it comes over a line: not read yet.
    return httpx.Response(
        answer.status_code, headers=answer.headers, stream=httpx.ByteStream(answer.content)
    )


def outside(settings: Settings, web: Web) -> Outside:
    return Outside(settings, httpx.MockTransport(web), sleep=lambda _: None)


@contextmanager
def fetching(settings: Settings, web: Web, crew: int = 2) -> Iterator[Fetcher]:
    fetcher = Fetcher(settings.fetcher_url, settings, outside(settings, web))
    stop = threading.Event()
    with fetcher.connect() as conn:
        fetcher.begin(conn)
        fetcher.beat(conn)
        threads = [threading.Thread(target=_work, args=(fetcher, stop)) for _ in range(crew)]
        for thread in threads:
            thread.start()
        try:
            yield fetcher
        finally:
            stop.set()
            conn.execute("NOTIFY market_wanted")
            for thread in threads:
                thread.join(10)


@pytest.fixture
def web() -> Web:
    return Web()


@pytest.fixture
def market(settings: Settings, owner: psycopg.Connection) -> psycopg.Connection:
    """Empty market tables, and the owner's connection to look into them."""
    names = ", ".join(f"market.{t.strip()}" for t in TABLES.split(","))
    owner.execute(f"TRUNCATE {names}")
    return owner


YAHOO = "query1.finance.yahoo.com/v8/finance/chart/"


def yahoo_chart(
    closes: list[float], end: date | None = None, *,
    splits: dict[date, tuple[int, int]] | None = None, dividends: dict[date, float] | None = None,
    currency: str = "INR", zone: str = "Asia/Kolkata",
) -> Callable[[httpx.Request], dict]:  # fmt: skip
    """Prices of the weekdays that end with `end` (yesterday), already corrected for splits, as
    the real one gives them. Only days after the asked start are returned."""
    days = _days_until(end or date.today() - timedelta(1), len(closes))

    def stamp(day: date) -> int:
        return int(datetime.combine(day, time(4), UTC).timestamp())

    def answer(request: httpx.Request) -> dict:
        first = int(request.url.params["period1"])
        rows = [(stamp(d), c) for d, c in zip(days, closes, strict=True) if stamp(d) >= first]
        close = [c for _, c in rows]
        events = {
            "splits": {str(stamp(d)): {"date": stamp(d), "numerator": a, "denominator": b}
                       for d, (a, b) in (splits or {}).items()},
            "dividends": {str(stamp(d)): {"date": stamp(d), "amount": v}
                          for d, v in (dividends or {}).items()},
        }  # fmt: skip
        quote = {"open": close, "high": [c * 1.01 for c in close], "low": [c * 0.99 for c in close],
                 "close": close, "volume": [1000] * len(close)}  # fmt: skip
        yesterday = stamp(date.today() - timedelta(1))
        meta = {
            "currency": currency,
            "exchangeTimezoneName": zone,
            "currentTradingPeriod": {"regular": {"start": yesterday, "end": yesterday + 1}},
        }
        return {"chart": {"error": None, "result": [{
            "meta": meta, "timestamp": [s for s, _ in rows], "events": events,
            "indicators": {"quote": [quote]},
        }]}}  # fmt: skip

    return answer


def _days_until(end: date, count: int) -> list[date]:
    days = weekdays(end - timedelta(count * 7 // 5 + 7), count * 2 + 20)
    return [d for d in days if d <= end][-count:]
