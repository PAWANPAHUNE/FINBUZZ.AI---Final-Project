# ADR-014: The base of the frontend

Status: decided by the architect job. Date: 2026-12-25. Checked against `src/finbuzz/web/` of `build-all` at `997c627` (27 Jinja pages, 59 lines of CSS, `live.js`, charts as SVG from `web/draw.py`, a JSON API under `/api`, a content policy of `default-src 'self'`), Node 26 and npm on this Mac, and on the web that day: Vite 8 and lightweight-charts 5 (Apache 2.0, asks for its mark or a named credit). The versions of React and TanStack Query are pinned by job `fe-0b` from what npm gives on its day.

## Decision

1. **Built once, served as files.** Vite, React and TypeScript in `frontend/`; `npm run build` writes into `src/finbuzz/web/app/`, and FastAPI serves it under `/app` with one fallback route. **No Node at run time,** no second server, no rendering on a server: the three programs stay three. The built files are committed, so `python -m finbuzz serve` works on a Mac without Node.
2. **The Jinja pages stay** until each has its equal in `/app`, then `/` points there. They remain the fallback when JavaScript is off and the fastest way for a builder to show a new service. Nothing is deleted before job `fe-5` proves parity page by page.
3. **One page for every service.** `GET /api/capabilities/{id}` already gives title, fields, example and what it writes. One component draws the form from that, one draws an `Answer` (headline, facts, tables, charts, notes, files, state `ok`, `partial`, `stale`, what was kept back and why). A new capability appears with no line of frontend code. A workspace (portfolio, a share, a strategy, the day) is an arrangement of those same pieces, written as data in `frontend/src/workspaces/*.ts`.
4. **State:** what comes from the server lives in TanStack Query; what a person chose lives in the address (share, period, tab), so every view can be bookmarked and the back button works. No store library. Forms are plain controlled fields checked by the server's own messages.
5. **Steps as they happen:** `GET /api/runs/{id}/events` as server-sent events, fed by PostgreSQL `LISTEN`. Today `harness/runs.py` announces a new run to wake the worker; job `fe-0b` adds one `NOTIFY run_steps` with the run's id for each saved step, nothing else in the engine. The page opens the run's saved state first and then listens, so a lost connection loses nothing. Claude's partial text arrives the same way once job `gap-models` passes it on. `live.js` remains for the Jinja pages.
6. **Charts:** lightweight-charts for prices (candles, volume, lines over time, marks for trades), with its credit shown. The other kinds of `Chart` (bar, area, scatter, heat, pie) are small SVG components of our own, drawn from the same data as `web/draw.py`. Every chart has a table of its figures behind one key press, and never shows a figure the answer does not hold.
7. **Looks:** one file of tokens (colour, type, space, motion) as CSS variables, light and dark; plain CSS modules. No CSS-in-JS and no inline style, because the content policy stays `default-src 'self'`; fonts and icons are in the repository, nothing is fetched from another host. The direction is decided in job `fe-0a` with the design tools of the lead's session, as three real pages before any other page is drawn.
8. **For everyone:** WCAG 2.2 AA; every action by keyboard, visible focus, reduced motion obeyed, figures in tables with headers, no meaning by colour alone, Indian number grouping (1,00,000) and ₹ from one function. Hindi stays where the server already gives it.
9. **Tests:** Vitest with Testing Library for components; Playwright for the journeys of each job's acceptance, one browser at a time through `alone.sh`; axe in each journey; a check that the committed build equals a fresh build. 8 GB: one Vite process, no watcher during tests, Chromium only.

## Rejected

| Choice | Why not |
|---|---|
| Next.js (named in the first plan) | A Node server beside three Python programs on 8 GB, a second place for sign-in and the content policy, and nothing here needs a search engine |
| Jinja with htmx only | Dense, linked charts, live steps and workspaces would be written three times in strings; the fallback keeps its strengths |
| Rendering each service page by hand | 150 capabilities and four builders: the pages would never agree |
| WebSocket | Steps flow one way; server-sent events pass every proxy and need no library |
| Redux, Zustand | Two kinds of state, each with a home already |
| Tailwind, a component kit | A kit's look is everybody's look; the founder asked for outstanding. Tokens and our own small parts |
| ECharts, Plotly | 1 MB and more for what five small SVG parts do; inline styles against the content policy |
| Fetching fonts or scripts from a network | The web program has no outside network |

## Not proven

Whether the design is outstanding is judged by the founder's eyes, not by a test. Node 26 is newer than the versions Vite 8 names (20.19, 22.12 and later); job `fe-0b` proves the build first and falls back to `bun`, which is installed.
