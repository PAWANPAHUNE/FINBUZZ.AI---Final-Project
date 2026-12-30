# The story of a run: what the server gives and what each value means

For whoever draws a run (job `ui`). The shapes are typed in `src/finbuzz/web/story/shape.py`; nothing else is ever sent. Made by job `harness-view`, 2026-12-26.

**One rule before all others: every value here was saved with the run.** Nothing is guessed, smoothed or filled in. `null` means "not recorded", or "not for this reader", never zero. Which of the two is said in `not_recorded` (a list of plain sentences) and in `held_back` (one sentence).

## Addresses

| Address | Gives |
|---|---|
| `GET /api/runs/{id}/harness` | The whole story of one run, the same shape for a service, a question, a workflow and a Gym task |
| `GET /api/runs/{id}/events?harness=true` | The live stream of today, with one more event, `harness`. Its data is **the whole story again**, first at once and then after each step or change. Replace what you hold; there is nothing to merge |
| `GET /api/gym/missions` | Six real jobs for the start page of the Gym |
| `POST /api/gym/missions/{id}/runs` | Starts one, as it is or with changed values |
| `GET /api/tour` | As today, and each feature carries `agent_task` and `next` |
| `GET /api/tour/{key}/after?run={id}` | The same two, filled with what was typed for that answer |
| `GET /api/today` | The day in one answer, from what is saved |

| `POST /api/answers` | The newest saved answers of a whole page, each with its day and whether it still holds |
| `POST /api/tour/{key}/try` | Starts the example of a feature |

A run of somebody else, or none, is 404. Without a sign-in it is 401.

**Who calls them in the web app** (branch `look`):

| What a page writes | What it gets |
|---|---|
| `useAsked({capability, given})` (`workspaces/asked.ts`) | The saved answer at once, the newer one when it is there, and `outdated`, a sentence. All parts of a page go in one request (`lib/last.ts`) |
| `useFeature(id)`, so also `FeaturePage` | The newest answer of the person's own, whatever they typed for it. `old`: a newer one is being made, and `now` is the run that makes it. `outdated`: why it no longer holds, when nothing makes a newer one |
| `jobOf(key)` with `Silver` | The job of `/after`, with what the person typed. A page that writes its own words, `jobOf(key, task)`, keeps them |
| `FeaturePage` | `next` of `/after` under "More", as "Where it can go on" (`page/Onward.tsx`) |
| `tryIt(key)` (`tour/tryIt.ts`) | Starts the example and gives the address of the page where its answer stands (`page/answerAt.ts`) |
| `useDay()` (`today/server.tsx`) | `/api/today`. Today takes from it what no answer of the page knows: a close stop, a day that changes the tax, and what the agents did |
| `Silver` and the run view (`run/`) | The story, live and after |
| The Gym (`gym/missions.ts`) | The missions |

## The story

```
version        1
run            what was asked, by whom it was led, and how it stands
made_by        code, model or both, with the sentence the page may claim. null while the run goes on
context        what went along to the model, what stayed, and how full its window was
plan           the parts of the task and who took each. [] when there was no plan
work           every turn in order
checks         what was proven, corrected, removed or not checked, and the repair rounds
yours          what waited for your yes, and what you said
answer_refs    from each figure of the answer to the turn it came from
not_recorded   plain sentences: what this run does not hold
held_back      why parts are empty for this reader, or null
```

### `run`

| Field | Meaning |
|---|---|
| `id`, `kind` | `service`, `ask`, `gym`, `workflow`, `exam` or `improve` |
| `title` | The question or task in the person's words; for a service its title |
| `does`, `uses` | Plain name and id of the service or workflow. `null` for a question |
| `role`, `effort` | Who led a Gym task (`{id, name}`), and `quick`, `normal` or `deep` |
| `mission` | The id of the mission it was started from |
| `status`, `state`, `over` | As in `/api/runs/{id}`; `over` is true when nothing more will come |
| `progress`, `reason` | What it is doing now; why it waits or gave nothing |
| `created_at`, `started_at`, `finished_at` | Pressed, begun, ended. `started_at` is recorded since 2026-12-26; older runs have `null`, and then the time in the waiting line is not known |
| `made_up` | True when a source of the answer is invented |
| `example` | True when Try it started it: the values typed are the example's and not the person's |

### `made_by`: what the page may claim

`by` is `code`, `model` or `both`; `says` is one finished sentence, to be shown word for word. `models` and `sources` are names for people.

- `code`: no model was asked in this run. *"Worked out by code from NSE daily files and Yahoo Finance. No AI took part."*
- `both`: a model chose or wrote, services and sums gave the figures.
- `model`: a model wrote it and no service or sum stood behind it.

**Never draw a thinking agent when `by` is `code`.** Most features are code.

### `context`

| Field | Meaning |
|---|---|
| `says` | One sentence for the head of the stage |
| `window` | One entry for each model call: `{turn, model, used, of}`. `used` is what the provider counted as read. `of` is the most this call was allowed; `null` in runs from before it was recorded. `null` for the list: no model was asked |
| `parts` | What the **last** call was made of: `{what, about_tokens}`. Counted from the length of the saved text, so near and not exact: write "about" |
| `entered` | What the person gave to a service: `{label, lines}` |
| `notes` | Your notes that went along: `{id, kind, text}`. `[]`: none fitted. `null`: notes were not looked at |
| `limits` | The rules you set for this task |
| `files` | `{id, name, kind, model_saw}` |
| `holdings` | `{used, model_saw, turns, says}`. `model_saw` is `figures`, `places` (it saw where a figure stands and not the figure) or `nothing` |
| `offered` | Services and methods that the finder put before the model at the start, with `why`: the words of the task that led there, or that the ready job names it. Written by code |
| `left_out` | `{what, why}`: notes that stayed, figures that may not leave this Mac, rows that were cut, all with the reason |
| `pages` | `{turn, at, says}`: before this turn the older talk was replaced by one page, because the window was full |

### `plan`

`{id, part, who, state, turn, after, asks_you}`. `part` is the words of the task part; `who` the role or `null` when code does it; `turn` the entry in `work` that did it; `after` the ids that had to be done before; `asks_you` that it waits for a yes. A workflow always has a plan. A Gym task has one only when helpers were used. A service and a question have none: `[]`. Draw no plan then.

### `work`

One entry for each turn, in the order it began. A turn whose `parent` is set happened inside another one.

| Field | Meaning |
|---|---|
| `id` | Stays the same from `next` to `done`. Not for people's eyes |
| `step` | The saved step at `/api/runs/{id}/steps/{step}`, or `null` while there is none |
| `state` | `next` (chosen, not begun), `now`, `done`, `failed`, `refused` (you said no, or it may not), `skipped`. `null`: how it ended is not shown to this reader, as `held_back` says |
| `kind` | see below |
| `agent` | `{id, name}` of the role that did it; `null` for code |
| `title`, `asked`, `came` | What it is, what was asked and what came, one plain line each. `came` is `null` when nothing came or it was not saved |
| `why` | The model's own reason, in its own words. Mark it as such |
| `found_by` | How the finder came to offer this service. Written by code |
| `uses`, `ref` | Id of the service, and the name of its result in the answer, such as `r3` |
| `sources`, `day` | `{name, what, fetched_at, model_may_read}`, and the day the figures belong to |
| `at`, `ms` | When it was saved and how long it took: it began at `at` minus `ms`. `null` when it had to wait for you or for a model, because the pause was not measured |
| `model`, `tokens`, `paid_by` | Model turns only. `tokens` is `{read, written, from_store}`. `paid_by` is `free`, `plan` or `paid` |
| `model_saw` | What the model was shown of the result |

| `kind` | What happened | Draw it as |
|---|---|---|
| `model` | A model was asked. The only kind that may look like thinking | the Core |
| `service` | One of the 266 services calculated | a tool |
| `source` | Data was read from a source, or from what you saved | a line to the source |
| `sum` | One exact calculation | |
| `program` | A small program the model wrote ran in the closed box | |
| `helper` | A part of the task went to a specialist. Its own turns have this one as `parent` | a second agent |
| `search` | The finder looked for a service, or its description was read | |
| `decision` | The model wrote down a decision with its reason | |
| `code` | A part of a service's own work without a source | small, or folded |

**While it runs:** when a model has chosen three actions, all three are there at once as `next`; the one at work is `now`. So something true is always moving.

**Replay:** play `work`, `checks.checks`, `context.pages` and `yours` by `at`. Everything has its real time.

**A service that saved no steps** is one turn with its sources on it. `not_recorded` says so.

**A result that no model was allowed to see** has `model_saw: "places"`, and in a run with a model its `came` names no figure: "3 figures, kept on this Mac". The person reads the figures in the answer. A failure of such a service says "It could not be done" and not why, for the same reason.

### `checks`

`proven` counts figures of the answer that lead to a turn or to your own words; `corrected` those a check found and the model repaired; `removed` those taken out; `not_checked` those that stand in the answer without proof, such as whole numbers up to 10. `null` means nobody counted.

- `checks`: `{name, result, says, turn, at}`; `result` is `passed`, `found` or `not_checked`. A check that could not check says so. Never draw `not_checked` as a tick. The names of today:
  - *Every number has its proof*: each look at the figures of an answer.
  - *Did every value come from you or from a service?*: values that a model chose by itself for a service.
  - *Is everything there, and new enough?*: what was missing or too old.
  - *May this model give a judgement?*: a judgement that went from Groq to Claude.
- `rounds`: `{turn, found, at, repaired_by}`, one for each time an answer was sent back.
- `exams`: `{model, work, state, says}`: whether this model has passed Finbuzz's exam for this kind of work. `not passed` also means "never sat it".

### `yours`

`{id, says, state, asked_at, decided_at, turn}`; `turn` is `null` when a service asked by itself; `state` is `waiting`, `yes`, `no` or `too old`. The values that a yes covers are at `GET /api/approvals`; answer at `POST /api/approvals/{id}`.

### `answer_refs`

`{where, start, end, text, proof, turns, label, how}`. `where` is the place in `result.payload` of `/api/runs/{id}`: `text`, `headline` or `facts.0`. `payload[where].slice(start, end)` is the figure, counted as JavaScript counts. For `facts.0` the figure is the whole value and both are 0.

`proof` is `service`, `sum`, `read` (opened by the model), `you` (you said it yourself) or `none`. For a single service only the facts with a digit have an entry. When a figure stands in several results, `turns` names them all, the likeliest first. `text` is `null` for a figure that may not leave this computer; cut it out of the answer yourself.

## Four real examples

Written by the route itself from saved runs of 26 December 2026, on made-up holdings. A test reads all four against the shape.

| Example | What it shows |
|---|---|
| [A loan, asked in the Gym](harness-view/gym-loan.json) | Claude chose, code calculated. The check sent the first answer back, because nobody had given the model "240 months"; it then worked out 20 × 12 |
| [One service](harness-view/service-position-size.json) | No model at all: one turn, because this service saves no steps of its own |
| [A service that waited for a yes](harness-view/service-with-a-yes.json) | `yours`, and the steps inside the service |
| [A workflow](harness-view/workflow-holdings.json) | A plan of three parts, two of them side by side. The worth of the holdings is written as ₹0,00,000 here, because it was worked out from prices that stay on this Mac |

All four are from before the start of the work and the room of each call were saved, so their `not_recorded` is longer than that of a run of today.

## Missions: `GET /api/gym/missions`

`{"missions": [...]}`, six, in the order to show them.

| Field | Meaning |
|---|---|
| `id`, `title` | "The health of my portfolio, and the three things that could hurt it" |
| `you_get` | Three or four plain lines: what stands in the answer |
| `task`, `role`, `effort`, `limits` | What is sent when you press start: the text, `{id, name}`, `normal` or `deep` |
| `reads` | `{what, why, private}`: what it may look at |
| `services` | `{id, title, does, there}`: those it will probably need. They are put before the agent at the start; it chooses by itself |
| `asks_for` | Boxes the person may change before the start: `{name, label, value, help, kind, choices}`. `{name}` in `task` and in `limits` is the place of the value; all values are texts. `kind` is `name`, `symbol`, `words`, `number`, `percent`, `day` (2023-12-29), `days` or `months`. `choices` holds the saved portfolios, or is empty |
| `needs` | What must be there first, such as saved holdings: `{what, there, open}`. `there` false: show it before the start button |
| `last` | `{run, at, seconds, state}` of the newest finished run of this mission, or `null`. `seconds` is `null` when the run had to wait, or began before the start was written down |

Start: `POST /api/gym/missions/{id}/runs` with `{"values": {...}, "task": "…"}`, both optional (`task`: the person rewrote the text). Gives `{"id": run}` as `/api/gym` does. A value that does not fit is 422 with `[{field, problem}]`, `field` being the name of the box.

## Every feature: `GET /api/tour`

Each feature has two more fields.

- `agent_task`: `{role: {id, name}, effort, button, task, takes, example}`. `task` holds places such as `{symbol}`, `takes` says where each value comes from (`{name, from, example}`), and `example` is the whole text with the examples in it.
- `next`: two or three of `{key, title, why, opens, service, there, brings}`. `key` and `title` are the feature, `opens` the service to show with its name in `service`.

**After an answer: `GET /api/tour/{key}/after?run={id}`.** The server fills in the values, so a page needs no rule of its own:

- `agent_task`: `{role, effort, button, task, files}`, ready for `POST /api/gym` as `{task, effort, agent: role.id, files}`. `null` when a needed value was not typed, or when the service of this run never asks for it; `why_not` then says it in one sentence.
- `next`: as above, with `values` in place of `brings`: what goes into the form of `opens`.

A run of another person, or one that is not of this feature, is 404.

**What goes along, and why no more.** The text of a task goes to a hosted model. So it holds only what the person typed for this answer, never a figure of the answer: the source of that figure may forbid it, and the agent works it out again under the rules of the Gym. Into a form go typed values, the id of the run, and names or days out of an answer. A figure in a form would count as typed by the person. A page must not add one either.

## The day: `GET /api/today`

Only from what is saved: it asks no source and starts no service, so it answers in some 15 ms, and in under 300 ms the first time. Each value has the day it belongs to. What is being worked out again says so in `renewing`, and the old answer stays until the new one is there. The rules are in `src/finbuzz/web/today/rules.py`.

| Field | Meaning |
|---|---|
| `day` | Today in India |
| `market` | `{says, day, status, value, change_percent, source, run, feature}`. `status`: `ok`, `partial`, `stale` or `none`. With `none`, `says` tells what is missing. `run` is the newest saved answer about the market, to open |
| `money` | `{says, change, change_percent, value, day, since, holdings, not_counted: [{name, why}], movers: [{symbol, name, change, change_percent}], notes, run, status}`; `says` is finished. The change is from the close of `since` to the close of `day`. `null` when nothing is saved as owned |
| `look_at` | At most three: `{rule, title, why, figure: {label, value, unit}, limit, source, day, feature, opens, brings, button}`. `limit` is your own limit in words, or `null`. "(the usual value)" behind it: the box was left as it was, so nobody set it |
| `more` | The looks after the first three: `{rule, title, feature, opens, brings}`. Say how many there are |
| `not_looked_at` | `{rule, why}`: rules that could not be checked. Never leave this out when `look_at` is empty: "nothing to look at" may only be said when this is `[]` too |
| `since` | What agents, workflows and schedules did since yesterday: `{run, title, kind, state, at, says}`, at most ten; `more_since` counts the others |
| `waiting` | What waits for a yes: `{id, says, run, asked_at}` |
| `renewing` | `{what, since}` |

| `rule` | When it speaks |
|---|---|
| `old_data` | The newest price is older than the last day the exchange was open. It always stands first |
| `near_stop` | An open position of the journal closed within 3% of your stop, or past it |
| `over_limit` | A holding, sector or number is outside a limit you saved, with a portfolio or under Risk limits. The usual marks are not yours, so they do not count here |
| `results_ahead` | Results of a share you hold within the days of your own limit, or 7 days without one |
| `dividend_ahead` | A dividend, bonus or split of such a share within 7 days |
| `tax_from` | Within 30 days a holding with a gain counts as held long |

A made-up look:

```json
{"rule": "over_limit", "title": "HDFCBANK is above your limit for one holding",
 "why": "It is 57.1% of Main at the closing prices of Thu 24 Dec 2026. You set: every single holding: at most 50%.",
 "figure": {"label": "Part of Main", "value": 57.14, "unit": "%"}, "limit": "every single holding: at most 50%",
 "source": "yahoo", "day": "2026-12-24", "feature": "portfolio", "opens": "portfolio.health",
 "brings": {"portfolio": "Main"}, "button": "See your limits"}
```

These are checks against your own limits, never advice to buy or sell.

## The last answers of a page: `POST /api/answers`

A page with a dozen answers asks for all of them in one request and shows the last ones at once, each with its day. It starts nothing unless the page says `renew`.

```json
{"asks": [{"capability": "market.breadth", "given": {}, "renew": true},
          {"capability": "news.reactions", "given": {"symbols": ["INFY"]}}]}
```

At most 40 asks; the answers come in the same order. `given` holds what the page would send to the service: an answer to other values is never put in its place. `any_values: true` takes the newest answer of the service whatever was typed. Runs of an example (their title begins with "Example: ") never count as yours.

| Field | Meaning |
|---|---|
| `state` | `there`: an answer. `no_answer`: it was asked, and `run.reason` says what is missing and what to do. `none`: never asked. `writes`: this service saves something, so it is not asked here. `missing`: no such service. `wrong`: the values do not fit, see `problems` |
| `run` | As `/api/runs/{id}`, without its steps |
| `day`, `made_at` | The day the answer speaks of, and when it was worked out. Show the day beside the answer |
| `outdated` | `null` when it still holds, else `{code, why, since}`, with `why` as a finished sentence |
| `renewing` | The run that is making the new answer, or `null`. Keep the old one on the page until it is done |
| `last_try` | `{run, at, why}`: a later try that brought no answer |

| `code` | When |
|---|---|
| `your_records` | A record of yours that the answer was made from changed: a portfolio, a limit, the journal, the practice account, a saved filing, the owners you typed |
| `new_day` | A newer trading day is over, or the answer was about the day it was made and that day is over |
| `more_data` | Something was missing in it, and data that it asks for came later |

An answer about a day of the past stays as it is, and so does a sum of typed values. An answer about a time long over, such as a back-test until 2022, does not grow old from day to day; one about yearly figures does after 30 days. `renew` never starts an answer that a model had a part in, and a run that Finbuzz starts by itself can ask no model: a part that needs one ends with `reason_code: "only_you"`. After a try without an answer it waits ten minutes, for a newer day two hours. `GET /api/runs/{id}` carries the same `outdated`. A price that a source corrects later is not noticed.

## Try it: `POST /api/tour/{key}/try`

Starts the example of a feature with everything it needs, so the button needs no form. "Ask a document" brings its own two pages about a company that does not exist and puts them once among the person's files.

- `201 {id, opens}`: the run and its service. Its title begins with "Example: ". Its values are nobody's own, so `/after` gives no agent task for it and no values for the next forms, and its story has `run.example: true`.
- `409 {detail: {why, opens}}`: it cannot run by itself, because it would save something or needs a portfolio, an account or words of the person. Show `why` and open the service `opens`.
