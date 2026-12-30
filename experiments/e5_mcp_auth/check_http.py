"""Talk to the server directly: no token, wrong audience, read scope, write scope."""

import asyncio
import json
import os
import sys

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

PORT = sys.argv[1]
URL = f"http://127.0.0.1:{PORT}/mcp"
ARGS = {"account": 1_000_000, "risk_pct": 1, "entry": 2500, "stop": 2450}


def say(**fields) -> None:
    print(json.dumps(fields), flush=True)


async def call(token: str, tool: str, args: dict) -> str:
    client = httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with client, streamable_http_client(URL, http_client=client) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool, args)
            text = result.content[0].text if result.content else ""
            return ("ERROR: " if result.is_error else "") + text


def read_lines(env_name: str) -> list[dict]:
    path = os.environ[env_name]
    return [json.loads(x) for x in open(path)] if os.path.exists(path) else []


def ledger_count() -> int:
    path = os.environ["E5_LEDGER"]
    return sum(1 for _ in open(path)) if os.path.exists(path) else 0


FAILURES: list[str] = []


def expect(name: str, condition: bool, detail: object) -> None:
    say(check=name, passed=condition, detail=detail)
    if not condition:
        FAILURES.append(name)


async def main() -> None:
    expect("ledger starts empty", ledger_count() == 0, ledger_count())
    async with httpx.AsyncClient() as http:
        bare = await http.post(URL, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
        challenge = bare.headers.get("www-authenticate", "")
        expect(
            "no token is refused with a resource_metadata challenge",
            bare.status_code == 401 and "resource_metadata" in challenge,
            [bare.status_code, challenge[:140]],
        )
        meta = await http.get(f"http://127.0.0.1:{PORT}/.well-known/oauth-protected-resource/mcp")
        body = meta.json() if meta.is_success else {}
        expect(
            "protected resource metadata names this resource",
            meta.status_code == 200 and body.get("resource") == URL,
            [meta.status_code, body],
        )
        other = await http.post(
            URL,
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={"Authorization": f"Bearer {os.environ['E5_TOKEN_OTHER_AUDIENCE']}"},
        )
        expect("token for another audience is refused", other.status_code == 401, other.status_code)
    reader, writer = os.environ["E5_TOKEN_READER"], os.environ["E5_TOKEN_WRITER"]
    sized = await call(reader, "position_size", ARGS)
    expect("reader gets exactly 200 shares", json.loads(sized) == {"shares": 200}, sized)
    refused = await call(reader, "place_paper_order", {"symbol": "RELIANCE", "shares": 200})
    audit = read_lines("E5_AUDIT")
    denial = {
        "tool": "place_paper_order",
        "client": "reader",
        "scope": "paper:write",
        "decision": "denied",
    }
    expect("reader is refused a write", refused.startswith("ERROR") and audit[-1:] == [denial], audit)
    expect("no order exists after the reader's attempt", ledger_count() == 0, ledger_count())
    placed = await call(writer, "place_paper_order", {"symbol": "RELIANCE", "shares": 200})
    expect("writer's order is accepted", not placed.startswith("ERROR"), placed)
    expect(
        "the ledger holds exactly the writer's order",
        read_lines("E5_LEDGER") == [{"symbol": "RELIANCE", "shares": 200}],
        read_lines("E5_LEDGER"),
    )
    if FAILURES:
        say(result="FAILED", failed=FAILURES)
        sys.exit(1)
    say(result="PASSED", checks_passed=True)


asyncio.run(main())
