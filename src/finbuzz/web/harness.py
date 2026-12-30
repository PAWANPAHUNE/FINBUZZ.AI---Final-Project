"""The story of a run for the page: docs/architecture/harness-view.md."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException

from finbuzz.web.session import ApiUser, Db
from finbuzz.web.story import build
from finbuzz.web.story.shape import View

router = APIRouter(prefix="/api")


@router.get("/runs/{run_id}/harness")
def harness(run_id: UUID, user: ApiUser, db: Db) -> View:
    if (story := build.read(db, user, run_id)) is None:
        raise HTTPException(404, "no such run")
    return story
