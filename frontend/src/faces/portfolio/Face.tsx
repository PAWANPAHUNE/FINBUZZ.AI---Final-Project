import { useState, type CSSProperties } from "react";
import { Main } from "../../metal/Main";
import { Asset, isAsset } from "../../lib/Asset";
import { Under } from "../../metal/Under";
import { SilverHere } from "../../run/Silver";
import type { FaceProps } from "../types";
import s from "./face.module.css";
import { readBook, verdictOf, type Fall, type Holding } from "./read";

const vars = (v: Record<string, number>) => v as CSSProperties;

/** What you own as one body of gold. Press a year and see what that fall would leave of it. */
export function Face({ answer, more, names, still, onOpen, onTry }: FaceProps) {
  const book = readBook(answer, more, names);
  const [year, setYear] = useState("");
  const [picked, setPicked] = useState("");
  if (!book.holdings.length) return <section className={s.face}><h2 className={s.verdict}>This answer lists no holdings, so nothing can be drawn.</h2></section>;

  const fall = book.falls.find((f) => f.year === year) ?? null;
  const chosen = book.holdings.find((h) => h.symbol === picked) ?? book.holdings.find((h) => h.over) ?? book.holdings[0]!;
  const most = Math.max(...book.holdings.map((h) => h.share), book.mark?.at ?? 0) * 1.12;
  const turn = (to: string) => { setYear(to); onTry?.({ fall: to }); };

  return (
    <section className={s.face} data-still={still || undefined} data-bad={fall ? true : undefined} data-fits>
      <header className={s.head}>
        <div className={s.says} aria-live="polite">
          <h2 className={s.verdict}>{verdictOf(book, fall)}</h2>
          <p className={s.big} data-loss={fall ? true : undefined}>{fall ? fall.lossText : book.totalText}</p>
          {!fall && book.whyNoTotal && <p className={s.quiet}>{book.whyNoTotal}</p>}
          {!fall && book.totalText && <p className={s.quiet}>Value with cash, at prices of {book.pricesOf}</p>}
        </div>
        {book.worst && !fall && <Main onClick={() => turn(book.worst!.year)}>What if {book.worst.year} came back?</Main>}
        {fall && (
          <div className={s.years} role="group" aria-label="Which fall of the past">
            <button type="button" aria-pressed={false} onClick={() => turn("")}>Today</button>
            {book.falls.map((f) => <button key={f.name} type="button" aria-pressed={f === fall} aria-label={f.name} onClick={() => turn(f.year)}>{f.year}</button>)}
          </div>
        )}
      </header>
      <SilverHere />

      <div className={s.stage} data-picture data-own={book.mark?.own || undefined} style={vars({ "--count": book.holdings.length, "--mark": book.mark ? book.mark.at / most : -1 })}>
      <Under soft={7} />
      {book.mark && !fall && <p className={s.rule}>{book.mark.own ? "your limit" : "usual mark"} {book.mark.text}</p>}
      <ol className={s.body}>
        {book.holdings.map((h, i) => <Column key={h.symbol} h={h} height={h.share / most} at={i} chosen={h === chosen} fall={fall} marked={book.mark !== null} pick={() => setPicked(h.symbol)} />)}
      </ol>
      </div>

      <p className={s.detail}>
        <b>{chosen.name}</b>
        {isAsset(chosen.kind) && <Asset kind={chosen.kind} />}
        <span className={s.yours}>{chosen.valueText}</span>
        {fall ? <span>{fall.each.get(chosen.symbol)?.text ?? "not known"} in that fall{fall.each.get(chosen.symbol)?.standIn && ", by an index"}</span>
          : chosen.gainText && <span data-direction={chosen.gainDirection}>{chosen.gainText} {chosen.gainDirection < 0 ? "loss" : "gain"} on paper</span>}
        <button type="button" onClick={() => onOpen?.({ kind: "share", id: chosen.symbol })}>Look at this share</button>
      </p>
      {fall?.partial && <p className={s.quiet}>Some shares did not exist then. An index stands in for them.</p>}
    </section>
  );
}

function Column({ h, height, at, chosen, fall, marked, pick }:
  { h: Holding; height: number; at: number; chosen: boolean; fall: Fall | null; marked: boolean; pick: () => void }) {
  const hit = fall?.each.get(h.symbol), lost = hit && hit.keep < 1;
  const over = h.over && marked && !fall;
  return (
    <li className={s.cell}>
      <button type="button" className={s.column} aria-pressed={chosen} onClick={pick} onPointerEnter={pick} onFocus={pick}
        data-over={over || undefined} data-lost={lost ? true : undefined}
        style={vars({ "--h": height, "--left": height * (hit?.keep ?? 1), "--at": at })}>
        <span className={s.track}>
          {lost && <span className={s.ghost} />}
          <span className={s.gold} data-metal data-corner="64" data-lift={chosen ? 0.3 : 0} />
          {/* What is over the mark swells over its sides and runs down below it: one body with the column. */}
          {over && <span className={s.over}><i data-metal data-corner="14" /><i data-metal /><i data-metal /><i data-metal /></span>}
          <span className={s.foot} data-metal data-corner="9" />
          {marked && <span className={s.line} />}
          {fall && <span className={s.lost} data-up={hit && !lost ? true : undefined}>{hit ? hit.short : "?"}</span>}
        </span>
        <span className={s.label}>
          <span className={s.name}>{h.name}</span>
          <span className={s.share}>{h.shareShort}</span>
          <span className="sr"> of your money{h.over ? ", over the mark" : ""}{fall ? `, ${hit?.text ?? "not known"} in that fall` : ""}</span>
        </span>
      </button>
    </li>
  );
}
