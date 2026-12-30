import shared from "../capability/capability.module.css";
import styles from "./run.module.css";
import { type Said, saidOf } from "./said";

/** Every value by its name, exactly as it is kept. Text, never a link or a tag. What holds more
 *  values gets the whole width: somebody reads all of it before a yes. */
export function Values({ given }: { given: Record<string, unknown> }) {
  return <List said={saidOf(given)} />;
}

function List({ said }: { said: Said[] }) {
  return (
    <dl className={shared.given}>
      {said.map((one) => <div key={one.name} className={"inside" in one || "columns" in one ? styles.wide : undefined}><dt>{one.name}</dt><dd><One said={one} /></dd></div>)}
    </dl>
  );
}

/** Signs in a cell from which on it may not be squeezed. */
const LONG = 30;

function One({ said }: { said: Said }) {
  if ("inside" in said) return <List said={said.inside} />;
  if ("lines" in said) return <ul className="plain">{said.lines.map((l, n) => <li key={n}>{l}</li>)}</ul>;
  if ("columns" in said) {
    // One row reads better as names and values.
    if (said.rows.length === 1) return <List said={said.columns.map((name, n) => ({ name, text: said.rows[0]![n]! }))} />;
    return (
      <>
        <p className="small quiet">{said.rows.length} rows, {said.columns.length} columns</p>
        <div className="t-wrap" tabIndex={0} role="region" aria-label={said.name}>
          <table className="t">
            <thead><tr>{said.columns.map((c) => <th scope="col" key={c}>{c}</th>)}</tr></thead>
            <tbody>{said.rows.map((r, n) => <tr key={n}>{r.map((v, k) => <td key={k} className={v.length > LONG ? styles.long : undefined}>{v || <span className="unknown">not given</span>}</td>)}</tr>)}</tbody>
          </table>
        </div>
      </>
    );
  }
  return said.text ? <>{said.text}</> : <span className="unknown">not given</span>;
}
