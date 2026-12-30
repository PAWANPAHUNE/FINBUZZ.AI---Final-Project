"""A deterministic chat model that decides from the conversation it is shown.

It reads the trade parameters from the user's message, asks for a size, then orders exactly the
number of shares the sizing tool returned. It keeps no state of its own, so a new process that loads
the saved conversation behaves the same way. No network is used.
"""

import json
import re

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

PARAMS = re.compile(
    r"account (?P<account>[\d.]+), risk (?P<risk_pct>[\d.]+)%, entry (?P<entry>[\d.]+), stop (?P<stop>[\d.]+)"
)


def prompt_for(account: float, risk_pct: float, entry: float, stop: float) -> str:
    return (
        f"Size a RELIANCE trade (account {account}, risk {risk_pct}%, entry {entry}, "
        f"stop {stop}) and paper-buy it"
    )


class ReactiveModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "reactive-test-model"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next(messages))])

    def _next(self, messages) -> AIMessage:
        last = messages[-1]
        if isinstance(last, HumanMessage):
            found = PARAMS.search(str(last.content))
            args = {k: float(v) for k, v in found.groupdict().items()}
            return _call("position_size", args, "c1")
        if isinstance(last, ToolMessage) and last.name == "position_size":
            shares = json.loads(last.content)["shares"]
            return _call("place_paper_order", {"symbol": "RELIANCE", "shares": shares}, "c2")
        return AIMessage(content="Done.")


def _call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])
