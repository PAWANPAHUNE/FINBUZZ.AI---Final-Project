"""The second engine: Deep Agents, trimmed so that a request fits Groq's free limit.

Taken out: its files, shell, own helpers, own summaries and long instructions. What stays is its
loop. Every model call goes through Finbuzz's gateway and every tool call through the desk, also
one for a tool that was never offered.
"""

from __future__ import annotations

import json
import os
from functools import cache
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool

from finbuzz.gym import talk
from finbuzz.gym.desk import Desk
from finbuzz.gym.engine import Kind, system_of, think
from finbuzz.models.contracts import Request

NAME, MODEL = "finbuzz", "gateway"
MOST_LOOPS = 200
FILES = frozenset(
    {"ls", "read_file", "write_file", "edit_file", "delete", "glob", "grep", "execute", "task",
     "write_todos"}
)  # fmt: skip


class _Chat(BaseChatModel):
    """Finbuzz's gateway in the shape that LangChain wants."""

    model_name: str = MODEL
    desk: Any
    kind: Any

    @property
    def _llm_type(self) -> str:
        return NAME

    def _get_ls_params(self, stop: list[str] | None = None, **more: Any) -> dict:
        return {"ls_provider": NAME, "ls_model_name": MODEL, "ls_model_type": "chat"}

    def bind_tools(self, tools: Any, **more: Any) -> _Chat:
        """What the framework wants to offer is not used: the desk alone says what there is."""
        return self

    def _generate(self, messages: list[BaseMessage], *_: Any, **__: Any) -> ChatResult:
        desk, kind = self.desk, self.kind
        system = f"{system_of(desk).text}\n\n{kind.rules}"

        def shape(some: list[dict], is_last: bool) -> Request:
            return Request(
                task_class=kind.task_class, system=system, messages=some,
                tools=() if is_last else desk.tools, privacy=desk.run.row["privacy"],
                max_output_tokens=kind.output, effort="medium",
            )  # fmt: skip

        turn = think(desk, kind, to_talk(messages), shape)
        wanted = () if turn.is_last else turn.said["tool_calls"]
        calls = [
            {"name": c["name"], "args": {"json": c["arguments"]}, "id": f"t{turn.number}c{n}"}
            for n, c in enumerate(wanted)
        ]
        made = AIMessage(content=turn.said["text"], tool_calls=calls)
        return ChatResult(generations=[ChatGeneration(message=made)])


class _ToDesk(AgentMiddleware):
    """Every tool call ends here. The framework never runs one itself."""

    def __init__(self, desk: Desk) -> None:
        super().__init__()
        self._desk = desk

    def wrap_tool_call(self, request: Any, handler: Any) -> ToolMessage:
        call = request.tool_call
        turn, place = map(int, call["id"].removeprefix("t").split("c"))
        # Its loop runs calls side by side. The desk takes them one by one, each at its own place.
        found = self._desk.do(turn, place, call["name"], call["args"].get("json", "{}"))
        return ToolMessage(
            content=json.dumps(found, ensure_ascii=False), tool_call_id=call["id"],
            name=call["name"],
        )  # fmt: skip


@cache
def _trim() -> None:
    from deepagents import (
        GeneralPurposeSubagentProfile,
        HarnessProfile,
        register_harness_profile,
    )

    register_harness_profile(
        NAME,
        HarnessProfile(
            excluded_tools=FILES, excluded_middleware=frozenset({"SummarizationMiddleware"}),
            general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
        ),
    )  # fmt: skip


class DeepEngine:
    def __init__(self, kind: Kind) -> None:
        self._kind = kind

    def go(self, desk: Desk, messages: list[dict]) -> tuple[str, list[dict]]:
        # LangSmith is a tracing service on the internet. The network guard would stop it as well.
        os.environ["LANGSMITH_TRACING"] = os.environ["LANGCHAIN_TRACING_V2"] = "false"
        from deepagents import create_deep_agent

        _trim()
        stand_ins = [
            StructuredTool.from_function(_never, name=t.name, description=t.does)
            for t in desk.tools
        ]
        graph = create_deep_agent(
            _Chat(desk=desk, kind=self._kind), tools=stand_ins, middleware=[_ToDesk(desk)]
        )
        done = graph.invoke(
            {"messages": to_chain(messages)}, {"recursion_limit": MOST_LOOPS, "max_concurrency": 1}
        )
        said = to_talk(done["messages"])
        return said[-1]["content"], said


def _never(json: str = "") -> str:
    raise RuntimeError("the desk does this")


def to_talk(messages: list[BaseMessage]) -> list[dict]:
    made = []
    for m in messages:
        if isinstance(m, SystemMessage):
            continue
        if isinstance(m, ToolMessage):
            made.append({"role": "tool", "tool_call_id": m.tool_call_id, "content": m.text})
        elif isinstance(m, AIMessage) and m.tool_calls:
            turn = int(m.tool_calls[0]["id"].removeprefix("t").split("c")[0])
            calls = [{"name": c["name"], "arguments": c["args"]["json"]} for c in m.tool_calls]
            made.append(talk.asked(turn, m.text, calls))
        else:
            role = "assistant" if isinstance(m, AIMessage) else "user"
            made.append({"role": role, "content": m.text})
    return made


def to_chain(messages: list[dict]) -> list[BaseMessage]:
    made: list[BaseMessage] = []
    for m in messages:
        if m["role"] == "user":
            made.append(HumanMessage(m["content"]))
        elif m["role"] == "tool":
            made.append(ToolMessage(content=m["content"], tool_call_id=m["tool_call_id"]))
        else:
            calls = [
                {"name": c["function"]["name"], "args": {"json": c["function"]["arguments"]},
                 "id": c["id"]}
                for c in m.get("tool_calls", ())
            ]  # fmt: skip
            made.append(AIMessage(content=m["content"], tool_calls=calls))
    return made
