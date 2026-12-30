import { useId, type ReactNode } from "react";
import { Link } from "react-router";
import type { Known, Table, Value } from "../api/types";
import { Cell } from "../capability/Cell";
import { isNumber, isNumeric } from "../capability/words";
import { figure } from "../lib/figures";
import styles from "./workspaces.module.css";

const SYMBOL = /^[A-Z0-9][A-Z0-9&.^=_-]{0,39}$/;
const NAMED = ["Symbol", "Share", "Security", "Strongest mover", "Who", "For", "Holdings"];
const DAY = /^\d{4}-\d{2}-\d{2}/;
const TEXT = 14, LONG = 40;

/** The way to the workspace of a share. */
export const shareAt = (symbol: string, market = "IN") => `/app/research/share/${encodeURIComponent(symbol)}${market === "IN" ? "" : `?market=${market}`}`;

/** Coins, currencies and foreign indices have no workspace: there the symbol is only a word. */
export function Share({ symbol, market = "IN" }: { symbol: string; market?: string }) {
  if (market !== "IN" && market !== "US") return <>{symbol}</>;
  return <Link to={shareAt(symbol, market)} viewTransition>{symbol}</Link>;
}

/** The first rows and the chosen columns of a table, for a look. To sort and to search there is the
 *  full answer. */
export function Glance({ table, title = table.title, only, most = Infinity, known = "ok", market = "IN" }: {
  table: Table; title?: string; only?: string[] | undefined; most?: number | undefined; known?: Known; market?: string;
}) {
  const more = useId();
  const all = table.columns.map((name, n) => ({ name, n }));
  // A headline carries its own link, so the address needs no column.
  const story = table.columns.includes("Headline") ? table.columns.indexOf("Story") : -1;
  const wanted = only ? only.flatMap((name) => all.filter((c) => c.name === name)) : all.filter((c) => c.n !== story);
  const columns = wanted.map((c) => ({
    ...c, unit: table.units[c.n] ?? "", numeric: isNumeric(table, c.n),
    letters: Math.max(...table.rows.map((r) => (isNumber(r[c.n]) ? 0 : String(r[c.n] ?? "").length)), 0),
    day: table.rows.some((r) => DAY.test(String(r[c.n] ?? ""))),
  }));
  const inMarket = table.columns.indexOf("Market");
  const rows = table.rows.slice(0, most);
  const cell = (row: Value[], c: (typeof columns)[number]): ReactNode => {
    const value = row[c.n];
    const at = inMarket < 0 ? market : String(row[inMarket]);
    if (NAMED.includes(c.name) && !c.numeric && typeof value === "string" && value) {
      return value.split(", ").map((one, n) => <span key={n}>{n > 0 && ", "}{SYMBOL.test(one) && !DAY.test(one) ? <Share symbol={one} market={at} /> : figure(one)}</span>);
    }
    const address = story >= 0 && c.name === "Headline" ? row[story] : undefined;
    if (typeof address === "string" && address.startsWith("https://")) return <a href={address} target="_blank" rel="noreferrer noopener">{figure(value)}</a>;
    return <Cell value={value} name={c.name} unit={c.unit} market={at} />;
  };
  return (
    <div className={styles.glance}>
      <div className="t-wrap" tabIndex={0} role="region" aria-label={title}>
        <table className="t" aria-label={title} aria-describedby={rows.length < table.rows.length ? more : undefined}>
          <thead><tr>{columns.map((c) => <th scope="col" key={c.n} className={c.numeric ? "n" : undefined}>{c.name}</th>)}</tr></thead>
          <tbody>
            {rows.map((r, k) => (
              <tr key={k}>
                {columns.map((c, n) => {
                  const looks = [c.numeric && "n", c.letters > LONG ? styles.long : c.day ? styles.day : c.letters > TEXT && n > 0 && styles.text].filter(Boolean).join(" ") || undefined;
                  const shown = known !== "ok" && isNumber(r[c.n]) ? <span className={known}>{cell(r, c)}</span> : cell(r, c);
                  return n === 0 && !c.numeric ? <th scope="row" key={c.n} className={looks}>{shown}</th> : <td key={c.n} className={looks}>{shown}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length < table.rows.length && <p className="small quiet" id={more}>{figure(rows.length)} of {figure(table.rows.length)}. The full answer has all.</p>}
    </div>
  );
}
