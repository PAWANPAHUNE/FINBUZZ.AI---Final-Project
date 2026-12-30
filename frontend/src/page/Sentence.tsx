import { createContext, useContext, useState, type CSSProperties, type FormEvent, type ReactNode } from "react";
import { Boxes, inside, type Naming } from "../capability/Box";
import { boxId, FormContext, useFilling } from "../capability/form";
import { grouped, isFilled, leaves, rowsOf, rowsText, spoken, ungrouped } from "../capability/typed";
import { ApiError } from "../api/client";
import type { Field } from "../api/types";
import { Icon } from "../lib/Icon";
import { Main } from "../metal/Main";
import styles from "./sentence.module.css";
import type { Featured } from "./useFeature";

/* What a person gives, said as one sentence. The words in amber are theirs: press one and type.
   The boxes are those of every form (capability/Box.tsx), so a share is found by its name, figures
   group themselves and a day is a day. */

const Fields = createContext<Field[]>([]);

/** What a sentence needs of whoever holds its values: `useFeature`, or `useWrite` for what changes something. */
export type Told = Pick<Featured, "form" | "filling" | "go" | "doing" | "error" | "doubt" | "example">;

export function Sentence({ of, button, works, recorded, under, children }: {
  of: Told; button: string; works: string; recorded?: boolean;
  /** Boxes that belong to the sentence and find no place in it. */
  under?: ReactNode; children: ReactNode;
}) {
  const [mine, setMine] = useState(false), [undone, setUndone] = useState<string[]>([]);
  const send = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const half = halfDays(event.currentTarget, of);
    setUndone(half);
    if (of.doing !== "works" && !half.length) of.go({}, mine);
  };
  if (!of.form) return <div className={styles.waits} aria-hidden="true" />;
  if (of.form.off) return <p className={styles.off}><Icon name="stop" />{of.form.off}.</p>;
  const boxes = leaves(of.form.fields);
  const said = of.filling.faults;
  const wrong = of.doing === "works" ? [] : boxes.filter((f) => said(f.path).length > 0);
  // What the server says of no box here, such as "orders are stopped".
  const others = of.error instanceof ApiError ? of.error.problems.filter((p) => !boxes.some((f) => f.path === p.field)) : [];
  return (
    <FormContext.Provider value={of.filling}>
      <form className={styles.form} onSubmit={send} noValidate aria-label={of.form.title}>
        <Fields.Provider value={boxes}>
          <p className={styles.says}>{children}{(recorded || of.example) && <span className={`chip made-up ${styles.chip}`}>{recorded ? "A recorded example, not yours" : "An example"}</span>}</p>
        </Fields.Provider>
        <div className={styles.press}>
          <Main type="submit" doing={of.doing === "works" ? "works" : "rests"} works={works}>{button}</Main>
        </div>
        {under && <div className={styles.under}>{under}</div>}
        {undone.length > 0 && <div className={styles.wrong}><Undone names={undone} /></div>}
        {of.error && (
          <div className={styles.wrong} role="alert">
            {wrong.length > 0
              ? <>
                  {wrong.map((f) => <p className="fault" key={f.path}><Icon name="alert" />{f.label} {said(f.path).map((p) => p.problem).join(", ")}.</p>)}
                  {others.map((p) => <p className="fault" key={p.field + p.problem}><Icon name="alert" />{[p.where, p.problem].filter(Boolean).join(" ")}.</p>)}
                </>
              : <p className="fault"><Icon name="alert" />{of.error.message}</p>}
            {of.doubt && <label className="tick"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> I looked at every value. They are mine.</label>}
          </div>
        )}
      </form>
    </FormContext.Provider>
  );
}

/** The browser gives nothing for a day that is half typed or does not exist. Left out in silence, another
 *  day would count while the box still shows this one. */
function halfDays(form: HTMLFormElement, of: Told): string[] {
  const wrong = [...form.querySelectorAll<HTMLInputElement>('input[type="date"]')].filter((e) => e.validity?.badInput);
  return wrong.map((e) => leaves(of.form!.fields).find((f) => e.id.endsWith(boxId("", f.path)))?.label ?? "A day");
}
const Undone = ({ names }: { names: string[] }) => <div role="alert">{names.map((n) => <p className="fault" key={n}><Icon name="alert" />{n} is not a whole day that exists.</p>)}</div>;

/** One word of the sentence that can be changed. `name` is what a screen reader hears: "Stop price".
 *  `before` and `after` stand close to it and belong to it, such as ₹ and %. */
export function Blank({ path, name, before = "", after = "", empty }: { path: string; name: string; before?: string; after?: string; empty?: string }) {
  const found = useContext(Fields).find((f) => f.path === path);
  const { id: form, typed, faults } = useFilling();
  if (!found) return null;
  // The list of a form says the version and the day of a portfolio. In a sentence its name is enough.
  const field = found.widget === "portfolio" ? { ...found, choices: (found.choices ?? []).map((c) => ({ ...c, text: c.value })) }
    : found.widget === "idea" ? { ...found, ideas: withoutDay(found.ideas ?? []) } : found;
  const text = typed[path] ?? "", wrong = faults(path).length > 0;
  const shown = field.widget === "idea" ? field.ideas?.find((i) => i.id === text)?.text ?? "" : field.widget === "choice" || field.widget === "portfolio" ? spokenOf(field, text) : text;
  const naming: Naming & { "aria-label": string; placeholder?: string } = { id: boxId(form, path), "aria-label": name, ...(wrong && { "aria-invalid": true }), ...(empty && { placeholder: empty }) };
  return (
    <span className={styles.blank} data-kind={field.widget} data-wrong={wrong || undefined} style={{ "--long": Math.max(1, (shown || empty || "").length) } as CSSProperties}>
      {before && <span aria-hidden="true">{before}</span>}
      {inside(field, naming)}
      {after && <span aria-hidden="true">{after}</span>}
    </span>
  );
}

/** A word that is chosen from a list and changes a part of a box. `groups`: what one may choose. */
export function ChoiceWord({ name, value, groups, put }: { name: string; value: string; groups: { name: string; choices: { value: string; text: string }[] }[]; put: (value: string) => void }) {
  const full = groups.filter((g) => g.choices.length), of = (g: (typeof full)[number]) => g.choices.map((c) => <option key={c.value} value={c.value}>{c.text}</option>);
  const shown = full.flatMap((g) => g.choices).find((c) => c.value === value)?.text ?? value;
  return (
    <span className={styles.blank} data-kind="choice" style={{ "--long": Math.max(1, shown.length) } as CSSProperties}>
      <span className="select">
        <select className="input" aria-label={name} value={value} onChange={(e) => put(e.target.value)}>
          {full.length > 1 ? full.map((g) => <optgroup key={g.name} label={g.name}>{of(g)}</optgroup>) : full.map(of)}
        </select>
        <Icon name="open" />
      </span>
    </span>
  );
}

/** A word that opens the boxes behind it, for what does not fit into a sentence. */
export const OpenWord = ({ onOpen, children }: { onOpen: () => void; children: ReactNode }) => <button type="button" className={styles.open} onClick={onOpen}>{children}</button>;

/** A word that is a part of a box: one cell of a table, one piece of a line, a list. */
export function Word({ name, value, put, before = "", after = "", figure, empty, wide }: Part & { value: string; put: (text: string) => void }) {
  const { market } = useFilling();
  const shown = figure ? grouped(value, market !== "IN") : value;
  return (
    <span className={styles.blank} data-wide={wide || undefined} style={{ "--long": Math.max(1, (shown || empty || "").length) } as CSSProperties}>
      {before && <span aria-hidden="true">{before}</span>}
      <input className="input" aria-label={name} value={shown} placeholder={empty} inputMode={figure ? "decimal" : undefined} autoComplete="off" onChange={(e) => put(figure ? ungrouped(e.target.value) : e.target.value)} />
      {after && <span aria-hidden="true">{after}</span>}
    </span>
  );
}
interface Part { name: string; before?: string; after?: string; figure?: boolean; empty?: string; /** A whole reason stands in it. */ wide?: boolean }

/** One cell of a table that is filled in: `row` 0 is the first. */
export function CellWord({ path, column, row = 0, ...more }: Part & { path: string; column: string; row?: number }) {
  const field = useContext(Fields).find((f) => f.path === path), { typed, put } = useFilling();
  if (!field?.columns) return null;
  const columns = field.columns, rows = rowsOf(typed[path] ?? "", columns).filter(isFilled), at = columns.findIndex((c) => c.name === column);
  return <Word {...more} value={rows[row]?.[at] ?? ""} put={(text) => put(path, rowsText(rows.map((r, n) => (n === row ? r.map((c, k) => (k === at ? text : c)) : r)), columns))} />;
}

/** One piece of a line such as "House, 2500000, 6, 400000". */
export function LineWord({ path, line, at, ...more }: Part & { path: string; line: number; at: number }) {
  const { typed, put } = useFilling();
  const lines = (typed[path] ?? "").split("\n"), parts = (lines[line] ?? "").split(",").map((p) => p.trim());
  return <Word {...more} value={parts[at] ?? ""} put={(text) => {
    const next = Array.from({ length: Math.max(parts.length, at + 1) }, (_, n) => (n === at ? text.replaceAll(",", " ") : parts[n] ?? ""));
    put(path, lines.map((l, n) => (n === line ? next.join(", ") : l)).join("\n"));
  }} />;
}

/** A list with one entry on each line, said with commas. */
export function ListWord({ path, ...more }: Part & { path: string }) {
  const { typed, put } = useFilling();
  const [raw, setRaw] = useState<string | null>(null);
  const said = (typed[path] ?? "").split("\n").filter(Boolean).join(", ");
  return <Word {...more} value={raw ?? said} put={(text) => { setRaw(text); put(path, text.split(/[,;\n]/).map((s) => s.trim()).filter(Boolean).join("\n")); }} />;
}

/** "INFY, closed, 26 Dec 2026" is "INFY, closed", as long as no other one is called so. */
function withoutDay(ideas: { id: string; text: string }[]) {
  const short = (text: string) => text.replace(/, \d{1,2} \w{3} \d{4}$/, "");
  return ideas.map((i) => ({ ...i, text: ideas.filter((o) => short(o.text) === short(i.text)).length > 1 ? i.text : short(i.text) }));
}

const spokenOf = (field: Field, text: string) => field.choices?.find((c) => c.value === text)?.text ?? spoken(text);

/** Every box of the service, for whoever wants to set more than the sentence says. */
export function AllBoxes({ of, button }: { of: Told; button: string }) {
  const [mine, setMine] = useState(false), [undone, setUndone] = useState<string[]>([]);
  if (!of.form) return null;
  return (
    <FormContext.Provider value={{ ...of.filling, id: `${of.filling.id}-all` }}>
      <form className="form" noValidate aria-label={`${of.form.title}, every box`} onSubmit={(e) => { e.preventDefault(); const half = halfDays(e.currentTarget, of); setUndone(half); if (of.doing !== "works" && !half.length) of.go({}, mine); }}>
        <Boxes fields={of.form.fields} />
        {undone.length > 0 && <Undone names={undone} />}
        {of.error && <p className="fault" role="alert"><Icon name="alert" />{of.error.message}</p>}
        {of.doubt && <label className="tick"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> I looked at every value. They are mine.</label>}
        <div className="row"><button className="button second" disabled={of.doing === "works"}>{of.doing === "works" ? "Working it out" : button}</button></div>
      </form>
    </FormContext.Provider>
  );
}
