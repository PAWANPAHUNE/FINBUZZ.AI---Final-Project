"""A form as a browser sees it: what stands in each box, what must be filled in, and what is sent.

page = Form(asha.get("/capabilities/risk.true_cost").text)
made = page.send(asha, price="1500", quantity="10")
"""

from __future__ import annotations

from html.parser import HTMLParser

from fastapi.testclient import TestClient
from httpx import Response

from .conftest import HOME


class Blocked(AssertionError):
    """The browser does not send the form: these boxes are marked as needed and are empty."""


class Form(HTMLParser):
    """The form of a service on a page. Other forms on it, such as an upload, are left alone."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.action, self.now, self.needed = "", {}, set()
        self.options: dict[str, list[str]] = {}
        self._inside = False
        self._select = self._area = None
        self.words: list[str] = []
        self.feed(html)
        self.text = " ".join(" ".join(self.words).split())

    def handle_starttag(self, tag: str, attrs: list) -> None:
        has = dict(attrs)
        if tag == "form":
            self._inside = "/capabilities/" in (has.get("action") or "")
            self.action = has["action"] if self._inside else self.action
        if not self._inside:
            return
        name = has.get("name")
        if name and "required" in has:
            self.needed.add(name)
        if tag == "input" and name:
            if has.get("type") == "checkbox":
                self.now[name] = "on" if "checked" in has else None
            else:
                self.now[name] = has.get("value") or ""
        elif tag == "textarea":
            self._area, self.now[name] = name, ""
        elif tag == "select":
            self._select, self.options[name] = name, []
        elif tag == "option" and self._select:
            value = has.get("value") or ""
            if not self.options[self._select] or "selected" in has:
                self.now[self._select] = value
            self.options[self._select].append(value)

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._inside = False
        elif tag == "select":
            self._select = None
        elif tag == "textarea":
            self._area = None

    def handle_data(self, data: str) -> None:
        if self._area:
            self.now[self._area] += data
        else:
            self.words.append(data)

    def sent(self, changes: dict[str, str | None]) -> dict[str, str]:
        unknown = changes.keys() - self.now.keys()
        assert not unknown, f"no such box: {sorted(unknown)}"
        values = {**self.now, **changes}
        for name, options in self.options.items():
            assert values[name] in options, f"{name} has no choice {values[name]!r}"
        if empty := sorted(n for n in self.needed if not (values[n] or "").strip()):
            raise Blocked(", ".join(empty))
        return {k: v for k, v in values.items() if v is not None}

    def send(self, client: TestClient, more: dict | None = None, **changes: str) -> Response:
        """`more` is for boxes with a dot in their name."""
        data = self.sent({**(more or {}), **changes})
        return client.post(self.action, data=data, headers={"Origin": HOME})


def open_form(client: TestClient, capability_id: str, **query: str) -> Form:
    reply = client.get(f"/capabilities/{capability_id}", params=query)
    assert reply.status_code == 200, reply.text
    return Form(reply.text)
