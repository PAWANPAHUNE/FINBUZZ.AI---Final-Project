"""Loaded by Python at start-up when this folder is on PYTHONPATH.

Sends every FMP request made through `requests` to the local Finbuzz gateway and refuses every
other host. Upstream files are not changed.
"""

import os
from urllib.parse import urlsplit, urlunsplit

import requests

GATEWAY = urlsplit(os.environ["FINBUZZ_GATEWAY"])
REDIRECTED_HOSTS = {"financialmodelingprep.com"}
_original_send = requests.Session.send


def _send(self, request, **kwargs):
    url = urlsplit(request.url)
    if url.hostname not in REDIRECTED_HOSTS:
        raise requests.ConnectionError(f"blocked by Finbuzz egress policy: {url.hostname}")
    path = GATEWAY.path.rstrip("/") + url.path
    request.url = urlunsplit((GATEWAY.scheme, GATEWAY.netloc, path, url.query, ""))
    request.headers["X-Finbuzz-Run"] = os.environ.get("FINBUZZ_RUN_ID", "")
    return _original_send(self, request, **kwargs)


requests.Session.send = _send
