"""Whether a stranger with the files of the database, or with a dump of it, can read a holding.

Not asked of the program but of the bytes on the disk. What is still readable is named here too,
and the pages say so: closing it is the work of part 13.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from finbuzz.core.cluster import _program
from finbuzz.core.db import Database

from .portfolio_help import market, saved
from .service_help import run_capability

SECRET, COUNT = "Zebra Made-up Textiles", "98765432"
HELD = [{"symbol": "INFY", "quantity": COUNT}, {"name": SECRET, "quantity": 7, "account": "Q-77X"}]
SEALED = ("portfolio_versions", "approvals")
READABLE = {"runs", "run_steps"}
"""What was typed, each step and each result. Everything else must be closed."""


@pytest.fixture
def full(db, settings, founder, owner):
    """A saved portfolio, a draft and a question that is still open."""
    web = Database(settings.app_url)
    web.open()
    try:
        saved(db, web, founder, holdings=HELD, limits=[{"what": "one_holding", "most": 90}])
    finally:
        web.close()
    run_capability(db, founder, "portfolio.draft", {"name": "Draft", "holdings": HELD},
                   data=market())  # fmt: skip
    run = run_capability(db, founder, "portfolio.save", {"name": "Second", "holdings": HELD},
                         data=market())  # fmt: skip
    assert run["status"] == "paused"
    owner.execute("CHECKPOINT")


def _bytes(owner, settings, table: str) -> bytes:
    """The table as it lies on the disk, with its long values and its indexes."""
    rows = owner.execute(
        "SELECT pg_relation_filepath(c.oid) FROM pg_class c WHERE c.relname = %(t)s "
        "OR c.oid = (SELECT reltoastrelid FROM pg_class WHERE relname = %(t)s) "
        "OR c.oid IN (SELECT indexrelid FROM pg_index i JOIN pg_class t ON t.oid = i.indrelid "
        "WHERE t.relname = %(t)s)", {"t": table},
    ).fetchall()  # fmt: skip
    files = [Path(settings.cluster.data) / r[0] for r in rows if r[0]]
    assert files and all(f.exists() for f in files), table
    return b"".join(f.read_bytes() for f in files)


def _dump(settings, *more: str) -> str:
    made = subprocess.run(
        [_program("pg_dump"), "--data-only", *more, settings.owner_url],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert made.returncode == 0, made.stderr[-500:]
    return made.stdout


def test_no_holding_can_be_read_in_the_files_of_the_database(full, owner, settings) -> None:
    for table in SEALED:
        held = _bytes(owner, settings, table)
        assert b"sealed" in held, table
        for word in (SECRET, COUNT, "INFY", "Q-77X"):
            assert word.encode() not in held, (table, word)
    # The same search does find what was typed, which is short enough to lie there as it is. A long
    # value is compressed, and then only the dump below can prove anything.
    assert SECRET.encode() in _bytes(owner, settings, "runs")


def test_no_holding_can_be_read_in_a_dump(full, settings) -> None:
    text = _dump(settings, *(f"--table=public.{t}" for t in SEALED))
    assert text.count("sealed") >= 3
    assert not [w for w in (SECRET, COUNT, "INFY", "Q-77X") if w in text]


def test_what_a_dump_still_shows_is_exactly_what_the_page_says(full, settings, asha) -> None:
    table, found = "", set()
    for line in _dump(settings).splitlines():
        if line.startswith("COPY "):
            table = line.split()[1].removeprefix("public.")
        elif any(w in line for w in (SECRET, COUNT, "Q-77X")):
            found.add(table)
    assert found == READABLE
    for page in ("/capabilities/portfolio.save", "/workflows/portfolio-import"):
        said = asha.get(page).text
        assert "What you type here and the results are not encrypted yet" in said, page
    # A form that takes nothing of yours needs no such sentence.
    assert "not encrypted yet" not in asha.get("/capabilities/market.regime").text
