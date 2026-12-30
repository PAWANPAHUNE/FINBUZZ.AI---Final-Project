"""Turns company notices into fixed forms, several notices in one request.

The forms say what each field means. They cannot be changed by the improvement engine; only the
instructions (`extract.*` prompts) can.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal, get_args

from pydantic import BaseModel, Field, create_model

from finbuzz.harness.engine import Run
from finbuzz.models.contracts import Request
from finbuzz.models.prompts import Prompt

AT_ONCE = 10
OUTPUT_TOKENS = 2500
_NAME = "The company the notice is about, as written, without Limited or Ltd"


class Action(BaseModel):
    """A corporate action."""

    company: str = Field(description=_NAME)
    action: Literal["dividend", "bonus", "split", "rights", "buyback"]
    value: float | None = Field(
        description="As written. Dividend: rupees per share, or the percent when only a percent "
        "is given; leave a special dividend out. Rights and buyback: price per share. "
        "Bonus and split: null"
    )
    unit: Literal["rupees", "percent"] | None = Field(description="Unit of value, or null")
    ratio: str | None = Field(
        description="As a:b. Bonus and rights: new shares:shares held. Split: shares "
        "after:shares before, such as 2:1. Otherwise null"
    )
    record_date: date | None = Field(
        description="The record date in force, YYYY-MM-DD. Never another date. Null if not fixed"
    )


class Quarter(BaseModel):
    """The results of one quarter."""

    company: str = Field(description=_NAME)
    quarter_end: date = Field(description="Last day of the latest quarter reported, YYYY-MM-DD")
    basis: Literal["consolidated", "standalone"] = Field(
        description="Consolidated when both are given. All figures below are on this basis"
    )
    unit: Literal["lakh", "crore", "million"]
    revenue: float = Field(description="Revenue from operations for that quarter, as written")
    profit: float = Field(
        description="Profit after tax for that quarter, before any minority share, as written; "
        "negative for a loss"
    )
    eps: float | None = Field(
        description="Basic earnings per share for that quarter; negative for a loss; null if absent"
    )


class Order(BaseModel):
    """A customer order or contract."""

    company: str = Field(description=_NAME)
    client: str | None = Field(description="Who gave the order, as written; null if not named")
    status: Literal["won", "lowest_bidder", "cancelled"]
    value: float | None = Field(
        description="Full value in force, before tax, as written; null if not given"
    )
    unit: Literal["lakh", "crore", "million"] | None = Field(description="Unit of value, or null")
    award_date: date | None = Field(
        description="Date of the award, order or contract, YYYY-MM-DD; null if not awarded yet"
    )
    finish_by: date | None = Field(
        description="Last day of the period in which the work ends, YYYY-MM-DD; null when only a "
        "length of time is given"
    )


@dataclass(frozen=True)
class Form:
    name: str
    item: type[BaseModel]
    prompt_name: str
    means: str


FORMS = {
    "actions": Form("actions", Action, "extract.actions", "Corporate action notices"),
    "results": Form("results", Quarter, "extract.results", "Quarterly results"),
    "orders": Form("orders", Order, "extract.orders", "Order wins"),
}


_NUMBER = Field(description="The number in brackets in front of the text")


def _batch(item: type[BaseModel]) -> type[BaseModel]:
    """The form as the model sees it. Any field may stay empty: a gap is better than a guess, and
    one unreadable field must not cost the other nine notices their answers."""
    loose = {
        name: ((str if date in get_args(f.annotation) or f.annotation is date else f.annotation)
               | None, Field(description=f.description))
        for name, f in item.model_fields.items()
    }  # fmt: skip
    row = create_model(f"One{item.__name__}", number=(int, _NUMBER), **loose)
    return create_model(f"{item.__name__}s", items=(list[row], ...))


_BATCH = {name: _batch(form.item) for name, form in FORMS.items()}


def batch_form(name: str) -> type[BaseModel]:
    return _BATCH[name]


@dataclass(frozen=True)
class Read:
    answers: list[dict | None]
    """In the order of the texts. None when the model gave nothing usable for that text."""
    tokens: int
    calls: int


def place(items: list[dict], texts: Sequence[str]) -> list[dict | None]:
    """Puts each answer with its notice. Models sometimes number badly, so without a full count
    the order decides. An answer counts only if its notice names the company."""
    wanted = list(range(1, len(texts) + 1))
    if sorted(i["number"] for i in items) != wanted and len(items) == len(texts):
        items = [{**i, "number": n} for n, i in zip(wanted, items, strict=True)]
    found = {i["number"]: {k: v for k, v in i.items() if k != "number"} for i in items}
    return [
        answer if (answer := found.get(n)) and _names(text, answer["company"]) else None
        for n, text in zip(wanted, texts, strict=True)
    ]


def _names(text: str, company: str | None) -> bool:
    return bool(company) and company.casefold() in text.casefold()


def read(
    run: Run, key: str, form: Form, texts: Sequence[str], prompt: Prompt,
    only: str | None = None, at_once: int = AT_ONCE,
) -> Read:  # fmt: skip
    answers: list[dict | None] = []
    tokens = calls = 0
    for start in range(0, len(texts), at_once):
        part = texts[start : start + at_once]
        step = run.model_or_none(
            f"{key}:{start}",
            Request(
                task_class="sort_extract", system=prompt.text,
                messages=[{"role": "user", "content": "\n\n".join(
                    f"[{n}] {text}" for n, text in enumerate(part, 1))}],
                answer=batch_form(form.name), background=True, max_output_tokens=OUTPUT_TOKENS,
                only=only,
            ),
            prompt,
        )  # fmt: skip
        calls += 1
        if step:
            tokens += step["input_tokens"] + step["output_tokens"]
        answers += place(step["response"]["data"]["items"] if step else [], part)
    return Read(answers, tokens, calls)
