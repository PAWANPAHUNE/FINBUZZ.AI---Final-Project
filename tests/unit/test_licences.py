"""Every installed package has a licence we accept, and each direct one is in the register."""

from __future__ import annotations

import re
import tomllib
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REGISTER = (ROOT / "docs/registry/licences.md").read_text(encoding="utf-8").lower()
PERMISSIVE = re.compile(r"MIT|BSD|Apache|ISC|PSF|Python Software Foundation|Unlicense|NCSA")
# Weaker copyleft, used as it comes and never changed. Each has its own line in the register.
ACCEPTED_AS_IS = {
    "certifi",
    "psycopg",
    "psycopg-binary",
    "psycopg-pool",
    "fpdf2",
    "py_rust_stemmers",
}


def licence(package: metadata.Distribution) -> str:
    about = package.metadata
    named = [c for c in about.get_all("Classifier") or [] if c.startswith("License ::")]
    return about.get("License-Expression") or " ".join(named) or about.get("License") or ""


def test_every_direct_dependency_is_in_the_register():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    wanted = [*project["project"]["dependencies"], *project["dependency-groups"]["dev"]]
    names = [re.split(r"[\[<>=~! ]", line)[0].lower() for line in wanted]
    assert [n for n in names if n not in REGISTER] == []


def test_no_installed_package_has_an_unreviewed_licence():
    found = {p.metadata["Name"].lower(): licence(p) for p in metadata.distributions()}
    unknown = {n for n, text in found.items() if not PERMISSIVE.search(text)}
    assert unknown <= ACCEPTED_AS_IS
    assert [n for n in ACCEPTED_AS_IS if n not in REGISTER] == []
