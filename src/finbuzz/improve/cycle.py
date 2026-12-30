# Copyright 2026 Google LLC
# Copyright 2026 Finbuzz
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# Changed by Finbuzz: a small port of harness2/core/recursion.py, ledger.py and library.py from
# github.com/google-research/harness2 at commit 6868817518876de8fd170c6a8354daca273b6191. One round
# (k = 1). The choice between candidates is made by code from labels, not by a judging model, and a
# gate with unseen cases was added.
"""One improvement cycle: task A, its lesson, then task B with that lesson.

For each task: read with the current instructions, let Claude propose two changes and combine them,
read with each, choose the best by code, then test it against the old one on unseen cases.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from psycopg.types.json import Jsonb

from finbuzz.evals import cases, marks
from finbuzz.harness import extract
from finbuzz.harness.engine import Run
from finbuzz.improve import gate, proposals
from finbuzz.improve.changes import DOMAIN
from finbuzz.models import prompts
from finbuzz.models.catalog import GPT_SMALL
from finbuzz.models.contracts import Request
from finbuzz.models.prompts import Prompt

# Order matters: the second task gets the lesson of the first.
TASKS = ("results", "orders")
ATTEMPTS = 2
MOST_LESSONS = 5
OVERTAKEN = "The instructions were changed while this cycle ran, so its result is not used"
TRIES_PER_TASK, PROPOSALS_PER_TASK = 4, 3
NAMES = {
    "base": "CURRENT INSTRUCTIONS", "inv": "PROPOSAL A", "dom": "PROPOSAL B",
    "compose": "COMBINED",
}  # fmt: skip


@dataclass(frozen=True)
class Candidate:
    name: str
    text: str
    lessons: tuple[str, ...] = ()
    """Ids of the earlier lessons that it used."""
    why: str = ""


@dataclass
class Ledger:
    """Counts the work, so a repeated or skipped stage cannot pass unnoticed."""

    tries: list[str] = field(default_factory=list)
    proposals: list[str] = field(default_factory=list)

    def check(self) -> dict:
        got = (len(set(self.tries)), len(set(self.proposals)))
        if got != (TRIES_PER_TASK, PROPOSALS_PER_TASK):
            raise AssertionError(f"the cycle did {got} tries and proposals")
        return {"tries": got[0], "proposals": got[1]}


def work(run: Run) -> None:
    run.update(result={"tasks": [_task(run, name) for name in TASKS]})


def _task(run: Run, name: str) -> dict:
    form = extract.FORMS[name]
    # Saved first: after a stop, the text in use or the library may have changed already.
    start = run.note(f"{name}:start", "check", "starting point", {}, lambda: _start(run, form))[
        "response"
    ]
    learn = cases.load(name, "learn")
    ledger = Ledger()
    base = Candidate("base", start["instructions"])
    tried = {"base": (base, _try(run, f"{name}:base", form, base, learn, ledger))}
    for kind in ("inv", "dom"):
        made = _propose(run, name, kind, form, learn, tried, start["lessons"], ledger)
        tried[kind] = (made, _try(run, f"{name}:{kind}", form, made, learn, ledger))
    made = _propose(run, name, "compose", form, learn, tried, start["lessons"], ledger)
    tried["compose"] = (made, _try(run, f"{name}:compose", form, made, learn, ledger))

    counted = ledger.check()
    best = _best(tried)
    decision, unseen = _test(run, name, form, base, best)
    _lesson(run, name, form, learn, tried, best, decision)
    change, decision = _record(run, name, form, base, best, decision, unseen)
    return {
        "task": name, "means": form.means, "kept": decision.kept, "why": decision.why,
        "chosen": best.name, "ledger": counted, "unseen": unseen,
        "learning": {k: round(t.score, 4) for k, (_, (t, _)) in tried.items()},
        "lessons_used": list(best.lessons), "change": change,
    }  # fmt: skip


def _start(run: Run, form: extract.Form) -> dict:
    with run.db.space(run.tenant_id) as conn:
        held = conn.execute(
            "SELECT id, cue, lesson, evidence, harness FROM lessons WHERE domain = %s "
            "ORDER BY at DESC LIMIT %s",
            (DOMAIN, MOST_LESSONS),
        ).fetchall()
    return {
        "instructions": run.prompt(form.prompt_name).text,
        "lessons": [{**x, "id": str(x["id"])} for x in held],
    }


def _try(
    run: Run, key: str, form: extract.Form, made: Candidate, held: list[dict], ledger: Ledger
) -> tuple[gate.Try, list]:
    run.progress(f"{form.means}: reading with {NAMES[made.name].lower()}")
    ledger.tries.append(key)
    return _read(run, f"{key}:try", form, made, held)


def _read(
    run: Run, key: str, form: extract.Form, made: Candidate, held: list[dict]
) -> tuple[gate.Try, list]:
    prompt = Prompt(form.prompt_name, prompts.digest(made.text), made.text)
    found = extract.read(run, key, form, [c["text"] for c in held], prompt, GPT_SMALL.id)
    got = {c["id"]: marks.fields(c["answer"], a) for c, a in zip(held, found.answers, strict=True)}
    return gate.Try(
        right=sum(m.right for m in got.values()), of=sum(m.of for m in got.values()),
        tokens=found.tokens, perfect=frozenset(k for k, m in got.items() if not m.wrong),
    ), found.answers  # fmt: skip


def _propose(
    run: Run, name: str, kind: str, form: extract.Form, learn: list[dict], tried: dict,
    lessons: list[dict], ledger: Ledger,
) -> Candidate:  # fmt: skip
    """An unusable proposal gets one more chance, then the current text is used in its place."""
    run.progress(f"{form.means}: Claude is writing {NAMES[kind].lower()}")
    ledger.proposals.append(kind)
    asked = proposals.evidence(
        form.item.model_json_schema()["properties"], [c["text"] for c in learn],
        [(NAMES[k], c.text, answers) for k, (c, (_, answers)) in tried.items()
         if kind == "compose" or k == "base"],
        lessons,
    )  # fmt: skip
    refused = ""
    for attempt in range(ATTEMPTS):
        step = run.model_or_none(
            f"{name}:{kind}:propose:{attempt}",
            Request(
                task_class="improve", system=proposals.SYSTEM[kind], answer=proposals.Proposal,
                messages=[{"role": "user", "content": asked + refused}], effort="medium",
                background=True,
            ),
        )  # fmt: skip
        try:
            if step is None:
                raise ValueError("the reply did not fit the form")
            given = proposals.Proposal.model_validate(step["response"]["data"])
            text = proposals.accept(given.files, [c["answer"]["company"] for c in learn])
        except ValueError as error:
            refused = f"\n\n# YOUR LAST REPLY WAS REFUSED\n{error}. Fix this and reply again."
            continue
        used = [
            x["id"] for n, x in enumerate(lessons, 1) if f"L{n}" in given.lessons_used
        ]  # fmt: skip
        if kind == "compose":
            used += [i for k in ("inv", "dom") for i in tried[k][0].lessons if i not in used]
        why = f"{given.diagnosis}\n\nExpected: {given.expects}"
        return Candidate(kind, text, tuple(used), why)
    return Candidate(kind, tried["base"][0].text, (), "No usable proposal")


def _best(tried: dict) -> Candidate:
    """By marks from code. The current text stays unless something beats it."""
    base = tried["base"][1][0]
    better = [
        (t.right, -t.tokens, c) for c, (t, _) in tried.values()
        if c.text != tried["base"][0].text and gate.promising(base, t)
    ]  # fmt: skip
    return max(better, key=lambda b: b[:2])[2] if better else tried["base"][0]


def _test(
    run: Run, name: str, form: extract.Form, base: Candidate, best: Candidate
) -> tuple[gate.Decision, dict]:
    if best is base:
        return gate.Decision(False, "Nothing did better than the current instructions"), {}
    held = cases.load(name, "unseen")
    old: list[gate.Try] = []
    new: list[gate.Try] = []
    for number in range(gate.TRIES):
        run.progress(f"{form.means}: unseen notices, try {number + 1} of {gate.TRIES}")
        for kind, made, kept in (("old", base, old), ("new", best, new)):
            kept.append(_read(run, f"{name}:unseen:{kind}:{number}", form, made, held)[0])
        if not number and not gate.promising(old[0], new[0]):
            why = f"Refused after one try: {old[0].score:.1%} before, {new[0].score:.1%} after"
            return gate.Decision(False, why), _shown(old, new)
    decision = gate.decide(old, new, {c["id"] for c in held if c["critical"]})
    return decision, _shown(old, new)


def _shown(old: list[gate.Try], new: list[gate.Try]) -> dict:
    return {
        kind: [{"right": t.right, "of": t.of, "tokens": t.tokens} for t in tries]
        for kind, tries in (("old", old), ("new", new))
    }


def _lesson(
    run: Run, name: str, form: extract.Form, learn: list[dict], tried: dict, best: Candidate,
    decision: gate.Decision,
) -> None:  # fmt: skip
    run.progress(f"{form.means}: writing down the lesson")
    # Only kept or not kept is told, never a mark or an unseen case.
    outcome = "kept" if decision.kept else "not kept"
    asked = proposals.evidence(
        form.item.model_json_schema()["properties"], [c["text"] for c in learn],
        [(NAMES[k], c.text, answers) for k, (c, (_, answers)) in tried.items()],
        more=f"# OUTCOME\nChosen: {NAMES[best.name]}. On other notices it was {outcome}.",
    )  # fmt: skip
    step = run.model_or_none(
        f"{name}:lesson",
        Request(
            task_class="improve", system=proposals.SYSTEM["lesson"], answer=proposals.Lesson,
            messages=[{"role": "user", "content": asked}], effort="medium", background=True,
        ),
    )  # fmt: skip
    if step is None or not step["response"]["data"]["worth_keeping"]:
        return
    given = proposals.Lesson.model_validate(step["response"]["data"])
    with run.db.space(run.tenant_id) as conn:
        conn.execute(
            "INSERT INTO lessons (tenant_id, run_id, domain, task, cue, lesson, evidence, edits, "
            "harness) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (run.tenant_id, run.id, DOMAIN, name, given.cue, given.lesson, given.evidence,
             given.edits, Jsonb({"instructions": best.text, "outcome": outcome})),
        )  # fmt: skip


def _record(
    run: Run, name: str, form: extract.Form, base: Candidate, best: Candidate,
    decision: gate.Decision, unseen: dict,
) -> tuple[str | None, gate.Decision]:  # fmt: skip
    """Notice reading feeds no financial decision yet, so a change that wins is used at once.

    Not when the text in use is another one by now, for example because of an undo.
    """
    if best is base:
        return None, decision
    with run.db.space(run.tenant_id) as conn:
        done = conn.execute(
            "SELECT id, status, verdict FROM changes WHERE run_id = %s AND task = %s",
            (run.id, name),
        ).fetchone()
        if done:
            return str(done["id"]), gate.Decision(done["status"] != "rejected", done["verdict"])
        now = prompts.current(conn, run.tenant_id, form.prompt_name)
        if decision.kept and now.text != base.text:
            decision = gate.Decision(False, OVERTAKEN)
        old = prompts.store(conn, run.tenant_id, form.prompt_name, base.text, "finbuzz", run.id)
        new = prompts.store(conn, run.tenant_id, form.prompt_name, best.text, "improvement", run.id)
        made = conn.execute(
            "INSERT INTO changes (tenant_id, run_id, task, prompt_name, old_digest, new_digest, "
            "why, lessons_used, scores, status, verdict) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::uuid[], %s, %s, %s) RETURNING id",
            (run.tenant_id, run.id, name, form.prompt_name, old.digest, new.digest, best.why,
             list(best.lessons), Jsonb(unseen), "adopted" if decision.kept else "rejected",
             decision.why),
        ).fetchone()  # fmt: skip
        if decision.kept:
            prompts.use(conn, run.tenant_id, form.prompt_name, new.digest)
    return str(made["id"]), decision
