"""Starts Finbuzz on a data folder of made-up holdings, for a person to try.

    uv run python scripts/demo.py /path/to/var/demo-harness --port 8011

Nothing goes outside from here: the program that fetches prices and news stays off, and so does
every model. A page shows what is saved in the folder, and what needs a model says that it is off.
`--models` lets them answer, unless this shell locks them; the owner of the keys decides that.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main() -> int:
    asked = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    asked.add_argument("folder", type=Path)
    asked.add_argument("--port", type=int, default=8011)
    asked.add_argument(
        "--models", action="store_true", help="models may answer, on your keys and plan"
    )
    chosen = asked.parse_args()
    folder = chosen.folder.resolve()
    settings = folder / "db" / "data" / "postgresql.conf"
    if not settings.exists():
        asked.error(f"{folder} holds no database of Finbuzz")
    if f"'{folder / 'db' / 'run'}'" not in settings.read_text():
        # A copy still names the place of its original. Then the two would answer for each other.
        asked.error(
            f"{settings} names the socket folder of another copy. "
            f"Set unix_socket_directories to '{folder / 'db' / 'run'}' first"
        )
    # Set before Finbuzz reads its settings, and stronger than what stands in .env.
    os.environ["FINBUZZ_DATA_DIR"] = str(folder)
    os.environ["FINBUZZ_DAILY_ARCHIVE"] = "false"
    if not chosen.models:
        os.environ["FINBUZZ_NO_MODELS"] = "1"
    from finbuzz import __main__ as program

    program.HELPERS.pop("fetch")
    sys.argv = ["finbuzz", "serve", "--port", str(chosen.port)]
    return program.main()


if __name__ == "__main__":
    sys.exit(main())
