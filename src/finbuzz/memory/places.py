"""Folders on this computer that memory uses, taken from the settings."""

from __future__ import annotations

from functools import cache
from pathlib import Path

from finbuzz.core.config import Settings


class Places(Settings):
    finbuzz_obsidian_dir: Path | None = None
    """A folder of its own for the notes, for example inside your Obsidian vault."""

    @property
    def models(self) -> Path:
        return self.finbuzz_data_dir / "models"

    @property
    def exports(self) -> Path:
        return self.finbuzz_data_dir / "exports"

    @property
    def obsidian(self) -> Path:
        return self.finbuzz_obsidian_dir or self.finbuzz_data_dir / "obsidian"


@cache
def places() -> Places:
    return Places()
