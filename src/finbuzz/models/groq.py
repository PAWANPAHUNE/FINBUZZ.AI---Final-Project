"""Groq, called through LiteLLM. Finbuzz's gateway decides; LiteLLM only carries the request."""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from pydantic import ValidationError

from finbuzz.core.secrets import redact
from finbuzz.models.contracts import (
    NO_KEY,
    Limits,
    Model,
    ProviderError,
    Reply,
    Request,
    ToolCall,
    Usage,
    real_calls_allowed,
)

# Without the first line LiteLLM copies all of .env into this program's environment.
os.environ["LITELLM_MODE"] = "PRODUCTION"
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"

TIMEOUT_SECONDS = 60
_WAIT = re.compile(r"(?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)s)?(?:([\d.]+)ms)?$")
_LIMITS = {
    "RPM": "requests a minute", "RPD": "requests a day",
    "TPM": "tokens a minute", "TPD": "tokens a day",
}  # fmt: skip
_WHICH = re.compile(rf"\(({'|'.join(_LIMITS)})\)")
_TRY_AGAIN = re.compile(r"try again in ([\dhms.]+[a-z])")


def seconds(text: str) -> float:
    """Reads Groq's own form of a wait, such as 14m24s or 57.6s."""
    found = _WAIT.match(text.strip())
    if not found or not any(found.groups()):
        return 0.0
    hours, minutes, secs, millis = (float(g or 0) for g in found.groups())
    return hours * 3600 + minutes * 60 + secs + millis / 1000


def limits_from(headers: dict) -> Limits:
    def number(name: str) -> int | None:
        value = headers.get(f"x-ratelimit-{name}")
        return int(value) if value and str(value).isdigit() else None

    return Limits(
        requests_left=number("remaining-requests"), requests_limit=number("limit-requests"),
        tokens_left=number("remaining-tokens"), tokens_limit=number("limit-tokens"),
    )  # fmt: skip


def _strict(schema: object) -> object:
    """Groq's strict mode wants every field required and no extra fields, at every level."""
    if isinstance(schema, list):
        return [_strict(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: _strict(v) for k, v in schema.items() if k not in ("title", "default")}
    if out.get("type") == "object" and "properties" in schema:
        out["properties"] = {k: _strict(v) for k, v in schema["properties"].items()}
        out |= {"additionalProperties": False, "required": list(out["properties"])}
    return out


def payload(request: Request, model: Model) -> dict:
    """The fixed part comes first, so Groq can reuse it from its cache."""
    body: dict = {
        "model": f"groq/{model.id}",
        "messages": [{"role": "system", "content": request.system}, *request.messages],
        "max_completion_tokens": request.max_output_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
        "temperature": 0,
    }
    if "gpt-oss" in model.id:
        body["reasoning_effort"] = request.effort
    if request.tools:
        body["tools"] = [
            {"type": "function", "function": {
                "name": t.name, "description": t.does, "parameters": t.schema_for_model()}}
            for t in request.tools
        ]  # fmt: skip
    if request.answer:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": request.answer.__name__,
                "strict": True,
                "schema": _strict(request.answer.model_json_schema()),
            },
        }
    return body


def _problem(error: Exception) -> ProviderError:
    text = redact(str(error))[:500]
    status = getattr(error, "status_code", None)
    if status == 429:
        wait = _TRY_AGAIN.search(text)
        until = datetime.now(UTC) + timedelta(seconds=seconds(wait[1]) + 1) if wait else None
        which = _WHICH.search(text)
        said = _LIMITS[which[1]] if which else "requests"
        return ProviderError("limit", f"too many {said}", until)
    if status in (401, 403):
        return ProviderError("bad_key", "Groq did not accept the key saved on this computer")
    if status in (400, 404, 413, 422):
        said = text.lower()
        kind = "bad_output" if "generat" in said or "tool" in said else "refused"
        return ProviderError(kind, text)
    if "tool_use_failed" in text or "failed_generation" in text:
        # Inside a stream it comes without a status. Asking the same again would fail again.
        return ProviderError("bad_output", text)
    return ProviderError("busy", text)


class Groq:
    def __init__(self, key: str) -> None:
        self._key = key

    def call(self, request: Request, model: Model, on_text: Callable[[str], None]) -> Reply:
        if not self._key:
            raise ProviderError("bad_key", NO_KEY)
        real_calls_allowed()
        import litellm

        started = time.monotonic()
        try:
            stream = litellm.completion(
                **payload(request, model), api_key=self._key, num_retries=0, timeout=TIMEOUT_SECONDS
            )
            return self._read(stream, request, model, on_text, started)
        except ProviderError:
            raise
        except Exception as error:  # LiteLLM raises many kinds; each becomes one of ours.
            raise _problem(error) from error

    def _read(self, stream, request, model, on_text, started: float) -> Reply:
        text, calls, usage, first = "", {}, None, None
        for chunk in stream:
            usage = getattr(chunk, "usage", None) or usage
            for choice in chunk.choices:
                if first is None and (choice.delta.content or choice.delta.tool_calls):
                    first = _ms(started)
                if choice.delta.content:
                    text += choice.delta.content
                    on_text(text)
                for part in choice.delta.tool_calls or ():
                    held = calls.setdefault(part.index, {"id": "", "name": "", "arguments": ""})
                    held["id"] = part.id or held["id"]
                    held["name"] = part.function.name or held["name"]
                    held["arguments"] += part.function.arguments or ""
        headers = getattr(stream, "_response_headers", None) or {}
        details = getattr(usage, "prompt_tokens_details", None)
        used = Usage(
            input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            cached_tokens=getattr(details, "cached_tokens", 0) or 0,
            output_tokens=getattr(usage, "completion_tokens", 0) or 0,
        )
        return Reply(
            text=text, tool_calls=tuple(ToolCall(**c) for c in calls.values()),
            data=_checked(request, text) if request.answer else None,
            usage=used, limits=limits_from(dict(headers)), first_token_ms=first, ms=_ms(started),
            list_price_usd=list_price(model, used),
        )  # fmt: skip


def _checked(request: Request, text: str) -> dict:
    try:
        return request.answer.model_validate_json(text).model_dump(mode="json")
    except ValidationError as error:
        raise ProviderError(
            "bad_output", f"the answer did not fit the form ({error.error_count()} problems)"
        ) from error


def list_price(model: Model, used: Usage) -> Decimal:
    """What this call would cost on Groq's paid plan. On the free plan nothing is charged."""
    import litellm

    price = litellm.model_cost.get(f"groq/{model.id}")
    if not price:
        return Decimal(0)
    fresh = used.input_tokens - used.cached_tokens
    cached = price.get("cache_read_input_token_cost") or price["input_cost_per_token"]
    total = (
        fresh * price["input_cost_per_token"]
        + used.cached_tokens * cached
        + used.output_tokens * price["output_cost_per_token"]
    )
    return Decimal(str(round(total, 8)))


def _ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)
