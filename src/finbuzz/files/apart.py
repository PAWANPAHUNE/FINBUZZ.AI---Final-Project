"""Reads the holdings of a file in a closed box, so that a file that takes too long can be stopped.

Python cannot end a thread, and one bad row could hold up all other work. A process can be ended.
The box also keeps this reading of outside text away from the keys and the network.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from pydantic import ValidationError

from finbuzz import sandbox
from finbuzz.files.holdings import Import
from finbuzz.files.reader import Document

SECONDS = 120
_PACKAGE = Path(__file__).parents[1]
_NEEDED = ("__init__.py", "core/__init__.py", "core/db.py", "files/*.py", "sandbox/*.py")
"""What `holdings` imports. A module that is missing here fails every test of this file."""
_LIMITS = sandbox.Limits(memory_mb=1500, output_mb=200)
_SCRIPT = f"""
from pathlib import Path
from finbuzz.files import holdings
from finbuzz.files.reader import Document
given = Document.model_validate_json(Path("{sandbox.IN}/document.json").read_bytes())
Path("import.json").write_text(holdings.read(given).model_dump_json(), encoding="utf-8")
"""


class TooLong(Exception):
    """The reading was stopped, or it failed. The text is shown to the user."""


@cache
def _code() -> dict[str, bytes]:
    return {
        f"finbuzz/{path.relative_to(_PACKAGE)}": path.read_bytes()
        for pattern in _NEEDED
        for path in _PACKAGE.glob(pattern)
    }


def holdings(document: Document, *, seconds: float = SECONDS) -> Import:
    given = {"document.json": document.model_dump_json().encode()}
    ran = sandbox.run(_SCRIPT, [], {**_code(), **given}, timeout=seconds, limits=_LIMITS)
    if not ran.ok:
        # What the program printed may hold text from the file, so it is not passed on.
        limit = ran.reason if ran.code is None or ran.code < 0 else ""
        raise TooLong(limit or "the holdings of this file could not be read")
    try:
        return Import.model_validate_json(ran.files["import.json"])
    except (KeyError, ValidationError) as error:
        raise TooLong("the holdings of this file could not be read") from error
