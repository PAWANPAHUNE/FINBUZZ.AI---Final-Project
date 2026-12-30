from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient
from guides.model import load
from guides.tracker import tracker

from finbuzz.capabilities.catalogue import NOT_PART

from .conftest import HOME

KEYS = {i.key for i in tracker(load(Path(__file__).resolve().parents[2]))} - NOT_PART


def test_all_items_are_listed_with_status_and_part(asha: TestClient) -> None:
    items = asha.get("/api/items").json()["items"]

    assert {i["key"] for i in items} == KEYS
    assert len(items) == len(KEYS) == 333, "334 of the inventory, without the server for others"
    assert all(i["status"] and i["part"] in range(1, 14) and i["service"] for i in items)


def test_the_page_shows_every_item(asha: TestClient) -> None:
    page = asha.get("/items").text

    assert len(re.findall(r'<tr data-item="', page)) == len(KEYS)


def test_filters_narrow_the_list(asha: TestClient) -> None:
    def keys(query: str) -> set[str]:
        return {i["key"] for i in asha.get(f"/api/items?{query}").json()["items"]}

    assert "skill:vcp-screener" in keys("q=VCP")
    assert keys("inventory=ideas") == {k for k in KEYS if k.startswith("N-")}
    assert keys("q=vcp&inventory=ideas") <= keys("inventory=ideas")
    assert keys("q=zzzz") == set()
    assert asha.get("/items?q=zzzz").status_code == 200


def test_an_item_page_opens_for_every_kind(asha: TestClient) -> None:
    for key in ("N-01", "skill:vcp-screener", "X-DIV-07"):
        assert asha.get(f"/items/{key}").status_code == 200
    assert asha.get("/items/nothing").status_code == 404
    assert asha.get("/api/items/nothing").status_code == 404


def test_a_note_cannot_carry_code_into_the_page(asha: TestClient) -> None:
    asha.post("/items/N-01", data={"note": "<script>x</script>"}, headers={"Origin": HOME})

    assert "<script>x" not in asha.get("/items/N-01").text


def test_a_very_long_note_is_refused(asha: TestClient) -> None:
    reply = asha.post("/items/N-01", data={"note": "x" * 5001}, headers={"Origin": HOME})

    assert reply.status_code == 422


def test_a_saved_note_and_a_sign_in_appear_in_the_activity_log(asha: TestClient) -> None:
    asha.post("/items/N-01", data={"note": "a"}, headers={"Origin": HOME})
    actions = [e["action"] for e in asha.get("/api/activity").json()["events"]]

    assert actions == ["note.save", "sign_in"]


def test_pages_may_only_load_their_own_files(asha: TestClient) -> None:
    reply = asha.get("/items")

    assert "default-src 'self'" in reply.headers["content-security-policy"]
    assert "http" not in " ".join(re.findall(r'(?:src|href)="([^"]+)"', reply.text))
