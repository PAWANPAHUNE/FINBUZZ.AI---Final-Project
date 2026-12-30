"""Uploading, listing, downloading and deleting files, as a page and as JSON.

Nothing is opened here. The web app stores the bytes; the closed box of the worker reads them.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import asdict
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from finbuzz.files import kinds, store
from finbuzz.harness import forget
from finbuzz.services.registry import get
from finbuzz.web.render import page
from finbuzz.web.session import ApiUser, Db, PageUser

router = APIRouter()
_AROUND = 20_000
"""Room for the field names and the other fields of the form."""
MOST_FIELDS = 40


class _InMemory(MultiPartParser):
    """The usual parser writes larger files to disk, where nothing encrypts them."""

    spool_max_size = store.MOST_BYTES + _AROUND


async def _counted(request: Request) -> AsyncIterator[bytes]:
    size = 0
    async for part in request.stream():
        size += len(part)
        if size > store.MOST_BYTES + _AROUND:
            raise kinds.Refused(f"the file is larger than {store.MOST_BYTES // 2**20} MB")
        yield part


async def form_of(request: Request, most_fields: int = 5) -> FormData:
    """A form that may bring one file. Raises `kinds.Refused`."""
    parser = _InMemory(request.headers, _counted(request), max_files=1, max_fields=most_fields)
    try:
        return await parser.parse()
    except MultiPartException as error:
        raise kinds.Refused(f"the upload could not be read: {error.message}") from None


def with_file(request: Request) -> bool:
    return request.headers.get("content-type", "").startswith("multipart/form-data")


async def any_form(request: Request) -> FormData:
    """For pages where a file is optional."""
    if with_file(request):
        return await form_of(request, MOST_FIELDS)
    return await request.form()


def uploaded(form: FormData) -> UploadFile | None:
    sent = form.get("file")
    return sent if isinstance(sent, UploadFile) and sent.filename else None


async def keep(form: FormData, user, db) -> store.File:
    """Saves the uploaded file. It stays on this computer unless the form says otherwise."""
    sent = uploaded(form)
    if sent is None:
        raise kinds.Refused("choose a file first")
    return await run_in_threadpool(
        store.save, db, user, sent.filename, await sent.read(),
        privacy="model" if form.get("model_may_read") == "on" else "local",
        password=str(form.get("password") or ""), once=True,
    )  # fmt: skip


async def _take(request: Request, user, db) -> tuple[store.File, str]:
    """The saved file, and the capability it was added for."""
    if not with_file(request):
        raise kinds.Refused("send the file as a form")
    form = await form_of(request)
    return await keep(form, user, db), str(form.get("for") or "")


def _shown(file: store.File) -> dict:
    return asdict(file)


# Pages


@router.get("/files")
def files_page(request: Request, user: PageUser, db: Db) -> Response:
    return _list(request, user, db)


def _list(
    request: Request, user, db, status: int = 200, problem: str = "", failed: str = "Not added"
) -> Response:  # fmt: skip
    return page(
        request, "files.html", status, user=user, problem=problem, failed=failed,
        files=store.recent(db, user.tenant_id), most=store.MOST_BYTES // 2**20,
    )  # fmt: skip


@router.post("/files")
async def upload(request: Request, user: PageUser, db: Db) -> Response:
    try:
        saved, wanted_for = await _take(request, user, db)
    except kinds.Refused as problem:
        return _list(request, user, db, 422, str(problem))
    if held := get(wanted_for):
        return RedirectResponse(f"/capabilities/{held.id}?file={saved.id}", 303)
    return RedirectResponse("/files", 303)


@router.get("/files/{file_id}")
def download(file_id: UUID, user: PageUser, db: Db) -> Response:
    try:
        held = store.read(db, user.tenant_id, file_id)
    except store.NoFile:
        raise HTTPException(404, "no such file") from None
    # Always saved and never shown: a page or picture from outside must not run as ours.
    return Response(
        held.content, media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(held.about.name)}"},
    )  # fmt: skip


def _asked(
    request: Request, user, db, file_id: UUID, status: int = 200, problem: str = ""
) -> Response:
    file = store.about(db, user, file_id)
    if file is None:
        raise HTTPException(404, "no such file")
    return page(
        request, "file_delete.html", status, user=user, file=file, problem=problem,
        left=forget.left_of(db, user, file_id),
    )  # fmt: skip


@router.get("/files/{file_id}/delete")
def ask_delete(request: Request, file_id: UUID, user: PageUser, db: Db) -> Response:
    """Asks what goes with the file."""
    return _asked(request, user, db, file_id)


@router.post("/files/{file_id}/delete")
def delete(
    request: Request, file_id: UUID, user: PageUser, db: Db,
    runs: Annotated[str, Form()] = "", holdings: Annotated[str, Form()] = "",
) -> Response:  # fmt: skip
    try:
        done = forget.file(db, user, file_id, runs=runs == "on", holdings=holdings == "on")
    except forget.StillOpen:
        return _asked(request, user, db, file_id, 409, "One of its runs is still at work or "
                      "waiting. Stop it first, or leave the runs")  # fmt: skip
    if not done:
        raise HTTPException(404, "no such file")
    return RedirectResponse("/files", 303)


@router.post("/files/{file_id}/privacy")
def privacy(
    request: Request,
    file_id: UUID,
    wanted: Annotated[Literal["local", "model"], Form()],
    user: PageUser,
    db: Db,
) -> Response:
    try:
        done = store.set_privacy(db, user, file_id, wanted)
    except kinds.Refused as problem:
        return _list(request, user, db, 409, str(problem), "Not opened")
    if not done:
        raise HTTPException(404, "no such file")
    return RedirectResponse("/files", 303)


# JSON


@router.get("/api/files")
def api_files(user: ApiUser, db: Db) -> dict:
    return {"files": [_shown(f) for f in store.recent(db, user.tenant_id)]}


@router.post("/api/files", status_code=201)
async def api_upload(request: Request, user: ApiUser, db: Db) -> dict:
    """The same form as the page: file, password, model_may_read."""
    try:
        saved, _ = await _take(request, user, db)
    except kinds.Refused as problem:
        raise HTTPException(422, str(problem)) from None
    return _shown(saved)


@router.get("/api/files/{file_id}/left")
def api_left(file_id: UUID, user: ApiUser, db: Db) -> dict:
    """What rests on a file, for the question before it is deleted."""
    if store.about(db, user, file_id) is None:
        raise HTTPException(404, "no such file")
    left = forget.left_of(db, user, file_id)
    return {"runs": len(left.runs), "holdings": left.holdings, "changed": left.changed,
            "portfolios": left.portfolios}  # fmt: skip


class WhoMayRead(BaseModel):
    wanted: Literal["local", "model"]


@router.put("/api/files/{file_id}/privacy")
def api_privacy(file_id: UUID, who: WhoMayRead, user: ApiUser, db: Db) -> dict:
    try:
        done = store.set_privacy(db, user, file_id, who.wanted)
    except kinds.Refused as problem:
        raise HTTPException(409, str(problem)) from None
    if not done:
        raise HTTPException(404, "no such file")
    return {"ok": True}


@router.delete("/api/files/{file_id}")
def api_delete(
    file_id: UUID, user: ApiUser, db: Db, runs: bool = False, holdings: bool = False
) -> dict:
    """`?runs=true&holdings=true` takes the runs that read it and the holdings that came from it
    along. The reply says what is left."""
    try:
        done = forget.file(db, user, file_id, runs=runs, holdings=holdings)
    except forget.StillOpen:
        raise HTTPException(409, "one of its runs is still at work or waiting") from None
    if not done:
        raise HTTPException(404, "no such file")
    left = forget.left_of(db, user, file_id)
    return {"deleted": file_id, "left": {
        "runs": [r["id"] for r in left.runs], "holdings": left.holdings + left.changed,
    }}  # fmt: skip
