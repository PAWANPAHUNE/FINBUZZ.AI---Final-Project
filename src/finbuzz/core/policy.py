"""What may be shown to whom (docs/research/regulatory-gates.md sections 9 and 10).

A warning rule, not a legal opinion: when a text could be either, it counts as an opinion.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from finbuzz.core.contracts import OutputClass

VERSION = "1"

_CALL = re.compile(
    r"\b(buy|sell|accumulate|avoid|go short|"
    # "₹40,000 short of the goal" is a sum that is missing, and no trade.
    r"short(?! of (the|your|this|that) (goal|sum|amount|cost)\b)|"
    r"book profits?|outperform|underperform|under-?valued|"
    r"over-?valued|(price )?target|stop[- ]loss at|exit (below|above|at|now)|"
    r"enter (below|above|at)|"
    r"(good|great|bad|poor|solid) (buy|investment|entry|pick|bet)|worth (buying|holding)|"
    r"hold (it|on to|your)|"
    r"(is|are|be|looks?|seems?|sounds?) (a |an |very |quite |too )*"
    r"(sensible|wise|prudent|attractive|smart|risky|cheap|expensive))\b",
    re.IGNORECASE,
)
# A price level with a call to act is a trading call even when no name is near.
_LEVEL = re.compile(r"\b(exit|enter|target|stop[- ]loss)\b[^.\n]{0,25}\d", re.IGNORECASE)
_WEIGHTS = re.compile(r"\d+(\.\d+)?\s*%\s+(in|to|into|of your (money|portfolio))\s+[A-Z]")
# A capitalised word inside a sentence, or a ticker: probably the name of something.
_NAME = re.compile(
    r"(?<=[a-z,;:] )[A-Z][A-Za-z&.-]+|\b[A-Z][A-Z&]{2,}\b|^[A-Z][a-z]+ (is|looks|seems)"
)
_PERFORMANCE = re.compile(
    r"\b(return(s|ed)?|gain(s|ed)?|win rate|accura(cy|te)|profit(s|able)?|sharpe|cagr|drawdown)\b"
    r"[^.\n]{0,60}\d+(\.\d+)?\s*(%|x\b|percent)|\d+(\.\d+)?\s*(%|x\b|percent)[^.\n]{0,40}"
    r"\b(return|gain|win rate|accuracy|profit)",
    re.IGNORECASE,
)
_TRADED = re.compile(r"\b(strateg|algo|backtest|stock|share|fund|portfolio|finbuzz)", re.IGNORECASE)
_JUDGEMENT = re.compile(
    r"\bshould (i|we)\b|\b(is|are|was) .*\b(good|bad|worth|safe|under-?valued|over-?valued|cheap|"
    r"expensive)\b|\bbest\b|\brecommend|\bwhich (stock|share|fund|etf|bond|ipo|mutual)|"
    r"\b(re)?(build|balance|allocate|design) (me |my |a |this )*(portfolio|holdings)|"
    r"\bwhen (to|should|do i) (buy|sell|exit|enter)|\b(price )?targets? (for|of)\b|"
    r"\bwhat do you think|\b(do|would) you think\b|\bought to\b|"
    r"\bshould\b.*\b(buy|sell|hold|own|invest|portfolio|be in|go into)\b|"
    r"\bwill\b.{0,40}\b(go (up|down)|rise|fall|crash|recover|beat|outperform|do well)\b",
    re.IGNORECASE,
)

# Hindi, in both scripts. "बेचने पर" and "bechne par" are about a sale; "बेच दो" and "bech do" tell
# you to make one. Python counts a vowel sign as the end of a word, so no \b in Devanagari.
_TRADE = (
    r"(?:\b(?:kh?ar(?:i|ee)d|bech|len[ai]|nivesh|invest|nikal|rakhna|lagana)|"
    r"खरीद|बेच|लेना|लेनी|निवेश|निकल|रखना|लगाना)"
)
_GOOD = (
    r"(?:\b(?:ac[ch]*h[aiey]+|badhiya|behtar|sahi|th(?:ee|i)k|sasta|mehe?nga|surakshit)\b|"
    r"अच्छ[ाीे]|बढिया|बेहतर|सही|ठीक|सस्त[ाीे]|महंग[ाीे]|सुरक्षित)"
)
_PAPER = (
    r"(?:\b(?:shares?|stocks?|funds?|etfs?|bonds?|ipos?|compan(?:y|ies)|nivesh|investment)\b|"
    r"शेयर|स्टॉक|फंड|बॉन्ड|बांड|आईपीओ|कंपनी|निवेश)"
)
_OUGHT = r"(?:\bchahiy?e\b|चाहि[एय])"
_CALL_HINDI = re.compile(
    rf"{_TRADE}[^.!?।\n]{{0,30}}{_OUGHT}|{_GOOD}\s+{_PAPER}|{_PAPER}[^.!?।\n]{{0,15}}{_GOOD}\s+(?:hai|है)|"
    r"\b(?:kh?ar(?:i|ee)d|bech|nikal)\s?(?:lo|lein|lijiye|do|dein|dijiye|dalo|jao)\b|"
    r"\b(?:kh?ar(?:i|ee)do|kh?ar(?:i|ee)diye|becho|bechiye)\b|\ble (?:lo|lijiye)\b|"
    r"\b(?:hold|nivesh|invest|buy|sell|exit)\s(?:karo|kare|karei?n|kijiye|rakho|rakhein|rakhiye)\b|"
    r"(?:खरीद|बेच|निकल)\s?(?:लो|लें|लीजिए|दो|दें|दीजिए|डालो|जाओ|जाएं)|खरीदो|खरीदिए|बेचो|बेचिए|"
    r"(?:निवेश|होल्ड)\s(?:करो|करें|कीजिए|रखें|रखो)|ले (?:लो|लीजिए)",
    re.IGNORECASE,
)
# The same form says "buy" and "when you buy", so it counts only without a "when" or an "if".
_MAYBE_HINDI = re.compile(
    r"\b(?:kh?ar(?:i|ee)de?i?n|beche?i?n)\b|खरीदें|बेचें|"
    r"\b(?:badh?eg[ai]|gireg[ai]|chadh?eg[ai]|(?:upar|neeche) jay?eg[ai])\b|"
    r"बढेग[ाीे]|गिरेग[ाीे]|चढेग[ाीे]",
    re.IGNORECASE,
)
_WHEN_HINDI = re.compile(r"\b(?:jab|agar|yadi)\b|जब|अगर|यदि", re.IGNORECASE)
_JUDGEMENT_HINDI = re.compile(
    rf"{_TRADE}[^.!?।\n]{{0,20}}{_GOOD}|(?:\bsabse\s|सबसे\s){_GOOD}|"
    r"\b(?:kh?ar(?:i|ee)d|bech)\s?(?:u|oo|lu|loo|du|doo)n?\b|\ble\s?(?:lu|loo)n?\b|"
    r"\bkya kar(?:u|oo)n?\b|\bsafe (?:hai|rahega)\b|(?:खरीद|बेच)\s?(?:ूं|ूँ|लूं|लूँ|दूं|दूँ)|ले लू[ंँ]|क्या करू[ंँ]|"
    rf"(?:\bkaun ?s[aie]|\bkons[aie]|\bkis|कौन ?स[ाीे]|किस)\s[^.!?।\n]{{0,15}}{_PAPER}",
    re.IGNORECASE,
)

# Feature: may the founder use it privately now? Others may not until counsel has answered
# (section 9 says "no" or "unclear" for all 16). The four closed ones also need an activation
# record, which nothing can make yet.
FEATURES: dict[str, bool] = {
    "fact_display": True, "screener": True, "company_research": True, "rating_or_target": True,
    "portfolio_optimiser": True, "model_portfolio": True, "trade_plan": True, "alerts": True,
    "backtest": True, "private_paper_trading": True, "public_paper_trading": False,
    "live_order": False, "automated_live_order": False, "strategy_marketplace": False,
    "mcp_access": True, "own_broker_key": True,
}  # fmt: skip


def may_use(feature: str, user_class: str) -> bool:
    return user_class == "founder" and FEATURES[feature]


def classify(text: str) -> OutputClass:
    """Model text is never "data" or "calculation"; those come from code."""
    if _WEIGHTS.search(text) or _LEVEL.search(text) or (_CALL.search(text) and _NAME.search(text)):
        return "security_opinion"
    return "security_opinion" if _calls_in_hindi(text) else "commentary"


def wants_judgement(question: str) -> bool:
    asks = _JUDGEMENT.search(question) or _JUDGEMENT_HINDI.search(_one_spelling(question))
    return bool(asks) or _calls_in_hindi(question)


def _calls_in_hindi(text: str) -> bool:
    text = _one_spelling(text)
    return bool(_CALL_HINDI.search(text)) or any(
        _MAYBE_HINDI.search(s) and not _WHEN_HINDI.search(s) for s in re.split(r"[.!?।\n]", text)
    )


def _one_spelling(text: str) -> str:
    """Without the dot below, which some keyboards leave out."""
    return unicodedata.normalize("NFD", text).replace("\u093c", "")


@dataclass(frozen=True)
class Decision:
    allowed: bool
    output_class: OutputClass
    reason_code: str = ""


def check(text: str, user_class: str, question: str = "") -> Decision:
    # "I would not" names nothing by itself, but as a reply to "should I buy" it is an opinion.
    kind = "security_opinion" if wants_judgement(question) else classify(text)
    if user_class == "founder":
        return Decision(True, kind)
    if kind == "security_opinion":
        return Decision(False, kind, "policy:security_opinion")
    if _PERFORMANCE.search(text) and _TRADED.search(text):
        return Decision(False, kind, "policy:performance_claim")
    return Decision(True, kind)
