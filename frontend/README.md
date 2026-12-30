# The web app of Finbuzz

React and TypeScript, built once with Vite, served as files by `src/finbuzz/web/spa.py` under `/app`. No Node while Finbuzz runs. Why: [ADR-014](../docs/decisions/ADR-014-frontend-base.md). The look and the logic of every page: [design-2.md](../docs/architecture/design-2.md) (binding).

```bash
cd frontend
npm ci                    # once; no package runs a program of its own (.npmrc)
npx tsc --noEmit          # types
npm run build             # writes src/finbuzz/web/app/ : never commit it in a page job, the lead does
A=$PWD/scripts/claude2/alone.sh
$A node node_modules/.bin/vitest run src/page          # parts
$A node node_modules/.bin/playwright test tests/shell.spec.ts   # a person's way, on a scratch app
```

Never a Vite watcher and a test at the same time (8 GB). Packages are pinned and at least a week old; a new one needs a reason in your report.

## The world: graphite and amber

**The room is grey and black. Amber, from yellow into orange, is you: everything you can press or pull, and what you own. The agents are silver.** Every part in every state stands on one page of the running app: **`/app/parts`** (not in the menu). Look there first.

| Rule | How |
|---|---|
| Amber is what you press, pull or have chosen (`--c-press`, `Main`, `button`, `slide`, the place you are in) | One full amber button on a screen; the others are glass with an ivory word and turn amber under the hand |
| The yellower amber is what is yours: money, limits, trades, notes, your yes | `--c-yours`, class `yours`, `button yes` |
| Silver is what the agents do | the Core, streams, lights. Never on a button |
| Doubt is mist on a mirror, not a colour of alarm | `--c-doubt`, classes `partial`, `stale`, `unknown`, `kept` |
| Loss and gain have a sign and a word | `loss`, `gain` with `lib/figures.ts` |
| Every other colour is money, never a button and never the only sign | see "The colours of money" |
| One light for the whole room: soft white from the upper left, a low amber glow in the lower right corner | It is there by itself. Say the day with `mood` on `Page` (-1 falling, 1 rising) and it changes |
| Depth | `slab` stands in the room, `slab over` nearer to the eye. A picture has no box. Glass only for the ask bar |
| Type | One family: words in Manrope, figures in Archivo (digits, ₹, %, + and −; it comes by itself). Titles 500, body 17, nothing under 15. Large figures proportional. Never small grey on black: `--c-ink-2` for words, `--c-ink-3` only for what is off |
| Movement | `--m-curve` for everything; `className="arrive" style={{"--n": 2}}` for a part that comes in order, once; `Focus` for a title. Never on scroll. `src/motion/` does the rest by itself: a large figure counts up once as it arrives (a copy over it; the true figure stands in the page all the time), a picture is uncovered, a card leans to the pointer. `prefers-reduced-motion` is kept by the tokens |

**The colours of money** (`styles/tokens.css`, all shown on `/app/parts`):

- **Lines and parts of a chart**: `--chart-1` to `--chart-8` in this order: saffron, sapphire, lagoon, vermilion, ruby, amethyst, orchid, old gold. A line keeps its colour when another one is hidden. Always a word beside it.
- **Kinds of holdings**: `--asset-equity -etf -fund -gold -government -bond -trust -derivative -cash -other`; `<span className="asset" data-asset="mutual_fund">Fund</span>` gives the mark, with the names of the server. Never the mark without its word.
- **The agents**: `--c-silver`, for a line, a bead or a stream.
- **The grade of a room**: `--grade` is a faint light from the upper right, another one for each of the six places (`--grade-today -agents -research -portfolio -lab -harness`). `shell.css` sets it. A page may mix its own soft light from `var(--grade)`; it is never the colour of a word.
- **One large figure**: class `figure`, or `--w-figure` and `--ls-figure` for a size of your own.

`styles/tokens.test.ts` works out the contrast: 4.5 for words, 3 for marks. A colour that a canvas reads is plain hex.

Dark is the only look for now. Use the variables of `styles/tokens.css`, never a colour of your own; light mode comes under the same names.

## How to build a page of a feature

The logic is always the same: **the question → what the person gives, as a sentence → the answer: one figure, one sentence, one picture → at most three next steps → everything else behind "More".** `page/FeaturePage.tsx` is that logic; a feature only says what is its own:

```tsx
import { Face } from "../faces/size/Face";
import { FeaturePage, type Look } from "../page/FeaturePage";
import { Blank } from "../page/Sentence";

const looks: Look[] = [{
  id: "risk.position_size", name: "How many fit", button: "Work it out", works: "Counting",
  says: <>I buy at <Blank path="entry" name="Price at which you buy" before="₹" /> and give up at <Blank path="stop" name="Price at which you give up" before="₹" />.</>,
  picture: "How many shares fit, and what is lost at the stop",
  steps: (g) => [{ name: "Practise it first", to: "/app/lab/practice", state: { again: { give_up: g.sent.stop } } }],
  job: (g) => `I look at a share at ₹${g.sent.entry}. Work out how many fit.`,
}];
export const SizePage = () => <FeaturePage of="size" Face={Face} looks={looks} />;
```

- **A `Look` is one service.** A feature with several has a word for each above the picture. The page opens with the newest saved answer, or works out the example at once. `quick`: marked slow, but its example is not. `asks`: a model takes part, so nothing starts before a press. `writes`: each visit begins a new one and only a press saves it; `draft(of)` draws the picture from the typed words before that. `sample`: a recorded answer from `faces/samples` for what takes long; the page says that it is not the person's.
- **The sentence** (`page/Sentence.tsx`): `Blank` is a box of the form as a word, `ChoiceWord` a list, `CellWord` a cell of a table, `ListWord` a list with commas, `OpenWord` opens the boxes behind "Set more". For a press that changes something outside a `Look`, `lab/useWrite.ts` holds the values and sends nothing of an example.
- **Values go along** with a step in `state: { again: { … } }`; only an id, a name or a symbol may stand in the address (`?symbol=INFY`). The next page fills its boxes and works it out.
- **The picture** (`faces/<key>/Face.tsx`) is yours. Its head is `faces/portfolio/Top.tsx`: the figure, its sentence, and under them the silver line of the agents (`run/Silver.tsx`), which opens the run and gives the job to an agent. With `data-fits` on its section and `data-picture` on the part that may shrink, it ends where the screen ends; `padding-right: var(--corner, 0px)` keeps the resting Core free.
- **Metal of a picture**: put `<Under />` (`metal/Under.tsx`) first in a box with `position: relative`; every element with `data-metal` inside it is drawn as a body of metal at its own place and size, at most 48. Anything else: `forge(canvas, draw)` from `metal/smith.ts`.
- `useService(id, …)` (`page/useService.ts`) is one service without the page around it. An `ApiError` with `doubt` needs the tick "I looked at every value. They are mine."
- What follows an answer (the job for an agent, `More` → “Where it can go on”) comes from the server: [harness-view.md](../docs/architecture/harness-view.md), “Who calls them”.
- **`<Run id>`** (`run/Run.tsx`) is the same story as the large picture: who worked, where the figures came from, the six stages, the time. `small` is one line that opens. `auto` plays a saved run at once, `brief` leaves the details out, `may` names services that stand dim until they are used. It measures the room that is left and ends above the ask bar, so put nothing between it and the foot of the page. `run/scene.ts` reads the saved story and adds nothing to it: **no step, line or time is ever made up there.** A replay always says so, with its date.
- **`<Core state size label>`**: `rests thinks reaches checks waits done refused`. Its states are true states of a run. **Never show it thinking where no model works**; for a service that only calculates use `reaches`.
- Other parts of `styles/parts.css`: `slide`, `either`, `chip`, `band`, `t` (tables), `facts`, `fold`, `lines`, `approval`.

**Every other service** has the same page without a line of its own (`capability/CapabilityPage.tsx`): `Worded.tsx` makes the sentence from its boxes, `shape.ts` chooses the figure and the picture from its answer, `Shown.tsx` draws them. `homes.ts` says which services live on the page of a feature, and which ones ask a model and therefore never start by themselves. A service with a picture of its own stands in `faces/of.ts`.

**Put your page in:** change its line in `routes.tsx`. Old addresses lead on by themselves; use the new ones in links, always with `<Link to=… viewTransition>`.

## Whose folder

| Folder | Owner |
|---|---|
| `shell` `styles` `metal` `page` `run` `gym` `ask` `way-in` `land`, the pages Today and Harness, `routes.tsx` (each owner changes the lines of their own pages) | `ui` |
| `workspaces` `tour` `capability` `charts` `plots` `guide`, Research, Portfolio and Lab | `ui-b` |
| `faces/<key>` | whoever draws that picture |
| `api` `lib` | both: add, never change what is there |

Need something in another's folder? Write it in your report, or make a small commit that says so.

## What is there

- **`api/client.ts`**: `api.*`, one function for each route. A refusal is an `ApiError` with `problems: {field, where, problem}[]`; `field` is the `path` of a box. `status` 0: Finbuzz did not answer. Reading goes through TanStack Query.
- **Forms:** `api.form(id, example, link)` gives the boxes with what this person saved or with the example. `api.submit(id, sent, more)` takes **what was typed, as text, by `Field.path`**; a tick is `"on"` or left out. The server reads `5,00,000`, pasted rows and days: never read a figure yourself. `link` fills a box from the address with an id, a symbol or a market, never with a figure. `capability/GivenForm` draws any form whole.
- **`lib/answer.ts`**: `answerOf(run)` gives the `Answer`, or null when there is none; then `run.reason` says why. `run.result.provenance_kind` `synthetic` means made-up data: say so.
- **`lib/figures.ts`**: `figure(value, unit)` for any value of an answer; `money`, `number`, `percent`, `change` (with its sign), `day`, `moment`, `time`. Decimals arrive as text: do not turn them into numbers.
- **`lib/useRun.ts`**: `useRun(id)` gives `{run, text, line, error}`: the saved run, what a model is writing, and `live`, `again` (reconnecting) or `over`. `""` for no run.
- **`lib/useUrlState.ts`**: a period, a tab, a share in the address. Never a holding or an amount.
- **`lib/States.tsx`**: `Empty`, `Loading`, `Band`, `Failed`. **`lib/Icon.tsx`**: the icons, always beside a word.
- `shell/Sheet.tsx` (`Sheet`, `Block`) carries the pages of before; new pages use `Page`.

## Journeys

`tests/serve.py` makes a Finbuzz of its own in `/tmp` with two accounts and made-up models, and removes it. `tests/help.ts`: `signIn`, `noBarrier` (axe, WCAG 2.2 AA), `complaints` (console and content policy). Build first: a journey reads the built files. A question with the word "slowly" saves four steps, one each half second. `FINBUZZ_SHOTS=<folder>` keeps pictures. `FINBUZZ_TEST_PORT` when two builders run at once.

## Rules the content policy enforces

No `style` attribute in markup that comes from the server, no inline script, no file from another host. In React `style={{...}}` is set by code and allowed; use it for `--variables` and measured places, everything else goes into a stylesheet.
