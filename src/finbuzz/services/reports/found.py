"""The saved run that a report is about, read back from the database.

A report is made from the record and not from memory, so the same report can be made and checked
again later. Inside a workflow it covers the steps that are done so far.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import psycopg

from finbuzz.core.contracts import HAS_VALUE, Result, SourceRef, kind_of, strictest
from finbuzz.services.kit import CannotDo, moment
from finbuzz.services.run import for_reader
from finbuzz.services.saving import ZONES

FLOW = "flow:"
KINDS = ("service", "workflow", "ask", "gym")


@dataclass(frozen=True)
class Part:
    """One answer inside the result. `path` says where it stands."""

    title: str
    payload: dict
    path: tuple[str | int, ...]
    sources: tuple[int, ...]
    """Places in the list of sources of the result."""


@dataclass(frozen=True)
class Found:
    run: dict
    steps: list[dict]
    result: dict
    parts: tuple[Part, ...]
    scope: tuple[str, ...] = ()
    """The steps of a workflow that this covers. Empty for a finished run."""

    @property
    def sources(self) -> list[SourceRef]:
        return [SourceRef.model_validate(s) for s in self.result["sources"]]

    @property
    def day(self) -> str:
        """The day of the values as the person has it: at 4 am in India UTC is still yesterday."""
        return (
            datetime.fromisoformat(self.result["as_of"]).astimezone(ZONES["IN"]).date().isoformat()
        )

    @property
    def states(self) -> frozenset[str]:
        """Every state that a part or a step had. The result itself keeps only the worst."""
        limits = [m for s in self.steps for m in s["response"].get("limits") or []]
        held = [self.result, *(p.payload for p in self.parts), *limits]
        left = ["partial"] if self.result["payload"].get("left_out") else []
        return frozenset([*(str(h.get("status", "ok")) for h in held), *left])


def read(conn: psycopg.Connection, run_id: UUID) -> tuple[dict, list[dict]]:
    row = conn.execute("SELECT * FROM runs WHERE id = %s", (run_id,)).fetchone()
    if row is None:
        raise CannotDo("there is no such run. Its id is in the address of its page", "no_run")
    steps = conn.execute(
        "SELECT * FROM run_steps WHERE run_id = %s ORDER BY id", (run_id,)
    ).fetchall()
    return row, steps


def finished(row: dict, steps: list[dict]) -> Found:
    result = row["result"]
    if row["kind"] not in KINDS:
        raise CannotDo("this kind of run has no result for a report", "no_result")
    if row["status"] != "done" or not result:
        raise CannotDo("this run is not finished, so there is nothing to report", "no_result")
    if not result["payload"]:
        raise CannotDo("this run has no figures: they are missing, withheld or were removed",
                       "no_result")  # fmt: skip
    return Found(row, steps, result, _parts(row, steps, result))


def so_far(row: dict, steps: list[dict], scope: Iterable[str]) -> Found:
    """The named steps of a workflow that is still at work."""
    held = _flow(steps)
    scope = tuple(scope)
    wanted = tuple(n for n in scope if (held.get(n) or {}).get("answer"))
    left = [f"{n}: {held[n]['reason']}" for n in scope if n in held and n not in wanted]
    if not wanted:
        raise CannotDo("no step before this one has a result for a report", "no_result")
    answers = [held[n]["answer"] for n in wanted]
    sources = {s.model_dump_json(): s for n in wanted
               for s in map(SourceRef.model_validate, held[n]["sources"])}  # fmt: skip
    worst = max(answers, key=lambda a: HAS_VALUE.index(a.get("status", "ok")))
    days = [datetime.fromisoformat(a["as_of"]) for a in answers if a.get("as_of")]
    status, reason = worst.get("status", "ok"), worst.get("reason_code", "")
    if left and status == "ok":
        status, reason = "partial", "steps_left_out"
    made = Result(
        status=status, reason_code=reason,
        provenance_kind=kind_of(sources.values()), market=answers[0].get("market", "IN"),
        payload={"parts": [{"step": n, "title": held[n].get("title", n), **held[n]["answer"]}
                           for n in wanted],
                 "left_out": left},
        output_class=strictest(a.get("output_class", "calculation") for a in answers),
        sources=tuple(sources.values()),
        as_of=min(map(moment, days), default=row["created_at"].astimezone(UTC)),
        capability=f"workflow:{row['ref']}@1", run_id=str(row["id"]),
    )  # fmt: skip
    if row["input"].get("user_class") != "founder":
        made = for_reader(made)
    if made.payload is None:
        raise CannotDo("these figures may be seen by their owner only", "no_result")
    result = made.model_dump(mode="json")
    return Found(row, steps, result, _parts(row, steps, result), scope)


def scope(row: dict, steps: list[dict]) -> tuple[str, ...]:
    """The steps a workflow wants to show, without its reports, and those that were left out."""
    # It was checked when the run began. Here it is only read.
    workflow = row["input"]["workflow"]
    held = _flow(steps)
    over = [s["id"] for s in workflow["steps"] if s["uses"] != "report.make" and s["id"] in held]
    good = {n for n in over if held[n].get("title")}
    shown = (good & set(workflow["shows"])) or good
    # A yes that was given has nothing to show, but a step that was not done is always named.
    return tuple(n for n in over if n in shown or held[n]["status"] != "done")


def _flow(steps: list[dict]) -> dict[str, dict]:
    return {s["key"].removeprefix(FLOW): s["response"] for s in steps if s["key"].startswith(FLOW)}


def _parts(row: dict, steps: list[dict], result: dict) -> tuple[Part, ...]:
    payload = result["payload"]
    every = tuple(range(len(result["sources"])))
    if "parts" not in payload:
        title = "Your question" if row["kind"] == "ask" else row["title"]
        return (Part(title, payload, ("payload",), every),)
    held = _flow(steps)
    place = {SourceRef.model_validate(s).model_dump_json(): n
             for n, s in enumerate(result["sources"])}  # fmt: skip
    made = []
    for n, part in enumerate(payload["parts"]):
        own = (held.get(part.get("step", "")) or {}).get("sources", [])
        used = {place.get(SourceRef.model_validate(s).model_dump_json()) for s in own}
        exact = tuple(sorted(u for u in used if u is not None))
        made.append(Part(part["title"], part, ("payload", "parts", n), exact or every))
    return tuple(made)
