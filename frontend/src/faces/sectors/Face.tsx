import { useMemo, useRef, useState, type CSSProperties } from "react";
import { useHigh } from "../high";
import { Top } from "../portfolio/Top";
import room from "../room.module.css";
import type { FaceProps } from "../types";
import css from "./face.module.css";
import { sceneOf } from "./layout";
import { moved, readSectors, saysOf, SPANS, WORDS, type Span } from "./read";
import { useMetal, useWidth } from "./useMetal";

/** The market is one body of quicksilver. What beats it is thrown out of it, what stays behind drips
 *  off. `start`: the sector that is pressed at first. `onSpan`: what the person looks at now. */
export function Face({ answer, more, still, start = "", onSpan }: FaceProps & { start?: string; onSpan?: (span: Span) => void }) {
  const view = useMemo(() => readSectors(answer, more), [answer, more]);
  const [span, setSpan] = useState<Span>("3 months");
  const [picked, setPicked] = useState(start), [over, setOver] = useState("");
  const stage = useRef<HTMLDivElement>(null), canvas = useRef<HTMLCanvasElement>(null);
  const width = useWidth(stage), high = useHigh(548, 236, 440);
  const touched = over || picked;

  const main = span === "3 months", { first, last } = main ? { first: view.leads, last: view.behind } : view.ends[span];
  const coming = main ? view.coming : [];
  const roles = new Map([...coming.map((n) => [n, "Turning up"] as const), [last, "Falls behind"] as const, [first, "Leads"] as const]);
  const scene = useMemo(() => sceneOf(view.sectors, span, width || 1100, { big: [first, last, ...coming], coming, chosen: touched }, high),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [view, span, width, touched, high]);
  const plain = useMetal(canvas, { width, height: scene.height }, width ? scene.shapes : [], { still, soft: scene.upright ? [4, 5] : [8, 5] });

  if (!view.sectors.length) return <section className={room.room} aria-label="Sectors"><Top verdict="There are no moves of the sectors in this answer." /></section>;
  const known = view.sectors.some((s) => s.name === picked) ? picked : "";

  return (
    <section className={room.room} aria-label="The sectors against the Nifty 50">
      <Top {...saysOf(view, span, known)}>
        <fieldset className={css.spans}>
          <legend>Moves over</legend>
          {SPANS.map((s) => <label key={s}><input type="radio" name="sector-span" checked={s === span} onChange={() => { setSpan(s); onSpan?.(s); }} /><span>{s}</span></label>)}
        </fieldset>
      </Top>

      <div ref={stage} className={css.stage} data-way={scene.upright ? "upright" : "lying"} data-plain={plain || undefined}
        style={{ height: scene.height, "--level": `${scene.level}px`, "--end": `${scene.end}px`, "--lane": `${scene.lane}px` } as CSSProperties}>
        <canvas ref={canvas} className={css.metal} aria-hidden="true" />
        <p className={css.market}>Nifty 50<b>{view.nifty[span].shown}</b></p>
        <ol className={css.lanes} onPointerLeave={() => setOver("")}>
          {scene.spots.map(({ name, sector, at, x, y, r, way }) => {
            const role = roles.get(name), on = name === touched;
            return (
              <li key={name}>
                <button type="button" className={css.lane} data-way={way ?? "none"} data-role={role ? true : undefined} data-on={on || undefined} aria-pressed={name === known}
                  style={{ "--at": `${at}px`, "--x": `${x}px`, "--y": `${y}px`, "--r": `${r}px` } as CSSProperties}
                  onPointerEnter={(e) => e.pointerType === "mouse" && setOver(name)} onClick={() => setPicked(name === picked ? "" : name)}>
                  <span className={css.drop} />
                  <span className={css.label} data-high={coming.includes(name) || undefined}>{on && <b>{sector.spans[span].shown}</b>}<span>{name}</span></span>
                  {role && <span className={css.role}>{role}</span>}
                  <span className="sr">, {moved(sector.spans[span].value)} over {WORDS[span]}</span>
                </button>
              </li>
            );
          })}
        </ol>
      </div>
    </section>
  );
}
