"""Which model does which kind of work (Plan/Full-Plan.md section 7).

The order is the choice: first, then backup. Research, critical and improvement work have no
backup on purpose. When Claude cannot answer, they pause.
"""

from __future__ import annotations

import re

from finbuzz.models.contracts import Model

ALL = frozenset({"public", "personal"})
# Groq's free plan allows 8,000 tokens a minute. Longer requests could never be sent.
GROQ_INPUT = 6000
GROQ_DAY = 100


def _groq(name: str) -> Model:
    return Model(
        id=name, provider="groq", basis="free", sees=ALL,
        max_input_tokens=GROQ_INPUT, free_requests_a_day=GROQ_DAY,
    )  # fmt: skip


def _claude(name: str) -> Model:
    return Model(id=name, provider="claude", basis="plan", sees=ALL)


GPT_LARGE = _groq("openai/gpt-oss-120b")
GPT_SMALL = _groq("openai/gpt-oss-20b")
QWEN = _groq("qwen/qwen3.8-27b")
# The plan's own names for "the current one"; each answer records the exact model that wrote it.
CLAUDE_STRONG = _claude("opus")
CLAUDE = _claude("sonnet")

ROUTES: dict[str, tuple[Model, ...]] = {
    "sort_extract": (GPT_SMALL, GPT_LARGE),
    "structured": (GPT_LARGE, QWEN, CLAUDE),
    "explain": (GPT_LARGE, CLAUDE),
    "check": (GPT_LARGE, CLAUDE),
    "research": (CLAUDE,),
    "critical": (CLAUDE_STRONG,),
    "improve": (CLAUDE,),
}
MEANS = {
    "sort_extract": "Sort, extract, summarise",
    "structured": "Structured output and simple tools",
    "explain": "Explain a calculated result",
    "check": "Routine checking",
    "research": "Plan and research",
    "critical": "Critical investment analysis",
    "improve": "Improve the harness",
}
GROQ_MODELS = (GPT_LARGE, GPT_SMALL, QWEN)


def called(name: str) -> str:
    """A model as a person says it: "GPT-OSS 120B" for openai/gpt-oss-120b. A name that is not
    known keeps its own letters. frontend/src/lib/models.ts says the same."""
    if name in ("sonnet", "opus", "haiku"):
        return f"Claude {name.capitalize()}"
    if exact := re.fullmatch(r"claude-([a-z]+)-(\d+)-(\d+)(?:-\d+)?", name):
        return f"Claude {exact[1].capitalize()} {exact[2]}.{exact[3]}"
    name = re.sub(r"-(\d+)b$", r" \1B", name.split("/")[-1])
    return re.sub(r"^qwen", "Qwen ", re.sub(r"^gpt-oss", "GPT-OSS", name))
