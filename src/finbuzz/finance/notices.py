"""Notices of companies to the exchange: which kind of event each is, and which are routine."""

from __future__ import annotations

import re

NOTICE = "announcement"
_ROUTINE = re.compile(
    r"^(trading window|copy of newspaper|loss of (share )?certificate|notice of shareholders"
    r"|shareholders meeting|esop|corrigendum|daily buy-?back|issue of duplicate"
    r"|investor presentation|analysts?/|certificate under|allotment of securities"
    r"|clarification - financial results)"
)
"""What every company sends in a season. It is shown last."""
_INFORMED = re.compile(
    r"^.{0,200}?\b(has|have) (informed|intimated|submitted to) the exchange\b"
    r"(\s*,?\s*(about|regarding|that|on)\b)?", re.IGNORECASE
)  # fmt: skip
_KINDS = tuple(
    (kind, re.compile(rule))
    for kind, rule in (
        ("results", r"financial results?"),
        ("bonus or split", r"bonus|split|sub-?division"),
        ("dividend", r"dividend"),
        ("buyback", r"buy-?back"),
        ("merger or stake", r"acquisition|amalgamation|merger|scheme of arrangement|takeover"
                            r"|sale or disposal|disinvestment|joint venture"),
        ("order won", r"(bagging|receiving|awarding) (/?receiving )?.*(orders?|contracts?)"),
        ("rating", r"credit rating"),
        ("regulator or court", r"actions?\(?s?\)? (initiated|taken)|orders passed|litigation"
                               r"|insolvency|fraud|penalt|show cause"),
        ("people", r"appointment|resignation|cessation"
                   r"|change in (directors?|management|auditors?)"),
        ("money raised", r"fund rais|issue of securities|rights issue|preferential"),
    )
)  # fmt: skip


def detail(title: str, text: str) -> str:
    """What the exchange's sentence says beyond the title, in its own words."""
    said = _INFORMED.sub("", " ".join(text.split())).strip(" .")
    return "" if said.lower() in title.lower() else said


def subject(title: str) -> str:
    """The title is "Company: subject"."""
    return title.split(": ", 1)[-1].strip().lower()


def kind_of(title: str) -> str:
    text = subject(title)
    if routine(title):
        return "other"
    return next((kind for kind, rule in _KINDS if rule.search(text)), "other")


def routine(title: str) -> bool:
    return bool(_ROUTINE.match(subject(title)))
