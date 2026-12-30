import { memo, useCallback, useRef, useState, type ClipboardEvent, type KeyboardEvent } from "react";
import type { Field } from "../api/types";
import { figure } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Faults, Whether } from "./Box";
import styles from "./capability.module.css";
import { boxId, isBrought, useFilling } from "./form";
import { asText, grouped, isFilled, pasted, regrouped, rowsOf, rowsText, spoken, ungrouped } from "./typed";

const EMPTY_ROWS = 3;
/** Rows drawn at once. All of them are sent. */
const PAGE = 100;

/** A list of records as a small spreadsheet: type, or paste from one. The server reads the cells,
 *  and its faults stand at theirs. `named`: a heading above gives the name already. */
export function RowsBox({ field, named = false }: { field: Field; named?: boolean }) {
  const columns = field.columns ?? [];
  const { id: form, typed, put, placed, faults, market } = useFilling();
  const id = boxId(form, field.path);
  const blank = () => columns.map(() => "");
  const [rows, setRows] = useState<string[][]>(() => {
    const held = rowsOf(typed[field.path] ?? "", columns).map((r) => r.map((c, k) => (columns[k]?.widget === "number" ? grouped(c, market !== "IN") : c)));
    return held.length ? held : Array.from({ length: EMPTY_ROWS }, blank);
  });
  const [before, setBefore] = useState<string[][] | null>(null);
  const [said, setSaid] = useState("");
  const [most, setMost] = useState(PAGE);
  const table = useRef<HTMLTableElement>(null);
  const now = useRef(rows);

  const change = useCallback((next: string[][]) => {
    now.current = next;
    setRows(next);
    placed(field.path, next.flatMap((r, n) => (isFilled(r) ? [n] : [])));
    put(field.path, rowsText(next.map((r) => r.map((c, k) => (columns[k]?.widget === "number" ? ungrouped(c) : c))), columns));
  }, [columns, field.path, put, placed]);
  const focus = (row: number, column: number) => requestAnimationFrame(() =>
    table.current?.querySelector<HTMLElement>(`[data-cell="${row}:${column}"]`)?.focus());

  const edit = (row: number, column: number, text: string, brought = false) => {
    const old = now.current[row]?.[column] ?? "";
    const shown = columns[column]?.widget === "number" ? regrouped(old, text, market !== "IN", brought) : text;
    change(now.current.map((r, n) => (n === row ? r.map((c, k) => (k === column ? shown : c)) : r)));
  };
  const paste = (event: ClipboardEvent, row: number, column: number) => {
    const found = pasted(event.clipboardData.getData("text/plain"), columns, column);
    if (!found) return;
    event.preventDefault();
    const next = now.current.map((r) => [...r]);
    found.rows.forEach((cells, n) => {
      const into = (next[row + n] ??= blank());
      for (const k of found.covers) into[k] = cells[k] ?? "";
    });
    const count = found.rows.filter(isFilled).length;
    setBefore(now.current);
    change(next);
    setSaid([
      `${figure(count)} ${count === 1 ? "row" : "rows"} pasted`,
      count < found.rows.length && `${figure(found.rows.length - count)} empty ${found.rows.length - count === 1 ? "one" : "ones"} between them kept empty`,
      found.headed && "the first line was read as the names of the columns",
      found.left.length > 0 && `not taken, because no column fits: ${found.left.slice(0, 8).join(", ")}${found.left.length > 8 ? " and more" : ""}`,
    ].filter(Boolean).join("; "));
  };
  const keys = (event: KeyboardEvent, row: number, column: number) => {
    const isText = event.target instanceof HTMLInputElement;
    if (event.key === "Enter" && isText) {
      event.preventDefault();
      if (row === now.current.length - 1) change([...now.current, blank()]);
      if (row + 1 >= most) setMost(row + 1 + PAGE);
      focus(row + 1, column);
    } else if (isText && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      focus(row + (event.key === "ArrowDown" ? 1 : -1), column);
    }
  };
  const remove = (row: number) => {
    setBefore(now.current);
    const next = now.current.filter((_, n) => n !== row);
    change(next.length ? next : [blank()]);
    setSaid(`Row ${row + 1} is taken away`);
    focus(Math.min(row, next.length - 1), 0);
  };
  // The stable way in for the rows, which are drawn anew only when they change.
  const act = useRef({ edit, paste, keys, remove });
  act.current = { edit, paste, keys, remove };

  // Empty rows are not sent, so the server counts only the filled ones.
  const sentAs: number[] = [];
  let count = 0;
  for (const r of rows) sentAs.push(isFilled(r) ? count++ : -1);
  const wrong = faults(field.path, true);
  const inCell = new Map<string, string>();
  const other: string[] = [];
  for (const p of wrong) {
    const [at, name] = p.field.slice(field.path.length + 1).split(".");
    const row = sentAs.indexOf(at === undefined || at === "" ? -2 : Number(at));
    const column = columns.findIndex((c) => c.name === name);
    if (row >= 0 && column >= 0) inCell.set(`${row}:${column}`, p.problem);
    else other.push(row >= 0 ? `Row ${row + 1}: ${p.problem}` : p.problem);
  }
  const lastWrong = Math.max(-1, ...[...inCell.keys()].map((k) => Number(k.split(":")[0])));
  const shown = rows.slice(0, Math.max(most, lastWrong + 1));

  return (
    <fieldset className={`field ${styles.wide} ${styles.rows}`} id={id}>
      <legend className={named ? "sr" : "label"}>{field.label}<Whether field={field} /></legend>
      <p className="help">{field.help && `${field.help}. `}Type, or paste rows from a spreadsheet into a cell.</p>
      <div className="t-wrap">
        <table className="t" ref={table} aria-label={field.label}>
          <thead><tr><th scope="col"><span className="sr">Row</span></th>{columns.map((c) => <th scope="col" key={c.name} title={c.help || undefined}>{c.label}</th>)}<th scope="col"><span className="sr">Take away</span></th></tr></thead>
          <tbody>
            {shown.map((cells, n) => <Row key={n} n={n} cells={cells} columns={columns} act={act} faults={faultsOf(inCell, n)} id={id} />)}
          </tbody>
        </table>
      </div>
      <Faults id={`${id}-fault`} said={[
        ...other, ...(inCell.size > 0 ? [`${inCell.size} ${inCell.size === 1 ? "cell is" : "cells are"} marked in the table`] : []),
      ]} />
      <div className="row">
        <button type="button" className="button bare small" onClick={() => { change([...now.current, blank()]); if (rows.length >= most) setMost(rows.length + PAGE); focus(rows.length, 0); }}><Icon name="new" />Add a row</button>
        {rows.length > shown.length && <button type="button" className="button bare small" onClick={() => setMost(most + PAGE)}>Show {figure(Math.min(PAGE, rows.length - shown.length))} more of {figure(rows.length)}</button>}
        {before && <button type="button" className="button bare small" onClick={() => { change(before); setBefore(null); setSaid("As it was before"); }}>Undo</button>}
        <span className="small quiet" role="status">{said}</span>
      </div>
      {field.example && <p className="help">Example: {field.example}</p>}
    </fieldset>
  );
}

/** The faults of one row as one text, so that a row is drawn anew only when they change. */
function faultsOf(inCell: Map<string, string>, row: number): string {
  if (!inCell.size) return "";
  const own = [...inCell].filter(([k]) => k.startsWith(`${row}:`)).map(([k, p]) => [k.split(":")[1], p]);
  return own.length ? JSON.stringify(own) : "";
}

interface Acts {
  edit: (row: number, column: number, text: string, brought?: boolean) => void;
  paste: (event: ClipboardEvent, row: number, column: number) => void;
  keys: (event: KeyboardEvent, row: number, column: number) => void;
  remove: (row: number) => void;
}

const Row = memo(function Row({ n, cells, columns, act, faults, id }: {
  n: number; cells: string[]; columns: Field[]; act: { current: Acts }; faults: string; id: string;
}) {
  const wrong = new Map<string, string>(faults ? (JSON.parse(faults) as [string, string][]) : []);
  return (
    <tr>
      <th scope="row" className="n">{n + 1}</th>
      {columns.map((c, k) => {
        const fault = wrong.get(String(k));
        const about = {
          "data-cell": `${n}:${k}`, "aria-label": `${c.label}, row ${n + 1}`,
          ...(fault && { "aria-invalid": true as const, "aria-describedby": `${id}-${n}-${k}` }),
        };
        const options = c.widget === "tick" ? ["yes", "no"] : c.options?.map(asText);
        return (
          <td key={c.name}>
            {options
              ? (
                <select className="input" value={cells[k]} onChange={(e) => act.current.edit(n, k, e.target.value)} onPaste={(e) => act.current.paste(e, n, k)} {...about}>
                  <option value="" />{options.map((o) => <option key={o} value={o}>{spoken(o)}</option>)}
                  {cells[k] && !options.includes(cells[k]) && <option value={cells[k]}>{cells[k]}</option>}
                </select>
              )
              : (
                <input
                  className={c.widget === "number" ? "input n" : "input"} inputMode={c.widget === "number" ? "decimal" : undefined} autoComplete="off"
                  placeholder={c.widget === "date" ? "2026-01-31" : undefined} size={sizeOf(c)} value={cells[k]}
                  onChange={(e) => act.current.edit(n, k, e.target.value, isBrought(e))} onPaste={(e) => act.current.paste(e, n, k)} onKeyDown={(e) => act.current.keys(e, n, k)} {...about}
                />
              )}
            {fault && <span className="fault" id={`${id}-${n}-${k}`}>{fault}</span>}
          </td>
        );
      })}
      <td><button type="button" className="button bare small" onClick={() => act.current.remove(n)}><Icon name="cross" label={`Take row ${n + 1} away`} /></button></td>
    </tr>
  );
});

const sizeOf = (c: Field) => (c.widget === "long" || c.widget === "lines" ? 32 : c.name === "name" ? 20 : 10);
