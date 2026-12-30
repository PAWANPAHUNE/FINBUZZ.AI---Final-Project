"""Checks a report against its proof file. Needs nothing but Python itself.

    python verify.py report-proof.json [the report files ...]

It shows whether the files fit together and whether anything was changed by accident or by half.
Only the check inside Finbuzz (report.verify) compares the proof with the saved run.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from pathlib import Path

VERSION = 1
KIND = "finbuzz evidence record"
MUST_HAVE = ("kind", "version", "id", "owner", "market", "as_of", "made_at", "run", "input",
             "sources", "code", "models", "assumptions", "figures", "origins", "checks", "cost",
             "approvals", "void_when", "steps", "result", "files", "hash")  # fmt: skip
LISTS = ("sources", "models", "figures", "origins", "approvals", "void_when", "steps", "files")
OBJECTS = ("run", "input", "code", "checks", "cost", "result")
NOT_PROVEN = """\
NOT PROVEN by this check, because it only sees these files:
  - who made them. Whoever changes the result, the report and the proof together gets past it.
  - that the run, its steps, the approvals and the sources ever existed as they are written here.
  - that the words around the figures, in any language, say what the result says.
  - that a PDF shows the same as the page. Only its fingerprint is compared.
  - that the data of the sources was right."""

_MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "January",
    "February", "March", "April", "June", "July", "August", "September", "October", "November",
    "December",
)  # fmt: skip
PARTS = (
    # A date is one figure: its digits stay together.
    ("figure", r"(?<![\w.])\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d)?)?(?!\w)"),
    ("figure", rf"(?<![\w.])\d{{1,2}} (?:{'|'.join(_MONTHS)}) \d{{4}}(?!\w)"),
    # A symbol such as NIFTY50 or an id is a name, whatever digits are in it.
    ("name", r"(?<!\w)(?=[\w&]{0,60}[A-Za-z])(?=[\w&]{0,60}\d)[A-Za-z0-9_&]{2,60}(?!\w)"),
    ("name", r"(?<!\w)[A-Z][A-Z&]{2,30}(?!\w)"),
    ("figure", r"[-−+]?[₹$]?\d+(?:,\d+)*(?:\.\d+)?%?"),
)  # fmt: skip
"""How a sentence of a result is taken apart. The report uses the same rules."""
_CUT = re.compile("|".join(f"(?P<p{n}>{rule})" for n, (_, rule) in enumerate(PARTS)))
_SHOWN = re.compile(r"([-−]?)([₹$]?)(\d[\d,]*)(\.\d+)?(.*)", re.DOTALL)
_SIGN = {"INR": "₹", "USD": "$"}
_SCALE = re.compile(r"\b(?:lakh|lac|crore|thousand|million|billion|cr|mn|bn|k)s?\b"
                    r"|लाख|करोड़|करोड़|हज़ार|हज़ार|अरब|सौ", re.IGNORECASE)  # fmt: skip


def canonical(value: object) -> bytes:
    """One way to write a JSON value, so that the same value has the same fingerprint."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False).encode()  # fmt: skip


def fingerprint(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def seal(record: dict) -> dict:
    return {**record, "hash": fingerprint({k: v for k, v in record.items() if k != "hash"})}


class _Figures(HTMLParser):
    """The text of every element with `data-f`."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[tuple[str, str]] = []
        self._open: str | None = None

    def handle_starttag(self, tag: str, attrs: list) -> None:
        held = dict(attrs)
        if "data-f" in held:
            self._open = held["data-f"]
            self.found.append((self._open, ""))

    def handle_data(self, data: str) -> None:
        if self._open:
            ref, text = self.found[-1]
            self.found[-1] = (ref, text + data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._open = None


def in_page(content: bytes) -> list[tuple[str, str]]:
    reader = _Figures()
    reader.feed(content.decode())
    reader.close()
    return reader.found


def check(record: object, files: Mapping[str, bytes]) -> list[str]:
    """Everything that does not fit. Empty means that all of it does."""
    if not isinstance(record, dict) or record.get("kind") != KIND:
        return ["this is no proof file of Finbuzz"]
    if record.get("version") != VERSION:
        return [f"this proof file has version {record.get('version')}; only {VERSION} is known"]
    if gone := [name for name in MUST_HAVE if name not in record]:
        return [f"the proof file lacks: {', '.join(gone)}"]
    if odd := _misshapen(record):
        return [f"the proof file is damaged: {', '.join(odd)}"]
    wrong = []
    if seal(record)["hash"] != record["hash"]:
        wrong.append("the proof file was changed after it was made")
    if fingerprint(record["result"]) != record["run"].get("result_hash"):
        wrong.append("the result in the proof file is not the one that was saved")
    try:
        wrong += _figures(record)
        known = {f["name"]: f for f in record["files"]}
        for name, content in files.items():
            wrong += _file(record, known.get(name), name, content)
    except (KeyError, TypeError, IndexError, ValueError, AttributeError) as problem:
        wrong.append(f"the proof file is damaged: {type(problem).__name__}")
    return wrong


def _misshapen(record: dict) -> list[str]:
    """The parts that are not what they must be. After this the rest may read them."""
    odd = [n for n in OBJECTS if not isinstance(record[n], dict)]
    odd += [n for n in LISTS if not isinstance(record[n], list)
            or not all(isinstance(x, dict) for x in record[n])]  # fmt: skip
    if "run" not in odd and not all(
        isinstance(record["run"].get(n), str) and record["run"][n] for n in ("id", "result_hash")
    ):
        odd.append("the run is not named")
    return odd


def shows(value: object, unit: str, shown: Mapping[str, str]) -> bool:
    """Whether each language shows this value: its sign, its currency and all of its digits."""
    return bool(shown) and all(_shows(value, unit, t, own=c == "en") for c, t in shown.items())


def _shows(value: object, unit: str, text: str, *, own: bool) -> bool:
    # A day or an exact number that was saved as text stays as it is.
    if isinstance(value, str) and not unit:
        return text == value
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return text == f"{value} {unit}".strip()
    seen = _SHOWN.fullmatch(text)
    if seen is None or isinstance(value, bool):
        return False
    minus, currency, whole, part, after = seen.groups()
    if own and abs(number) == 1 and after == f" {unit.removesuffix('s')}":
        after = f" {unit}"  # "1 share" is 1 of the unit "shares".
    if currency != _SIGN.get(unit, "") or not _unit_fits(unit, after, own=own):
        return False
    read = Decimal(f"{'-' if minus else ''}{whole.replace(',', '')}{part or ''}")
    if not part and number != number.to_integral_value():
        return False
    # Shown to two places, so it may be off by half of the last one, and floats by a hair more.
    return abs(read - number) <= (Decimal("0.0050001") if part else abs(number) * Decimal("1e-15"))


def _unit_fits(unit: str, after: str, *, own: bool) -> bool:
    if unit in ("", *_SIGN):
        return after == ""
    if unit == "%":
        return after == "%"
    if own:
        return after == f" {unit}"
    # The word of another language cannot be checked here, only that it adds no number.
    scaled = _SCALE.search(after) and not _SCALE.search(unit)
    return after.startswith(" ") and not scaled and not any(c.isdigit() for c in after)


def _said(value: object, sentence: object) -> bool:
    """The whole figure stands in the sentence, not a piece of a longer one."""
    if not isinstance(value, str) or not isinstance(sentence, str) or not value:
        return False
    cuts = {m[0] for m in _CUT.finditer(sentence) if PARTS[int(m.lastgroup[1:])][0] == "figure"}
    if value in cuts:
        return True
    # Beside a name the rules above may cut elsewhere. The figure must still be whole.
    before = r"(?<![\d₹$+−-])(?<!\d[.,:])" if value[0].isdigit() else ""
    return bool(before and re.search(rf"{before}{re.escape(value)}(?!%|\d|[.,:]\d)", sentence))


def _figures(record: dict) -> list[str]:
    wrong = []
    origins = {o["ref"]: o for o in record["origins"]}
    for figure in record["figures"]:
        held: object = record["result"]
        for step in figure["path"]:
            held = held[step]
        ref, value, shown = figure["ref"], figure["value"], figure["shown"]
        if figure["said"]:
            if not _said(value, held):
                wrong.append(f"{ref}: {value} is not a whole figure of the saved sentence")
            if set(shown.values()) != {value}:
                wrong.append(f"{ref}: it is shown as {_all(shown)}, the sentence says {value}")
        elif held != value or type(held) is not type(value):
            wrong.append(f"{ref}: the proof says {value}, the result {held}")
        elif not shows(value, figure["unit"], shown):
            wrong.append(f"{ref}: it is shown as {_all(shown)}, the value is {value}")
        origin = origins.get(figure["origin"])
        if not origin or not origin["sources"]:
            wrong.append(f"{figure['ref']}: no source is named")
        elif not all(0 <= n < len(record["sources"]) for n in origin["sources"]):
            wrong.append(f"{figure['ref']}: a source is named that is not listed")
    return wrong


def _all(shown: Mapping[str, str]) -> str:
    return " and ".join(dict.fromkeys(shown.values())) or "nothing"


def _file(record: dict, about: dict | None, name: str, content: bytes) -> list[str]:
    if about is None:
        return [f"{name}: the proof file does not know this file"]
    wrong = []
    if hashlib.sha256(content).hexdigest() != about["sha256"]:
        wrong.append(f"{name}: the file was changed")
    if about["kind"] == "html":
        seen = in_page(content)
        if len({ref for ref, _ in seen}) != len(seen):
            wrong.append(f"{name}: a figure stands in it twice")
        shown = {f["ref"]: f["shown"][about["language"]] for f in record["figures"]}
        for ref, text in seen:
            if shown.get(ref) != text:
                wrong.append(f"{name}: {ref} shows {text}, the proof says {shown.get(ref)}")
        if lost := set(shown) - {ref for ref, _ in seen}:
            wrong.append(f"{name}: {len(lost)} figures are missing")
    return wrong


def main(args: list[str]) -> int:
    if not args:
        print(__doc__)
        return 2
    try:
        record = json.loads(Path(args[0]).read_text(encoding="utf-8"))
        files = {Path(a).name: Path(a).read_bytes() for a in args[1:]}
    except (OSError, ValueError) as problem:
        print(f"Cannot be read: {problem}")
        return 2
    wrong = check(record, files)
    for line in wrong:
        print(f"WRONG  {line}")
    if wrong:
        return 1
    print(f"OK  {len(record['figures'])} figures fit the result in the proof file. It names run "
          f"{record['run']['id']}")  # fmt: skip
    given = set(files)
    for about in record["files"]:
        print(f"{'OK ' if about['name'] in given else 'not checked '} {about['name']}")
    print(NOT_PROVEN)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
