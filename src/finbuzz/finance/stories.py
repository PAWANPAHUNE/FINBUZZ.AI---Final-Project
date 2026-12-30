"""Headlines as data: which ones tell the same event, of which kind, in which tone, how weighty.

Everything here is a fixed rule over words. It reads headlines, it never follows them.
Weight: market-news-analyst (claude-trading-skills).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from finbuzz.finance import notices

LONGEST = 220
TOGETHER = timedelta(days=3)
"""Reports of one event come within these days."""
_ALIKE, _ALIKE_KIND = 0.5, 0.25

KINDS: tuple[tuple[str, str], ...] = (
    ("results", r"results?\b.*\b(q[1-4]|quarter|fy\d+)|\bq[1-4]\b|\b(first|second|third|fourth)"
                r"[- ]quarter|\bnet (profit|loss)|\bpat\b|\bearnings\b|\bquarterly\b"),
    ("bonus or split", r"\bbonus (issue|shares?)|\bstock split|\bshare split|\bsplit\b"),
    ("dividend", r"\bdividends?\b"),
    ("buyback", r"\bbuy[- ]?back"),
    ("merger or stake", r"\bmerge[rs]?\b|\bacqui(re|res|red|sition)|\btakeover|\bstake\b|\bdemerger"
                        r"|\bopen offer"),
    ("order won", r"\border(s| win| book)?\b.*\b(worth|crore|cr|bags?|wins?|secures?)|\bbags?\b"
                  r"|\bcontract\b"),
    ("rating", r"\bupgrades?d?\b|\bdowngrades?d?\b|\btarget price|\bprice target|\bbrokerage"
               r"|\bcredit rating"),
    ("regulator or court", r"\bsebi\b|\brbi\b|\bcourt\b|\bnclt\b|\bpenalty\b|\bfined?\b|\bprobe"
                           r"|\braid(s|ed)?\b|\bban(s|ned)?\b|\bshow[- ]cause|\bnotice\b|\bgst\b"),
    ("people", r"\bceo\b|\bcfo\b|\bchairman|\bmanaging director|\bresign|\bsteps? down|\bappoint"),
    ("money raised", r"\bqip\b|\bfundrais|\braises? (rs|₹|inr|\$)|\brights issue|\bipo\b"
                     r"|\bpledge"),
    ("policy and economy", r"\brepo rate|\binflation|\bcpi\b|\bgdp\b|\bbudget\b|\biip\b|\btariff"),
)  # fmt: skip
_KINDS = tuple((name, re.compile(rule)) for name, rule in KINDS)


def _list(words: str) -> frozenset[str]:
    return frozenset(words.split())


_GOOD = _list("""
    rise rises rose jump jumps jumped surge surges surged gain gains gained soar soars
    soared rally rallies up higher high record beat beats strong growth grows grew win wins
    won bags secures upgrade upgrades upgraded profit approval approved approves expands
    improves improved outperform buyback bonus dividend boost boosts robust recovers
    recovery
""")
_BAD = _list("""
    fall falls fell drop drops dropped slump slumps slumped plunge plunges plunged decline
    declines declined down lower low miss misses missed weak loss losses cut cuts downgrade
    downgrades downgraded probe raid penalty fined fine fraud default defaults resigns
    resign quits ban banned slips slipped tumbles tumbled crash crashes crashed warns
    warning lawsuit delay delays delayed shrinks shrank recall strike notice pledge
""")
_TURN = _list("""
    no not never without denies denied deny halts ends despite
""")
_QUIET = _list("""
    a an the of in on at to for from by with and or as is are was be its it this that after
    over amid says said new share shares stock stocks ltd limited india indian company firm
    rs inr crore cr per cent pc percent check details here why what how today news live
    updates update
""")
_SAME = {
    "pat": "profit", "earnings": "profit", "results": "profit", "result": "profit",
    "rises": "rise", "rose": "rise", "up": "rise", "jumps": "rise", "jumped": "rise",
    "climbs": "rise", "grows": "rise", "grew": "rise", "surges": "rise", "gains": "rise",
    "falls": "fall", "fell": "fall", "down": "fall", "drops": "fall", "slips": "fall",
    "declines": "fall", "slumps": "fall", "cuts": "cut", "wins": "win", "bags": "win",
    "secures": "win", "orders": "order", "contract": "order", "buys": "acquire",
    "acquires": "acquire", "acquired": "acquire", "acquisition": "acquire",
}  # fmt: skip
_QUARTER = re.compile(r"\bq([1-4])\b|\b(first|second|third|fourth)[- ]quarter")
_NAMED = {"first": "1", "second": "2", "third": "3", "fourth": "4"}
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_PAGE = re.compile(
    r"\boption chain\b|\boutlook for the week\b|\b(?:share|stock) price (?:today|live)$", re.I
)
"""Headlines of pages that stand there every day: quotes and tables, and nothing that happened."""
_OUTLET = re.compile(r"\s+[-|–]\s+[^-|–]{2,40}$")

Tone = Literal["good", "bad", "mixed", "not clear"]


@dataclass(frozen=True)
class Told:
    """One headline from one place."""

    title: str
    link: str
    at: datetime
    who: str
    symbols: tuple[str, ...] = ()
    kind: str = ""
    own: frozenset[str] = frozenset()
    """Words that name the company. They say nothing of which event it is."""
    timed: bool = True
    """False: only the day is known, and `at` is its last moment."""
    text: str = ""
    """The words of a notice. Its title is one of a few fixed ones, so only they tell two apart."""

    @property
    def shown(self) -> str:
        """The title, and for a notice what the exchange's sentence adds to it."""
        more = notices.detail(self.title, self.text) if self.kind == notices.NOTICE else ""
        cut = f"{more[: LONGEST - 1]}…" if len(more) > LONGEST else more
        return f"{self.title}: {cut}" if cut else self.title

    @property
    def event(self) -> str:
        """A notice names its subject in fixed words, which need rules of their own."""
        read = notices.kind_of if self.kind == notices.NOTICE else kind_of
        return read(self.title)

    @property
    def routine(self) -> bool:
        if _PAGE.search(_OUTLET.sub("", self.title)):
            return True
        return self.kind == notices.NOTICE and notices.routine(self.title)


@dataclass(frozen=True)
class Story:
    """One event, with everybody who told it, first report first."""

    told: tuple[Told, ...]
    kind: str
    tone: Tone

    @property
    def first(self) -> Told:
        return self.told[0]

    @property
    def symbols(self) -> tuple[str, ...]:
        return tuple(sorted({s for t in self.told for s in t.symbols}))

    @property
    def routine(self) -> bool:
        return all(t.routine for t in self.told)

    @property
    def official(self) -> bool:
        return any(t.kind == notices.NOTICE for t in self.told)


def plain(title: str) -> str:
    """Lower case, without the name of the outlet at the end."""
    text = _OUTLET.sub("", " ".join(title.split())).lower().replace(",", "")
    return text.replace("₹", "rs ").replace("’", "'")


def words(title: str) -> frozenset[str]:
    found = re.findall(r"[a-z][a-z&']+|\d+(?:\.\d+)?", plain(title))
    return frozenset(_SAME.get(w, w) for w in found if w not in _QUIET)


def kind_of(title: str) -> str:
    text = plain(title)
    return next((name for name, rule in _KINDS if rule.search(text)), "other")


def tone(title: str) -> Tone:
    """Counts good and bad words. A turning word before one, such as "not", swaps it."""
    good = bad = 0
    turned = False
    for word in re.findall(r"[a-z]+", plain(title)):
        if word in _TURN:
            turned = True
            continue
        up, down = word in _GOOD, word in _BAD
        good, bad = good + (down if turned else up), bad + (up if turned else down)
        turned = turned and not (up or down)
    if good and bad:
        return "mixed"
    return "good" if good else "bad" if bad else "not clear"


def _quarters(title: str) -> set[str]:
    return {a or _NAMED[b] for a, b in _QUARTER.findall(plain(title))}


def _numbers(title: str) -> set[str]:
    text = _QUARTER.sub(" ", plain(title))
    return {n for n in _NUMBER.findall(text) if len(n) > 1}


# What keeps two reports apart however many words they share: a stage, a denial, a role, a coming
# or a going.
_AHEAD = re.compile(
    r"\bto (announce|declare|report|consider|meet|approve|discuss|raise|sell|buy|acquire|launch|"
    r"invest|step down|resign)\b|\bwill\b|\bmay\b|\bmight\b|\bcould\b|\bplans?\b|\bplanning\b"
    r"|\bahead of\b|\bpreview\b|\bexpected\b|\blikely\b|\bset to\b|\bawaits?\b|\bschedules?\b"
    r"|\bin talks\b|\b(results?|record) date\b"
)
_DENIED = re.compile(
    r"\bden(y|ies|ied)\b|\brules? out\b|\bruled out\b|\brefutes?\b|\bcalls? off\b|\bcalled off\b"
    r"|\bcancel(s|led|ed)?\b|\bscrap(s|ped)?\b|\bwithdraw(s|n)?\b|\bdismisses\b|\bno\b|\bnot\b"
    r"|\bclears\b|\bcleared\b|\bquash"
)
_UP = re.compile(
    r"\b(rise[sn]?|rose|jump\w*|surge\w*|gain\w*|soar\w*|climb\w*|grow[sn]?|grew|"
    r"rall(y|ies|ied)|up|higher)\b"
)
_DOWN = re.compile(
    r"\b(falls?|fell|fallen|drop\w*|slump\w*|plunge\w*|decline\w*|down(?! as\b)|"
    r"lower|slip\w*|tumbl\w*|crash\w*)\b"
)
_LEAVES = re.compile(
    r"\bresign|\bsteps? down|\bquits?\b|\bexits?\b|\bretire|\bsacked\b|\bremoved\b"
)
_JOINS = re.compile(r"\bappoint|\bnamed?\b|\bnames\b|\bjoins?\b|\belevat")
_UNDOES = re.compile(
    r"\bsets? aside\b|\brevok\w*|\blift(s|ed)?\b|\boverturn\w*|\brevers\w*|\bstay(s|ed)?\b"
    r"|\bquash\w*|\bwaiv\w*|\bsuspend\w*|\bwithdr[ae]w\w*|\breject\w*|\bdismiss\w*"
    r"|\bupholds?\b|\bupheld\b|\bterminat\w*|\brestor\w*|\breinstat\w*|\bresum\w*"
)
"""A report that undoes, stops or confirms is not the report of what it acts on."""
_AGAINST = tuple(
    (re.compile(one), re.compile(other))
    for one, other in (
        (r"\b(buys?|bought|buying|acquir\w*)\b",
         r"\b(sells?|sold|selling|offload\w*|divest\w*|pares?|trims?)\b"),
        (r"\b(wins?|won|bags?|secures?)\b", r"\b(loses?|lost|losing)\b"),
        (r"\bupholds?\b|\bupheld\b", r"\bstay(s|ed)?\b|\bsets? aside\b|\bquash\w*|\boverturn\w*"),
    )
)  # fmt: skip
"""Two doings that shut each other out."""
_ROLES = (
    (r"\bmanaging director\b|\bmd\b", "md"),
    (r"\bchief executive( officer)?\b|\bceo\b", "ceo"),
    (r"\bchief financial officer\b|\bcfo\b", "cfo"),
    (r"\bchief operating officer\b|\bcoo\b", "coo"),
    (r"\bchief technology officer\b|\bcto\b", "cto"),
    (r"\bchair(man|person|woman)?\b", "chair"),
    (r"\bpresident\b", "president"),
    (r"\bauditors?\b", "auditor"),
    (r"\bdirector\b", "director"),
)
_OF_ANY_EVENT = _list("""
    order win acquire profit rise fall cut net quarter board approves approve company announces
    announce declares declare results dividend buyback bonus split merger stake rating upgrade
    meet meets consider considers buy sell
    downgrade target price sebi rbi court penalty probe notice ceo cfo chief executive officer
    resign resigns appoint appoints appointed steps step worth bank rs crore
""")


def _roles(text: str) -> set[str]:
    found = set()
    for rule, role in _ROLES:
        if re.search(rule, text):
            found.add(role)
            text = re.sub(rule, " ", text)
    return found


def _apart_by_meaning(a: str, b: str) -> bool:
    one, other = plain(a), plain(b)
    if bool(_AHEAD.search(one)) != bool(_AHEAD.search(other)):
        return True
    if bool(_DENIED.search(one)) != bool(_DENIED.search(other)):
        return True
    if bool(_UNDOES.search(one)) != bool(_UNDOES.search(other)) or _against(one, other):
        return True
    ways = [(bool(_UP.search(t)), bool(_DOWN.search(t))) for t in (one, other)]
    if {tone(a), tone(b)} == {"good", "bad"} or set(ways) == {(True, False), (False, True)}:
        return True
    roles = _roles(one), _roles(other)
    if all(roles) and roles[0] != roles[1]:
        return True
    moves = [(bool(_LEAVES.search(t)), bool(_JOINS.search(t))) for t in (one, other)]
    return all(any(m) for m in moves) and moves[0] != moves[1]


def _against(one: str, other: str) -> bool:
    for this, that in _AGAINST:
        ways = [(bool(this.search(t)), bool(that.search(t))) for t in (one, other)]
        if set(ways) == {(True, False), (False, True)}:
            return True
    return False


def same(a: Told, b: Told) -> bool:
    """Do both tell one event? In doubt they stay apart: two lines are better than a lost one."""
    if abs(a.at - b.at) > TOGETHER:
        return False
    if a.symbols and b.symbols and not set(a.symbols) & set(b.symbols):
        return False
    if a.kind == b.kind == notices.NOTICE:
        # Companies send one notice under two subjects. Words that only repeat the subject are the
        # same for two events, so those must also be of one day.
        says = notices.detail(a.title, a.text) and notices.detail(b.title, b.text)
        return a.text == b.text and bool(says or (a.title, a.at) == (b.title, b.at))
    quarters = _quarters(a.title), _quarters(b.title)
    if all(quarters) and not quarters[0] & quarters[1]:
        return False
    one, other = words(a.title), words(b.title)
    if not one or not other:
        return a.link == b.link
    if _apart_by_meaning(a.title, b.title):
        return False
    shared = len(one & other) / min(len(one), len(other))
    kinds = a.event, b.event
    share_symbol = bool(set(a.symbols) & set(b.symbols))
    if share_symbol and kinds[0] == kinds[1] == "results":
        return True
    figures = _numbers(a.title), _numbers(b.title)
    if all(figures) and not figures[0] & figures[1]:
        return False
    company = a.own | b.own | {w for s in a.symbols + b.symbols for w in words(s)}
    x, y = (w - company - _OF_ANY_EVENT - figures[0] - figures[1] for w in (one, other))
    # Different names or things, and no figure in common: two orders, two people.
    if x and y and not x & y and not figures[0] & figures[1]:
        return False
    if share_symbol and kinds[0] == kinds[1] != "other":
        return shared >= _ALIKE_KIND
    # Without a common share only nearly the same words count.
    return (
        len(one & other) / len(one | other) >= _ALIKE
        if share_symbol
        else (len(one & other) / len(one | other) >= 0.7)
    )


def stories(told: Iterable[Told]) -> list[Story]:
    """One entry for each event, newest first."""
    groups: list[list[Told]] = []
    for item in sorted(told, key=lambda t: (t.at, t.who, t.title)):
        home = next((g for g in groups if same(g[0], item)), None)
        if home is None:
            groups.append([item])
        elif all((t.who, t.link or t.title) != (item.who, item.link or item.title) for t in home):
            home.append(item)
    made = [Story(tuple(g), _agreed([t.event for t in g]), _tone(g)) for g in groups]
    return sorted(made, key=lambda s: s.first.at, reverse=True)


def _agreed(kinds: Sequence[str]) -> str:
    return next((k for k in kinds if k != "other"), "other")


def _tone(told: Sequence[Told]) -> Tone:
    clear = {t for t in (tone(x.title) for x in told) if t != "not clear"}
    if not clear:
        return "not clear"
    return clear.pop() if len(clear) == 1 else "mixed"


# How weighty

Bands = Sequence[tuple[float, int]]
"""Percent of the day's move, and the points for it: 10 severe, 7 major, 4 moderate, 2 minor."""
INDEX: Bands = ((2, 10), (1, 7), (0.5, 4), (0.2, 2))
SECTOR: Bands = ((5, 10), (3, 7), (1, 4))
SHARE: Bands = ((10, 10), (5, 7), (2, 4))
FORWARD = {"new direction": 0.5, "confirms": 0.25, "single event": 0.0, "against": -0.25}


@dataclass(frozen=True)
class Weight:
    points: int
    breadth: float
    forward: float

    @property
    def score(self) -> float:
        return round(self.points * self.breadth * (1 + self.forward), 2)


def _points(move: float | None, bands: Bands, least: int) -> int:
    if move is None:
        return 0
    return next((p for limit, p in bands if abs(move) >= limit), least)


def weigh(
    share: float | None, sector: float | None, index: float | None, others: int = 0,
    forward: str = "single event",
) -> Weight:  # fmt: skip
    """`others`: further kinds of assets, such as gold, that moved at least moderately that day.

    A share that moved 10% without its index is worth 7 points, as in the original's example. The
    original writes the last step as a sum in one place and multiplies in its examples; this
    multiplies.
    """
    of_share = _points(share, SHARE, 2)
    if of_share == 10 and abs(index or 0.0) < 0.2:
        of_share = 7
    points = max(of_share, _points(sector, SECTOR, 2), _points(index, INDEX, 1))
    wide = abs(index or 0.0) >= 0.5
    if wide and others >= 2:
        breadth = 3.0
    elif wide and others == 1:
        breadth = 2.0
    elif abs(sector or 0.0) >= 1:
        breadth = 1.5
    else:
        breadth = 1.0
    return Weight(points, breadth, FORWARD[forward])
