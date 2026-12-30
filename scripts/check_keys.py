"""Test each key in .env with one read-only call, without ever printing a value.

Run:  uv run python scripts/check_keys.py          (one call per key that is set)
      uv run python scripts/check_keys.py --fmp    (also: which FMP endpoints your plan serves)

Only names, HTTP status codes and fixed wording are printed: reply bodies and error
texts can repeat a key or hold account figures.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT_SECONDS = 15
SOCKET_TIMEOUT_SECONDS = 3
MIN_SECRET_LENGTH = 32
USER_AGENT = "personal-research-app/1.0"


@dataclass(frozen=True)
class Reply:
    status: int
    body: bytes


@dataclass(frozen=True)
class Result:
    name: str
    state: str  # "ok" | "failed" | "not set" | "unproven"
    detail: str = ""


Fetch = Callable[[urllib.request.Request], Reply]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A followed redirect would carry the key header to another address."""

    def redirect_request(self, *args, **kwargs):
        return None


def fetch(request: urllib.request.Request) -> Reply:
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            return Reply(response.status, response.read())
    except urllib.error.HTTPError as error:
        return Reply(error.code, b"")


def _get(url: str, headers: Mapping[str, str] | None = None) -> urllib.request.Request:
    return urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})


def _bearer(url: str, name: str) -> Callable[[Mapping[str, str]], urllib.request.Request]:
    return lambda env: _get(url, {"Authorization": f"Bearer {env[name]}"})


def _json(body: bytes) -> object:
    try:
        return json.loads(body)
    except ValueError:
        return None


def _status_is_200(reply: Reply) -> str:
    return "" if reply.status == 200 else f"HTTP {reply.status}"


def _alpha_vantage_problem(reply: Reply) -> str:
    """Alpha Vantage answers 200 for refusals and rate limits too."""
    if reply.status != 200:
        return f"HTTP {reply.status}"
    data = _json(reply.body)
    if isinstance(data, dict) and data.get("Global Quote"):
        return ""
    return "answered without a quote (refused or daily limit reached)"


@dataclass(frozen=True)
class Probe:
    name: str
    needs: tuple[str, ...]
    build: Callable[[Mapping[str, str]], urllib.request.Request]
    problem: Callable[[Reply], str] = _status_is_200
    caveat: str = ""  # why a good answer still does not prove the key


PROBES: tuple[Probe, ...] = (
    Probe(
        "Upstox",
        ("UPSTOX_ANALYTICS_TOKEN",),
        _bearer(
            "https://api.upstox.com/v3/market-quote/ltp?instrument_key=NSE_EQ%7CINE002A01018",
            "UPSTOX_ANALYTICS_TOKEN",
        ),
    ),
    Probe(
        "FMP",
        ("FMP_API_KEY",),
        lambda env: _get(
            "https://financialmodelingprep.com/stable/profile?symbol=AAPL",
            {"apikey": env["FMP_API_KEY"]},
        ),
        lambda reply: _fmp_problem(reply),
    ),
    Probe(
        "Alpaca paper",
        ("ALPACA_API_KEY", "ALPACA_SECRET_KEY"),
        lambda env: _get(
            "https://paper-api.alpaca.markets/v2/clock",
            {
                "APCA-API-KEY-ID": env["ALPACA_API_KEY"],
                "APCA-API-SECRET-KEY": env["ALPACA_SECRET_KEY"],
            },
        ),
    ),
    Probe(
        "CoinGecko",
        ("COINGECKO_API_KEY",),
        lambda env: _get(
            "https://api.coingecko.com/api/v3/ping",
            {"x-cg-demo-api-key": env["COINGECKO_API_KEY"]},
        ),
    ),
    Probe(
        "SEC EDGAR",
        ("SEC_USER_AGENT",),
        lambda env: _get(
            "https://data.sec.gov/submissions/CIK0000320193.json",
            {"User-Agent": env["SEC_USER_AGENT"]},
        ),
    ),
    Probe(
        "FRED",
        ("FRED_API_KEY",),
        lambda env: _get(
            "https://api.stlouisfed.org/fred/series?"
            + urlencode({"series_id": "GNPCA", "file_type": "json", "api_key": env["FRED_API_KEY"]})
        ),
    ),
    Probe(
        "Alpha Vantage",
        ("ALPHAVANTAGE_API_KEY",),
        lambda env: _get(
            "https://www.alphavantage.co/query?"
            + urlencode(
                {"function": "GLOBAL_QUOTE", "symbol": "IBM", "apikey": env["ALPHAVANTAGE_API_KEY"]}
            )
        ),
        _alpha_vantage_problem,
        "answers, but it also answers made-up keys, so yours is not confirmed",
    ),
    Probe(
        "Claude API",
        ("ANTHROPIC_API_KEY",),
        lambda env: _get(
            "https://api.anthropic.com/v1/models",
            {"x-api-key": env["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
        ),
    ),
    Probe(
        "Gemini",
        ("GEMINI_API_KEY",),
        lambda env: _get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            {"x-goog-api-key": env["GEMINI_API_KEY"]},
        ),
    ),
    Probe(
        "OpenRouter",
        ("OPENROUTER_API_KEY",),
        _bearer("https://openrouter.ai/api/v1/key", "OPENROUTER_API_KEY"),
    ),
    Probe(
        "Groq", ("GROQ_API_KEY",), _bearer("https://api.groq.com/openai/v1/models", "GROQ_API_KEY")
    ),
    Probe(
        "OpenAI", ("OPENAI_API_KEY",), _bearer("https://api.openai.com/v1/models", "OPENAI_API_KEY")
    ),
    Probe("Tavily", ("TAVILY_API_KEY",), _bearer("https://api.tavily.com/usage", "TAVILY_API_KEY")),
    Probe(
        "Firecrawl",
        ("FIRECRAWL_API_KEY",),
        _bearer("https://api.firecrawl.dev/v2/team/credit-usage", "FIRECRAWL_API_KEY"),
    ),
    Probe(
        "Ollama",
        ("OLLAMA_BASE_URL",),
        lambda env: _get(env["OLLAMA_BASE_URL"].rstrip("/") + "/api/tags"),
    ),
)

# Local services: name, variable, default port, bytes to send, expected start of the answer.
# Finbuzz's own database is not here: `finbuzz setup` makes and checks it, and needs no setting.
SERVICES = (("Redis", "REDIS_URL", 6379, b"PING\r\n", b"+PONG"),)

GENERATED_SECRETS = (("Vault key", "FINBUZZ_VAULT_KEY"),)

_LOGIN = "needs a daily or interactive sign-in; tested when its adapter is built"
_UNCONFIRMED = "no test call confirmed from the provider's documentation yet"
_LATER = "not used until later phases"
_SETTING = "a setting, not a key"

NOT_CHECKED: dict[str, str] = {
    "UPSTOX_SANDBOX_TOKEN": _UNCONFIRMED,
    "GROWW_API_KEY": _LOGIN,
    "GROWW_API_SECRET": _LOGIN,
    "SHOONYA_CLIENT_ID": _LOGIN,
    "SHOONYA_SECRET_CODE": _LOGIN,
    "CEREBRAS_API_KEY": _UNCONFIRMED,
    "UPSTOX_API_KEY": _LOGIN,
    "UPSTOX_API_SECRET": _LOGIN,
    "UPSTOX_REDIRECT_URI": _SETTING,
    "FYERS_APP_ID": _LOGIN,
    "FYERS_SECRET_KEY": _LOGIN,
    "FYERS_REDIRECT_URI": _SETTING,
    "FYERS_ACCESS_TOKEN": _LOGIN,
    "DHAN_CLIENT_ID": _UNCONFIRMED,
    "DHAN_ACCESS_TOKEN": _UNCONFIRMED,
    "KITE_API_KEY": _LOGIN,
    "KITE_API_SECRET": _LOGIN,
    "ANGEL_API_KEY": _LOGIN,
    "ANGEL_CLIENT_CODE": _LOGIN,
    "ANGEL_ACCESS_TOKEN": _LOGIN,
    "ICICI_BREEZE_API_KEY": _LOGIN,
    "ICICI_BREEZE_SECRET_KEY": _LOGIN,
    "TAPETIDE_API_KEY": _UNCONFIRMED,
    "INDIANAPI_KEY": _UNCONFIRMED,
    "FINVIZ_API_KEY": _UNCONFIRMED,
    "FXMACRODATA_API_KEY": _UNCONFIRMED,
    "CLAUDE_MODEL": _SETTING,
    "OBJECT_STORAGE_DIR": _SETTING,
    "GOOGLE_OAUTH_CLIENT_ID": _LATER,
    "GOOGLE_OAUTH_CLIENT_SECRET": _LATER,
    "TELEGRAM_BOT_TOKEN": _LATER,
    "TELEGRAM_CHAT_ID": _LATER,
    "RAZORPAY_KEY_ID": _LATER,
    "RAZORPAY_KEY_SECRET": _LATER,
}


def checked_env_names() -> set[str]:
    names = {name for probe in PROBES for name in probe.needs}
    names |= {variable for _, variable, *_ in SERVICES}
    names |= {variable for _, variable in GENERATED_SECRETS}
    return names | {"ALPACA_PAPER"}


def load_env(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip().removeprefix("export ")
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = (part.strip() for part in line.split("=", 1))
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if value:
            values[name] = value
    return values


def _call(name: str, request: urllib.request.Request, problem, send: Fetch) -> Result:
    try:
        found = problem(send(request))
    except (OSError, ValueError) as error:
        return Result(name, "failed", f"could not connect ({type(error).__name__})")
    return Result(name, "failed", found) if found else Result(name, "ok", "accepted")


def _groq_keys(env: Mapping[str, str]) -> list[str]:
    """Both names Finbuzz accepts, in the order it reads them. It uses the first key only."""
    held = ",".join(env.get(name, "") for name in ("GROQ_API_KEY", "GROQ_API_KEYS"))
    return [key for part in held.split(",") if (key := part.strip().strip("\"'"))]


def _check_groq(probe: Probe, env: Mapping[str, str], send: Fetch) -> Result:
    keys = _groq_keys(env)
    if not keys:
        return Result(probe.name, "not set")
    result = _call(probe.name, probe.build({"GROQ_API_KEY": keys[0]}), probe.problem, send)
    if len(keys) == 1:
        return result
    note = f"{result.detail}; {len(keys)} keys found, only the first is used"
    return Result(probe.name, result.state, note)


def _run_probe(probe: Probe, env: Mapping[str, str], send: Fetch) -> Result:
    if probe.name == "Groq":
        return _check_groq(probe, env, send)
    missing = [name for name in probe.needs if not env.get(name)]
    if len(missing) == len(probe.needs):
        return Result(probe.name, "not set")
    if missing:
        return Result(probe.name, "failed", f"{missing[0]} is empty")
    if probe.name == "Alpaca paper" and env.get("ALPACA_PAPER", "true").lower() != "true":
        return Result(probe.name, "failed", "ALPACA_PAPER must stay true; live keys are not tested")
    result = _call(probe.name, probe.build(env), probe.problem, send)
    if result.state == "ok" and probe.caveat:
        return Result(probe.name, "unproven", probe.caveat)
    return result


def _check_service(name, variable, port, hello, expect, env: Mapping[str, str]) -> Result:
    if not env.get(variable):
        return Result(name, "not set")
    try:
        parts = urlsplit(env[variable])
        address = (parts.hostname or "127.0.0.1", parts.port or port)
        with socket.create_connection(address, timeout=SOCKET_TIMEOUT_SECONDS) as connection:
            connection.sendall(hello)
            answered = connection.recv(64).startswith(expect)
    except (OSError, ValueError) as error:
        return Result(name, "failed", f"not reachable ({type(error).__name__})")
    return Result(name, "ok", "answers") if answered else Result(name, "failed", "unexpected reply")


def _check_secret(name: str, variable: str, env: Mapping[str, str]) -> Result:
    value = env.get(variable, "")
    if not value:
        return Result(name, "not set")
    if len(value) < MIN_SECRET_LENGTH:
        return Result(name, "failed", f"shorter than {MIN_SECRET_LENGTH} characters")
    return Result(name, "ok", "long enough")


def run_checks(env: Mapping[str, str], fetch: Fetch = fetch) -> list[Result]:
    return [
        *(_run_probe(probe, env, fetch) for probe in PROBES),
        *(_check_service(*service, env) for service in SERVICES),
        *(_check_secret(name, variable, env) for name, variable in GENERATED_SECRETS),
    ]


def _fmp_endpoints(today: date) -> tuple[tuple[str, dict[str, object]], ...]:
    """The /stable paths upstream skills call. Bulk downloads are left out: they are large."""
    symbol = {"symbol": "AAPL"}
    window = {"from": today - timedelta(days=7), "to": today}
    quarter = {"year": today.year - 1, "quarter": 4}
    return (
        ("historical-price-eod/full", symbol),
        ("historical-price-eod/dividend-adjusted", symbol),
        ("quote", symbol),
        ("profile", symbol),
        ("company-screener", {"limit": 5}),
        ("economic-calendar", window),
        ("earnings-calendar", window),
        ("sp500-constituent", {}),
        ("income-statement", symbol),
        ("balance-sheet-statement", symbol),
        ("cash-flow-statement", symbol),
        ("key-metrics", symbol),
        ("ratios", symbol),
        ("dividends", symbol),
        ("institutional-ownership/symbol-positions-summary", {**symbol, **quarter}),
        ("institutional-ownership/extract-analytics/holder", {**symbol, **quarter, "page": 0}),
        ("institutional-ownership/symbol-ownership", {**symbol, **quarter}),
        ("historical-price-eod/light", symbol),
        ("aftermarket-quote", symbol),
        ("splits", symbol),
        ("market-capitalization", symbol),
        ("enterprise-values", symbol),
        ("key-metrics-ttm", symbol),
        ("ratios-ttm", symbol),
        ("etf-holdings", {"symbol": "SPY"}),
        ("treasury-rates", window),
        ("commitment-of-traders-list", {}),
        ("commitment-of-traders-report", {"symbol": "ES"}),
    )


def _fmp_problem(reply: Reply) -> str:
    if reply.status in (402, 403):
        return f"HTTP {reply.status}, not on your plan"
    if reply.status != 200:
        return f"HTTP {reply.status}"
    data = _json(reply.body)
    if isinstance(data, dict) and "Error Message" in data:
        return "HTTP 200 carrying a refusal"
    return "" if data else "HTTP 200 but no data"


def check_fmp_plan(env: Mapping[str, str], fetch: Fetch = fetch) -> list[Result]:
    key = env.get("FMP_API_KEY")
    if not key:
        return [Result("FMP plan", "not set")]
    results = []
    for path, params in _fmp_endpoints(date.today()):
        query = f"?{urlencode(params)}" if params else ""
        request = _get(f"https://financialmodelingprep.com/stable/{path}{query}", {"apikey": key})
        results.append(_call(f"FMP {path}", request, _fmp_problem, fetch))
    return results


def _print(results: list[Result]) -> None:
    width = max(len(result.name) for result in results)
    for result in results:
        print(f"{result.state.upper():8} {result.name:{width}}  {result.detail}".rstrip())


def main(argv: list[str] | None = None, fetch: Fetch = fetch) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--env", type=Path, default=ROOT / ".env", help="env file to read")
    parser.add_argument("--fmp", action="store_true", help="also test each FMP endpoint")
    args = parser.parse_args(argv)
    if not args.env.is_file():
        print(f"No {args.env.name} file yet. Start with: cp .env.example .env")
        return 1
    env = load_env(args.env)
    results = run_checks(env, fetch=fetch)
    if args.fmp:
        results = [*results, *check_fmp_plan(env, fetch=fetch)]
    _print(results)
    waiting = sorted(
        name for name in NOT_CHECKED if env.get(name) and NOT_CHECKED[name] != _SETTING
    )
    for name in waiting:
        print(f"SKIPPED  {name}: {NOT_CHECKED[name]}")
    return 1 if any(result.state == "failed" for result in results) else 0


if __name__ == "__main__":
    sys.exit(main())
