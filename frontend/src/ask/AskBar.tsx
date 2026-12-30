import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router";
import { api } from "../api/client";
import { Icon } from "../lib/Icon";
import { Core } from "../metal/Core";
import { find } from "../shell/find";
import styles from "./ask.module.css";
import { linesOf, mayBeName, SAYS, type Line } from "./way";

/** One for each thing it can do. */
const EXAMPLES: [string, Line["way"]][] = [
  ["Infosys", "open"],
  ["What would 100 Infosys cost me?", "ask"],
  ["Tell me the three things that could hurt me most", "agents"],
];
const FOUND = 6;
/** Typing goes on: the lists are asked once somebody rests this long. */
const RESTS_MS = 140;

/** The ask bar, always in sight. Type a question, a share, a page or a whole task. It says what it
 *  will do before it is pressed, and another way is one key up. `small`: on this page it rests as
 *  the round Core in the lower right corner, so that nothing lies under it. */
export function AskBar({ open, onOpen, small = false }: { open: boolean; onOpen: (open: boolean) => void; small?: boolean }) {
  const go = useNavigate(), queries = useQueryClient();
  const [typed, setTyped] = useState(""), [at, setAt] = useState(0), [shown, setShown] = useState(false);
  const box = useRef<HTMLInputElement>(null), list = useId();
  const services = useQuery({ queryKey: ["services"], queryFn: api.services, staleTime: Infinity });
  const text = typed.trim();
  const rested = useRested(text), looksUp = mayBeName(text);
  const names = useQuery({ ...namesOf(rested), enabled: looksUp && mayBeName(rested) });
  const lines = useMemo(() => linesOf(text, find(text, services.data ?? []).slice(0, FOUND), (looksUp && names.data) || []), [text, looksUp, services.data, names.data]);
  const chosen = lines[Math.min(at, lines.length - 1)];

  const start = useMutation({
    mutationFn: async ({ line: picked, sure }: { line: Line; sure: boolean }) => {
      let line = picked;
      // A name typed fast must not become a question to a model because the list was not here yet.
      if (!sure && looksUp && line.way !== "open") line = linesOf(text, find(text, services.data ?? []).slice(0, FOUND), await queries.fetchQuery(namesOf(text)).catch(() => []))[0] ?? line;
      if (line.way === "ask") return `/app/ask?result=${(await api.ask(line.name)).id}`;
      if (line.way === "agents") return `/app/agents/${(await api.gym({ task: line.name })).id}`;
      return line.to!;
    },
    onSuccess: (to) => {
      if (/^\/app\/(ask|agents)/.test(to)) void queries.invalidateQueries({ queryKey: ["runs"] });
      setTyped("");
      leave();
      void go(to, { viewTransition: true });
    },
  });
  const leave = () => {
    setShown(false);
    onOpen(false);
    box.current?.blur();
  };

  useEffect(() => {
    const press = (event: globalThis.KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        onOpen(true);
        box.current?.focus();
        box.current?.select();
      }
    };
    addEventListener("keydown", press);
    return () => removeEventListener("keydown", press);
  }, [onOpen]);
  useEffect(() => { if (open) box.current?.focus(); }, [open]);

  const press = (event: KeyboardEvent) => {
    if (event.key === "Escape") leave();
    else if (event.key === "Enter") {
      event.preventDefault();
      if (chosen && !start.isPending) start.mutate({ line: chosen, sure: at > 0 });
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      // The list stands above the bar, its first line nearest to the hand.
      const step = event.key === "ArrowUp" ? 1 : -1;
      setAt((now) => (lines.length ? (now + step + lines.length) % lines.length : 0));
    }
  };
  const listed = shown && lines.length > 0, rests = small && !shown && !start.isPending;

  return (
    <>
    <div className={styles.veil} data-on={shown ? "" : undefined} aria-hidden="true" />
    <div className={`${styles.bar} ${open ? styles.open : ""}`} role="search" data-typed={text && !rests ? "" : undefined} data-rests={rests ? "" : undefined} onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) { setShown(false); onOpen(false); } }}>
      <div className={styles.above} hidden={!shown} onMouseDown={(e) => e.preventDefault()}>
        {!text && (
          <ul className={styles.first} aria-label="Examples">
            {EXAMPLES.map(([e, way], n) => (
              <li key={e} className="arrive" style={{ "--n": n }}>
                <button type="button" onClick={() => { setTyped(e); setAt(0); box.current?.focus(); }}><Mark way={way} on={false} /><span>{e}</span><small>{SAYS[way][0]}</small></button>
              </li>
            ))}
          </ul>
        )}
        <ul id={list} role="listbox" aria-label="What this will do" className={styles.lines}>
          {lines.map((l, n) => (
            <li key={`${l.way} ${l.to ?? ""}`} id={`${list}-${n}`} role="option" aria-selected={n === at} data-way={l.way} onClick={() => start.mutate({ line: l, sure: true })} onPointerMove={() => setAt(n)}>
              <Mark way={l.way} share={l.share} on={n === at} />
              <span>{l.way === "open" ? <>{l.name}<small>{l.about}</small></> : <>{l.about}<small>“{l.name}”</small></>}</span>
            </li>
          ))}
        </ul>
        {start.error && <p className={styles.fault} role="alert">{start.error.message}</p>}
      </div>
      <div className={styles.hold}>
        <Core size={50} className="bar-core" state={start.isPending ? "reaches" : text ? "thinks" : "rests"} toward={0} />
        <input
          ref={box} type="text" role="combobox" autoComplete="off" aria-label="Ask, open something, or give a job to the agents" aria-expanded={listed} aria-controls={list} aria-autocomplete="list"
          aria-activedescendant={listed ? `${list}-${Math.min(at, lines.length - 1)}` : undefined} placeholder="Ask, or give a job away" value={typed}
          onChange={(e) => { setTyped(e.target.value); setAt(0); setShown(true); }} onFocus={() => setShown(true)} onKeyDown={press}
        />
        {chosen && !rests ? <button type="button" className={styles.go} disabled={start.isPending} onMouseDown={(e) => e.preventDefault()} onClick={() => start.mutate({ line: chosen, sure: at > 0 })}>{start.isPending ? "Starting" : SAYS[chosen.way][0]}<Icon name="up" /></button> : <kbd aria-hidden="true">⌘ K</kbd>}
      </div>
    </div>
    </>
  );
}

const Mark = ({ way, share, on }: { way: Line["way"]; share?: boolean | undefined; on: boolean }) =>
  way === "agents" ? <Core size={30} state={on ? "thinks" : "rests"} /> : <Icon name={way === "ask" ? "ask" : share ? "share" : "right"} />;

/** Shares of India first, then of the USA, from the lists that are stored here. */
const namesOf = (text: string) => ({
  queryKey: ["find-names", text.toLowerCase()], staleTime: Infinity,
  queryFn: async () => (await Promise.all([api.findNames(text, "IN"), api.findNames(text, "US")])).flat(),
});

function useRested(text: string): string {
  const [rested, setRested] = useState(text);
  useEffect(() => { const later = setTimeout(() => setRested(text), RESTS_MS); return () => clearTimeout(later); }, [text]);
  return rested;
}
