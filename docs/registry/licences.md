# Software and engine licence register

Checked 2026-12-17 (addendum R14). **V** = read from the package metadata or the licence file on that date; **S** = from the Phase 0 research notes (secondary or earlier reading); **U** = not yet checked. This is an engineering register, not a legal opinion. Counsel reviews anything marked for commercial use.

## Finbuzz repository today

Runtime packages, read from the installed packages on 2026-12-24 (**V**). `tests/unit/test_licences.py` fails when a direct dependency is missing here, or when any installed package, direct or not, has a licence that has not been accepted.

| Component | Used for | Licence |
|---|---|---|
| fastapi 0.168, uvicorn 0.58, python-multipart 0.0.34, jinja2 3.1 | Web pages and API | MIT, BSD-3-Clause, Apache-2.0, BSD |
| pydantic-settings 2.16 (with pydantic) | Settings and typed results | MIT |
| psycopg 3.3, psycopg-binary 3.3, psycopg-pool 3.3 | PostgreSQL connection | **LGPL-3.0-only**: used unchanged as separate packages. Ship its licence text and let users replace it if Finbuzz is ever distributed |
| argon2-cffi 25.1 | Password hashing | MIT |
| litellm 1.114 | Calls to Groq | MIT for the package used; its `enterprise` folder has other terms and is not used |
| dbos 3.8 | Jobs that survive a stop | MIT |
| claude-agent-sdk 0.2 | Calls to Claude on the founder's plan | MIT for the Python code. It carries Anthropic's `claude` program, which is not open source and comes under Anthropic's own terms (**S**) |
| langgraph 1.3, deepagents 0.7, langchain-litellm 0.12, mcp 2.3 | Workflows, second Gym engine, MCP server and client | MIT |
| numpy 2.5, pandas 3.1, scipy 1.18, statsmodels 0.15, scikit-learn 1.10, matplotlib 3.11 | Calculation, statistics, charts in files | BSD-3-Clause; matplotlib PSF-style |
| arch 9.0 | Volatility models | NCSA, a permissive licence |
| pgvector 0.5 (Python), pgvector 0.8 (database extension, built from source) | Search by meaning | MIT, PostgreSQL licence |
| fastembed 0.10 with py_rust_stemmers 0.1 | Local text vectors | Apache-2.0; py_rust_stemmers MIT (read from its LICENSE file) |
| pdfplumber 0.11, openpyxl 3.1, defusedxml 0.7, feedparser 6.0 | Reading files and feeds | MIT, MIT, PSF, BSD-2-Clause |
| fpdf2 2.9 | Writing PDF reports, with Hindi | **LGPL-3.0-only**: used unchanged as a separate package, same rule as psycopg |
| cryptography 51, httpx 0.29, jsonschema 4.26, pyyaml 6.0 | Encryption, web calls, checks, data files | Apache-2.0 or BSD-3-Clause, BSD-3-Clause, MIT, MIT |
| pandas-market-calendars 5.7 (with exchange-calendars, toolz, pyluach, korean-lunar-calendar), beautifulsoup4 4.15 | Trading days and web pages for unchanged upstream scripts, run without a network | MIT, Apache-2.0, BSD-3-Clause, MIT, MIT, MIT |
| certifi (through others) | Trusted certificates | MPL-2.0: used unchanged |
| PostgreSQL 17 (installed separately) | Database | PostgreSQL licence (**S**) |
| Harness² by Google Research, commit `6868817518876de8fd170c6a8354daca273b6191` | Prompts and cycle rules rewritten in `src/finbuzz/improve/proposals.py` and `cycle.py` | Apache-2.0: the notice and a list of changes are in both files. Add the full licence text before any distribution |

Development only:

| Component | Licence | Basis |
|---|---|---|
| Upstream `claude-trading-skills` at the pin (used unmodified, pinned, not copied) | MIT, copyright TraderMonty; notice must be kept with any redistribution | V (LICENSE file at `314ee8b`) |
| markdown 3.11, httpx2 2.18 | BSD-3-Clause | V |
| pytest 9.2, pytest-cov 7.1, ruff 0.17, pyyaml 6.0 | MIT | V |
| coverage 7.18 (transitive, through pytest-cov) | Apache-2.0 | V |

## Candidate runtime components named in the ADRs

| Component | Use | Licence | Rule |
|---|---|---|---|
| LangGraph, official MCP SDK, Next.js | Runtime, MCP, web | U | Check at adoption; record version and licence; keep notices |
| ManifoldBT engine | Optional user-supplied backtest adapter | Engine licence bars paid services whose value comes substantially from the engine (S, Plan §3) | Never the hosted engine; user supplies their own licence key |
| MetaTrader 5 | Optional isolated Windows worker | Broker and vendor terms (U) | Global-only, no broker login |
| zipline-reloaded, bt, NautilusTrader (LGPL-3.0, S), backtrader (GPL-3.0, S) | Test oracles or comparisons only | See each | Used offline to cross-check results; no code copied; copyleft packages are not linked into the product |
| OpenAlgo and FinceptTerminal | Competitor reference | AGPL-3.0 (S) | Studied through public documentation only; **no code, assets or text copied** into a private or hosted product without a reviewed, compatible approach |

## Data, model and API terms

Terms for data vendors, brokers and model providers are in [providers.md](providers.md) and [costs.md](costs.md). Kite Connect bars building databases from API content; Upstox permits private use only; NSE and BSE tariffs apply per medium. None of these is cleared for commercial redistribution.

## Brand

"Finbuzz" is a working name. A live site called FinBuzz exists ([checklist](../../founder-track/company-and-ip-checklist.md) §4). That is a conflict signal for a trademark attorney, not a legal finding. Brand spend stays blocked.
