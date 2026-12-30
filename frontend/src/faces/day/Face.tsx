import { useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import type { FaceProps } from "../types";
import { useMetal, useWidth } from "../sectors/useMetal";
import css from "./face.module.css";
import { dayScene } from "./layout";
import { More } from "./More";
import { readDay, verdict, type DayView, type Look } from "./read";

const place = (v: Record<string, number>) => Object.fromEntries(Object.entries(v).map(([k, n]) => [k, `${n}px`])) as CSSProperties;

export function Face({ answer, more, still, onOpen }: FaceProps) {
  const view = useMemo(() => readDay(answer, more), [answer, more]);
  const [touched, setTouched] = useState("");
  const main = view.looks[0], chosen = view.stories.find((s) => s.link === (touched || main?.link));
  // A story that is touched on the line takes the place of the one worth a look.
  const look: Look | undefined = touched && chosen ? { what: chosen.headline, why: "", link: chosen.link, act: "Read the story" } : main;
  const next = view.looks.find((l) => l.go);
  return (
    <section className={css.room} data-way={view.session?.way ?? 0} aria-label="Your day">
      <h2 className={css.verdict}>{verdict(view)}</h2>
      <Line view={view} still={still} chosen={chosen?.link ?? ""} touch={setTouched} />
      <ol className={css.beats}>
        <Beat name="What changed">{changedWords(view)}</Beat>
        <Beat name="What it means for you">{meansWords(view)}</Beat>
        <Beat name="Worth a look">
          {look ? (
            <>
              <p className={css.told} data-touched={touched ? true : undefined} aria-live="polite">{look.link ? `“${look.what}”` : look.what}</p>
              <p className={css.acts}>
                {look.link ? <a className={css.main} href={look.link} target="_blank" rel="noreferrer">{look.act}</a>
                  : <button type="button" className={css.main} onClick={() => onOpen?.({ kind: "service", id: look.go! })}>{look.act}</button>}
                {next && next !== look && <button type="button" className={css.second} onClick={() => onOpen?.({ kind: "service", id: next.go! })}>{next.act}</button>}
              </p>
            </>
          ) : <p>Nothing stands out.</p>}
        </Beat>
      </ol>
      <More view={view} />
    </section>
  );
}

function changedWords({ session, width, changed }: DayView): ReactNode {
  if (changed[0]) return <p>{changed[0].what}: from {changed[0].before} to {changed[0].now}.</p>;
  if (width) return <p><b>{width.fell}</b> shares fell, <b>{width.rose}</b> rose.</p>;
  return <p>{session ? `The Nifty 50 ${session.words}.` : "How the market ended is not known."}</p>;
}

function meansWords({ money, stories, dates }: DayView): ReactNode {
  if (money.length === 1) return <p className={css.own}>You {money[0]!.words}.</p>;
  if (money.length) return money.map((m) => <p key={m.name} className={css.own}>{m.name} {m.words}.</p>);
  const mine = stories.filter((s) => s.own), all = mine.length ? mine : stories, names = [...new Set(all.map((s) => s.share))];
  if (all.length) return <p><span className={css.own}>{names.slice(0, 2).join(" and ")}{names.length > 2 && ` and ${names.length - 2} more`}</span>, {mine.length ? "which you own" : "one of your ideas"}, {all.length > 1 ? `has ${all.length} new stories` : "has a new story"}.</p>;
  if (dates?.ahead[0]) return <p><span className={css.own}>{dates.ahead[0].who}</span> has a date on {dates.ahead[0].day}.</p>;
  return <p>No news on what you own was found.</p>;
}

const Beat = ({ name, children }: { name: string; children: ReactNode }) => <li><h3>{name}</h3>{children}</li>;

function Line({ view, still, chosen, touch }: { view: DayView; still?: boolean; chosen: string; touch: (link: string) => void }) {
  const stage = useRef<HTMLDivElement>(null), canvas = useRef<HTMLCanvasElement>(null);
  const width = useWidth(stage);
  const s = useMemo(() => dayScene(view, width || 1100, chosen), [view, width, chosen]);
  const plain = useMetal(canvas, { width, height: s.height }, width ? s.shapes : [], { still, soft: [7, 3] });
  return (
    <div ref={stage} className={css.stage} style={{ height: s.height }} data-plain={plain || undefined}>
      <span className={css.mould} style={place({ left: s.opening.x, top: s.opening.y, width: s.opening.r * 2, height: s.opening.r * 2 })} />
      <canvas ref={canvas} className={css.metal} aria-hidden="true" />
      <p className={css.session} style={{ ...place({ left: s.session.x, top: s.session.y, width: s.session.long }), rotate: `${s.session.tilt}rad`, "--fit": s.session.fit } as CSSProperties}>
        {view.session ? <>Nifty 50 <b>{view.session.move}</b></> : "not known"}
      </p>
      {s.clock.map((c, i) => <p key={i} className={css.clock} style={place({ left: c.x, top: c.y })}>{i ? "15:30" : "09:15"}</p>)}
      {view.session && <p className={css.date} style={place({ left: s.session.x, top: Math.max(s.clock[0]!.y, s.clock[1]!.y) })}>{view.session.day}</p>}
      <p className={css.next} style={place({ left: s.opening.x, top: s.opening.y + s.opening.r })}>{view.closed ? "Closed today" : "Next opening"}</p>
      {s.beads.map(({ story, x, y }) => (
        <button key={story.link} type="button" className={css.bead} aria-pressed={story.link === chosen} aria-label={`${story.when}, ${story.share}: ${story.headline}`} title={story.when}
          style={place({ left: x, top: y })} onPointerEnter={(e) => e.pointerType === "mouse" && touch(story.link)} onFocus={() => touch(story.link)} onClick={() => touch(story.link)} />
      ))}
      {!s.narrow && s.beads.length > 0 && <p className={css.since} style={place({ left: s.beads[0]!.x - 12, top: s.beads[0]!.y })}>News on your shares since the close</p>}
    </div>
  );
}
