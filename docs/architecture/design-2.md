# Finbuzz, second design: the agents are the product

Decided by the lead, 2026-12-26, after the founder rejected the first look. **This page replaces [design.md](design.md)** and the drawings in `frontend/design/`. Of the old rules only section 7 below survives. "One calm sheet", "Depth: none", "Nothing moves when a page loads", the pale green land and the text margin at the right are cancelled. A page that looks like a retouched old page has failed.

The founder's words (whole message: [founder-messages.md](../founder-messages.md), 2026-12-26 20:43): the look is "very simple", "boring", "not incredible like a flagship agentic ai project"; "nothing agentic ai or intelligence … in which i am able to understand how to use it and track the agentic part"; "entirely confused what to do with it and where to see what"; "for each feature it's the same thing"; the Gym "seems to appear worst and its true use case is not explained".

## 1. The one idea

**Finbuzz is a team of finance agents that works in front of you.** You say what you want to know or get done. You watch them plan, fetch, calculate and check. You get an answer with proof, and nothing changes without your yes.

So the hero of the interface is work being done, not a table and not a form. Three questions are answered on every screen within five seconds, without scrolling, for a person who has never seen it:

1. **What is this for?** One plain question as the title ("Am I taking too much risk?"), never a noun from the code.
2. **What do I do here?** One main action, bright, with an example already filled in.
3. **What did the agents do for it?** The run, visible and followable.

## 2. The menu: six places instead of fourteen

| Place | The question it answers | Holds today's |
|---|---|---|
| **Today** | What happened, what does it mean for what I own, what should I look at? | Day |
| **Agents** | Can somebody do this whole job for me? | Gym (keep the name "Agent Gym" as the page's title), running and earlier tasks, ready workflows |
| **Research** | What is worth a closer look, and what is wrong with it? | Market, sectors, news, find shares, a share, ask a document |
| **Portfolio** | How am I doing, and what could hurt me? | Portfolio, stress, build and rebalance, options and protection, tax, goals |
| **Lab** | Would my idea have worked? | Strategies, practice account, journal |
| **Harness** | How do my agents think, and what may they do? | Memory, skills and services, files, models, guard rails, all runs, improvement |

At the foot: *Waiting for your yes* (with its number), *Stop switch*, *Settings*. All 266 services stay reachable through Harness and the search. Every old address keeps working or leads on. The Guide becomes part of the first visit and of each page's "How this works".

**The ask bar is everywhere** (`⌘K`, and always in sight): type a question, a share, a page, or a whole task. It says before you press which of the three it will do: open, ask, or hand to the agents.

## 3. One logic for every feature, a different face for each

The logic is always the same, so nobody has to learn a page twice:

> **the question** → **what you give** (few fields in plain words, a real example filled in, the rest under "More") → **run** → **the answer in one sentence** → **the picture** → **what to do next** (two or three buttons that carry the result along) → **how the agents did it**

The face is not the same. Each feature has one picture of its own that you could recognise from across the room, and that answers when touched:

| Feature | Its picture |
|---|---|
| Your day | A briefing in three beats: what changed, what it means for *your* holdings, what to look at. Not a dashboard of twelve boxes |
| Health of the market | Fifty lights, one for each Nifty share, over or under its long average; the field is bright or dark at one look |
| Sectors | The 3D relief we have, relit for the new world; or a better idea |
| News | Headlines flowing into the holdings they touch |
| Find shares | A sieve: 50 shares fall through your rules, one rule after another, 10 stay; each rule says how many it removed |
| One share | A dossier led by the price; value range as a band with today's price in it; warnings first |
| Ask a document | The answer beside the real page, the sentence it rests on lit up |
| Size and true cost | One slider for the risk you accept; shares, loss and a bill of all charges move with it |
| Portfolio | What you own as an area; press "a bad month" and see it shrink |
| Build and rebalance | Before on the left, after on the right, the trades as streams between them |
| Goals | A cone of futures towards the goal, with the chance to reach it |
| Tax | The bill, line by line, and the date from which it gets cheaper |
| Options | The profit curve you can pull; the most you can lose always in sight |
| Test a strategy | Your rule's line in a cloud of a thousand lucky ones |
| Practice | A market you can play forward day by day, like a film |
| Journal | A trade as a story: idea, plan, what happened, lesson |
| Agent Gym | The run itself: section 4 |

These are the lead's proposals. A better picture is welcome; the same table with a new coat is not.

## 4. The harness, made visible

**The run view** is the most important component of the app. Large in the Gym, small and foldable on every other result, one component, one language. It reads the saved steps of a run (job [harness-view](../handover/jobs/harness-view.md) gives it as one plain shape). In order of the work:

| Stage | A person sees |
|---|---|
| **Context** | What went along: your notes and limits, files, holdings (kept here or sent), how full the model's window is, what was left out |
| **Plan** | The task taken apart, who does what |
| **Work** | Each turn of the loop: the agent, the service it called, the source behind it with its day, the program it wrote, time and tokens |
| **Checks** | Figures proven, corrected or removed; a repair round when a check failed |
| **Your yes** | What it wants to change, and that nothing happens before you agree |
| **Answer** | Every figure can be pressed and shows the step it came from |

While it runs it moves with the work: a new step arrives, a line runs to the source that is being read, a check closes. After it, the same view can be **replayed** at a chosen speed. A replay is marked "Replay of 26 Dec 2026, 16:07".

**Truth, without exception.** Every node, line and number is a saved step. Most features use no model at all. There the run says so, as a strength: *"Worked out by code from these sources. No AI guessed a figure."* Never draw a thinking agent where none worked, never a made-up time, token or tool.

**Agents on every feature.** Each feature carries one button, *Give this to an agent*, which opens the Gym with the right role, the task written out in plain words and the result attached (for the portfolio: Risk, "Go through what I own and tell me the three things that could hurt me most"). A second, *Explain this to me*, uses the explanation that services already offer. So a person meets the harness everywhere and always knows which parts are code and which are a model.

### The Agent Gym

Its use, in one line: **give away the whole job, not one question.** What takes a person an evening on six websites (read the filing, value it, compare, size it, count charges and tax, write it down) becomes one sentence and a run you can follow.

- **Before:** not an empty box. Four to six *missions*, each a real job with what it gives you, who works on it, how long it took last time. One press starts it, or fills it in to change. Below: your own words. Role, effort and engine are chosen by Finbuzz and shown; changing them lies under "Choose yourself".
- **During:** the run view, large. Who leads, which helpers, which of the 266 services were found and why these. You can stop it, and you answer its questions inside it.
- **After:** the answer first, with proof; then what it would have taken by hand (only as the list of services and sources used, never as invented hours); then *Save as a workflow*, *Do it every week*, *Ask further*.
- An earlier run can be replayed at once, so that somebody who opens the app cold sees the harness work within ten seconds.

## 5. First visit

A person who has just signed in is asked one thing: *look round with an example portfolio* (marked as made up) or *begin with my own*. Then four steps on the real pages, each doing something real: read your day, look at one risk of the portfolio, hand a job to an agent, find the harness. It can be left at any time and found again. No page is ever empty: it shows what it will show, with the button that fills it.

**Today, for someone who owns something**, in this order: one sentence on the market; what that did to *their* money; at most three things to look at, each with its reason and its button ("ICICI Bank is 16.2% of your money, your limit is 15%: see what bringing it down costs"); what the agents did since yesterday and what waits for a yes. Everything else is one press away. These are checks and limits, never advice to buy or sell.

## 6. Look and movement

The founder's references ([study](../handover/jobs/ref-study.md)) share a language: a dark or deeply coloured room with real light in it; one bright object that stays and turns into the next thing; glass and glow used on *one* thing; real screens floating in depth; two to five words at a time, soft into focus; things flow into each other instead of being swapped.

- **Dark first.** Night is the flagship; light is made with equal care, after it. Depth is real: layers, light, soft shadow, blur behind what lies above.
- **One living thing: the Core.** The agents have a body: a shape of light that idles, thinks, reaches out to a source, checks, waits for you, is done. It is the same object in the ask bar, the run view, the Gym, the sign-in and the film. It is drawn, not a stock orb, and its states are true states of a run.
- **Not the look everybody has:** no purple-to-blue gradient on everything, no row of equal cards with an icon on top, no glass on every box, no neon on figures, no fake terminal, no emoji. If a stranger could swap the name for another AI product, it is wrong. Something in it must be about markets, money and India: figures, time, the trading day.
- **Type with character** and figures that line up. Titles are questions in large, light type. Free licences only, files in the repository.
- **Buttons** that feel pressed: one main action on each screen, clearly different from the rest; every state designed (rest, hover, press, work, done, refused).
- **Movement explains.** What you press becomes what opens. A result grows out of the run. Figures settle into place once. Lists arrive in order. 60 pictures a second on this Mac (8 GB), nothing over 200 ms before something answers, nothing that makes a person wait to read. `prefers-reduced-motion` gets a calm, complete version.
- **Dense when wanted:** a trader can fold everything open. Calm at first, never thin.

## 7. What stays from the first design

- A figure says how well it is known: known, partial, old, kept back, not known, in words beside the mark. Never `0`, a dash or an empty place for "not known".
- What is *yours* (your limits, trades, notes, your yes) has one colour that nothing else has.
- Gain and loss have a sign and a word, never colour alone. Indian grouping (₹12,34,567). Two places at most.
- Made-up holdings are marked on every page. Source and day of a figure are one press away, and old data says so without being asked.
- Contrast AA, keyboard, screen reader, touch sizes, phone width.
- Plain words. No name from the code in any sentence.

## 8. How it is judged

By eyes, on pictures and on film, against the founder's references placed beside it, and by a stranger who opens it cold (job [newcomer](../handover/jobs/newcomer.md)). Tests that pass are the floor, not the proof.
