import { useEffect, useRef, type ReactNode } from "react";
import { moment as dayAndTime } from "../lib/figures";
import { Icon, type IconName } from "../lib/Icon";
import type { Story } from "./harness";
import { clockText, speedName, speedsFor, type Playing } from "./play";
import { rootOf, timedOf, type Stage, type StageName } from "./scene";
import { took } from "./story";
import styles from "./track.module.css";

const SIGN: Record<Stage["state"], IconName | null> = { ahead: null, now: null, past: "check", none: null, failed: "cross" };

/** The six stages. Each opens what lies behind it. */
export function Stages({ stages, open, onOpen, at, brief = false }: { stages: Stage[]; open: StageName | null; onOpen: (stage: StageName) => void; at: string; brief?: boolean }) {
  return (
    <ol className={styles.stages} data-brief={brief || undefined} style={{ "--stages": stages.length }}>
      {stages.map((s) => (
        <li key={s.id} data-state={s.state} data-stage={s.id} aria-current={s.state === "now" ? "step" : undefined}>
          <button type="button" aria-expanded={open === s.id} aria-controls={at} onClick={() => onOpen(s.id)}>
            <b>{SIGN[s.state] && <Icon name={SIGN[s.state]!} />}{s.name}</b><span className={brief ? "sr" : undefined}>{s.fact}</span>
          </button>
        </li>
      ))}
    </ol>
  );
}

/** The time of a run that is over: each call of a model as a bar, each tool as a point, and the
 *  place in it that is shown. Always marked as a replay, with its day. */
export function Time({ story, play, long, brief = false }: { story: Story; play: Playing; long: number; brief?: boolean }) {
  const range = useRef<HTMLInputElement>(null), clock = useRef<HTMLSpanElement>(null);
  const { time, runs, over } = play, speeds = speedsFor(long);
  useEffect(() => {
    const put = () => {
      const at = time();
      if (!range.current || !clock.current) return;
      range.current.value = String(Math.round(at));
      range.current.style.setProperty("--at", `${(at / long) * 100}%`);
      const text = clockText(at, long);
      if (clock.current.textContent !== text) clock.current.textContent = text;
      range.current.setAttribute("aria-valuetext", `${text} of ${clockText(long, long)}`);
    };
    put();
    if (!runs) return;
    let frame = requestAnimationFrame(function step() { put(); frame = requestAnimationFrame(step); });
    return () => cancelAnimationFrame(frame);
  }, [time, runs, play.moment, play.jumps, long]);
  if (!speeds.length || !story.work.some((t) => t.at && t.state === "done")) {
    return <p className="quiet">{dayAndTime(story.run.created_at)}{long > 0 && !speeds.length ? `. It took ${took(long)}, too quick to play again.` : ""}</p>;
  }
  const root = rootOf(story);
  return (
    <div className={styles.time} data-brief={brief || undefined}>
      <button type="button" className={`button second ${styles.play}`} onClick={play.toggle}><Sign is={runs ? "stop" : over ? "again" : "go"} /><span className="sr">{runs ? "Hold the replay" : over ? "Watch it again" : "Go on"}</span></button>
      <div className={styles.line}>
        <div className={styles.marks} aria-hidden="true">
          {timedOf(story).filter((t) => t.turn !== root).map(({ turn, begin, end }) => (
            <i key={turn.id} data-kind={turn.kind === "model" ? "model" : "tool"} data-state={turn.state} style={{ left: `${(begin / long) * 100}%`, width: turn.kind === "model" ? `${((end - begin) / long) * 100}%` : undefined }} />
          ))}
        </div>
        <input ref={range} type="range" className={`slide ${styles.range}`} min={0} max={long} step={Math.max(1, Math.round(long / 200))} defaultValue={long} aria-label="The time in the replay" onChange={(e) => play.seek(Number(e.target.value))} />
      </div>
      <span className={styles.clock}><span ref={clock}>{clockText(long, long)}</span> of {clockText(long, long)}</span>
      <div className={styles.foot}>
      <p>Replay of {dayAndTime(story.run.created_at)}{!over && <span className="sr">, {took(long)} in all</span>}</p>
      {!brief && (
        <div className="either" role="group" aria-label="The speed of the replay">
          {speeds.map((s) => <button key={s} type="button" aria-pressed={play.speed === s} onClick={() => play.pace(s)}>{speedName(s)}</button>)}
        </div>
      )}
      </div>
    </div>
  );
}

const Sign = ({ is }: { is: "go" | "stop" | "again" }) => (
  <svg className="icon" viewBox="0 0 20 20" aria-hidden="true" fill={is === "again" ? "none" : "currentColor"} stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round">
    {is === "go" ? <path d="M6.5 4.2v11.6L15.6 10z" /> : is === "stop" ? <path d="M6 4.5h2.2v11H6zM11.8 4.5H14v11h-2.2z" /> : <><path d="M15.6 7.4A6.4 6.4 0 1 0 16.4 10" /><path d="M16 3.6v4h-4" /></>}
  </svg>
);

/** While it works: what stands beside the stages, such as the way to stop it. */
export const Live = ({ children }: { children: ReactNode }) => <div className={styles.live}>{children}</div>;
