"""Which words change what a figure is, and which ones do not.

A word on none of these lists is not understood, and what is not understood is never proven.
"""

from __future__ import annotations

import re

WORD = re.compile(r"[A-Za-z]{1,40}|[\u0900-\u097F]{1,40}|[^\W\d_]{1,40}")


def _set(text: str) -> frozenset[str]:
    return frozenset(text.split())


ANOTHER = re.compile(
    r"\b(?:segments?|segmental|subsidiar(?:y|ies)|associates?|joint ventures?|jv|peers?|"
    r"competitors?|divisions?|discontinued|geograph(?:y|ies|ical)|regions?|regional|countr(?:y|ies)|"
    r"territor(?:y|ies)|zones?|products?|brands?|verticals?|industry|sector|parent|holding company|"
    r"targets?|targeted|budget(?:ed)?|estimates?|estimated|forecasts?|guidance|projected|"
    r"projections?|plan(?:ned)?|outlook|expected|pro[- ]?forma|previously|original(?:ly)?|"
    r"adjusted|normali[sz]ed|change|chg|growth|variance|difference|cagr|average|avg|budgets?|"
    r"illustrative|hypothetical|scenarios?|sensitivity|assum(?:ed|ptions?)|per cent of|common size|"
    r"related part(?:y|ies)|plants?|units? wise|state[- ]wise|e)\b|\bE$|\d(?:E|P|F)\b", re.I
)  # fmt: skip
"""In a heading: this is another thing than what the company itself has reached."""
HEADING = _set("""
a about above all amount amounts and annual as assets at audited unaudited reviewed balance basis by
capital cash comprehensive condensed consolidated contd continued data detailed details equity
except extract extracts figures final financial financials five flow flows following for from full
glance group half highlights important in income indicators information interim is its key last
liabilities limited loss main management discussion analysis metrics months nine notes number
numbers of on operating operational operations other our otherwise page part
particulars per performance period position profit quarter quarterly quarters ratio ratios
report reported reports
restated result results review schedule section selected share shareholders shares sheet six
track record
snapshot
stated standalone statement statements stated summary table ten the three to total under unless
values were with year yearly years ended ending end expenses expenditure item items rs inr metric
measure description actual actuals p l pl bs cf fy q sheet1 workbook figure note no sr serial
following below shows our company activities investing financing earnings revenue revenues sales
quarterwise yearwise asset quality results auditor auditors board directors dear shareholders
""")
"""In a heading or above a column: changes nothing."""
LABEL_HEAD = _set("""
particulars particular metric metrics description item items measure year ended period quarter
results name details ratio ratios head heads financials indicator indicators figures parameter
parameters
""")
MONEY_LABEL = re.compile(
    r"\b(?:expenses?|expenditure|costs?|income|profits?|loss(?:es)?|revenues?|sales|assets?|"
    r"liabilit(?:y|ies)|borrowings?|debts?|tax(?:es)?|cash|dividends?|reserves?|capital|"
    r"investments?|loans?|payables?|receivables?|inventor(?:y|ies)|interest|depreciation|"
    r"amorti[sz]ation|provisions?|value|turnover|equity|earnings|amounts?|deposits?|advances?|"
    r"exports?|imports?|ebitda|ebit)\b", re.I
)  # fmt: skip
RATIO_LABEL = re.compile(
    r"\b(?:to|ratio|cover(?:age)?|days|times|per|number|no|rate|yield|multiple|share|mix|index|"
    r"tonnes|units|months|years|as)\b|[/%]", re.I
)  # fmt: skip
"""A label with one of these is no amount of money, whatever else it says."""
GENERIC = _set("""
total totals other others basic diluted net gross amount amounts sub subtotal balance closing
opening of which including in the and a year period
""")
"""A label of only these words names no measure by itself."""

NEUTRAL = _set("""
a an the its it their this that these company firm of in on for from by with and to at as during
both was were is are had has have been be being stood came come comes reported reports posted posts
recorded registered made earned booked clocked delivered generated saw reached touched hit closed
trades trade traded paid pays carried owed owes shows showed amounted totalled totaled achieved
recording posting reporting earning making having against compared versus vs while whereas
respectively year full fiscal financial ended ending end overall also then thus however meanwhile
addition contrast good strong solid robust healthy total came into within according report
annual filing statement about around roughly approximately approx nearly almost some close more less
over above under below least most up exceeding exceeded crossed than between ranged equal
equals whose basis swung turned
का की के में मे रहा रही रहे था थी थे है हैं हुआ हुई हुए ने से को और कंपनी दर्ज किया कुल वर्ष साल पर तक करीब लगभग
ka ki ke mein me tha thi rahi raha rahe hai hain ne se aur ko kul
""")
"""Around a number: changes nothing about what the number is."""
RISE = (
    r"grew|grown|grows?|rose|risen|rises?|increased?|up|gained|climbed|jumped|surged|higher|"
    r"improved?|expanded?|widened|strengthened|growth|gain|rising|growing|increase"
)
FALL = (
    r"fell|fallen|falls?|declined?|decreased?|down|dropped|drop|shrank|slipped|lower|"
    r"contracted|contraction|narrowed|shrunk|eased|cut|trimmed|dipped|softened|weakened|worsened|falling|declining|decrease|reduced"
)
MOVED = re.compile(rf"\b(?:(?P<rise>{RISE})|(?P<fall>{FALL}))\b", re.I)
STOP = re.compile(
    r";|\b(?:was|were|is|are|came|comes|had|has|have|will|driven|led|helped|supported|aided|"
    r"thanks|due|because|as|which|who|where|while|whereas|but|although|though|and|since)\b"
    r"(?!\s{1,3}(?:on|at|of|compared|against)\b)", re.I
)  # fmt: skip
"""After a number: from here on the sentence speaks of something else."""
CONNECTS = re.compile(
    r";|\b(?:driven|led|helped|supported|aided|thanks|due|because|which|who|where|while|whereas|but|"
    r"although|though|and|since)\b|\bas\b(?!\s{1,3}(?:on|at|of)\b)", re.I
)  # fmt: skip
"""Another statement begins here."""
OPENING = re.compile(
    r"^\s{0,9}(?:despite|although|though|while|thanks to|helped by|driven by|led by|after|"
    r"amid|even though|on the back of|by contrast|in contrast)\b[^,\d]{1,200},", re.I
)  # fmt: skip
"""A first part that gives a reason and no figure."""
UNTRUE = re.compile(
    r"\b(?:untrue|false|falsely|wrong|wrongly|incorrect|incorrectly|inaccurate|myth|rumou?rs?|"
    r"rumou?red|claims?|claimed|claiming|alleged|allegedly|if|unless|would|could|might|should|will|"
    r"shall|exclud(?:e|es|ed|ing)|excl|except|without|ignoring|adjusted|adjusting|normali[sz]ed|"
    r"pro[- ]?forma|underlying|subsidiary|segments?|divisions?|associates?|joint venture|peers?|"
    r"rivals?|targets?|targeted|guidance|forecasts?|estimates?|estimated|expect(?:s|ed|ing)?|plans?|"
    r"planned|budget(?:ed)?|projected|projections?|aims?|likely|assum(?:e|es|ed|ing|ption)|"
    r"hypothetical(?:ly)?|suppose[ds]?|imagine|instead|rather than|far from|fail(?:s|ed)?|missed|"
    r"misses|denie[ds]|deny|hardly|barely|overstated|understated|misstated|contrary|disputed?|"
    r"doubt(?:ful|ed|s)?|nobody|nothing|neither|nor|never|galat|nahi|nahin|agar)\b|गलत|नहीं|अगर|यदि",
    re.I,
)
"""Anywhere in the sentence: the figure may not be so, or not of the company."""
DENIED = re.compile(r"(?:\b(?:not|no|cannot|may)|n['’]t)\b", re.I)
DENIES_THE_LAST = re.compile(
    r"\b(?:untrue|not true|false|wrong|incorrect|not correct|not so|not right|myth|a lie|"
    r"inaccurate|not the case|made up|error|mistake|denied|rumou?r)\b|गलत|नहीं", re.I
)  # fmt: skip
