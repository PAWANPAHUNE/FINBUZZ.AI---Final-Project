"""Private data, text from outside and a way to send words out: an agent never has all three.

With all three, a sentence hidden in a web page could make the agent put your holdings into its
next web search. So whichever would complete the set is refused, by code, for the rest of the task.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from fnmatch import fnmatchcase
from typing import Literal

from finbuzz.data.contracts import Data, DataGap, NotSent
from finbuzz.services.kit import Answer

Power = Literal["private", "outside", "out"]
ALL = frozenset({"private", "outside", "out"})
WORDS = {
    "private": "your private data", "outside": "text from outside",
    "out": "a search whose words leave this computer",
}  # fmt: skip
# What each question to the data engine gives the one who asks it. In `search` a model picks words
# that are sent to a web search.
_ASKS: dict[str, tuple[Power, ...]] = {"news": ("outside",), "search": ("outside", "out")}
ONLY_YOURS = (
    "the user's notes are in this task and text from outside was read, so a new search may only "
    "use words of the task"
)
NO_FIGURES = "a figure from the user's notes may not go into a search"
USUAL = frozenset({
    "a", "about", "and", "annual", "bse", "company", "date", "dividend", "earnings", "for", "how",
    "in", "india", "indian", "is", "latest", "market", "news", "now", "nse", "of", "on",
    "outlook", "price", "quarter", "quarterly", "report", "result", "results", "share", "shares",
    "stock", "the", "today", "what", "when", "why", "will",
})  # fmt: skip
_READS_OUTSIDE = ("files.*", "evidence.*", "gym.find_evidence")


class Refused(DataGap):
    def __init__(self, held: set[Power], wanted: Power) -> None:
        super().__init__(
            "powers:split",
            f"this task already has {' and '.join(WORDS[p] for p in sorted(held))}, so it may not "
            f"get {WORDS[wanted]} as well. Start another task for that",
            "blocked_policy",
        )


class Powers:
    def __init__(self, held: set[Power] | None = None, typed: str = "") -> None:
        """`typed`: what the person wrote, also for helpers, whose task a model wrote."""
        self.held: set[Power] = set(held or ())
        self.typed = typed
        self.notes = ""
        """Those of your notes that went to the model with the task."""
        self.quiet = False
        """A service refused a closed figure. A second yes or no would narrow the figure down."""

    def take(self, *wanted: Power) -> None:
        for one in wanted:
            if self.held | {one} >= ALL and one not in self.held:
                raise Refused(self.held, one)
            self.held.add(one)

    def may_search(self, words: str) -> None:
        """Your notes are private too, but they come with every task. So a search is still possible
        with them: without their figures, and only with your own words once a page was read that
        could ask for the notes."""
        if not self.notes:
            return
        this = date.today().year
        mine = _words(self.typed) | {str(year) for year in range(this - 1, this + 2)}
        if "outside" in self.held and _words(words) - mine - USUAL:
            raise NotSent(ONLY_YOURS)
        if {w for w in _words(words) & _words(self.notes) if any(map(str.isdigit, w))} - mine:
            raise NotSent(NO_FIGURES)

    def before(self, capability_id: str, private: bool) -> None:
        if private:
            self.take("private")
        if any(fnmatchcase(capability_id, p) for p in _READS_OUTSIDE):
            self.take("outside")

    def after(self, found: Answer) -> None:
        """Memory also holds texts that you copied from somewhere."""
        rows = found.data.get("found")
        if isinstance(rows, list) and any(
            isinstance(r, dict) and r.get("kind") == "text from outside" for r in rows
        ):
            self.take("outside")

    def watch(self, data: Data) -> Data:
        return _Watched(data, self)  # type: ignore[return-value]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", text.replace(",", "").casefold()))


class _Watched:
    def __init__(self, data: Data, powers: Powers) -> None:
        self._data, self._powers = data, powers

    def __getattr__(self, name: str) -> object:
        asked = getattr(self._data, name)
        if name not in _ASKS:
            return asked
        return self._first(asked, _ASKS[name])

    def _first(self, ask: Callable, wanted: tuple[Power, ...]) -> Callable:
        def checked(*args: object, **more: object) -> object:
            if "out" in wanted:
                self._powers.may_search(str(more.get("text", args[0] if args else "")))
            self._powers.take(*wanted)
            return ask(*args, **more)

        return checked
