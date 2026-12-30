import { useQuery } from "@tanstack/react-query";
import { useMemo, useRef, useState, type CSSProperties, type FormEvent } from "react";
import { api } from "../api/client";
import { answerOf, isOpen } from "../lib/answer";
import { number } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Empty, Failed, Loading } from "../lib/States";
import { useRoom } from "../lib/useRoom";
import { MainLink } from "../metal/Main";
import { Behind, Steps } from "../page/Feature";
import { Page } from "../page/Page";
import { useAsked } from "../workspaces/asked";
import { factOf, tableOf } from "../workspaces/cells";
import { Glance } from "../workspaces/Glance";
import { Care, Eight, QUALITY } from "../workspaces/MemoryParts";
import { NoAnswer, Origin, Panels } from "../workspaces/Panels";
import type { Place } from "../workspaces/types";
import { mostTied, placed, type Name, type Tie } from "./net";
import styles from "./places.module.css";

const FOUND = ["Text", "Kind", "Standing", "Known from", "True until", "Note", "Copied text"];
const HERE = { key: "", url: new URLSearchParams(), portfolio: "" } as unknown as Place;

/** What a person let Finbuzz keep: the names in it as a net, and one box that finds a note. What is
 *  typed stays in this page: a question to one's own notes is nobody else's business. */
export function MemoryPage() {
  // A note that was saved a moment ago on another page counts here at once.
  useQuery({ queryKey: ["runs"], queryFn: api.runs, refetchOnMount: "always" });
  const map = useAsked({ capability: "memory.map", given: {} }), answer = map.run && answerOf(map.run);
  const [typed, setTyped] = useState(""), [asked, setAsked] = useState("");
  const none = !!map.run && !isOpen(map.run) && !answer && (map.run.reason_code || map.run.result?.reason_code) === "empty";
  const net = answer?.data as { nodes?: Name[]; links?: Tie[] } | undefined, names = net?.nodes ?? [], ties = net?.links ?? [];
  const search = (e: FormEvent) => { e.preventDefault(); setAsked(typed.trim()); };
  const pick = (name: string) => { setTyped(name); setAsked(name); scrollTo({ top: 0, behavior: "smooth" }); };
  return (
    <Page question="What does Finbuzz remember about me?" title="Memory" close lead={<MainLink to="/app/c/memory.save">Write a note</MainLink>}
      says={names.length ? `Only what you wrote: ${number(names.length, "names")}, ${number(ties.length, ties.length === 1 ? "link" : "links")}.` : (answer || none) && "Only what you write. No names are linked yet."}>
      <form className={`${styles.find} arrive`} style={{ "--n": 5 }} onSubmit={search} role="search" aria-label="Search your memory">
        <div className={styles.search}>
          <Icon name="search" />
          <input className="input" aria-label="Find a note" placeholder="a company, a rule, a lesson" value={typed} onChange={(e) => { setTyped(e.target.value); if (!e.target.value) setAsked(""); }} autoComplete="off" />
        </div>
        <button className="button second" disabled={!typed.trim()}>Find it</button>
      </form>
      {asked && <Found asked={asked} />}
      {map.error ? <Failed error={map.error} again={map.again} />
        : !answer && !none ? (map.run ? <NoAnswer run={map.run} /> : <Loading what="Reading your notes" />)
        : names.length ? <Net names={names} ties={ties} onPick={pick} />
        : <Empty title="No names yet."><p>When a note names a company or a person and you link the two, they stand here as a net.</p></Empty>}
      <Steps steps={[{ name: "Correct a note", to: "/app/c/memory.correct" }, { name: "Link two names", to: "/app/c/memory.link" }, { name: "Tidy my notes", to: "/app/c/memory.tidy" }]} />
      <Behind parts={[
        { name: "Eight kinds of memory", show: () => <Eight /> },
        { name: "Copy, sync and export", show: () => <Care place={HERE} /> },
        { name: "How well the search finds", show: () => <Panels panels={[QUALITY]} place={HERE} plain /> },
      ]} />
    </Page>
  );
}

function Found({ asked }: { asked: string }) {
  const found = useAsked({ capability: "memory.search", given: { question: asked }, refresh: 900 }), answer = found.run && answerOf(found.run);
  const best = tableOf(answer, "Best first"), left = factOf(answer, "Left out for lack of room")?.value;
  return (
    <section className={`slab ${styles.found}`} aria-live="polite" aria-label={`Found for ${asked}`} style={{ padding: "var(--s-5)" }}>
      {found.state === "missing" ? <p className="quiet">This Finbuzz has no search for notes.</p>
        : found.error ? <Failed error={found.error} again={found.again} />
        : !found.run ? <Loading what="Searching by words, by meaning and by links" />
        : !answer ? <NoAnswer run={found.run} />
        : <>
            <p style={{ fontSize: "1.375rem" }}>{answer.headline}</p>
            {best && best.rows.length > 0 && <Glance table={best} title={`Found for “${asked}”`} only={FOUND} known={answer.status} />}
            {Number(left) > 0 && <p className="quiet">There is more than fits here. Ask for something narrower.</p>}
            <div className="small quiet"><Origin asked={[found]} what={`the search for ${asked}`} /></div>
          </>}
    </section>
  );
}

const MOST = 18, MOST_LISTED = 6, NARROW = 700, foot = () => 184;

/** Names as beads, links as threads. A press on a name finds the notes that hold it. */
function Net({ names, ties, onPick }: { names: Name[]; ties: Tie[]; onPick: (name: string) => void }) {
  const holder = useRef<HTMLDivElement>(null), { width, tall } = useRoom(holder, foot), [near, setNear] = useState("");
  const listed = width < NARROW, height = Math.max(300, Math.min(480, tall));
  const { spots, shown } = useMemo(() => {
    const some = mostTied(names, ties, MOST);
    return { spots: listed ? [] : placed(some.names, some.ties, width, height), shown: some.ties };
  }, [names, ties, width, height, listed]);
  const at = new Map(names.map((s) => [s.id, s]));
  return (
    <figure ref={holder} className={`${styles.net} arrive`} aria-label="Names in your notes, and how they are linked" style={{ height: listed ? undefined : height, "--n": 6 } as CSSProperties}>
      {!width ? null : listed ? <Listed names={names} ties={ties} onPick={onPick} /> : (
        <>
          <svg aria-hidden="true" width={width} height={height}>
            {shown.map((t, n) => {
              const a = spots.find((s) => s.id === t.from)!, b = spots.find((s) => s.id === t.to)!, lit = near === t.from || near === t.to;
              return <g key={n}><path d={`M${a.x} ${a.y}L${b.x} ${b.y}`} data-lit={lit ? "" : undefined} />{lit && <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 7}>{t.how}</text>}</g>;
            })}
          </svg>
          <ul>
            {spots.map((s) => (
              <li key={s.id} data-words={s.words} style={{ left: s.x, top: s.y, "--r": `${Math.min(27, 13 + 4.5 * Math.sqrt(s.ties))}px` } as CSSProperties} onPointerEnter={() => setNear(s.id)} onPointerLeave={() => setNear("")} onFocus={() => setNear(s.id)} onBlur={() => setNear("")}>
                <button type="button" onClick={() => onPick(s.name)}><i /><b>{s.name}</b><span className="sr">{shown.filter((t) => t.from === s.id).map((t) => `, ${t.how} ${at.get(t.to)!.name}`).join("")}. Find its notes</span></button>
              </li>
            ))}
          </ul>
          {spots.length < names.length && <figcaption className="small quiet">The {spots.length} with the most links, of {names.length}.</figcaption>}
        </>
      )}
    </figure>
  );
}

/** A phone has no room for a net: the names with the most links, and under each what is linked to it. */
function Listed({ names, ties, onPick }: { names: Name[]; ties: Tie[]; onPick: (name: string) => void }) {
  const at = new Map(names.map((n) => [n.id, n.name])), hubs = mostTied(names, ties, MOST_LISTED).names;
  const told = new Set<Tie>();
  return (
    <ul className={styles.hubs}>
      {hubs.map((h) => {
        const own = ties.filter((t) => (t.from === h.id || t.to === h.id) && !told.has(t));
        own.forEach((t) => told.add(t));
        return own.length > 0 && (
          <li key={h.id}>
            <button type="button" onClick={() => onPick(h.name)}><i /><b>{h.name}</b><span className="sr">. Find its notes</span></button>
            <ul>{own.map((t, n) => <li key={n}>{t.to === h.id ? <><b>{at.get(t.from)}</b>, {t.how} it</> : <>{t.how} <b>{at.get(t.to)}</b></>}</li>)}</ul>
          </li>
        );
      })}
    </ul>
  );
}
