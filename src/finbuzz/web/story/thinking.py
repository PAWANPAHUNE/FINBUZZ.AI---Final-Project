"""One turn of a model: what it was given, what it chose or wrote, and what that cost."""

from __future__ import annotations

from finbuzz.harness.runs import WITHHELD
from finbuzz.services.words import many
from finbuzz.web.story import places, said, titles
from finbuzz.web.story.record import Record, actions, answer, messages
from finbuzz.web.story.shape import Role, Tokens
from finbuzz.web.story.tools import role

LAST = "This is your last turn"


def of_model(rec: Record, step: dict) -> dict:
    """What a turn says about itself, apart from its place and its time."""
    return {
        "kind": "model", "model": step["name"], "paid_by": step["basis"] or None,
        "tokens": Tokens(read=step["input_tokens"], written=step["output_tokens"],
                         from_store=step["cached_tokens"]),
        **(_agents(rec, step) if places.turn(step["key"]) or rec.run["kind"] == "ask"
           else _of_service(rec, step)),
    }  # fmt: skip


def of_failure(step: dict) -> dict:
    """The words of the provider stay in the record: nobody has checked what stands in them."""
    problem = step["response"].get("problem")
    return {"kind": "model", "title": "Asked a model", "model": step["name"], "state": "failed",
            "came": titles.PROBLEMS.get(problem, "No answer came")}  # fmt: skip


def who(rec: Record, step: dict) -> Role | None:
    """The agent of a desk. Its name stands with each of its actions, and otherwise it leads."""
    found = places.turn(step["key"])
    if found is None:
        return None
    for other in rec.steps:
        is_mine = other["kind"] == "tool" and other["key"].startswith(f"{found[0]}turn:")
        if is_mine and other["key"].count(":") == found[0].count(":") + 3:
            return role(other["request"].get("agent"))
    if places.is_helpers(step["key"]):
        asked = step["key"].partition(places.HELPER)[0]
        told = next((s["response"].get("told") or {} for s in rec.steps if s["key"] == asked), {})
        return role(told.get("agent"))
    return lead(rec, found[0])


def lead(rec: Record, desk: str = "") -> Role | None:
    if desk and rec.workflow:
        step = next((s for s in rec.workflow.steps if s.id == desk[:-1]), None)
        named = step.given.get("agent") if step else None
        return role(named if isinstance(named, str) and not named.startswith("$") else None)
    return role(rec.given.get("agent")) if rec.is_gym else None


def _agents(rec: Record, step: dict) -> dict:
    wanted, wrote = actions(step), answer(step)
    data = step["response"].get("data") or {}
    thought = data.get("thought") or (step["response"].get("text") if wanted else "")
    made = {"agent": who(rec, step), "asked": _asked(rec, step),
            "why": said.short(thought) if thought and not rec.blank else None}  # fmt: skip
    if rec.blank:
        return made | {"title": "Asked a model"}
    if wanted:
        wants = said.counted([said.wants(a) for a in wanted])
        return made | {"title": "Chose what to do next", "came": f"Wants to {wants}"}
    if wrote == WITHHELD:
        return made | {"title": "Wrote an answer", "came": "It is not shown here"}
    if not wrote:
        return made | {"title": "Gave neither a step nor an answer"}
    again = any(s["id"] < step["id"] for s in rec.same_work(step) if s["key"] in rec.sent_back)
    back = ", and Finbuzz's check sent it back" if step["key"] in rec.sent_back else ""
    return made | {
        "title": "Wrote the answer again" if again else "Wrote the answer",
        "came": f"An answer of {said.words(wrote)}{back}",
    }


def _asked(rec: Record, step: dict) -> str | None:
    """What was new for the model in this call."""
    if not (held := messages(step)):
        return None
    is_last = str(held[-1].get("content") or "").startswith(LAST)
    end = ". It was told that this is its last turn" if is_last else ""
    for found, repaired in rec.sent_back.values():
        if repaired == step["key"]:
            return said.short(f"Its answer back, with what has no proof: {', '.join(found)}") + end
    given = [m for m in held[:-1] if is_last] or held
    results = 0
    while results < len(given) and given[-1 - results]["role"] == "tool":
        results += 1
    if results:
        return f"What {many(results, 'step')} brought{end}"
    begins = len(given) == 1 and not any(p["turn"] == step["key"] for p in rec.pages)
    return ("The task, with what fits it" if begins else "All that was done so far") + end


def _of_service(rec: Record, step: dict) -> dict:
    title = titles.prompt(step["prompt_name"])
    if rec.blank:
        return {"title": title}
    text = " ".join(m.get("content") or "" for m in messages(step))
    came = said.words(step["response"].get("text") or "")
    return {
        "title": title, "asked": f"A text of {said.words(text)}",
        "came": "A form with fixed fields" if step["response"].get("data") else f"A text of {came}",
    }  # fmt: skip
