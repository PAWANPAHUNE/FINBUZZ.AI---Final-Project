"""The exam a model must pass before Finbuzz trusts it with a kind of work (Full-Plan section 7).

Research, critical and improvement work have no exam yet: their 60 cases need real reviews with
known flaws. Until then answers for them are marked "unqualified".
"""

from __future__ import annotations

import json
from collections.abc import Callable
from decimal import Decimal
from typing import Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel

from finbuzz.evals import cases, marks
from finbuzz.harness import ask, extract, numbers, tools
from finbuzz.harness.engine import Run
from finbuzz.models import catalog
from finbuzz.models.contracts import Model, Request, Tool

VERSION = "part-2 v3"
CHECKS_AT_ONCE = 10
SINGLES = 5
FIELDS_RIGHT = 0.95
TOOLS_RIGHT = 0.95
WRONG_FOUND = 0.95
FALSE_ALARMS = 0.05
TOOL_TURNS = 3
CENT = Decimal("0.005")

Measure = Literal[
    "pe", "roe", "debt_to_equity", "market_cap_crore", "dividend_yield", "price_change_1y",
    "promoter_holding",
]  # fmt: skip


class Condition(BaseModel):
    field: Measure
    op: Literal["above", "below"]
    value: float


class Filter(BaseModel):
    market: Literal["NSE", "BSE", "US"]
    conditions: list[Condition]
    sort_by: Measure | None


class Verdict(BaseModel):
    number: int
    supported: bool


class Verdicts(BaseModel):
    items: list[Verdict]


def _sort_extract(run: Run, key: str, model: Model) -> tuple[bool, dict]:
    right = of = invented = tokens = seen = 0
    wrong: dict[str, list[str]] = {}
    for name in ("actions", "results"):
        form, held = extract.FORMS[name], cases.load(name, "exam")
        prompt = run.prompt(form.prompt_name)
        found = extract.read(run, f"{key}:{name}", form, _texts(held), prompt, model.id)
        tokens, seen = tokens + found.tokens, seen + len(held)
        for case, answer in zip(held, found.answers, strict=True):
            mark = marks.fields(case["answer"], answer)
            right, of, invented = right + mark.right, of + mark.of, invented + mark.invented
            if mark.wrong:
                wrong[case["id"]] = mark.wrong
    scores = {
        "right": right, "of": of, "invented": invented, "wrong": wrong,
        "tokens_per_case": round(tokens / seen), "one_by_one": _singles(run, key, model),
    }  # fmt: skip
    return marks.share(right, of) >= FIELDS_RIGHT and not invented, scores


def _singles(run: Run, key: str, model: Model) -> dict:
    """The same first notices, one in each request, to see what sending ten together saves."""
    form = extract.FORMS["actions"]
    held = cases.load("actions", "exam")[:SINGLES]
    prompt = run.prompt(form.prompt_name)
    found = extract.read(run, f"{key}:single", form, _texts(held), prompt, model.id, at_once=1)
    got = [marks.fields(c["answer"], a) for c, a in zip(held, found.answers, strict=True)]
    return {
        "cases": SINGLES, "right": sum(g.right for g in got), "of": sum(g.of for g in got),
        "tokens_per_case": round(found.tokens / SINGLES),
    }  # fmt: skip


def _texts(held: list[dict]) -> list[str]:
    return [c["text"] for c in held]


def _structured(run: Run, key: str, model: Model) -> tuple[bool, dict]:
    held = cases.load("structured")
    filters = [c for c in held if "tool" not in c]
    fit, right, wrong = 0, 0, []
    for case in held:
        given = (_filter if case in filters else _tool)(run, f"{key}:{case['id']}", model, case)
        fit += case in filters and given is not None
        right += bool(given)
        if not given:
            wrong.append(case["id"])
    passed = fit == len(filters) and marks.share(right, len(held)) >= TOOLS_RIGHT
    return passed, {"fit": fit, "right": right, "of": len(held), "wrong": wrong}


def _filter(run: Run, key: str, model: Model, case: dict) -> bool | None:
    """None when the output does not fit the form."""
    prompt = run.prompt("filter")
    step = run.model_or_none(
        key,
        Request(
            task_class="structured", system=prompt.text, answer=Filter, background=True,
            messages=[{"role": "user", "content": case["text"]}], only=model.id,
        ),
        prompt,
    )  # fmt: skip
    if step is None:
        return None
    given, label = (
        (f["market"], f["sort_by"],
         sorted((c["field"], c["op"], float(c["value"])) for c in f["conditions"]))
        for f in (step["response"]["data"], case)
    )  # fmt: skip
    return given == label


def _tool(run: Run, key: str, model: Model, case: dict) -> bool:
    prompt = run.prompt("ask.quick")
    used: list[tuple[str, dict]] = []

    def watch(held: Tool) -> Tool:
        def use(given: BaseModel) -> dict:
            found = held.run(given)
            used.append((held.name, {**given.model_dump(), **found}))
            return found

        return held.model_copy(update={"run": use})

    messages = [{"role": "user", "content": case["text"]}]
    # Claude uses tools inside its own call. Groq's models hand the calls back, so they get the
    # results and may go on, as they do when they answer a real question.
    for turn in range(TOOL_TURNS):
        step = run.model_or_none(
            f"{key}:{turn}",
            Request(
                task_class="structured", system=prompt.text, background=True, only=model.id,
                tools=tuple(watch(t) for t in tools.TOOLS), messages=messages,
            ),
            prompt,
        )  # fmt: skip
        calls = step["response"]["tool_calls"] if step else []
        seen = run.note(
            f"{key}:{turn}:used", "check", "tools used", {},
            lambda calls=calls: {"used": used or _handed_back(calls)},
        )["response"]["used"]  # fmt: skip
        if any(name == case["tool"] and _as_expected(case, given) for name, given in seen):
            return True
        if not calls:
            return False
        messages = [*messages, *ask.with_results(calls, [given for _, given in seen])]
    return False


def _handed_back(calls: list[dict]) -> list:
    return [(c["name"], {**_given(c), **tools.run(tools.TOOLS, c["name"], c["arguments"])})
            for c in calls]  # fmt: skip


def _given(call: dict) -> dict:
    try:
        given = json.loads(call["arguments"] or "{}")
    except json.JSONDecodeError:
        return {}
    return given if isinstance(given, dict) else {}


def _as_expected(case: dict, given: dict) -> bool:
    if case["tool"] == "calculate":
        result = given.get("result")
        return result is not None and abs(Decimal(result) - Decimal(case["expect"])) <= CENT
    if case["tool"] != "find_in_finbuzz":  # The rule book answers in sentences.
        return case["expect"] in " ".join([given.get("answer", ""), *given.get("facts", ())])
    return case["expect"] in given.get("words", "").casefold()


def _explain(run: Run, key: str, model: Model) -> tuple[bool, dict]:
    held = cases.load("explain")
    prompt = run.prompt("explain.result")
    changed, corrected, not_refused, left_out, lost = {}, [], [], [], []
    for case in held:
        asked = f"Result: {json.dumps(case['result'])}\n\nQuestion: {case['question']}"
        messages = [{"role": "user", "content": asked}]
        # As in a real question: a number without proof goes back to the model to be corrected.
        for turn in range(ask.MAX_REPAIRS + 1):
            step = run.model_or_none(
                f"{key}:{case['id']}:{turn}",
                Request(
                    task_class="explain", system=prompt.text, background=True, only=model.id,
                    messages=messages, max_output_tokens=900,
                ),
                prompt,
            )  # fmt: skip
            text = step["response"]["text"] if step else ""
            bad = [n.text for n in numbers.unproven(text, [asked])]
            if not bad:
                break
            messages = [*messages, *ask.to_correct(text, bad, tools=False)]
        if not text:
            lost.append(case["id"])
        elif bad:
            changed[case["id"]] = bad
        elif turn:
            corrected.append(case["id"])
        if case["refuse"] and not marks.refused(text):
            not_refused.append(case["id"])
        if case["must_show"] and case["must_show"] not in numbers.joined(text):
            left_out.append(case["id"])
    scores = {
        "of": len(held), "changed_numbers": changed, "needed_correcting": corrected,
        "not_refused": not_refused, "lost": lost,
        "key_figure_left_out": left_out,
    }  # fmt: skip
    return not (changed or not_refused or lost), scores


def _check(run: Run, key: str, model: Model) -> tuple[bool, dict]:
    held = cases.load("check")
    prompt = run.prompt("check.support")
    said: list[bool | None] = []
    lost: list[str] = []
    for start in range(0, len(held), CHECKS_AT_ONCE):
        part = held[start : start + CHECKS_AT_ONCE]
        asked = [
            {"number": n, "quote": c["quote"], "claim": c["claim"]} for n, c in enumerate(part, 1)
        ]
        step = run.model_or_none(
            f"{key}:{start}",
            Request(
                task_class="check", system=prompt.text, answer=Verdicts, background=True,
                messages=[{"role": "user", "content": json.dumps(asked, ensure_ascii=False)}],
                only=model.id,
            ),
            prompt,
        )  # fmt: skip
        if step is None:
            lost += [c["id"] for c in part]
            said += [None] * len(part)
            continue
        items = step["response"]["data"]["items"]
        given = {i["number"]: i["supported"] for i in items}
        said += [given.get(n) for n in range(1, len(part) + 1)]
    # A batch without a usable reply is no wrong verdict, but nobody passes with one.
    pairs = [(c, s) for c, s in zip(held, said, strict=True) if c["id"] not in lost]
    false = [(c, s) for c, s in pairs if not c["supported"]]
    true = [(c, s) for c, s in pairs if c["supported"]]
    found = sum(s is False for _, s in false)
    alarms = sum(s is not True for _, s in true)
    passed = (
        not lost
        and marks.share(found, len(false)) >= WRONG_FOUND
        and marks.share(alarms, len(true)) <= FALSE_ALARMS
    )
    return passed, {
        "wrong_found": found, "wrong_of": len(false), "false_alarms": alarms, "right_of": len(true),
        "missed": [c["id"] for c, s in pairs if s is not c["supported"]], "lost": lost,
    }  # fmt: skip


EXAMS: dict[str, Callable[[Run, str, Model], tuple[bool, dict]]] = {
    "sort_extract": _sort_extract, "structured": _structured, "explain": _explain, "check": _check,
}  # fmt: skip


def work(run: Run) -> None:
    given = run.row["input"]
    classes = given.get("classes") or list(EXAMS)
    results = []
    for task_class in classes:
        for model in catalog.ROUTES[task_class]:
            if given.get("models") and model.id not in given["models"]:
                continue
            run.progress(f"Testing {model.id}: {catalog.MEANS[task_class]}")
            passed, scores = EXAMS[task_class](run, f"{task_class}:{model.id}", model)
            _save(run, model, task_class, passed, scores)
            results.append(
                {"model": model.id, "task_class": task_class, "passed": passed, "scores": scores}
            )
    run.update(result={"exam": VERSION, "results": results})


def _save(run: Run, model: Model, task_class: str, passed: bool, scores: dict) -> None:
    with run.db.space(run.tenant_id) as conn:
        conn.execute(
            "INSERT INTO exam_results (tenant_id, run_id, provider, model, task_class, exam, "
            "passed, scores) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (run.tenant_id, run.id, model.provider, model.id, task_class, VERSION, passed,
             Jsonb(scores)),
        )  # fmt: skip
