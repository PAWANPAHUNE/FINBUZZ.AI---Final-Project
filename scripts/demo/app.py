"""Finbuzz on a database of its own, for trying things out, screenshots and the video.

    PYTHONPATH=src python scripts/demo/app.py FOLDER --port 8011

Makes the database and one account (try@finbuzz.local, password in FOLDER/try.pw) the first time,
then serves until Ctrl-C. It never touches the real database in `var/`. Fill it with `seed.py`.
"""

from __future__ import annotations

import argparse
import os
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EMAIL = "try@finbuzz.local"
# A socket path of the database may not be longer than about 100 letters.
LONGEST_FOLDER = 70


def environment(folder: Path) -> dict[str, str]:
    return {
        **os.environ, "FINBUZZ_DATA_DIR": str(folder), "PYTHONPATH": str(ROOT / "src"),
        "FINBUZZ_DAILY_ARCHIVE": os.environ.get("FINBUZZ_DAILY_ARCHIVE", "false"),
    }  # fmt: skip


def make_account(folder: Path) -> None:
    from finbuzz.__main__ import database
    from finbuzz.core.config import Settings
    from finbuzz.core.identity import create_user

    settings = Settings(finbuzz_data_dir=folder)
    password = secrets.token_urlsafe(16)
    with database(settings):
        create_user(settings.owner_url, EMAIL, password)
    kept = os.open(folder / "try.pw", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(kept, "w") as file:
        file.write(password)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--port", type=int, default=8011)
    args = parser.parse_args()
    folder = args.folder.resolve()
    if folder == ROOT / "var" or len(str(folder)) > LONGEST_FOLDER:
        parser.error("choose a folder with a short path that is not the real var/")
    folder.mkdir(parents=True, exist_ok=True)
    models = ROOT / "var" / "models"
    if models.exists() and not (folder / "models").exists():
        (folder / "models").symlink_to(models)
    env = environment(folder)
    finbuzz = [sys.executable, "-m", "finbuzz"]
    subprocess.run([*finbuzz, "setup"], env=env, check=True)
    if not (folder / "try.pw").exists():
        make_account(folder)
    os.execve(sys.executable, [*finbuzz, "serve", "--port", str(args.port)], env)


if __name__ == "__main__":
    sys.exit(main())
