"""What was checked, what was found, and what no check could look at."""

from __future__ import annotations

from finbuzz.services.words import many
from finbuzz.web.story import places, said, titles
from finbuzz.web.story.record import Record, answer
from finbuzz.web.story.shape import Check, Checks, Exam, Ref, Round

PROOF = "Every number has its proof"
ASKED = "Did every value come from you or from a service?"
WHOLE = "Is everything there, and new enough?"
VIEW = "May this model give a judgement?"
_STANDS = {
    "ok": ("passed", "Everything that was needed was there."),
    "partial": ("found", "Something was missing, so the answer is not complete."),
    "stale": ("found", "Some of the data is older than it should be."),
    "blocked_policy": ("found", "The answer was kept back."),
    "blocked_gate": ("found", "This part is switched off until it is legally cleared."),
    "not_entitled": ("found", "A source does not allow this use, so there is no answer."),
}  # fmt: skip
_NOTHING = ("found", "It could not be worked out, and nothing was made up in its place.")
NOT_ALL = "partial", "budget"


def of_run(rec: Record, refs: list[Ref]) -> Checks:
    rounds = _rounds(rec)
    wrote = _model_wrote(rec)
    removed = rec.payload.get("removed", (rec.payload.get("data") or {}).get("removed"))
    # Under a service the figures are its own. Only what a model wrote needed a proof.
    counted = wrote and not rec.blank and bool(rec.payload)
    fixed = {f for r in _of_answer(rec, rounds) for f in r.found}
    made = Checks(
        says="", rounds=rounds, exams=_exams(rec),
        checks=[*_proofs(rec), *_judgement(rec), *_assumed(rec), *_whole(rec)],
        proven=sum(r.proof != "none" for r in refs) if counted else None,
        not_checked=sum(r.proof == "none" for r in refs) if counted else None,
        # What still had no proof at the end was taken out.
        corrected=max(len(fixed) - (removed or 0), 0) if counted else None,
        removed=removed if isinstance(removed, int) else None,
    )  # fmt: skip
    return made.model_copy(update={"says": _says(rec, made, wrote)})


def _of_answer(rec: Record, rounds: list[Round]) -> list[Round]:
    """Without those of a helper, and of an answer that was thrown away."""
    keys = [s["key"] for s in rec.models]
    begins = keys.index(rec.replaced) if rec.replaced else -1
    return [r for r in rounds if not places.is_helpers(r.turn) and keys.index(r.turn) > begins]


def _model_wrote(rec: Record) -> bool:
    """The answer on the page is a model's own text, with figures that code put in or checked."""
    return bool(rec.models) and (rec.is_gym or rec.run["kind"] == "ask")


def _says(rec: Record, made: Checks, wrote: bool) -> str:
    if not rec.over:
        return "The checks come when the answer is there."
    if not rec.payload:
        return "There is no answer, so there was nothing to check."
    if not rec.models:
        return "Code worked out every figure. No AI wrote one, so none needed a proof."
    if not wrote:
        return f"The figures are the services' own. {_beside(rec, made.removed)}"
    if made.proven is None:
        return "How the figures were checked is not shown here."
    parts = [f"{many(made.proven, 'figure')} of the answer {_is(made.proven)} proven"]
    if made.corrected:
        parts.append(f"{many(made.corrected, 'figure')} had no proof and {_was(made.corrected)} "
                     "put right")  # fmt: skip
    if made.removed:
        parts.append(f"{many(made.removed, 'figure')} had no proof and {_was(made.removed)} "
                     "taken out")  # fmt: skip
    if made.not_checked:
        parts.append(f"{many(made.not_checked, 'figure')} {_is(made.not_checked)} not checked")
    return ". ".join(parts) + "."


def _beside(rec: Record, removed: int | None) -> str:
    """What a model did for an answer of services: words beside it, or a part inside a service."""
    if rec.blank:
        return "How the words of a model were checked is not shown here."
    explained = any("explain:" in s["key"] for s in rec.models)
    if not explained and not rec.checks:
        return "A model had a part in it, and no check of what it gave is written down."
    says = "What a model wrote beside them was checked against them"
    if removed:
        says += f", and {many(removed, 'figure')} without proof {_was(removed)} taken out"
    return f"{says}."


def _is(count: int) -> str:
    return "is" if count == 1 else "are"


def _was(count: int) -> str:
    return "was" if count == 1 else "were"


def _rounds(rec: Record) -> list[Round]:
    return [
        Round(turn=key, found=[said.short(f, 120) for f in found], repaired_by=again,
              at=rec.checks[key]["at"] if key in rec.checks else None)
        for key, (found, again) in rec.sent_back.items()
    ]  # fmt: skip


def _proofs(rec: Record) -> list[Check]:
    """One for each answer that was looked at. Runs from before each look was a step hold only
    those that found something."""
    made = []
    empty = {s["key"] for s in rec.models if not answer(s).strip()}
    for key, step in rec.checks.items():
        found = step["response"].get("unproven")
        # Where a model wrote nothing, a look at its figures proves nothing.
        if found is None or not found and key in empty:
            continue
        made.append(_proof(key, found, step["at"], key in rec.sent_back))
    old = [k for k in rec.sent_back if k not in rec.checks]
    return [*(_proof(k, rec.sent_back[k][0], None, True) for k in old), *made]


def _proof(key: str, found: list[str], at: object, back: bool) -> Check:
    if not found:
        return Check(name=PROOF, result="passed", turn=key, at=at,
                     says="Every figure stands in a result or in your own words.")  # fmt: skip
    named = said.joined([said.short(f, 80) for f in found], 4)
    then = "so the model had to write the answer again" if back else "so it was taken out"
    return Check(name=PROOF, result="found", turn=key, at=at, says=f"No proof for {named}, {then}.")


def _judgement(rec: Record) -> list[Check]:
    """Groq's terms bar advice on investments, so such an answer of it is never used."""
    if rec.replaced is None:
        return []
    says = "The answer read like a judgement, so it was thrown away and Claude was asked."
    return [Check(name=VIEW, result="found", says=says, turn=rec.replaced)]


def _assumed(rec: Record) -> list[Check]:
    chosen = (rec.payload.get("data") or rec.payload).get("assumed") or []
    if not chosen:
        return []
    says = f"The model chose {said.joined([said.short(c, 60) for c in chosen], 4)} itself."
    return [Check(name=ASKED, result="found", says=says)]


def _whole(rec: Record) -> list[Check]:
    if not rec.over or not (held := rec.run["result"]):
        return []
    if (held["status"], held["reason_code"]) == NOT_ALL:
        found, says = "found", "The work was cut short, so the answer may miss something."
    else:
        found, says = _STANDS.get(held["status"], _NOTHING)
    return [Check(name=WHOLE, result=found, says=says, at=rec.run["finished_at"])]


def _exams(rec: Record) -> list[Exam]:
    """As it stood when the model was asked."""
    asked = {(s["name"], s["task_class"]): bool(s["qualified"]) for s in rec.models}
    return [
        Exam(
            model=model, work=titles.WORK.get(work, work),
            state="passed" if passed else "not passed",
            says=f"This model has {'' if passed else 'not '}passed Finbuzz's exam for "
                 f"{titles.WORK.get(work, work)}.",
        )
        for (model, work), passed in asked.items()
    ]  # fmt: skip
