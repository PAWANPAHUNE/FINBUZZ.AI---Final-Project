"""Does something in the form stand for every word of the person?

A check that looks for known trouble is silent about words that it does not know, and "near
support" is then lost without a sign. So this goes the other way: a word is silent only when it
says nothing by itself, or when the form holds what it speaks of. Every other one is told.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import NamedTuple

from finbuzz.quant.formula import Call, Name
from finbuzz.services.strategy import meaning, readings, second
from finbuzz.services.strategy.found import FIGURES, RULES, Found, places_of
from finbuzz.services.strategy.said import MONTH, NAMED, WEEK, YEAR, is_short_sale, plain
from finbuzz.services.strategy.words import Draft

NEUTRAL = frozenset(re.findall(r"[^\s]+", """
    a an the this that these those there here it its it's them they their he she one ones each every
    any all everything both either own same i i'm i'd i'll i've me my mine we our us you your
    is are am be been being was were will would should shall can could may might must do does did
    done has have had having get gets got getting go goes going gone went come comes coming came
    make makes made making take takes taken taking use uses used using keep keeps keeping kept
    put puts putting let lets give gives set sets want wants like need needs try start begin
    of to in on at for from by with into onto within as per than then so also too just only even
    but and or if when whenever where while once whose which who what how because since till until
    after before during between through up down over under above below beyond beneath around about
    if's not no never don't do't doesn't isn't aren't won't nor neither without except unless avoid
    skip ignore exclude excluding outside out off back away inside
    buy buys buying bought purchase purchases purchased purchasing enter enters entry entries pick
    picks picking choose choosing chosen select selects selecting selected accumulate add adding
    sell sells selling sold sale sales exit exits exiting exited close closes closing closed book
    booking hold holds holding held position positions trade trades trading traded invest invests
    investing invested look looks looking find finds check checks checking review reviews reviewing
    share shares stock stocks scrip scrips company companies name names member members index list
    strategy strategies system plan rule rules idea setup signal signals screen screener scan method
    price prices priced level levels value values figure number quantity rate point ltp cmp
    money equal equally amount amounts worth size sized sizing weight weighted weights account
    capital portfolio percent per cent pct pc time times day days daily date session sessions bar
    bars trading chart basis delivery cash-market positional swing investment
    more less higher lower greater fewer bigger smaller larger least most maximum minimum max min
    exactly equals equal atleast atmost upto total-of
    is's still again-and-again now today todays today's tomorrow next first last past previous
    current currently latest new old recent recently ever always already when's day's
    stock's share's
    upward upwards downward downwards provided koi kaat chahe jis bane bana mile
    prev prior-to comes back baar bar-me us
    rises rise rising rose risen fall falls falling fell fallen drop drops dropped dropping dip dips
    dipped gain gains gained gaining climb climbs climbed jump jumps jumped move moves moved moving
    decline declines declined slide slid slips slip slipped touch touches touched touching hit hits
    hitting reach reaches reached reaching trigger triggers triggered cross crosses crossed crossing
    crossover break breaks breaking broke broken breakout go turn turns turned form forms formed
    forming becomes become turns happen happens remain remains stay stays staying
    please simple simply strongly weakly highly
    basically usual normal kind type sort based please pls plz ok okay hi hello
    whichever earlier later first comes true condition conditions met satisfied
    good for equally split divide divided ek do karo kar karna karke kare karein karte karta raha
    ho hai hain hua hui hue hota hoti hote tha thi the jaye jaaye jaye jata jati jate gaya gayi gaye
    jao aaye aata aati aate aa ja jab tab to toh agar yadi phir aur ya ki ke ka ko se me mein mai
    main par pe tak wala wale wali jo jinka jinke jinki jiska jiske jiski jin wo woh voh un unko
    unka unke unki us uska uske uski usko usse is iska iske iski isko isse inko ye yeh sab
    sabhi sabse
    bhi hi na nahi nahin mat bina baad pehle pahle andar bahar upar uper neeche niche nichay kam
    zyada jyada adhik barabar har ek rakho rakhna rakhein rakhe lo lena le lelo leke liya do dena de
    kharido kharid kharide kharidna kharidein khareedo khareede becho bech beche bechna bechein
    bechdo nikal nikalo nikle nikalna chalo chahiye wapas apna apne apni mere mera meri hum hamara
    gire gira giri girne girta gir girke badhe badha badhi badhne badhta badh bhaga bhage
    bhagi todkar
    tode toda todi tod chhue chhuye chhoo sirf tabhi jaise matlab yaani din dino saal kal aaj abhi
    lekin wait waiting itself otherwise warna hone hone-par kick out-of square dump tab-tak tabhi
    lagana lagao lagaye lagega
    dont doesnt isnt wont niklo tute toot toote tuta tut tutne agle agla andar-bahar kuch again
    among amongst longer long together saath count counted counts
    e.g i.e eg ie etc vs versus x
    """)) - {"cash"}  # fmt: skip
"""Words that ask for nothing by themselves. What "above" or "not" do is looked at elsewhere."""


class Held(NamedTuple):
    names: set[str]
    """Every function and price in the rules, those of a chosen reading too."""
    fields: set[str]
    numbers: set[int]
    words: set[str]


def _has(*names: str) -> Callable[[Held], bool]:
    return lambda held: bool({*names} & (held.names | held.fields))


def _every(count: int, field: str) -> Callable[[Held], bool]:
    """A month is 21 trading days, or the time from one choice to the next."""
    return lambda held: field in held.words or any(n and n % count == 0 for n in held.numbers)


_STOPS = ("stop_percent", "stop_atr", "trail_percent", "trail_atr")
_AVERAGES = ("sma", "ema", "volume_ratio", "zscore")
_RANKS = ("rank", "first")
_MOVES = ("change", "lag", "highest", "lowest", "rank", "first", "open")
TIED: tuple[tuple[re.Pattern, Callable[[Held], bool]], ...] = tuple(
    (re.compile(words), of)
    for words, of in (
        (r"stop|stoploss|stoplosses|sl|loss|losses|lose|loses|losing|lost|nuksan|ghata",
         _has(*_STOPS, "risk_percent")),
        (r"tsl|trail\w*|follow\w*", _has("trail_percent", "trail_atr")),
        (r"targets?|tgt|tp|profits?|munafa|fayda",
         _has("target_percent", "volatility_target_percent")),
        (r"risk\w*|jokhim", _has("risk_percent")),
        (r"rsi", _has("rsi")), (r"macd|histogram", _has("ema")), (r"zero", _has("ema", "change")),
        (r"signal|line", _has("ema", "stdev")),
        (r"atr", _has("atr", "stop_atr", "trail_atr")), (r"true|range|ranges", _has("atr", "high")),
        (r"bollinger|bands?|middle|upper|deviations?|sigma", _has("stdev", "zscore")),
        (r"volumes?|turnover|liquid\w*|crores?|cr", _has("volume", "volume_ratio",
                                                          "most_of_volume_percent")),
        (r"d?ema|exponential|smoothed", _has("ema")),
        (r"[sd]?ma|average|averages|avg|ausat|mean", _has(*_AVERAGES)),
        (r"highs?|unch\w*|peak|top", _has("highest", "high", *_RANKS, "trail_percent",
                                            "trail_atr")),
        (r"lows?|bottom|nichl\w*", _has("lowest", "low", *_RANKS)),
        (r"open|opens|opened|opening|gap|gaps|gapped|khul\w*", _has("open")),
        (r"candles?", _has("open", "lag", "change")),
        (r"green|red|bullish|bearish", _has("open", "lag", "change")),
        (r"row|consecutive|straight|lagatar|running", _has("lag", "highest", "lowest")),
        (r"yesterday\w*|yesterday's|prior|ago|day-before", _has("lag", "change")),
        (r"best|worst|strongest|weakest|highest|lowest|biggest|largest|smallest|cheapest|gainers?|"
         r"losers?|winners?|rank\w*|strong(?!ly)\w*|weak(?!ly)\w*|perform\w*|priority|prefer\w*|leaders?",
         _has(*_RANKS, "highest", "lowest", "above_index", "change")),
        (r"momentum|returns?|change|changes|changed", _has("change", "rank")),
        (r"vol", _has("volume", "volume_ratio", "stdev", "atr", "volatility_target_percent",
                      "low_volatility")),
        (r"std|dev|sd|z|zscore", _has("stdev", "zscore")),
        (r"positive|negative", _has("ema", "change", "above_index")),
        (r"volatil\w*", _has("stdev", "atr", "low_volatility", "volatility_target_percent")),
        (r"calm\w*|steady", _has("stdev")),
        (r"oversold|overbought", _has("rsi", "stdev", "zscore")),
        (r"standard", _has("stdev", "zscore")), (r"golden|death", _has("sma", "ema")),
        (r"opposite|reverse|reversed|ulta|ulte", _has("sell_when", "sell_market")),
        (r"lag|lags|lagging|underperform\w*", _has("above_index")),
        (r"outperform\w*|beat|beats|beating|relative|strength", _has("above_index", "rsi")),
        (r"twice|double|triple|half", _has(*_MOVES, "volume_ratio", "volume", "weight_percent",
                                           "stdev", "risk_percent")),
        (r"consecutively|higher-high", _has("lag")),
        (r"brokerage|broker\w*|fees?|charges?|commission|costs?|costing|order|orders",
         _has("fee_per_order", "fee_percent", "slippage_percent", "price", "amount")),
        (r"slippage|slips", _has("slippage_percent")),
        (r"futures?|fut", _has("futures")),
        (r"rs|rupees?|rupaye|rupaiya|inr|dollars?|usd|paise|paisa|lakhs?|lacs?|k|thousand",
         _has("amount", "price", "close", "fee_per_order", "volume")),
        (r"nifty|banknifty|finnifty|sensex|nasdaq|s&p|s|p|dow|russell|market|bazaar|bazar",
         _has("index", "market")),
        (r"nse|bse|indian|india|us|american|equity|equities", lambda _: True),
        (r"week|weeks|weekly|wk|wks|w|hafte|hafta", _every(WEEK, "week")),
        (r"month|months|monthly|mahine|mahina|mahino", _every(MONTH, "month")),
        (r"quarter|quarters", _every(3 * MONTH, "quarter")),
        (r"year|years|yearly|yr|yrs|annual|annually|saal", _every(YEAR, "year")),
        (r"rebalanc\w*", _has("choose")),
        (r"|".join(f"{n}s?" for n in NAMED if n.endswith("day")), _has("weekday", "choose")),
        (r"|".join(n for n in NAMED if not n.endswith("day")), _has("month")),
        (r"sit|cash", _has("only_when")), (r"nearest|closest|near", _has("rank", "near_high")),
        (r"earliest|slowest", _has("at_least_days")),
    )
)  # fmt: skip
"""What a word speaks of: with none of these in the form it was lost."""

_WORD = re.compile(r"[^\W\d_]+(?:[.'&-][^\W\d_]+)*")
_AFTER_NUMBER = re.compile(r"(?<=\d)(?:st|nd|rd|th|k|l|x|d|w|m|y|cr|r)\b")
_ABOUT_SHARES = re.compile(r"it (?:stocks?|shares?|sector|companies)\b")
_SO_FAR = re.compile(r"trailing (?:\d|\w+ (?:month|year|week|day)|return)")
NONE_OF_IT = re.compile(
    r"(?:and |with |but )?(?:no|without|bina|"
    r"(?:dont|don't|do not) (?:keep|use|put|want|need)(?: an?y?)?) "
    r"(?:stop[- ]?loss|stop|sl|target)"
)
_NONE_OF = re.compile(
    r"\b(?:no|without|bina|(?:dont|don't|do not) (?:keep|use|put|want|need)"
    r"(?: an?y?)?) (?:stop[- ]?)?$"
)
_SHORT = re.compile(r"\bshort\w*\b")
_BESIDE = 2


def held_of(draft: Draft, found: Found) -> Held:
    trees = [read.tree for _, _, read in found.rules]
    names = {n.name for t in trees for n in meaning.every(t) if isinstance(n, (Call, Name))}
    names |= {n for _, raw, _ in found.rules for n in readings.used(raw)}
    fields = {n for n in (*FIGURES, *RULES, "index", "market", "choose", "futures")
              if getattr(draft, n)}  # fmt: skip
    if draft.shares:
        fields.add("shares")
    numbers = {int(v) for t in trees for v, role in meaning.with_role(t) if role}
    numbers |= {int(held.value) for n in ("after_days", "at_least_days")
                if (held := getattr(draft, n))}  # fmt: skip
    return Held(names, fields, numbers, {draft.choose.every} if draft.choose else set())


_PHRASES = (
    (re.compile(r"\b(?:inside|outside|mother) (?:bar|day|candle)\b"),
     lambda held: {"high", "low"} <= held.names),
    (re.compile(r"\b(?:all[- ]time|life[- ]?time|life) (?:high|low)s?\b|\bath\b"), lambda _: False),
)  # fmt: skip
"""Small words that together name something."""


def lost(found: Found, draft: Draft) -> list[str]:
    """The words that nothing in the form stands for, each with the small ones around it."""
    whole, held = found.whole, held_of(draft, found)
    apart = [*draft.left_over, *(c.words for c in draft.cannot), *(s.words for s in draft.shares)]
    apart += [i.words for i in (draft.index, draft.market) if i]
    places = [p for text in apart for p in places_of(plain(text).strip(" .,;:\"'"), whole)]
    places += [p for name in {n for _, raw, _ in found.rules for n in readings.used(raw)}
               if (said := readings.by_name(name).said) for p in _spans(said, whole)]  # fmt: skip
    places += [s.at for s in found.said]
    asked = (readings.get(id).said for id in ("equal-money", "weekly-chart", "hold-long"))
    places += [p for said in asked if said for p in _spans(said, whole)]
    if is_short_sale(whole):
        places += _spans(_SHORT, whole)
    told, marks = [], []
    for hit in _WORD.finditer(whole):
        if any(p[0] < hit.end() and hit.start() < p[1] for p in places):
            marks.append((hit, "there"))
        elif _is_there(hit, whole, held):
            is_small = hit[0] in NEUTRAL
            marks.append((hit, "small" if is_small else "there"))
        else:
            marks.append((hit, "lost"))
    for at, (_, mark) in enumerate(marks):
        if mark != "lost":
            continue
        first = last = at
        while (
            first > 0
            and at - first < _BESIDE
            and marks[first - 1][1] == "small"
            and (_joins(whole, marks[first - 1][0], marks[first][0]))
        ):
            first -= 1
        while (
            last + 1 < len(marks)
            and marks[last + 1][1] == "lost"
            and (_joins(whole, marks[last][0], marks[last + 1][0]))
        ):
            last += 1
        if told and marks[first][0].start() < told[-1][1]:
            told[-1] = (told[-1][0], max(told[-1][1], marks[last][0].end()))
        else:
            told.append((marks[first][0].start(), marks[last][0].end()))
    phrases = [
        hit[0] for pattern, of in _PHRASES if not of(held) for hit in pattern.finditer(whole)
    ]
    return list(dict.fromkeys([*phrases, *(whole[a:b] for a, b in told)]))


def _spans(pattern: re.Pattern, whole: str) -> list[tuple[int, int]]:
    return [m.span() for m in pattern.finditer(whole)]


def _joins(whole: str, one: re.Match, other: re.Match) -> bool:
    return not re.search(r"[.,;:!?\d]", whole[one.end() : other.start()])


def _is_there(hit: re.Match, whole: str, held: Held) -> bool:
    word = hit[0]
    if _ABOUT_SHARES.match(whole, hit.start()) and not re.search(
        r"(?:if|when|jab) $", whole[: hit.start()]
    ):
        return False
    if (
        _SO_FAR.match(whole, hit.start())
        or _NONE_OF.search(whole[: hit.start()])
        and (word in ("stop", "stoploss", "sl", "loss", "target") and not held.fields & {*_STOPS})
    ):
        return True
    if word == "range" and second.BETWEEN.search(whole):
        return True
    for pattern, of in TIED:
        if pattern.fullmatch(word):
            return of(held)
    if word in NEUTRAL or len(word) == 1:
        return True
    return "-" in word and all(_is_there(_WORD.match(p), p, held)  # type: ignore[arg-type]
                               for p in word.split("-") if _WORD.match(p))  # fmt: skip
