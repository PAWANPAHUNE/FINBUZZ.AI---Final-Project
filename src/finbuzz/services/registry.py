"""Finds the capability modules: every module in this folder except the shared ones below."""

from __future__ import annotations

import importlib
import pkgutil
from functools import cache

import finbuzz.services as here
from finbuzz.services.kit import CAPABILITIES, Capability

SHARED = frozenset({"kit", "outgoing", "registry", "rights", "run", "words"})


@cache
def _load() -> None:
    for module in pkgutil.iter_modules(here.__path__):
        if module.name not in SHARED:
            importlib.import_module(f"{here.__name__}.{module.name}")


def all_capabilities() -> dict[str, Capability]:
    _load()
    return CAPABILITIES


def get(capability_id: str) -> Capability | None:
    return all_capabilities().get(capability_id)


def by_service() -> dict[str, list[Capability]]:
    found: dict[str, list[Capability]] = {}
    for held in all_capabilities().values():
        found.setdefault(held.service, []).append(held)
    return found
