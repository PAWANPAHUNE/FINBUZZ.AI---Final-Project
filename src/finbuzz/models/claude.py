"""Claude through the Agent SDK, on the founder's own plan and never on a paid account.

Before a run: the program must be signed in with a Claude plan. Claude says only in a reply
whether paid usage credits are off, so a small test message goes out before the first question.
During every run: the sign-in must not be an API key, only Finbuzz's own tools may be present, and
credits must still be off. Anything else stops the run.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import tempfile
import time
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKError,
    RateLimitEvent,
    ResultMessage,
    StreamEvent,
    SystemMessage,
    create_sdk_mcp_server,
    query,
    tool,
)
from pydantic import ValidationError

from finbuzz.core.secrets import redact
from finbuzz.models.contracts import (
    Limits,
    Model,
    ProviderError,
    Reply,
    Request,
    Tool,
    Usage,
    real_calls_allowed,
)  # fmt: skip

TIMEOUT_SECONDS = 600
MAX_TURNS = 12
SERVER = "finbuzz"
FORM_TOOL = "StructuredOutput"
PLANS = {"pro", "max", "team", "enterprise"}
CREDITS_ON = (
    "paid usage credits are turned on for your Claude account, so a run could be charged. "
    "Turn them off in Claude's usage settings, then press Go on now"
)
# Endings that would come back every time, so trying again would only use up the plan.
_WOULD_COME_BACK = {
    "error_max_turns": "Claude needed too many steps",
    "error_max_structured_output_retries": "Claude could not fill in the form",
}
# Claude Code reads these at its start. It then reports nothing about its use.
QUIET = {
    "DISABLE_TELEMETRY": "1", "DISABLE_ERROR_REPORTING": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
}  # fmt: skip
TEST = Request(
    task_class="check", system="Reply with one word.",
    messages=[{"role": "user", "content": "Reply with the word ready."}],
)  # fmt: skip


def signed_in_with_plan(program: str) -> bool:
    try:
        result = subprocess.run(
            [program, "auth", "status"], capture_output=True, text=True, timeout=30, check=False
        )
    except (subprocess.TimeoutExpired, OSError) as error:
        raise ProviderError("busy", "Claude's sign-in could not be checked") from error
    try:
        status = json.loads(result.stdout)
    except json.JSONDecodeError:
        return False
    return (
        status.get("loggedIn") is True
        and status.get("authMethod") == "claude.ai"
        and status.get("subscriptionType") in PLANS
    )


def _for_sdk(held: Tool):
    @tool(held.name, held.does, held.schema_for_model())
    async def run(values: dict) -> dict:
        # In a thread, because a tool may use the database.
        found = await asyncio.to_thread(lambda: held.run(held.takes.model_validate(values)))
        return {"content": [{"type": "text", "text": json.dumps(found, ensure_ascii=False)}]}

    return run


def as_prompt(messages: list[dict]) -> str:
    """One text for Claude. Earlier steps, perhaps by another model, come first.

    Claude Code reads "@/some/file" as a wish to attach that file. A space after the sign ends
    that, so no web page or document can bring a file of this computer into the conversation.
    """
    return _one_text(messages).replace("@", "@ ")


def _one_text(messages: list[dict]) -> str:
    if len(messages) == 1:
        return messages[0]["content"]
    lines = []
    for message in messages:
        for call in message.get("tool_calls") or ():
            asked = call["function"]
            lines.append(f"[tool used] {asked['name']} {asked['arguments']}")
        if message.get("content"):
            lines.append(f"[{message['role']}] {message['content']}")
    return "\n\n".join(lines)


def allowed_tools(request: Request) -> set[str]:
    """Finbuzz's own tools, and Claude's tool for filling in a form when a form was asked for."""
    names = {f"mcp__{SERVER}__{t.name}" for t in request.tools}
    return names | {FORM_TOOL} if request.answer else names


def check_start(data: dict, tools: set[str]) -> None:
    """Claude says what it loaded. Anything we did not give it means a wrong setup."""
    if data.get("apiKeySource") != "none":
        raise ProviderError("billing", "Claude is using an API key, which can be charged")
    extra = set(data.get("tools", ())) - tools
    servers = {s["name"] for s in data.get("mcp_servers", ())} - {SERVER}
    if extra or servers:
        raise ProviderError("setup", f"unexpected tools: {', '.join(sorted(extra | servers))}")


def limits_from(raw: dict) -> Limits:
    windows = raw.get("unifiedWindows") or {}
    used = {name: w.get("utilization") for name, w in windows.items()}
    return Limits(detail={"used": used, "credits_off": raw.get("overageStatus") == "rejected"})


class Claude:
    def __init__(self, program: str | None = None) -> None:
        self._program = program or shutil.which("claude") or ""
        self._credits_are_off = False

    def call(self, request: Request, model: Model, on_text: Callable[[str], None]) -> Reply:
        if not self._program or not signed_in_with_plan(self._program):
            raise ProviderError(
                "setup",
                "Claude Code is missing or not signed in with a plan. Run: claude auth login",
            )
        if not self._credits_are_off:
            self._ask(TEST, model, lambda _: None)
        return self._ask(request, model, on_text)

    def _ask(self, request: Request, model: Model, on_text: Callable[[str], None]) -> Reply:
        try:
            reply = self._session(request, model, on_text)
        except ProviderError as error:
            if error.problem == "billing":
                self._credits_are_off = False
            raise
        self._credits_are_off = True
        if model.id not in reply.model:
            raise ProviderError("setup", f"{reply.model} answered instead of {model.id}")
        if request.answer:
            try:
                request.answer.model_validate(reply.data)
            except ValidationError as error:
                raise ProviderError("bad_output", "the answer did not fit the form") from error
        return reply

    def _session(self, request: Request, model: Model, on_text: Callable[[str], None]) -> Reply:
        real_calls_allowed()
        with tempfile.TemporaryDirectory(prefix="finbuzz-claude-") as folder:
            options = self._options(request, model, folder)
            try:
                return asyncio.run(
                    asyncio.wait_for(self._run(request, options, on_text), TIMEOUT_SECONDS)
                )
            except TimeoutError as error:
                minutes = TIMEOUT_SECONDS // 60
                raise ProviderError(
                    "bad_output", f"Claude did not finish within {minutes} minutes"
                ) from error
            except (ClaudeSDKError, OSError) as error:
                raise ProviderError("busy", redact(str(error))[:500]) from error

    def _options(self, request: Request, model: Model, folder: str) -> ClaudeAgentOptions:
        names = [f"mcp__{SERVER}__{t.name}" for t in request.tools]
        tools = [_for_sdk(t) for t in request.tools]
        form = request.answer and {
            "type": "json_schema", "schema": request.answer.model_json_schema()
        }  # fmt: skip
        return ClaudeAgentOptions(
            system_prompt=request.system,
            model=model.id,
            effort=request.effort,
            cli_path=self._program,
            cwd=Path(folder),
            env=QUIET,
            tools=[],
            allowed_tools=names,
            mcp_servers={SERVER: create_sdk_mcp_server(SERVER, tools=tools)} if tools else {},
            setting_sources=[],
            max_turns=MAX_TURNS,
            include_partial_messages=True,
            output_format=form or None,
            # No copy of the conversation on the disk, no other servers, no commands.
            extra_args={
                "no-session-persistence": None,
                "strict-mcp-config": None,
                "disable-slash-commands": None,
            },
        )

    async def _run(self, request: Request, options: ClaudeAgentOptions, on_text) -> Reply:
        async def said() -> AsyncIterator[dict]:
            yield {
                "type": "user",
                "message": {"role": "user", "content": as_prompt(request.messages)},
            }

        async with aclosing(query(prompt=said(), options=options)) as messages:
            return await read(messages, allowed_tools(request), on_text)


async def read(messages, tools: set[str], on_text: Callable[[str], None]) -> Reply:
    started, first, text, limits, name = time.monotonic(), None, "", None, ""
    reply = None
    async for message in messages:
        if isinstance(message, SystemMessage) and message.subtype == "init":
            check_start(message.data, tools)
        elif isinstance(message, RateLimitEvent):
            limits = _allowed(message)
        elif isinstance(message, StreamEvent):
            delta = message.event.get("delta") or {}
            if message.event.get("type") == "message_start":
                text = ""
            if delta.get("type") == "text_delta":
                first = first if first is not None else _ms(started)
                text += delta["text"]
                on_text(text)
        elif isinstance(message, AssistantMessage):
            name = message.model
        elif isinstance(message, ResultMessage):
            reply = _finished(message, limits, name, first, _ms(started))
    # Read to the end, so the program closes by itself instead of being stopped.
    if reply is None:
        raise ProviderError("busy", "Claude stopped without an answer")
    return reply


def _allowed(message: RateLimitEvent) -> Limits:
    raw = message.rate_limit_info.raw
    limits = limits_from(raw)
    if raw.get("isUsingOverage") or not limits.detail["credits_off"]:
        raise ProviderError("billing", CREDITS_ON)
    if raw.get("status") == "rejected":
        until = raw.get("resetsAt")
        raise ProviderError(
            "limit", "your Claude plan's limit is used up for now",
            datetime.fromtimestamp(until, UTC) if until else None,
        )  # fmt: skip
    return limits


def _finished(
    message: ResultMessage, limits: Limits | None, name: str, first: int | None, ms: int
) -> Reply:
    if again := _WOULD_COME_BACK.get(message.subtype):
        raise ProviderError("bad_output", again)
    if message.is_error or message.subtype != "success":
        raise ProviderError("busy", redact(str(message.result or message.subtype))[:300])
    if limits is None:
        raise ProviderError("billing", "Claude did not say whether paid credits are off")
    used = message.usage or {}
    cached = used.get("cache_read_input_tokens", 0)
    return Reply(
        text=message.result or "", data=message.structured_output, limits=limits, model=name,
        usage=Usage(
            input_tokens=used.get("input_tokens", 0) + cached
            + used.get("cache_creation_input_tokens", 0),
            cached_tokens=cached, output_tokens=used.get("output_tokens", 0),
        ),
        list_price_usd=Decimal(str(message.total_cost_usd or 0)), first_token_ms=first, ms=ms,
    )  # fmt: skip


def _ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)
