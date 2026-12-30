# Setup and verification

Works from a clean checkout on macOS or Linux.

## Run Finbuzz

```bash
uv sync
export PYTHONPATH=src
uv run python -m finbuzz setup                         # makes the closed database; safe to repeat
uv run python -m finbuzz add-user you@example.com      # asks for a password, 12 characters or more
uv run python -m finbuzz serve                         # then open http://finbuzz.localhost:8000
```

`serve` starts everything Finbuzz needs and stops it again when you press Ctrl-C: its own database, the web pages and a background worker. Only one copy can run at a time.

**What works without a key:** signing in, the list of all items, stars and notes. **To ask questions** put a Groq key after `GROQ_API_KEY=` in `.env` (see [Keys](#keys-and-local-services)), and for hard questions sign in to Claude Code on this computer with your own plan (`claude auth login`).

There is no sign-up page: accounts are made with `add-user`. Your email at the top of each page leads to *Your account*: a new password, which ends every other sign-in, and a button that only ends them. A forgotten one: `uv run python -m finbuzz set-password you@example.com`. Five wrong passwords within 15 minutes lock an email for 15 minutes. If `finbuzz.localhost` does not open in your browser, use `http://127.0.0.1:8000`; other programs on this computer that you open at `127.0.0.1` could then see the sign-in cookie.

### First things to try

1. **Ask**: type a question. The page shows each step, which model answered, the tokens used and the cost.
2. **Models**, then *Start exam*: gives each model a fixed set of test questions. A model that fails a kind of work is not used for it. If every model listed for it fails, that work waits until a new exam goes better.
3. **Improve**, then *Start a cycle*: Finbuzz tries to improve its own instructions for reading company notices. A change is kept only if it does better on notices it has not seen, and you can undo it.

An exam or a cycle uses a large part of one day's free Groq allowance (100 requests a model in 24 hours), so run them on different days if you also want to ask many questions.

### What it can and cannot reach

- The web program cannot open an outside connection. The worker may reach only `api.groq.com`, and may start only the `claude` program. These are checks inside the programs, not a firewall.
- Groq is used on its free plan and Claude on your signed-in plan. Finbuzz refuses to call Claude if an API key is set, or if it cannot confirm that paid extra use is off. Claude tells this only in a reply, so after each start Finbuzz sends one small test message before your first question. If paid use is on, everything for Claude stops until you turn it off and press *Go on now*.
- Groq tells its limits only in a reply too. If an account turns out to have a paid plan's limits, Finbuzz notices after the first call to each model and then stops using it. Use a key from an account without a payment method.
- The database is Finbuzz's own, in `var/db`: no network port, and every connection needs a password. A program running as you that reads the password file in `var/db` could still get in.
- `var/` holds your data and is ignored by Git. Nothing copies it by itself: see [Backup](#backup).

Run every check with `scripts/check_all.sh`. The app tests start a throwaway database of their own and call no real model.

## Backup

Everything of yours is in one place, `var/`. If this disk breaks, or `var/files.key` is lost, it is gone. Make a copy after each day on which you entered something that you do not want to type again:

```bash
uv run python -m finbuzz backup /Volumes/MyStick        # a folder that exists; asks for a password
uv run python -m finbuzz restore "/Volumes/MyStick/finbuzz-2026-12-25-213000"
```

- **What is in it:** the database (journal, limits, notes, runs, files), the key of your files, and what you put in `var/import` and `var/obsidian`. Each part is encrypted with your password, and all of it is read back before the command says that it is done. Finbuzz may go on working meanwhile.
- **Where to keep it:** on another disk that you unplug afterwards, such as a USB stick or an external drive, and best a second one in another house. A cloud folder is possible, because nobody can read the backup without its password; that is your decision, and Finbuzz never sends it anywhere. A folder inside Finbuzz is refused, because both would be lost together.
- **Where to keep the password:** in a password manager or on paper, not beside the backup. Nobody can find it again, and without it the backup cannot be opened.
- **What is not in it:** `.env`. Make new keys, or write the old ones down with the password. Also an Obsidian folder that you keep elsewhere (`FINBUZZ_OBSIDIAN_DIR`): only its synced notes are in the backup.
- **Putting it back** needs an empty place: a new computer after `uv sync` and before `setup`, or `FINBUZZ_DATA_DIR` set to a new folder. It compares every table with the backup. If something goes wrong, the place is empty again and the backup is unchanged. Afterwards everybody signs in again, and work that was under way waits until you say *Go on now*.
- Try it once: restore into a new folder, sign in, look at your journal, and delete that folder.

If `var/files.key` is lost, Finbuzz does not start and says so. It makes no new key while there are files, because a new key opens none of them.

## Needs

| Tool | Why | Notes |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | Python 3.12 environment | `uv sync` creates it from `uv.lock` |
| PostgreSQL 17 | The app's database program | Homebrew `postgresql@17`. Finbuzz starts its own copy; the Homebrew service does not need to run |
| pgvector 0.8.1 | Search by meaning in the database | Built from its official source, because the Homebrew package no longer supports PostgreSQL 17: `git clone --branch v0.8.1 https://github.com/pgvector/pgvector`, then in that folder `make PG_CONFIG=/opt/homebrew/opt/postgresql@17/bin/pg_config` and the same with `make install` |
| Search model, about 135 MB | Turns notes into vectors on this Mac | `uv run python -m finbuzz.memory.get_model`, once. Without it memory searches by words and links only, and says so |
| Claude Code, signed in with your plan | Hard questions and the improvement cycle | Optional; without it those runs wait |
| git | Pinned upstream checkout | Network needed once, to clone upstream |
| ruby (optional) | YAML parse checks used during the audit | Ships with macOS |

## Keys and local services

```bash
cp .env.example .env          # then fill in only what you use; .env is ignored by Git
uv run python scripts/check_keys.py          # one read-only call per key that is set
uv run python scripts/check_keys.py --fmp    # US work only: also tests 28 FMP endpoints (28 of your daily calls)
```

For `FINBUZZ_VAULT_KEY`, generate a value with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` and paste it into `.env`.

The checker prints names and HTTP status codes only, never a value or a reply body, and does not follow redirects. It calls Alpaca's paper host only. `OK` means the provider accepted the key on that one call; it does not show that your plan serves everything Finbuzz needs. `UNPROVEN` means the provider also answers made-up keys (Alpha Vantage). `SKIPPED` keys need a sign-in flow, or have no confirmed test call yet. If you put several Groq keys in one line, split by commas, Finbuzz uses and checks only the first: Groq counts use per account and does not allow several accounts to get round its limits.

For use in India, fill `GROQ_API_KEY` first; no FMP key is needed, so skip `--fmp`. `--fmp` leaves out FMP's bulk downloads. Leave `OLLAMA_BASE_URL` empty unless you run a local model.

On 2026-12-18 each provider key check except SEC EDGAR was run with a fake key: all were rejected apart from Alpha Vantage. Ollama, Redis and the generated secrets have only been tested against stand-ins. On 2026-12-24 a real Groq key was accepted; no other real key has been tested, and the FMP endpoint check has not been run against FMP.

## Re-running the upstream test baseline

[docs/coverage/baseline/run.sh.txt](coverage/baseline/run.sh.txt) builds the upstream environment online and then runs each of the 82 test suites with no network, under a macOS sandbox profile ([profile.sb](coverage/baseline/profile.sb)). Give the sandbox a writable temporary folder, or two suites fail (see [upstream-audit.md](research/upstream-audit.md) §3). The run takes about 15 minutes and about 600 MB of disk.

## Experiments

Each folder in [experiments/](../experiments/) has its own scripts and a decision record in [docs/decisions/](decisions/). They need extra packages that are not part of the project environment: install them in a throwaway virtual environment, never in the project one.

| Experiment | Needs | Run |
|---|---|---|
| E1 data seam | `requests`, `tzdata` | `experiments/e1_data_seam/run.sh` |
| E2 durable jobs | `temporalio`, `dbos`, Temporal CLI, PostgreSQL 17 | `drive.py`, `failover.py` (see the file headers) |
| E3 agent runtimes | `langgraph`, `langchain`, `deepagents`, `claude-agent-sdk` | `experiments/e3_agent_runtimes/check.sh <python> <workdir>` |
| E4 backtest engine | none | `uv run pytest experiments/e4_backtest` |
| E5 MCP sign-in | `mcp`, `httpx` | `experiments/e5_mcp_auth/run_http_check.sh <python> <workdir> <port>` |

E2 needs two local services that you start and stop yourself: `temporal server start-dev --headless --ip 127.0.0.1 --db-filename <file>` and a throwaway PostgreSQL cluster (`initdb`, then `pg_ctl -D <dir> -o "-p 55432 -c listen_addresses=127.0.0.1" start`; stop with `pg_ctl -D <dir> -m fast stop` and kill the Temporal process by its PID). The drivers refuse non-loopback addresses and any address with a password in it. `drive.py` and `failover.py` exit non-zero if any scenario differs from its expected outcome. E3's `check.sh` and E5's `run_http_check.sh` also exit non-zero on a mismatch. E5's `run_client_check.sh` calls a real Claude Code or Codex client, uses account quota and refuses to run unless `E5_ALLOW_REAL_CLIENT=uses-account-quota` is set.

E5 starts a local server on `127.0.0.1` only and stops it at the end. Check with `pgrep -fl "server.py|temporal server|postgres -D"` that nothing is left running.

## Known limits

- The machine used so far has 8 GB of memory and little free disk. Do not start a virtual machine for containers (Colima, Docker) until Phase 1 needs one, and give it a small disk if you do.
- Local runs cannot verify Indian data; see [costs.md](registry/costs.md) for what that needs.
