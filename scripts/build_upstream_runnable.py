"""Which upstream scripts load and show their help, and which of their tests pass, in the box.

Writes docs/coverage/upstream-runnable.json after every skill, so it can be stopped and started
again. Usage: uv run python scripts/build_upstream_runnable.py [--again] [skill ...]
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from finbuzz import sandbox  # noqa: E402
from finbuzz.upstream import runner, source  # noqa: E402

OUT = ROOT / "docs" / "coverage" / "upstream-runnable.json"
SHARED = ("conftest.py", "pyproject.toml", "skills-index.yaml")
LIMITS = sandbox.Limits(memory_mb=1500, output_mb=500, output_files=50_000)
_MISSING = re.compile(r"No module named '([\w.]+)'|(?:ERROR|Error): ([\w-]+) library not found")
_ELSEWHERE = re.compile(
    r"No such file or directory|not found at|repo root|be committed in this|No module named '_"
)
_LEFT_OUT = ("plugins/", "examples/")
_COUNT = re.compile(r"(\d+) (passed|failed|skipped|errors?|xfailed)")
# The reasons a test fails in the box although nothing is wrong with the skill.
_CLOSED = re.compile(
    r"Operation not permitted|PermissionError|No module named|library not found|BlockingIOError"
)
TESTS = f"""
import os, sys, pytest
os.environ["COLUMNS"] = "400"
copy = os.path.abspath("{sandbox.IN}/copy")
sys.path.insert(0, copy)
sys.exit(pytest.main([
    "-q", "-p", "no:cacheprovider", "--tb=line", "-rfEs", "-c", copy + "/pyproject.toml",
    "--rootdir", copy, *(copy + "/" + a for a in sys.argv[1:]),
]))
"""


def try_script(skill: str, script: str) -> dict:
    code = source.read(f"skills/{skill}/scripts/{script}").decode()
    if "__main__" not in code:
        return {"kind": "module"}
    return about_program(runner.run(skill, script, ["--help"], timeout=60))


def about_program(ran: sandbox.Ran) -> dict:
    """`loads`: all its modules are there. That alone does not say that it works."""
    said = ran.stdout + ran.stderr
    missing = _packages(said)
    loads = ran.code is not None and not missing and "Traceback" not in ran.stderr
    about = {"kind": "program", "loads": loads, "exit_code": ran.code}
    about["help"] = ran.ok and "usage:" in ran.stdout.lower()
    if missing:
        about["missing"] = missing
    elif not about["help"]:
        about["said"] = (ran.reason or "no help text")[:160]
    return about


def try_tests(skill: str) -> dict | None:
    files = source.paths(skill, tests=True)
    folders = sorted({p.split("/tests/")[0] + "/tests" for p in files if "/tests/" in p})
    if not folders:
        return None
    shared = [p for p in source.audited_paths() if p in SHARED or _shared(p)]
    ran = _test(folders, (*files, *shared))
    # Some suites look at other skills or at the packed copies.
    if whole := bool(_ELSEWHERE.search(ran.stdout)):
        ran = _test(folders, [p for p in source.audited_paths() if not p.startswith(_LEFT_OUT)])
    last = next((x for x in reversed(ran.stdout.splitlines()) if _COUNT.search(x)), "")
    counts = {name.rstrip("s"): int(n) for n, name in _COUNT.findall(last)}
    about = {n: counts.get(n, 0) for n in ("passed", "failed", "error", "skipped")}
    about["all_pass"] = ran.code == 0
    if whole:
        about["needs_other_folders"] = True
    if missing := _packages(ran.stdout + ran.stderr):
        about["missing"] = missing
    if not about["all_pass"]:
        reasons = sorted(set(_reasons(ran.stdout)))
        stopped = "the tests could not be loaded" if "missing" in about else ran.reason
        about["why"] = reasons[:6] or [stopped]
        about["only_the_box"] = bool(reasons) and all(_CLOSED.search(r) for r in reasons)
    return about


def _test(folders: list[str], paths: Iterable[str]) -> sandbox.Ran:
    copy = {f"copy/{p}": source.read(p) for p in paths}
    return sandbox.run(TESTS, folders, copy, 600, limits=LIMITS)


def _packages(said: str) -> list[str]:
    names = {a or b for a, b in _MISSING.findall(said)}
    # The module and its package have two spellings of one name.
    return sorted(names - {n.replace("-", "_") for n in names if "-" in n})


def _shared(path: str) -> bool:
    """The upstream helpers that its test setup imports, without their own tests."""
    return path.startswith("scripts/") and path.endswith(".py") and "/tests/" not in path


def _reasons(text: str) -> list[str]:
    found = re.findall(r"^(?:FAILED|ERROR) \S+(?: - (.*))?$", text, re.MULTILINE)
    return [re.sub(r"/\S*/|0x\w+|\d{4,}", "…", r)[:160] for r in found if r]


def one(skill: str) -> dict:
    scripts = {s: try_script(skill, s) for s in source.skill(skill).scripts}
    return {"scripts": scripts, "tests": try_tests(skill)}


def summary(skills: dict) -> dict:
    programs = [s for k in skills.values() for s in k["scripts"].values() if s["kind"] == "program"]
    tests = [k["tests"] for k in skills.values() if k["tests"]]
    return {
        "skills": len(skills),
        "without_scripts": sum(not k["scripts"] for k in skills.values()),
        "programs": len(programs), "load": sum(s["loads"] for s in programs),
        "load_but_end_with_an_error": sum(s["loads"] and s["exit_code"] != 0 for s in programs),
        "help": sum(s["help"] for s in programs),
        "suites": len(tests), "suites_all_pass": sum(t["all_pass"] for t in tests),
        "tests_passed": sum(t["passed"] for t in tests),
        "tests_failed": sum(t["failed"] + t["error"] for t in tests),
        "missing_packages": sorted({m for x in (*programs, *tests) for m in x.get("missing", ())}),
    }  # fmt: skip


def main(asked: list[str]) -> int:
    if problem := sandbox.unavailable():
        print(problem, file=sys.stderr)
        return 1
    again = "--again" in asked
    wanted = [a for a in asked if a != "--again"] or list(source.names())
    held = json.loads(OUT.read_text()) if OUT.exists() else {}
    skills = held.get("skills", {})
    for name in wanted:
        if name in skills and not again:
            continue
        skills = dict(sorted({**skills, name: one(name)}.items()))
        made = {"summary": summary(skills), "skills": skills}
        OUT.write_text(json.dumps(made, indent=1) + "\n", encoding="utf-8")
        print(name, json.dumps(skills[name]["tests"]), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
