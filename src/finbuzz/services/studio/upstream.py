"""What a newer copy of the original skills would change. It is only compared, never taken over."""

from __future__ import annotations

import difflib
import hashlib
from pathlib import Path, PurePosixPath

from pydantic import Field

from finbuzz.memory.places import places
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.studio.common import SERVICE, original
from finbuzz.skills.check import is_code, warnings
from finbuzz.upstream import source

MOST_FILES = 20_000
MOST_BYTES = 20_000_000
LISTED = 200
SKIPPED = frozenset({".git", "__pycache__", ".venv", "node_modules"})


class DriftInput(Given):
    folder: str = Field(
        "claude-trading-skills-new", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$",
        description="Name of the folder in var/import with the newer copy that you put there",
    )  # fmt: skip


@capability(
    id="studio.compare_upstream", service=SERVICE, title="Compare with a newer upstream",
    does="Lists what a newer copy of the original skills adds, changes and removes, sorted by kind",
    items=("X-PF-15",), private=True, slow=True,
)  # fmt: skip
def compare(ctx: Context, given: DriftInput) -> Answer:
    home = places().finbuzz_data_dir / "import" / given.folder
    if not home.is_dir() or home.is_symlink():
        raise CannotDo(
            f"Put the newer copy into {home} first. Finbuzz downloads nothing by itself", "no_copy"
        )
    original(ctx)
    ctx.own("the newer copy that you put there")
    found = ctx.step("compare", lambda: {"rows": differences(home)})["rows"]
    counts = {k: sum(r[0] == k for r in found) for k in ("new", "changed", "gone")}
    skills = sorted({r[1] for r in found if r[1]})
    return Answer(
        headline=f"{counts['new']} new, {counts['changed']} changed and {counts['gone']} removed "
        f"files, in {len(skills)} skills." if found else "Nothing is different.",
        facts=[Fact(label=k.capitalize(), value=n, unit="files") for k, n in counts.items()]
        + [Fact(label="Skills touched", value=len(skills))],
        tables=[Table(
            title="Differences, programs first",
            columns=["What", "Skill", "File", "Kind", "Lines", "Look at"], rows=found[:LISTED],
        )] if found else [],
        notes=["Nothing was taken over. The pinned copy stays in use until its files have been "
               "read, tested and entered in the audit.",
               *([f"{len(found) - LISTED} more are not shown."] if len(found) > LISTED else [])],
        output_class="data",
    )  # fmt: skip


def differences(home: Path) -> list[list]:
    """Each file that is not the same: what, skill, path, kind, lines changed, what to look at."""
    now = _read(home)
    old = {p: h for p, h in source._audited().items() if not (source.HOME / p).is_symlink()}
    kinds = _kinds()
    rows = []
    for path in sorted(old.keys() | now.keys()):
        content = now.get(path)
        if content is not None and old.get(path) == hashlib.sha256(content).hexdigest():
            continue
        what = "gone" if content is None else "changed" if path in old else "new"
        before = _text(source.read(path)) if path in old else ""
        after = _text(content or b"")
        signs = [w for w in warnings("", after, {}) if w not in warnings("", before, {})]
        skill = path.split("/")[1] if path.startswith("skills/") else ""
        rows.append(
            [what, skill, path, _kind(path, kinds), _lines(before, after), "; ".join(signs)]
        )
    return sorted(rows, key=lambda r: (not is_code(r[2]), not r[5], r[2]))


def _read(home: Path) -> dict[str, bytes]:
    found, size = {}, 0
    for file in sorted(home.rglob("*")):
        inside = file.relative_to(home)
        if SKIPPED & set(inside.parts) or file.is_symlink() or not file.is_file():
            continue
        if not file.resolve().is_relative_to(home.resolve()):
            continue
        content = file.read_bytes()
        size += len(content)
        if len(found) >= MOST_FILES or size > MOST_BYTES * 10 or len(content) > MOST_BYTES:
            raise CannotDo("This copy is too large to be the original skills", "too_large")
        found[inside.as_posix()] = content
    return found


def _kinds() -> dict[str, str]:
    import csv

    with source.AUDITED.open(newline="", encoding="utf-8") as file:
        return {r["upstream_path"]: r["kind"] for r in csv.DictReader(file)}


def _kind(path: str, kinds: dict[str, str]) -> str:
    """The audited kind, or for a new file the kind of its neighbours with the same ending."""
    if path in kinds:
        return kinds[path]
    end, spot = PurePosixPath(path).suffix, PurePosixPath(path).parent
    if path.startswith("skills/") and len(PurePosixPath(path).parts) > 3:
        spot = PurePosixPath("skills") / "*" / PurePosixPath(path).parts[2]
    near = [
        k for p, k in kinds.items()
        if PurePosixPath(p).suffix == end and PurePosixPath(p).parent.match(str(spot))
    ]  # fmt: skip
    return max(set(near), key=near.count) if near else "unknown"


def _text(content: bytes) -> str:
    return content.decode("utf-8", "replace")


def _lines(before: str, after: str) -> int:
    changes = difflib.unified_diff(before.splitlines(), after.splitlines(), n=0, lineterm="")
    return sum(x[:1] in "+-" and x[:3] not in ("+++", "---") for x in changes)
