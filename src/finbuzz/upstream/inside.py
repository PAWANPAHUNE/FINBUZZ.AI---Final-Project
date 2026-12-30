"""Runs in the closed box, before an original script. The script itself is not changed.

When Finbuzz has prepared replies, every web request of the script is answered from them. The
network stays closed either way. A request without a prepared reply gets "404" and is written down.
"""

import atexit
import io
import json
import os
import runpy
import shutil
import sys
import time
import urllib.request
from email.message import Message
from urllib.error import HTTPError
from urllib.parse import parse_qsl, urlencode, urlsplit
from urllib.response import addinfourl

SECRET = {"apikey", "api_key", "token"}
NOTHING = json.dumps({"Error Message": "Finbuzz has no reply for this request"})
unanswered = []


def find(replies, url):
    parts = urlsplit(url)
    asked = dict(parse_qsl(parts.query))
    place = f"{parts.hostname}{parts.path}"
    if "," not in asked.get("symbol", ""):
        return match(replies, place, asked) or missing(place, asked)
    # One request for several symbols: the rows of each, as the real service does.
    each = [(s, match(replies, place, {**asked, "symbol": s})) for s in asked["symbol"].split(",")]
    rows = [row for _, found in each if found for row in json.loads(found[1])]
    for symbol, found in each:
        if not found:
            missing(place, {**asked, "symbol": symbol})
    return (200, json.dumps(rows)) if rows else (404, NOTHING)


def match(replies, place, asked):
    for reply in replies:
        if reply["url"].removeprefix("https://") == place and all(
            asked.get(k) == str(v) for k, v in reply.get("params", {}).items()
        ):
            return reply.get("status", 200), body(reply, asked)
    return None


def missing(place, asked):
    shown = {k: v for k, v in asked.items() if k.lower() not in SECRET}
    unanswered.append(f"{place}?{urlencode(shown)}" if shown else place)
    return 404, NOTHING


def body(reply, asked):
    held = reply["body"]
    if isinstance(held, str):
        return held
    if reply.get("by_date"):
        low, high = asked.get("from", ""), asked.get("to", "~")
        held = [row for row in held if low <= row["date"][:10] <= high]
    return json.dumps(held)


def answer(replies):
    """Both ways the scripts use the web: requests and urllib."""
    try:
        import requests
    except ImportError:
        requests = None

    def send(session, request, **_):
        status, text = find(replies, request.url)
        made = requests.Response()
        made.status_code, made._content = status, text.encode()
        made.url, made.request, made.encoding = request.url, request, "utf-8"
        return made

    def open_url(opener, request, data=None, timeout=None):
        url = request if isinstance(request, str) else request.full_url
        status, text = find(replies, url)
        if status >= 400:
            raise HTTPError(url, status, "no prepared reply", Message(), io.BytesIO(text.encode()))
        return addinfourl(io.BytesIO(text.encode()), Message(), url, status)

    if requests:
        requests.Session.send = send
    urllib.request.OpenerDirector.open = open_url
    # The pauses between requests protect a real server.
    time.sleep = lambda _: None
    os.environ["FMP_API_KEY"] = "prepared-by-finbuzz"


def note(path):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(unanswered, file)


# Two upstream scripts would otherwise choose a real account.
os.environ["ALPACA_PAPER"] = "true"
script, prepared, log = sys.argv[1:4]
# Files the script changes, such as its own record from an earlier step, lie where it writes.
begin = os.path.join(script.split("/copy/skills/")[0], "begin")
if os.path.isdir(begin):
    shutil.copytree(begin, ".", dirs_exist_ok=True, copy_function=shutil.copyfile)
if prepared:
    with open(prepared, encoding="utf-8") as held:
        answer(json.load(held))
    atexit.register(note, os.path.abspath(log))
sys.argv = [script, *sys.argv[4:]]
sys.path[0] = os.path.dirname(os.path.abspath(script))
runpy.run_path(script, run_name="__main__")
