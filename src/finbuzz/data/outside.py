"""The only way out: one polite web client that opens nothing but the addresses in sources.yaml."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import zlib
from collections.abc import Callable, Iterator, Mapping
from typing import Any

import httpx

from finbuzz.data.found import Problem, broken, not_there
from finbuzz.data.registry import Source, hosts, owner, pace, secret

AGENT = "personal-research-app/1.0"
"""What outside sources are told: a program, for one person. Neither the project nor the person."""
MOST_BYTES = 40_000_000
PIECE = 1_000_000
TIMEOUT = httpx.Timeout(30, connect=10)
MOST_SECONDS = 180
"""For one whole reply. The other limits are for each piece, so a slow drip would never end."""
MINUTE, HOUR = 60, 3600
REFUSED = frozenset({401, 402, 403, 407, 451})
PACKED = {"gzip": 31, "x-gzip": 31, "deflate": 47}
"""What we can unpack ourselves, a piece at a time, and how zlib is told so."""
# An encoded point, slash, percent or control sign: another program may read the path otherwise.
_ODD_PATH = re.compile(rb"%(?:2e|2f|5c|25|7f|[01][0-9a-f])|\\|//", re.IGNORECASE)


class Reply:
    def __init__(self, body: bytes) -> None:
        self.body = body
        self.hash = hashlib.sha256(body).hexdigest()

    def text(self) -> str:
        return self.body.decode("utf-8-sig", errors="replace")

    def json(self) -> Any:
        try:
            return json.loads(self.body)
        except ValueError:
            raise broken("the reply is not JSON") from None


class Outside:
    def __init__(
        self, settings: object, transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:  # fmt: skip
        self._settings, self._sleep = settings, sleep
        # A redirect could lead to an address that is not on the list, so none is followed.
        self._client = httpx.Client(
            transport=transport, timeout=TIMEOUT, follow_redirects=False, trust_env=False,
            headers={"User-Agent": AGENT, "Accept-Encoding": "identity"},
        )  # fmt: skip
        self._turns = {host: threading.Lock() for host in hosts()}
        # As if each was asked just now: a program that starts again and again keeps the pace too.
        self._last = dict.fromkeys(self._turns, time.monotonic())

    def secret(self, name: str) -> str:
        return secret(self._settings, name)

    def close(self) -> None:
        self._client.close()

    def get(
        self, url: str, params: Mapping[str, object] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Reply:  # fmt: skip
        return self._send("GET", url, params=params, headers=headers)

    def post(self, url: str, sent: dict, headers: Mapping[str, str] | None = None) -> Reply:
        return self._send("POST", url, json=sent, headers=headers)

    def form(self, url: str, sent: Mapping[str, str]) -> Reply:
        """The public form of a page, filled in as it stands there."""
        return self._send("POST", url, data=dict(sent))

    def _send(self, method: str, url: str, **more: Any) -> Reply:
        request = self._client.build_request(method, url, **more)
        _owner(request.url)
        host = request.url.host
        with self._turns[host]:
            self._wait(host, pace(host))
            until = time.monotonic() + MOST_SECONDS
            try:
                return _read(self._client.send(request, stream=True), until)
            except httpx.TimeoutException:
                raise Problem("timeout", "it did not answer in time", counts=True) from None
            except httpx.HTTPError as error:
                # Only the kind: the text of the error may hold the address with a key.
                name = type(error).__name__
                raise Problem(
                    "unreachable", f"it could not be reached ({name})", counts=True
                ) from None
            finally:
                self._last[host] = time.monotonic()

    def _wait(self, host: str, least: float) -> None:
        passed = time.monotonic() - self._last[host]
        if passed < least:
            self._sleep(least - passed)


def _owner(url: httpx.URL) -> Source:
    path = url.path
    source = owner(url.host, path)
    # A date range such as 2026-01-01..2026-02-01 has two points too, but is no step upwards.
    plain = (
        url.scheme == "https" and url.port is None and not url.userinfo
        and not {".", ".."} & set(path.split("/")) and path.isprintable()
        and not _ODD_PATH.search(url.raw_path.split(b"?")[0])
    )  # fmt: skip
    if not source or not plain:
        raise PermissionError(f"{url.host}{path[:60]} is not an address Finbuzz may open")
    return source


def _read(reply: httpx.Response, until: float) -> Reply:
    body = bytearray()
    try:
        _judge(reply)
        for part in _unpacked(reply):
            body += part
            if len(body) > MOST_BYTES:
                raise broken("the reply is far larger than expected")
            if time.monotonic() > until:
                raise Problem("timeout", "its reply took too long", counts=True)
    finally:
        reply.close()
    return Reply(bytes(body))


def _unpacked(reply: httpx.Response) -> Iterator[bytes]:
    """We ask for plain replies. One that is packed all the same is unpacked in bounded pieces: a
    few hundred bytes, packed twice, can hold hundreds of megabytes."""
    how = reply.headers.get("content-encoding", "").strip().lower()
    if how in ("", "identity"):
        yield from reply.iter_raw()
        return
    if how not in PACKED:
        raise broken("the reply is packed in a way we do not open")
    opener = zlib.decompressobj(PACKED[how])
    try:
        for part in reply.iter_raw():
            while part:
                yield opener.decompress(part, PIECE)
                part = opener.unconsumed_tail
        yield opener.flush(PIECE)
    except zlib.error:
        raise broken("the packed reply is damaged") from None
    if not opener.eof:
        raise broken("the packed reply is cut off")


def _judge(reply: httpx.Response) -> None:
    code = reply.status_code
    if code == 200:
        return
    if code in (400, 404, 422):
        raise not_there("it does not know this")
    if code == 429:
        asked = reply.headers.get("retry-after", "")
        rest = min(float(asked), 24 * HOUR) if asked.isdigit() else 15 * MINUTE
        raise Problem("too_many", "it asked us to slow down", rest=rest, counts=True)
    if code in REFUSED:
        # A refusal is respected: no other address, no disguise, no second try soon.
        raise Problem("refused", f"it refused the request ({code})", rest=6 * HOUR, counts=True)
    raise Problem("provider_error", f"it answered with an error ({code})", counts=True)
