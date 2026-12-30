"""What a person's words hold: the figures with what each is a figure of, and what no daily prices
can answer. In English, and in Hindi with Latin letters.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from decimal import Decimal
from typing import Literal, NamedTuple

from finbuzz.services.strategy.words import WHY
from finbuzz.services.written import GROUPED, TIMES

Kind = Literal["percent", "days", "bps", "plain"]
WEEK, MONTH, QUARTER, YEAR = 5, 21, 63, 252
"""Trading days."""


# What nobody can do with daily prices. Seen before any model is asked, so that no model can put
# something similar in its place.

_NOT = re.compile(r"\b(no|not|never|without|avoid|nahi|bina)\b[^.;]{0,20}$")
_IGNORE = re.compile(r"\b(ignor\w*|regardless of|whatever)\b[^.;]{0,20}$")
"""Not buying on bad news needs the news as well. Only somebody who ignores them does not."""
_IMPOSSIBLE: tuple[tuple[str, re.Pattern], ...] = (
    ("intraday", re.compile(
        r"\b(?:0?9|1[0-5]):[0-5]\d\b|\b\d{1,2}(?:[:.][0-5]\d)?\s*(?:am|pm|a\.m\.|p\.m\.|baje)(?!\w)"
        r"|\b\d+\s*-?\s*(?:min|mins|minutes?|hours?|hrs?|ghante)\b"
        r"(?!\s+(?:each|every|a|per|in the)\s+(?:day|morning|evening|night|week)\b)"
        r"|\b(?:hourly|intraday|intra-day|vwap|tick chart|btst|stbt|scalp\w*)\b"
        r"|\bday[- ]trad(?:e|es|ing)\b"
        r"|\b(?:exit|sell|becho|out|square off|close)[^.;]{0,12}\b(?:same day|usi din)\b")),
    ("not_in_prices", re.compile(
        r"\b(?:news|headlines?|khabar|rumou?rs?|sentiment|tweets?|earnings|eps|p/e|pe ratio"
        r"|(?:quarterly|company|annual) results?|results (?:are|were|day|season)|p/b|roe|roce"
        r"|revenue|promoters?|fiis?|diis?|dividend yield)\b|समाचार|खबर|ख़बर")),
    ("short_or_options", re.compile(
        r"\b(?:short[- ]?sell(?:ing)?|sell short|go(?:ing)? short|shorting|straddles?|strangles?"
        r"|iron condor|covered calls?|(?:call|put|buy|sell|write|trade|trading|stock|index|nifty"
        r"|weekly|monthly|with|in|on|use|using) options?|options? (?:contracts?|premiums?|chain"
        r"|trading|selling|buying|strateg\w+))\b"
        r"|\b(?:ka|ke|ki) (?:put|call)\b|\b(?:put|call)s? (?:kharid\w*|becho|lo)\b"
        r"|\bbuy (?:\w+ ){0,3}(?:puts?|calls?)\b"
        # "Short-term" and "the short average" are no short sales.
        r"|\bshort\b(?![- ]?(?:term|time|period|run|list|average|avg|ma|ema|sma|dma|candle|stop))"
        r"(?! (?:moving|and long|holding))")),
    ("buying_again", re.compile(
        r"\baverag(?:e|es|ing) (?:down|out|kar\w*)\b|\bpyramid\w*\b"
        r"|\b(?:last|previous) (?:buy|purchase)\b"
        r"|\b(?:buy|add) (?:some )?more (?:of (?:it|them) )?(?:when|if|at|on|after|each|every)\b")),
)  # fmt: skip
_OPTIONS = re.compile(r"\boptions?\b|straddle|strangle|condor|\bcalls?\b|\bputs?\b")


def is_short_sale(words: str) -> bool:
    """A short sale and nothing else that daily prices cannot do."""
    keys = {why for why, _ in cannot_be(words)}
    return keys == {"short_or_options"} and not _OPTIONS.search(plain(words))


def impossible(words: str) -> list[tuple[str, str]]:
    """The person's own words, and why no rule can be made of them."""
    return [(said, WHY[why]) for why, said in cannot_be(words)]


def cannot_be(words: str) -> list[tuple[str, str]]:
    """The key of words.WHY, and the person's own words."""
    text, found = plain(words), []
    for why, pattern in _IMPOSSIBLE:
        for hit in pattern.finditer(text):
            before = text[: hit.start()]
            if not _IGNORE.search(before) and (why == "not_in_prices" or not _NOT.search(before)):
                found.append((why, _around(text, hit)))
                break
    return found


def _around(text: str, hit: re.Match) -> str:
    """The part of the sentence that holds it."""
    before = max((m.end() for m in CUT.finditer(text, 0, hit.start())), default=0)
    after = CUT.search(text, hit.end())
    return text[before : after.start() if after else len(text)].strip()[:120]


_NOT_THOSE = "".join(
    f"(?<!{verb} {what})"
    for verb in ("skip", "avoid", "exclude", "ignore", "not")
    for what in ("any", "those", "stocks", "shares", "ones")
)
CUT = re.compile(
    r"[,;:](?=\s)|[.!?](?=\s|$)|\s(?:and|or|but|aur|ya|lekin|&|provided(?: that)?)\s"
    r"|\s(?=only (?:when|if)\b)"
    rf"|{_NOT_THOSE}\swith\s"  # "Skip any with RSI above 75" is one thing.
    # "Hold it while it is above" is one thing.
    r"|(?<!hold)(?<!holding)(?<!invested)(?<!\bit)(?<!them)(?<!stock)(?<!stocks)(?<!share)(?<!shares)(?<!keep)(?<!position)\swhile\s"
)


_HINDI = {
    "निफ्टी": "nifty", "बैंक": "bank", "सेंसेक्स": "sensex", "नेक्स्ट": "next", "मिडकैप": "midcap",
    "आईटी": "it", "शेयर": "share", "शेयरों": "share", "के": "ke", "का": "ka", "की": "ki",
    "को": "ko", "से": "se", "में": "mein", "और": "aur", "या": "ya", "जब": "jab", "तब": "tab",
    "तो": "to", "हो": "ho", "है": "hai", "हर": "har", "पर": "par", "नहीं": "nahi", "मत": "mat",
    "खरीदें": "kharido", "खरीदो": "kharido", "बेचें": "becho", "बेचो": "becho", "बाद": "baad",
    "नीचे": "neeche", "ऊपर": "upar", "कम": "kam", "ज्यादा": "zyada", "ज़्यादा": "zyada",
    "अधिक": "adhik", "औसत": "ausat", "भाव": "bhav", "दिन": "din", "दिनों": "dino",
    "हफ्ते": "hafte", "महीने": "mahine", "साल": "saal", "प्रतिशत": "pratishat", "फीसदी": "fisadi",
    "आरएसआई": "rsi", "गिरने": "girne", "गिरे": "gire",
}  # fmt: skip
_HINDI = {unicodedata.normalize("NFKC", k): v for k, v in _HINDI.items()}
_IN_HINDI = re.compile(
    r"(?<![^\s,.;:(])(?:" + "|".join(sorted(_HINDI, key=len, reverse=True)) + r")(?![^\s,.;:)!?])"
)
"""The same word in Latin letters, so that the checks need to know only one of them."""


def plain(text: str) -> str:
    """One way of writing, so that a quote is found again whatever the spaces and quotes were."""
    for sign, part in (("¼", ".25"), ("½", ".5"), ("¾", ".75")):
        text = re.sub(rf"(?<=\d)\s?{sign}", part, text).replace(sign, f"0{part}")
    text = unicodedata.normalize("NFKC", text).casefold()
    text = _IN_HINDI.sub(lambda hit: _HINDI[hit[0]], text)
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", re.sub("[\u2018\u2019]", "'", text))
    return " ".join(re.sub("[\u201c\u201d]", '"', text).split())


# Figures in words

_ONES = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen",
)  # fmt: skip
_TENS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_WORDS: dict[str, Decimal] = {
    **{w: Decimal(n) for n, w in enumerate(_ONES)},
    **{w: Decimal(20 + 10 * n) for n, w in enumerate(_TENS)},
    **{f"{t}{j}{o}": Decimal(20 + 10 * n + m) for n, t in enumerate(_TENS)
       for m, o in enumerate(_ONES[1:10], 1) for j in "- "},
    "hundred": Decimal(100), "double": Decimal(2), "twice": Decimal(2), "triple": Decimal(3),
    "half": Decimal("0.5"), "teen": Decimal(3), "chaar": Decimal(4), "char": Decimal(4),
    "paanch": Decimal(5), "panch": Decimal(5), "saat": Decimal(7), "aath": Decimal(8),
    "nau": Decimal(9), "das": Decimal(10), "pandrah": Decimal(15), "bees": Decimal(20),
    "pachees": Decimal(25), "tees": Decimal(30), "pachas": Decimal(50),
}  # fmt: skip
_SMALL_WORDS = "|".join(sorted((w for w, n in _WORDS.items() if n == int(n) and n < 100),
                               key=len, reverse=True))  # fmt: skip
_NUMBER = re.compile(
    rf"(?<![\w.])(?:(?P<hundreds>a|{_SMALL_WORDS})[ -]hundred"
    rf"(?:(?: and)? (?P<rest>{_SMALL_WORDS}))?"
    rf"|(?P<whole>{_SMALL_WORDS}|\d+) and a half"
    r"|(?P<word>" + "|".join(sorted(_WORDS, key=len, reverse=True)) + r"))(?!\w)"
    r"|(?P<digits>\d+(?:,\d+)*(?:\.\d+)?|(?<![\da-z])\.\d+)"
)
_DAYS = {"d": 1, "w": WEEK, "h": WEEK, "m": MONTH, "q": QUARTER, "y": YEAR, "s": YEAR}
_AFTER = re.compile(
    r"\s*-?\s*(?:(?P<percent>%|per\s?cent\b|pct\b|pc\b|fisadi\b|pratishat\b|प्रतिशत|फीसदी)"
    r"|(?P<bps>bps\b|basis points?\b)"
    r"|(?P<calendar>calendar days?\b)|(?:trading |market )?(?:(?P<d>d\b|days?\b|dma\b|dema\b"
    r"|din\b|dino\b|sessions?\b|bars?\b|candles?\b|दिन)|(?P<w>w\b|wks?\b|weeks?\b)|(?P<h>haft[ae]\b|हफ्त)"
    r"|(?P<m>mo\b|months?\b|mahin[ae]\b|mahino\b|महीन)|(?P<q>quarters?\b)|(?P<y>y\b|yrs?\b|years?\b)"
    r"|(?P<s>saal\b|साल))"
    r"|(?P<times>k|thousand|l|lakhs?|lacs?|cr|crores?|mn|million)\b)"
)
_HALF_PERCENT = re.compile(r"\bhalf\s+(?:a|of a|of one)\s+(?:percent|per cent)\b")
_PARTS: dict[str, tuple[str, ...]] = {
    "half": ("50",), "third": ("33", "33.3", "33.33"), "quarter": ("25",), "fifth": ("20",),
    "tenth": ("10",),
}  # fmt: skip
_PART = re.compile(r"\b(half|third|quarter|fifth|tenth) (?:of (?:the|my|all)|(?:in|for|to|into) "
                   r"(?:each|every)|each)\b")  # fmt: skip
_ONE_PERIOD = re.compile(
    r"(?P<must>\b(?:after|for|within|over|in|hold)\s+)?(?:\b(?:(?:the\s+)?(?:past|last|previous|prior)|a|an|one|the"
    r"|this)\s+(?P<unit>week|month|quarter|year)\b(?! of\b)(?! (?:in |for |to )?each\b)"
    r"|\b(?:ek )?(?P<hindi>week|hafte|mahine|saal) (?:me|mein)\b"
    r"|\b(?P<next>next|agle) (?:trading )?(?:day|din)\b"
    r"|\b(?P<adverb>week|month|quarter|year)ly\s+(?:high|low|return|gain|loss|change)\b"
    r"|\b(?P<annual>a)nnual\s+(?:high|low|return|gain|loss|change)\b)"
)
NAMED = {
    **{w: n for n, w in enumerate(("monday", "tuesday", "wednesday", "thursday", "friday"), 1)},
    **{w: n for n, w in enumerate(("january", "february", "march", "april", "may", "june", "july",
                                   "august", "september", "october", "november", "december"), 1)},
}  # fmt: skip
"""As weekday() and month() count them."""


class Said(NamedTuple):
    value: Decimal
    kind: Kind
    at: tuple[int, int]
    told: str = ""
    """For a period in weeks or months: how it was counted, for the person."""
    must: bool = True
    """False for "a week": it can be a figure of a rule, and need not be one."""


def figures(text: str) -> list[Said]:
    """Every figure in a text (as `plain` writes it) with what it is a figure of."""
    found: list[Said] = []
    for hit in _NUMBER.finditer(text):
        behind = _AFTER.match(text, hit.end())
        unit = behind.lastgroup if behind else ""
        end = behind.end() if behind else hit.end()
        for value in _values(hit):
            found += _one(value, unit, text, (hit.start(), end), hit)
    if half := _HALF_PERCENT.search(text):
        found.append(Said(Decimal("0.5"), "percent", half.span()))
    for hit in _PART.finditer(text):
        found += [Said(Decimal(n), "percent", hit.span()) for n in _PARTS[hit[1]]]
    for hit in _ONE_PERIOD.finditer(text):
        unit = "y" if hit["annual"] else "d" if hit["next"] else (
            hit["unit"] or hit["adverb"] or hit["hindi"])[0]  # fmt: skip
        begin = hit.end("must") if hit["must"] else hit.start()
        told = _counted(Decimal(1), unit, text[begin : hit.end()])
        found.append(Said(_trading_days(Decimal(1), unit), "days", (begin, hit.end()), told,
                          must=bool(hit["must"])))  # fmt: skip
    return found


def _values(hit: re.Match) -> list[Decimal]:
    if hit["hundreds"]:
        return [_WORDS.get(hit["hundreds"], Decimal(1)) * 100 + _WORDS.get(hit["rest"], 0)]
    if hit["whole"]:
        return [(_WORDS.get(hit["whole"]) or Decimal(hit["whole"])) + Decimal("0.5")]
    if hit["word"]:
        return [_WORDS[hit["word"]]]
    digits = hit["digits"]
    parts = [Decimal(p) for p in digits.split(",")]
    # "5,00,000" is one number, "20,50" are two, and "10,500" can be either.
    if GROUPED.fullmatch(digits.partition(".")[0]):
        return [Decimal(digits.replace(",", "")), *parts]
    return parts


def _one(value: Decimal, unit: str | None, text: str, at: tuple[int, int],
         hit: re.Match) -> Iterator[Said]:  # fmt: skip
    if unit in ("percent", "bps"):
        yield Said(value, unit, at)
    elif unit == "d":
        yield Said(value, "days", at)
    elif unit == "calendar":
        yield Said(value, "days", at, f"“{text[slice(*at)]}” is counted as {value:f} trading days, "
                                      "which is longer.")  # fmt: skip
    elif unit in _DAYS:
        yield Said(_trading_days(value, unit), "days", at, _counted(value, unit, text[slice(*at)]))
    elif unit == "times":
        size = text[hit.end() : at[1]].strip(" -")
        yield Said(value * TIMES[size], "plain", at)
    else:
        yield Said(value, "plain", at)


def _trading_days(value: Decimal, unit: str) -> Decimal:
    if unit in ("w", "h") and value == 52:
        return Decimal(YEAR)
    return value * _DAYS[unit]


def _counted(value: Decimal, unit: str, words: str) -> str:
    return f"“{words}” is counted as {_trading_days(value, unit):f} trading days."


def clause_at(quote: str, at: int) -> str:
    begin = max((m.end() for m in CUT.finditer(quote, 0, at)), default=0)
    end = CUT.search(quote, at)
    return quote[begin : end.start() if end else len(quote)].strip()
