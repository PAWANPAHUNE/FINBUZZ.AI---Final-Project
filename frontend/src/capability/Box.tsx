import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router";
import type { Field, Value } from "../api/types";
import { Icon } from "../lib/Icon";
import { CodeBox } from "./CodeBox";
import styles from "./capability.module.css";
import { FileBox } from "./FileBox";
import { boxId, isBrought, isWide, unitOf, useFilling } from "./form";
import { RowsBox } from "./RowsBox";
import { SymbolBox } from "./SymbolBox";
import { asText, regrouped, spoken } from "./typed";
import { UNITS } from "./words";

/** Several boxes in a grid. `quiet`: a heading above says already that all of them may stay empty. */
export function Boxes({ fields, quiet = false }: { fields: Field[]; quiet?: boolean }) {
  return <div className={styles.fields}>{fields.map((f) => <Box key={f.path} field={f} quiet={quiet} />)}</div>;
}

export function Box({ field, quiet = false }: { field: Field; quiet?: boolean }): ReactNode {
  switch (field.widget) {
    case "boxes": case "cards": case "rules": case "several": return <Group field={field} />;
    case "tick": return <Tick field={field} />;
    case "rows": return <Rows field={field} />;
    default: return <Single field={field} quiet={quiet} />;
  }
}

/** A table to fill in. One that the form can do without stays closed until it is wanted. */
function Rows({ field }: { field: Field }) {
  const { typed, faults } = useFilling();
  // Decided once: typing the last cell away must not close the table under the person's hands.
  const [front] = useState(field.must || !!field.example || !!typed[field.path]);
  if (front) return <RowsBox field={field} />;
  return <div className={styles.wide}><Fold title={<>{field.label}<Whether field={field} /></>} open={faults(field.path, true).length > 0}><RowsBox field={field} named /></Fold></div>;
}

/** What a box is given so that its label, its help and its fault are read out with it. */
export interface Naming {
  id: string;
  "aria-describedby"?: string;
  "aria-invalid"?: true;
  "aria-required"?: true;
}

function Single({ field, quiet }: { field: Field; quiet: boolean }) {
  const { id: form, faults } = useFilling();
  const id = boxId(form, field.path);
  const wrong = faults(field.path, true);
  const help = helpOf(field);
  const about = [wrong.length > 0 && `${id}-fault`, help && `${id}-help`].filter(Boolean).join(" ");
  const naming: Naming = { id, ...(about && { "aria-describedby": about }), ...(wrong.length > 0 && { "aria-invalid": true }), ...(field.must && { "aria-required": true }) };
  return (
    <div className={`field ${isWide(field) ? styles.wide : ""}`.trim()}>
      <label htmlFor={id}>{field.label}{!quiet && <Whether field={field} />}</label>
      {inside(field, naming)}
      <Faults id={`${id}-fault`} said={wrong.map((p) => p.problem)} />
      {help && <span className="help" id={`${id}-help`}>{help}</span>}
    </div>
  );
}

/** Every kind of box. A kind that is not here is said on the page, never guessed. */
export function inside(field: Field, naming: Naming): ReactNode {
  // The server has no kind "yaml" yet; the strategy and workflow services will bring it.
  const kind: string = field.widget;
  switch (kind) {
    case "text": return field.name === "symbol" ? <SymbolBox field={field} naming={naming} /> : <Text field={field} naming={naming} />;
    case "number": return <Figure field={field} naming={naming} />;
    case "date": return <Text field={field} naming={naming} type="date" />;
    case "long": case "lines": case "list": return <Long field={field} naming={naming} />;
    case "json": case "yaml": return <CodeBox field={field} naming={naming} />;
    case "choice": return <Choice field={field} naming={naming} options={(field.options ?? []).map((o) => ({ value: asText(o), text: spoken(o) }))} none={noneOf(field)} />;
    case "portfolio": case "account": return (
      <>
        <Choice field={field} naming={naming} options={field.choices ?? []} none={field.none ?? "Not given"} />
        {kind === "portfolio" && !field.choices?.length && <span className="small"><Link to="/app/c/portfolio.save" viewTransition>Save a portfolio first</Link></span>}
      </>
    );
    case "idea": return <Choice field={field} naming={naming} options={(field.ideas ?? []).map((i) => ({ value: i.id, text: i.text }))} none={field.ideas?.length ? "Choose an idea" : "There is no idea in your journal yet"} />;
    case "file": return <FileBox field={field} naming={naming} />;
    default: return <UnknownKind kind={kind} />;
  }
}

function UnknownKind({ kind }: { kind: string }) {
  const { capability } = useFilling();
  return <p className="why" data-unknown-kind={kind}>This page does not know the kind “{kind}” of this box. <a href={`/capabilities/${capability}`}>Use the old page</a>.</p>;
}

function noneOf(field: Field): string | undefined {
  if (!field.empty) return asText(field.start) ? undefined : "Choose";
  return field.usual === null || field.usual === undefined || field.usual === "" ? "Not given" : `As usual: ${spoken(field.usual as Value)}`;
}

function helpOf(field: Field): string {
  const usual = asText(field.usual);
  const counts = usual && usual !== "false" && !asText(field.start) && !["choice", "portfolio", "several", "rows"].includes(field.widget) && !Array.isArray(field.usual);
  return [
    field.help, counts && `Left empty, ${usual} counts`,
    field.example && !["file", "idea", "rows"].includes(field.widget) && `Example: ${field.example}`,
  ].filter(Boolean).join(". ");
}

export function Whether({ field }: { field: Field }) {
  if (field.must) return null;
  return <span className="quiet opt"> {field.required ? "needed with this group" : "if you like"}</span>;
}

export function Faults({ id, said }: { id: string; said: string[] }) {
  if (!said.length) return null;
  return <span id={id}>{said.map((s, n) => <span className="fault" key={n}><Icon name="alert" />{s[0]!.toUpperCase() + s.slice(1)}.</span>)}</span>;
}

function Text({ field, naming, type = "text" }: { field: Field; naming: Naming; type?: "text" | "date" }) {
  const { typed, put } = useFilling();
  return <input className="input" type={type} autoComplete="off" value={typed[field.path] ?? ""} onChange={(e) => put(field.path, e.target.value)} {...naming} />;
}

function Long({ field, naming }: { field: Field; naming: Naming }) {
  const { typed, put } = useFilling();
  return <textarea className="input" rows={field.widget === "long" ? 4 : 3} value={typed[field.path] ?? ""} onChange={(e) => put(field.path, e.target.value)} {...naming} />;
}

function Figure({ field, naming }: { field: Field; naming: Naming }) {
  const { typed, put, market } = useFilling();
  const box = useRef<HTMLInputElement>(null);
  const caret = useRef<number | null>(null);
  const text = typed[field.path] ?? "";
  // Commas come and go while a person types. The caret stays behind the same digit.
  useLayoutEffect(() => {
    if (caret.current === null || !box.current) return;
    let at = 0;
    for (let digits = 0; at < text.length && digits < caret.current; at++) if (text[at] !== ",") digits++;
    box.current.setSelectionRange(at, at);
    caret.current = null;
  }, [text]);
  const unit = unitOf(field);
  const sign = UNITS[unit];
  const input = (
    <input
      ref={box} className={`input n ${unit && !sign ? "has-end" : ""}`.trim()} inputMode={field.whole ? "numeric" : "decimal"} autoComplete="off" value={text}
      onChange={(e) => {
        const now = regrouped(text, e.target.value, market !== "IN", isBrought(e));
        if (now !== e.target.value) caret.current = e.target.value.slice(0, e.target.selectionStart ?? undefined).replaceAll(",", "").length;
        put(field.path, now);
      }}
      {...naming}
    />
  );
  return unit ? <span className="with-unit">{input}<span className={`unit ${sign ? "" : "end"}`.trim()}>{sign ?? unit}</span></span> : input;
}

function Choice({ field, naming, options, none }: { field: Field; naming: Naming; options: { value: string; text: string }[]; none: string | undefined }) {
  const { typed, put } = useFilling();
  const now = typed[field.path] ?? "";
  return (
    <span className="select">
      <select className="input" value={now} onChange={(e) => put(field.path, e.target.value)} {...naming}>
        {none !== undefined && <option value="">{none}</option>}
        {options.map((o) => <option key={o.value} value={o.value}>{o.text}</option>)}
        {/* A link brought something that is not in the list. The server says what is wrong with it. */}
        {now && !options.some((o) => o.value === now) && <option value={now}>{now}</option>}
      </select>
      <Icon name="open" />
    </span>
  );
}

function Tick({ field }: { field: Field }) {
  const { id: form, typed, put, faults } = useFilling();
  const id = boxId(form, field.path);
  const wrong = faults(field.path, true);
  const about = [wrong.length > 0 && `${id}-fault`, field.help && `${id}-help`].filter(Boolean).join(" ") || undefined;
  return (
    <div className="field">
      <label className={`tick ${styles.tick}`}>
        <input id={id} type="checkbox" checked={typed[field.path] === "on"} onChange={(e) => put(field.path, e.target.checked ? "on" : "")} aria-describedby={about} aria-invalid={wrong.length > 0 || undefined} />
        {field.label}
      </label>
      <Faults id={`${id}-fault`} said={wrong.map((p) => p.problem)} />
      {field.help && <span className="help" id={`${id}-help`}>{field.help}</span>}
    </div>
  );
}

function Group({ field }: { field: Field }) {
  const { id: form, faults, typed } = useFilling();
  const id = boxId(form, field.path);
  const said = <Faults id={`${id}-fault`} said={faults(field.path).map((p) => [p.where.split(", ").slice(1).join(", "), p.problem].filter(Boolean).join(" "))} />;
  const legend = <>{field.label}<Whether field={field} /></>;
  const help = field.help && <p className="help small quiet">{field.help}</p>;
  if (field.widget === "several") {
    return (
      <fieldset className={`field ${styles.wide}`} id={id}>
        <legend className="label">{legend}</legend>
        <div className="row">{(field.fields ?? []).map((f) => <Tick key={f.path} field={f} />)}</div>{said}{help}
      </fieldset>
    );
  }
  if (field.widget === "rules") {
    return (
      <fieldset className={`field ${styles.wide} ${styles.group}`} id={id}>
        <legend className="label">{legend}</legend>{help}{said}
        {field.fields?.length
          ? field.fields.map((rule) => <div role="group" aria-label={rule.label} key={rule.path} className={styles.rule}><p className="yours">{rule.label}</p><Boxes fields={rule.fields ?? []} quiet /></div>)
          : <p className="quiet">You have saved no rule yet. <Link to="/app/c/risk.set_rule" viewTransition>Write one</Link></p>}
      </fieldset>
    );
  }
  if (field.widget === "cards") {
    return (
      <fieldset className={`field ${styles.wide} ${styles.group}`} id={id}>
        <legend className="label">{legend}</legend>{help}{said}
        {(field.cards ?? []).map((card, n) => n === 0
          ? <Boxes key={n} fields={card} />
          : <Fold key={n} title={`${field.label}, row ${n + 1}`} open={holds(card, typed)}><Boxes fields={card} /></Fold>)}
      </fieldset>
    );
  }
  const inner = field.fields ?? [];
  return (
    <div className={styles.wide} id={id}>
      <Fold title={legend} open={field.must || inner.some((f) => faults(f.path, true).length > 0) || faults(field.path).length > 0} note={field.own ? "Filled with what you saved" : ""}>
        <div role="group" aria-label={field.label}>{help}{said}<Boxes fields={inner} quiet /></div>
      </Fold>
    </div>
  );
}

const holds = (fields: Field[], typed: Record<string, string>): boolean =>
  fields.some((f) => (f.fields ? holds(f.fields, typed) : !!typed[f.path] && typed[f.path] !== asText(f.usual)));

/** A part of the form that may stay closed. `open` opens it once; closing is the person's. */
export function Fold({ title, open, note = "", children }: { title: ReactNode; open: boolean; note?: string; children: ReactNode }) {
  const fold = useRef<HTMLDetailsElement>(null);
  useLayoutEffect(() => { if (open && fold.current) fold.current.open = true; }, [open]);
  return (
    <details className="fold" ref={fold}>
      <summary>{title}<Icon name="open" />{note && <span className="small quiet">{note}</span>}</summary>
      <div>{children}</div>
    </details>
  );
}
