"""The new web app under /app: files that were built before, and what its frame shows.

`npm run build` in `frontend/` writes the folder `app/` beside this file. No Node runs here. Each
address below /app gives the same page; the browser finds out what to show.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse, PlainTextResponse

from finbuzz.harness import approvals
from finbuzz.services.risk import switch
from finbuzz.web.session import ApiUser, Db, PageUser

router = APIRouter()
BUILT = Path(__file__).with_name("app")
ASSETS = "/app/assets/"
KEPT = "public, max-age=31536000, immutable"
"""The name of an asset holds a hash of its content, so it never changes under the same name."""
TYPES = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
         ".woff2": "font/woff2"}  # fmt: skip
NOT_BUILT = (
    "The new app is not built yet. Run `npm ci && npm run build` in frontend/. "
    "The old one is at /items."
)
MADE_UP = "try@finbuzz.local"
"""The account of scripts/demo/app.py. Its holdings and trades are invented."""


WAY_IN = "src/way-in/way-in.ts"
"""The code and the looks of the sign-in page, as the list of the built files names it."""


def is_built() -> bool:
    return (BUILT / "index.html").is_file()


def way_in() -> dict | None:
    """What the sign-in page loads. None where the app was never built: then it is a plain form."""
    try:
        files = json.loads((BUILT / "manifest.json").read_text(encoding="utf-8"))
        styles: dict[str, None] = {}
        seen: set[str] = set()

        def gather(name: str) -> None:
            if name in seen:
                return
            seen.add(name)
            for other in files[name].get("imports", ()):
                gather(other)
            styles.update(dict.fromkeys(files[name].get("css", ())))

        gather(WAY_IN)
        return {"script": f"/app/{files[WAY_IN]['file']}", "styles": [f"/app/{s}" for s in styles]}
    except (OSError, ValueError, KeyError):
        return None


@router.get(ASSETS + "{name}")
def asset(name: str) -> Response:
    """Code and looks only, nothing of a person, so the sign-in page could use them too."""
    file = BUILT / "assets" / name
    if not file.is_file():
        raise HTTPException(404, "no such file")
    return FileResponse(file, media_type=TYPES.get(file.suffix), headers={"Cache-Control": KEPT})


@router.get("/app")
@router.get("/app/{place:path}")
def app_page(user: PageUser, place: str = "") -> Response:
    if place.startswith("assets/"):
        raise HTTPException(404, "no such file")
    if not is_built():
        return PlainTextResponse(NOT_BUILT, 503)
    return FileResponse(BUILT / "index.html", media_type="text/html")


@router.get("/api/shell")
def shell(user: ApiUser, db: Db) -> dict:
    """What stands around every page: who is signed in, what waits, and the stop switch."""
    with db.space(user.tenant_id) as conn:
        waiting = len(approvals.waiting(conn))
        now = switch.newest(conn)
    return {
        "email": user.email, "founder": user.user_class == "founder", "waiting": waiting,
        # Never set counts as stopped, but nobody has pressed it.
        "stop": "never set" if now is None else "stopped" if now["stopped"] else "open",
        "made_up": user.email == MADE_UP,
    }  # fmt: skip
