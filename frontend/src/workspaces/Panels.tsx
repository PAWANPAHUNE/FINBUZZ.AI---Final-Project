import { useQuery } from "@tanstack/react-query";
import { useId, type ReactNode } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Answer, Known, Run, Table } from "../api/types";
import { AnswerView, Facts } from "../capability/AnswerView";
import { bySource, dated, KINDS, plainCode } from "../capability/words";
import { Legend } from "../capability/Legend";
import { ChartView } from "../charts/ChartView";
import { answerOf, isOpen } from "../lib/answer";
import { day, moment, time } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Block } from "../shell/Sheet";
import { today, useAsked, useLong, useProgress, type Ask, type Asked } from "./asked";
import { inMoney } from "./cells";
import { Glance } from "./Glance";
import { isPiece, type Held, type Panel, type Place, type Show, type Step } from "./types";
import styles from "./workspaces.module.css";

const LONG_MS = 5000;
const LONG_REASON = 150;
const MADE_UP = ["synthetic", "fixture"];
const NOT_THERE = /^(Not there|Missing|Not checked|What was not checked|Not done|No result|Left out)/;

/** The panels of a workspace: one section for each row, with the margins of its panels beside it.
 *  `head` stands above the first row, in the same section. What this Finbuzz does not have is
 *  left out, and the panel beside it gets the room. Only a sheet with figures
 *  explains their marks. `plain`: they stand behind a press on another page, so no margins. */
export function Panels({ panels, place, head, plain }: { panels: Held[]; place: Place; head?: ReactNode; plain?: boolean }) {
  const services = useQuery({ queryKey: ["services"], queryFn: api.services, staleTime: Infinity });
  const there = services.data && new Set(services.data.flatMap((s) => s.capabilities.map((c) => c.id)));
  const missing = (held: Held): held is Panel => !!there && !isPiece(held) && !there.has(held.capability);
  // Without holdings the first panel that needs them says so, and names those that come with them.
  const bare: Held[] = !place.portfolio && !place.reading && !place.lost
    ? panels.filter((h) => !isPiece(h) && !missing(h) && !!(h as Panel).needs?.link && !(h as Panel).given(place)) : [];
  const rows = rowsOf(panels)
    .map((columns) => columns.map((held) => held.filter((h) => !missing(h) && !bare.slice(1).includes(h))).filter((held) => held.length > 0))
    .filter((columns) => columns.length > 0);
  // The names of the pieces are cut short when the app is built, so a place in the list is the key.
  const keyOf = (row: Held[]) => row.map((h) => panels.indexOf(h)).join();
  return (
    <>
      {head && !rows.length && <Block>{head}</Block>}
      {rows.map((columns, n) => {
        const top = n === 0 ? head : undefined;
        const all = columns.flat();
        const [only] = all;
        if (all.length === 1 && only && !isPiece(only) && only.show === "answer" && !only.draw) return <Whole key={keyOf(all)} panel={only} place={place} />;
        const drawn = columns.map((held, k) => <div key={k} className="stack">{held.map((h) => <One key={panels.indexOf(h)} held={h} place={place} also={h === bare[0] ? bare.slice(1).map((p) => (p as Panel).title) : undefined} />)}</div>);
        return (
          <Block key={keyOf(all)} margin={!plain && <Margins row={all} place={place} />}>
            {top}
            {columns.length === 1 ? drawn : <div className={`two ${styles.columns}`}>{drawn}</div>}
          </Block>
        );
      })}
      {!plain && rows.flat(2).some((held) => !isPiece(held)) && <Legend />}
    </>
  );
}

/** Two panels of span 1 that follow each other stand side by side. `under` stays in its column. */
export function rowsOf(panels: Held[]): Held[][][] {
  const rows: Held[][][] = [];
  for (const panel of panels) {
    const row = rows.at(-1);
    if (panel.under && row) row.at(-1)!.push(panel);
    else if (panel.span === 1 && row?.length === 1 && row[0]![0]!.span === 1) row.push([panel]);
    else rows.push([[panel]]);
  }
  return rows;
}

export function askOf(panel: Panel, place: Place): Ask | null {
  const given = panel.when === "last" ? {} : panel.given(place);
  return given && { capability: panel.capability, given, refresh: panel.refresh, when: panel.when };
}

const One = ({ held, place, also }: { held: Held; place: Place; also?: string[] | undefined }) => (isPiece(held) ? <held.piece place={place} /> : <PanelView panel={held} place={place} also={also} />);

function PanelView({ panel, place, also }: { panel: Panel; place: Place; also?: string[] | undefined }) {
  const id = useId();
  const ask = askOf(panel, place);
  const asked = useAsked(ask);
  return (
    <div role="group" aria-labelledby={id} className={styles.panel}>
      <div className={`head ${styles.name}`}>
        <div className="row"><h2 id={id}>{panel.title}</h2>{asked.run && answerOf(asked.run) && madeUp(asked.run) && <span className="chip made-up">Made-up data</span>}</div>
        {asked.run && <Link className="small" to={fullAt(asked.run)} viewTransition>Open in full<span className="sr">: {panel.title}</span></Link>}
      </div>
      {ask ? <Body panel={panel} place={place} ask={ask} asked={asked} /> : place.reading ? <Bones says="Reading" /> : place.lost && panel.needs ? <LostPortfolios why={place.lost} /> : <Needs step={panel.needs} also={also} />}
    </div>
  );
}

const madeUp = (run: Run | undefined) => MADE_UP.includes(run?.result?.provenance_kind ?? "");

/** The page of the service, with these inputs in its form. Only the id of the run is in the address. */
export const fullAt = (run: Run) => `/app/c/${run.ref}?result=${run.id}`;

function Body({ panel, place, ask, asked }: { panel: Panel; place: Place; ask: Ask; asked: Asked }) {
  const { state, run, renewing, outdated, error, again } = asked;
  if (state === "reading") return <Bones says="Reading" />;
  if (state === "missing") return <p className="quiet">This Finbuzz does not have it.</p>;
  if (state === "writes") return <p className="quiet">This service changes your records, so it does not start by itself. <Link to={`/app/c/${panel.capability}`} viewTransition>Open it</Link></p>;
  if (state === "working") return <Working ask={ask} />;
  if (state === "none") return <None panel={panel} again={again} />;
  if (!run) {
    // 403: the server says why it is switched off. That is no fault, and trying again does not help.
    if (error?.status === 403) return <p className="quiet"><Icon name="stop" className={styles.sign} /> {sentence(error.message)}</p>;
    return <Fault error={error} again={again} />;
  }
  const answer = answerOf(run);
  return (
    <>
      {error && <Fault error={error} again={again} old />}
      {outdated && !renewing && <p className="small why">{sentence(outdated)}</p>}
      {renewing && <p className="small quiet" role="status">Of {when(run)}. It is being worked out again.</p>}
      {answer
        ? <>
            {answer.status !== "ok" && <Limited answer={answer} />}
            {panel.draw ? <panel.draw answer={answer} run={run} place={place} /> : <Parts panel={panel} answer={answer} />}
          </>
        : <NoAnswer run={run} first={panel.first} />}
    </>
  );
}

function Parts({ panel, answer }: { panel: Panel; answer: Answer }) {
  const { status: known, market } = answer;
  const shows = Array.isArray(panel.show) ? panel.show : [panel.show];
  const part = (show: Show): ReactNode => {
    if (show === "headline") return answer.headline && <p className={styles.headline}>{marked(minus(answer.headline), known)}</p>;
    if (show === "facts") return <Facts facts={chosen(answer.facts, panel.only)} known={known} market={market} />;
    const [kind, title] = [show.slice(0, 5), show.slice(6)];
    if (kind === "chart") {
      const chart = answer.charts.find((c) => c.title === title);
      return chart && <ChartView chart={chart} known={known} level="h3" />;
    }
    const table = answer.tables.find((t) => t.title === title);
    if (!table) return null;
    if (!table.rows.length) return shows.length > 1 ? null : <p className="quiet">Nothing.</p>;
    // The columns are named once. When a panel shows facts and a table, the names belong to both.
    const only = panel.only?.filter((name) => table.columns.includes(name));
    return <Glance table={inMoney(table, panel.money ?? [], market)} only={only?.length ? only : undefined} most={panel.most} known={known} market={market} />;
  };
  const parts = shows.map(part);
  return parts.some(Boolean) ? parts.map((p, n) => p && <div key={n}>{p}</div>) : <p className="quiet">{answer.headline || "This answer holds nothing for this place."}</p>;
}

const chosen = (facts: Answer["facts"], only?: string[]) => {
  const found = only?.flatMap((label) => facts.filter((f) => f.label === label));
  return found?.length ? found : only ? [] : facts;
};

/** A minus as wide as a plus. The services write a hyphen in their sentences. */
export const minus = (text: string) => text.replace(/(?<![\w,.])-(?=[₹$]?\d)/g, "\u2212");

const DATES_AND_NAMES = "\\d{1,2} [A-Z][a-z]{2} \\d{4}|(?:Nifty|S&P|Nasdaq|Dow Jones|Sensex) \\d+";
const FIGURES = new RegExp(`(${DATES_AND_NAMES})|((?<![\\p{L}\\p{N}.,-])[-\u2212+]?[₹$]?\\d[\\d,]*(?:\\.\\d+)?%?(?![\\p{L}\\p{N}-]))`, "u");

/** The figures of a sentence, with the mark that they are partial or old. A day and the name of an
 *  index are no figures. */
export function marked(text: string, known: Known): ReactNode[] {
  if (known === "ok") return [text];
  return text.split(FIGURES).map((part, n) => (n % 3 === 2 && part ? <span className={known} key={n}>{part}</span> : part));
}

/** The mark of a partial or old answer, and in one line what is missing. */
export function Limited({ answer }: { answer: Answer }) {
  const old = answer.status === "stale";
  const without = lacks(answer), says = plainCode(answer.reason_code);
  return (
    <p className="small">
      <span className="chip doubt"><Icon name={old ? "clock" : "broken"} />{old ? "Old figures" : "Partial"}</span>{" "}
      <span className="why">{without.length ? `Not there: ${without.join(", ")}.` : `${says && says !== "Part missing" ? says : "The full answer says what is missing"}.`}</span>
    </p>
  );
}

/** The names of what an answer could not read, from its own table of them. */
export function lacks(answer: Answer): string[] {
  const table = answer.tables.find((t: Table) => NOT_THERE.test(t.title) && t.rows.length > 0);
  const names = [...new Set(table?.rows.map((r) => String(r[0])))];
  return names.length > 4 ? [...names.slice(0, 3), `${names.length - 3} more`] : names;
}

/** The server gives no words for these. */
const WITHHELD: Record<string, string> = { "policy:security_opinion": "It is an opinion on investments, and this Finbuzz shows those only to its founder" };

/** The server's own words: the first sentence at once, how to help it one press away. */
export function NoAnswer({ run, first }: { run: Run; first?: Step | undefined }) {
  const text = sentence(run.reason || WITHHELD[run.result?.reason_code ?? ""] || "The service gave no reason");
  const cut = text.length > LONG_REASON ? text.search(/(?<=[.:;])\s/) : -1;
  const [says, more] = cut > 0 ? [text.slice(0, cut), text.slice(cut + 1)] : [text, ""];
  return (
    <div className={styles.nothing}>
      <p><span className="unknown">No answer.</span> {sentence(says.replace(/[:;]$/, ""))}</p>
      {more && <details className="fold"><summary>What helps<Icon name="open" /></summary><p>{sentence(more)}</p></details>}
      <FirstStep step={first} />
    </div>
  );
}

const FirstStep = ({ step }: { step: Step | undefined }) => step && (step.says || step.link)
  ? <p>{step.says} {step.link && <Link to={step.link.to} viewTransition>{step.link.text}</Link>}</p> : null;

function Needs({ step, also }: { step: Step | undefined; also?: string[] | undefined }) {
  if (!step?.link) return <p className="quiet">{step?.says ?? "Something is missing for this."}</p>;
  return (
    <div className="empty">
      <strong>{step.says}</strong>
      {also && also.length > 0 && <p>With them this page also shows: {also.map((title) => title.replace(/^[A-Z](?=[a-z])/, (c) => c.toLowerCase())).join(", ")}.</p>}
      <Link className="button second" to={step.link.to} viewTransition>{step.link.text}</Link>
    </div>
  );
}

/** Not the same as having none: nobody may be asked to save again what is only out of reach. */
export const LostPortfolios = ({ why }: { why: string }) => (
  <p className="why" role="alert">Your saved holdings could not be read. {sentence(why)} <button type="button" className={styles.again} onClick={() => location.reload()}>Load the page again</button></p>
);

function None({ panel, again }: { panel: Panel; again: () => void }) {
  return (
    <div className={styles.nothing}>
      {panel.first && <FirstStep step={panel.first} />}
      {panel.when === "press"
        ? <p><button type="button" className="button second" onClick={again}>Work it out<span className="sr">: {panel.title}</span></button></p>
        : !panel.first && <p className="quiet">Nothing yet. <Link to={`/app/c/${panel.capability}`} viewTransition>Open the service</Link></p>}
    </div>
  );
}

function Working({ ask }: { ask: Ask }) {
  const progress = useProgress(ask), long = useLong(true, LONG_MS);
  const { data } = useQuery({ queryKey: ["models"], queryFn: api.models, enabled: long });
  if (data && !data.worker_alive) return <p className="why" role="alert">The background worker does not run, so nothing is worked out. Start Finbuzz again.</p>;
  return <Bones says={long ? `${progress || "Working it out"}. This one takes longer: it may be asking a source.` : "Working it out"} />;
}

const Bones = ({ says }: { says: string }) => (
  <div className="loading" role="status"><p className="quiet small">{says}</p><div className="bone w2" /><div className="bone w3" /></div>
);

function Fault({ error, again, old = false }: { error: Error | null; again: () => void; old?: boolean }) {
  return (
    <div className="band loss" role="alert">
      <Icon name="alert" />
      <p><strong>{old ? "This could not be worked out again." : "This could not be worked out."}</strong> {sentence(error?.message ?? "")}{old && " The answer below is the one from before."}</p>
      <button type="button" className="button second" onClick={again}>Try again</button>
    </div>
  );
}

/** Where the figures of a row come from. Panels with the same origin say it together. */
function Margins({ row, place }: { row: Held[]; place: Place }) {
  // A row always holds the same panels, so the order of these hooks stays. React sees a new row by its key.
  const panels = row.filter((h): h is Panel => !isPiece(h));
  const asked = panels.map((p) => useAsked(askOf(p, place)));
  const groups = new Map<string, { panels: Panel[]; asked: Asked[] }>();
  panels.forEach((p, n) => {
    const one = asked[n]!;
    if (!one.run && !p.about && !p.margin) return;
    const key = one.run ? `${originOf(one.run).join(" ")} ${when(one.run)} ${p.when === "last"}` : p.title;
    const held = groups.get(key) ?? { panels: [], asked: [] };
    held.panels.push(p);
    held.asked.push(one);
    groups.set(key, held);
  });
  const named = row.length > 1 && (groups.size > 1 || panels.some((p) => p.about));
  return (
    <>
      {row.map((h, n) => isPiece(h) && h.margin && <div key={n} className={styles.from}><h.margin place={place} /></div>)}
      {[...groups].map(([key, g]) => {
        const what = g.panels.map((p) => p.title).join(", ");
        return (
          <div key={key} className={styles.from}>
            {named && <p><b>{what}</b></p>}
            {[...new Set(g.panels.map((p) => p.about))].map((says) => says && <p key={says}>{says}</p>)}
            {g.panels.map((p) => p.margin && <p.margin key={p.title} />)}
            <Origin asked={g.asked} what={what} fixed={g.panels[0]!.when === "last"} />
          </div>
        );
      })}
    </>
  );
}

/** Day, sources and kind of an answer, a sentence each. */
function originOf(run: Run): string[] {
  const answer = answerOf(run);
  if (!answer) return [];
  const names = bySource(answer.sources).map((s) => (s.name === "You" ? "your own records" : s.name));
  const from = names.length > 3 ? `${names.slice(0, 2).join(", ")} and ${names.length - 2} more` : names.join(", ");
  return [
    answer.as_of ? `Figures of ${dated(answer.as_of)}${from && `, from ${from}`}.` : "",
    answer.output_class === "security_opinion" || answer.output_class === "commentary" ? `${KINDS[answer.output_class]}.` : "",
  ].filter(Boolean);
}

/** Panels of one origin and one time. "Again" works all of them out. */
export function Origin({ asked, what, fixed = false }: { asked: Asked[]; what: string; fixed?: boolean }) {
  const run = asked[0]?.run;
  if (!run) return null;
  const renewing = asked.some((a) => a.renewing);
  return (
    <>
      {originOf(run).map((line) => <p key={line}>{line}</p>)}
      <p>
        Worked out {when(run)}.{" "}
        {!fixed && !isOpen(run) && <button type="button" className={styles.again} disabled={renewing} onClick={() => asked.forEach((a) => a.again())}>{renewing ? "Working" : "Again"}<span className="sr">: {what}</span></button>}
      </p>
    </>
  );
}

/** "today at 06:42", else the day too: how old an answer is must not have to be worked out. */
export function when(run: Run): string {
  const at = run.finished_at ?? run.created_at;
  return day(at) === day(today()) ? `today at ${time(at)}` : moment(at);
}

export function sentence(text: string): string {
  const said = text.trim();
  return said && `${said[0]!.toUpperCase()}${said.slice(1)}${/[.!?]$/.test(said) ? "" : "."}`;
}

/** A whole answer with its own sections and margins. */
function Whole({ panel, place }: { panel: Panel; place: Place }) {
  const ask = askOf(panel, place), asked = useAsked(ask);
  const answer = asked.run && answerOf(asked.run);
  if (!answer || !ask) return <Block margin={<Margins row={[panel]} place={place} />}><PanelView panel={panel} place={place} /></Block>;
  return <AnswerView answer={answer} madeUp={madeUp(asked.run)} />;
}
