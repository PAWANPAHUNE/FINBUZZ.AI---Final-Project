"""One phase of a run, in its own process: `run.py <runtime> <start|approve|reject> <db> <ledger>`.

`start` runs until the approval stop. `approve` and `reject` resume from the saved checkpoint
in a new process, with a model that has lost its place in the script.
"""

import json
import sys

runtime, phase, db, ledger = sys.argv[1:5]
PARAMS = [float(x) for x in (sys.argv[5:9] or [1_000_000, 1, 2500, 2450])]

import os  # noqa: E402

os.environ["E3_LEDGER"] = ledger
os.environ.update({"LANGSMITH_TRACING": "false", "LANGCHAIN_TRACING_V2": "false"})

import sqlite3  # noqa: E402

from langgraph.checkpoint.sqlite import SqliteSaver  # noqa: E402
from langgraph.types import Command  # noqa: E402
from scripted_model import ReactiveModel, prompt_for  # noqa: E402
from tools import place_paper_order, position_size  # noqa: E402

THREAD = {"configurable": {"thread_id": "t1"}}
TOOLS = [position_size, place_paper_order]
APPROVAL = {"place_paper_order": True}


def build(model, saver):
    if runtime == "langgraph":
        from langchain.agents import create_agent
        from langchain.agents.middleware import HumanInTheLoopMiddleware

        return create_agent(
            model,
            TOOLS,
            middleware=[HumanInTheLoopMiddleware(interrupt_on=APPROVAL)],
            checkpointer=saver,
        )
    from deepagents import create_deep_agent

    return create_deep_agent(model=model, tools=TOOLS, interrupt_on=APPROVAL, checkpointer=saver)


def tool_names(result) -> list[str]:
    return [m.name for m in result["messages"] if m.type == "tool"]


saver = SqliteSaver(sqlite3.connect(db, check_same_thread=False))
if phase == "start":
    agent = build(ReactiveModel(), saver)
    result = agent.invoke({"messages": [("user", prompt_for(*PARAMS))]}, THREAD)
else:
    agent = build(ReactiveModel(), saver)  # a new process and a new model; the history is the checkpoint
    decision = {"type": "approve"} if phase == "approve" else {"type": "reject", "message": "no"}
    result = agent.invoke(Command(resume={"decisions": [decision]}), THREAD)

print(
    json.dumps(
        {
            "runtime": runtime,
            "phase": phase,
            "stopped_for_approval": "__interrupt__" in result,
            "pending": [
                {"name": a["name"], "args": a["args"]}
                for item in result.get("__interrupt__", [])
                for a in item.value["action_requests"]
            ],
            "tools_run": tool_names(result),
            "sizing": next(
                (m.content for m in result["messages"] if m.name == "position_size"), None
            ),
            "final": result["messages"][-1].content[:40],
        }
    )
)
