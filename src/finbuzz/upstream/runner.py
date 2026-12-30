"""Runs an original script, unchanged, in the closed box with data from Finbuzz's own engine."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from finbuzz import sandbox
from finbuzz.upstream import source

IN = f"{sandbox.IN}/files"
"""Where a script finds the files it is given: `--input` f"{IN}/trades.csv"."""
_COPY = "copy"
_REPLIES = "replies.json"
_LOG = "finbuzz-unanswered.json"
_START = Path(__file__).with_name("inside.py")


@dataclass(frozen=True)
class Done(sandbox.Ran):
    unanswered: tuple[str, ...] = ()
    """Requests that had no prepared reply. With any of these the result has gaps."""


def run(
    skill: str, script: str, args: Sequence[str] = (), files: Mapping[str, bytes] | None = None,
    replies: Sequence[dict] | None = None, *, also: Sequence[str] = (), timeout: float = 120,
    limits: sandbox.Limits | None = None, begin: Mapping[str, bytes] | None = None,
) -> Done:  # fmt: skip
    """`script` is relative to the skill's scripts folder. It starts in its own output folder.

    A reply is {"url": "https://host/path", "params": {..}, "body": rows or text}. `params` names
    only what must match. `by_date: true` keeps the rows between the asked `from` and `to`.
    `also` names other skills whose files the script looks for beside its own.
    `begin` are files that lie in the output folder at the start, for a script that changes them.
    """
    if script not in source.skill(skill).scripts:
        raise source.NoSkill(f"{skill}/scripts/{script}")
    given = {f"{_COPY}/{p}": source.read(p) for s in (skill, *also) for p in source.paths(s)}
    given |= {f"files/{name}": content for name, content in (files or {}).items()}
    given |= {f"begin/{name}": content for name, content in (begin or {}).items()}
    if replies is not None:
        given[_REPLIES] = json.dumps(list(replies), default=str).encode()
    ran = sandbox.run(
        _START.read_text(encoding="utf-8"),
        [
            f"{sandbox.IN}/{_COPY}/skills/{skill}/scripts/{script}",
            f"{sandbox.IN}/{_REPLIES}" if replies is not None else "",
            _LOG, *args,
        ],
        given, timeout, limits=limits,
    )  # fmt: skip
    asked = json.loads(ran.files.pop(_LOG, b"[]"))
    return Done(**vars(ran), unanswered=tuple(dict.fromkeys(asked)))
