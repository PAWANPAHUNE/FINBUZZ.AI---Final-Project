"""Uploads: typed by content, encrypted, private to their owner, and gone when deleted."""

from __future__ import annotations

import stat
import tempfile
from uuid import uuid4

import psycopg
import pytest
from pydantic import Field

from finbuzz.files import kinds, store
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities

from .conftest import HOME, member

ORIGIN = {"Origin": HOME}
SECRET = "canary-6620"
CSV = f"Symbol,Quantity\nINFY,10\n{SECRET},5\n".encode()


@pytest.fixture
def key(settings):
    store.use(settings.finbuzz_data_dir)
    return settings.finbuzz_data_dir / store.KEY_FILE


@pytest.mark.parametrize(
    ("content", "kind"),
    [(CSV, "csv"), (b"a;b\n1;2\n", "csv"), ("a\tb\n1\t2".encode("utf-16"), "csv"),
     (b"%PDF-1.7 x", "pdf"), (b"\n\n%PDF-1.4", "pdf"), (b"\x89PNG\r\n\x1a\n..", "image"),
     (b"\xff\xd8\xff\xe0..", "image"), (b"PK\x03\x04..xl/workbook.xml..", "xlsx"),
     (b"  <!DOCTYPE html><p>x", "html"), (b"<table><tr><td>1</table>", "html"),
     (b"The revenue was good.\nIt rose.", "text"), ("caf\xe9 \u20b9 5".encode(), "text")],
)  # fmt: skip
def test_the_type_comes_from_the_content(content: bytes, kind: str) -> None:
    assert kinds.find(content) == kind


@pytest.mark.parametrize(
    ("content", "reason"),
    [(b"", "empty"), (b"PK\x03\x04..xl/workbook.xml..xl/vbaProject.bin", "macros"),
     (b"PK\x03\x04..readme.txt", "zip"), (b"\xd0\xcf\x11\xe0\xa1", "old Excel"),
     (b"\x7fELF\x02\x01\x00\x00", "not known"), (b"\xcf\xfa\xed\xfe\x00\x00", "not known")],
)  # fmt: skip
def test_other_files_are_refused_with_a_reason(content: bytes, reason: str) -> None:
    with pytest.raises(kinds.Refused, match=reason):
        kinds.find(content)


def test_the_database_holds_only_encrypted_bytes(db, founder, owner, key) -> None:
    saved = store.save(db, founder, "h.csv", CSV, password="ABCDE1234F")

    content, password = owner.execute("SELECT content, password FROM files").fetchone()
    assert SECRET.encode() not in content and b"ABCDE" not in password
    held = store.read(db, founder.tenant_id, saved.id)
    assert (held.content, held.password) == (CSV, "ABCDE1234F")
    assert SECRET not in repr(held) and "ABCDE" not in repr(held)
    assert stat.S_IMODE(key.stat().st_mode) == 0o600 and len(key.read_bytes()) == 32


def test_encrypted_bytes_cannot_be_moved_to_another_file(db, founder, owner, key) -> None:
    mine = store.save(db, founder, "a.csv", CSV)
    other = store.save(db, founder, "b.csv", b"x,y\n1,2\n")
    owner.execute(
        "UPDATE files SET content = (SELECT content FROM files WHERE id = %s) WHERE id = %s",
        (mine.id, other.id),
    )

    with pytest.raises(RuntimeError, match="not its key"):
        store.read(db, founder.tenant_id, other.id)


def test_another_user_cannot_see_read_or_delete_it(db, founder, settings, owner, key) -> None:
    ravi = member(settings, owner, "ravi@example.com")
    saved = store.save(db, founder, "h.csv", CSV)

    assert store.recent(db, ravi.tenant_id) == []
    with pytest.raises(store.NoFile):
        store.read(db, ravi.tenant_id, saved.id)
    assert not store.delete(db, ravi, saved.id)
    assert not store.set_privacy(db, ravi, saved.id, "model")


def test_a_program_cannot_delete_a_file_or_open_it_to_a_model(db, founder, key) -> None:
    saved = store.save(db, founder, "h.csv", CSV)

    for attempt in (
        lambda: store.delete(db, founder, saved.id),
        lambda: store.set_privacy(db, founder, saved.id, "model"),
    ):
        with pytest.raises(psycopg.errors.RaiseException, match="only a person"):
            attempt()


def test_the_label_decides_whether_a_model_may_read_it(db, founder, key) -> None:
    kept, shared = (
        store.source(store.save(db, founder, "h.csv", CSV, privacy=p)) for p in ("local", "model")
    )

    assert not kept.rights.ai_process and shared.rights.ai_process
    assert not kept.rights.mcp_deliver and not shared.rights.mcp_deliver
    assert "h.csv" not in kept.dataset


def test_there_is_a_limit_for_one_file_and_for_all(db, founder, key, monkeypatch) -> None:
    monkeypatch.setattr(store, "MOST_IN_ALL", 60)
    store.save(db, founder, "h.csv", CSV)
    with pytest.raises(kinds.Refused, match="Delete some first"):
        store.save(db, founder, "h.csv", CSV)
    monkeypatch.setattr(store, "MOST_BYTES", 10)
    with pytest.raises(kinds.Refused, match="larger than"):
        store.save(db, founder, "h.csv", CSV)


@pytest.mark.parametrize(
    ("name", "clean"),
    [("../../etc/passwd", "passwd"), ("C:\\x\\h.csv", "h.csv"), ("a\r\nX: y.csv", "aX y.csv"),
     ("..", "file"), ("x" * 300 + ".csv", "x" * 180 + ".csv")],
)  # fmt: skip
def test_a_name_cannot_play_tricks(name: str, clean: str) -> None:
    assert store.clean_name(name) == clean


# In the browser


def add(browser, content: bytes = CSV, name: str = "h.csv", path: str = "/files", **more):
    return browser.post(path, files={"file": (name, content)}, data=more, headers=ORIGIN)


def test_a_file_is_added_downloaded_and_deleted(asha, ravi, owner) -> None:
    assert add(asha, name="my <b>file.csv").status_code == 303
    page = asha.get("/files").text
    assert "my bfile.csv" in page and "Only this computer" in page

    file_id = asha.get("/api/files").json()["files"][0]["id"]
    got = asha.get(f"/files/{file_id}")
    assert got.content == CSV and got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["content-type"] == "application/octet-stream"
    assert got.headers["content-disposition"].startswith("attachment; filename*=UTF-8''my%20")

    for reply in (
        ravi.get(f"/files/{file_id}"),
        ravi.post(f"/files/{file_id}/delete", headers=ORIGIN),
        ravi.delete(f"/api/files/{file_id}", headers=ORIGIN),
        ravi.post(f"/files/{file_id}/privacy", data={"wanted": "model"}, headers=ORIGIN),
    ):
        assert reply.status_code == 404
    assert "bfile" not in ravi.get("/files").text

    assert asha.post(f"/files/{file_id}/delete", headers=ORIGIN).status_code == 303
    assert asha.get(f"/files/{file_id}").status_code == 404
    assert owner.execute("SELECT count(*) FROM files").fetchone() == (0,)
    seen = [e["action"] for e in asha.get("/api/activity").json()["events"]]
    assert seen[:2] == ["file.delete", "file.save"]


def test_the_api_adds_a_file_and_never_gives_back_the_password(asha) -> None:
    made = add(asha, path="/api/files", password="ABCDE1234F", model_may_read="on")

    assert made.status_code == 201 and made.json()["privacy"] == "model"
    assert made.json()["locked"] is True and "ABCDE" not in made.text
    assert "ABCDE" not in asha.get("/files").text + asha.get("/api/files").text


def test_a_bad_upload_is_refused_with_a_reason(asha, monkeypatch) -> None:
    assert "not known" in add(asha, b"\x7fELF\x00\x01").text
    assert add(asha, b"\x7fELF\x00\x01", path="/api/files").status_code == 422
    empty = asha.post("/files", data={"x": "1"}, headers=ORIGIN)
    assert empty.status_code == 422 and "as a form" in empty.text
    other_site = asha.post("/files", files={"file": ("h", CSV)}, headers={"Origin": "http://x"})
    assert other_site.status_code == 403
    monkeypatch.setattr(store, "MOST_BYTES", 1000)
    big = add(asha, b"a,b\n" * 10_000)
    assert big.status_code == 422 and "larger than" in big.text


def test_an_upload_never_touches_the_disk(asha, monkeypatch) -> None:
    def on_disk(*_: object, **__: object):
        raise AssertionError("a file was written to disk without encryption")

    monkeypatch.setattr(tempfile, "TemporaryFile", on_disk)
    monkeypatch.setattr(tempfile, "_TemporaryFileWrapper", on_disk)

    assert add(asha, b"a,b\n" * 1_000_000).status_code == 303


class Reads(kit.Given):
    statement: str = Field(description="Your file", json_schema_extra={"widget": "file"})


def test_a_form_that_needs_a_file_offers_yours(asha, ravi, monkeypatch) -> None:
    held = kit.Capability(
        id="test.reads", service="Data & Rulebook", title="Reads", does="Reads a file",
        takes=Reads, run=lambda ctx, given: None, sample={"statement": str(uuid4())},
    )  # fmt: skip
    monkeypatch.setitem(all_capabilities(), held.id, held)
    add(ravi, name="ravis.csv")

    made = asha.post(
        "/files", files={"file": ("mine.csv", CSV)}, data={"for": "test.reads"}, headers=ORIGIN
    )

    assert made.headers["location"].startswith("/capabilities/test.reads?file=")
    page = asha.get(made.headers["location"]).text
    chosen = made.headers["location"].split("=")[1]
    assert f'value="{chosen}" selected' in page and "mine.csv" in page
    assert "ravis.csv" not in page and held.example["statement"] not in page
    elsewhere = asha.post(
        "/files", files={"file": ("m.csv", CSV)}, data={"for": "//evil.example"}, headers=ORIGIN
    )
    assert elsewhere.headers["location"] == "/files"


@pytest.mark.parametrize("left", [0, 5, 14, 27])
def test_a_content_that_was_cut_says_so_plainly(db, founder, settings, left):
    store.use(settings.finbuzz_data_dir)
    held = store._encrypt(b"words of a statement", founder.tenant_id, founder.id, "content")
    with pytest.raises(RuntimeError, match="damaged"):
        store._decrypt(held[:left], founder.tenant_id, founder.id, "content")
