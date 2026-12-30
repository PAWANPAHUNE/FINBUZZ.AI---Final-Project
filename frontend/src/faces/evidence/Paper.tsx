import { useLayoutEffect, useRef } from "react";
import type { Item, Sheet } from "./read";
import css from "./face.module.css";

/** The page as paper. Only what was read of it is printed. What the figure rests on is marked, and the
 *  sheet lies so that the mark is in sight. */
export function Paper({ item, sheet, still, turning }: { item: Item; sheet: Sheet; still: boolean; turning?: boolean | undefined }) {
  const paper = useRef<HTMLElement>(null), empty = !sheet.lines.length && !sheet.tables.length;
  const mark = `${sheet.lit.join()} ${sheet.lines.findIndex((l) => l.lit)} ${sheet.tables.length}`;
  useLayoutEffect(() => {
    const box = paper.current, lit = box?.querySelector("mark");
    if (!box || !lit) return;
    const to = box.scrollTop + lit.getBoundingClientRect().top - box.getBoundingClientRect().top - box.clientHeight * 0.42;
    box.scrollTo?.({ top: to, behavior: still ? "instant" : "smooth" });
  }, [mark, still]);
  return (
    <div className={css.sheets}>
      <article ref={paper} className={`${css.paper} ${still ? "" : css.arrive}`} data-paper tabIndex={0} aria-label={[item.title, item.page && `page ${item.page}`].filter(Boolean).join(", ")}>
        {item.said === null && item.lines.length > 0 && <Unread long={2} />}
        {empty && <p className={css.blank}>{turning ? "Turning to the page" : item.page ? "This page could not be read." : "No place in the file belongs to this."}</p>}
        {sheet.lines.map((l, n) => (l.heading ? <h3 key={n}>{l.text}</h3> : <p key={n}>{l.lit ? <mark>{l.text}</mark> : l.text}</p>))}
        {sheet.tables.map((t) => (
          <table key={t.id}>
            <tbody>
              {t.rows.map((r) => (
                <tr key={r.row}>
                  {r.cells.map((cell, i) => <td key={i}>{sheet.lit.includes(`${t.id}.${r.row}.${i + 1}`) ? <mark>{cell}</mark> : cell}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        ))}
        {item.said === null && item.lines.length > 0 && <Unread long={3} />}
      </article>
      <p className={css.foot}>{item.said === null && item.lines.length > 0 && <span>{item.title}</span>}{sheet.madeUp && <span>An invented report, to try this</span>}</p>
    </div>
  );
}

/** Grey strokes for the lines of the page that are not in the answer. */
const Unread = ({ long }: { long: number }) => <div className={css.unread} aria-hidden="true">{Array.from({ length: long }, (_, n) => <i key={n} />)}</div>;
