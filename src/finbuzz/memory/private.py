"""Which notes may name your own money.

Two questions with two answers. `label_for` is for models: a clear statement of what you own never
reaches one, while a goal such as "save ₹10,000 a month" does. `why_private` is the second look at
what may leave as a file, and it names the words behind it. It cannot know every way of saying
something, so `outlet` never lets a text go only because nothing was found here. Both read English,
Hindi and Hindi in Latin letters.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from finbuzz.memory import private_words as said
from finbuzz.memory.private_words import even as _even
from finbuzz.memory.private_words import words as _words
from finbuzz.memory.records import Label

# Python's \w leaves out the vowel signs of Indian scripts and would cut नहीं into pieces.
_MARKS = "".join(
    chr(c) for c in range(0x300, 0xE00)
    if unicodedata.category(chr(c)).startswith("M")
)  # fmt: skip
LETTERS = rf"[\w{_MARKS}]"
_TOKEN = re.compile(rf"[₹$€£@%<>=≤≥]|\d+(?:\.\d+)?|(?:(?!\d){LETTERS}){LETTERS}*(?:&{LETTERS}+)?")

# PAN, demat number, UPI name, masked number. Then Aadhaar, card or bank account.
_ACCOUNT = re.compile(
    r"\b[A-Z]{5}\d{4}[A-Z]\b|\bIN\d{14}\b|\b[\w.-]{2,}@[a-z]{2,}\b(?!\.)|\b[x*]{2,}[ -]?\d{4}\b",
    re.IGNORECASE,
)
_LONG = re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}(?:[ -]?\d{4})?\b|\b\d{9,18}\b")
_YEARS = re.compile(r"(?:(?:19|20)\d{2}[ -]){2,3}(?:19|20)\d{2}")


_SHARE = _words(
    "share shares stock stocks option options futures unit units qty quantity lot lots fund "
    "funds sip sips folio etf etfs शेयर शेयरों स्टॉक यूनिट यूनिटें फंड फण्ड एसआईपी फोलियो"
)
_BUYING = _words(
    "buy buys buying bought sell sells selling sold purchase purchased purchasing own owned owns "
    "hold holds holding holdings held invest invests invested investing investment investments "
    "portfolio pledge pledged worth networth exited booked "
    "खरीदा खरीदे खरीदी खरीद खरीदना बेचा बेचे बेची बेच बेचना निवेश पोर्टफोलियो होल्डिंग गिरवी "
    "kharida kharide kharidi kharid kharidna khareeda khareede khareedi becha beche bechi bech "
    "bechna nivesh lagaya lagaye girvi"
)
_ACCOUNTS = _words(
    "account accounts demat deposit deposits savings balance fd rd ppf epf pf nps insurance "
    "premium loan loans emi mortgage salary income pension "
    "खाता खाते खातों अकाउंट डीमैट लोन कर्ज ऋण उधार किस्त ईएमआई बीमा जमा वेतन तनख्वाह सैलरी पेंशन "
    "khata khate khaate karz karza udhaar udhar kist bima jama vetan tankhwah tankha"
)
_MONEY = _SHARE | _BUYING | _ACCOUNTS
_BIG = _even(
    "hundred thousand lakh lakhs lac lacs crore crores million dozen ten eleven twelve fifteen "
    "twenty thirty forty fifty sixty seventy eighty ninety सौ हजार लाख करोड़ दर्जन दस बीस "
    "तीस चालीस पचास साठ सत्तर अस्सी नब्बे sau hazaar hazar hajaar hajar karod pachaas pachas"
)
_SMALL = _even(
    "two three four five six seven eight nine दो तीन चार पांच पाँच छह सात आठ नौ do teen char chaar "
    "paanch panch chhah saat aath nau das bees tees chalis"
)
# Capital letters that are no share.
_ORDINARY = frozenset(
    [
        "RSI",
        "SMA",
        "EMA",
        "DMA",
        "WMA",
        "MACD",
        "ADX",
        "ATR",
        "VWAP",
        "OBV",
        "VIX",
        "GDP",
        "CPI",
        "WPI",
        "PMI",
        "IIP",
        "GST",
        "RBI",
        "SEBI",
        "NSE",
        "BSE",
        "FII",
        "DII",
        "FPI",
        "IPO",
        "ROE",
        "ROCE",
        "ROA",
        "EPS",
        "CAGR",
        "XIRR",
        "USD",
        "INR",
        "EUR",
        "GBP",
        "JPY",
        "USA",
        "USFDA",
        "FDA",
        "PAT",
        "PBT",
        "EBIT",
        "EBITDA",
        "CEO",
        "CFO",
        "MD",
        "AGM",
        "NPA",
        "NIM",
        "NIFTY",
        "SENSEX",
        "BANKNIFTY",
        "AND",
        "NOT",
        "NEVER",
        "ALWAYS",
        "ONLY",
        "THE",
        "FOR",
        "PEG",
        "FY",
    ]
)

# Figures that are no amount: percentages, dates, lengths of time, levels of an indicator.
_NUMBER = r"\d+(?:\.\d+)?"
_MONTH = "|".join(
    _even(
        "jan january feb february mar march apr april may jun june jul july aug august sep sept "
        "september oct october nov november dec december जनवरी फरवरी मार्च अप्रैल मई जून जुलाई "
        "अगस्त सितंबर अक्टूबर नवंबर दिसंबर"
    ).split()
)
_MANY = "|".join(sorted(_SHARE | {"k", "lakh", "lakhs", "crore", "crores", "@"}))
_LEVEL = (
    r"(?:rsi|adx|pe|pb|ps|peg|de|debt to equity|debt equity|roe|roce|vix|macd|atr|beta|ema"
    r"|sma|dma|cagr)"
    r"(?: (?:is|of|on|under|over|above|below|at|between|with|level|levels|and|to|or|than|less|more"
    rf"|crosses|goes|falls|rises|ratio|से|का|के|se|ka|ke|<|>|=|≤|≥|{_NUMBER}(?! (?:{_MANY})(?!\S))))*"
)
_TIME = _even(
    "second|minute|hour|day|session|week|month|quarter|year|time|dma|ema|sma|x|r|am|pm|"
    "दिन|हफ्ते|हफ्ता|महीने|महीना|साल|बार|तारीख|din|hafte|hafta|mahine|mahina|saal|baar|tarikh"
)
_NO_AMOUNT = [
    re.compile(rf"(?<!\S)(?:{p})(?!\S)")
    for p in (
        rf"{_NUMBER} (?:%|percent|per cent|pct|bps|प्रतिशत|फीसदी|pratishat|fisadi|feesadi)",
        rf"{_NUMBER} (?:st|nd|rd|th)", rf"\d{{1,2}} (?:{_MONTH})", rf"(?:{_MONTH}) \d{{1,2}}",
        rf"(?:{_NUMBER}|{'|'.join((_BIG + ' ' + _SMALL).split())}) (?:{_TIME})s?",
        # 2000 is more often a number of shares than a year.
        rf"(?<!@ )(?<!₹ )(?:19[5-9]\d|20[1-4]\d|200[1-9])(?! (?:{_MANY})(?!\S))",
        _LEVEL,
    )
]  # fmt: skip
_AMOUNT = re.compile(
    rf"(?<!\S)(?:\d\S*|{'|'.join(_BIG.split())}"
    rf"|(?:{'|'.join(_SMALL.split())}) (?:{'|'.join(sorted(_SHARE))}))(?!\S)"
)


def _tokens(text: str) -> list[str]:
    text = re.sub("[\u200b-\u200d\ufeff\u093c]", "", unicodedata.normalize("NFC", text))
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", " ", text)
    text = re.sub(r"\b([PDpd])/([EBSebs])\b", r"\1\2", text)
    return _TOKEN.findall(text)


def _amounts_only(text: str) -> str:
    """The words, line by line, without the figures that cannot be an amount."""
    lines = []
    for line in text.splitlines():
        flat = " ".join(_tokens(line)).lower()
        for pattern in _NO_AMOUNT:
            flat = " ".join(pattern.sub(" ", flat).split())
        lines.append(flat)
    return "\n".join(lines)


def _is_symbol(token: str) -> bool:
    return bool(re.fullmatch(r"[A-Z][A-Z0-9&]{2,14}", token)) and token not in _ORDINARY


_SUM = re.compile(
    rf"(?<!\S)(?:(?:{'|'.join(map(re.escape, said.CURRENCY))}) \d\S*"
    rf"|\d\S* (?:{'|'.join(map(re.escape, [*said.UNITS, *said.CURRENCY]))})"
    rf"|{'|'.join(u for u in [*said.UNITS, *said.PARTS] if len(u) > 3)})(?!\S)"
)
_MANY_OF = re.compile(rf"(?<!\S)(?:\d{{3,}}\S*|{'|'.join(_BIG.split())})(?!\S)")
_QUARTER = re.compile(r"(?<!\S)quarters? of (?:my|our|the|all|it|what|a|his|her)(?!\S)")
_COMPANY = re.compile(rf"(?<!\S)(?:{'|'.join(map(re.escape, said.COMPANIES))})(?!\S)")


def may_be_private(text: str, names: Iterable[str] = ()) -> bool:
    return bool(why_private(text, names))


def why_private(text: str, names: Iterable[str] = ()) -> tuple[str, ...]:
    """The words because of which this may be about your own money, or nothing. `names` are the
    companies, funds and people that Finbuzz knows.

    Held back: every sum of money; the money of a home, and what somebody owes; an amount, "all" or
    a half with a word for money, shares or dealing; a company with a word for holding it; and you
    with any of those, a bank, a company or a name.
    """
    if label_for(text, "public") == "holdings":
        return ("what you own",)
    tokens = _tokens(text)
    flat = said.NOTHING_MEANT.sub(" ", _amounts_only(text))
    if found := _SUM.search(flat):
        return (found[0],)
    # A line break or a phrase that was taken out may not join two words.
    seen = {w: w for w in flat.split()}

    def first(among: frozenset[str]) -> str:
        return next((w for w in seen if w in among), "")

    if alone := first(said.HOUSEHOLD | said.OWING) or _found(said.OWED_BACK, flat):
        return (alone,)
    name = next(iter(_names_in(text, tokens, flat, names)), "")
    amount = _found(_AMOUNT, flat)
    whole = first(said.WHOLE)
    half = first(said.HALF) or _found(_QUARTER, flat)
    dealt, money = first(said.DEALT), first(said.MONEY)
    if amount and (other := name or first(_MONEY) or money or dealt or first(said.MOVED)):
        return amount, other
    if (part := whole or half) and (other := money or (whole and (dealt or name))):
        return part, other
    if whole and whole not in ("all", "most") and (gone := first(said.GONE)):
        return whole, gone
    if name and (held := first(said.AT_STAKE)):
        return name, held
    who = _who(tokens, seen)
    if who:
        shares = first(_SHARE | said.POSITION)
        theirs = first(said.WITH_SHARES) or first(said.HAVE)
        other = (
            money or first(said.BANK) or dealt or name or whole or half or _found(_MANY_OF, flat)
            or first(said.PAAS) or (shares if theirs else "")
        )  # fmt: skip
        return (who, other) if other else ()
    return ()


def speaks_of_you(text: str) -> tuple[str, ...]:
    """For news and filings, where sums are normal: who speaks, or the money of a home."""
    if label_for(text, "public") == "holdings":
        return ("what you own",)
    flat = said.NOTHING_MEANT.sub(" ", _amounts_only(text))
    seen = {w: w for w in flat.split()}
    found = _who(_tokens(text), seen) or next((w for w in seen if w in said.HOUSEHOLD), "")
    return (found,) if found else ()


def _found(pattern: re.Pattern, text: str) -> str:
    return found[0] if (found := pattern.search(text)) else ""


def _who(tokens: list[str], seen: Iterable[str]) -> str:
    hindi = len({t.lower() for t in tokens} & said.HINDI) > 1
    for token in tokens:
        word = token.lower()
        # The country is written in capitals.
        if (word in said.PERSON and token != "US") or (hindi and word in said.PERSON_IN_HINDI):
            return token
        if said.WILL.fullmatch(word):
            return token
    return ""


def _names_in(text: str, tokens: list[str], flat: str, names: Iterable[str]) -> Iterable[str]:
    yield from (t for t in tokens if _is_symbol(t))
    if company := _found(_COMPANY, flat):
        yield company
    whole = f" {' '.join(tokens).lower()} "
    for name in names:
        known = " ".join(_tokens(name)).lower()
        if known and f" {known} " in whole:
            yield name
    if _who(tokens, ()) and (proper := _proper(text)):
        yield proper


def _proper(text: str) -> str:
    """A word with a capital letter inside a sentence: some company or person."""
    for part in re.split(r"[.!?:;\n।]+", text):
        sentence = _tokens(part)
        long = [w for w in sentence if len(w) > 3]
        if len(long) > 1 and all(w[0].isupper() for w in long):
            continue  # A title, where every word has one.
        for word in sentence[1:]:
            plain = word.lower() in said.PLAIN_CAPITALS or word in _ORDINARY
            if len(word) > 1 and word[0].isupper() and not plain:
                return word
    return ""


_A = _AMOUNT.pattern
_NEAR = r"(?:\s\S+){0,8}?\s"
_MINE = r"(?:my|our|mere|meri|mera|hamare|hamari|मेरे|मेरी|मेरा|हमारे|हमारी)"
_DEALT = r"kharid\S*|khareed\S*|bech\S*|खरीद\S*|बेच\S*|share|shares|शेयर|शेयरों|unit|units|यूनिट"
# Clear statements of what you have or did. "I want to" and "never" are goals, not holdings.
_OWNED = [
    re.compile(p, re.MULTILINE | re.DOTALL)
    for p in (
        rf"(?<!\S)(?:i|we)(?: (?:ve|am|are|re|m|have|had|now|already|still|just|sitting|also))*"
        rf" (?:own|hold|holding|have|on|bought|sold|purchased|owned|held){_NEAR}{_A}",
        rf"^(?:bought|sold|purchased|holding|holdings|portfolio){_NEAR}{_A}",
        rf"{_A}(?: \S+){{0,5}} (?:is|are) (?:mine|ours)(?!\S)",
        rf"(?<!\S){_MINE} (?:\S+ )?(?:holding|holdings|portfolio|demat|folio|position|average"
        rf"|net worth|networth|होल्डिंग|पोर्टफोलियो|डीमैट).*{_A}",
        rf"(?<!\S)net ?worth{_NEAR}{_A}",
        r"(?<!\S)(?:unit|units|यूनिट) \d", rf"{_A} @ {_NUMBER}",
        # Done, not planned: "500 share beche" and "500 शेयर बेच दिए", but not "bechne hain".
        rf"{_A}{_NEAR}(?:kharid[aei]|khareed[aei]|bech[aei]|bech di\S*|खरीदा|खरीदे|खरीदी|बेचा|बेचे|बेची"
        rf"|बेच दि\S*)(?!\S)",
        rf"(?<!\S)(?:{_MINE}|maine|humne|मैंने|हमने)(?!\S).*{_A}.*(?<!\S)(?:{_DEALT})(?!\S)",
        r"(?<!\S)(?:folio|demat|client id|dp id|account)(?: (?:no|number|id))? "
        r"(?:[a-z]{1,2})?\d{5,}",
    )
]  # fmt: skip


def holds_account(text: str) -> bool:
    if _ACCOUNT.search(text):
        return True
    return any(not _YEARS.fullmatch(m[0]) for m in _LONG.finditer(text))


def label_for(text: str, wanted: Label) -> Label:
    """What names your own shares or an account counts as holdings, whatever was chosen."""
    if holds_account(text):
        return "holdings"
    flat = _amounts_only(text)
    return "holdings" if any(p.search(flat) for p in _OWNED) else wanted
