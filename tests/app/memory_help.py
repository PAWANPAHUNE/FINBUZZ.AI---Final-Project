"""A small stand-in for the language model, and folders of their own for every memory test."""

from __future__ import annotations

import hashlib
import math
import re

import pytest

from finbuzz.memory import embed
from finbuzz.memory.places import places

# Words the stand-in holds to mean the same.
SAME = {
    "loan": "debt", "borrowing": "debt", "borrowed": "debt", "karz": "debt",
    "profit": "earnings", "munafa": "earnings", "boss": "ceo", "chief": "ceo",
}  # fmt: skip
SIZE = 512


class Meaning:
    """Texts that share a word, or a word with the same meaning, are near each other."""

    def __init__(self, id: str = "stand-in@1") -> None:
        self.id = id
        self.made = 0

    def texts(self, texts: list[str]) -> list[list[float]]:
        self.made += len(texts)
        return [self._vector(t) for t in texts]

    def question(self, text: str) -> list[float]:
        return self._vector(text)

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * SIZE
        for word in re.findall(r"\w{4,}", text.lower()):
            mark = hashlib.sha256(f"{self.id}{SAME.get(word, word)}".encode()).digest()
            vector[int.from_bytes(mark[:2]) % SIZE] += 1
        length = math.hypot(*vector) or 1
        return [x / length for x in vector]


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Nothing in these tests touches the real notes folder, exports or model."""
    monkeypatch.setenv("FINBUZZ_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("FINBUZZ_OBSIDIAN_DIR", str(tmp_path / "vault"))
    places.cache_clear()
    use(monkeypatch, Meaning())
    yield tmp_path
    places.cache_clear()


def use(monkeypatch, model: Meaning | None) -> Meaning | None:
    monkeypatch.setattr(embed, "embedder", lambda: model)
    return model


@pytest.fixture
def let_out(db, founder):
    """The user let every kind of note into Obsidian and exports. By itself hardly any may go."""
    from finbuzz.memory import Space, outlet

    kinds = ("semantic", "user", "reflective", "procedural", "episodic", "temporal", outlet.COPIED)
    outlet.let_kinds(Space(db, founder.tenant_id), kinds)
