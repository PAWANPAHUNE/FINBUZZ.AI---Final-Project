"""A right figure under a wrong name is a wrong figure: "total interest" beside the total paid.

Two findings, both by code. A figure that a service returned under another name, and "interest"
from a sum that cannot be interest: interest is what is left after taking something off, or a rate
times an amount.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, localcontext

from finbuzz.harness import numbers, tools
from finbuzz.harness.numbers import Number

INTEREST = "interest"
_NAMES = {
    INTEREST: r"(?:total |overall )?interest(?! rate)(?: (?:paid|payable|costs?|earned|outgo"
    r"|component|part|portion|share|bill|burden|charges?))?",
    "total paid": r"total (?:amount )?(?:paid|payable|payments?|repayments?|repaid)"
    r"|total amount",
    "principal": r"principal(?: amount)?|loan amount",
    "profit": r"(?:net |total )?(?:profit|gains?|growth)",
    "payment": r"(?:monthly )?(?:payment|instal+ment|emi)",
}  # fmt: skip
_LABEL = re.compile(
    r"\b(?:" + "|".join(f"(?P<k{n}>{p})" for n, p in enumerate(_NAMES.values())) + r")\b", re.I
)
_KINDS = tuple(_NAMES)
_LEFT = (INTEREST, "profit")
"""What is left after something was taken off, so never the whole."""
_TIME = r"(?:over|in|for|after) (?:\d{1,3}|the \w{1,9}) (?:years?|months?|term|life|loan|period)"
# Only these may stand between a name and its figure. "Interest over 240 months" names no figure.
_JOINS = re.compile(
    rf"(?:[\s:|*=~≈()–-]++|\b(?:{_TIME}|is|are|was|of|the|about|around|roughly|approximately"
    r"|you|we|will|would|you'll|you’ll|we'll|have to|pay|paid|be|amounts?|payable|here|alone"
    r"|then|just|nearly|almost"
    r"|(?:comes?|works?|adds?) (?:out |up )?(?:to|at)|totals?|equals|in all|in total"
    r"|over the (?:life|term|loan)|(?:life|term) of the loan)\b){0,16}",
    re.I,
)
_TOGETHER = re.compile(r"\s*+(?:and|plus|\+|&|/)\s*+(?:the\s++)?", re.I)
_AFTER = re.compile(r"\s*(?:(?:in|of|as)\s+)?(?:the\s+)?", re.I)
_FAR = 60
_PER_CENT = (100, 1200, 36500)
_CLOSE = Decimal("0.01")


@dataclass(frozen=True)
class Known:
    """What a figure may rest on."""

    words: tuple[str, ...] = ()
    """The user's own."""
    facts: tuple[tuple[str, object], ...] = ()
    """Label and value, as services returned them."""
    sums: tuple[tuple[str, str], ...] = ()
    """Expression and result, in the order they were asked."""


@dataclass(frozen=True)
class Wrong:
    number: Number
    called: str

    def __str__(self) -> str:
        return f"{self.number.text} (this is not the {self.called})"


NOT_READ = (
    "This answer is not in English. Finbuzz checked where its figures come from, but it can check "
    "only in English whether a figure stands beside the right name. Compare the names yourself."
)
_INDIAN = re.compile("[\u0600-\u06ff\u0900-\u0dff]")
_HINDI = (
    "hai hain hoga hogi honge hota hoti hote aap aapko aapka aapki aapke mujhe mera meri mere apna "
    "apni apne ka ki ke ko se mein kya kitna kitni kitne nahi nahin aur yeh woh lekin agar sirf "
    "bhi dena denge lagega lagta lagti karna karke raha rahe rahi milega milenge gaya gayi "
    "rupaye"
)
"""In Latin letters. None of them is an English word that stands in such answers."""


def is_other_language(text: str) -> bool:
    """In an Indian script, or Hindi in Latin letters. The names above are English."""
    if _INDIAN.search(text):
        return True
    return len(set(_HINDI.split()) & set(re.findall(r"[a-z]+", text.lower()))) >= 2


def kind_of(label: str) -> str:
    found = _LABEL.match(label.strip())
    return _kind(found) if found and found.end() == len(label.strip()) else ""


def _kind(found: re.Match) -> str:
    return next(k for n, k in enumerate(_KINDS) if found[f"k{n}"])


def named(text: str) -> list[tuple[Number, str]]:
    """Every amount that stands right beside one of the names."""
    labels = list(_LABEL.finditer(text))
    return [
        (n, kind) for n in numbers.find(text)
        if len(n.also) == 1 and abs(n.value) > numbers.SMALL and (kind := _name_of(text, n, labels))
    ]  # fmt: skip


def _name_of(text: str, n: Number, labels: list[re.Match]) -> str:
    before = [f for f in labels if 0 <= n.start - f.end() <= _FAR]
    if before and _JOINS.fullmatch(text, before[-1].end(), n.start):
        return _alone(text, before[-1], labels)
    start = _AFTER.match(text, n.end).end()
    return next((_alone(text, f, labels) for f in labels if f.start() == start), "")


def _alone(text: str, name: re.Match, labels: list[re.Match]) -> str:
    """Nothing for "principal and interest": together they are neither of the two."""
    at = labels.index(name)
    pairs = [(a, b) for a, b in zip(labels, labels[1:], strict=False) if name in (a, b)]
    if any(_TOGETHER.fullmatch(text, a.end(), b.start()) for a, b in pairs):
        return ""
    return _kind(labels[at])


def wrong(text: str, known: Known) -> list[Wrong]:
    """The figures in an answer that stand under a name that is not theirs."""
    found = []
    for number, kind in named(text):
        if numbers.proven_by(number, known.words):
            continue
        under = {
            kind_of(label) or label for label, value in known.facts
            if numbers.proven_by(number, (str(value),))
        }  # fmt: skip
        # The service gave its profit too, and it is another figure.
        told = kind in _LEFT and any(kind_of(label) == kind for label, _ in known.facts)
        other = bool(under) and kind not in under and (told or any(k in _KINDS for k in under))
        no_interest = kind == INTEREST and not under and _only_from_other_sums(number, known)
        if other or no_interest:
            found.append(Wrong(number, _LABEL_OF.get(kind, kind)))
    return found


_LABEL_OF = {INTEREST: "total interest", "payment": "monthly payment"}


def _only_from_other_sums(number: Number, known: Known) -> bool:
    seeds = [n.value for t in known.words for n, kind in named(t) if kind == INTEREST]
    fitting = []
    for expression, result in known.sums:
        left = _is_interest(expression, seeds)
        if left:
            seeds.append(Decimal(result))
        if numbers.proven_by(number, (result,)):
            fitting.append(left)
    return bool(fitting) and not any(fitting)


def _is_interest(expression: str, seeds: Iterable[Decimal]) -> bool:
    try:
        with localcontext(tools.CONTEXT):
            return _left_over(tools.parsed(expression), list(seeds))
    except (SyntaxError, ValueError, TypeError, RecursionError, ArithmeticError):
        return True  # Not understood, so nothing is said against it.


def _left_over(node: ast.expr, seeds: list[Decimal]) -> bool:
    if isinstance(node, ast.Call) and node.args:
        return _left_over(node.args[0], seeds)
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Sub):
            return True
        if isinstance(node.op, ast.Mult):
            return _left_over(node.left, seeds) or _left_over(node.right, seeds)
        if isinstance(node.op, ast.Add):
            return _left_over(node.left, seeds) and _left_over(node.right, seeds)
        if isinstance(node.op, (ast.Div, ast.FloorDiv)):
            if any(isinstance(n, ast.Sub) for n in ast.walk(node.right)):
                return False  # The formula of an equal payment divides by (1 + r)^n - 1.
            if tools.value_of(node.right) in _PER_CENT:
                return True
            return _left_over(node.left, seeds) or 0 < tools.value_of(node) < 1
    value = tools.value_of(node)
    # "4167*12" goes on with an interest of 4166.67 that was rounded.
    near = max(_CLOSE, Decimal(5).scaleb(int(value.as_tuple().exponent) - 1))
    return 0 < value < 1 or any(abs(value - s) < near for s in seeds)
