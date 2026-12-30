"""Keys must never reach a log, a saved run or a page."""

from __future__ import annotations

import os
import re

HIDDEN = "[key removed]"
_SHAPES = re.compile(
    # A word such as "risk-adjusted-return" is no key: a key begins a word and has a digit.
    r"gsk_[A-Za-z0-9]{20,}|(?<![A-Za-z0-9])sk-(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{20,}"
    r"|AIza[A-Za-z0-9_-]{30,}|tvly-[A-Za-z0-9_-]{16,}|(?<![A-Za-z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|gh[oprsu]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,}|xox[abeprs]-[A-Za-z0-9-]{10,}"
    r"|hf_[A-Za-z0-9]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}"
    r"|(?i:bearer)\s+[A-Za-z0-9._-]{20,}|postgresql://[^\s:/]+:[^\s@]+@"
)
# These would let a Claude run be charged to an API account instead of the plan.
_CLAUDE_BILLING = re.compile(r"ANTHROPIC_|CLAUDE_CODE_|CLAUDE_AGENT_|AWS_|GOOGLE_|AZURE_|CLOUD_ML_")


def redact(text: str) -> str:
    return _SHAPES.sub(HIDDEN, text)


def redact_all(value: object) -> object:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: redact_all(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_all(v) for v in value]
    return value


def drop_other_accounts() -> None:
    """Removes sign-ins that could be charged. Called before the worker starts anything."""
    for name in [n for n in os.environ if _CLAUDE_BILLING.match(n) or n == "CLAUDECODE"]:
        del os.environ[name]
