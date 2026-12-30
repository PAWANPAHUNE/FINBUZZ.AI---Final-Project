"""A protected MCP server on localhost: scoped bearer tokens, one read tool, one write tool.

Tokens come from the environment (E5_TOKEN_READER, E5_TOKEN_WRITER, E5_TOKEN_OTHER_AUDIENCE),
so nothing secret is written to disk. Usage: python server.py <port>
"""

import json
import math
import os
import sys

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
RESOURCE = f"http://127.0.0.1:{PORT}/mcp"
LEDGER = os.environ.get("E5_LEDGER", "orders.jsonl")


class EnvTokens:
    """Accept only tokens issued for this server, with the scopes they were given."""

    def __init__(self) -> None:
        self.tokens = {
            os.environ["E5_TOKEN_READER"]: ("reader", ["research:read"], RESOURCE),
            os.environ["E5_TOKEN_WRITER"]: ("writer", ["research:read", "paper:write"], RESOURCE),
            os.environ["E5_TOKEN_OTHER_AUDIENCE"]: (
                "other",
                ["research:read"],
                "http://elsewhere/",
            ),
        }

    async def verify_token(self, token: str) -> AccessToken | None:
        entry = self.tokens.get(token)
        if entry is None or entry[2] != RESOURCE:
            return None
        client_id, scopes, resource = entry
        return AccessToken(token=token, client_id=client_id, scopes=scopes, resource=resource)


AUDIT = os.environ.get("E5_AUDIT")


def audit(event: dict) -> None:
    if AUDIT:
        with open(AUDIT, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(event) + "\n")


def require(scope: str, tool: str) -> None:
    access = get_access_token()
    client = access.client_id if access else None
    if access is None or scope not in access.scopes:
        audit({"tool": tool, "client": client, "scope": scope, "decision": "denied"})
        raise PermissionError(f"scope {scope} required")
    audit({"tool": tool, "client": client, "scope": scope, "decision": "allowed"})


mcp = MCPServer(
    "finbuzz-e5",
    token_verifier=EnvTokens(),
    auth=AuthSettings(
        issuer_url="http://127.0.0.1:9/",  # no authorization server in this experiment
        resource_server_url=RESOURCE,
        required_scopes=["research:read"],
    ),
)


@mcp.tool()
def position_size(account: float, risk_pct: float, entry: float, stop: float) -> dict:
    """Shares to buy so that a stop-out loses risk_pct percent of the account."""
    require("research:read", "position_size")
    shares = math.floor(account * risk_pct / 100 / (entry - stop))
    return {"shares": shares}


@mcp.tool()
def place_paper_order(symbol: str, shares: int) -> str:
    """Record a paper order. Needs the paper:write scope."""
    require("paper:write", "place_paper_order")
    with open(LEDGER, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"symbol": symbol, "shares": shares}) + "\n")
    return f"recorded {shares} {symbol}"


if __name__ == "__main__":
    mcp.run("streamable-http", host="127.0.0.1", port=PORT)
