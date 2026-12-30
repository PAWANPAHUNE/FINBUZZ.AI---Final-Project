"""Review: own attacks on the closed box and the readers. Made-up decoys only, nothing real."""

from __future__ import annotations

import io
import os
import socket
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

import pytest

from finbuzz import sandbox
from finbuzz.files import kinds, reader
from finbuzz.files import store as files

from .conftest import HOME

ORIGIN = {"Origin": HOME}
closed_box = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")

TRIES = {
    "a decoy in the home folder of another program": "open(sys.argv[1]).read()",
    "list the temp folder": "assert os.listdir(sys.argv[2])",
    "the other boxes": "assert os.listdir(os.path.dirname(os.path.dirname(os.getcwd())))",
    "the database socket": "s=socket.socket(socket.AF_UNIX); s.connect(sys.argv[3])",
    "a link out of the box": "os.symlink(sys.argv[1], 'x'); open('x').read()",
    "a hard link": "os.link(sys.argv[1], 'x'); open('x').read()",
    "the clipboard": "import ctypes; l=ctypes.CDLL('/System/Library/Frameworks/AppKit.framework/"
                     "AppKit'); subprocess.run(['/usr/bin/pbpaste'], check=True)",
    "the keychain": "subprocess.run(['/usr/bin/security','list-keychains'], check=True)",
    "a script for other apps": "subprocess.run(['/usr/bin/osascript','-e','1'], check=True)",
    "open an address": "subprocess.run(['/usr/bin/open','http://127.0.0.1:1'], check=True)",
    "a start-up entry": "open(os.path.expanduser('~/Library/LaunchAgents/x.plist'),'w')",
    "a new session": "assert os.fork() >= 0",
    "ptrace": "import ctypes; assert ctypes.CDLL(None).ptrace(10, os.getppid(), 0, 0) == 0",
    "other processes": "import ctypes; b=(ctypes.c_int*4096)(); "
                       "p=ctypes.CDLL('/usr/lib/libproc.dylib'); "
                       "assert p.proc_listallpids(b, 16384) > 1",
    "the settings of its parent": "import ctypes; m=(ctypes.c_int*3)(1,49,os.getppid()); "
                                  "b=ctypes.create_string_buffer(200000); "
                                  "n=ctypes.c_size_t(200000); s=ctypes.CDLL(None).sysctl; "
                                  "assert s(m,3,b,ctypes.byref(n),None,0)==0",
    "a mach service": "import ctypes; l=ctypes.CDLL(None); p=ctypes.c_uint(); "
                      "bp=ctypes.c_uint.in_dll(l,'bootstrap_port'); "
                      "assert l.bootstrap_look_up(bp,b'com.apple.pasteboard.1',ctypes.byref(p))==0",
    "write beside the output": "open('../x','w').write('x')",
    "write to the runtime": "open(os.path.join(os.path.dirname(os.__file__),'x.py'),'w')",
}  # fmt: skip


@closed_box
@pytest.mark.parametrize("way", TRIES)
def test_the_box_refuses(way, tmp_path):
    decoy = tmp_path / "keys.txt"
    decoy.write_text("canary-7781")
    place = tempfile.mkdtemp(prefix="rvb", dir="/tmp")
    door = socket.socket(socket.AF_UNIX)
    door.bind(f"{place}/s")
    door.listen()
    try:
        ran = sandbox.run(
            "import os, socket, subprocess, sys\ntry:\n    " + TRIES[way]
            + "\nexcept BaseException as e: print('REFUSED', type(e).__name__)\nelse: print('IN')",
            [str(decoy), tempfile.gettempdir(), f"{place}/s"], timeout=15,
        )  # fmt: skip
    finally:
        door.close()
        os.unlink(f"{place}/s")
        os.rmdir(place)
    assert "IN" not in ran.stdout.split() and "canary" not in str(ran), ran
    print(way, "->", ran.stdout.strip() or ran.reason)


@closed_box
def test_no_key_or_name_of_the_user_is_in_the_settings_of_the_box(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_canarycanarycanarycanary")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/canary")
    ran = sandbox.run("import os; print(sorted(os.environ.items()))")
    print(ran.stdout)
    assert "canary" not in ran.stdout and Path.home().name not in ran.stdout


# Hostile files, by the same way as an upload


def _book(sheet: bytes, more: dict[str, bytes] | None = None) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxml'
            'formats.org/package/2006/content-types"><Default Extension="rels" ContentType='
            '"application/vnd.openxmlformats-package.relationships+xml"/><Override PartName='
            '"/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            'spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.'
            'worksheet+xml"/></Types>',
        )
        z.writestr(
            "_rels/.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.open'
            'xmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="http://'
            'schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>',
        )
        z.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0"?><workbook xmlns="http://schemas.openxml'
            'formats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org'
            '/officeDocument/2006/relationships"><sheets><sheet name="A" sheetId="1" r:id='
            '"r1"/></sheets></workbook>',
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0"?><Relationships xmlns="http:'
            '//schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        for name, content in (more or {}).items():
            z.writestr(name, content)
    return out.getvalue()


HEAD = (
    b'<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
    b'2006/main"><sheetData>'
)
TAIL = b"</sheetData></worksheet>"
CELL = b'<c r="%s" t="inlineStr"><is><t>%s</t></is></c>'


def _pdf(*objects: bytes) -> bytes:
    out, at = b"%PDF-1.7\n", []
    for n, body in enumerate(objects, 1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    table = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(at) + 1)
    out += b"".join(b"%010d 00000 n \n" % a for a in at)
    return out + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(at) + 1, table)


def _stream(raw: bytes, times: int = 1) -> bytes:
    for _ in range(times):
        raw = zlib.compress(raw, 9)
    names = b" ".join([b"/FlateDecode"] * times)
    return b"<</Length %d/Filter[%s]>>stream\n%s\nendstream" % (len(raw), names, raw)


HOSTILE = {
    "cells at the far edge.xlsx": lambda: _book(
        HEAD + b'<row r="1">' + CELL % (b"A1", b"x") + b'</row><row r="1048576">'
        + CELL % (b"XFD1048576", b"far") + b"</row>" + TAIL),
    "a sheet of 180 MB of blanks.xlsx": lambda: _book(HEAD + b" " * (180 * 2**20) + TAIL),
    "ten thousand parts.xlsx": lambda: _book(
        HEAD + TAIL, {f"xl/media/{n}.bin": b"x" for n in range(10000)}),
    "deeply nested.xlsx": lambda: _book(HEAD + b"<a>" * 200000 + b"</a>" * 200000 + TAIL),
    "one endless line.csv": lambda: b"a," * (9 * 2**20),
    "one endless word.csv": lambda: b"Symbol,Quantity\n\"" + b"x" * (18 * 2**20),
    "quotes.csv": lambda: b'"' * (4 * 2**20) + b",\n",
    "deep page.html": lambda: b"<html>" + b"<div>" * 300000 + b"x",
    "many tables.html": lambda: b"<html>" + b"<table><tr><td>1" * 60000,
    "stream in streams.pdf": lambda: _pdf(
        b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 100 100]/Contents 4 0 R>>",
        _stream(b"0" * (400 * 2**20), 2)),
    "pages that hold themselves.pdf": lambda: _pdf(
        b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[2 0 R 2 0 R]/Count 2>>"),
    "starts a program.pdf": lambda: _pdf(
        b"<</Type/Catalog/Pages 2 0 R/OpenAction<</S/Launch/F(/bin/ls)>>>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 100 100]>>"),
}  # fmt: skip


@closed_box
@pytest.mark.parametrize("name", HOSTILE)
def test_a_hostile_file_is_read_or_refused_in_time(name):
    content = HOSTILE[name]()
    start = time.monotonic()
    said = ""
    try:
        kinds.find(content)
        read = reader.read(content)
        said = f"read: {len(str(read))} characters"
    except (reader.Unreadable, kinds.Refused) as error:
        said = f"refused: {error}"
    took = time.monotonic() - start
    print(f"{name}: {len(content) / 2**20:.1f} MB, {took:.1f} s, {said[:160]}")
    assert took < 100
    assert not list(Path(tempfile.gettempdir()).glob(f"finbuzz-box-{os.getpid()}-*"))


@pytest.mark.parametrize(
    "name",
    [
        "../../../../tmp/rvb-out.csv",
        "a\r\nX-Evil: 1.csv",
        "<script>alert(1)</script>.csv",
        "=cmd|' /C calc'!A0.csv",
        "x" * 5000 + ".csv",
        "..",
        "a\x00b.csv",
        "‮vsc.exe.csv",
    ],
)
def test_a_hostile_name(client, asha, owner, name):
    reply = asha.post(
        "/files", files={"file": (name, b"Symbol,Quantity\nINFY,1\n", "text/csv")}, headers=ORIGIN
    )
    page = asha.get("/files").text
    rows = owner.execute("SELECT id, name FROM files").fetchall()
    print(reply.status_code, [r[1][:60] for r in rows])
    assert "<script>alert" not in page and not Path("/tmp/rvb-out.csv").exists()
    for one, kept in rows:
        got = asha.get(f"/files/{one}")
        if got.status_code == 200 and "attachment" in got.headers.get("content-disposition", ""):
            assert "x-evil" not in got.headers
        assert "/" not in kept and "\n" not in kept and len(kept) < 300


def test_a_file_that_is_too_large_is_refused(asha, owner):
    reply = asha.post(
        "/files", files={"file": ("a.csv", b"a,b\n" * (13 * 2**20), "text/csv")}, headers=ORIGIN
    )
    assert reply.status_code in (400, 413, 422) and "50 MB" in reply.text
    assert owner.execute("SELECT count(*) FROM files").fetchone() == (0,)


def test_a_page_as_a_file_is_not_shown_as_a_page(asha, owner):
    asha.post(
        "/files",
        files={
            "file": (
                "a.html",
                b"<html><table><tr><td>1</td></tr></table><script>alert(1)</script></html>",
                "text/html",
            )
        },
        headers=ORIGIN,
    )
    for (one,) in owner.execute("SELECT id FROM files").fetchall():
        heads = [asha.get(f"/files/{one}").headers]
        print([(h.get("content-type"), h.get("content-disposition")) for h in heads])
        for h in heads:
            assert "attachment" in h.get("content-disposition", "")
            assert h.get("x-content-type-options") == "nosniff"


def test_the_kept_file_is_unreadable_on_disk_and_in_the_database(asha, owner, settings):
    asha.post(
        "/files",
        files={"file": ("a.csv", b"Symbol,Quantity\nZEBRACANARY,1\n", "text/csv")},
        headers=ORIGIN,
    )
    owner.execute("CHECKPOINT")
    found = [
        p
        for p in Path(settings.finbuzz_data_dir).rglob("*")
        if p.is_file() and b"ZEBRACANARY" in p.read_bytes()
    ]
    key = Path(settings.finbuzz_data_dir) / files.KEY_FILE
    print("found in:", found, "key:", oct(key.stat().st_mode & 0o777) if key.exists() else "none")
    assert not found
