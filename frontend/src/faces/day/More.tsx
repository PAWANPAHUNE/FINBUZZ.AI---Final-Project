import css from "./face.module.css";
import type { DayView } from "./read";

/** Behind one press: the night, the sectors, the dates, every story and what is missing. */
export function More({ view }: { view: DayView }) {
  const { session, sectors, night, dates, stories, changed, first, gaps, looks } = view;
  return (
    <details className={css.more}>
      <summary>The whole briefing</summary>
      <div className={css.notes}>
        <p>
          {session ? `On ${session.day} the Nifty 50 ${session.words}.` : "How the market ended is not known."}
          {sectors && ` ${sectors.best} held best (${sectors.bestMove}), ${sectors.worst} was weakest (${sectors.worstMove}).`}
          {night.length > 0 && ` In the night: ${night.map((n) => `${n.name} ${n.words}`).join(", ")}.`}
        </p>
        {changed.length > 0 && <p>{changed.map((c) => `${c.what}: from ${c.before} to ${c.now}`).join(". ")}.</p>}
        {first && <p>This is the first briefing, so it cannot say yet what is new since the last.</p>}
        {dates && (
          <p>
            {dates.ahead.length > 0 ? `Dates ahead: ${dates.ahead.map((d) => `${d.day}, ${d.who}, ${d.what}`).join("; ")}.`
              : `No date of your ${dates.shares} shares is known${dates.until && ` until ${dates.until}`}. The calendar does not hold every day.`}
          </p>
        )}
        {looks.filter((l) => l.go).map((l) => <p key={l.what}>{l.what}. {l.why}</p>)}
        {gaps.length > 0 && <p>Missing or old: {gaps.join(", ")}.</p>}
      </div>
      {stories.length > 0 && (
        <ul className={css.stories}>
          {[...stories].reverse().map((s) => (
            <li key={s.link}><a href={s.link} target="_blank" rel="noreferrer">{s.headline}</a><span>{s.share}, {s.when}. {s.kind === "other" ? "" : `Kind: ${s.kind}. `}Tone: {s.tone}.</span></li>
          ))}
        </ul>
      )}
      {stories.length > 0 && <p className={css.sub}>Kind and tone come from fixed lists of words, not from a model. Read the story before you rely on them.</p>}
    </details>
  );
}
