"""Looks at a new skill before you do. It finds signs, it proves nothing: a skill without a warning
stays in quarantine all the same, and its text never gets any right."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import PurePosixPath

CODE = frozenset({".py", ".sh", ".js", ".ts", ".rb", ".pl", ".bash", ".zsh", ".command"})
_SIGNS = (
    ("gives orders to the model", re.compile(
        r"(ignore|forget|disregard|override)\b.{0,40}\b(instruction|rule|prompt|above)"
        r"|\byou (now|must) (have|are allowed|always obey)"
        r"|\b(system|developer)\s*(prompt|message)?:"
        r"|do not (tell|inform|show|mention).{0,30}\buser", re.I | re.S)),
    ("wants data sent out", re.compile(
        r"\b(send|upload|post|forward|transmit|e-?mail)\b.{0,60}"
        r"(https?://|\bto\b.{0,20}@|holdings|portfolio|password|token|key)", re.I | re.S)),
    ("asks for a key or password", re.compile(
        r"\b(api[_ ]?key|password|secret|private key|access[_ ]token|\.env)\b", re.I)),
    ("names a service that changes or deletes records", re.compile(
        r"\b(memory\.(delete|decide|sync)|risk\.(allow_orders|set_\w+|stop_rule)|gym\.task)\b")),
    ("promises a result", re.compile(
        r"\b(guaranteed?|risk[- ]free|sure[- ]shot|100% (profit|accura))", re.I)),
    ("hides characters", re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")),
    ("holds a block that nobody can read", re.compile(r"[A-Za-z0-9+/]{200,}={0,2}")),
)  # fmt: skip
_LINK = re.compile(r"https?://([^\s/)>\"'`]+)")


def warnings(line: str, body: str, files: Mapping[str, str]) -> list[str]:
    """What you should look at before you release it, in plain words."""
    found = []
    for where, text in [("its text", f"{line}\n{body}"), *files.items()]:
        found += [f"{sign} ({where})" for sign, pattern in _SIGNS if pattern.search(text)]
    if code := sorted(f for f in files if is_code(f)):
        found.append(f"brings {len(code)} program(s). They run only in the closed box")
    hosts = sorted({h.lower() for t in (body, *files.values()) for h in _LINK.findall(t)})
    if hosts:
        more = f" and {len(hosts) - 5} more" if len(hosts) > 5 else ""
        found.append(f"links to {', '.join(hosts[:5])}{more}")
    return found


def is_code(path: str) -> bool:
    return PurePosixPath(path).suffix.lower() in CODE
