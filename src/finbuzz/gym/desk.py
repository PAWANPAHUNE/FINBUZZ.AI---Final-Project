"""The one place where an agent can do anything. Both engines come here for every action.

The desk checks the agent's rights, asks you before a change, keeps what may not leave this
computer, and saves each action under its place in the run. A run that goes on reads them back.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Sequence
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from finbuzz.agents.profiles import Profile
from finbuzz.data.contracts import Data, DataGap, NotSent
from finbuzz.gym import program, results
from finbuzz.gym.budget import NO_PROGRESS, Meter, Metered, NoRoom, Room, all_calls
from finbuzz.gym.finder import Finder
from finbuzz.gym.powers import Powers, Refused
from finbuzz.harness import approvals
from finbuzz.harness.engine import Cancelled, Run
from finbuzz.harness.tools import CalculateInput, calculate
from finbuzz.memory import capsule
from finbuzz.memory.records import tokens
from finbuzz.models.contracts import Paused, Tool
from finbuzz.services.kit import (
    BY_RIGHTS,
    Answer,
    CannotDo,
    Capability,
    Context,
    Fact,
    Limits,
    as_now,
    digest,
    plain,
)
from finbuzz.services.registry import get
from finbuzz.services.run import reason_for

log = logging.getLogger("finbuzz")
MOST_ACTIONS = 4
MOST_DEEP = 20
"""Lists in lists. No service asks for more than a few."""
"""In one turn. More would be a plan nobody has looked at."""
_NO = "there is no such service or method for you. Use find to see what there is"
NOT_CLOSE = "none of these is close to your words. If none does the work, say that Finbuzz cannot"
CLOSED_SINCE = (
    "This task had read a file that you have closed since, so no model is asked any more. Start it "
    "again if you want an answer without the model seeing that file"
)
_KEPT = "It could not be done. The reason holds data that may not leave this computer"


class _Asked(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Find(_Asked):
    words: str = Field(max_length=200, description="What you need, in plain words")


class Open(_Asked):
    name: str = Field(max_length=80, description="A name from find, or a result such as r3")
    page: int = Field(1, ge=1, le=500, description="Next pages of a long text or table")


class Use(_Asked):
    name: str = Field(max_length=80, description="The name of a service from find")
    values: dict[str, Any] = Field(description="Its input fields. open shows them")


class Decide(_Asked):
    what: str = Field(max_length=300, description="The decision")
    why: str = Field(max_length=300, description="The reason")


class Ask(_Asked):
    task: str = Field(max_length=1500, description="Everything it must know. It sees nothing else")
    agent: str = Field(
        "", max_length=60, description="A specialist's id. Empty: the best one is picked"
    )


class Refusal(Exception):
    """The agent may not do this, or you said no."""


class Desk:
    def __init__(
        self, run: Run, data: Data, profile: Profile, room: Room, finder: Finder, *,
        task: str, prefix: str = "", named: str = "", powers: Powers | None = None,
        most_told: int = 900, programs: bool = False,
        help_with: Callable[[Desk, str, Ask], dict] | None = None,
    ) -> None:  # fmt: skip
        """`prefix` keeps the steps of several desks in one run apart, `named` their results."""
        self.run, self.data, self.profile, self.room = run, data, profile, room
        self.finder, self.prefix, self.named, self.most_told = finder, prefix, named, most_told
        self.task, self._programs = task, programs
        self.notes: list[str] = []
        """Goals and limits that you set yourself. Figures in them count as given by you."""
        self.from_notes = ""
        """All your notes that fit, as the model reads them."""
        self.limits: tuple[str, ...] = ()
        self.files: tuple[dict, ...] = ()
        self.last_step: dict = {}
        self.powers = powers or Powers(typed=task)
        self.results: dict[str, dict] = {}
        self.said: dict[tuple[int, int], dict] = {}
        """Every action by turn and place: tool, arguments, and what it told the model."""
        self.meter = Meter()
        self.ended = ""
        """Why the work was cut short, in words."""
        self._help_with, self._helped = help_with, 0
        self._lock = threading.Lock()
        self._seen: set[str] = set()
        self._idle, self._turn = 0, 0
        self._news, self._action = False, ""

    # What the model is offered

    @property
    def tools(self) -> tuple[Tool, ...]:
        offered = [
            ("find", "Finds services and methods by plain words. At most eight.", Find),
            ("open", "Shows a service's input fields, a method's text, or more of a result.", Open),
            ("use", "Runs a service. A field may hold a slot such as {{r3.2}}.", Use),
            ("calculate", "Exact arithmetic. Never work a number out yourself.", CalculateInput),
            ("decide", "Notes a decision and its reason for later steps.", Decide),
        ]
        if self._help_with and self.room.helpers:
            offered.append(
                ("helper", "Gives a separate part of the task to a specialist agent.", Ask)
            )
        if self._programs:
            offered.append(
                ("program", "Runs one Python program that uses many services.", program.Program)
            )
        # Every engine sends its actions to `do`, so nothing is ever run from here.
        return tuple(Tool(name=n, does=d, takes=t, run=_never) for n, d, t in offered)

    def next_turn(self) -> tuple[int, bool]:
        """The number of the next model call, and whether it has to be the last one."""
        if not self.ended:
            self.ended = self.meter.spent(self.room) or (
                f"{NO_PROGRESS} steps without anything new" if self._idle >= NO_PROGRESS else ""
            )
        self.meter.calls += 1
        if self.meter.calls >= self.room.calls and not self.ended:
            self.ended = all_calls(self.room)
        return self.meter.calls, bool(self.ended)

    def used_up(self) -> bool:
        """True when not even one more model call fits."""
        why = self.meter.spent(self.room)
        self.ended = self.ended or why
        return bool(why)

    # Files

    def read_files(self) -> list[dict]:
        """The files of which a model saw something in this run, here or in a helper."""
        return [
            source for step in self.run.steps if step["kind"] == "tool"
            for source in step["response"].get("read", ())
        ]  # fmt: skip

    def still_open(self) -> None:
        """The whole conversation goes to the model each time. Its owner may have closed a file
        since it was read, so this is asked before every call."""
        now = as_now(self.run.db, self.run.tenant_id, self.read_files())
        if not all(s.rights.ai_process for s in now):
            raise CannotDo(CLOSED_SINCE, "gym:file_closed")

    # Doing

    def do(self, turn: int, place: int, tool: str, arguments: str | dict) -> dict:
        """One action. What comes back is what the model is told. It raises only to stop the run."""
        with self._lock:
            if turn != self._turn:
                self._turn, self._idle, self._news = turn, self._idle + 1, False
            key = self._action = f"{self.prefix}turn:{turn}:do:{place}"
            asked = {"agent": self.profile.id, "arguments": arguments}
            saved = self.run.note(
                key, "tool", tool, asked, lambda: self._act(key, turn, place, tool, arguments)
            )  # fmt: skip
            self.meter.add_inside(self.run.steps, key)
            self._remember(turn, place, tool, arguments, saved["response"])
            return saved["response"]["told"]

    def _remember(
        self, turn: int, place: int, tool: str, arguments: str | dict, saved: dict
    ) -> None:
        for kept in saved.get("results", ()):
            self.results[kept["ref"]] = kept
        self._take_back(saved)
        self._helped += tool == "helper" and "error" not in saved["told"]
        mark = f"{tool} {arguments if isinstance(arguments, str) else json.dumps(arguments)}"
        if "error" not in saved["told"] and mark not in self._seen and not self._news:
            self._news, self._idle = True, 0
        self._seen.add(mark)
        self.said[turn, place] = {"tool": tool, "arguments": arguments, **saved}

    def _act(self, *action: object) -> dict:
        # Also a failed action may have read something, so what it took is saved with every one.
        return self._with_powers(self._do(*action))

    def _with_powers(self, did: dict) -> dict:
        return {**did, "powers": sorted(self.powers.held), "quiet": self.powers.quiet}

    def _take_back(self, saved: dict) -> None:
        self.powers.held |= set(saved["powers"])
        self.powers.quiet |= saved.get("quiet", False)

    def _do(self, key: str, turn: int, place: int, tool: str, arguments: str | dict) -> dict:
        held = next((t for t in self.tools if t.name == tool), None)
        if held is None:
            names = ", ".join(t.name for t in self.tools)
            return _error(f"there is no tool called {tool[:40]}. You have {names}")
        if place >= MOST_ACTIONS:
            return _error(f"at most {MOST_ACTIONS} actions in one turn")
        try:
            given = held.takes.model_validate(_read(arguments))
        except ValidationError as error:
            wrong = [
                f"{'.'.join(map(str, e['loc'])) or 'input'}: {e['msg']}" for e in error.errors()
            ]
            return _error("; ".join(wrong[:5]))
        except TooDeep:
            return _error("the values are nested too deeply")
        except ValueError:
            return _error("the values were not valid JSON")
        ref = f"{self.named}r{turn}" + ("" if not place else "abcdefgh"[place])
        try:
            return getattr(self, f"_{tool}")(key, ref, given)
        except Refusal as no:
            return _error(str(no))

    def _find(self, key: str, ref: str, given: Find) -> dict:
        found = self.finder.look(given.words, self.profile)
        if not found.rows:
            return {"told": {"error": "nothing fits these words"}}
        about = {} if found.near else {"note": NOT_CLOSE}
        return {"told": {"found": found.rows, **about}, "why": found.why}

    def _open(self, key: str, ref: str, given: Open) -> dict:
        if given.name in self.results and not self.results[given.name].get("quiet"):
            return {"told": self._short(results.page_of(self.results[given.name], given.page))}
        return {"told": self.finder.open(given.name, given.page, self.profile, self.most_told)}

    def _decide(self, key: str, ref: str, given: Decide) -> dict:
        if not self.prefix:
            capsule.keep(self.run, decisions=[capsule.Decision(what=given.what, why=given.why)])
        return {"told": {"noted": True}}

    def _calculate(self, key: str, ref: str, given: CalculateInput) -> dict:
        filled, used = results.fill(given.expression, self._value)
        if not used:
            return {"told": calculate(given)}
        ctx, shut = self._context(key, used)
        done = calculate(CalculateInput.model_construct(expression=str(filled)))
        if "error" in done and not shut:
            return _error("not a sum I can do with these slots")
        # A closed sum always answers the same. A model could otherwise ask "is it above 1,500?".
        value = "could not be worked out" if "error" in done else float(done["result"])
        found = Answer(
            headline="Calculated.", facts=[Fact(label="Result", value=value)],
            sources=list(ctx.sources.values()),
        )  # fmt: skip
        did = self._keep(ref, "calculate", "Calculation", ctx, found, shut)
        return did | ({"left": f"Calculation: {done['error']}"} if "error" in done else {})

    def _helper(self, key: str, ref: str, given: Ask) -> dict:
        if self._helped >= self.room.helpers:
            return _error(f"all {self.room.helpers} helpers are used")
        return self._help_with(self, key, given)

    def _program(self, key: str, ref: str, given: program.Program) -> dict:
        kept: list[dict] = []

        def one(number: int, name: str, values: dict) -> dict:
            inner = f"{key}:use:{number}"
            asked = {"agent": self.profile.id, "arguments": {"name": name, "values": values}}
            did = self.run.note(
                inner, "tool", "use", asked, lambda: self._inside(inner, f"{ref}.r{number}", asked)
            )["response"]  # fmt: skip
            self._take_back(did)
            kept.extend(did.get("results", ()))
            if did.get("shut"):
                # What a program prints goes to the model, so it is not even told if it worked.
                return {"error": "these figures may not leave this computer"}
            if "error" in did["told"]:
                return {"error": did["told"]["error"]}
            [made] = did["results"]
            return {"facts": {f["label"]: f["value"] for f in made["answer"]["facts"]}}

        found = program.run(given.code, one)
        return {"told": found, "results": kept}

    def _inside(self, key: str, ref: str, asked: dict) -> dict:
        given = Use.model_validate(asked["arguments"])
        held = get(given.name)
        if held is not None and held.writes:
            did = _error("a program cannot change records")
        else:
            try:
                did = self._use(key, ref, given)
            except Refusal as no:
                did = _error(str(no))
        if did.get("shut"):
            did = {**did, "results": [{**k, "quiet": True} for k in did.get("results", ())]}
        return self._with_powers(did)

    def _use(self, key: str, ref: str, given: Use) -> dict:
        held = get(given.name)
        if held is None or not self.profile.may_use(held):
            return _error(_NO)
        # A box left empty on a page is not sent either. Models write "" for it.
        filled = {k: v for k, v in given.values.items() if v != ""}
        values, used = results.fill(filled, self._value)
        ctx, shut = self._context(key, used)
        failed = True
        try:
            self.powers.before(held.id, held.private)
            if held.writes:
                if held.not_for_a_model and (why := held.not_for_a_model(values)):
                    raise CannotDo(why)
                if read := self.read_files():
                    # What a model writes may rest on all that it has read.
                    ctx.put_in(read, [])
                values = ctx.complete(held, values)
                self._ask_person(key, ctx, held, values, shut)
            self.run.progress(held.title)
            found = ctx.finish(held, values)
            self.powers.after(found)
            failed = False
        except (Paused, Cancelled, Refusal, psycopg.Error):
            raise
        except (DataGap, CannotDo) as problem:
            did = self._gap(ctx, held, problem, shut)
            # What a source does not have says nothing about a figure, unless one was put in.
            failed = shut or isinstance(problem, CannotDo)
            if problem.reason_code == BY_RIGHTS:
                failed, did["told"] = False, {"error": problem.reason}
        except Exception:
            log.exception("%s failed in a Gym run", held.id)
            did = _error("it failed inside Finbuzz. Go on without it") | {"left": held.title}
        else:
            did = self._keep(ref, held.id, held.title, ctx, found, shut, _about(held, given))
        if shut or not ctx.may("ai_process"):
            return self._closed(did, failed)
        return {**did, "read": ctx.files_read()}

    def _closed(self, did: dict, failed: bool) -> dict:
        """One refusal of a closed figure is told. From then on yes and no look the same."""
        if self.powers.quiet:
            told = {"about": results.KEPT}
            kept = [{**k, "told": told, "quiet": True} for k in did.get("results", ())]
            did = {**did, "told": told, "results": kept, "hushed": True}
        self.powers.quiet |= failed
        return {**did, "shut": True}

    # Inside

    def _context(self, key: str, used: list[tuple[str, int]]) -> tuple[Context, bool]:
        """A new record of sources, and whether a closed figure was put in. What stands in a slot
        brings its rights and limits along."""
        run = Metered(self.run, self.meter, self.room, self._action)
        ctx = Context(
            run, self.powers.watch(self.data), prefix=f"{key}:", typed=self.powers.typed
        )  # fmt: skip
        put_in = [self.results[ref] for ref in dict.fromkeys(ref for ref, _ in used)]
        for kept in put_in:
            ctx.put_in(kept["sources"], kept["limits"])
        return ctx, not all(kept["open"] for kept in put_in)

    def _value(self, ref: str, number: int) -> object:
        kept = self.results.get(ref)
        hidden = kept is None or kept.get("quiet")
        if hidden or number >= len(kept["answer"]["facts"]):
            raise Refusal(f"there is no slot {ref}.{number}")
        if number >= kept.get("own_facts", number + 1):
            raise Refusal(f"the slot {ref}.{number} is only for your answer")
        return kept["answer"]["facts"][number]["value"]

    def _keep(
        self, ref: str, name: str, title: str, ctx: Context, found: Answer, shut: bool,
        about: Sequence[str] = (),
    ) -> dict:  # fmt: skip
        open_ = ctx.may("ai_process") and not shut
        own = len(found.facts)
        if not open_ and name != "calculate":
            found = found.model_copy(update={"facts": [*found.facts, *results.in_words(found)]})
        kept = {
            "ref": ref, "uses": name, "title": title, "open": open_, "about": list(about),
            "answer": plain(found.model_dump(mode="json", exclude={"sources"})),
            "sources": [s.model_dump(mode="json") for s in found.sources],
            "limits": [Limits.of(found).saved()], "own_facts": own,
        }  # fmt: skip
        told = self._short(results.for_model(ref, title, found, open_))
        return {"told": told, "results": [{**kept, "told": told}]}

    def _gap(self, ctx: Context, held: Capability, problem: DataGap | CannotDo, shut: bool) -> dict:
        """You read the whole reason. A model reads it only when nothing in it can be private."""
        user_class = self.run.row["input"]["user_class"]
        heard = bool(ctx.sources) or not ctx._tracked.was_asked
        said = isinstance(problem, CannotDo) and heard and ctx.may("ai_process") and not shut
        # What Powers and the budget refuse is a fixed sentence.
        told = problem.reason if said or isinstance(problem, (Refused, NoRoom, NotSent)) else _KEPT
        left = f"{held.title}: {reason_for(ctx, user_class, problem.reason)}"
        code = f"{problem.status}, {problem.reason_code}"
        return {"told": {"error": told, **({} if shut else {"code": code})}, "left": left}

    @property
    def helped(self) -> int:
        return self._helped

    def _ask_person(
        self, key: str, ctx: Context, held: Capability, given: dict, shut: bool
    ) -> None:
        """Returns only with a person's yes to exactly these values, for exactly this action."""
        says = f"{self.profile.name} wants to use “{held.title}”: {held.does}. Go on?"
        if "outside" in self.powers.held:
            says += " It has read text from outside in this task, so look at the values with care."
        if shut:
            says += " It holds a figure that no model may see, so no model will read what is saved."
        elif ctx.from_files and held.kept_closed_by:
            says += " It may hold something from a file of yours, so no model will read it later."
        elif ctx.from_files and not held.keeps_rights:
            says += (
                " It may hold something from a file of yours. A model may read what is saved, also "
                "when you close the file later."
            )
        user_class = self.run.row["input"]["user_class"]
        if reason_for(ctx, user_class, str(given)) != str(given):
            raise Refusal("the question to the user would show data that only its owner may see")
        action = f"{held.id} in gym:{self.run.id}:{key}"

        def request() -> dict:
            with self.run.db.space(self.run.tenant_id) as conn:
                # After a crash right here the question is already asked. Not twice.
                old = conn.execute(
                    "SELECT id FROM approvals WHERE run_id = %s AND action = %s AND given = %s",
                    (self.run.id, action, Jsonb(plain(given))),
                ).fetchone()
                made = old["id"] if old else approvals.request(
                    conn, self.run.tenant_id, action, says, plain(given), self.run.id
                )  # fmt: skip
            return {"id": str(made)}

        asked = UUID(
            self.run.note(f"{key}:ask", "check", "asked you", {}, request)["response"]["id"]
        )
        with self.run.db.space(self.run.tenant_id) as conn:
            now = approvals.state(conn, asked)
            if now == "approved":
                approvals.use(conn, asked, action, plain(given))
        if now == "waiting":
            raise Paused("approval", "Finbuzz waits for your yes or no", None)
        if now in ("approved", "used"):
            if not self.prefix:
                given_yes = capsule.Approval(
                    id=str(asked), says=f"{held.title}", given_hash=digest(plain(given))
                )
                capsule.keep(self.run, approvals=[given_yes])
        else:
            raise Refusal("the user said no" if now == "refused" else "the question got too old")

    def _short(self, told: dict) -> dict:
        """Cuts rows, never the middle of a figure, until it fits the room for one result."""
        while tokens(json.dumps(told, ensure_ascii=False)) > self.most_told:
            longest = max(told.get("tables", []), key=lambda t: len(t.get("rows", ())), default={})
            if (rows := longest.get("rows")) and len(rows) > 1:
                cut = len(rows) - len(rows) // 2
                more = longest.get("more_rows", 0) + cut
                new = {**longest, "rows": rows[: len(rows) // 2], "more_rows": more}
                tables = [new if t is longest else t for t in told["tables"]]
                told = {**told, "tables": tables}
            elif len(told.get("tables", [])) > 1 or "notes" in told:
                told = {k: v for k, v in told.items() if k != "notes"} | (
                    {"tables": told["tables"][:-1]} if len(told.get("tables", [])) > 1 else {}
                )
            else:
                break
        return told


def _never(_: object) -> dict:
    raise RuntimeError("an engine must send its actions to the desk")


def _about(held: Capability, given: Use) -> list[str]:
    """The one share a service was asked for, in the model's own words."""
    symbol = given.values.get("symbol") if "symbol" in held.takes.model_fields else None
    named = isinstance(symbol, str) and symbol.strip() and not results.SLOT.search(symbol)
    return [symbol.strip().upper()] if named else []


def _error(why: str) -> dict:
    return {"told": {"error": why}}


class TooDeep(ValueError):
    """Lists in lists without end would stop the run, not only this action."""


def _read(arguments: str | dict) -> dict:
    try:
        found = json.loads(arguments or "{}") if isinstance(arguments, str) else arguments
        if isinstance(found, dict) and isinstance(values := found.get("values"), str):
            # Some models put JSON inside JSON.
            found = {**found, "values": json.loads(values or "{}")}
    except RecursionError:
        raise TooDeep from None
    if _is_deep(found):
        raise TooDeep
    if not isinstance(found, dict):
        raise ValueError
    return found


def _is_deep(found: object) -> bool:
    level = [found]
    for _ in range(MOST_DEEP):
        level = [
            inner for one in level if isinstance(one, dict | list)
            for inner in (one.values() if isinstance(one, dict) else one)
        ]  # fmt: skip
        if not level:
            return False
    return True
