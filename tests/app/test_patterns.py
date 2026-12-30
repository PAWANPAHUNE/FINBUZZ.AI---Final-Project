"""No pattern may take long on a text somebody made to hurt it: nothing else runs meanwhile."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.app import hostile_patterns

SRC = Path(__file__).resolve().parents[2] / "src" / "finbuzz"
MODULES = [
    *(f"finbuzz.files.{p.stem}" for p in sorted((SRC / "files").glob("*.py"))),
    *(f"finbuzz.harness.{p.stem}" for p in sorted((SRC / "harness").glob("proof*.py"))),
    "finbuzz.harness.numbers", "finbuzz.harness.labels", "finbuzz.data.text_checks",
]  # fmt: skip


@pytest.mark.parametrize("module", [m for m in MODULES if not m.endswith("__init__")])
def test_every_pattern_is_fast_on_hostile_text(module: str) -> None:
    assert hostile_patterns.slow(module) == []


def test_the_check_itself_finds_bad_patterns(tmp_path, monkeypatch) -> None:
    (tmp_path / "planted_patterns.py").write_text(
        "import re\nA = re.compile(r'as on\\s*:?\\s*(?:x\\s*:?\\s*)?z')\n"
        "def f(x):\n    return re.match(r'(\\D.*?)\\s+((?:[-\\d,.]+\\s*){3,})$', x)\n"
        "GOOD = re.compile(r'\\d{1,20}')\n"
    )
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.syspath_prepend(str(tmp_path))

    found = hostile_patterns.slow("planted_patterns")

    assert [x.split(" on ")[0] for x in found] == ["planted_patterns.A", "planted_patterns:4"]
