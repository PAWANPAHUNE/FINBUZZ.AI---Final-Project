"""News feeds. What they say is outside text: it is cleaned, cut and never followed."""

from __future__ import annotations

import hashlib
import html
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from finbuzz.data.adapters import adapter
from finbuzz.data.company_names import company
from finbuzz.data.found import Ask, Found, NewsRow, broken
from finbuzz.data.outside import Outside
from finbuzz.data.registry import sources

INDIA = ZoneInfo("Asia/Kolkata")
MOST_TEXT = 1500
RBI = {"press": "pressreleases_rss.xml", "notifications": "notifications_rss.xml"}
NSE = {
    "announcements": ("Online_announcements.xml", "announcement"),
    "results": ("Financial_Results.xml", "results"),
    "board_meetings": ("Board_Meetings.xml", "board_meeting"),
    "actions": ("Corporate_action.xml", "corporate_action"),
    "insider": ("Insider_Trading.xml", "insider_trade"),
}
MOST_RAW = 20_000
"""Of one field, before it is cleaned."""
_TAG = re.compile(r"<(?:(script|style)\b|[a-z/!?])", re.IGNORECASE)
_ENDS = {name: re.compile(f"</{name}", re.IGNORECASE) for name in ("script", "style")}
_SEBI_DAY = re.compile(r"^(\d{1,2} \w{3}),? (\d{4})")
_FORMS = ("%a, %d %b %Y %H:%M:%S", "%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y")


def plain(text: str | None, most: int = MOST_TEXT) -> str:
    """Words only: no tags, no addresses hidden in them, no long spaces."""
    bare = _without_tags((text or "")[:MOST_RAW])
    try:
        bare = html.unescape(bare)
    except ValueError:  # a character with a number of thousands of digits
        bare = bare.replace("&", " ")
    return " ".join(_without_tags(bare).split())[:most]


def _without_tags(text: str) -> str:
    """Goes through the text once. What follows a tag that never ends is dropped."""
    kept, at = [], 0
    while tag := _TAG.search(text, at):
        kept.append(text[at : tag.start()])
        inside = tag.end()
        if tag[1]:
            end = _ENDS[tag[1].lower()].search(text, inside)
            inside = end.end() if end else len(text)
        close = text.find(">", inside)
        at = close + 1 if close >= 0 else len(text)
    return " ".join([*kept, text[at:]])


def moment(text: str) -> datetime | None:
    """A feed without a zone is an Indian official one: Indian time."""
    text = text.strip()
    if match := _SEBI_DAY.match(text):
        text = f"{match[1].replace(' ', '-')}-{match[2]}"
    for form in _FORMS:
        try:
            return datetime.strptime(text, form).replace(tzinfo=INDIA)
        except ValueError:
            continue
    try:
        made = parsedate_to_datetime(text)
    except (ValueError, TypeError):
        return None
    return made if made.tzinfo else made.replace(tzinfo=UTC)


def read_feed(body: bytes, symbols: tuple[str, ...] = (), kind: str = "news") -> list[NewsRow]:
    try:
        root = ElementTree.fromstring(body.lstrip(b"\xef\xbb\xbf \r\n"))
    except (ElementTree.ParseError, DefusedXmlException, ValueError):
        raise broken("the feed cannot be read") from None
    items = list(root.iter("item"))
    found = [made for item in items if (made := _item(item, symbols, kind))]
    if items and not found:
        raise broken("no item of the feed has a title, a link and a day")
    return found


def _item(item, symbols: tuple[str, ...], kind: str) -> NewsRow | None:
    title, link = plain(item.findtext("title"), 300), (item.findtext("link") or "").strip()
    at = moment(item.findtext("pubDate") or "")
    if not (title and at) or not link.startswith("https://"):
        return None
    name = item.findtext("guid") or f"{link} {title}"
    return NewsRow(
        id=hashlib.sha256(name.encode()).hexdigest()[:32], title=title, link=link,
        text=plain(item.findtext("description")), published_at=at, symbols=symbols, kind=kind,
        publisher=plain(item.findtext("source"), 100),
    )  # fmt: skip


@adapter("rbi_feed", "news")
def rbi(ask: Ask, web: Outside) -> Found:
    reply = web.get(f"https://www.rbi.org.in/{RBI[ask.key or 'press']}")
    return Found(news=read_feed(reply.body, kind="rbi"))


@adapter("sebi_feed", "news")
def sebi(ask: Ask, web: Outside) -> Found:
    return Found(news=read_feed(web.get("https://www.sebi.gov.in/sebirss.xml").body, kind="sebi"))


@adapter("nse_feed", "news")
def nse(ask: Ask, web: Outside) -> Found:
    """The title of an item is the company alone, and its page is the list of all companies. What
    happened is in the description, as `NAME:value |NAME:value`."""
    file, kind = NSE[ask.key or "announcements"]
    rows = read_feed(web.get(f"https://nsearchives.nseindia.com/content/RSS/{file}").body)
    return Found(news=[_told(r, kind) for r in rows])


def _told(row: NewsRow, kind: str) -> NewsRow:
    company, _, more = row.title.partition(" - Ex-Date:")
    parts = dict(re.findall(r"([A-Z][A-Z /\-]+?)\s*:\s*([^|]*)", row.text))
    if kind == "results":
        ended = parts.get("PERIOD ENDED", "").strip()
        said = f"Financial Results, {parts.get('RELATING TO', '').strip()}, period ended {ended}"
    elif kind == "corporate_action":
        said = f"{parts.get('PURPOSE', '').strip()}, ex-date {more.strip()}"
    else:
        said = " ".join(row.text.split("|")[0].split())[:150]
    title = f"{company.strip()}: {said.strip(' ,')}"
    name = f"{title} {row.published_at.isoformat()}"
    return row.model_copy(update={
        "id": hashlib.sha256(name.encode()).hexdigest()[:32], "title": title,
        "kind": "announcement", "publisher": "NSE",
    })  # fmt: skip


PAPERS = {
    "economic_times": "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
    "mint": "https://www.livemint.com/rss/markets",
    "businessline": "https://www.thehindubusinessline.com/markets/stock-markets/feeder/default.rss",
    "cnbctv": "https://www.cnbctv18.com/commonfeeds/v1/cne/rss/market.xml",
}


@adapter("economic_times", "news")
@adapter("mint", "news")
@adapter("businessline", "news")
@adapter("cnbctv", "news")
def paper(ask: Ask, web: Outside) -> Found:
    """Only the headline is kept, not the text below it."""
    rows = read_feed(web.get(PAPERS[ask.source]).body)
    title = sources()[ask.source].title
    return Found(news=[r.model_copy(update={"text": "", "publisher": title}) for r in rows])


GOOGLE = "https://news.google.com/rss/search"


@adapter("google_news", "news")
def google(ask: Ask, web: Outside) -> Found:
    """What a search finds for a name is often about something else. Only headlines that name the
    company are kept, and one of those that several papers copied from each other."""
    whose = company(ask.key, ask.name)
    asked = f'"{whose.query}" when:7d'
    if whose.common:
        asked = f'"{whose.query}" (share OR stock OR results) when:7d'
    reply = web.get(GOOGLE, {"q": asked, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    kept: dict[str, NewsRow] = {}
    for row in read_feed(reply.body, (ask.key,)):
        title = row.title.removesuffix(f" - {row.publisher}").strip()
        if whose.named_in(title):
            one = row.model_copy(update={"title": title, "text": ""})
            kept.setdefault(" ".join(re.findall(r"\w+", title.lower())), one)
    return Found(news=list(kept.values()))
