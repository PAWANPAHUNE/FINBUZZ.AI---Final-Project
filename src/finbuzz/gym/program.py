"""On trial: one program that calls many services, so that their results need not pass the model.

The program runs in the closed box and cannot reach Finbuzz. Its `use` looks into a file of results.
When one is missing, the program writes down what it wants and ends; the desk does that action with
the agent's own rights, adds the result, and starts the program again from the top.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from pydantic import BaseModel, ConfigDict, Field

from finbuzz import sandbox

ROUNDS = 6
MOST_USES = 24
MOST_CODE = 4000
MOST_OUT = 3000
_WANTED, _HELD = "wanted.json", "held.json"
_START = '''\
import json, sys
_held = json.load(open(sys.argv[1]))
_wanted = []
class _Later(Exception): pass
def use(name, **values):
    key = json.dumps([name, values], sort_keys=True)
    if key in _held:
        got = _held[key]
        if "error" in got: raise RuntimeError(got["error"])
        return got["facts"]
    _wanted.append([name, values])
    raise _Later()
def use_all(calls):
    """Several at once: a list of (name, values)."""
    out, later = [], False
    for name, values in calls:
        try: out.append(use(name, **values))
        except _Later: later = True
    if later: raise _Later()
    return out
try:
    exec(compile(open(sys.argv[2]).read(), "program", "exec"), {"use": use, "use_all": use_all})
except _Later:
    json.dump(_wanted, open("wanted.json", "w"))
'''


class Program(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(
        max_length=MOST_CODE,
        description="Python. use(name, **values) gives one dict, such as "
        "{'Monthly payment': 43391.16}, with the figures as numbers. "
        "use_all([(name, {..}), ..]) gives several. Print only what you need",
    )


def run(code: str, one: Callable[[int, str, dict], dict]) -> dict:
    """`one(number, name, values)` does an action and returns {"facts": ..} or {"error": ..}."""
    held: dict[str, dict] = {}
    for _ in range(ROUNDS):
        ran = sandbox.run(
            _START, [f"{sandbox.IN}/{_HELD}", f"{sandbox.IN}/program.py"],
            {_HELD: json.dumps(held).encode(), "program.py": code.encode()}, timeout=20,
        )  # fmt: skip
        if not ran.ok:
            # Only the last line. The ones above it name folders of this Mac.
            why = ran.stderr.strip().rsplit("\n", 1)[-1][-300:]
            return {"error": f"the program stopped. {why or ran.reason}"}
        if _WANTED not in ran.files:
            return {"printed": ran.stdout[:MOST_OUT], "uses": len(held)}
        for name, values in _wanted(ran.files[_WANTED]):
            if len(held) >= MOST_USES:
                return {"error": f"at most {MOST_USES} services in one program"}
            key = json.dumps([name, values], sort_keys=True)
            held.setdefault(key, one(len(held), name, values))
    return {"error": f"the program asked again more than {ROUNDS} times. Use use_all"}


def _wanted(content: bytes) -> list[tuple[str, dict]]:
    """Written inside the box, so it is checked like any other text from there."""
    try:
        asked = json.loads(content)
        return [(str(n)[:80], v) for n, v in asked if isinstance(v, dict)][:MOST_USES]
    except (ValueError, TypeError):
        return []
