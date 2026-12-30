"""One module for each kind of source. Each turns a question into plain rows, and nothing else."""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable
from functools import cache

from finbuzz.data.found import Ask, Found
from finbuzz.data.outside import Outside

Adapter = Callable[[Ask, Outside], Found]
_FOUND: dict[tuple[str, str], Adapter] = {}


def adapter(source: str, *datasets: str) -> Callable[[Adapter], Adapter]:
    def wrap(run: Adapter) -> Adapter:
        for dataset in datasets:
            _FOUND[source, dataset] = run
        return run

    return wrap


@cache
def adapters() -> dict[tuple[str, str], Adapter]:
    for module in pkgutil.iter_modules(__path__):
        importlib.import_module(f"{__name__}.{module.name}")
    return _FOUND
