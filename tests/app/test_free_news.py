"""News that names Indian shares: Google News, four papers and the notices of the exchange."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from finbuzz.data.adapters.feeds import INDIA
from finbuzz.data.company_names import around, company
from finbuzz.data.contracts import NewsItem
from finbuzz.data.engine import Engine
from finbuzz.data.found import Found, NewsRow
from finbuzz.data.registry import sources
from finbuzz.data.tagging import tagged
from finbuzz.finance import notices
from finbuzz.finance.stories import Told, stories

from .data_help import Web, fetching, market, web  # noqa: F401
from .fake_data import FakeData
from .market_data import small_market
from .service_help import run_capability
from .test_data_adapters import ask
from .test_free_files import sample
from .test_news import answer, table

GOOGLE = "news.google.com/rss/search"
NSE = "nsearchives.nseindia.com/content/RSS/"
PAPERS = {"economic_times": ("economictimes.indiatimes.com/", "et.xml"),
          "mint": ("www.livemint.com/", "mint.xml"),
          "businessline": ("www.thehindubusinessline.com/", "bl.xml"),
          "cnbctv": ("www.cnbctv18.com/", "cnbc.xml")}  # fmt: skip


def test_google_gives_the_paper_and_only_headlines_that_name_the_company(web, tmp_path) -> None:
    web.on(GOOGLE, sample("google.xml"))
    found = ask(web, tmp_path, "google_news", "news", "INFY", market="IN", name="Infosys Limited")
    told = {n.title: n for n in found.news}
    one = told["Trained but unallocated: Infosys employees face prolonged bench periods"]
    assert (one.publisher, one.symbols, one.text) == ("BusinessLine", ("INFY",), "")
    assert one.published_at.tzinfo and one.link.startswith("https://news.google.com/")
    assert not any(t.endswith(f" - {n.publisher}") for t, n in told.items())
    assert web.requests[0].url.params["q"] == '"Infosys" (share OR stock OR results) when:7d'
    other = ask(web, tmp_path, "google_news", "news", "TCS", market="IN",
                name="Tata Consultancy Services Limited")  # fmt: skip
    assert not other.news
    assert web.requests[1].url.params["q"] == '"Tata Consultancy Services" when:7d'


HELD = around(["Vedanta Ltd.", "Vedanta Aluminium Metal Ltd.", "Cyient Ltd.", "Cyient DLM Limited",
               "Bank of India", "Central Bank of India", "Siemens Ltd.", "ITC Ltd.",
               "Siemens Energy India Ltd.", "ITC Hotels Ltd.", "Reliance Industries Ltd.",
               "Reliance Power Ltd."])  # fmt: skip


@pytest.mark.parametrize(
    ("symbol", "name", "yes", "no"),
    [
        ("VEDL", "Vedanta Ltd.", "Vedanta shares rise", "Vedanta Aluminium announces a buyback"),
        ("CYIENT", "Cyient Ltd.", "Cyient wins an order", "Cyient DLM cuts its guidance"),
        ("BANKINDIA", "Bank of India", "Bank of India up", "Central Bank of India up"),
        ("SIEMENS", "Siemens Ltd.", "Siemens Q3 profit", "Siemens Energy Q3 profit"),
        ("ITC", "ITC Ltd.", "ITC gains", "ITC Hotels gains"),
        ("RELIANCE", "Reliance Industries Ltd.", "Reliance Industries up", "Reliance Power up"),
        ("SBIN", "State Bank of India", "SBI raises its rate", "SBI Securities prefers banks"),
    ],
)
def test_a_longer_name_of_another_company_is_not_this_one(symbol, name, yes, no) -> None:
    whose = company(symbol, name, HELD)
    assert whose.named_in(yes) and not whose.named_in(no)


def test_two_notices_of_one_subject_stay_two_when_their_words_differ() -> None:
    def notice(day: int, said: str) -> Told:
        return Told("L & T: General Updates", "", datetime(2026, 12, day, 23, 59, tzinfo=INDIA),
                    "NSE", ("LT",), notices.NOTICE, timed=False,
                    text=f"L & T has informed the Exchange about {said}")  # fmt: skip

    found = stories([notice(16, "a new office"), notice(17, "the death of its Chairman Emeritus"),
                     notice(18, "a new office")])  # fmt: skip
    assert [s.first.shown for s in found] == [
        "L & T: General Updates: the death of its Chairman Emeritus",
        "L & T: General Updates: a new office"]  # fmt: skip


def test_one_notice_under_two_subjects_is_one_and_bare_subjects_of_two_days_are_two() -> None:
    def notice(day: int, subject: str, said: str) -> Told:
        return Told(f"X Ltd: {subject}", "", datetime(2026, 12, day, 23, 59, tzinfo=INDIA), "NSE",
                    ("X",), notices.NOTICE, timed=False,
                    text=f"X Ltd has informed the Exchange about {said}")  # fmt: skip

    order = "the order of the tribunal"
    assert len(stories([notice(17, "Merger", order), notice(17, "Scheme", order)])) == 1
    assert len(stories([notice(17, "Acquisition", "Acquisition"),
                        notice(18, "Acquisition", "Acquisition")])) == 2  # fmt: skip


def test_the_same_headline_of_two_papers_is_kept_once(web, tmp_path) -> None:
    item = ("<item><title>Infosys wins an order - {0}</title><link>https://news.google.com/{0}"
            "</link><guid>{0}</guid><pubDate>Wed, 23 Dec 2026 1{1}:00:00 GMT</pubDate>"
            "<source url='https://x.example'>{0}</source></item>")  # fmt: skip
    feed = f"<rss><channel>{item.format('Mint', 1)}{item.format('PTI', 2)}</channel></rss>"
    web.on(GOOGLE, feed)
    found = ask(web, tmp_path, "google_news", "news", "INFY", market="IN", name="Infosys Limited")
    assert [(n.title, n.publisher) for n in found.news] == [("Infosys wins an order", "Mint")]


@pytest.mark.parametrize("source", PAPERS)
def test_a_paper_gives_headlines_with_their_time_and_no_text(web, tmp_path, source) -> None:
    host, file = PAPERS[source]
    web.on(host, sample(file))
    found = ask(web, tmp_path, source, "news")
    assert len(found.news) >= 3
    for row in found.news:
        assert row.link.startswith("https://") and not row.text and row.symbols == ()
        assert row.published_at.astimezone(INDIA).date() == date(2026, 12, 25)
        assert row.publisher == sources()[source].title


def test_a_hostile_feed_is_refused(web, tmp_path) -> None:
    web.on("www.livemint.com/", '<!DOCTYPE x [<!ENTITY a "b">]><rss><item>&a;</item></rss>')
    with pytest.raises(Exception, match="cannot be read"):
        ask(web, tmp_path, "mint", "news")


def test_a_notice_of_the_exchange_says_what_happened(web, tmp_path) -> None:
    web.on(f"{NSE}Corporate_action.xml", sample("nse_actions.xml"))
    found = ask(web, tmp_path, "nse_feed", "news", "actions")
    titles = [n.title for n in found.news]
    assert titles[0] == ("Can Fin Homes Limited: INTERIM DIVIDEND - RS 8.50 PER SHARE, "
                         "ex-date 29-Dec-2026")  # fmt: skip
    assert notices.kind_of(titles[0]) == "dividend"
    assert notices.kind_of(titles[2]) == "bonus or split"
    assert len({n.id for n in found.news}) == 3, "they all link to one page"


def rows(*titles: str) -> Found:
    at = datetime(2026, 12, 24, 10, tzinfo=INDIA)
    return Found(news=[NewsRow(id=t, title=t, link="https://x.example/", published_at=at)
                       for t in titles])  # fmt: skip


def listed(market, symbol: str, name: str, index: str = "NIFTY500") -> None:
    market.execute(
        "INSERT INTO market.instruments (source, market, symbol, name, kind, currency) "
        "VALUES ('nse_files', 'IN', %s, %s, 'share', 'INR')", (symbol, name))  # fmt: skip
    if index:
        market.execute(
            "INSERT INTO market.members (source, index_name, symbol, since, known_to) "
            "VALUES ('nse_files', %s, %s, '2026-01-01', '2026-12-24')", (index, symbol),
        )  # fmt: skip


def test_headlines_get_the_shares_they_plainly_name(market, settings) -> None:
    for symbol, name in {"RAILTEL": "RailTel Corporation of India Limited", "TITAN":
                         "Titan Company Limited", "SBIN": "State Bank of India",
                         "IOC": "Indian Oil Corporation Limited"}.items():  # fmt: skip
        listed(market, symbol, name)
    listed(market, "TINY", "Tiny Limited", index="")
    with fetching(settings, Web()) as fetcher, fetcher.connect() as conn:
        found = tagged(conn, "mint", rows(
            "SBI and Titan rise", "A titan of industry", "SBI Life falls", "Tiny gains",
            "India's demand for Indian Oil imports"))  # fmt: skip
        official = tagged(
            conn,
            "nse_feed",
            rows("State Bank of India: INTEREST PAYMENT", "SBI: DIVIDEND", "TINY LTD.: BONUS 1:1"),
        )
        asked = rows("SBI raises its rate", "SBI Life falls").news
        searched = Found(news=[n.model_copy(update={"symbols": ("SBIN",)}) for n in asked])
        other = tagged(conn, "google_news", searched)
    assert [n.symbols for n in found.news] == [("SBIN", "TITAN"), (), (), (), ()]
    assert [n.symbols for n in official.news] == [("SBIN",), (), ("TINY",)]
    assert [(n.title, n.symbols) for n in other.news] == [("SBI raises its rate", ("SBIN",))]


def test_the_engine_asks_all_of_them_for_an_indian_share(db, settings, market, web) -> None:
    listed(market, "INFY", "Infosys Limited")
    now = datetime.now(INDIA).strftime("%a, %d %b %Y %H:%M:%S +0530")
    fresh = "<rss><channel><item><title>{} - A</title><link>https://a.example/{}</link>" \
            f"<pubDate>{now}</pubDate><source>A</source></item></channel></rss>"  # fmt: skip
    web.on(GOOGLE, fresh.format("Infosys wins", 1))
    web.on("www.livemint.com/", fresh.format("Infosys and Wipro fall", 2))
    with fetching(settings, web):
        told = Engine(db, wait=10).news(["INFY"], days=3)
    assert {(n.title, n.publisher) for n in told} >= {("Infosys wins", "A")}
    assert any(n.title.startswith("Infosys and Wipro") for n in told)
    asked = set(web.asked)
    assert any(a.startswith(NSE) for a in asked) and any("cnbctv18" in a for a in asked)


@pytest.mark.parametrize(
    ("title", "kind", "routine"),
    [("X Limited: Trading Window", "other", True),
     ("X Limited: Copy of Newspaper Publication", "other", True),
     ("X Limited: Credit Rating", "rating", False),
     ("X Limited: Bagging/Receiving of orders/contracts", "order won", False),
     ("X Limited: Outcome of Board Meeting", "other", False),
     ("Rights Limited: Resignation", "people", False)],
)  # fmt: skip
def test_the_kind_comes_from_the_subject_and_not_from_the_name(title, kind, routine) -> None:
    assert (notices.kind_of(title), notices.routine(title)) == (kind, routine)


def test_one_word_names_are_searched_with_a_market_word() -> None:
    assert company("TITAN", "Titan Company Limited").common
    assert not company("TCS", "Tata Consultancy Services Limited").common


# What a person sees


def notice(fake: FakeData, title: str, back: int, symbol: str = "IT0") -> NewsItem:
    at = datetime.combine(fake.today - timedelta(back), datetime.max.time(), INDIA)
    return NewsItem(id=title, title=f"Some Name Limited: {title}", published_at=at, link="",
                    symbols=(symbol,), kind="announcement", timed=False, publisher="NSE",
                    source=fake.ref("news"))  # fmt: skip


@pytest.fixture
def fake() -> FakeData:
    held = small_market()
    held._news = [notice(held, "Trading Window", 1), notice(held, "Credit Rating", 2),
                  notice(held, "Acquisition", 1, "PHARMA1")]  # fmt: skip
    return held


def test_a_notice_counts_by_its_symbol_and_routine_ones_come_last(db, founder, fake) -> None:
    given = {"symbols": ["IT0"], "on": str(fake.today)}
    held = answer(run_capability(db, founder, "news.monitor", given, data=fake))
    events = table(held, "Events, the weightiest first")["rows"]
    assert [r[2] for r in events] == ["rating", "other"]
    assert events[0][1] == f"{fake.today - timedelta(2):%d %b %Y}", "no time is made up"
    assert events[1][4].endswith("Trading Window")


def test_a_notice_is_new_only_once(db, founder, fake) -> None:
    given = {"symbols": ["IT0"], "on": str(fake.today)}
    first = answer(run_capability(db, founder, "news.new", given, data=fake))
    again = answer(run_capability(db, founder, "news.new", given, data=fake))
    assert (first["data"]["new"], again["data"]["new"]) == (2, 0)
    fake._news.append(notice(fake, "Credit Rating", 0))
    third = answer(run_capability(db, founder, "news.new", given, data=fake))
    assert third["data"]["new"] == 1, "the same subject on another day is another notice"
