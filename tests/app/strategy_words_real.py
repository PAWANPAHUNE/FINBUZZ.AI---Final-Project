"""How well a real model of Groq reads the free descriptions. Run by hand and never by pytest.

    python -m tests.app.strategy_words_real --half tune --most 40

It needs the Groq key that Finbuzz itself uses, and a shell without FINBUZZ_NO_MODELS. Everything
goes through Finbuzz's own gateway, on a database of its own in /tmp that is removed at the end.
Only the public descriptions of strategy_words_free.yaml are sent, only to Groq, and never more than
`--most` requests. "tune": the prompt may be changed after looking at these. "held": it may not.
"lead": the five that the lead typed. "ten": those of the job before.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import yaml

from finbuzz.core.config import Settings
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.harness import runs
from finbuzz.harness.engine import advance
from finbuzz.models.contracts import NO_MODELS, Model, ProviderError, Reply, Request
from finbuzz.services import run as service_run

from .strategy_words_check import FORMS, FREE, HERE, differs, flat, others, outcome

TEN = {
    c["id"]: {
        "half": "ten", "words": c["words"], "market": c["market"],
        "out": "no" if "refused" in c else "rules", "rules": flat(c.get("strategy", {})),
    }
    for c in yaml.safe_load((HERE / "strategy_words.yaml").read_text(encoding="utf-8"))
}  # fmt: skip
"""The ten descriptions of the job before this one."""
MOST = 60
LONGEST_PAUSE = 900
"""Seconds. A longer one means that the day's limit is reached: the rest is for another day."""
PEOPLE = "words@example.com"


class Counted:
    """The provider, with an end to the number of requests."""

    def __init__(self, provider: object, most: int) -> None:
        self._provider, self._most = provider, most
        self.count = 0

    def call(self, request: Request, model: Model, on_text: Callable[[str], None]) -> Reply:
        if self.count >= self._most:
            raise ProviderError("setup", f"the {self._most} requests of this count are used up")
        self.count += 1
        return self._provider.call(request, model, on_text)


class Nobody:
    """No other provider takes over here: the count is about Groq."""

    def call(self, *_: object) -> Reply:
        raise ProviderError("setup", "only Groq is asked here")


def judged(id: str, case: dict, run: dict) -> tuple[str, list[str]]:
    """What the person got, and where it is not what was meant. "Wrongly accepted" is the worst:
    rules of which a part is not what the words say. "To look at" needs the eyes of a person:
    code cannot tell whether two formulas mean the same."""
    got, want = outcome(run), case["out"]
    if got == "no" or want == "no" and got == "rules":
        if got == want:
            return "right", []
        return ("wrongly refused", []) if got == "no" else (_accepted({"doubts": []}), ["a no"])
    data = run["result"]["payload"]["data"]
    if got == "rules" and want == "choice":
        return _accepted(data), ["a point was open"]
    if got == "choice" and want != "choice":
        return "a choice more than needed", [p["id"] for p in data["points"]]
    wrong = differs(case, data["strategy"]) if got == "rules" else []
    if wrong:
        return _accepted(data), wrong
    more = others(id, data) if id in FORMS else []
    if any(line == "the open points" for line in more):
        points = {p["id"] for p in data["points"]}
        missed = sorted(set(case["points"]) - points)
        return ("a point is missing" if missed else "a choice more than needed"), more
    if more:
        return "to look at: " + ("told" if _told(data) else "NOT TOLD"), more
    return "right" if got == "rules" else "right choice", []


def _told(data: dict) -> bool:
    return bool(data.get("doubts") or data.get("unused"))


def _accepted(data: dict) -> str:
    return "wrongly accepted, " + ("told" if _told(data) else "NOT TOLD")


def ask(db: Database, user: User, case: dict, models: dict, rest: Callable = time.sleep) -> dict:
    given = {"words": case["words"], "market": case.get("market", "IN")}
    run_id = service_run.start(db, user, "strategy.from_words", given, explain=False, question="")
    while True:
        advance(db, user.tenant_id, run_id, models, service_run.work, sleep=rest)
        run = runs.read(db, user, run_id)
        if run["status"] != "paused" or not run["resume_at"]:
            return run
        # Groq asked for a pause. Nothing is sent before it is over.
        pause = (run["resume_at"] - datetime.now(UTC)).total_seconds()
        if pause > LONGEST_PAUSE:
            return run
        rest(max(1.0, pause))


def count(db: Database, user: User, half: str, groq: Counted, rest: Callable = time.sleep) -> dict:
    found: Counter[str] = Counter()
    for id, case in (FREE | TEN).items():
        if half not in (case["half"], "all"):
            continue
        before, began = groq.count, time.monotonic()
        run = ask(db, user, case, {"groq": groq, "claude": Nobody()}, rest)
        if run["status"] == "paused":
            found["not asked"] += 1
            continue
        result, why = judged(id, case, run)
        found[result] += 1
        took = f"{groq.count - before} requests, {time.monotonic() - began:.0f} s"
        print(f"{case['half']:5} {id:26} {result:34} {took}", flush=True)
        if why or not result.startswith("right"):
            print(f"      {'; '.join(why) or run['reason']}", flush=True)
    return dict(found)


def main() -> int:
    from finbuzz.core.cluster import _program
    from finbuzz.core.identity import create_user
    from finbuzz.core.network import block_outside
    from finbuzz.core.setup import prepare
    from finbuzz.harness.worker import GROQ_HOST, providers

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--half", choices=["tune", "held", "lead", "ten", "all"], default="tune")
    parser.add_argument("--most", type=int, default=40)
    args = parser.parse_args()
    if not 0 < args.most <= MOST:
        parser.error(f"--most is 1 to {MOST}")
    if os.environ.get(NO_MODELS):
        print(f"Real models are locked in this shell ({NO_MODELS}), so nothing was asked.")
        return 1
    if not (real := Settings()).groq_key:
        print("There is no Groq key here, so nothing was asked.")
        return 1
    folder = Path(tempfile.mkdtemp(prefix="fb-", dir="/tmp"))
    settings = Settings(finbuzz_data_dir=folder)
    try:
        prepare(settings)
        create_user(settings.owner_url, PEOPLE, "correct horse battery staple")
        # Groq and nothing else, and the one program that ends the database.
        block_outside(hosts={GROQ_HOST}, programs={_program("pg_ctl")})
        db = Database(settings.worker_url)
        db.open()
        import psycopg

        with psycopg.connect(settings.owner_url) as conn:
            user = User(*conn.execute(
                "SELECT id, tenant_id, email, user_class FROM auth.users").fetchone())  # fmt: skip
        groq = Counted(providers(real)["groq"], args.most)
        print(count(db, user, args.half, groq), f"requests to Groq: {groq.count}, to Claude: 0")
        db.close()
    finally:
        settings.cluster.stop()
        shutil.rmtree(folder, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
