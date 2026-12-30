"""The few kinds of text that may leave Finbuzz without your word: general rules and preferences
with nothing but percentages and ratios, and terms explained.

Every single word must be one of those below, and each sentence must be built like a rule or an
explanation. So a word that nobody thought of keeps a note back, instead of letting it out. Never
add a word that can say what somebody has, did, owes or plans: no past tense, no "my", no name, no
thing one owns.
"""

from __future__ import annotations

import re

from finbuzz.memory.private import _amounts_only
from finbuzz.memory.private_words import even, words

_I = words("i we main मैं हम hum")
_GLUE = words(
    "a an the and or but nor not no than then so as of to in on at by for from with without into "
    "over under above below between within per each every any it its this that these those there "
    "what how why which who whose more less most least fewer up down out off only also just even "
    "same other another own both either one two three four five six ten first second once twice "
    "do does don doesn is are be isn aren t can cannot may must should will would let s through "
    "enough new old good bad better best worse worst high higher low lower small large big long "
    "short strong weak clear clean simple plain full partial right wrong early late fast slow "
    "never always before after until unless when while if because during against along across "
    "they them their nothing something anything someone about without yearly monthly weekly "
    "daily quarterly open close closed near far next again often seldom < > = ≤ ≥ aur ya par "
    "lekin se ka ki ke ko mein me pe tak bhi hi ho hai hain to toh agar jab tab tabhi kab kya "
    "kyon jo wo woh yeh ye kisi kuch har ek do teen nahi nahin na mat kabhi hamesha pehle baad "
    "bina saath zyada kam sirf zaroor chahiye phir naya nayi naye bada bade chota chote upar "
    "neeche accha achha bura sahi galat din hafte mahine saal hona hota hoti hote kar karke dekh "
    "dekhkar likh padh soch ruk और या पर लेकिन से का की के को में तक भी ही हो है हैं तो अगर जब "
    "तब तभी कब क्या क्यों जो वह यह किसी कुछ हर एक दो तीन नहीं न ना मत कभी हमेशा पहले बाद बिना "
    "साथ ज्यादा कम सिर्फ जरूर चाहिए फिर नया नई नए बडा बडे छोटा छोटे ऊपर नीचे अच्छा बुरा सही गलत "
    "दिन हफ्ते हफ्ता महीने साल होना होता होती होते कर करके देखकर लिख पढ सोच रुक हूँ हूं"
)
_TRADING = words(
    "rules demand supply sign warning flag red green season growth loser losers winner winners "
    "investor investors trader traders seller sellers buyer buyers customer customers opening "
    "closing opinion fact facts footnotes confirmation conviction rule plan setup signal entry "
    "entries exit stop loss losses target trail trailing trade trades trading position positions "
    "size sizing risk reward price prices volume trend trends chart charts breakout pullback "
    "retest gap support resistance level levels average averages moving momentum volatility "
    "range session candle market markets sector sectors stock stocks share shares company "
    "companies business businesses fund funds index bond bonds option options future futures "
    "order orders result results earnings revenue sales margin margins growth profit profits "
    "cash flow flows equity ratio ratios dividend dividends yield yields buyback buybacks "
    "promoter promoters pledge pledging auditor auditors audit report reports annual note notes "
    "account accounts statement statements management valuation cheap expensive quality "
    "liquidity leverage debt cost costs charge charges capital spending operating net gross free "
    "book value fair intrinsic return returns drawdown correlation diversification rebalance "
    "rebalancing cap caps percent row time times day days week weeks month months quarter "
    "quarters year years hour hours minute minutes news tip tips rumour rumours reason reasons "
    "checklist journal mistake mistakes discipline patience process direction side number part "
    "rest half change changes rate rates inflation interest coverage rsi sma ema dma macd adx "
    "atr vwap pe pb ps peg de roe roce roa eps cagr xirr nifty sensex sauda saude jokhim niyam "
    "bhav daam natije natija girta girte giravat tezi mandi khabar wajah kaaran galti faisla "
    "company sector stock share chart volume trend risk trade सौदा सौदे सौदों जोखिम नियम भाव दाम "
    "नतीजे नतीजों गिरता गिरते गिरावट तेजी मंदी खबर खबरों वजह कारण गलती फैसला फैसले कंपनी "
    "कंपनियां कंपनियों सेक्टर शेयर शेयरों स्टॉक लॉस स्टॉप चार्ट वॉल्यूम ट्रेंड रिटर्न मार्जिन "
    "अनुपात औसत प्रतिशत बाजार प्रमोटर ऑडिटर रिपोर्ट मूल्य कर्ज मुनाफा बिक्री लाभांश हिस्सा"
)
_VERBS = words(
    "buy sell hold keep wait avoid prefer enter exit add reduce cut take use follow respect "
    "check read write review look watch compare count measure measures ignore chase risk set "
    "start stop trust accept question ask think decide know learn act fall falls rise rises move "
    "moves cross crosses drop drops grow grows break breaks confirm confirms fail fails show "
    "shows matter matters mean means divide divided minus plus times equal equals called put "
    "average pay pays tell tells deciding buying selling waiting trading adding entering exiting "
    "reading writing checking averaging risking chasing cutting helps help hurts hurt decides "
    "matters likely change make makes give gives get gets need needs work works come comes go "
    "goes stay stays karo kare karta karti karna dekho dekhna likho likhna ruko rukna becho "
    "kharido kharidna lagao lagana bechna rakho rakhna padho padhna socho "
    "sochna lo lena matlab yaani bhaag "
    "करो करें करता करती करना देखो देखना देखता लिखो लिखना लिखता रुको रुकना बेचो बेचना खरीदो "
    "खरीदना लगाओ लगाना रखो रखना पढो पढना सोचो सोचना लो लेना मतलब यानी भाग गुणा प्रति कमाई"
)
_FINANCE = words(
    "active passive mid micro penny blue chip etf etfs ipo ipos intraday delivery swing expiry "
    "strike premium implied historical lot hedge hedging benchmark alpha beta duration maturity "
    "coupon credit rating ratings default spread spreads bid turnover working current asset "
    "assets liability liabilities inventory receivables payables depreciation goodwill cyclical "
    "defensive bull bear correction rally crash bubble peak trough maximum minimum max min "
    "largest smallest highest lowest fee fees expense expenses slippage capitalisation "
    "capitalization compounding standard deviation sharpe sortino variance probability expected "
    "expectancy odds edge backtest sample seasonality sentiment breadth overbought oversold "
    "divergence pattern patterns indicator indicators bollinger fibonacci pivot band bands "
    "channel trendline negative positive single losing winning rising falling confirmed adjusted "
    "audited unaudited consolidated standalone intrinsic nominal real macro technical fundamental "
    "fundamentals analysis estimate estimates forecast forecasts consensus guidance outlook "
    "answer answers figure figures table tables source sources example examples summary summaries "
    "much like english hindi language sentence sentences unit units date dates detail details "
    "step steps "
    "suggest recommend explain summarise summarize skip limit diversify expect expects assume "
    "verify calculate include exclude mention list rank warn "
    "jawab hindi chhota chhote chhoti dikhao batao samjhao bacho udaharan "
    "हिंदी हिन्दी अंग्रेजी जवाब स्रोत दिखाओ बताओ समझाओ बचो उदाहरण पेनी इंट्राडे ऑप्शन फंड इंडेक्स "
    "मार्केट सूचकांक"
)
"""General words of finance and of wishes for answers. What people own or owe, such as gold, a bank
or a loan, is left out on purpose."""
_KNOWN = _I | _GLUE | _TRADING | _VERBS | _FINANCE

_RULE = re.compile(
    r"(?<!\S)(?:never|always|avoid|prefer|only|must|should|unless|until|before|when|if|do not|don t"
    r"|no more than|at most|at least|not more|hamesha|kabhi|mat|tabhi|pehle|bina|chahiye|zaroor"
    r"|(?:zyada|kam) nahin?|कभी|हमेशा|मत|तभी|पहले|बिना|चाहिए|जरूर|(?:ज्यादा|कम) नहीं"
    r"|karo|dekho|likho|ruko|becho|kharido|rakho|padho|socho|करो|देखो|लिखो|रुको|बेचो|खरीदो|रखो|पढो|सोचो"
    r"|dikhao|batao|samjhao|bacho|दिखाओ|बताओ|समझाओ|बचो)(?!\S)"
    r"|^(?:exit|check|look|wait|rebalance|review|follow|respect|ignore|compare|take|write|use|keep"
    r"|sell|buy|hold|stop|start|reduce|enter|add|watch"
    r"|show|answer|explain|skip|limit|diversify|summarise|summarize|include|exclude|warn"
    r"|no (?:single|one|new))(?!\S)"
)
"""Verbs that look the same in the past, such as "put", are no sign of a rule."""
_OWN_RULE = re.compile(
    r"(?<!\S)(?:never|always|avoid|prefer|no more than|at most|at least|not more"
    r"|hamesha|kabhi|zyada nahin?|कभी|हमेशा|ज्यादा नहीं)(?!\S)"
)
"""What makes a rule when somebody speaks: "I hold only index funds" says what they have, and "I
must reduce debt" what they owe and plan."""
_ABOUT_ONE_CASE = re.compile(
    r"(?<!\S)(?:again|next (?:day|week|month|quarter|year)|in (?:\S+ )?(?:days|weeks|months|years)"
    r"|(?:the|this|that|these|those) (?:(?!stop)\S+ ){0,2}"
    r"(?:loss|losses|position|positions|fund|funds|account|accounts|debt)"
    r"|pay(?:ing)? (?:\S+ ){0,2}(?:interest|credit|charges?|debt|loss|losses))(?!\S)"
)
"""Words that point at one thing somebody has, or at a date: "sell the fund in 3 months"."""
_ABOUT_NOW = re.compile(
    r"^(?:no (?!single|one|new|more)|(?:the|this|that|these|those|it|its|they|their|both|one|first"
    r"|half|rest|part|largest|smallest|highest|lowest|best|worst)(?!\S).* (?:is|are) )"
)
"""How a sentence begins that tells how things stand: "No profit", "The largest position is"."""
_TERM = re.compile(
    r"(?<!\S)(?:means?|measures|equals|matlab|yaani|मतलब|यानी|(?:is|are) (?:an?|the)"
    r"|(?:is|are) (?:\S+ ){1,4}(?:divided|minus|plus|times))(?!\S)"
)
_SENTENCE = re.compile(r"[.!?;।]+(?=\s|$)|\n+")


def is_harmless(title: str, text: str) -> bool:
    """Nothing in it but words from here, and every sentence of the text a rule or a term."""
    sentences = [s for s in _SENTENCE.split(text) if s.strip()]
    return bool(sentences) and _all_known(title) and all(map(_is_general, sentences))


def _is_general(sentence: str) -> bool:
    if not _all_known(sentence):
        return False
    flat = _amounts_only(even(sentence)).strip()
    speaks = bool(_I & set(flat.split()))
    if _ABOUT_NOW.search(flat):
        return False
    if (_OWN_RULE if speaks else _RULE).search(flat):
        return not _ABOUT_ONE_CASE.search(even(sentence))
    # An explanation holds no figure and nobody who speaks.
    return not speaks and not re.search(r"\d", sentence) and bool(_TERM.search(flat))


def _all_known(text: str) -> bool:
    """A figure that is left after percentages, ratios and times were taken out is an amount."""
    # Letters outside the words, such as a picture sign, mean something nobody checked.
    if re.search(r"[^\w\s.,;:!?'’\"()%/<>=≤≥&+\-–—।\u0300-\u0dff]", even(text)):
        return False
    return set(_amounts_only(even(text)).split()) <= _KNOWN
