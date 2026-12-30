"""A stand-in provider. Results made with it are never called real."""

from __future__ import annotations

from collections.abc import Callable

from finbuzz.models.contracts import Model, ProviderError, Reply, Request


class Fake:
    """Gives the next scripted reply; an exception in the script is raised."""

    def __init__(self, *script: Reply | ProviderError | str | Callable) -> None:
        self.script = list(script)
        self.seen: list[tuple[Model, Request]] = []

    def call(self, request: Request, model: Model, on_text: Callable[[str], None]) -> Reply:
        self.seen.append((model, request))
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if callable(item) and not isinstance(item, Exception):
            item = item(request)
        if isinstance(item, Exception):
            raise item
        reply = item if isinstance(item, Reply) else Reply(text=item)
        on_text(reply.text)
        return reply
