"""The value of a rule as a person says it: with its unit, or short for the middle of a sentence."""

from __future__ import annotations

import re

from finbuzz.data import titles
from finbuzz.data.contracts import Rule
from finbuzz.services.words import show

MEANS = {
    "slab": "like your other income, at your own rate (your slab)",
    "capital_gain": "as a capital gain",
    "dividend": "like a dividend",
}
RULE_COLUMNS = ["Rule", "Value", "From", "To", "Checked officially", "Read on", "Official page",
                "Note", "Name for programs"]  # fmt: skip
ONE = re.compile(r"^((?:\w+ )?(?:day|month|year))s\b")
STEPS = "[yearly income up to INR, percent"
"""A rule with steps: up to this income, this rate."""


def row(r: Rule) -> list:
    return [titles.of_rule(r.name), said(r), r.start, r.end, r.verified,
            r.source.retrieved_at.date(), r.link, r.note, r.name]  # fmt: skip


def said(r: Rule) -> str:
    """The value with its unit."""
    if r.unit.startswith(STEPS):
        return f"{_steps(r.value)}{r.unit.removeprefix(STEPS).rstrip(']')}"
    text, unit = figure(r.value), r.unit
    if text in MEANS:
        return MEANS[text]
    if r.value == 1:
        unit = ONE.sub(r"\1", unit)
    if isinstance(r.value, list) and unit.startswith("INR"):
        return _tick(r.value) if _steps_of(r.value) else (
            f"{_listed(r.value, unit)}{unit.removeprefix('INR')}")  # fmt: skip
    if isinstance(r.value, list) and unit.startswith("percent"):
        return f"{_listed(r.value, unit)}{unit.removeprefix('percent')}"
    if _number(r.value) and unit.startswith("percent"):
        return f"{text}%{unit.removeprefix('percent')}"
    if _number(r.value) and unit.startswith("INR"):
        return f"{show(r.value, 'INR')}{unit.removeprefix('INR')}"
    if _number(r.value) and unit.startswith("USD"):
        return f"${r.value:,.0f}{unit.removeprefix('USD')}"
    return text if unit == "weekday" else f"{text} {unit}".strip()


def short(r: Rule) -> str:
    """The value alone. The sentence around it says the rest."""
    if r.unit.startswith(STEPS):
        return _steps(r.value)
    text, unit = figure(r.value), r.unit
    if text in MEANS:
        return MEANS[text]
    if isinstance(r.value, list):
        return _tick(r.value) if _steps_of(r.value) else _listed(r.value, unit)
    if _number(r.value):
        if unit.startswith("percent"):
            return f"{text}%"
        return show(r.value, "INR") if unit.startswith("INR") else f"{r.value:,g}"
    return text


def _tick(steps: list) -> str:
    """₹0.01 for a share up to ₹250, ..., ₹5 above."""
    return ", ".join(f"{show(step, 'INR')} " + (f"up to {show(up_to, 'INR')}" if up_to else "above")
                     for up_to, step in steps) + ", by the price of the share"  # fmt: skip


def _steps_of(value: list) -> bool:
    """[up to this, that much] is no list of names or amounts."""
    return any(isinstance(part, list) and not isinstance(part[0], str) for part in value)


def _number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _steps(steps: list) -> str:
    """0% up to ₹4,00,000, then 30% above."""
    return ", then ".join(
        f"{rate:g}% above" if up_to is None else f"{rate:g}% up to {show(up_to, 'INR')}"
        for up_to, rate in steps
    )


def _listed(parts: list, unit: str) -> str:
    if unit.startswith("percent"):
        made = [f"{part:g}%" for part in parts]
        return f"{', '.join(made[:-1])} or {made[-1]}"
    if unit.startswith("INR") and all(_number(part) for part in parts):
        return " to ".join(show(part, "INR") for part in parts)
    if unit.startswith("INR"):
        return ", ".join(f"{name} {show(value, 'INR')}" for name, value in parts)
    if all(isinstance(part, list) and isinstance(part[1], str) for part in parts):
        return "; ".join(f"{part[0]}: {part[1]}" for part in parts)
    return ", ".join(" ".join(reversed([str(p) for p in part])) for part in parts)


def figure(value: object) -> str:
    """4, not 4.0; the parts of a list one after the other."""
    if isinstance(value, list):
        return "; ".join(
            ": ".join("more" if v is None else str(v) for v in part)
            if isinstance(part, list) else str(part) for part in value
        )  # fmt: skip
    return str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)
