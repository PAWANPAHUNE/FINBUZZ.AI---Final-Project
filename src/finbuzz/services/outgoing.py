"""Which words may leave this computer with a question to the data engine.

A name goes into Yahoo's search and a symbol into an address, so a holding written there would
leave too. Every service, agent and workflow step asks through here (`Context.data`):

- An agent sends only names and symbols that Finbuzz knows, or that the person typed.
- So does a step that was given a figure no model may see, or something from a file.
- So does a service that read a file: a row of a statement can have any words in the place of a
  symbol. The person may let its names out, and what they typed into the form is theirs.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Any

from finbuzz.data.contracts import DataGap, NotSent
from finbuzz.files.store import is_file

if TYPE_CHECKING:
    from finbuzz.services.kit import Context

_WORDS = {
    "find": "text", "search": "text", "instrument": "symbol", "bars": "symbol",
    "many_bars": "symbols", "by_source": "symbol", "actions": "symbol", "figures": "symbol",
    "nav": "scheme", "minutes": "symbol", "news": "symbols", "events": "symbols",
}  # fmt: skip
"""Questions of `Data` whose words a source gets to see. The others ask for whole lists, or only
this computer: index names, rules, series, futures and options."""
_MOST_JOINED = 5
"""Words that make one symbol, such as Bajaj Auto."""
STRANGE = (
    "Finbuzz does not know this symbol, so it was not sent to a source. The user can look it up "
    "under Find an instrument, or type it in the task"
)
NOT_HERE = (
    "no list on this computer has this name. Only names that the user typed are looked up outside"
)
MAIN = {"IN": "NIFTYBEES", "US": "SPY"}
"""The fund that Finbuzz itself compares with. To ask for it tells nothing of the person."""
CLOSED = "a web search may not hold a figure that stays on this computer"


class Outgoing:
    """Stands before the data engine. `typed` is what the person wrote to an agent, which chose the
    words by itself. None: a person or a service chose them."""

    def __init__(self, data: Any, ctx: Context, typed: str | None = None) -> None:
        self._data, self._ctx, self._typed = data, ctx, typed
        self._let_out: set[str] = set()

    def let_out(self, words: list[str]) -> None:
        """The person said that these may be looked up outside. An agent cannot say that."""
        if self._typed is None:
            self._let_out |= set(words)

    def __getattr__(self, name: str) -> Any:
        asked = getattr(self._data, name)
        if name not in _WORDS:
            return asked

        def ask(*args: Any, **more: Any) -> Any:
            return self._ask(name, asked, args, more)

        return ask

    def _ask(self, name: str, asked: Callable, args: tuple, more: dict) -> Any:
        by_place = args[0] if args and name != "events" else None
        words = more.get(_WORDS[name], by_place)
        if words is None or not self._is_kept():
            return asked(*args, **more)
        if name == "search":
            if self._closed():
                raise NotSent(CLOSED)
            return asked(*args, **more)
        if name == "find":
            return asked(*args, **more) if self._was_typed(words) else self._here(*args, **more)
        market = more.get("market") or (args[1] if name == "instrument" and args[1:] else "IN")
        symbols = [words] if isinstance(words, str) else list(words)
        strange = self._strange(symbols, market)
        if not strange:
            return asked(*args, **more)
        if name != "many_bars":
            raise NotSent(STRANGE)
        rest = {k: v for k, v in more.items() if k != "symbols"}
        found, gaps = asked([s for s in symbols if s not in strange], *args[1:], **rest)
        return found, {**gaps, **{s: NotSent(STRANGE) for s in strange}}

    def _here(self, *args: Any, **more: Any) -> Any:
        try:
            return self._data.find_here(*args, **more)
        except DataGap as gap:
            if self._typed is None or gap.reason_code != "not_here":
                raise
            raise NotSent(NOT_HERE) from None

    def _is_kept(self) -> bool:
        if self._typed is not None or self._closed():
            return True
        return any(is_file(s) for s in self._ctx.sources.values())

    def _closed(self) -> bool:
        return any(not s.rights.ai_process or is_file(s) for s in self._ctx._put_in)

    def _strange(self, symbols: list[str], market: str) -> list[str]:
        own = MAIN.get(market)
        left = [s for s in dict.fromkeys(symbols) if s != own and not self._was_typed(s)]
        if left:
            known = self._data.known(left, market=market)
            left = [s for s in left if s not in known]
        if left:
            # Each was typed by the person, or was matched with a share that Finbuzz knows.
            with self._ctx.db.space(self._ctx.tenant_id) as conn:
                rows = conn.execute(
                    "SELECT DISTINCT symbol FROM theses WHERE symbol = ANY(%s) AND market = %s",
                    (left, market),
                ).fetchall()
            mine = {r["symbol"] for r in rows}
            left = [s for s in left if s not in mine]
        return left

    def _by_hand(self) -> str:
        """What the person wrote: the task of an agent, or the boxes of the form."""
        if self._typed is not None:
            return self._typed
        row = self._ctx.run.row
        # What another run started has values that no person need have seen.
        return "" if row.get("parent_id") else " ".join(_texts(row["input"].get("given")))

    def _was_typed(self, words: str) -> bool:
        """The same words in the same order, whatever stands between them."""
        if words in self._let_out:
            return True
        want = "".join(_parts(words))
        said = _parts(self._by_hand())
        most = max(_MOST_JOINED, len(_parts(words)))
        return bool(want) and any(
            "".join(said[a:b]) == want
            for a in range(len(said)) for b in range(a + 1, min(a + most, len(said)) + 1)
        )  # fmt: skip


def _texts(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, (dict, list)):
        for one in value.values() if isinstance(value, dict) else value:
            yield from _texts(one)


def _parts(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold())
