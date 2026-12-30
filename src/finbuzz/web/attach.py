"""A task or question that comes with files. The file is kept only when the task is taken."""

from __future__ import annotations

from uuid import UUID

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from finbuzz.files import kinds, store
from finbuzz.gym import run as gym
from finbuzz.harness.runs import Once
from finbuzz.services.gym import ALL_FILES, look
from finbuzz.services.kit import CannotDo
from finbuzz.web import files
from finbuzz.web.problems import problems

SHOWN = 20
AGAIN = "Choose the file again. It was not kept"
UPLOAD = frozenset({"file", "password", "model_may_read"})
_COMING = UUID(int=0)


class NotTaken(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def said(error: ValidationError) -> list[str]:
    return [f"{p['where'] or 'task'}: {p['problem']}" for p in problems(error)]


async def start(db, user, form, given: dict, once: Once | None = None) -> UUID:
    """Checks everything first, then keeps the new file, then starts. Raises NotTaken."""
    chosen, new = [i for i in form.getlist("files") if i], files.uploaded(form)
    try:
        coming = [_COMING] if new else []
        ready = gym.check({**given, "files": [*chosen, *coming]})
        ids = [i for i in ready.files if i != _COMING]
        await run_in_threadpool(look, db, user.tenant_id, ids)
        if new:
            ids.append((await files.keep(form, user, db)).id)
        return gym.start(db, user, {**given, "files": ids}, once)
    except ValidationError as error:
        wrong = said(error)
    except (CannotDo, kinds.Refused) as problem:
        wrong = [str(problem)]
    raise NotTaken([*wrong, AGAIN] if new else wrong) from None


def start_for_api(db, user, given: dict, once: Once | None = None) -> UUID:
    """The files are there already. Raises NotTaken or ValidationError."""
    try:
        look(db, user.tenant_id, gym.check(given).files)
        return gym.start(db, user, given, once)
    except CannotDo as problem:
        raise NotTaken([str(problem)]) from None


def as_task(question: str, deep: bool) -> dict:
    """A question may use every service that only reads, so it is a task. Groq does it, and Claude
    only when you asked for hard thinking, or for a judgement."""
    return {"task": question, "engine": "claude" if deep else "groq"}


def recent(db, user) -> list[store.File]:
    return [f for f in store.recent(db, user.tenant_id) if f.run_id is None][:SHOWN]


def of_run(db, user, run: dict) -> list[str]:
    ids = run["input"]["given"].get("files", ())
    names = {str(f.id): f.name for f in store.recent(db, user.tenant_id, ALL_FILES)}
    return [names.get(i, "a file that you deleted") for i in ids]
