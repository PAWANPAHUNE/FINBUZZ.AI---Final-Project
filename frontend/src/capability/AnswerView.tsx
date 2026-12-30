import { useQuery } from "@tanstack/react-query";
import { useId, useMemo, type ReactNode } from "react";
import { api } from "../api/client";
import type { Answer, Chart, Fact, Known, Part, Table } from "../api/types";
import { ChartView } from "../charts/ChartView";
import { figure, number } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Band } from "../lib/States";
import { Block } from "../shell/Sheet";
import { AnswerTable, KnownChip } from "./AnswerTable";
import { Cell, Services } from "./Cell";
import styles from "./capability.module.css";
import { Written } from "./Written";
import { bySource, dated, isNumber, KINDS, plainCode, whatItIs } from "./words";

/** Two small tables stand side by side. */
const SMALL = { columns: 3, rows: 12 };
const LONG_HEADLINE = 220;
const SHORT_FACT = 24;
const SHORT_CELL = 36;

type Body = Omit<Part, "title">;
type Level = "h2" | "h3";

/** Everything an answer holds, in the order of docs/architecture/design.md. It brings its own
 *  sections: put it on a sheet beside `Block`s. Inside a `Block` its margins stand under them.
 *  `ask`: what the person has to choose before the answer is whole. It stands under the headline.
 *  `bare`: the page says elsewhere where it comes from.
 *  `madeUp`: `run.result.provenance_kind` is "synthetic" or "fixture". */
export function AnswerView({ answer, madeUp = false, ask, bare = false }: { answer: Answer; madeUp?: boolean; ask?: ReactNode; bare?: boolean }) {
  const { status, parts = [], left_out = [] } = answer;
  const services = useNamed(answer);
  return (
    <Services.Provider value={services}>
      <div className={styles.answer}>
        <Block margin={!bare && <From answer={answer} />}>
          <Headline text={answer.headline} known={ask ? "ok" : status} level="h2" />
          {madeUp && <Band icon="alert"><p><strong>Made-up data.</strong> This result is a test and says nothing about a real market.</p></Band>}
          {status !== "ok" && !ask && <Limited known={status} code={answer.reason_code} notes={answer.notes.length > 0} />}
          {answer.output_class === "security_opinion" && (
            <Band icon="ask"><p><strong>This is {answer.text ? "a model's" : "an"} opinion for your own use.</strong> It is not a fact and not advice from a registered adviser.</p></Band>
          )}
          <Facts facts={answer.facts} known={ask ? "ok" : status} market={answer.market} />
        </Block>
        {ask}
        <Sections body={answer} known={ask ? "ok" : status} market={answer.market} level="h2" />
        {parts.map((part, n) => <OnePart key={part.step ?? n} part={part} market={answer.market} />)}
        {left_out.length > 0 && (
          <Block margin={<p>These steps gave nothing, so the rest does not count them.</p>}>
            <h2>Left out</h2><Points lines={left_out} />
          </Block>
        )}
      </div>
    </Services.Provider>
  );
}

/** One step of a workflow. The server gives its state with it: figures of an old step are old, also
 *  when the steps beside it are not. */
function OnePart({ part, market }: { part: Part & Partial<Pick<Answer, "status">>; market: string }) {
  const known = part.status ?? "ok";
  return (
    <>
      <Block margin={<p>{KINDS[part.output_class]}</p>}>
        <h2>{part.title}</h2>
        <Headline text={part.headline} known={known} level="p" />
        {known !== "ok" && <Limited known={known} code={part.reason_code} what="step" notes={part.notes.length > 0} />}
        <Facts facts={part.facts} known={known} market={part.market || market} />
      </Block>
      <Sections body={part} known={known} market={part.market || market} level="h3" />
    </>
  );
}

function Sections({ body, known, market, level }: { body: Body; known: Known; market: string; level: Level }) {
  const full = body.tables.filter((t) => t.rows.length > 0);
  const empty = body.tables.filter((t) => t.rows.length === 0);
  const Heading = level;
  const id = useId();
  const notes = body.notes.length > 0 && (
    <Block><Heading>Good to know</Heading><Points lines={body.notes} /></Block>
  );
  return (
    <>
      {/* What is missing comes before the figures it is missing from. */}
      {known !== "ok" && notes}
      {body.charts.map((c, n) => <Block key={n} margin={aboutChart(body.charts, n)}><ChartView chart={c} known={known} level={level} {...together(body.charts, n, id)} /></Block>)}
      {paired(full).map((tables, n) => (
        <Block key={n} margin={tables[0]!.columns.length > 1 && <AboutTables tables={tables} />}>
          {tables[0]!.columns.length === 1
            ? <><Heading>{tables[0]!.title}</Heading><Points lines={tables[0]!.rows.map(([v]) => figure(v, tables[0]!.units[0]))} /></>
            : tables.length === 1
            ? <AnswerTable table={tables[0]!} market={market} known={known} level={level} />
            : <div className="two">{tables.map((t, k) => <AnswerTable key={k} table={t} market={market} known={known} level={level} />)}</div>}
        </Block>
      ))}
      {empty.length > 0 && (
        <Block margin={<p>These lists belong to the answer and hold nothing.</p>}>
          <Heading className="as-h3">Empty</Heading>
          <ul className="plain">{empty.map((t, n) => <li key={n}>{t.title}</li>)}</ul>
        </Block>
      )}
      <InWords body={body} level={level} />
      {known === "ok" && notes}
      {body.files.length > 0 && <Files ids={body.files} level={level} />}
    </>
  );
}

function Headline({ text, known, level }: { text: string; known: Known; level: "h2" | "p" }) {
  // The Gym's headline is the whole text of a model.
  if (text.length > LONG_HEADLINE || /\n|\*\*/.test(text)) return <><h2 className={level === "p" ? "sr" : undefined}>The answer</h2><Written text={text} /></>;
  const Tag = level;
  return <Tag className={level === "h2" ? styles.headline : styles.saying}>{known === "ok" ? text : marked(text, known)}</Tag>;
}

/** The figures of a sentence, with the mark that they are partial or old. */
function marked(text: string, known: Exclude<Known, "ok">): ReactNode[] {
  return text.split(/((?<![\p{L}\p{N}.,-])[-\u2212+]?[₹$]?\d[\d,]*(?:\.\d+)?%?(?![\p{L}\p{N}-]))/u)
    .map((part, n) => (n % 2 ? <span className={known} key={n}>{part}</span> : part));
}

function Limited({ known, code, notes, what = "answer" }: { known: Exclude<Known, "ok">; code: string; notes: boolean; what?: "answer" | "step" }) {
  const why = plainCode(code);
  const plain = !why || code === known;
  return (
    <Band tone="doubt" icon={known === "stale" ? "clock" : "broken"}>
      <p>
        <strong>{known === "stale" ? `This ${what} rests on old figures.` : `This ${what} is partial.`}</strong>
        {!plain && ` ${why}.`}{notes && " What that means for it stands under “Good to know”."}
      </p>
    </Band>
  );
}

export function Facts({ facts, known = "ok", market = "IN" }: { facts: Fact[]; known?: Known; market?: string }) {
  if (!facts.length) return null;
  return (
    <dl className="facts">
      {facts.map((f, n) => {
        const cell = <Cell value={f.value} name={f.label} unit={f.unit} market={market} />;
        return (
          <div key={n}>
            <dt>{f.label}</dt>
            <dd className={String(f.value ?? "").length > SHORT_FACT ? styles.words : undefined}>
              {known !== "ok" && isNumber(f.value) ? <span className={known}>{cell}</span> : cell}
            </dd>
            {f.how && <dd className="how">{f.how}</dd>}
          </div>
        );
      })}
    </dl>
  );
}

function From({ answer }: { answer: Answer }) {
  const sources = bySource(answer.sources);
  return (
    <>
      {answer.as_of && <p><b>Figures of</b><br />{dated(answer.as_of)}</p>}
      <p><b>What it is</b><br />{whatItIs(answer)}</p>
      {sources.length > 0 && <p><b>From</b></p>}
      {sources.map(({ name, read }) => read.length <= 2
        ? <p key={name}>{name}: {read.join(", ")}</p>
        : (
          <details className="fold" key={name}>
            <summary>{name}, {read.length} entries<Icon name="open" /></summary>
            <ul className={styles.read}>{read.map((r) => <li key={r}>{r}</li>)}</ul>
          </details>
        ))}
    </>
  );
}

/** Charts over the same days are read together: one line, one period. */
function together(charts: Chart[], n: number, id: string): { group?: string } {
  const days = (c: Chart) => (["line", "area", "candles"].includes(c.kind) ? JSON.stringify(c.x) : "");
  const own = days(charts[n]!);
  const first = own ? charts.findIndex((c) => days(c) === own) : -1;
  return first >= 0 && charts.some((c, k) => k !== first && days(c) === own) ? { group: `${id}-${first}` } : {};
}

/** How a chart is read, beside the first of its sort. */
function aboutChart(charts: Chart[], n: number): ReactNode {
  const sort = (c: Chart) => (c.kind === "heat" || c.kind === "pie" ? "" : overTime(c) ? c.kind === "candles" ? "candles" : "time" : "names");
  const own = sort(charts[n]!);
  return own && charts.findIndex((c) => sort(c) === own) === n && <AboutChart chart={charts[n]!} />;
}

const overTime = (c: Chart) => c.kind === "candles" || (["line", "area"].includes(c.kind) && typeof c.x[0] === "string" && /^\d{4}-\d{2}-\d{2}/.test(c.x[0]));

function AboutChart({ chart }: { chart: Chart }) {
  const time = overTime(chart);
  return (
    <>
      {chart.kind === "candles" && <p>An open body closed higher, a full one lower.</p>}
      <p><b>Keys</b></p>
      <p>{time ? "Arrow keys read day by day, Page Up and Down by twenty. Plus and minus zoom, 0 shows all." : "Arrow keys read one after the other."}</p>
      {time && <p>Pull the chart to move it. With Control and the wheel, or two fingers, it zooms.</p>}
    </>
  );
}

function AboutTables({ tables }: { tables: Table[] }) {
  const told = tables.some((t) => t.told);
  return (
    <>
      <p><b>{tables.map((t) => figure(t.rows.length, t.rows.length === 1 ? "row" : "rows")).join(" and ")}</b></p>
      {tables.some((t) => t.rows.length > 1) && <p>Press the head of a column to sort by it.</p>}
      {told && <p>Headlines are other people's words. No model was shown them.</p>}
    </>
  );
}

function InWords({ body, level: Heading }: { body: Body; level: Level }) {
  const { text = "", text_note = "", removed = 0, model = "", qualified } = body;
  if (!text && !text_note) return null;
  if (!text) {
    return (
      <Block margin={<p>The figures above do not depend on it.</p>}>
        <Heading>In plain words</Heading>
        <Band icon="kept"><p><strong>There is no text.</strong> {text_note}.</p></Band>
      </Block>
    );
  }
  return (
    <Block margin={<p>Words in this type were written by somebody. All other figures on this sheet are worked out by code.</p>}>
      <Heading>In plain words</Heading>
      <Written text={text} />
      <p className="by">{model ? `Written by ${model}. ` : ""}Every number in it was looked up in the figures above.{text_note && ` ${text_note}.`}</p>
      {removed > 0 && <Band tone="doubt" icon="kept"><p>{number(removed)} {removed === 1 ? "number" : "numbers"} had no proof and {removed === 1 ? "was" : "were"} taken out.</p></Band>}
      {qualified === false && <Band tone="doubt"><p><strong>{model || "This model"} has not passed the exam for this kind of work.</strong> Do not base a decision on its words.</p></Band>}
    </Block>
  );
}

function Files({ ids, level: Heading }: { ids: string[]; level: Level }) {
  const kept = useQuery({ queryKey: ["files"], queryFn: api.files });
  return (
    <Block margin={<p>Kept under Files until you delete them.</p>}>
      <Heading>{ids.length === 1 ? "File" : "Files"}</Heading>
      <div className="row">
        {ids.map((id) => (
          <a className="button second" key={id} href={api.fileAddress(id)} download><Icon name="download" />{kept.data?.find((f) => f.id === id)?.name ?? "Save the file"}</a>
        ))}
      </div>
    </Block>
  );
}

const Points = ({ lines }: { lines: string[] }) => <ul className="plain">{lines.map((l, n) => <li key={n}>{l}</li>)}</ul>;

/** Small tables that follow each other, two by two. The order stays. */
function paired(tables: Table[]): Table[][] {
  const small = (t: Table) => t.columns.length > 1 && t.columns.length <= SMALL.columns && t.rows.length <= SMALL.rows && !t.rows.some((r) => r.some((v) => String(v ?? "").length > SHORT_CELL));
  const found: Table[][] = [];
  for (const t of tables) {
    const last = found.at(-1);
    if (last?.length === 1 && small(last[0]!) && small(t)) last.push(t);
    else found.push([t]);
  }
  return found;
}

/** The titles of all services by their ids, asked for only when the answer names one. */
export function useNamed(answer: Answer): ReadonlyMap<string, string> {
  const names = useMemo(() => [answer, ...(answer.parts ?? [])].some((a) => a.tables.some((t) => t.rows.some((r) => r.some(isName))) || a.facts.some((f) => isName(f.value))), [answer]);
  const { data } = useQuery({ queryKey: ["services"], queryFn: api.services, enabled: names });
  return useMemo(() => new Map(data?.flatMap((s) => s.capabilities.map((c) => [c.id, c.title] as const))), [data]);
}

const isName = (v: unknown) => typeof v === "string" && /^[a-z]+\.[a-z_]+(, [a-z]+\.[a-z_]+)*$/.test(v);

export { KnownChip };
