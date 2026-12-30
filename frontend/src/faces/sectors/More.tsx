import css from "./face.module.css";
import { SPANS, type SectorsView } from "./read";

const list = (names: string[]) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);

/** Every move of every sector, and what the picture cannot say of itself. */
export function More({ view }: { view: SectorsView }) {
  const rows = [{ name: "Nifty 50", spans: view.nifty }, ...view.sectors];
  return (
    <div className={css.sums}>
      <p>
        The way from the body shows how far a sector is from the Nifty 50; each time has a scale of its own.
        Turning up means: behind the Nifty 50 over three months, ahead of it over the last month and week. Its price may still be falling.
        {view.unranked.length > 0 && ` ${list(view.unranked)} is missing: three months of its prices are not there.`}
      </p>
      <table>
        <thead><tr><th scope="col">Up to {view.day}</th>{SPANS.map((s) => <th key={s} scope="col">{s}</th>)}</tr></thead>
        <tbody>{rows.map((r) => <tr key={r.name}><th scope="row">{r.name}</th>{SPANS.map((s) => <td key={s}>{r.spans[s].shown}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}
