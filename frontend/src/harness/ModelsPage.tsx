import { useQuery } from "@tanstack/react-query";
import { useRef, useState, type CSSProperties } from "react";
import { api } from "../api/client";
import type { Models } from "../api/types";
import { Failed, Loading } from "../lib/States";
import { useRoom } from "../lib/useRoom";
import { Behind, Warn } from "../page/Feature";
import { Page } from "../page/Page";
import { LimitsLeft, WhoDoesWhat } from "../workspaces/SettingsParts";
import { leftOf, modelName, workOf } from "./models";
import { pathOf, wayOf } from "./place";
import styles from "./places.module.css";
import { Vessel } from "./Vessel";

/** Which model does which work, and how much of each is left: one picture. */
export function ModelsPage() {
  const { data, error, refetch } = useQuery({ queryKey: ["models"], queryFn: api.models });
  return (
    <Page question="Who does the thinking?" title="Models" close says={data && saysOf(data)}>
      {error ? <Failed error={error} again={() => void refetch()} /> : !data ? <Loading what="Reading the models" /> : <WorkMap models={data} />}
      {data && !data.worker_alive && <Warn>The background worker does not run. Nothing new is worked out until it does.</Warn>}
      <Behind parts={[
        { name: "Exams, and who steps in", show: () => <WhoDoesWhat /> },
        { name: "What is left, and the last seven days", show: () => <LimitsLeft /> },
      ]} />
    </Page>
  );
}

function saysOf({ classes, limits }: Models): string {
  if (limits.length && limits.every((m) => m.off)) return "None can be asked on this computer just now.";
  const free = new Set(limits.filter((m) => m.basis === "free").map((m) => m.model)), firsts = classes.map((c) => c.models[0]?.id ?? "");
  const daily = firsts.filter((m) => free.has(m)).length;
  if (daily && daily < firsts.length) return "Free models do the daily work, Claude the hard thinking.";
  return daily ? "Free models do all of it." : "Claude does all of it.";
}

const ROW = 56, NARROW = 700, foot = () => 100;

function WorkMap({ models }: { models: Models }) {
  const holder = useRef<HTMLDivElement>(null), { width, tall } = useRoom(holder, foot), [near, setNear] = useState(-1);
  const wide = width >= NARROW, { classes, limits } = models;
  const height = Math.max(classes.length * ROW, Math.min(tall, 460)), r = wide ? Math.min(38, height / limits.length / 2 - 6) : 30;
  const at = { work: (n: number) => ((n + 0.5) * height) / classes.length, model: (n: number) => ((n + 0.5) * height) / limits.length, x: width * 0.66 };
  const threads = classes.flatMap((c, n) => c.models.map((m, k) => ({ n, k, to: limits.findIndex((l) => l.model === m.id) })).filter((t) => t.to >= 0));
  const lit = near < 0 ? null : new Set(threads.filter((t) => t.n === near).map((t) => t.to));
  const works = (id: string) => classes.filter((c) => c.models[0]?.id === id).map((c, n) => (n ? workOf(c).replace(/^./, (l) => l.toLowerCase()) : workOf(c))).join(", ");
  return (
    <div ref={holder} className={`${styles.map} arrive`} role="group" aria-label="Which model does which work" data-near={near >= 0 ? "" : undefined} data-narrow={wide ? undefined : ""} style={{ height: wide ? height : undefined, "--n": 6, "--r": `${r}px`, "--words": `${Math.round(width * 0.33)}px` } as CSSProperties}>
      {width > 0 && wide && (
        <>
          <svg aria-hidden="true" width={width} height={height}>
            {threads.map((t) => <path key={`${t.n} ${t.k}`} d={pathOf(wayOf({ x: width * 0.33 + 10, y: at.work(t.n) }, { x: at.x - r - 5, y: at.model(t.to) }))} data-next={t.k ? "" : undefined} data-lit={t.n === near ? "" : undefined} />)}
          </svg>
          <ul className={styles.works} aria-label="Work">
            {classes.map((c, n) => (
              <li key={c.name} style={{ top: at.work(n), right: width * 0.67 }} onPointerEnter={() => setNear(n)} onPointerLeave={() => setNear(-1)}>
                <span>{workOf(c)}<span className="sr">: {c.models.map((m) => modelName(m.id)).join(", then ")}</span></span>
              </li>
            ))}
          </ul>
        </>
      )}
      {width > 0 && (
        <ul className={styles.vessels} aria-label="Models">
          {limits.map((m, n) => {
            const left = leftOf(m), does = works(m.model);
            return (
              <li key={`${m.provider} ${m.model}`} style={wide ? { left: at.x, top: at.model(n) } : undefined} data-lit={lit?.has(n) ? "" : undefined}>
                <Vessel part={left.part} r={r} />
                <span><b>{modelName(m.model)}</b><small>{left.says.replace(/^./, (l) => l.toUpperCase())}</small>{!wide && does && <small>{does}</small>}</span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
