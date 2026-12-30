# How Finbuzz looked (first design)

**Replaced on 2026-12-26 by [design-2.md](design-2.md): the founder rejected this look. Kept as history.**

Status: decided by job `fe-0a`, 2026-12-26. Whether it is outstanding is judged by the founder's eyes. Drawn in [frontend/design/](../../frontend/design/): [parts](../../frontend/design/parts.html), [the day](../../frontend/design/pages/day.html), [one service](../../frontend/design/pages/capability.html), [one share](../../frontend/design/pages/share.html). Values: [tokens.css](../../frontend/design/tokens.css). Base: [ADR-014](../decisions/ADR-014-frontend-base.md).

If you build a page and have no design skill: read this page once, open `parts.html` beside your editor, arrange parts, and check your page against the list at the end.

## The character

**A survey map of your money: one calm sheet, dense with figures, on which you can see at a glance how well each figure is known, and what on it is yours.**

It is a tool of a person who reads figures all day. The likeness to a map gives four things and no more: the type of signs in a park, the colours of a printed sheet, the density, and the marks for "measured", "guessed" and "not surveyed". It gives no pictures: no contour lines, no compass, no paper.

## Four rules that make a page belong

1. **One sheet, not cards.** A page is one white sheet on green land. Sections are divided by a hair line. A box stands only around something you answer (an approval), something you must know first (a band), or an empty place.
2. **The margin says where it comes from.** Every section has a margin at its right: the day, the source, how old, what was left out, whose limit. The reader never opens a window to learn that. Under 1200 pixels the margin stands under its section.
3. **The mark says how well it is known.** Whole, broken line, dotted line, hatch. See "Figures".
4. **Magenta is you.** What you typed, traded, wrote, set as a limit or must say yes to is magenta with a diamond or a flag. Nothing else is. In a sentence only the value is magenta ("at most 10%"), not the words around it. So your hand is always visible beside the machine's.

## Colour

| Token | Job | Never |
|---|---|---|
| `--c-land`, `--c-land-hover` | The ground around the sheet: rail, top line, phone bar | Behind a table |
| `--c-sheet`, `-2`, `-3` | The sheet; margin and table head; row under the pointer | A fourth step |
| `--c-ink`, `-2`, `-3` | Text; second text; not known, disabled | Grey from elsewhere |
| `--c-line`, `-2` | Hair line; the edge of anything you can operate | The hair line around a field: it is too weak |
| `--c-press`, `-hover`, `-tint`, `--c-on-press` | Water blue: whatever can be pressed, and what is chosen | Decoration, plain figures |
| `--c-yours`, `-tint` | Yours | Anything a program made |
| `--c-doubt`, `-tint` | Partial, old, soon | A warning about a loss |
| `--c-gain`, `-tint` | A gain; passed, kept | A button |
| `--c-loss`, `-tint` | A loss; broken, failed, takes away | Attention in general |
| `--c-hatch` | The hatch of a figure that was kept back | A pattern for looks |

Light and dark are both chosen by hand; dark is not light turned round. The system decides, the person can overrule it with `data-theme="light"` or `"dark"` on `<html>`. Every pair in use is worked out by `node frontend/design/contrast.mjs`; the table is at the end.

## Type

| | Family | For |
|---|---|---|
| `--f-sans` | **National Park** 400, 700 | Everything code worked out, everything you press, headings |
| `--f-written` | **Source Serif Pro** 400, 400 italic, 600 | Words that somebody wrote: a model's text, the brief, research, your notes. Under them stands who wrote them |

So the reader sees without a label what is calculated and what is told. Never set a table, a button or a heading in the serif, never a model's text in the sans.

National Park was drawn after the routed wooden signs of parks. Its figures are sturdy, 1, l and I differ, and it has ₹ and figures of equal width. There are two weights, 400 and 700; do not ask for 500 or 600, the browser would invent it. Hindi falls back to a Devanagari family of the system; no Devanagari file is in the repository.

Sizes: 13 (`--t-table`, the smallest anywhere), 15 (`--t-body`), 17 (`--t-written`, `--t-h3`), 21 (`--t-h2`), 28 (`--t-h1`), 34 (`--t-figure`, once in a view). Fixed, not growing with the window. Headings in normal letters: no capitals, no wide spacing, no small line above a heading. Prose is at most `--measure` wide.

## Figures

- **One function** writes money (`lib/money`): `₹12,34,567.50`, grouped as in India, two places or none, never four. A minus is `−` (U+2212) before the ₹: `−₹1,204.15`. US money: `$1,234.50`.
- The app's answers hold raw numbers such as `1859.9443870758087`. Show two places; never pass it on as it is and never calculate with what you show.
- **A change always has its sign**, `+` or `−`, and the colour. A plain amount has neither. Colour alone never says gain or loss.
- In tables `font-variant-numeric: tabular-nums`, set to the right, the unit in the figure (₹, %) or in the head.
- **How well it is known:**

| | Looks | Word beside it | From |
|---|---|---|---|
| Known | plain | none; the margin holds day and source | `ok` |
| Partial | dashed line under it, `--c-doubt` | what is missing: "39 of 40 priced" | `partial` |
| Old | dotted line under it, `--c-doubt` | its age: "3 days old" | `stale` |
| Kept back | a hatched box, then "kept here" | why, and what the person can do | the reason in the answer |
| Not known | "not known" in `--c-ink-3` | why, if the answer says it | `null` |
| Yours | magenta, a diamond before it | none | trades, limits, levels, notes |

- A dash, `0`, `N/A` or an empty cell for a figure that is not known is forbidden.
- **The scale bar** is drawn like the scale of a map, in pieces filled and open in turn. It is only for a figure measured against your own limit (magenta line) or a range. The part above the limit is red. It is not a progress bar and not an ornament.

## Space, line, radius, depth

Steps of 4: `--s-1` 4, `-2` 8, `-3` 12, `-4` 16, `-5` 24, `-6` 32, `-7` 48. More room above a heading than under it. Things that belong together stand 4 to 8 apart, parts of a section 16, sections 24 and a line.

Radius: 5 for what you operate, 3 for the sheet and boxes, 0 for tables. Depth: none. Only what lies over the page for a moment (menu, search results, a sheet from below) has `--shadow-over`.

Height: controls 36, rows 32; by touch 44 and 40, which the tokens do by themselves.

## Motion

Only as an answer to what a person did, or to show that work goes on. 120 ms for a colour, 200 ms for something that opens, one curve. The pieces of the running bar move; that is the only thing that moves by itself. Nothing moves when a page loads, no figure counts up, no chart draws itself. Under `prefers-reduced-motion` all of it is off, and the running bar stands still beside the words that say the same.

## Icons

[frontend/design/icons/](../../frontend/design/icons/): 33, drawn for Finbuzz in one hand: 20 by 20, a line of 1.6, round ends, no fill. An icon takes the colour of its text and stands beside a word. Where the sign alone says the state (the steps of a run), the state also stands in words for a screen reader: "done", "failed", "not started". Without a word it needs a label. If one is missing, draw it by the same rule. Take none from elsewhere and never an emoji.

## The page

| Width | Rail | Sheet | Margin |
|---|---|---|---|
| 1200 and more | 216, words beside icons | inset, all four edges | 208 at the right |
| 1024 to 1199 | 216 | inset | under each section |
| 768 to 1023 | 96, words under icons | inset | under each section |
| under 768 | none; a bar of five at the bottom | edge to edge | under each section |

- Top line: search (`⌘ K`), whether the market is open, and what kind of holdings these are. "Made-up holdings" stays in sight on every page as long as it is true.
- Order inside a sheet: name, the one figure or sentence, what must be known first (band), facts, charts, tables, written words, notes, what to do next. Left aligned, never centred.
- Two columns at most inside a section. On a phone they stack in the order of the document, so write the document in the order of importance.
- A table wider than its place scrolls inside its own frame, the first column stays, and the frame can be reached by keyboard.
- The last section of every sheet is the legend "How to read a figure".

## Charts

The look for `fe-4`. Everything is in `--chart-*`; `getComputedStyle` gives plain colours for a canvas, because no token uses `light-dark()`.

- **Price:** ink, 1.75. **Candles:** closed higher is an open body with a green line, closed lower a full red body, so they differ without colour. Body 62% of its place, at most 9 wide. Under 2.5 pixels a day, a line through the closes takes their place. **Volume:** below, 13% of the height, `--chart-volume`, one colour.
- **Axis of values at the right,** 13 pixels, ₹ without paise, five lines at most, `--chart-grid`. The last price in a full tag.
- **Axis of time as the frame of a map:** a bar 5 high, filled and open month by month (year by year when long), the name under its beginning. If lightweight-charts cannot do it in the first version, its plain axis in our type is fine.
- **Yours:** a magenta diamond of 8 with a ring in the ground colour and short words ("bought 200 at ₹478"); levels (stop, target, limit) as a line of dashes with their word at the left, all in `--chart-yours`. **Events** (results, dividend): a brown line of points from top to bottom, `--chart-event`.
- **Series:** `--chart-1` to `-8` in this order and never round again; a ninth goes into "others". A single series is `--chart-1`, or ink for a price. Neighbours differ for eyes that do not see red or green (worst pair ΔE 17.6 light, 18.0 dark; 8 is enough). From two series on, a key above; the text of a key is ink, the mark carries the colour. Magenta is never a series.
- **Bars** begin at zero, lie down when their names are long, print their figure at the end. A bar above your limit is red, the limit a magenta line.
- **Pie:** at most six parts; else bars. **Heat:** five steps from `--chart-heat-loss-2` to `-gain-2`, the figure printed in every cell.
- **A fall below the high:** red line, the same red at 16% under it, zero at the top.
- **Reading:** one line under the chart says day and values. Pointer or arrow keys move the thin line, Page Up and Down by twenty, Home, End, Escape. For a screen reader such a chart is `role="slider"` with the day and its values in `aria-valuetext`, because an image does not get the arrow keys. A period is cut by the calendar, not by a number of rows. The table "Figures" stands under every chart and holds exactly what is drawn.
- Partial or old: the same band or chip as anywhere, above the chart, and the missing piece of a line stays open. Never join over a gap.

## Words

Plain and short. A button says what happens ("Work it out", "Yes, do exactly this"). A fault says what is wrong and what to do. An empty place says what it is for and gives the first step. No exclamation marks, no praise, no "Oops". A day is `24 Dec 2026`; a time `06:42`, India's unless it says otherwise.

## Forbidden

A reviewer opens the page and looks for each of these. One is enough to send it back.

**The marks of a generated look**
1. A gradient that can be seen, on a ground, a button or a text. Glass, blur, glow.
2. Violet or indigo as the main colour; neon on black; cream paper with a serif heading and a clay accent.
3. A grid of equal boxes with icon, heading and sentence. A box in a box.
4. A large figure over a small label, three or four in a row, as the opening of a page.
5. A small line in capitals above a heading; capitals with wide spacing anywhere; numbers 01, 02, 03 before headings.
6. Emoji or signs of the font as icons. Icons of two hands.
7. A coloured bar down one side of a box.
8. Everything centred. Everything rounded alike. A soft grey shadow under everything.
9. A monospaced face for looks. It is for code and YAML only.
10. Words like "unlock", "powerful", "seamless", "insights", "AI-powered"; a sparkle for a model.

**What costs trust**

11. Decoration without a figure or a function: contour lines, a compass, a texture, a small chart without values.
12. A figure without its day and source in the margin. A figure the page worked out itself. A partial answer without its mark and its reason, also when only one sentence of it is shown.
13. Gain or loss by colour alone. A partial figure that looks whole.
14. Magenta for anything that is not the person's.
15. Motion on load, counting figures, a chart that draws itself, a colour that blinks.
16. A window over the page where a fold or a new page does it.
17. Text under 13 pixels, or body text under 15. A target under 24 by 24.
18. A raw colour, size or time in a component instead of a token. A `style` attribute: the content policy blocks it.
19. A font, script, image or icon from another host.
20. A control whose focus cannot be seen, or that the keyboard cannot reach.

## Handing over

- `fe-0b` copies `tokens.css` **and the folder `fonts/` beside it** to `frontend/src/styles/`. The names of the variables are final.
- [parts.css](../../frontend/design/parts.css) and [design.js](../../frontend/design/design.js) belong to the drawings. Take the anatomy and the values, not the class names. In React the sizes of a chart follow the measured width; the drawings use two or three pictures, by the width of their place.
- Rail, top line, phone bar: `fe-0b`. Form, answer, table, facts, band: `fe-1`. Steps, approval: `fe-2`. The day, a share: `fe-3`. Charts: `fe-4`.
- Fonts: SIL Open Font License 1.1, texts beside the files. National Park was only packed as WOFF2; Source Serif Pro is unchanged, which its reserved name asks for.
- **Drawn, but not in the app on 2026-12-26.** Do not build a control for these before the server has them: alerts, triggers and the list "Ran by itself" (part 12); research on a share (part 9); "Enter a price"; "Let a model read this portfolio". The answer of `portfolio.health` holds no chart: the two charts are drawn from its tables "Sectors" and "Where the risk comes from".
- **What on the pages is real:** `capability.html`, the figures of `day.html` and the trade on `share.html` are answers of the app to made-up holdings and made-up prices. Invented to show the look: the research, the yearly figures, the volumes, the charges of the two trades and the trigger on `share.html`; the times and the list "Ran by itself" on `day.html`; the times, the running state, the fault and the reason under "kept here" on `capability.html`.

## Contrast

Text needs 4.5 to 1, shapes 3 to 1. Made with `node frontend/design/contrast.mjs --table`; run it after every change of a colour.

| In front | On | Needs | Light | Dark |
|---|---|---|---|---|
| `--c-ink` | `--c-land` | 4.5 | 12.9 | 15.5 |
| `--c-ink` | `--c-sheet` | 4.5 | 16.2 | 13.8 |
| `--c-ink` | `--c-sheet-2` | 4.5 | 14.9 | 12.4 |
| `--c-ink` | `--c-sheet-3` | 4.5 | 13.7 | 10.6 |
| `--c-ink-2` | `--c-land` | 4.5 | 6.5 | 9.8 |
| `--c-ink-2` | `--c-sheet` | 4.5 | 8.2 | 8.7 |
| `--c-ink-2` | `--c-sheet-2` | 4.5 | 7.5 | 7.8 |
| `--c-ink-2` | `--c-sheet-3` | 4.5 | 6.9 | 6.7 |
| `--c-ink-3` | `--c-land` | 4.5 | 4.8 | 7.3 |
| `--c-ink-3` | `--c-sheet` | 4.5 | 6.0 | 6.5 |
| `--c-ink-3` | `--c-sheet-2` | 4.5 | 5.5 | 5.8 |
| `--c-ink-3` | `--c-sheet-3` | 4.5 | 5.1 | 5.0 |
| `--c-press` | `--c-land` | 4.5 | 6.0 | 9.8 |
| `--c-press` | `--c-sheet` | 4.5 | 7.5 | 8.8 |
| `--c-press` | `--c-sheet-2` | 4.5 | 6.9 | 7.9 |
| `--c-press` | `--c-sheet-3` | 4.5 | 6.3 | 6.7 |
| `--c-yours` | `--c-land` | 4.5 | 6.1 | 8.5 |
| `--c-yours` | `--c-sheet` | 4.5 | 7.7 | 7.6 |
| `--c-yours` | `--c-sheet-2` | 4.5 | 7.0 | 6.8 |
| `--c-yours` | `--c-sheet-3` | 4.5 | 6.5 | 5.8 |
| `--c-doubt` | `--c-land` | 4.5 | 5.4 | 9.9 |
| `--c-doubt` | `--c-sheet` | 4.5 | 6.8 | 8.8 |
| `--c-doubt` | `--c-sheet-2` | 4.5 | 6.3 | 7.9 |
| `--c-doubt` | `--c-sheet-3` | 4.5 | 5.8 | 6.8 |
| `--c-gain` | `--c-land` | 4.5 | 5.2 | 10.0 |
| `--c-gain` | `--c-sheet` | 4.5 | 6.6 | 8.9 |
| `--c-gain` | `--c-sheet-2` | 4.5 | 6.0 | 8.0 |
| `--c-gain` | `--c-sheet-3` | 4.5 | 5.5 | 6.9 |
| `--c-loss` | `--c-land` | 4.5 | 5.3 | 9.1 |
| `--c-loss` | `--c-sheet` | 4.5 | 6.7 | 8.1 |
| `--c-loss` | `--c-sheet-2` | 4.5 | 6.2 | 7.3 |
| `--c-loss` | `--c-sheet-3` | 4.5 | 5.7 | 6.2 |
| `--c-press` | `--c-press-tint` | 4.5 | 6.3 | 6.4 |
| `--c-ink` | `--c-press-tint` | 4.5 | 13.6 | 10.1 |
| `--c-ink-2` | `--c-press-tint` | 4.5 | 6.9 | 6.4 |
| `--c-yours` | `--c-yours-tint` | 4.5 | 6.6 | 6.7 |
| `--c-ink` | `--c-yours-tint` | 4.5 | 13.9 | 12.2 |
| `--c-ink-2` | `--c-yours-tint` | 4.5 | 7.0 | 7.7 |
| `--c-doubt` | `--c-doubt-tint` | 4.5 | 5.9 | 7.5 |
| `--c-ink` | `--c-doubt-tint` | 4.5 | 14.1 | 11.7 |
| `--c-ink-2` | `--c-doubt-tint` | 4.5 | 7.1 | 7.4 |
| `--c-gain` | `--c-gain-tint` | 4.5 | 5.6 | 7.1 |
| `--c-ink` | `--c-gain-tint` | 4.5 | 13.8 | 10.9 |
| `--c-ink-2` | `--c-gain-tint` | 4.5 | 7.0 | 6.9 |
| `--c-loss` | `--c-loss-tint` | 4.5 | 5.7 | 7.0 |
| `--c-ink` | `--c-loss-tint` | 4.5 | 13.8 | 11.9 |
| `--c-ink-2` | `--c-loss-tint` | 4.5 | 6.9 | 7.5 |
| `--c-ink` | `--c-land-hover` | 4.5 | 11.5 | 12.7 |
| `--c-on-press` | `--c-press` | 4.5 | 7.7 | 9.0 |
| `--c-on-press` | `--c-press-hover` | 4.5 | 11.0 | 11.4 |
| `--c-gain` | `--c-press-tint` | 4.5 | 5.5 | 6.6 |
| `--c-loss` | `--c-press-tint` | 4.5 | 5.6 | 6.0 |
| `--c-hatch` | `--c-sheet` | 3 | 3.1 | 3.5 |
| `--c-sheet` | `--c-ink` | 4.5 | 16.2 | 13.8 |
| `--chart-text` | `--chart-ground` | 4.5 | 8.2 | 8.7 |
| `--c-ink` | `--chart-heat-loss-2` | 4.5 | 8.2 | 7.4 |
| `--c-ink` | `--chart-heat-loss-1` | 4.5 | 12.6 | 10.8 |
| `--c-ink` | `--chart-heat-0` | 4.5 | 14.9 | 12.4 |
| `--c-ink` | `--chart-heat-gain-1` | 4.5 | 12.8 | 9.4 |
| `--c-ink` | `--chart-heat-gain-2` | 4.5 | 9.1 | 5.5 |
| `--c-line-2` | `--c-land` | 3 | 3.1 | 4.8 |
| `--c-focus` | `--c-land` | 3 | 6.0 | 9.8 |
| `--c-line-2` | `--c-sheet` | 3 | 3.8 | 4.2 |
| `--c-focus` | `--c-sheet` | 3 | 7.5 | 8.8 |
| `--c-line-2` | `--c-sheet-2` | 3 | 3.5 | 3.8 |
| `--c-focus` | `--c-sheet-2` | 3 | 6.9 | 7.9 |
| `--c-line-2` | `--c-sheet-3` | 3 | 3.2 | 3.3 |
| `--c-focus` | `--c-sheet-3` | 3 | 6.3 | 6.7 |
| `--chart-axis` | `--chart-ground` | 3 | 3.8 | 4.2 |
| `--chart-price` | `--chart-ground` | 3 | 16.2 | 13.8 |
| `--chart-up` | `--chart-ground` | 3 | 6.6 | 8.9 |
| `--chart-down` | `--chart-ground` | 3 | 6.7 | 8.1 |
| `--chart-yours` | `--chart-ground` | 3 | 7.7 | 7.6 |
| `--chart-event` | `--chart-ground` | 3 | 6.8 | 8.8 |
| `--chart-volume` | `--chart-ground` | 3 | 3.0 | 3.4 |
| `--chart-cross` | `--chart-ground` | 3 | 16.2 | 13.8 |
| `--chart-1` | `--chart-ground` | 3 | 3.5 | 3.3 |
| `--chart-2` | `--chart-ground` | 3 | 5.1 | 4.0 |
| `--chart-3` | `--chart-ground` | 3 | 3.4 | 5.8 |
| `--chart-4` | `--chart-ground` | 3 | 6.8 | 3.0 |
| `--chart-5` | `--chart-ground` | 3 | 3.4 | 6.4 |
| `--chart-6` | `--chart-ground` | 3 | 7.4 | 3.6 |
| `--chart-7` | `--chart-ground` | 3 | 6.2 | 3.3 |
| `--chart-8` | `--chart-ground` | 3 | 3.2 | 5.8 |
