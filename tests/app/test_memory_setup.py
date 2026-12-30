"""Restarts, a lost model, a lost extension, and how good the search is."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

import httpx
import psycopg
import pytest

from finbuzz.core import setup
from finbuzz.core.cluster import _program
from finbuzz.core.config import Settings
from finbuzz.core.db import Database
from finbuzz.core.setup import prepare
from finbuzz.memory import Entity, Link, Space, embed, get_model, quality, recall, remember
from finbuzz.memory import search as finder
from finbuzz.memory.places import places
from finbuzz.memory.store import versions
from finbuzz.models import catalog
from finbuzz.models.claude import Claude
from finbuzz.models.contracts import Request

from .conftest import member
from .memory_help import Meaning, home, use  # noqa: F401

HERE = Path(__file__).resolve().parents[2]


def test_notes_survive_a_crash_and_a_change_of_model(home, monkeypatch) -> None:  # noqa: F811
    folder = Path(tempfile.mkdtemp(prefix="fb-", dir="/tmp"))
    own = Settings(_env_file=None, finbuzz_data_dir=folder)
    try:
        prepare(own)
        with psycopg.connect(own.owner_url, autocommit=True) as owner:
            tenant = member(own, owner, "founder@example.com").tenant_id
        db = Database(own.worker_url)
        db.open()
        link = Link(Entity("person", "Asha Rao"), "promoter of", Entity("company", "Vayu Power"))
        note = remember(Space(db, tenant), "temporal", "Vayu has heavy borrowing", origin="you",
                        links=[link])  # fmt: skip
        # The power fails: the server gets no time to put anything in order.
        stop = [_program("pg_ctl"), "-D", str(own.cluster.data), "-m", "immediate", "-w", "stop"]
        subprocess.run(stop, check=True, capture_output=True)
        db.close()
        prepare(own)
        use(monkeypatch, Meaning("another@9"))
        db = Database(own.worker_url)
        db.open()
        me = Space(db, tenant)
        assert recall(me, "firms in debt").found[0].id == note.id
        assert len(versions(me, note.id)) == 1
        assert recall(me, "promoter of Vayu Power", ways=["links"]).found[0].id == note.id
        db.close()
    finally:
        own.cluster.stop()
        shutil.rmtree(folder)


def test_setup_says_how_to_get_the_missing_extension() -> None:
    class Bare:
        def execute(self, _):
            return self

        def fetchone(self):
            return None

    with pytest.raises(RuntimeError, match="docs/setup.md"):
        setup._need_vectors(Bare())


def made_up(folder: Path, body: bytes = b"model") -> embed.ModelFile:
    return embed.ModelFile(
        id="made@1", repo="someone/made", revision="abc", onnx="m.onnx",
        files={"onnx/m.onnx": hashlib.sha256(body).hexdigest()},
    )  # fmt: skip


def test_the_model_file_is_checked_and_put_in_place_whole(tmp_path) -> None:
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(200, content=b"model")

    client = httpx.Client(transport=httpx.MockTransport(answer))
    folder = get_model.fetch(made_up(tmp_path), tmp_path, client)
    assert (folder / "m.onnx").read_bytes() == b"model"
    assert asked == ["https://huggingface.co/someone/made/resolve/abc/onnx/m.onnx"]
    get_model.fetch(made_up(tmp_path), tmp_path, client)
    assert len(asked) == 1


def test_a_wrong_model_file_is_thrown_away(tmp_path) -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, text="bad")))
    with pytest.raises(get_model.WrongFile):
        get_model.fetch(made_up(tmp_path), tmp_path, client)
    assert list(tmp_path.iterdir()) == []


def test_without_internet_the_download_says_so(home, monkeypatch, capsys) -> None:  # noqa: F811
    def down(*_, **__):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(get_model, "fetch", down)
    assert get_model.main() == 1 and "goes on working by words" in capsys.readouterr().err


def test_a_damaged_model_is_not_used(tmp_path, monkeypatch, caplog) -> None:
    monkeypatch.setenv("FINBUZZ_DATA_DIR", str(tmp_path))
    places.cache_clear()
    embed._load.cache_clear()
    try:
        assert embed.embedder() is None
        folder = places().models / embed.CHOSEN.folder
        folder.mkdir(parents=True)
        for path in embed.CHOSEN.files:
            (folder / Path(path).name).write_text("cut off")
        assert embed.embedder() is None and "damaged" in caplog.text
    finally:
        places.cache_clear()
        embed._load.cache_clear()


def test_claude_keeps_no_copy_of_a_conversation_on_the_disk() -> None:
    request = Request(task_class="critical", system="s", messages=[])
    held = Claude.__new__(Claude)
    held._program = "claude"
    options = held._options(request, catalog.CLAUDE_STRONG, "/tmp")
    assert "no-session-persistence" in options.extra_args


# Search quality


@pytest.fixture
def me(db, founder) -> Space:
    return Space(db, founder.tenant_id)


@pytest.fixture
def real_model(monkeypatch, tmp_path):
    """The model of this working copy. The rest of the memory folders stay apart."""
    folder = HERE / "var" / "models" / embed.CHOSEN.folder
    if not folder.is_dir():
        pytest.skip("the search model is not here: python -m finbuzz.memory.get_model")
    embed._load.cache_clear()
    held = embed.Local(embed.CHOSEN, folder)
    monkeypatch.setattr(embed, "embedder", lambda: held)


def by_method(report: quality.Report) -> dict[str, quality.Score]:
    return {s.method: s for s in report.scores if s.kind == "all"}


def test_search_among_a_thousand_notes_with_the_real_model(me, real_model, owner) -> None:
    """The numbers in experiments/e8_embeddings/README.md, with room for one lost question."""
    # The worst case: PostgreSQL counted when there was one note. This once took minutes.
    remember(me, "semantic", "The only note", origin="you", fill=False)
    owner.execute("ANALYZE")
    report = quality.measure(me, among=1000)
    held = by_method(report)
    assert report.held == 1000 and held[quality.ALL].asked == 26
    assert held[quality.ALL].top >= 20 / 26
    assert held[quality.ALL].top >= held["meaning"].top - 1 / 26
    assert held[quality.ALL].top > 2 * max(held["words"].top, held["links"].top)
    assert report.quiet[quality.ALL][0] >= 4


def test_the_labelled_set_works_without_the_model(me, monkeypatch) -> None:
    use(monkeypatch, None)
    report = quality.measure(me)
    assert "get_model" in report.notes[0]
    held = by_method(report)
    assert held["meaning"].top == 0 and held[quality.ALL].top >= held["words"].top > 0.2


def test_the_measure_itself() -> None:
    got = finder.measure([1, 2, None, 6], top=5)
    assert got["top"] == 0.5 and got["mrr"] == pytest.approx((1 + 1 / 2 + 1 / 6) / 4)


def test_a_place_in_two_lists_beats_one_first_place() -> None:
    from uuid import UUID

    a, b = (UUID(int=1), 1), (UUID(int=2), 1)
    [first, second] = finder.merge({"words": {a: 1}, "meaning": {b: 2}, "links": {b: 3}})
    assert first[0] == b and first[2] == ("meaning", "links") and second[0] == a
