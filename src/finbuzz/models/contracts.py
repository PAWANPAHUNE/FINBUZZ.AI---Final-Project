"""What goes into and comes out of a model call, the same for every provider."""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

Privacy = Literal["public", "personal"]
Basis = Literal["free", "plan", "paid"]
Problem = Literal["limit", "busy", "bad_key", "billing", "bad_output", "refused", "setup", "locked"]


class Model(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    provider: str
    basis: Basis
    sees: frozenset[Privacy]
    max_input_tokens: int = 100_000
    max_call_usd: Decimal = Decimal(0)
    # A free account that suddenly has a far bigger daily limit has become a paid one.
    free_requests_a_day: int | None = None


class Tool(BaseModel):
    """An action a model may call. `run` gets the checked values and returns plain data."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    name: str
    does: str
    takes: type[BaseModel]
    run: Callable[[Any], dict]

    def schema_for_model(self) -> dict:
        schema = self.takes.model_json_schema()
        schema.pop("title", None)
        return {**schema, "additionalProperties": False}


class Request(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    task_class: str
    system: str
    messages: list[dict]
    tools: tuple[Tool, ...] = ()
    answer: type[BaseModel] | None = None
    privacy: Privacy = "public"
    background: bool = False
    max_output_tokens: int = 1500
    effort: Literal["low", "medium", "high"] = "low"
    only: str | None = None
    """An exam names the one model it is testing."""
    window: int | None = None
    """The most tokens the asker lets one request have, when that is less than the model takes."""


class Usage(BaseModel):
    model_config = ConfigDict(frozen=True)

    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0


class Limits(BaseModel):
    """What a provider said is left, in its own reply."""

    model_config = ConfigDict(frozen=True)

    requests_left: int | None = None
    requests_limit: int | None = None
    tokens_left: int | None = None
    tokens_limit: int | None = None
    detail: dict = {}


class ToolCall(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    arguments: str


class Reply(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str = ""
    data: dict | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage = Usage()
    limits: Limits | None = None
    list_price_usd: Decimal = Decimal(0)
    first_token_ms: int | None = None
    ms: int = 0
    # Filled in by the gateway.
    provider: str = ""
    model: str = ""
    basis: Basis = "free"
    qualified: bool = False
    window: int = 0
    """The most tokens this request could have had."""


NO_MODELS = "FINBUZZ_NO_MODELS"
LOCKED = "The AI models are switched off on this computer, so no agent can work now"
NO_KEY = "Groq's free models need a key, and none is saved on this computer"


class ProviderError(Exception):
    def __init__(self, problem: Problem, detail: str, until: datetime | None = None) -> None:
        super().__init__(detail)
        self.problem = problem
        self.detail = detail
        self.until = until


def real_calls_allowed() -> None:
    """Called right before a request leaves for a real model. A builder's shell sets the lock."""
    if os.environ.get(NO_MODELS):
        raise ProviderError("locked", LOCKED)


ONLY_YOU = (
    "this part asks an AI, and only you start that. Finbuzz was renewing this answer by itself, so "
    "ask for it anew"
)


class Paused(Exception):
    """Nobody suitable can answer now. The work is saved and may go on later."""

    def __init__(self, reason_code: str, reason: str, resume_at: datetime | None) -> None:
        super().__init__(reason)
        self.reason_code = reason_code
        self.resume_at = resume_at


class Provider(Protocol):
    def call(self, request: Request, model: Model, on_text: Callable[[str], None]) -> Reply: ...
