"""The strictest rights win, for every copy of a text and for what was made from it."""

from __future__ import annotations

import pytest

from finbuzz.memory import Space, evidence, recall, remember

from .memory_help import home  # noqa: F401
from .test_memory_notes import outside
from .test_memory_services import do  # noqa: F401

pytestmark = pytest.mark.usefixtures("home")
TEXT = "A paragraph that Vayu Power licensed"


@pytest.fixture
def me(db, founder) -> Space:
    return Space(db, founder.tenant_id)


def add(me, title: str = "Paper", ai: bool = True, privacy: str = "public", text: str = TEXT):
    source = outside(ai=ai)
    document = evidence.Document(kind="news", title=title, source=source, privacy=privacy)
    return evidence.add(me, document, [evidence.Chunk(text)])


@pytest.mark.parametrize("title", ["Paper", "Another title"])
@pytest.mark.parametrize("strict", [{"ai": False}, {"privacy": "holdings"}])
def test_stricter_rights_hold_for_copies_saved_before_and_after(me, title, strict) -> None:
    first = add(me)
    made = remember(me, "semantic", "Vayu Power licensed a view", origin="model",
                    from_documents=[first.id])  # fmt: skip
    then = remember(me, "semantic", "Vayu Power: so it is weak", origin="model",
                    from_memories=[made.id])  # fmt: skip
    assert len(recall(me, "Vayu Power licensed").found) == 2
    held = add(me, title, **strict)
    assert held.ai_process is strict.get("ai", True)
    assert held.privacy == strict.get("privacy", "public")
    assert evidence.search(me, TEXT).found == []
    assert recall(me, "Vayu Power licensed").found == []
    assert len(recall(me, "Vayu Power licensed", for_model=False).found) == 2 and then
    # Saying it again with looser rights loosens nothing.
    add(me, "A third title", text=TEXT.replace(" ", "\n"))
    assert evidence.search(me, TEXT).found == []


def test_the_page_says_that_the_stricter_rights_hold(do) -> None:  # noqa: F811
    do("save", text=TEXT, copied_from="Vendor", models_may_read=False)
    again = do("save", text=TEXT, copied_from="Vendor", models_may_read=True)
    assert "stricter" in " ".join(again["result"]["payload"]["notes"])
    assert not again["result"]["sources"][0]["rights"]["ai_process"]


def test_another_text_is_not_touched(me) -> None:
    add(me, text="Kavi Foods sells spices")
    add(me, ai=False)
    assert len(evidence.search(me, "Kavi Foods spices").found) == 1
