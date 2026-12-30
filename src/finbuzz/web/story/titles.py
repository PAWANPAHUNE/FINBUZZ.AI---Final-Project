"""Plain names for the steps, models, sources and failures of a run. No code name gets to a page."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime

from finbuzz.data import registry, titles
from finbuzz.services.registry import get
from finbuzz.services.words import many
from finbuzz.web.story.shape import Source

STEPS = {
    "account": "Opened the practice account", "allow": "Noted that orders are allowed again",
    "answers": "Saved your answers", "ask": "Asked for your yes", "cancel": "Cancelled the order",
    "chains": "Read how the services work together", "check": "Checked the order",
    "check again": "Checked the order once more", "compare": "Compared with the original project",
    "condition": "Looked if the condition of the order is met",
    "days": "Counted the trading days", "decide": "Carried out what you decided",
    "draft": "Read what you want to save", "drop": "Took it out of your list",
    "end": "Closed the practice account", "entry": "Saved the purchase",
    "exit": "Saved the sale", "file": "Made the file", "first day": "Looked for the first day",
    "given up": "Noted that you gave up this trade", "gone": "Took the day out of your list",
    "held back": "Set days aside that the test may not see", "holdings": "Read your holdings",
    "in few words": "Put your portfolio in a few words", "index": "Read the index",
    "issue": "Saved the new issue", "judge": "Saved your verdict",
    "limit symbols": "Looked up the shares in your limits", "limits": "Saved your limits",
    "look": "Opened the unseen days, and noted it", "market days": "Read the days of the market",
    "match": "Matched the rows with real shares", "measure": "Measured the trade",
    "members": "Read who belonged to the index", "moves": "Read how prices moved",
    "names": "Looked for shares that have a new name", "new": "Saved the new idea",
    "older index": "Read older days of the index", "older prices": "Looked for older prices",
    "open": "Read what is still open", "other portfolios": "Read your other portfolios",
    "past": "Saved the earlier issues", "plans": "Worked out the plans",
    "practice": "Saved the practice cases", "prices": "Read prices",
    "promises": "Saved the promises", "read the form again": "Read the form again",
    "release": "Saved the release day", "replay": "Looked for the saved replay",
    "roles": "Read which roles there are", "route": "Chose the way", "rule": "Saved the rule",
    "rules": "Checked the rules", "save": "Saved your portfolio",
    "sealed": "Locked your holdings away", "setups": "Saved the setups",
    "share": "Looked up the share", "shares of the index": "Read which shares are in the index",
    "splits": "Looked for splits",
    "splits in the prices": "Looked for splits in the prices",
    "still the same": "Checked that nothing has changed",
    "stop": "Stopped all orders", "strategy": "Read or saved the strategy",
    "test": "Saved the test", "ticket": "Saved the order", "tickets": "Read your open orders",
    "trading days": "Read the trading days", "tries": "Counted the tries",
    "unseen days": "Read the days that were set aside", "what": "Read what the report is about",
    "what to expect": "Worked out what to expect", "which answer": "Looked for the answer",
    "which one": "Looked for the note", "which test": "Looked for the test",
    "words": "Saved your words",
}  # fmt: skip
YOURS = ("holdings", "other portfolios", "open", "tickets")
"""Steps that read what you saved. Their sources stand with the result."""
_BEGINS = {
    "look:": "Looked for something you may not have meant",
    "market day": "Worked through one market day", "ticket ": "Looked at one open order",
}  # fmt: skip
OTHER = "A part of the work"

PROMPTS = {
    "check.support": "Checked if the source says so",
    "explain.blind": "Put the result in plain words, without seeing the figures",
    "explain.figures": "Explained the figures of a file",
    "explain.result": "Put the result in plain words",
    "extract.actions": "Read the company events", "extract.orders": "Read the orders",
    "extract.results": "Read the results", "filter": "Turned your words into a filter",
    "capsule.compact": "Put the older talk on one page",
    "gym.judge_search": "Judged how well a search went",
    "macro.second_opinion": "Gave a second opinion",
    "portfolio.ask": "Picked the view that answers your question",
    "portfolio.limits": "Read your limits from your words",
    "portfolio.opponent": "Argued against the plan",
    "research.debate_against": "Argued against the share",
    "research.debate_for": "Argued for the share",
    "research.debate_judge": "Judged the two sides",
    "research.promises": "Looked for promises in the text", "research.read": "Read the document",
    "strategy.from_words": "Turned your words into rules",
    "studio.draft": "Wrote a first version of the skill", "studio.review": "Reviewed the skill",
    "studio.trial": "Tried the skill",
}  # fmt: skip
ASKED_A_MODEL = "Asked a model"

WORK = {
    "structured": "choosing steps and filling in forms", "explain": "explaining a result",
    "research": "research with tools", "critical": "judgements",
}  # fmt: skip
OF_A_QUESTION = {
    "calculate": ("sum", "Calculated"),
    "find_in_finbuzz": ("search", "Looked up what Finbuzz can do"),
    "market_rule": ("sum", "Looked the rule up"),
    "sale_after_tax": ("sum", "Worked out a sale after charges and tax"),
    "trade_cost": ("sum", "Worked out the charges of a trade"),
}  # fmt: skip
"""The fixed tools of a question (harness/tools.py): what each one is, and its name for people."""

PROBLEMS = {
    "limit": "The free limit was used up for the moment",
    "busy": "The model did not answer in time", "bad_key": "The key was not accepted",
    "billing": "It would have cost money, so it was not used",
    "bad_output": "What came back could not be read", "refused": "The model refused",
    "setup": "It is not set up on this Mac",
    "locked": "AI models are switched off on this computer",
}  # fmt: skip

_WITH = re.compile(r" \(with [^)]*\)$")
_ONE = {
    "prices": "Prices", "instrument": "Name and kind", "members": "Members",
    "splits": "Splits", "actions": "Splits and dividends", "figures": "Company figures",
    "nav": "Fund values", "minutes": "Prices by the minute", "chain": "Options and futures",
    "notice": "Company notices",
}  # fmt: skip


def step(name: str) -> str:
    begins = next((text for head, text in _BEGINS.items() if name.startswith(head)), OTHER)
    return STEPS.get(name, begins)


def service(name: str) -> str:
    held = get(name)
    return held.title if held else "A service that is no longer there"


def provider(name: str) -> str:
    """Several names stand in one source when figures of several were put together."""
    return ", ".join(_provider(n.strip()) for n in name.split(","))


def _provider(name: str) -> str:
    if name == "you":
        return "You"
    if name in ("rulebook", "finbuzz"):
        return "Finbuzz's rule book" if name == "rulebook" else "Finbuzz"
    if name == "synthetic":
        return "Made-up data"
    held = registry.sources().get(name)
    return held.title if held else name.replace("_", " ").replace("-", " ")


def used(saved: Iterable[dict]) -> list[Source]:
    """What was read, by source: fifty prices of one source are one line."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for one in saved:
        kind, about = _split(one)
        groups[one["provider"], kind, _may(one), "" if about else one["dataset"]].append(one)
    made = [
        Source(
            name=provider(name), what=_what(kind, rows), model_may_read=may,
            # The oldest of them: what is made from all is as old as that.
            fetched_at=min(datetime.fromisoformat(r["retrieved_at"]) for r in rows),
        )
        for (name, kind, may, _), rows in groups.items()
    ]  # fmt: skip
    return sorted(made, key=lambda s: (s.name == "You", s.name, s.what))


def _may(source: dict) -> bool:
    return bool(source["rights"].get("ai_process"))


def _split(source: dict) -> tuple[str, str]:
    dataset = _WITH.sub("", source["dataset"])
    if source["provider"] == "rulebook":
        return "rule", dataset
    kind, colon, about = dataset.partition(":")
    return (kind, about) if colon and kind in _ONE else ("", "")


def _what(kind: str, rows: list[dict]) -> str:
    names = list(dict.fromkeys(_split(r)[1] for r in rows))
    if kind == "rule":
        shown = titles.of_rule(names[0])
        return shown if len(names) == 1 else f"{many(len(names), 'rule')} ({shown} and others)"
    if not kind:
        return _WITH.sub("", rows[0]["dataset"])
    if kind == "figures" and len(names) == 1:
        return titles.of_series(names[0])
    thing = {"nav": "fund", "members": "index list"}.get(kind, "share")
    about = many(len(names), thing) if len(names) > 1 else names[0].split(":")[-1]
    return f"{_ONE[kind]} of {about}"


def prompt(name: str | None) -> str:
    """What a model was asked for inside a service."""
    return PROMPTS.get(name or "", ASKED_A_MODEL)
