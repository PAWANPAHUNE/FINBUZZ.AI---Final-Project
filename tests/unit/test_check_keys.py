from __future__ import annotations

import socket
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import check_keys
import pytest
import yaml
from check_keys import Reply

ROOT = Path(__file__).resolve().parents[2]
SECRET = "s3cr3t-value-that-must-never-be-printed"


class Recorder:
    def __init__(self, status: int = 200, body: bytes = b"{}") -> None:
        self.requests: list[urllib.request.Request] = []
        self.reply = Reply(status, body)

    def __call__(self, request: urllib.request.Request) -> Reply:
        self.requests.append(request)
        return self.reply


def never(_request):
    raise AssertionError("no request expected")


def by_name(results):
    return {r.name: r for r in results}


def text_of(results) -> str:
    return "\n".join(f"{r.name} {r.state} {r.detail}" for r in results)


@contextmanager
def local_http(status: int, headers: dict[str, str]):
    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", seen
    finally:
        server.shutdown()
        server.server_close()


@contextmanager
def local_tcp(reply: bytes):
    server = socket.create_server(("127.0.0.1", 0))

    def serve():
        with server.accept()[0] as conn:
            conn.settimeout(2)
            if reply:
                conn.recv(64)
                conn.sendall(reply)

    threading.Thread(target=serve, daemon=True).start()
    try:
        yield server.getsockname()[1]
    finally:
        server.close()


def test_load_env_reads_values_and_drops_empty_ones(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("# note\n\nA=one\nB=\nexport C='three'\nD=\"x#y=z\"\n  E = five \n")
    assert check_keys.load_env(env_file) == {"A": "one", "C": "three", "D": "x#y=z", "E": "five"}


def test_load_env_of_a_missing_file_is_empty(tmp_path):
    assert check_keys.load_env(tmp_path / "absent") == {}


def test_every_registered_variable_is_checked_or_explained():
    registry = yaml.safe_load((ROOT / "docs/guides/data/providers.yaml").read_text())
    registered = {e["name"] for p in registry["providers"] for e in p.get("envs", [])}
    checked = check_keys.checked_env_names()
    explained = set(check_keys.NOT_CHECKED)
    assert registered - checked - explained == set()
    assert checked & explained == set()
    assert (checked | explained) - registered == set()


def test_nothing_is_requested_when_no_key_is_set():
    results = check_keys.run_checks({}, fetch=never)
    assert results
    assert {r.state for r in results} == {"not set"}


def test_accepted_key_is_ok_and_sent_in_a_header_of_a_get():
    fetch = Recorder()
    results = check_keys.run_checks({"ANTHROPIC_API_KEY": SECRET}, fetch=fetch)
    assert by_name(results)["Claude API"].state == "ok"
    (request,) = fetch.requests
    assert request.get_method() == "GET"
    assert request.get_header("X-api-key") == SECRET
    assert SECRET not in request.full_url
    assert SECRET not in text_of(results)


def test_no_question_to_a_provider_names_the_project():
    fetch = Recorder()
    every = {name for probe in check_keys.PROBES for name in probe.needs}
    env = dict.fromkeys(every, SECRET) | {"OLLAMA_BASE_URL": "http://127.0.0.1:11434"}
    check_keys.run_checks(env, fetch=fetch)
    assert len(fetch.requests) >= 10
    for request in fetch.requests:
        said = f"{request.full_url} {request.headers} {request.data!r}".lower()
        assert "finbuzz" not in said
        own = SECRET if "sec.gov" in request.full_url else "personal-research-app/1.0"
        assert request.get_header("User-agent") == own


def test_rejected_key_reports_the_status_without_the_body():
    fetch = Recorder(401, f"bad key {SECRET} balance 12345".encode())
    result = by_name(check_keys.run_checks({"GROQ_API_KEY": SECRET}, fetch=fetch))["Groq"]
    assert (result.state, result.detail) == ("failed", "HTTP 401")


def test_network_error_text_is_not_repeated_because_it_can_hold_the_key():
    def broken(request):
        raise urllib.error.URLError(f"cannot open {request.full_url}")

    results = check_keys.run_checks({"FRED_API_KEY": SECRET}, fetch=broken)
    assert by_name(results)["FRED"].state == "failed"
    assert SECRET not in text_of(results)


def test_redirects_are_not_followed_so_headers_stay_on_the_first_host():
    with local_http(302, {"Location": "/elsewhere"}) as (base, seen):
        request = urllib.request.Request(f"{base}/start", headers={"Authorization": SECRET})
        assert check_keys.fetch(request).status == 302
    assert seen == ["/start"]


def test_alpaca_is_only_ever_checked_on_the_paper_host():
    fetch = Recorder()
    keys = {"ALPACA_API_KEY": "id", "ALPACA_SECRET_KEY": SECRET}
    check_keys.run_checks(keys, fetch=fetch)
    assert fetch.requests[0].full_url == "https://paper-api.alpaca.markets/v2/clock"


def test_alpaca_is_refused_when_paper_mode_is_off():
    keys = {"ALPACA_API_KEY": "id", "ALPACA_SECRET_KEY": SECRET, "ALPACA_PAPER": "false"}
    result = by_name(check_keys.run_checks(keys, fetch=never))["Alpaca paper"]
    assert result.state == "failed"
    assert "ALPACA_PAPER" in result.detail


def test_alpaca_with_half_a_key_pair_says_which_half_is_missing():
    result = by_name(check_keys.run_checks({"ALPACA_API_KEY": "id"}, fetch=never))["Alpaca paper"]
    assert (result.state, result.detail) == ("failed", "ALPACA_SECRET_KEY is empty")


@pytest.mark.parametrize(
    ("body", "state"),
    [
        (b'{"Global Quote": {"05. price": "1.00"}}', "unproven"),
        (b'{"Information": "rate limit"}', "failed"),
        (b'{"Error Message": "invalid"}', "failed"),
        (b"<html>", "failed"),
    ],
)
def test_alpha_vantage_answers_200_even_when_it_refuses(body, state):
    fetch = Recorder(200, body)
    results = check_keys.run_checks({"ALPHAVANTAGE_API_KEY": SECRET}, fetch=fetch)
    assert by_name(results)["Alpha Vantage"].state == state


def test_short_generated_secret_fails_and_long_one_passes():
    short = check_keys.run_checks({"FINBUZZ_VAULT_KEY": "abc"}, fetch=never)
    long = check_keys.run_checks({"FINBUZZ_VAULT_KEY": "a" * 43}, fetch=never)
    assert by_name(short)["Vault key"].state == "failed"
    assert by_name(long)["Vault key"].state == "ok"


def test_redis_must_answer_ping():
    with local_tcp(b"+PONG\r\n") as port:
        env = {"REDIS_URL": f"redis://127.0.0.1:{port}/0"}
        assert by_name(check_keys.run_checks(env, fetch=never))["Redis"].state == "ok"


def test_only_the_first_groq_key_is_tested_and_the_others_are_reported():
    fetch = Recorder()
    env = {"GROQ_API_KEYS": f"{SECRET}, second-key ,third-key"}
    result = by_name(check_keys.run_checks(env, fetch=fetch))["Groq"]
    assert [r.get_header("Authorization") for r in fetch.requests] == [f"Bearer {SECRET}"]
    assert (result.state, result.detail) == ("ok", "accepted; 3 keys found, only the first is used")


def test_one_groq_key_under_either_name_needs_no_remark():
    for name in ("GROQ_API_KEY", "GROQ_API_KEYS"):
        result = by_name(check_keys.run_checks({name: SECRET}, fetch=Recorder()))["Groq"]
        assert (result.state, result.detail) == ("ok", "accepted")


def test_a_stopped_local_service_fails():
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
    env = {"REDIS_URL": f"redis://127.0.0.1:{port}/0"}
    assert by_name(check_keys.run_checks(env, fetch=never))["Redis"].state == "failed"


def test_fmp_plan_check_separates_plan_limits_from_working_endpoints():
    def fetch(request):
        assert request.get_header("Apikey") == SECRET
        assert SECRET not in request.full_url
        if "institutional-ownership" in request.full_url:
            return Reply(402, b"Restricted Endpoint")
        return Reply(200, b'[{"symbol": "AAPL"}]')

    results = check_keys.check_fmp_plan({"FMP_API_KEY": SECRET}, fetch=fetch)
    found = by_name(results)
    assert found["FMP quote"].state == "ok"
    holders = found["FMP institutional-ownership/extract-analytics/holder"]
    assert (holders.state, holders.detail) == ("failed", "HTTP 402, not on your plan")
    assert SECRET not in text_of(results)


def test_fmp_plan_check_calls_an_empty_answer_out():
    results = check_keys.check_fmp_plan({"FMP_API_KEY": SECRET}, fetch=Recorder(200, b"[]"))
    assert {(r.state, r.detail) for r in results} == {("failed", "HTTP 200 but no data")}


def test_fmp_plan_check_without_a_key_makes_no_request():
    (result,) = check_keys.check_fmp_plan({}, fetch=never)
    assert result.state == "not set"


def test_main_exits_nonzero_on_a_failure_and_never_prints_a_value(tmp_path, capsys):
    env_file = tmp_path / ".env"
    env_file.write_text(f"GEMINI_API_KEY={SECRET}\n")
    assert check_keys.main(["--env", str(env_file)], fetch=Recorder(403)) == 1
    assert check_keys.main(["--env", str(env_file)], fetch=Recorder(200)) == 0
    assert SECRET not in capsys.readouterr().out


def test_main_says_how_to_start_when_there_is_no_env_file(tmp_path, capsys):
    assert check_keys.main(["--env", str(tmp_path / ".env")], fetch=never) == 1
    assert "cp .env.example .env" in capsys.readouterr().out


def test_fmp_refusal_inside_a_200_answer_is_not_counted_as_working():
    refusal = Recorder(200, b'{"Error Message": "not in your subscription"}')
    plan = check_keys.check_fmp_plan({"FMP_API_KEY": SECRET}, fetch=refusal)
    key_check = by_name(check_keys.run_checks({"FMP_API_KEY": SECRET}, fetch=refusal))["FMP"]
    assert {r.state for r in plan} == {"failed"}
    assert (key_check.state, key_check.detail) == ("failed", "HTTP 200 carrying a refusal")


@pytest.mark.parametrize(
    "path",
    [
        "institutional-ownership/symbol-ownership",
        "commitment-of-traders-report",
        "treasury-rates",
        "etf-holdings",
    ],
)
def test_fmp_plan_check_covers_endpoints_outside_the_paid_skills(path):
    results = check_keys.check_fmp_plan({"FMP_API_KEY": SECRET}, fetch=Recorder(200, b"[1]"))
    assert f"FMP {path}" in by_name(results)
