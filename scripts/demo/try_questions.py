"""Asks the everyday questions with real models, and says which answers are right.

    python scripts/demo/try_questions.py FOLDER --port 8011 --how ask --most-calls 80 m01 m05 h07
    python scripts/demo/try_questions.py FOLDER --how gym --engine claude m30

The questions and what a right answer must hold are in tests/app/everyday.yaml. It talks to a
running Finbuzz, such as the one of `app.py`, and stops before it goes over --most-calls. A machine
only looks for the figures, so read each answer: they are kept in FOLDER/tries.json.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import yaml
from seed import OPEN, Finbuzz

QUESTIONS = Path(__file__).resolve().parents[2] / "tests" / "app" / "everyday.yaml"
WAIT_SECONDS = 600
MOST_OF_ONE = 8
"""A question takes at most so many model calls."""


def begin(app: Finbuzz, question: str, how: str, engine: str, effort: str) -> str:
    if how != "gym":
        given = {"question": question, "deep": engine == "claude", "plain": how == "plain"}
        reply = app.http.post("/api/runs", json=given)
    else:
        given = {"task": question, "engine": engine, "effort": effort}
        reply = app.http.post("/api/capabilities/gym.task/runs", json={"given": given})
    reply.raise_for_status()
    return reply.json()["id"]


def wait(app: Finbuzz, run_id: str) -> dict:
    until = time.monotonic() + WAIT_SECONDS
    while (run := app.http.get(f"/api/runs/{run_id}").json())["status"] in OPEN:
        if time.monotonic() > until:
            app.http.post(f"/api/runs/{run_id}/cancel")
            break
        time.sleep(1)
    return run


def said(run: dict) -> str:
    """Everything the person sees: the text, the facts and the notes."""
    payload = (run.get("result") or {}).get("payload") or {}
    return json.dumps(payload, ensure_ascii=False) if payload else run.get("reason") or ""


def lacks(one: dict, text: str) -> list[str]:
    """Which wanted texts and figures are not there. For an honest no: nothing is looked for."""
    numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d)", "", text))]
    missing = [w for w in one.get("want") or [] if w.lower() not in text.lower()]
    return missing + [
        str(about["value"]) for about in one.get("want_about") or []
        if not any(abs(n - about["value"]) <= about["within"] + 1e-9 for n in numbers)
    ]  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("ids", nargs="*", help="questions by id; without: a third of all")
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--how", choices=("ask", "plain", "gym"), default="ask",
                        help="plain: only explain or calculate, without the services")  # fmt: skip
    parser.add_argument("--engine", choices=("auto", "groq", "claude"), default="auto")
    parser.add_argument("--effort", choices=("quick", "normal", "deep"), default="normal")
    parser.add_argument("--most-calls", type=int, default=80)
    parser.add_argument("--pause", type=float, default=8, help="seconds between two questions")
    args = parser.parse_args()
    held = {q["id"]: q for q in yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))}
    app, calls, kept = Finbuzz(args.folder, args.port), 0, args.folder / "tries.json"
    done = json.loads(kept.read_text()) if kept.exists() else []
    for name in args.ids or list(held)[::3]:
        if calls + MOST_OF_ONE > args.most_calls:
            print("stopped: the next question could go over --most-calls")
            break
        one = held[name]
        run = wait(app, begin(app, one["ask"], args.how, args.engine, args.effort))
        used = [s["name"] for s in run["steps"] if s["kind"] == "model"]
        calls += len(used)
        missing = lacks(one, said(run))
        mark = "LOOK" if one["by"] == "none" else "lacks " + ", ".join(missing) if missing else "ok"
        print(f"{name} {run['status']} {len(used)} calls {sorted(set(used))} {mark} | {one['ask']}")
        done.append({"id": name, "how": args.how, "ask": one["ask"], "status": run["status"],
                     "models": used, "lacks": missing, "said": said(run)})  # fmt: skip
        kept.write_text(json.dumps(done, ensure_ascii=False, indent=1))
        time.sleep(args.pause)
    print(calls, "model calls")
    return 0


if __name__ == "__main__":
    sys.exit(main())
