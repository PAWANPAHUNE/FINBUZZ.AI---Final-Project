"""Downloads the search-by-meaning model once: `python -m finbuzz.memory.get_model`.

A step of its own, because the running programs may not reach the internet. The version is fixed
and each file is checked against its fingerprint before it is put in place.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

import httpx

from finbuzz.memory import embed
from finbuzz.memory.places import places

HOST = "https://huggingface.co"
TIMEOUT_SECONDS = 60


class WrongFile(RuntimeError):
    """What arrived is not the file that was chosen."""


def fetch(model: embed.ModelFile, into: Path, client: httpx.Client) -> Path:
    """Returns the folder. Nothing half finished is ever left under its final name."""
    folder = into / model.folder
    if embed.whole(model, folder):
        return folder
    into.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=into, prefix="loading-") as made:
        for path, wanted in model.files.items():
            file = Path(made) / Path(path).name
            _save(client, f"{HOST}/{model.repo}/resolve/{model.revision}/{path}", file)
            if embed.fingerprint(file) != wanted:
                raise WrongFile(f"{path} is not the file Finbuzz expects, so it was thrown away")
        if folder.exists():
            shutil.rmtree(folder)
        ready = Path(made) / "ready"
        ready.mkdir()
        for path in model.files:
            os.replace(Path(made) / Path(path).name, ready / Path(path).name)
        os.replace(ready, folder)
    return folder


def _save(client: httpx.Client, address: str, file: Path) -> None:
    with client.stream("GET", address) as reply, file.open("wb") as out:
        reply.raise_for_status()
        for piece in reply.iter_bytes():
            out.write(piece)


def main() -> int:
    print("Getting the search model, about 135 MB. This is needed only once.", flush=True)
    try:
        with httpx.Client(follow_redirects=True, timeout=TIMEOUT_SECONDS) as client:
            folder = fetch(embed.CHOSEN, places().models, client)
    except (httpx.HTTPError, OSError, WrongFile) as error:
        print(f"Not done: {error}. Search goes on working by words.", file=sys.stderr)
        return 1
    print("Ready:", folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
