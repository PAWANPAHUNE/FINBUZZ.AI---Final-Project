"""Walks the likely services of the six jobs of the Gym on a running demo, one after another and
without a model, to see that each job could be done with what the services give today.

    PYTHONPATH=src python scripts/demo/walk_missions.py FOLDER --port 8011 [--only share-dossier]

The demo must be running (app.py) and hold the example person (seed.py). A service that asks a
model by itself is left out and said so. The exit code is 1 when a service gave no answer.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import httpx

from finbuzz.gym.missions import Mission, all_missions, fill, put
from finbuzz.services.registry import get

EMAIL = "try@finbuzz.local"
OPEN = {"queued", "running"}
LONGEST = 180
"""Seconds for one service."""


def sign_in(folder: Path, port: int) -> httpx.Client:
    home = f"http://127.0.0.1:{port}"
    client = httpx.Client(base_url=home, headers={"Origin": home}, timeout=60)
    sent = {"email": EMAIL, "password": (folder / "try.pw").read_text()}
    if client.post("/sign-in", data=sent).status_code != 303:
        raise SystemExit("the demo did not take the sign-in of its own account")
    return client


def ready(value: object, boxes: dict[str, str], came: dict[str, dict]) -> object:
    """The values to try a service with. `{name}` is a box, `$id` the run of an earlier service,
    `$id.symbols` and `$id.finished` something from its answer, `@id` the example of a service."""
    if isinstance(value, list):
        return [ready(v, boxes, came) for v in value]
    if isinstance(value, dict):
        return {k: ready(v, boxes, came) for k, v in value.items()}
    if not isinstance(value, str):
        return value
    if value.startswith("@"):
        return get(value[1:]).example["strategy"]
    if not value.startswith("$"):
        filled = put(value, boxes)
        return filled.replace(",", "") if filled.replace(",", "").isdigit() else filled
    name, _, part = value[1:].rpartition(".")
    if part == "symbols":
        return [row[0] for row in _rows(came[name]) if row[0] != "cash"]
    if part == "finished":
        return next(row[-1] for row in _rows(came[name]) if "closed" in row)
    return came[value[1:]]["id"]


def _rows(run: dict) -> list[list]:
    return run["result"]["payload"]["tables"][0]["rows"]


def do(client: httpx.Client, service: str, given: dict) -> tuple[dict, float]:
    began = time.monotonic()
    sent = client.post(f"/api/capabilities/{service}/runs", json={"given": given})
    if sent.status_code != 201:
        return {"status": "refused", "reason": sent.text[:300], "result": None}, 0
    where = f"/api/runs/{sent.json()['id']}"
    while (run := client.get(where).json())["status"] in OPEN:
        if time.monotonic() - began > LONGEST:
            client.post(f"{where}/cancel")
            return run | {"status": "too slow"}, LONGEST
        time.sleep(0.4)
    if run["status"] == "paused":
        client.post(f"{where}/cancel")
    return run, time.monotonic() - began


def walk(client: httpx.Client, mission: Mission, boxes: dict[str, str]) -> bool:
    print(f"\n{put(mission.title, boxes)}")
    came: dict[str, dict] = {}
    whole = True
    for one in mission.services:
        if one.model:
            print(f"  not tried  {one.id}: it asks a model by itself")
            continue
        run, seconds = do(client, one.id, ready(one.trial, boxes, came))
        came[one.id] = run
        payload = (run["result"] or {}).get("payload")
        good = bool(payload) or (one.may_be_empty and run["status"] == "done")
        whole = whole and good
        says = payload["headline"] if payload else run["reason"]
        mark = "answered " if payload else "no answer" if good else "FAILED   "
        print(f"  {mark}  {one.id} ({seconds:.1f} s): {says[:220]}")
    return whole


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--only", default="", help="the id of one job")
    args = parser.parse_args()
    client = sign_in(args.folder, args.port)
    shown = {m["id"]: m for m in client.get("/api/gym/missions").json()["missions"]}
    good = True
    for name, mission in all_missions().items():
        if args.only and name != args.only:
            continue
        missing = [n["what"] for n in shown[name]["needs"] if not n["there"]]
        if missing:
            print(f"\n{shown[name]['title']}\n  cannot start: {', '.join(missing)}")
            good = False
            continue
        boxes = {b["name"]: b["value"] for b in shown[name]["asks_for"]}
        fill(mission, boxes)
        good = walk(client, mission, boxes) and good
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
