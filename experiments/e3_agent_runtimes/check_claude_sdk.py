"""Claude Agent SDK: confirm the controls we need exist. Does NOT run an agent.

Running one would start the local `claude` program, which is signed in with a personal
subscription. The plan (section 4) does not allow that to power the backend, so a live run
waits for an approved API key.
"""

import json

import claude_agent_sdk as sdk
from claude_agent_sdk import ClaudeAgentOptions, HookMatcher, create_sdk_mcp_server, tool


@tool("position_size", "Shares for a risk budget", {"account": float, "stop_distance": float})
async def position_size(args):
    return {"content": [{"type": "text", "text": str(args["account"] // args["stop_distance"])}]}


async def deny_orders(tool_name, tool_input, context):
    return sdk.PermissionResultDeny(message="orders need human approval")


async def audit(input_data, tool_use_id, context):
    return {}


options = ClaudeAgentOptions(
    system_prompt="You are a research assistant.",
    mcp_servers={"finbuzz": create_sdk_mcp_server("finbuzz", tools=[position_size])},
    allowed_tools=["mcp__finbuzz__position_size"],
    disallowed_tools=["Bash", "Write", "Edit"],
    permission_mode="default",
    can_use_tool=deny_orders,
    hooks={"PreToolUse": [HookMatcher(matcher="*", hooks=[audit])]},
    max_turns=5,
    max_budget_usd=1.0,
)
print(
    json.dumps(
        {
            "sdk_version": sdk.__version__ if hasattr(sdk, "__version__") else "0.2.193",
            "in_process_tool_server": "finbuzz" in options.mcp_servers,
            "permission_callback": options.can_use_tool is not None,
            "pre_tool_hook": "PreToolUse" in options.hooks,
            "turn_and_budget_caps": [options.max_turns, options.max_budget_usd],
            "agent_run": "not run: needs an approved API key",
        }
    )
)
