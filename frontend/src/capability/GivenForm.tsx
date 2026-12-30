import { useEffect, useId, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError, type Problem } from "../api/client";
import type { Capability, Field, Form, Value } from "../api/types";
import { Icon } from "../lib/Icon";
import { Band } from "../lib/States";
import { Boxes, Fold } from "./Box";
import styles from "./capability.module.css";
import { boxId, FormContext, type Filling } from "./form";
import { asText, grouped, leaves, spoken, started, ungrouped, type Sent } from "./typed";

export interface More {
  /** The boxes were filled with the example. */
  example: boolean;
  /** The person said: I looked at every value, they are mine. */
  mine: boolean;
  /** A model puts the result into words. */
  explain: boolean;
}

export interface GivenFormProps {
  /** `api.form(id)` gives it with this person's saved values, files and portfolios. */
  capability: Capability | Form;
  /** What was typed, by `Field.path`, for `api.submit(id, sent, more)`. Give its promise back: an
   *  `ApiError` of it is shown at the boxes it speaks of. */
  onSubmit: (sent: Sent, more: More) => void | Promise<unknown>;
  /** Text for some boxes, by `Field.path`: for example `typedFrom(fields, run.input.given)`. */
  initial?: Sent;
  /** `initial` is the example of a run that was opened again, not something of the person. */
  startsAsExample?: boolean;
}

/** Boxes in sight before the rest goes under one fold. */
const IN_SIGHT = 8;

/** The form of any service, drawn from what the server says about its boxes. */
export function GivenForm({ capability, onSubmit, initial, startsAsExample = false }: GivenFormProps) {
  const [shown, setShown] = useState({ fields: capability.fields, typed: { ...started(capability.fields), ...initial }, example: startsAsExample, turn: 0 });
  const [own, setOwn] = useState<Sent | null>(null);
  const [asking, setAsking] = useState(false);
  const [wrong, setWrong] = useState("");
  const latest = useRef(shown.typed);
  // The button that was pressed is gone afterwards. The next one gets the focus, not the page.
  const turned = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (shown.turn) turned.current?.focus(); }, [shown.turn]);

  const fill = async () => {
    setAsking(true);
    setWrong("");
    try {
      const form = await api.form(capability.id, true);
      setOwn(latest.current);
      latest.current = started(form.fields);
      setShown((now) => ({ fields: form.fields, typed: started(form.fields), example: true, turn: now.turn + 1 }));
    } catch (error) {
      setWrong((error as Error).message);
    } finally {
      setAsking(false);
    }
  };
  const takeAway = () => {
    // From here on these are the values that a second look at the example would keep.
    latest.current = own ?? started(capability.fields);
    setShown((now) => ({ fields: capability.fields, typed: own ?? started(capability.fields), example: false, turn: now.turn + 1 }));
  };
  const hasExample = "has_example" in capability ? capability.has_example : capability.fields.some((f) => f.example);
  return (
    <>
      {shown.example && (
        <Band icon="alert" action={<button type="button" className="button second" ref={turned} onClick={takeAway}>Take the example away</button>}>
          <p><strong>This is an example.</strong> These are not your values.</p>
        </Band>
      )}
      {wrong && <Band tone="loss"><p><strong>The example could not be read.</strong> {wrong}</p></Band>}
      <Boxed
        key={shown.turn} capability={capability} fields={shown.fields} start={shown.typed} example={shown.example} onSubmit={onSubmit}
        watch={(typed) => { latest.current = typed; }}
        beside={hasExample && !shown.example && <button type="button" className="button second" ref={turned} disabled={asking} onClick={() => void fill()}>Fill in the example</button>}
      />
    </>
  );
}

function Boxed({ capability, fields, start, example, onSubmit, watch, beside }: {
  capability: Capability | Form; fields: Field[]; start: Sent; example: boolean; onSubmit: GivenFormProps["onSubmit"];
  watch: (typed: Sent) => void; beside: ReactNode;
}) {
  const id = useId().replace(/[^\w-]/g, "");
  const [typed, setTyped] = useState(() => {
    const figures = new Set(leaves(fields).filter((f) => f.widget === "number").map((f) => f.path));
    return Object.fromEntries(Object.entries(start).map(([k, v]) => [k, figures.has(k) ? grouped(v, !!start.market && start.market !== "IN") : v]));
  });
  const [problems, setProblems] = useState<Problem[]>([]);
  const [doubt, setDoubt] = useState(false);
  const [mine, setMine] = useState(false);
  const [explain, setExplain] = useState(false);
  const [state, setState] = useState<"typing" | "looking" | "sending">("typing");
  const [files, setFiles] = useState("files" in capability ? capability.files : []);
  const form = useRef<HTMLFormElement>(null);
  const refused = useRef(false);
  /** Where the filled rows of a table stand. The server counts only those. */
  const rowsAt = useRef<Record<string, number[]>>({});
  const press = useRef<HTMLButtonElement>(null);
  const back = useRef(false);
  useEffect(() => { if (back.current && state === "typing") press.current?.focus(); back.current = false; }, [state]);
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (refused.current) list.current?.focus();
    refused.current = false;
  }, [problems]);

  const filling: Filling = {
    id, capability: capability.id, typed, files,
    market: typed.market || "IN",
    addFile: (file) => setFiles((now) => [file, ...now.filter((f) => f.id !== file.id)]),
    placed: (path, rows) => { rowsAt.current[path] = rows; },
    put: (path, text) => {
      // What was looked over is no longer what would be saved.
      setState((now) => (now === "looking" ? "typing" : now));
      setTyped((now) => {
        const next = { ...now, [path]: text };
        watch(next);
        return next;
      });
      // A fault is about what stood there before.
      setProblems((now) => now.filter((p) => p.field !== path && !p.field.startsWith(`${path}.`)));
    },
    faults: (path, whole = false) => problems.filter((p) => p.field === path || (whole ? p.field.startsWith(`${path}.`) : isLost(p.field, path, fields))),
  };
  const { first, rest } = useMemo(() => inSight(fields, start), [fields, start]);
  const known = new Set(leaves(fields).map((f) => f.path));
  const hasBox = (p: Problem) => [...known].some((path) => p.field === path || p.field.startsWith(`${path}.`)) || fields.some((f) => p.field === f.path || p.field.startsWith(`${f.path}.`));

  const send = async () => {
    setState("sending");
    setProblems([]);
    try {
      const numbers = new Set(leaves(fields).filter((f) => f.widget === "number").map((f) => f.path));
      const sent = Object.fromEntries(Object.entries(typed).filter(([, v]) => v !== "").map(([k, v]) => [k, numbers.has(k) ? ungrouped(v) : v]));
      await onSubmit(sent, { example, mine, explain });
      setDoubt(false);
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      setProblems(error.problems);
      setDoubt(error.doubt);
      refused.current = true;
    } finally {
      setState("typing");
    }
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    // The browser gives nothing for a day that is half typed or does not exist. Left out in silence,
    // today would count while the box still shows the other day.
    const undone = leaves(fields).filter((f) => f.widget === "date" && (document.getElementById(boxId(id, f.path)) as HTMLInputElement | null)?.validity?.badInput);
    if (undone.length) {
      refused.current = true;
      setState("typing");
      return setProblems(undone.map((f) => ({ field: f.path, where: nameOf(fields, f), problem: "is not a whole day that exists" })));
    }
    if (capability.writes && state !== "looking") setState("looking");
    else void send();
  };

  return (
    <FormContext.Provider value={filling}>
      <form className="form" ref={form} onSubmit={submit} noValidate aria-label={capability.title}>
        {problems.length > 0 && (
          <div className="band loss" role="alert" tabIndex={-1} ref={list}>
            <Icon name="alert" />
            <div>
              <p><strong>{problems.length === 1 ? "One thing is" : `${problems.length} things are`} not right yet. Nothing was started.</strong></p>
              <ul className={styles.wrong}>
                {problems.map((p, n) => (
                  <li key={n}>{hasBox(p) ? <a href={`#${boxId(id, p.field)}`} onClick={(e) => { e.preventDefault(); goTo(form.current, id, p.field); }}>{sentence(p, rowsAt.current)}</a> : sentence(p, rowsAt.current)}</li>
                ))}
              </ul>
            </div>
          </div>
        )}
        <Boxes fields={first} />
        {rest.length > 0 && (
          <Fold title={`More choices (${rest.length})`} note="All of them may stay as they are" open={problems.some((p) => rest.some((f) => p.field === f.path || p.field.startsWith(`${f.path}.`)))}>
            <Boxes fields={rest} quiet />
          </Fold>
        )}
        {doubt && <label className="tick"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> I looked at every value. They are mine.</label>}
        {capability.explains && <label className="tick"><input type="checkbox" checked={explain} onChange={(e) => setExplain(e.target.checked)} /> Explain the result in plain words</label>}
        {state === "looking"
          ? <LookOver capability={capability} fields={fields} typed={typed} files={files} onBack={() => { back.current = true; setState("typing"); }} />
          : (
            <div className="row">
              <button className="button" ref={press} disabled={state === "sending"}>{state === "sending" ? "Starting" : capability.writes ? "Look over what changes" : "Work it out"}</button>
              {beside}
            </div>
          )}
      </form>
    </FormContext.Provider>
  );
}

/** Before something of the person's own is changed: every value, and one yes. */
export function LookOver({ capability, fields, typed, files, onBack }: {
  capability: Capability; fields: Field[]; typed: Sent; files: { id: string; name: string }[]; onBack: () => void;
}) {
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => title.current?.focus(), []);
  // Everything that is sent, and everything that was taken out: a tick taken away is a decision too.
  const kept = (f: Field) => asText(f.usual) !== "" && !Array.isArray(f.usual) && asText(f.usual) !== "false";
  const emptied = (f: Field) => !typed[f.path] && (f.widget === "tick" ? f.path === f.name || f.start === true || f.start === "on" || f.usual === true : asText(f.start) !== "" || kept(f));
  const given = leaves(fields).filter((f) => typed[f.path] || emptied(f));
  const value = (f: Field): ReactNode => {
    if (f.widget === "tick") return typed[f.path] ? "Yes" : "No";
    if (!typed[f.path]) return <span className="quiet">{kept(f) ? `empty, so ${spoken(f.usual as Value)} counts` : "empty"}</span>;
    if (f.widget === "rows") return <pre>{typed[f.path]}</pre>;
    return <>{said(f, typed[f.path]!, files)}{usual(f) && <span className="quiet small"> as usual</span>}</>;
  };
  const usual = (f: Field) => !f.own && ungrouped(typed[f.path]!) === asText(f.usual);
  return (
    <section className="approval" aria-labelledby="look-over">
      <header><h3 id="look-over" tabIndex={-1} ref={title}>{capability.title}</h3><span className="small">This changes your own records</span></header>
      <div className="inside">
        <p>{capability.does}.</p>
        {given.length > 0
          ? <dl className={styles.given}>{given.map((f) => <div key={f.path}><dt>{nameOf(fields, f)}</dt><dd>{value(f)}</dd></div>)}</dl>
          : <p className="quiet">There is nothing to fill in here.</p>}
      </div>
      <footer><button className="button">Yes, do exactly this</button><button type="button" className="button second" onClick={onBack}>Change something</button></footer>
    </section>
  );
}

function said(field: Field, text: string, files: { id: string; name: string }[]): string {
  if (field.widget === "choice") return field.options?.some((o) => typeof o === "boolean") ? (text === "true" ? "Yes" : "No") : spoken(text);
  return files.find((f) => f.id === text)?.name ?? field.ideas?.find((i) => i.id === text)?.text ?? field.choices?.find((c) => c.value === text)?.text ?? text;
}

/** "Orders, row 1, stop": a box inside a group is named with its group. */
function nameOf(fields: Field[], field: Field): string {
  const [first = "", second] = field.path.split(".");
  const group = fields.find((f) => f.name === first);
  if (!group || group.path === field.path) return field.label;
  return [group.label, second && /^\d+$/.test(second) && `row ${Number(second) + 1}`, field.label].filter(Boolean).join(", ");
}

/** A fault in words. The server counts only filled rows; the person counts those they see. */
const sentence = (p: Problem, rowsAt: Record<string, number[]>) => {
  const [table = "", row = ""] = p.field.split(".");
  const seen = /^\d+$/.test(row) ? rowsAt[table]?.[Number(row)] : undefined;
  const where = seen === undefined ? p.where : p.where.replace(`row ${Number(row) + 1}`, `row ${seen + 1}`);
  const text = [where, p.problem].filter(Boolean).join(" ");
  return `${text[0]?.toUpperCase() ?? ""}${text.slice(1)}${/[.!?]$/.test(text) ? "" : "."}`;
};

/** A fault of a group that belongs to no box in it, such as an answer to a rule by its number. */
function isLost(at: string, group: string, fields: Field[]): boolean {
  return at.startsWith(`${group}.`) && !leaves(fields).some((f) => at === f.path || at.startsWith(`${f.path}.`))
    && !deeper(fields, group).some((g) => at.startsWith(`${g}.`));
}

function deeper(fields: Field[], group: string): string[] {
  return fields.flatMap((f) => {
    const inside = [...(f.fields ?? []), ...(f.cards ?? []).flat()];
    return inside.length ? [...(f.path.startsWith(`${group}.`) ? [f.path] : []), ...deeper(inside, group)] : [];
  });
}

/** What is needed and what the person saved stands in front; the server's order stays. */
function inSight(fields: Field[], start: Sent): { first: Field[]; rest: Field[] } {
  if (fields.length <= IN_SIGHT + 1) return { first: fields, rest: [] };
  const wanted = (f: Field, n: number) => n < IN_SIGHT || f.must || leaves([f]).some((l) => start[l.path] && start[l.path] !== asText(l.usual) && !l.own && l.widget !== "tick");
  return { first: fields.filter(wanted), rest: fields.filter((f, n) => !wanted(f, n)) };
}

/** Opens the folds around a box, or its nearest group, and puts the caret in it. */
function goTo(form: HTMLElement | null, id: string, path: string): void {
  const parts = path.split(".");
  for (let n = parts.length; n > 0; n--) {
    const box = document.getElementById(boxId(id, parts.slice(0, n).join(".")));
    if (!box || !form?.contains(box)) continue;
    for (let fold = box.closest("details"); fold; fold = fold.parentElement?.closest("details") ?? null) fold.open = true;
    const target = box.matches("input, select, textarea") ? box : box.querySelector<HTMLElement>("[aria-invalid]") ?? box.querySelector<HTMLElement>("input, select, textarea");
    target?.focus();
    return;
  }
}
