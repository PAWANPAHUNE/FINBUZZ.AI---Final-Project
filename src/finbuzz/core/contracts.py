"""The shape of every result, so that a gap can never look like a value (data-contracts.md)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

Status = Literal[
    "ok", "partial", "missing", "stale", "not_entitled", "not_evaluable", "provider_error",
    "error", "blocked_unverified", "blocked_policy", "blocked_gate", "blocked_risk",
    "blocked_budget",
]  # fmt: skip
OutputClass = Literal["data", "calculation", "commentary", "security_opinion"]
Use = Literal[
    "store", "display_owner", "display_others", "ai_process", "derive", "redistribute",
    "paper_trading", "mcp_deliver", "external_ai",
]  # fmt: skip
HAS_VALUE = ("ok", "partial", "stale")
Gap = Literal[
    "missing", "not_entitled", "not_evaluable", "provider_error", "error", "blocked_unverified",
    "blocked_policy", "blocked_gate", "blocked_risk", "blocked_budget",
]  # fmt: skip
_CLASSES = ("data", "calculation", "commentary", "security_opinion")


class _Fixed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Rights(_Fixed):
    """What the source's terms allow. What nobody has confirmed is not allowed."""

    store: bool = False
    display_owner: bool = False
    display_others: bool = False
    ai_process: bool = False
    derive: bool = False
    redistribute: bool = False
    paper_trading: bool = False
    mcp_deliver: bool = False
    external_ai: bool = False
    delay_min: int = 0


class SourceRef(_Fixed):
    provider: str
    dataset: str
    retrieved_at: datetime
    licence_id: str
    rights: Rights
    hash: str = ""


def strictest(classes: Iterable[OutputClass]) -> OutputClass:
    return max(classes, key=_CLASSES.index)


def kind_of(sources: Iterable[SourceRef]) -> Literal["byok", "synthetic"]:
    """One made-up source makes the whole result made up."""
    return "synthetic" if any(s.provider == "synthetic" for s in sources) else "byok"


class Result(_Fixed):
    schema_version: Literal[1] = 1
    status: Status
    provenance_kind: Literal["licensed", "byok", "fixture", "synthetic"]
    reason_code: str = ""
    market: str
    payload: dict | None = None
    output_class: OutputClass
    sources: tuple[SourceRef, ...] = ()
    as_of: datetime
    capability: str
    run_id: str

    @model_validator(mode="after")
    def _no_hidden_gap(self) -> Self:
        if self.status in HAS_VALUE and (self.payload is None or not self.sources):
            raise ValueError("a value needs its content and at least one source")
        if self.status not in HAS_VALUE and self.payload is not None:
            raise ValueError(f"a result that is {self.status} may not carry a value")
        if self.status != "ok" and not self.reason_code:
            raise ValueError("say why the result is not ok")
        return self

    def for_use(self, use: Use) -> Result:
        """The same result if every source allows this use, otherwise one that says it does not."""
        if self.payload is None or all(getattr(s.rights, use) for s in self.sources):
            return self
        return self.model_copy(
            update={
                "status": "not_entitled", "reason_code": f"right_missing:{use}", "payload": None,
            }
        )  # fmt: skip


class NotHere(RuntimeError):
    """The original skills are not on this computer. `upstream` raises it."""
