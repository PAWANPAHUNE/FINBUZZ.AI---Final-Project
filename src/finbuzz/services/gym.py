"""The Gym as a service: one open task, for the page, a workflow or the API."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Literal
from uuid import UUID

from pydantic import Field, ValidationInfo, field_validator

from finbuzz.agents.profiles import GENERAL, all_profiles
from finbuzz.core.db import Database
from finbuzz.files import store
from finbuzz.gym import evidence
from finbuzz.gym.attached import CLOSED, MOST_FILES, OPEN
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.registry import get
from finbuzz.skills.india import FIT, overlay
from finbuzz.skills.library import Library
from finbuzz.upstream import runner, source

SERVICE = "Agent Gym"
ALL_FILES = 100_000


class TaskInput(Given):
    task: str = Field(
        min_length=3, max_length=4000, description="What you want done, in your own words"
    )
    effort: Literal["quick", "normal", "deep"] = Field(
        "normal",
        description="quick: one or two model calls. normal: a planned run. deep: twice the "
        "budget, up to three helpers, and Claude",
    )
    engine: Literal["auto", "groq", "claude"] = Field(
        "auto",
        description="auto: Groq for lighter tasks, Claude for judgement and deep work",
    )
    agent: str = Field(GENERAL, description="Which of the 30 roles leads. Each has its own rights")
    limits: list[str] = Field(
        [], max_length=10, json_schema_extra={"widget": "lines"},
        description="Rules that must hold, one on each line, such as: nothing in small companies",
    )  # fmt: skip
    files: list[UUID] = Field(
        [], max_length=MOST_FILES, description="Ids of your uploaded files that the task is about"
    )
    programs: bool = Field(
        False,
        description="Let the agent write a small program that uses many services in one go. It "
        "runs in the closed box and cannot change your records",
    )

    @field_validator("agent")
    @classmethod
    def _known(cls, agent: str) -> str:
        if agent not in all_profiles():
            raise ValueError("there is no such agent")
        return agent

    @field_validator("files")
    @classmethod
    def _readable(cls, files: list[UUID], info: ValidationInfo) -> list[UUID]:
        role = all_profiles().get(info.data.get("agent", ""))
        if files and role and not role.may_use(get("files.read")):
            raise ValueError(
                f"{role.name} may not read files. Choose {all_profiles()[GENERAL].name}"
            )
        return files


@capability(
    id="gym.task", service=SERVICE, title="Do a task",
    does="Plans an open finance task, uses the services it needs and gives an answer with proof",
    items=("X-EM-1",), private=True, slow=True,
    example={"task": "What is the monthly payment on 50 lakh at 8.5% for 20 years?"},
)  # fmt: skip
def task(ctx: Context, given: TaskInput) -> Answer:
    from finbuzz.gym import work

    if ctx.filled:
        ctx.open_to_a_model()  # A step before this one wrote part of the task.
    # The Gym keeps the sources of each action itself, so they are the same after a restart.
    files = _files(ctx, given.files) if given.files else ()
    order = work.Order(
        given.task, given.agent, given.effort, given.engine, tuple(given.limits),
        given.programs, files, typed=not ctx.filled,
    )  # fmt: skip
    return work.answer(work.carry(ctx.run, ctx.data._data, order, ctx.prefix))


def _files(ctx: Context, ids: Sequence[UUID]) -> tuple[dict, ...]:
    """Looked up once, so that a task that goes on keeps the words it began with."""
    found = ctx.run.note(
        f"{ctx.prefix}files", "check", "your files", {},
        lambda: {"files": look(ctx.db, ctx.tenant_id, ids)},
    )  # fmt: skip
    return tuple(found["response"]["files"])


def look(db: Database, tenant_id: UUID, ids: Sequence[UUID]) -> list[dict]:
    """What a model may know of each file before it is read."""
    held = {f.id: f for f in store.recent(db, tenant_id, ALL_FILES)} if ids else {}
    if any(i not in held for i in ids):
        raise CannotDo("there is no such file. It may have been deleted", "no_file")
    return [
        {"id": str(i), "kind": held[i].kind,
         "you_see": OPEN if held[i].privacy == "model" else CLOSED}
        for i in dict.fromkeys(ids)
    ]  # fmt: skip


FEW = 3
ONLY_NEAREST = "The nearest there are, perhaps about something else"
OTHER_WORDS = (
    "If you expected something here, say it in other words, and in English: the services are "
    "described in English."
)


ONLY_WORDS = (
    " The model that compares meanings is not on this Mac, so only the words themselves were "
    "compared, and something that fits may have been missed."
)


def _only_words() -> str:
    from finbuzz.memory import embed

    return "" if embed.embedder() else ONLY_WORDS


class FindInput(Given):
    words: str = Field(min_length=2, max_length=300, description="What you need, in plain words")


@capability(
    id="gym.find", service=SERVICE, title="Find a service or method",
    does="Lists the services and written methods that fit your words, at most eight",
    private=True, example={"words": "how many shares can I buy with 1% risk"},
)  # fmt: skip
def find(ctx: Context, given: FindInput) -> Answer:
    from finbuzz.gym.finder import Finder

    _mit(ctx)
    ctx.own("your skills")
    held = Finder(Library(ctx.run.db, ctx.run.tenant_id))
    found = held.look(given.words, all_profiles()[GENERAL])
    if found.near:
        return Answer(headline=f"{len(found.rows)} may fit.",
                      tables=[_listed("Best first", found.rows)], output_class="data")  # fmt: skip
    return Answer(
        headline="Nothing in Finbuzz fits these words.",
        tables=[_listed(ONLY_NEAREST, found.rows[:FEW])] if found.rows else [],
        notes=[OTHER_WORDS + _only_words()], output_class="data",
    )  # fmt: skip


def _listed(title: str, found: list[dict]) -> Table:
    return Table(title=title, columns=["Name", "Kind", "What it is for"],
                 rows=[[f["name"], f["kind"], f["line"]] for f in found])  # fmt: skip


class GoalInput(Given):
    goal: str = Field(
        min_length=5, max_length=500, description="Your goal, such as: swing trade part time"
    )
    free_only: bool = Field(True, description="Only workflows that need no paid key")
    minutes: Literal["15m", "30m", "60m", "90m", "any"] = Field("any", description="Time a day")
    experience: Literal["beginner", "intermediate", "advanced"] | None = Field(
        None, description="How long you have traded, if you want it counted"
    )


@capability(
    id="gym.navigate", service=SERVICE, title="Which workflow fits my goal?",
    does="Picks a workflow of the original skills for your goal and shows what Finbuzz has for it",
    items=("skill:trading-skills-navigator",), private=True,
    example={"goal": "I want to swing trade part time with free data"},
)  # fmt: skip
def navigate(ctx: Context, given: GoalInput) -> Answer:
    from finbuzz.gym.finder import Finder
    from finbuzz.services.studio.common import in_box

    _mit(ctx)
    ctx.own("your goal")
    said = ctx.step("route", lambda: _route(given, in_box))
    held = Finder(Library(ctx.run.db, ctx.run.tenant_id))
    fits = held.look(given.goal, all_profiles()[GENERAL])
    return _routed(said, fits.rows if fits.near else [])


def _route(given: GoalInput, in_box) -> dict:
    more = ["--no-api"] if given.free_only else []
    more += ["--experience", given.experience] if given.experience else []
    files = {p: source.read(p) for p in source.audited_paths() if p.startswith("workflows/")}
    ran = runner.run(
        "trading-skills-navigator", "recommend.py",
        [f"--query={given.goal}", "--format", "json", "--time-budget", given.minutes,
         "--project-root", runner.IN, *more],
        {**files, "skills-index.yaml": source.read("skills-index.yaml")},
    )  # fmt: skip
    in_box(ran, "The navigator")
    return json.loads(ran.stdout)


NOT_YET = "not yet"


def _mit(ctx: Context) -> None:
    from finbuzz.services.studio.common import original

    original(ctx)


def _routed(said: dict, fits: list[dict]) -> Answer:
    """The original shows its start for beginners to everybody it does not understand. That is no
    fit, so it is only told."""
    match = said.get("goal_match") or {}
    understood = bool(match.get("persona"))
    chosen = said.get("primary_workflow") or match.get("workflow") if understood else None
    tables, notes = [], []
    if chosen:
        methods = _methods(chosen)
        tables.append(
            Table(title=f"Methods in “{chosen['display_name']}”",
                  columns=["Method", "Role", "Fit for India", "Done by Finbuzz"], rows=methods)
        )  # fmt: skip
        needed = [m for m in methods if m[1] == "needed"]
        done = sum(m[3] != NOT_YET for m in needed)
        headline = f"“{chosen['display_name']}” fits your goal"
        if not said.get("primary_workflow"):
            headline += f", but the original {_lacks(match)}"
        headline += f". Finbuzz has a service for {done} of its {len(needed)} needed methods today."
        if chosen["prerequisite_workflows"]:
            notes.append(f"Do this first: {', '.join(chosen['prerequisite_workflows'])}.")
        notes.append(
            "The workflow was made for the American market. The last two columns say what holds "
            "for India and what Finbuzz does itself. A service may do only a part of a method."
        )
    elif understood and (named := said.get("suggested_skills")):
        rows = [_method(n["id"], "") for n in named]
        tables.append(
            Table(title="Methods the original names for it",
                  columns=["Method", "Fit for India", "Done by Finbuzz"],
                  rows=[[m[0], *m[2:]] for m in rows])
        )  # fmt: skip
    if fits:
        tables.append(_listed("Also fits your words" if chosen else "Fits your words", fits))
    if not chosen:
        headline = (
            "No workflow fits this goal, but there is something for it below."
            if tables else "Nothing in Finbuzz fits this goal."
        )  # fmt: skip
        if not understood and (start := said.get("primary_workflow")):
            notes.append(
                f"The original navigator did not understand the goal either. To everyone it does "
                f"not understand it shows “{start['display_name']}”, its start for beginners."
            )
        name_one = "Name a way of investing or trading, such as swing trading or dividends."
        notes.append(name_one + _only_words())
    facts = [
        Fact(label="How often", value=chosen["cadence"]),
        Fact(label="Time", value=chosen["estimated_minutes"], unit="minutes"),
        Fact(label="For", value=chosen["difficulty"]),
    ] if chosen else []  # fmt: skip
    return Answer(headline=headline, facts=facts, tables=tables, notes=notes, output_class="data")


def _methods(workflow: dict) -> list[list[str]]:
    return [_method(n, "needed") for n in workflow["required_skills"]] + [
        _method(n, "optional") for n in workflow["optional_skills"]
    ]


def _method(name: str, role: str) -> list[str]:
    held = overlay(name)
    fit = FIT.get(held.fit, "") if held else ""
    return [name, role, fit, ", ".join(held.services) if held and held.services else NOT_YET]


def _lacks(match: dict) -> str:
    kinds = {m.get("kind") for m in match.get("missing_requirements", ())}
    return "needs a paid key for American data" if kinds == {"paid_api"} else "lacks a part for it"


@capability(
    id="gym.find_evidence", service=SERVICE, title="Search until it fits",
    does="Searches your notes and saved texts, checks if that answers the question, and tries "
    "other words at most twice",
    private=True, slow=True, example={"question": "How much do I risk on one trade?"},
)  # fmt: skip
def find_evidence(ctx: Context, given: evidence.EvidenceInput) -> Answer:
    return evidence.find(ctx, given)
