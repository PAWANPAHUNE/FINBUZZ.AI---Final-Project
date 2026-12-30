"""Do the parts fit together? Workflows, roles and the originals' chains, checked by code."""

from __future__ import annotations

import json

from finbuzz.agents.profiles import all_profiles
from finbuzz.gym.finder import Finder
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.registry import get
from finbuzz.services.studio.common import SERVICE, in_box, library, original
from finbuzz.upstream import runner, source

SKILL, SCRIPT = "skill-integration-tester", "validate_workflows.py"


class Nothing(Given):
    pass


@capability(
    id="studio.check_parts", service=SERVICE, title="Do the parts fit?",
    does="Checks that every role finds its services and methods, that nothing closed is open, and "
    "that the originals' chains of skills are whole",
    items=(f"skill:{SKILL}",), private=True, slow=True,
)  # fmt: skip
def check_parts(ctx: Context, given: Nothing) -> Answer:
    original(ctx)
    ctx.own("your skills")
    ctx.progress("Checking the roles")
    roles = ctx.step("roles", lambda: {"rows": _roles(ctx)})["rows"]
    ctx.progress("Checking the chains of the originals")
    chains = ctx.step("chains", lambda: {"rows": _chains()})["rows"]
    bad = [r for r in roles if r[3] != "ok"]
    broken = [c for c in chains if c[1] == "broken"]
    return Answer(
        headline=f"{len(roles) - len(bad)} of {len(roles)} role tasks and "
        f"{len(chains) - len(broken)} of {len(chains)} chains are fine.",
        facts=[Fact(label="Role tasks", value=len(roles)), Fact(label="Faults", value=len(bad)),
               Fact(label="Chains", value=len(chains)),
               Fact(label="Broken chains", value=len(broken))],
        tables=[
            Table(title="Faults in roles", columns=["Role", "Task", "Looked for", "Problem"],
                  rows=bad),
            Table(title="Chains of the originals", columns=["Chain", "State", "Steps", "Problems"],
                  rows=chains),
        ],
        notes=["The chains are checked by the original script, unchanged, with made-up files. It "
               "says if names and file formats fit, not if the results are right."],
        status="partial" if bad else "ok", reason_code="faults" if bad else "",
    )  # fmt: skip


def _roles(ctx: Context) -> list[list]:
    finder, rows = Finder(library(ctx)), []
    for role in all_profiles().values():
        for task in role.tasks:
            found = [f["name"] for f in finder.find(task.ask, role)]
            open_ = [n for n in task.never if (held := get(n)) and role.may_use(held)]
            problem = "ok"
            if not set(task.finds) & set(found):
                problem = "the search does not offer it"
            if open_:
                problem = f"open although it must be closed: {', '.join(open_)}"
            rows.append([role.name, task.ask, ", ".join(task.finds), problem])
    return rows


def _chains() -> list[list]:
    files = {"CLAUDE.md": source.read("CLAUDE.md")}
    for name in source.names():
        files |= {p: source.read(p) for p in source.paths(name)}
    ran = runner.run(
        SKILL, SCRIPT,
        ["--claude-md", f"{runner.IN}/CLAUDE.md", "--skills-dir", f"{runner.IN}/skills",
         "--dry-run", "--output-dir", "reports"],
        files,
    )  # fmt: skip
    report = next(
        (c for f, c in ran.files.items() if "integration_test" in f and f.endswith("json")), None
    )
    if report is None:
        in_box(ran, "The check of the chains")
        raise CannotDo("The check of the chains gave no report", "box")
    return [
        [w["workflow"], w["status"], len(w.get("steps", [])), _problems(w)]
        for w in json.loads(report)["workflows"]
    ]


def _problems(chain: dict) -> str:
    said = [f"no skill {x['skill_name']}" for x in chain["steps"] if not x["exists"]]
    said += [d for h in chain["handoffs"] if h["status"] == "broken" for d in h["details"]]
    return "; ".join([*said, *map(str, chain["naming_violations"])])[:300]
