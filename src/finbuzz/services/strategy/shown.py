"""How a strategy is shown: its sentences, its file and what differs between two versions."""

from __future__ import annotations

from collections.abc import Mapping

import yaml

from finbuzz.quant import say, spec
from finbuzz.quant.spec import BadStrategy, Strategy
from finbuzz.services.kit import CannotDo, Table
from finbuzz.services.words import signs

ABOUT = {"service": "Strategy Designer", "feature": "backtest", "explains": False}
"""No model puts these results into words: what a person confirms are the sentences of code."""
EXAMPLE = spec.__doc__.split("Example:\n", 1)[1].split("\n\n\n")[0].replace("\n    ", "\n").strip()
"""The strategy that quant.spec explains itself with."""
MOST_NAME, MOST_DIGITS = 120, 10
MADE_BY = {
    "you": "you", "designer": "from words, by a model", "import": "imported",
    "pivot": "another structure", "tune": "tuning",
}  # fmt: skip
NEXT = {
    "strategy.from_words": "Describe a strategy in your own words",
    "strategy.check": "Change a line and check the rules again",
    "strategy.save": "Save the rules under a name",
    "backtest.run": "Test the rules on past prices",
}


def as_text(strategy: Strategy) -> str:
    """The file with one line for each field, so that it can be copied from a page, where spaces
    at the beginning of a line are lost. `spec.read` gives the same strategy again."""
    lines = []
    for name, value in spec.plain(strategy).items():
        if isinstance(value, (dict, list)):
            lines.append(f"{name}: {_yaml(value, flow=True)}")
        else:
            lines.append(_yaml({name: value}, flow=False))
    return "\n".join(lines) + "\n"


def _yaml(value: object, *, flow: bool) -> str:
    return yaml.dump(value, Dumper=spec._Dumper, sort_keys=False, allow_unicode=True,
                     width=10**6, default_flow_style=flow).strip()  # fmt: skip


def rules(strategy: Strategy) -> Table:
    return Table(title="The rules in words", columns=["What the strategy does"],
                 rows=[[line] for line in say.plainly(strategy)])  # fmt: skip


def file(strategy: Strategy) -> Table:
    return Table(title="The rules as a file, to copy and change", columns=["Line"],
                 rows=[[signs(line)] for line in as_text(strategy).splitlines()])  # fmt: skip


def after(*names: str) -> Table:
    return Table(title="Go on", columns=["What", "Where"],
                 rows=[[NEXT[name], name] for name in names])  # fmt: skip


def changes(old: Mapping, new: Mapping) -> list[list[str]]:
    """Each field that differs: its place, what it was, what it is. From `spec.plain`."""
    before, now = dict(_flat(old)), dict(_flat(new))
    places = [*now, *(p for p in before if p not in now)]
    return [
        [place, before.get(place, "nothing"), now.get(place, "nothing")]
        for place in places if before.get(place) != now.get(place)
    ]  # fmt: skip


def _flat(held: Mapping, above: str = "") -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for name, value in held.items():
        if isinstance(value, Mapping):
            found += _flat(value, f"{above}{name}.")
        elif isinstance(value, list):
            found.append((above + name, ", ".join(map(str, value))))
        else:
            found.append((above + name, str(value)))
    return found


def label(text: str, what: str) -> str:
    """A name is a label that a model may see, and that the backtest finds a strategy by."""
    text = text.strip()
    if not text or len(text) > MOST_NAME:
        raise CannotDo(f"{what} needs 1 to {MOST_NAME} characters", "bad_name")
    if signs(text) != text or "\n" in text or "\t" in text:
        raise CannotDo(f"{what} holds a sign that nobody can see", "bad_name")
    if text.startswith("{"):
        raise CannotDo(f"{what} may not begin with a bracket, which is how a file can begin",
                       "bad_name")  # fmt: skip
    if "@" in text or sum(c.isdigit() for c in text) >= MOST_DIGITS:
        raise CannotDo(
            f"{what} may hold no @ and fewer than {MOST_DIGITS} digits: a model may see it, and it "
            "looks like an address, a telephone or an account number", "bad_name",
        )  # fmt: skip
    return text


def read(text: str) -> Strategy:
    try:
        return spec.read(text)
    except BadStrategy as bad:
        raise CannotDo(f"these rules cannot be used: {bad}", "bad_strategy") from None
