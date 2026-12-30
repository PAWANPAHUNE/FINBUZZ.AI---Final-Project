"""Does a filled-in form say what the person wrote? Code answers that, not the model.

Every entry must quote the person, and its figure must stand in that quote as the right kind of
figure: a percent, a number of days, or a plain number. So 8% cannot become 0.08, and a number
that nobody named cannot come in. What a rule uses without a word for it is told as well, and so
is a rule that seems to point the other way (meaning.py).
"""

from __future__ import annotations

import re
from decimal import Decimal

from finbuzz.quant import formula, say
from finbuzz.quant.formula import BadFormula, Call, Name, Node
from finbuzz.quant.spec import MARKET_INDEX
from finbuzz.services.strategy import (
    fields,
    index_rules,
    meaning,
    named,
    proof,
    readings,
    second,
    shape,
    vocabulary,
)
from finbuzz.services.strategy.found import FIGURES, PLACES, RULES, Found, places_of, quoted
from finbuzz.services.strategy.meaning import Read, calls, every, with_role
from finbuzz.services.strategy.said import Said, clause_at, figures, plain
from finbuzz.services.strategy.words import Chosen, Draft, Rule
from finbuzz.services.words import many

USUAL = {"rsi": 14, "atr": 14, "volume_ratio": 20}
"""The number of days that is meant when somebody names none."""


# What a rule may use, and the words that ask for it

ASKS: dict[str, str] = {
    "lag": r"cross|before|ago|previous|prior|yesterday|\blast\b|earlier|consecutive|in a row|"
           r"rising|falling|higher|lower|turn|gap|khul|straight|running|lagatar|"
           r"(?:drop|fall|dip|go|move|come)(?:s|es)? (?:back )?(?:below|under|above|over)|"
           r"\b(?:ke|se) (?:upar|neeche|niche) (?:ja|aa|gir)|"
           r"\bkal\b|pichh?l|pehle|\bnew\b|break|brok(?:e|en)\b|\btod(?!ay)\w*|\bgreen\b|\bred\b",
    "sma": r"average|\bavg|(?<![a-z])[sd]?ma\b|moving|ausat|औसत|mean|(golden|death) cross|"
           r"bollinger|(?:above|below|over|under) (?:its |the |their )?\d+[- ]?(?:day|d)s?\b",
    "ema": r"(?<![a-z])d?ema\b|exponential|smoothed|macd",
    "rsi": r"\brsi|relative strength|oversold|overbought",
    "atr": r"\batr|range|volatil",
    "highest": r"high|break|peak|\btop\b|donchian|unch|\btod(?!ay)\w*",
    "lowest": r"\blow|break|bottom|donchian|nich",
    "stdev": r"deviation|\bstd\b|\bsd\b|volatil|bollinger|sigma",
    "zscore": r"z-?score|\bstd\b|\bmean\b|\bsd\b|deviation|sigma|bollinger",
    "change": r"%|percent|\bris|rose|\bfell|\bfall|gain|\bdrop|\blost|\blos|return|momentum|\bup\b|"
              r"\bdown\b|jump|bhag|\bmove|change|\bgir|badh|strong|weak|\bbest|worst|perform|volatil",
    "volume_ratio": r"\bvol\b|volume|turnover|traded",
    "rank": r"\bnearest\b|\bclosest\b|\btop\b|\bbest|\bmost\b|highest|lowest|strong|weak|worst|"
            r"\brank|biggest|largest|\bleast\b|sabse",
    "above_index": r"\blag(?:s|ging)?\b|index|nifty|sensex|market|s&p|nasdaq|\bdow\b|"
                   r"(?:out|under)perform|\bbeat|relative",
    "weekday": r"(mon|tues|wednes|thurs|fri)day|day of the week|weekday",
    "month": r"month|january|february|march|april|\bmay\b|june|july|august|september|october|"
             r"november|december",
    "open": r"\bopen|\bgap|green|\bred\b|candle|khul",
    "high": r"high|break|range|peak|\btod(?!ay)\w*|touch",
    "low": r"\blow|break|range|bottom|\bdip|touch",
    "close": r"clos|price|\bband|bhav|\btrad|cross|above|below|\bover\b|under|upar|neeche|beyond",
    "price": r"price|₹|\brs\b|rupee|\$|dollar|\bcost|bhav|\d (?:pe|par)\b|\bat \d|@",
    "volume": r"volume|traded|turnover|liquid",
}  # fmt: skip
"""What a person says when they mean it. In English and in Hindi with Latin letters."""
_ASKS = {name: re.compile(pattern) for name, pattern in ASKS.items()}
_OBVIOUS = "close"
"""Never doubted: everybody means it without a word. It proves nothing either."""
_MACD = (12, 26, 9)
_BAND_DAYS = 20
_IN_A_ROW = re.compile(
    r"in a row|consecutive|straight|lagatar|running|"
    r"\b\d+ (?:red|green|down|up|bullish|bearish|laal|hari) (?:days?|candles?|din)\b|"
    r"\bhigher highs?\b.* for \d+ days|\blower lows?\b.* for \d+ days"
)
_NO = re.compile(r"\b(no|not|never|without|nahi|nor|nothing)\b|n't\b")


_LATER = re.compile(r"whichever (?:is |comes |happens |one is )*(?:later|last|latest)\b")
_EACH_FRIDAY = re.compile(
    r"\b(?:every|each|har) (?:friday|shukra\w*|weekend)\b|\bend of (?:the|each) week\b"
)
_EACH = re.compile(r"(?:every|each|per|once an?|beginning of|start of|first|har|end of|\bin an?)\b")
_EVERY = {"week": r"week|haft|monday|somvar", "month": r"month|mahin"}


def look(draft: Draft, words: str, market: str = "IN") -> Found:
    """Everything in the form that does not stand on the person's own words."""
    whole = plain(words)
    found = Found(whole, figures(whole), names=[plain(s.words) for s in draft.shares])
    for name in RULES:
        if (rule := getattr(draft, name)) is not None:
            _rule(found, name, rule)
    for name in FIGURES:
        if (figure := getattr(draft, name)) is not None:
            fields.look_at(found, name, figure)
    _universe(found, draft)
    _vague(found, draft)
    if held := draft.choose:
        _chosen(found, held)
    if held := draft.futures:
        quote = quoted(found, "futures", held.words)
        clauses = [clause_at(whole, p.start) for p in places_of(quote, whole)]
        if quote and (not re.search(r"futures?\b|f&o|\bfut\b", quote)
                      or all(_NO.search(c) for c in clauses)):  # fmt: skip
            found.fault(f"“{quote}” does not ask for futures")
    for held in draft.cannot:
        quoted(found, "what cannot be said", held.words)
    if draft.fee_per_order and draft.fee_percent and (hit := fields.LOWER.search(whole)):
        found.quotes.append(hit[0])
    if hit := _LATER.search(whole):
        found.fault(f"“{hit[0]}”: here the first reason to sell that comes true sells", hard=False)
    _borne_out(found, draft)
    index_rules.look_at(found, draft, market)
    if hit := _PART_SOLD.search(whole):
        found.fault(f"“{hit[0]}”: here a sale is always of all the shares", hard=False)
    shape.look_at(found, draft)
    found.lost = _forgotten(found, draft)
    found.strange = vocabulary.lost(found, draft)
    return found


_PART_SOLD = re.compile(
    r"\b(?:book|sell|exit|take out|becho|nik[al]\w*) (?:some|half|part|a (?:third|quarter|part)|"
    r"one[- ](?:third|half)|aadha|partial\w*|\d+ ?% (?:of (?:the|my) )?(?:position|quantity|qty|"
    r"holding|shares))\b|\bpartial (?:profit|exit|booking)\b|\b(?:rest|remaining|baaki) "
    r"(?:with|at|on|half|shares|quantity|position)\b"
)


def _borne_out(found: Found, draft: Draft) -> None:
    """Every direction needs a word, and every condition in the words a rule."""
    texts = [held.words for n in FIGURES if (held := getattr(draft, n))]
    texts += [*draft.left_over, *(c.words for c in draft.cannot)]
    texts += [held.words for held in (draft.choose, draft.futures) if held]
    others = [p for text in texts for p in places_of(plain(text).strip(" .,;:\"'"), found.whole)]
    for name, raw, read in found.rules:
        apart = [*others, *(at for n, _, r in found.rules if n != name
                            for held in r.quotes for at in held)]  # fmt: skip
        told = _BACK.format(quote=" | ".join(_quotes(found, read))) in found.counted
        bought = found.bought if name == "sell_when" else None
        for text, is_doubt in proof.doubts(name, read, raw, apart, None if told else bought,
                                           is_told=told):  # fmt: skip
            if is_doubt:
                found.fault(f"{PLACES[name]}: {text}", hard=False)
            else:
                found.tell(text)


def _quotes(found: Found, read: Read) -> list[str]:
    return [found.whole[slice(*places[0])] for places in read.quotes if places]


_SOLD = re.compile(r"\b(?:sell|exit|bech\w*|nik[al]\w*)\b")
_BOUGHT = re.compile(r"\b(?:buy|khari\w*|pick|enter|rebalanc\w*|choose|review|check|lo)\b")


def _chosen(found: Found, held: Chosen) -> None:
    place = "when purchases are chosen"
    if not (quote := quoted(found, place, held.words)):
        return
    # "The best 6 month return" says how far to look back, not how often to choose.
    text = re.sub(r"\d+[- ]*(?:weeks?|months?)\b", " ", quote)
    if held.every == "week" and _EACH_FRIDAY.search(text) and "weekday" not in {
            n for _, tree, _ in found.rules for n in _used(tree)}:  # fmt: skip
        found.tell(f"“{quote}” is read as: after the close of the last trading day of each week.")
        return
    if not (re.search(_EVERY[held.every], text) and (_EACH.search(text) or "ly" in text)):
        found.fault(f"{place}: “{quote}” does not say every {held.every}")
    elif proof.is_day(text) or any(calls(tree, "weekday") for name, tree, _ in found.rules
                                   if name == "buy"):  # fmt: skip
        found.fault(f"{place}: a named day of the week belongs in the rule to buy as weekday(), "
                    "and choose stays empty: both together would hardly ever buy")  # fmt: skip
        return
    around = [meaning.part_at(found.whole, p.start) for p in places_of(quote, found.whole)]
    if all(_SOLD.search(text) and not _BOUGHT.search(text) for text in around):
        found.tell(f"“{quote}” stands beside the sale. Here purchases are chosen every "
                   f"{held.every}, and whether to sell is looked at every day.")  # fmt: skip


_FILLERS = frozenset(("a", "an", "the", "of", "or", "and", "is", "to", "in", "at", "for", "("))


def _forgotten(found: Found, draft: Draft) -> list[str]:
    whole = found.whole
    apart = [plain(w) for w in (*draft.left_over, *(c.words for c in draft.cannot))]
    covered = [tuple(p) for text in apart for p in places_of(text.strip(" .,;:\"'"), whole)]
    if draft.index:
        # The 50 of Nifty 50, and no other figure that a long quote may hold.
        digits = {Decimal(d) for d in re.findall(r"\d+", named.title_of(draft.index.name))}
        covered += [s.at for s in found.figures(plain(draft.index.words)) if s.value in digits]
    for share in draft.shares:
        covered += [tuple(p) for p in places_of(plain(share.words), whole)]
    ways: dict[tuple[int, int], bool] = {}
    # "50,000" can be read as 50 and 0 as well, and is no zero for that.
    sizes = {s.at: max(o.value for o in found.said if o.at == s.at) for s in found.said}
    for said in (s for s in found.said if s.must):
        # "one share" and "each one" are no figures of a rule, "1% risk" is one.
        is_none = sizes[said.at] in (0, 1) and said.kind == "plain"
        is_used = is_none or said.at in found.used or _said_before(found, said)
        ways[said.at] = ways.get(said.at, False) or is_used
    # "half of the account" can be read as 0.5 and as 50%. One of them is enough.
    covered += [at for at, is_used in ways.items() if is_used]
    lost = [at for at in ways if not any(a < at[1] and at[0] < b for a, b in covered)]
    return list(dict.fromkeys(clause_at(whole, at) for at, _ in lost))


def _said_before(found: Found, said: Said) -> bool:
    """The same figure of the same thing: "the 20-day average" said twice, and not "after 20
    days" beside it."""

    def beside(at: tuple[int, int]) -> set[tuple[str, str]]:
        before = re.findall(r"[^\W\d_]+|\(", found.whole[: at[0]])[-1:]
        behind = re.findall(r"[^\W\d_]+", found.whole[at[1] : at[1] + 30])[:1]
        return {("before", w) for w in before if w not in _FILLERS} | {
            ("behind", w) for w in behind if w not in _FILLERS
        }

    return any(
        s.at in found.used and (s.value, s.kind) == (said.value, said.kind)
        and beside(s.at) & beside(said.at) for s in found.said
    )  # fmt: skip


# One rule


MOST_QUOTE = 250
"""Letters. A quote of nearly everything proves nothing."""


def _rule(found: Found, name: str, held: Rule) -> None:
    place = PLACES[name]
    quotes = [q for words in held.words if (q := quoted(found, place, words))]
    try:
        tree = formula.parse(held.rule, readings.names())
        formula.check(tree, {}, readings.first(tree))
        in_words = say.rule(held.rule, {}, readings.first(tree))
    except BadFormula as problem:
        found.fault(f"{place}: “{held.rule[:120]}”: {problem}")
        # That is the fault. The figures in its words are not forgotten as well.
        found.used |= {s.at for q in quotes for s in found.figures(q)}
        return
    if len(quotes) < max(1, len(held.words)):
        if not held.words:
            found.fault(f"{place}: it does not name the words it stands on")
        return
    quote = " | ".join(quotes)
    if any(isinstance(n, formula.Compare) and second.never_true(n) for n in every(tree)):
        found.fault(f"{place}: “{held.rule[:120]}” is never true, because the highest or lowest "
                    "price of these days holds the one of today: put lag(..., 1) around "
                    "highest() or lowest()")  # fmt: skip
        return
    if any(second.never_both(n) for n in every(tree)):
        found.fault(f"{place}: “{held.rule[:120]}” is never true, because no price can be on both "
                    "sides at once")  # fmt: skip
        return
    if len(quote) > MOST_QUOTE:
        found.fault(f"{place}: name only the words that ask for this rule, not all of them")
        return
    if any(isinstance(n, formula.Minus) and n.of == Name("low_volatility") for n in every(tree)):
        found.fault(f"{place}: low_volatility is highest for the calmest share already, so it "
                    "takes no minus")  # fmt: skip
        return
    if any(isinstance(n, formula.Minus) and n.of == Name("momentum") for n in every(tree)) and not (
        meaning.LOWEST.search(quote)
    ):
        found.fault(
            f"{place}: “{quote}” asks for the strongest and not for the weakest", hard=False
        )
    proven = _numbers(found, place, tree, quotes)
    if name == "sell_when":
        _since_the_purchase(found, place, tree, quotes)
    for reading in map(readings.by_name, readings.used(tree)):
        if (
            name == "sell_when"
            and _refers_back(found, quotes)
            and (
                reading.name in _used(found.bought)
                and not (reading.said and reading.said.search(quote))
            )
        ):
            found.tell(_BACK.format(quote=quote))
        elif reading.said is None or not reading.said.search(quote):
            found.fault(f"{place}: “{quote}” does not speak of “{reading.what}” ({reading.name})")
        proven = True
    used = {n for n in _used(tree) if n != _OBVIOUS} - readings.names()
    if any(readings.by_name(n).kind == "figure" for n in readings.used(tree)):
        used -= {"rank"}  # "Momentum, 10 stocks": the 10 with the highest of it.
    unsaid = sorted(n for n in used if not _ASKS[n].search(quote))
    if name == "sell_when" and _refers_back(found, quotes) and set(unsaid) & _used(found.bought):
        unsaid = [n for n in unsaid if n not in _used(found.bought)]
        found.tell(_BACK.format(quote=quote))
    is_close = _OBVIOUS in _used(tree) and _ASKS[_OBVIOUS].search(quote)
    if not (proven or used - set(unsaid) or is_close):
        found.fault(f"{place}: nothing in “{quote}” asks for {in_words}")
        return
    # "RSI < 25 buy, > 50 sell" speaks of the RSI both times, although 50 could be a price.
    of_rsi = name == "sell_when" and found.bought is not None and "rsi" in _used(found.bought)
    never = {"ema", "price"} if of_rsi else {"ema"}
    unsaid = [n for n in unsaid if n not in _confirmed(found, name, tree, quotes) - never]
    for unasked in unsaid:
        found.fault(f"{place}: no word in “{quote}” asks for {_called(unasked)} ({unasked})",
                    hard=False)  # fmt: skip
    if name == "buy":
        found.bought = tree
    said = list(dict.fromkeys(s for q in quotes for s in found.figures(q)))
    # With any reading in its place, "golden cross" is a crossing and "low volatility" the lowest.
    raw, tree = tree, readings.filled(tree, readings.first(tree))
    read = Read(tree, found.whole, [places_of(q, found.whole) for q in quotes], said)
    for doubt in meaning.doubts(name, read):
        found.fault(f"{place}, “{quote}”: {doubt}", hard=False)
    found.rules.append((name, raw, read))


def _confirmed(found: Found, name: str, tree: Node, quotes: list[str]) -> set[str]:
    """What stands in a comparison that code reads in the words as well."""
    read = Read(tree, found.whole, [places_of(q, found.whole) for q in quotes], found.said)
    pieces = proof.pieces(read, {"buy": "buy", "sell_when": "sell"}.get(name))
    there = [r for held in second.read([(p.at.start, p.text) for p in pieces], found.said)
             for r in held]  # fmt: skip
    return {n for node, _ in proof.comparisons(tree) if second.confirmed(node, there)
            for n in _used(node)}  # fmt: skip


_BACK = "“{quote}” does not say of what. It is read as the same figure as in the rule to buy."


def _refers_back(found: Found, quotes: list[str]) -> bool:
    """ "Sell when it is above 70", "when it leaves the top 10": the sale speaks of what the
    purchase looked at. Not when it names a number of days of its own."""
    own = [s for q in quotes for s in found.figures(q)]
    return found.bought is not None and not any(
        s.kind == "days" or meaning.is_of_prices(found.whole, s) for s in own
    )


def without_a_time(whole: str, tree: Node) -> list[tuple[Node, Decimal]]:
    """Each change from one day to the next against a percentage that the person named without any
    word of a time. "5% gire" does not say from where."""
    made = []
    for node in every(tree):
        if not (isinstance(node, formula.Compare) and isinstance(node.right, formula.Number)):
            continue
        value = meaning.exact(node.right.value)
        if node.left == Call("change", (Name("close"), formula.Number(1.0))) and value:
            clauses = [clause_at(whole, s.at[0]) for s in figures(whole)
                       if s.kind == "percent" and s.value == abs(value)]  # fmt: skip
            if clauses and not any(meaning.BY_DAY.search(c) for c in clauses):
                made.append((node, value))
    return made


def _since_the_purchase(found: Found, place: str, tree: Node, quotes: list[str]) -> None:
    for _, value in without_a_time(found.whole, tree):
        field_, what = ("stop_percent", "fall") if value < 0 else ("target_percent", "rise")
        found.fault(f"{place}: “{' | '.join(quotes)}” names no day, so this {what} counts from the "
                    f"purchase: use {field_}")  # fmt: skip


def _called(name: str) -> str:
    if name in say.PRICES:
        return say.PRICES[name]
    text = say.SENTENCES[name].partition(" over {days}")[0]
    return text.format(x="a value", days="n days", index="its index").rstrip(",")


def _used(tree: Node) -> set[str]:
    return {node.name for node in every(tree) if isinstance(node, (Call, Name))}


def _numbers(found: Found, place: str, tree: Node, quotes: list[str]) -> bool:
    """Whether the rule holds a number that the person named. Each number must be one of those, or
    follow from one, or be the usual number of days."""
    proven, quote = False, " | ".join(quotes)
    said = [(s, q) for q in quotes for s in found.figures(q)]
    _in_a_row(found, place, tree, said, quote)
    for value, role in with_role(tree):
        if role in ("weekday", "month"):
            if not meaning.names_day(value, role, quote):
                found.fault(f"{place}: “{quote}” does not name {_called(role)} with the number "
                            f"{int(value)}")  # fmt: skip
            proven = True
        elif role:
            proven |= _period(found, place, value, role, said, quote)
        elif _threshold(found, value, said):
            proven |= value not in (0, 1)
        else:
            found.fault(_strange(place, value, [s for s, _ in said], quote))
    return proven


def _in_a_row(found: Found, place: str, tree: Node, said: list[tuple[Said, str]],
              quote: str) -> None:  # fmt: skip
    """Three days in a row need three days in the rule. Its lags are then all accounted for."""
    if not _IN_A_ROW.search(quote):
        return
    back = max((int(c.args[-1].value) for c in calls(tree, "lag")
                if isinstance(c.args[-1], formula.Number)), default=0)  # fmt: skip
    # Three days above an average are looked at with two lags, three higher closes with three.
    least = 1 if "open" in _used(tree) or proof.is_a_state(tree) else 0
    if _LEVEL_IN_A_ROW.search(quote) and not proof.is_a_state(tree):
        found.fault(f"{place}: “{quote}” asks the same of each of these days, and the rule asks "
                    "something else of the days before", hard=False)  # fmt: skip
    for s, own in said:
        if meaning.is_of_prices(found.whole, s):
            continue
        if s.kind in ("days", "plain") and _IN_A_ROW.search(clause_at(found.whole, s.at[0])):
            if s.value - least <= back <= s.value:
                found.uses(s, own)
            elif not calls(tree, "lag", "highest", "lowest") or back:
                found.fault(f"{place}: “{quote}” asks for {s.value:f} days in a row, and the rule "
                            f"looks at {max(back, 1)}")  # fmt: skip


_LEVEL_IN_A_ROW = re.compile(
    r"\b(?:above|below|under|over)\b[^,.;]*\b(?:for|since) (?:the )?(?:last |past )?\d+ \w+ "
    r"(?:in a row|straight|consecutively|running)"
)
_STANDS_FOR_LEVEL = re.compile(r"(?:above|below|under|over|than|neeche|upar|[<>=])\s*$")
_IN_BRACKETS = re.compile(r"(?:rsi|atr|[sed]?ma|average|z-?score)\s?\($")


def _period(
    found: Found, place: str, value: Decimal, function: str, said: list[tuple[Said, str]],
    quote: str,
) -> bool:  # fmt: skip
    # In "RSI(14) is below 30" the 30 is no number of days.
    # In "above 44 ema" the 44 is one.
    fit = [(s, q) for s, q in said if s.value == value and _can_be_days(found.whole, s)]
    if fit:
        best = min(fit, key=lambda p: (p[0].at in found.used, p[0].kind != "days", bool(p[0].told)))
        found.uses(*best)
        is_ema = bool(_EXPONENTIAL.match(found.whole, best[0].at[1])
                      or found.whole[slice(*best[0].at)].endswith("ema"))  # fmt: skip
        if (
            is_ema
            and function == "sma"
            or _SIMPLE.match(found.whole, best[0].at[1])
            and (function == "ema")
        ):
            right = "ema" if is_ema else "sma"
            found.fault(f"{place}: “{quote}” asks for {_called(right)} ({right})")
        return True
    if value in _MACD and "macd" in quote:
        found.fill("The MACD is taken over 12, 26 and 9 trading days, the usual numbers.")
        return True
    if value == _BAND_DAYS and "bollinger" in quote and function in ("sma", "stdev", "zscore"):
        found.fill("The Bollinger bands are taken over 20 trading days and 2 standard deviations, "
                   "the usual numbers.")  # fmt: skip
        return True
    if (
        place == PLACES["sell_when"]
        and _refers_back(found, [quote_ for _, quote_ in said])
        and ((value, function) in set(with_role(found.bought)))
    ):
        if USUAL.get(function) != value:
            found.tell(_BACK.format(quote=quote))
        return True
    days = many(int(value), "trading day")
    is_row = function == "lag" and _IN_A_ROW.search(quote)
    if is_row and any(s.kind in ("days", "plain") and value <= s.value for s, _ in said):
        return True
    if value == 1 and function in ("lag", "change", "above_index"):
        return False  # From one day to the next.
    if (value, function) == (_BAND_DAYS, "sma") and re.search(r"turnover|volume", quote):
        found.fill("The average turnover is taken over 20 trading days, the usual number.")
        return False
    if USUAL.get(function) == value:
        name = {"rsi": "RSI", "atr": "ATR"}.get(function, "average volume")
        found.fill(f"The {name} is taken over {days}, the usual number.")
        return False
    found.fault(f"{place}: “{quote}” does not name {days} for {_called(function)}")
    return False


_EXPONENTIAL = re.compile(r"[- ]*(?:days?|d|period|din)?[- ]*(?:ke |ka |ki )?(?:exponential|ema\b)")
_SIMPLE = re.compile(r"[- ]*(?:days?|d|period|din)?[- ]*(?:ke |ka |ki )?(?:simple|[sd]ma\b)")


def _can_be_days(whole: str, said: Said) -> bool:
    if said.kind == "plain":
        return meaning.is_of_prices(whole, said) or not _STANDS_FOR_LEVEL.search(
            whole[: said.at[0]]
        )
    return said.kind == "days"


_OF_THE_PRICE = re.compile(
    r"\s*of (?:the |its |their |day(?:'s)? |today's |daily )*(?:price|close|share price|bhav|range|"
    r"average|avg)\b"
)


def _threshold(found: Found, value: Decimal, said: list[tuple[Said, str]]) -> bool:
    for s, quote in said:
        if s.kind == "plain" and _IN_BRACKETS.search(found.whole[: s.at[0]]):
            continue
        part = s.value / 100
        if s.kind == "percent" and value == part and _OF_THE_PRICE.match(found.whole, s.at[1]):
            found.uses(s, quote)
            return True  # "Less than 2% of its price" is 0.02 * close.
        if (s.value == value and s.kind != "days") or (
            s.kind == "percent" and value in (1 - part, 1 + part)
        ):
            found.uses(s, quote)
            return True
    if value == 2 and "bollinger" in found.whole:
        return True  # Two standard deviations. _period tells it with the days.
    return value in (0, 1) or (value == 100 and any(s.kind == "percent" for s, _ in said))


def _strange(place: str, value: Decimal, said: list[Said], quote: str) -> str:
    shown = f"{value.normalize():f}"
    if any(s.kind == "percent" and s.value == value * 100 for s in said):
        right = f"{(value * 100).normalize():f}"
        return f"{place}: write percent as percent, {right} and not {shown}"
    return f"{place}: the number {shown} is not in the words “{quote}”"


# Which shares


_NAMES_MORE = re.compile(
    r"\b(?!(?:shares?|stocks?|ltd|limited|the|only|company|india|nse|bse|ka|ke|ki|ko|me|mein|in|of|"
    r"on|equity)\b)[a-z&-]{2,}"
)
_MARKET = re.compile(r"(?:the |overall |broad |whole )*(?:market|bazaar|bazar)")


def _universe(found: Found, draft: Draft) -> None:
    for held, place in ((draft.index, "the index"), (draft.market, "the index of the rule")):
        if held is None:
            continue
        quote = quoted(found, place, held.words)
        size = next((r for r, name in readings.GENERAL.items() if name == held.name), "")
        if size and place == "the index":
            is_it, told = bool(readings.get(size).said.search(quote)), ""
        elif place != "the index" and _MARKET.fullmatch(quote):
            is_it = held.name in MARKET_INDEX.values()
            told = f"“{quote}” is read as the index {named.title_of(held.name)}."
        else:
            is_it, told = named.is_named(held.name, quote)
        if quote and not is_it:
            found.fault(f"{place}: “{quote}” does not name {held.name[:40]}")
        found.tell(told)
    if (draft.only_when or draft.sell_market) and not draft.market:
        found.fault("the index of the rule: a rule on the index alone needs its name in market")
    for share in draft.shares:
        quote = quoted(found, "the shares", share.words)
        if quote and plain(share.symbol).replace(" ", "") != quote.replace(" ", ""):
            if plain(share.symbol) in quote.split() and _NAMES_MORE.search(
                quote.replace(plain(share.symbol), "", 1)
            ):
                found.fault(f"the shares: “{quote}” names more than {share.symbol.upper()}",
                            hard=False)  # fmt: skip
            found.tell(f"“{quote}” is taken for the share with the symbol {share.symbol.upper()}. "
                       "Check that this is the one you mean.")  # fmt: skip


def _vague(found: Found, draft: Draft) -> None:
    """A word such as "oversold" that no figure makes exact must stand in the form by its name.
    Else the model has chosen a reading, and the person would not know."""
    for reading, said in vague(draft, found.whole):
        found.fault(f"“{said}” has several exact readings and the words choose none: write "
                    f"{reading.name} there and no formula of your own, or put it in left_over "
                    "when it only names the strategy")  # fmt: skip


def vague(draft: Draft, whole: str) -> list[tuple[readings.Reading, str]]:
    """The words with several readings that the form is silent about."""
    trees, made = [], []
    for name in RULES:
        if held := getattr(draft, name):
            try:
                trees.append(formula.parse(held.rule, readings.names()))
            except BadFormula:
                return []  # That is told already.
    there = [readings.by_name(n) for tree in trees for n in readings.used(tree)]
    apart = [plain(w) for w in (*draft.left_over, *(c.words for c in draft.cannot))]
    apart = [tuple(p) for text in apart for p in places_of(text.strip(" .,;:\"'"), whole)]
    ordered = [plain(w).strip(" .,;:\"'") for w in draft.first.words] if draft.first else []
    in_order = [p for text in ordered for p in places_of(text, whole)]
    for reading in readings.all_of_them().values():
        if reading.said is None or reading.kind not in ("rule", "figure"):
            continue
        for hit in reading.said.finditer(whole):
            if any(p.start <= hit.start() < p.end for p in in_order):
                continue  # "Higher volume first" is an order and no condition.
            clause = clause_at(whole, hit.start())
            if any(a <= hit.start() < b for a, b in apart) or any(
                r is reading or r.said and any(
                    o.start() < hit.end() and hit.start() < o.end()
                    for o in r.said.finditer(whole)) for r in there
            ):  # fmt: skip
                continue
            own = _own_figures(draft, whole, clause, hit.start())
            if not any(_makes_exact(reading, own, c) for tree in trees for c in every(tree)):
                made.append((reading, hit[0]))
    return made


_GOES_ON = re.compile(r"[,;(]\s*(?=(?:i\.?e\.?|that is|meaning|matlab|yaani|rsi|below|under|above|"
                      r"over|at|less|more|within|[<>]|\d))")  # fmt: skip


def _own_figures(draft: Draft, whole: str, clause: str, at: int) -> set[Decimal]:
    """The figures that belong to a word: in its own part of the sentence, and in the next one when
    it only explains it ("oversold, below 25"). The 50 of Nifty 50 is none."""
    begin = whole.rfind(clause, 0, at + len(clause))
    end = begin + len(clause)
    if (more := _GOES_ON.match(whole, end)) and "cross" not in clause_at(whole, more.end()):
        end = more.end() + len(clause_at(whole, more.end()))
    lists = [draft.index.words] if draft.index else []
    apart = [p for w in lists for p in places_of(plain(w), whole)]
    return {s.value for s in figures(whole) if begin <= s.at[0] < end
            and not any(p.start <= s.at[0] < p.end for p in apart)}  # fmt: skip


def _makes_exact(reading: readings.Reading, own: set[Decimal], node: Node) -> bool:
    """Whether the person's own figure for this word stands in a comparison of the same thing."""
    if not isinstance(node, formula.Compare):
        return False
    if not {n.name for n in every(node) if isinstance(n, (Call, Name))} & reading.exact_with:
        return False
    numbers = {value for value, _ in with_role(node)}
    return any({v, 1 - v / 100, 1 + v / 100} & numbers for v in own)


# What became no rule

_SMALL = re.compile(
    "buy|buys|buying|sell|sells|selling|hold|share|shares|stock|stocks|trade|trades|position|"
    "positions|when|if|that|which|the|a|an|and|or|in|on|at|of|to|from|for|with|each|every|"
    "any|all|its|their|it|them|is|are|be|as|by|my|me|i|want|would|like|please|only|then|so|"
    "also|after|get|out|into|per|one|day|days|price|prices|index|member|members|rule|rules|"
    "strategy|kharido|becho|jab|ke|ka|ki|ko|se|ho|hai|mein|aur|ya|par|tab|jo|wo|use|har|"
    "while|first|put|take|takes|count|up|down|go|long"
)
"""Words that say nothing by themselves."""
_TELLING = [held for name, held in _ASKS.items() if name not in ("close", "price")]
_TELLING.append(
    re.compile(r"\b(?:daily|weekly|monthly|quarterly|yearly|rebalanc\w*|hafte|mahine)\b")
)
_MOST_ALONE = 3
"""So many other words together are always shown. Fewer are when they seem to ask for something."""


_BEGINS = re.compile(r"(?:(?:and|or|but|with|aur|ya|lekin|&) )?")


def _is_made(part: str, found: Found) -> bool:
    """Whether code reads a comparison there that one of the rules holds, although the model did
    not quote these words."""
    if named.INDEX.search(part) and proof.names_a_way(part):
        return False  # The rules here speak of a share.
    start = max(found.whole.find(part), 0) + _BEGINS.match(part).end()  # type: ignore[union-attr]
    before, clause = clause_at(found.whole, max(start - 3, 0)), clause_at(found.whole, start + 1)
    pieces = [(found.whole.find(text), text) for text in dict.fromkeys((before, clause))]
    there = second.read(pieces, found.said)[-1]
    nodes = [n for _, raw, _ in found.rules for n, _ in proof.comparisons(raw)]
    return bool(there) and all(r.pairs and r.is_sure and second.is_there(r, nodes) for r in there)


def unused(words: str, draft: Draft, found: Found) -> list[str]:
    """The person's words that no rule stands on: those the model left, and those it did not."""
    whole, left = found.whole, []
    for piece in draft.left_over:
        piece = plain(piece).strip(" .,;:\"'")
        if len(piece) > 1 and piece in whole:
            left.append(piece)
    covered = [False] * len(whole)
    for quote in (*found.quotes, *left):
        for start, end in places_of(quote, whole):
            covered[start:end] = [True] * (end - start)
    # "Infosys" in the middle of a sentence is a name, and may be a share that was left out.
    names = {plain(w) for w in re.findall(r"(?<=[a-z,] )[A-Z][\w&-]+", " ".join(words.split()))}
    rest = "".join("\n" if c else sign for c, sign in zip(covered, whole, strict=True))
    lost = []
    for part in re.split(r"\n+|[.;,!?](?=\s|$)", rest):
        part = part.strip(" -:\"'()")
        if vocabulary.NONE_OF_IT.fullmatch(part):
            continue  # "No stop loss", and there is none.
        big = [w for w in re.findall(r"[^\s\d_.,;:()\"'/-]+", part) if not _SMALL.fullmatch(w)]
        asks = [
            w
            for w in big
            if w in names
            or (
                any(a.search(w) for a in _TELLING)
                and not re.fullmatch(r"(strong|weak|high|low)ly", w)
            )
        ]
        # "But nifty is up" is short, and still a rule.
        is_wish = proof.names_a_way(part) and (len(big) >= _MOST_ALONE or named.INDEX.search(part))
        if (is_wish or asks) and not _is_made(part, found):
            lost.append(part)
    return [*left, *found.lost, *lost]


def without_doubles(texts: list[str]) -> list[str]:
    """Each once, and none that stands in a longer one."""
    told = list(dict.fromkeys(texts))
    return [t for t in told if not any(t != other and f" {t} " in f" {other} " for other in told)]
