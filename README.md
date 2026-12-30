# Finbuzz

**A financial agent harness for the Indian market, on your own computer.** Code does the sums, an agent does the jobs, every figure has to show where it came from, and nothing changes without your yes.

![Finbuzz launch film](docs/media/launch.gif)

**Watch:** [launch film, 40 seconds](docs/media/finbuzz-launch.mp4?raw=true) · [full walkthrough, 10 minutes](docs/media/finbuzz-walkthrough.mp4?raw=true)

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB) ![FastAPI](https://img.shields.io/badge/FastAPI-API-009688) ![React 19](https://img.shields.io/badge/React-19-61DAFB) ![PostgreSQL 17](https://img.shields.io/badge/PostgreSQL-17-4169E1) ![Claude Agent SDK](https://img.shields.io/badge/Claude_Agent_SDK-agent-d97757)

> Finbuzz is a personal research tool. It is **not investment advice**, it is not registered with SEBI, and it places **no real orders**. The holdings in every picture and film are made up.

---

## Contents

[What it is](#what-it-is) · [The features](#the-features) · [The Agent Gym](#the-agent-gym) · [How it works](#how-it-works) · [Built with](#built-with) · [Results](#results) · [Run it](#run-it) · [Use it](#use-it) · [Limits](#what-does-not-work-yet) · [Roadmap](#roadmap)

---

## What it is

Most finance apps show you numbers. Finbuzz answers questions about **your** money: what did the day do to it, what could hurt it, how many shares fit your risk, what is left after tax, would your rules have worked.

- **266 services** work the answers out in plain code. No model does arithmetic.
- **Agents** take a whole job: they plan, call the services, and write the answer.
- **Proof before words:** every figure in an agent's answer must lead back to a saved step.
- **Your data stays here:** your own database, your own machine. A model is told where a figure stands, not what it is, wherever that is possible.
- **Your yes:** anything that changes something waits, and says word for word what it will do.

The six places of the app: **Today · Agents · Research · Portfolio · Lab · Harness**.

## The features

| | |
|---|---|
| ![Today](docs/media/today.jpg)<br>**Today.** What did the day do to my money? | ![Health of the market](docs/media/health.jpg)<br>**Health of the market.** Is the whole market rising, or only a few names? |
| ![Sectors](docs/media/sectors.jpg)<br>**Sectors.** Which parts lead and which fall behind? | ![One share](docs/media/one-share.jpg)<br>**One share.** The price beside what its profit supports. |
| ![Size and true cost](docs/media/size.jpg)<br>**Size and true cost.** How many shares fit, and every charge of the order. | ![What I own](docs/media/what-i-own.jpg)<br>**What I own.** How did it do, and what would six past crashes do to it? |
| ![Build and rebalance](docs/media/build.jpg)<br>**Build and rebalance.** A plan that keeps your limits, three ways. | ![Options and protection](docs/media/options.jpg)<br>**Options and protection.** The most you can lose, and what protection costs. |
| ![Goals](docs/media/goals.jpg)<br>**Goals.** What must you put in each month? | ![Tax](docs/media/tax.jpg)<br>**Tax.** What is left after tax, by the rule of each day. |
| ![Test a strategy](docs/media/test-strategy.jpg)<br>**Test a strategy.** Would the rules have worked, or was it luck? | ![Practice](docs/media/practice.jpg)<br>**Practice.** Try it on a past evening without real money. |

Also there: **News** on your shares, **Ask a document** (a figure from an annual report, with its page), **Find shares** (your own screening rules) and a **Journal**.

<details>
<summary>What each one gives and takes, and what it is built with</summary>

| Feature | Built with | Why |
|---|---|---|
| Today | PostgreSQL, React Query | Prices stay here with their source and day; the saved answer shows at once |
| Health of the market | pandas, SciPy `find_peaks` | 200 days of 50 shares in one step; turns found by a rule, not by eye |
| Sectors | pandas, WebGL 2 | Each sector beside the Nifty 50 over the same days |
| News | fixed rules in Python, defusedxml | No model reads a newspaper; a feed is treated as hostile input |
| One share | NumPy, lightweight-charts | A range of values, because one number would pretend to know |
| Ask a document | pdfplumber in a closed box | A file from outside is opened with no network and no keys |
| Find shares | own rule reader | The same rules give the same list every time |
| Size and true cost | exact decimals, dated YAML rule book | Fees are due to the paisa, and rates change on a day |
| What I own | pandas | Shares are set side by side, because they fall together |
| Build and rebalance | HiGHS solver (SciPy) | The solver proposes, the exact count decides |
| Options and protection | NumPy | 4,000 end prices are tried, so the worst is found |
| Goals | NumPy | 4,000 futures in under a second |
| Tax | dated YAML rule books, exact decimals | An old sale needs the rule of its own day |
| Test a strategy | own engine on NumPy and pandas | Each evening may know only what was known then |
| Practice | a clock that stands still | Nobody can peek |
| Journal | PostgreSQL, row-level security | The database itself refuses your rows to others |

</details>

## The Agent Gym

Give a whole job in your own words. A lead agent plans it, picks services, may split it among helpers, checks the figures and stops at your yes. **30 agent roles** are defined.

![The Agent Gym at work](docs/media/agent-gym.gif)

*Two saved real runs, played again. See [what does not work yet](#what-does-not-work-yet).*

| Every job is drawn while it runs | Every number needs a proof |
|---|---|
| ![The agent loop](docs/media/agent-loop.jpg) | ![The proof checks](docs/media/proof.jpg) |

## How it works

### The whole machine

```mermaid
flowchart TB
  you([You]) --> web[React pages]
  web --> api[FastAPI<br/>every value checked]
  api --> db[(PostgreSQL 17 + pgvector<br/>row-level security)]
  api --> jobs[DBOS worker<br/>each step saved]
  jobs --> agent[Agent<br/>Claude Agent SDK / Deep Agents]
  jobs --> flows[Workflows<br/>LangGraph]
  agent --> services[266 services<br/>NumPy, pandas, SciPy]
  flows --> services
  services --> db
  agent --> gate{{Model gateway<br/>permission, exam, size, limits, cost}}
  gate --> models[Claude on your plan<br/>Groq through LiteLLM]
  fetch[Fetch program<br/>cannot see your data] --> db
  outside[Exchange files, price and news sources] --> fetch
  file[A file you add] --> box[Closed box<br/>no network, no keys] --> db
```

### One agent job

```mermaid
sequenceDiagram
  participant Y as You
  participant A as Agent
  participant D as Desk
  participant S as Services
  participant C as Checks
  Y->>A: A job in your own words
  loop one saved turn at a time, within a budget
    A->>D: next actions: find, open, use, calculate, helper
    D->>S: run them
    S-->>D: results, each with a name such as r3.2
    D-->>A: where each value stands
  end
  A->>C: the answer
  C-->>A: a figure with no proof: write it again
  C->>Y: the answer, each figure linked to its step
  opt it would change something
    C->>Y: exactly this, yes or no?
    Y-->>C: one yes, one action, one time
  end
```

### What may leave your computer

```mermaid
flowchart LR
  q[A request to a model] --> p{Is this data<br/>allowed there?}
  p -- no --> stop([Refused])
  p -- yes --> e{Has the model passed<br/>the exam for this work?}
  e -- no --> mark([Refused or marked])
  e -- yes --> l{Within size, limits<br/>and cost?}
  l -- no --> stop
  l -- yes --> m([Asked])
```

The diagrams show the design; the code is in [src/finbuzz](src/finbuzz), and the decisions behind it in [docs/decisions](docs/decisions).

## Built with

| Part | Technology | Where |
|---|---|---|
| Pages | React 19, React Router, React Query, TypeScript, Vite, WebGL 2, three.js | [frontend/src](frontend/src) |
| API | FastAPI, Pydantic, Uvicorn | [web](src/finbuzz/web) |
| Long jobs | DBOS | [harness](src/finbuzz/harness) |
| Agents | Claude Agent SDK, Deep Agents | [gym](src/finbuzz/gym), [agents](src/finbuzz/agents) |
| Workflows | LangGraph | [workflows](src/finbuzz/workflows) |
| Model gateway | own code, LiteLLM for open models | [models](src/finbuzz/models) |
| Sums | NumPy, pandas, SciPy, statsmodels, arch | [services](src/finbuzz/services), [finance](src/finbuzz/finance) |
| Memory | PostgreSQL, pgvector, FastEmbed | [memory](src/finbuzz/memory) |
| Safety | row-level security, macOS `sandbox-exec`, outside-call blocker | [core](src/finbuzz/core), [sandbox](src/finbuzz/sandbox) |

## Results

```mermaid
xychart-beta horizontal
  title "266 services, the largest areas"
  x-axis ["Data and rulebook", "Risk and sizing", "Company and IPO research", "Stock screening", "Portfolio health", "Journal and coach", "Derivatives and hedging", "Income, bonds, tax", "14 other areas"]
  y-axis "services" 0 --> 110
  bar [37, 25, 21, 19, 18, 16, 14, 13, 103]
```

| Measure | Value |
|---|---|
| Services | 266 in 22 areas |
| Agent roles | 30 |
| Python in `src/` | about 128,000 lines |
| TypeScript and CSS in `frontend/src/` | about 33,000 lines |
| Test files | 471 |
| Last check | the screen tests (1,045) passed on 30 December 2026; the full check has not been run on this copy |

**What has been proved on real data is much less than what has been built.** Many services have only run on made-up or sample data. The Indian rules and data have not been independently verified.

## Run it

Made and tried on **macOS**. Linux should work except reading your own documents, which needs the macOS sandbox.

**Needs:** [uv](https://docs.astral.sh/uv/), Node.js, PostgreSQL 17 (`brew install postgresql@17`) and [pgvector](docs/setup.md#needs).

```bash
git clone https://github.com/PAWANPAHUNE/FINBUZZ.AI---Final-Project.git finbuzz
cd finbuzz

# the skills library Finbuzz is built around, at the version it was checked against
git clone https://github.com/tradermonty/claude-trading-skills upstream/claude-trading-skills
git -C upstream/claude-trading-skills checkout 314ee8b3d4a604d0440cb7c068f694ed18471706

uv sync
(cd frontend && npm ci && npm run build)

export PYTHONPATH=src
uv run python -m finbuzz setup                       # your own closed database
uv run python -m finbuzz add-user you@example.com    # asks for a password
uv run python -m finbuzz serve                       # then open http://finbuzz.localhost:8000/app
```

A new installation has **no holdings**. At the first sign-in it offers to fill an example portfolio, or to take your own. The demo data of the films is not included.

**Optional:**

| For | Do |
|---|---|
| Agent jobs and hard questions | sign in to Claude Code with your own plan: `claude auth login` |
| Routine questions | put a Groq key in `.env` (copy [.env.example](.env.example)) |
| Search by meaning in memory | `uv run python -m finbuzz.memory.get_model`, once |

`.env` and everything in `var/` stay on your computer and are ignored by Git. Full notes, backup and restore: [docs/setup.md](docs/setup.md).

## Use it

1. **First sign-in:** choose the example portfolio, or type in what you own. **Today** then shows what the day did to it.
2. **Research**: check the market, pick a share, ask a document, set your own screen.
3. **Portfolio**: size an order, see what could hurt, rebalance, protect, plan goals, see the tax.
4. **Lab**: test your rules on the past, then practise them on one evening at a time.
5. **Agents**: give a job away. Watch each step, and say yes or no where it asks.
6. **Harness**: see models, limits and memory. The **Stop switch** at the top stops all orders.

"Watch it work" on a page shows how the answer was made.

## What does not work yet

- Only a job in the Gym is an agent. The feature pages are worked out by code.
- No model has passed Finbuzz's exam for agent research, so such answers are marked as unqualified.
- Agents do not see market prices, because the data sources give no right to send them to a model.
- Tax applies a 30% rate to dividends without asking.
- Practice can contradict itself after "Next day", and Options can open on an example instead of your own shares.
- Rebalancing ("My plan") can propose selling whole holdings.
- Journal habits count the example trade.
- Some pictures start below the first screen on a phone.
- The newest money repairs have not had a second review. **Do not rely on a figure for a real decision.**
- Live trading does not exist. It stays off until law, broker, data and security checks are done.

## Roadmap

What is planned, in order. There are no dates: a step ends when it is proven.

```mermaid
flowchart LR
  subgraph Done
    a[Harness and safety] --> b[266 services] --> c[16 features and the Gym]
  end
  subgraph Next
    d[Fix the open faults] --> e[Review the money repairs] --> f[Own real holdings]
  end
  subgraph Later
    g[Licensed Indian data] --> h[Agents that may see prices] --> i[Paper trading with brokers]
    i --> j[SEBI registration and legal review] --> k[Live trading, with approval]
  end
  Done --> Next --> Later
```

| Stage | What will be done |
|---|---|
| **Next** | Close the faults above; pass the model exam for agent work; second review of the money sums; then use it with real holdings |
| **After that** | Verify India rules and data; licensed market data; more agent work on the feature pages; a phone layout |
| **Later** | Broker connections on test accounts; accounts for other people; hosting in India |
| **Only after legal review** | Advice-like outputs, shared strategies, live orders |

## Project layout

```
src/finbuzz/   the program: web, harness, gym, models, services, finance, data, memory, sandbox
frontend/      the web pages
migrations/    the database, step by step
tests/         the checks; scripts/check_all.sh runs them
docs/          setup, architecture, decisions, research
experiments/   the trials behind the decisions
```

## Credits and licence

- Built around [claude-trading-skills](https://github.com/tradermonty/claude-trading-skills) by tradermonty (MIT licence). It is cloned separately and not changed.
- Fonts are under the SIL Open Font License; each licence file lies beside its font.
- No licence has been chosen for Finbuzz itself yet.
- Data from exchanges, price services and newspapers belongs to them. Read their terms before you use it.
