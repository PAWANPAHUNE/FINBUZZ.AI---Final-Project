import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Answer } from "../../api/types";
import { Top } from "../portfolio/Top";
import room from "../room.module.css";
import type { FaceProps } from "../types";
import { Paper } from "./Paper";
import { readEvidence, sheetOf, type Evidence, type Item } from "./read";
import { Thread } from "./Thread";
import css from "./face.module.css";

const MOST = 5;

/** What was said at the left, the page it is about at the right, and a thread from the figure to the
 *  cell it stands in. Press another figure, and the page turns to its cell. */
export function Face({ answer, more, still = false, onPage, turning }: FaceProps & { onPage?: (page: string | null) => void; turning?: boolean }) {
  const view = readEvidence(answer), [picked, setPicked] = useState<number | null>(null);
  const at = Math.min(picked ?? view.start, view.items.length - 1), item = view.items[at], desk = useRef<HTMLDivElement>(null);
  const page = item?.page ?? null;
  useEffect(() => { onPage?.(page); }, [page]);
  if (!item) return <section className={room.room} aria-label="Ask a document"><Top verdict={answer.headline ?? "Nothing in it could be looked up."} /></section>;
  const sheet = sheetOf(item, more?.["files.read"] as Answer | undefined);

  return (
    <section className={room.room} aria-label="Ask a document">
      <Top figure={item.figure} under={item.under} verdict={item.verdict} />
      <div className={css.desk} ref={desk}>
        {view.kind === "filing" ? <Places view={view} at={at} onPick={setPicked} /> : <Said view={view} at={at} onPick={setPicked} />}
        <Paper key={`${item.title} ${page}`} item={item} sheet={sheet} still={still} turning={turning} />
        <Thread desk={desk} on={`${at} ${page} ${sheet.lit.join()} ${sheet.lines.length} ${sheet.tables.length}`} still={still} />
      </div>
      {view.warn && <p className={css.warn}>{view.warn}</p>}
    </section>
  );
}

interface Pick { view: Evidence; at: number; onPick: (i: number) => void }
const spoken: Record<Item["state"], string> = { wrong: ", differs from your file", proven: ", as in your file", open: ", not checked", found: "", near: ", only near in meaning" };

/** The text, with each figure as a word to press. A long answer shows its first sentences. */
function Said({ view, at, onPick }: Pick) {
  const [all, setAll] = useState(false), pieces: ReactNode[] = [];
  let long = 0, cut = false;
  for (const [n, w] of view.words.entries()) {
    if (cut) break;
    long += w.text.length;
    if (w.item === null) {
      const end = !all && long > 120 ? /[.!?](?=\s)/.exec(w.text) : null;
      pieces.push(end ? w.text.slice(0, end.index + 1) : w.text);
      cut = !!end;
    } else {
      const i = w.item, { state } = view.items[i]!;
      pieces.push(<button key={n} type="button" data-state={state} data-thread={i === at || undefined} aria-pressed={i === at} aria-label={`${w.text}${spoken[state]}`} onClick={() => onPick(i)}>{w.text}</button>);
    }
  }
  return <div className={css.said} data-mine={view.kind === "text" || undefined}><p>{pieces}</p>{cut && <button type="button" className={css.all} onClick={() => setAll(true)}>Read on</button>}</div>;
}

/** The pages on which something was found, the closest first. */
function Places({ view, at, onPick }: Pick) {
  return (
    <ol className={css.places}>
      {view.items.slice(0, MOST).map((item, i) => (
        <li key={i}><button type="button" data-thread={i === at || undefined} aria-pressed={i === at} aria-label={`${item.figure}${spoken[item.state]}`} onClick={() => onPick(i)}>
          <b>{item.figure}</b><span>{item.section && item.title === view.items[0]!.title ? item.section : item.title}</span>
        </button></li>
      ))}
    </ol>
  );
}
