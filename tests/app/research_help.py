"""Made-up filings and a world with two companies, for the research tests."""

from __future__ import annotations

import json
import re

import pytest

from finbuzz.files import store
from finbuzz.models.contracts import Reply
from finbuzz.services.registry import get
from finbuzz.web import forms

from . import file_samples as make
from .fake_data import FakeData
from .memory_help import home  # noqa: F401
from .service_help import decide, go_on, run_capability

FILL = "The company works in many places and keeps to its values in all it does. "
REPORT = [
    [("head", "Alpha Motors Limited Annual Report 2024-25"), FILL],
    [("head", "Risk factors"), "Our largest customer accounted for 38% of revenue in FY2025. "
     "The price of steel is the other large risk.", ("head", "Outlook"), FILL],
    [("head", "Balance sheet"), "(Rs in crore)",
     [["Particulars", "31 March 2025", "31 March 2024"], ["Total debt", "1,250.0", "1,410.0"]]],
]  # fmt: skip


@pytest.fixture
def put(db, founder, settings, home):  # noqa: F811
    store.use(settings.finbuzz_data_dir)

    def save(pages: list, privacy: str = "local") -> str:
        return str(store.save(db, founder, "r.pdf", make.pdf(pages), privacy=privacy).id)

    return save


@pytest.fixture
def world() -> FakeData:
    fake = FakeData()
    fake.share("ALPHA", name="Alpha Motors Limited")
    fake.share("BETA", name="Beta Foods Limited")
    return fake


MISSING = re.compile(
    r"\b(?:no|not|none|nobody|nothing|cannot|could|missing|left out|too|struck out|old|newer|"
    r"parts|nearest)\b", re.I
)  # fmt: skip


def said_first(run: dict) -> dict:
    """A result with a missing part says so in its first line, in every test of this part."""
    result = run["result"]
    if result and result["payload"] and result["status"] in ("partial", "stale"):
        assert MISSING.search(result["payload"]["headline"]), result["payload"]["headline"]
    return run


@pytest.fixture
def do(db, founder, world, settings):
    def run(name: str, given: dict, yes: bool | None = None, **more) -> dict:
        """`yes` is the person's answer, if Finbuzz asks before it saves."""
        data = more.pop("data", world)
        made = run_capability(db, founder, name, given, data=data, **more)
        if yes is not None and made["status"] == "paused":
            decide(settings, db, founder, made, yes)
            made = go_on(db, founder, made["id"], data=data, **more)
        return said_first(made)

    return run


def saved(do, file: str, **more) -> dict:
    given = {"file": file, "symbol": "ALPHA", "published_on": "2025-06-10", **more}
    run = do("research.save_filing", given, yes=True)
    assert run["result"]["payload"], run["reason"]
    return run["result"]


def typed(name: str, box: str, text: str) -> list[dict]:
    """The rows of one box as the page reads what a person types into it."""
    return forms.read(get(name), {box: text})[box]


def rows(run: dict, title: str) -> list:
    """The rows of one table, empty when the answer does not have it."""
    assert run["result"]["payload"], run["reason"]
    return next((t["rows"] for t in run["result"]["payload"]["tables"] if t["title"] == title), [])


def says(*statements: tuple[str, str, str], missing: str = "") -> Reply:
    """What a scripted model answers: (says, ref, quote)."""
    held = [{"says": s, "ref": r, "quote": q} for s, r, q in statements]
    data = {"statements": held, "missing": missing}
    return Reply(text=json.dumps(data), data=data)
