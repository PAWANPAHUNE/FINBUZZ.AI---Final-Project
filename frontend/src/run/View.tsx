import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Run, Value } from "../api/types";
import { answerOf, isOpen } from "../lib/answer";
import { figure as asText } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { wantsStill } from "../land/view";
import { ApprovalCard } from "./ApprovalCard";
import { useApprovals } from "./approvals";
import { Details } from "./Details";
import type { AnswerRef, Story } from "./harness";
import { usePlay } from "./play";
import { figuresOf, Pour, PROOF, useFigures } from "./Pour";
import { hasAnswer, momentsOf, nameOf, placesOf, sceneAt, sceneNow, stagesOf, timeOf, tripsOf, type Place, type Scene, type StageName } from "./scene";
import { useRoom } from "./room";
import { ownWords } from "./why";
import type { May } from "./seats";
import { Live, Stages, Time } from "./Track";
import { useSaid } from "./useSaid";
import styles from "./view.module.css";

/** So long a check is seen, however short it was. */
const CHECK_MS = 1500;

export interface Shown {
  /** Plays a saved run at once. */
  auto?: boolean;
  /** It is not a run of this person, so nothing about it is asked of the server. */
  example?: boolean;
  /** It was opened by a press: when it would end under the screen, the page moves just so far. */
  comes?: boolean;
  /** Only the picture, the stages and one line for the time. */
  brief?: boolean;
  /** The services that a ready job names. They stand there from its start. */
  may?: readonly May[] | undefined;
  /** A step to show, by its mark such as "r2". `n` grows with each press. */
  look?: { ref: string; n: number } | null;
}

/** The run view: the picture, the six stages, and the time of it. */
export function View({ story, auto = false, example = false, brief = false, comes = false, look = null, may, writes = "" }: Shown & { story: Story; writes?: string }) {
  const id = useId(), live = !story.run.over;
  const moments = useMemo(() => momentsOf(story), [story]), long = useMemo(() => timeOf(story).long, [story]);
  const play = usePlay(moments, long, auto && !live && !wantsStill());
  const exact = useMemo(() => (live ? sceneNow(story) : sceneAt(story, play.moment)), [story, live, play.moment]);
  const at = useHeldCheck(story, exact, play.jumps), stages = useMemo(() => stagesOf(story, at), [story, at]);
  const [open, setOpen] = useState<{ stage: StageName; place: Place | null } | null>(null), [picked, setPicked] = useState<AnswerRef | null>(null);
  const { data: run } = useQuery({ queryKey: ["run", story.run.id], queryFn: () => api.run(story.run.id), enabled: !example && !live, refetchOnWindowFocus: false, refetchOnReconnect: false,
    // A reading from before its end can arrive after it. Then the answer is still missing.
    refetchInterval: ({ state }) => !!state.data && isOpen(state.data) && 1000 });
  const figure = (r: AnswerRef) => figureOf(run, r) ?? r.text;
  const figures = useFigures(story), main = useMemo(() => mainOf(story, figures, run), [story, figures, run]);
  const shown = picked ?? main, on = shown && figure(shown);
  // Until the answer itself is here nobody knows yet whether its figure may be shown.
  const isKnown = example || live || !!run;
  useEffect(() => { if (!at.over) setPicked(null); }, [at.over]);
  const whole = useRef<HTMLDivElement>(null), tall = useRoom(whole), stands = tall !== null;
  useEffect(() => {
    if (comes && stands && whole.current!.getBoundingClientRect().bottom > window.innerHeight) whole.current!.scrollIntoView({ block: "nearest", behavior: wantsStill() ? "auto" : "smooth" });
  }, [comes, stands]);
  useEffect(() => {
    const turn = look && story.work.find((t) => t.ref === look.ref);
    if (!turn) return;
    const to = tripsOf(story).find((t) => t.turn === turn.id)?.to, place = placesOf(story).find((p) => p.id === to) ?? null;
    setOpen({ stage: "work", place });
    whole.current?.scrollIntoView({ block: "start", behavior: wantsStill() ? "auto" : "smooth" });
  }, [look, story]);
  // What was pressed answers in sight, also on a low screen.
  const behind = useRef<HTMLDivElement>(null), opened = open && `${open.stage}${open.place?.id ?? ""}`;
  useEffect(() => {
    if (!opened || look) return;
    const later = setTimeout(() => behind.current?.scrollIntoView({ block: "nearest", behavior: wantsStill() ? "auto" : "smooth" }), wantsStill() ? 0 : 200);
    return () => clearTimeout(later);
  }, [opened, look]);
  const show = (stage: StageName, place: Place | null = null) => setOpen((was) => (was?.stage === stage && was.place?.id === place?.id ? null : { stage, place }));

  return (
    <div className={styles.view} ref={whole} data-brief={brief || undefined} style={tall ? { "--tall": `${tall}px` } : undefined}>
      <Pour
        story={story} may={may} at={at} jumps={play.jumps} quick={live ? 1 : Math.min(1.7, Math.max(1, play.speed / 5))} picked={picked} onPick={setPicked} onPlace={(p, isUsed) => (isUsed ? show("work", p) : show(live ? "context" : "work", live ? null : p))}
        plate={hasAnswer(story) && shown && isKnown ? <Plate>{on}</Plate> : null} words={<Words story={story} at={at} writes={writes} shown={shown} name={shown && (nameOf(shown.label) || aroundOf(run, shown))} isPicked={!!picked} figures={figures.length} />}
      >
        {live && at.asks && <Question id={at.asks.id} />}
      </Pour>
      <Stages stages={stages} open={open?.stage ?? null} onOpen={(s) => show(s)} at={id} brief={brief} />
      {live ? <Steer story={story} /> : <Time story={story} play={play} long={long} brief={brief} />}
      <div id={id} ref={behind} className={styles.behind} data-behind="" data-open={open ? "" : undefined}>
        <div>{open && <Details key={`${open.stage}${open.place?.id ?? ""}`} story={story} stage={open.stage} place={open.place} figure={figure} says={wordsOf(run)} onAll={() => setOpen({ stage: "work", place: null })} />}</div>
      </div>
    </div>
  );
}

/** The figure that the answer is about: the one its writer set in bold, else the first one that the
 *  last step with figures gave. */
export function mainOf(story: Story, figures: AnswerRef[], run: Run | undefined): AnswerRef | null {
  // The first figure of a service's own sentence is the one it is about.
  if (!story.run.role) return figures.find(tells) ?? null;
  const proven = figures.filter((f) => ["service", "sum"].includes(f.proof) && f.label && f.label !== "Result" && /\d/.test(figureOf(run, f) ?? "0"));
  const isBold = (f: AnswerRef) => { const text = run?.result?.payload?.[f.where]; return typeof text === "string" && (text.slice(0, f.start).split("**").length - 1) % 2 === 1; };
  // Steps that one thought asked for belong together.
  const stepOf = (f: AnswerRef) => { const by = story.work.find((t) => t.id === f.turns[0]); return story.work.findIndex((t) => t.id === (by?.parent ?? by?.id)); }, last = Math.max(...proven.map(stepOf));
  return proven.find(isBold) ?? proven.find((f) => stepOf(f) === last) ?? figures.find(tells) ?? null;
}
/** An amount or a share of something, or a number with its name: only that says anything alone. */
const tells = (f: AnswerRef) => f.proof !== "you" && (f.text === null ? f.label !== null : /[₹$€%]/.test(f.text) || (f.label !== null && /^[-−+]?[\d,.]+$/.test(f.text)));

/** The answer as it was written, without the marks of its steps. */
function wordsOf(run: Run | undefined): string {
  const answer = run && answerOf(run), data = answer?.data as { text?: unknown } | undefined;
  return String(data?.text ?? (answer?.text || answer?.headline) ?? "").replace(/\s*\[r\d[^\]]*\]/g, "");
}

/** The same figure, for a page that shows the answer in words. */
export const mainFigure = (story: Story, run: Run | undefined): AnswerRef | null => mainOf(story, figuresOf(story), run);

/** The figure as it stands in the answer. Null when the answer is not here. */
export function figureOf(run: Run | undefined, r: AnswerRef): string | null {
  const held = run?.result?.payload;
  if (!held) return null;
  const fact = /^facts\.(\d+)$/.exec(r.where);
  if (fact) {
    const one = (held.facts as { value: Value; unit: string }[] | undefined)?.[Number(fact[1])];
    return one ? asText(one.value, one.unit) : null;
  }
  const text = held[r.where];
  return typeof text === "string" ? text.slice(r.start, r.end) || null : null;
}

/** The words of the answer around a figure that its service gave no name. Null when nothing stands around it. */
export function aroundOf(run: Run | undefined, r: AnswerRef): string | null {
  const text = run?.result?.payload?.[r.where];
  if (typeof text !== "string") return null;
  const before = text.slice(0, r.start).split(/[.:;!?]\s+/).pop()!, after = text.slice(r.end).split(/[.:;!?](?:\s|$)/)[0]!;
  const first = /(?:\S+\s+){0,4}\S*$/.exec(before)![0], last = /^\S*(?:\s+\S+){0,2}/.exec(after)![0];
  if (!`${first}${last}`.trim()) return null;
  return `${first.length < before.length ? "… " : ""}${first}${text.slice(r.start, r.end)}${last}${last.length < after.length ? " …" : ""}`.replaceAll("**", "");
}

const Plate = ({ children }: { children: string | null }) => (children
  ? <strong className={styles.plate} style={{ "--signs": Math.max(4, children.length) }}>{children}</strong>
  : <strong className={styles.plate} data-long=""><Icon name="kept" /> Kept on that Mac</strong>);

/** What goes on, in the words of the run: one line on what, one on why. */
function Words({ story, at, writes, shown, name, isPicked, figures }: { story: Story; at: Scene; writes: string; shown: AnswerRef | null; name: string | null; isPicked: boolean; figures: number }) {
  const turn = at.turn, thought = turn?.kind === "model" ? turn : story.work.find((t) => t.id === turn?.parent && t.kind === "model");
  const [head, text, own] = ((): [string, string, boolean] => {
    if (at.over) {
      if (!hasAnswer(story)) return [story.run.status === "cancelled" ? "You stopped it" : "There is no answer", story.run.reason || (story.run.status === "cancelled" ? "What was done until then is kept." : "Nothing was made up in its place."), false];
      const from = shown?.turns[0] && story.work.find((t) => t.id === shown.turns[0]);
      if (isPicked && shown) return [name ?? "", shown.proof === "you" ? "You said it yourself." : from ? `From “${from.title}”.` : `${PROOF[shown.proof][0]!.toUpperCase()}${PROOF[shown.proof].slice(1)}.`, false];
      return [shown ? name ?? "" : "The answer is ready", figures ? "Press a bead. It shows the step behind a figure." : "", false];
    }
    if (at.asks) return ["It waits for your yes", "", false];
    if (at.check?.found.length) return ["Sent back by the check", `No proof for ${at.check.found.slice(0, 3).join(", ")}.`, false];
    if (at.check) return ["Every figure is checked", "Each one must lead to a step or to your own words.", false];
    if (story.run.status === "paused") return ["It waits", sentence(story.run.reason || story.run.state), false];
    if (story.run.status === "queued") return ["It waits for its turn", "Finbuzz does one thing after another.", false];
    if (!turn) return [story.run.does ?? "It begins", "", false];
    if (!thought) return [story.run.role ? "Before the first thought" : story.run.does ?? "", turn.title, false];
    const who = thought.agent?.name ?? "The agent";
    if (writes && thought.state === "now") return [who, writes.slice(-160), true];
    const own = ownWords(thought.why);
    return [who, own ?? (thought.state === "now" ? "Is thinking" : thought.title), own !== null];
  })();
  // Aloud: what goes on, and how it ended for whoever was there. A replay plays without a word.
  const wasOpen = useRef(!story.run.over), ended = hasAnswer(story) ? "The answer is ready." : `${head}. ${text}`;
  const said = useSaid(!story.run.over ? [head, at.asks?.says ?? text].filter(Boolean).join(". ") : wasOpen.current ? ended : "", at.asks !== null || story.run.over);
  return (
    <>
      <p className={styles.head} key={`h${head}`}>{head}</p>
      <p className={styles.text} key={text} data-end={at.over ? "" : undefined} data-own={own || undefined}>{own ? `“${text}”` : text}</p>
      <span className="sr" role="status">{said}</span>
    </>
  );
}
const sentence = (t: string) => `${t[0]?.toUpperCase() ?? ""}${t.slice(1)}${/[.!?]$/.test(t) || !t ? "" : "."}`;

/** What the run asks, with every value, and the two answers. */
function Question({ id }: { id: string }) {
  const queries = useQueryClient(), { data } = useApprovals(), asked = data?.find((a) => a.id === id);
  if (!asked) return null;
  return <div className={styles.question}><ApprovalCard asked={asked} inRun onDecided={() => { void queries.invalidateQueries({ queryKey: ["story", asked.run_id] }); }} /></div>;
}

/** Stop it, or let it go on after a wait. */
function Steer({ story: { run, yours } }: { story: Story }) {
  const queries = useQueryClient();
  const steer = useMutation({
    mutationFn: (wanted: "resume" | "cancel") => api.steer(run.id, wanted),
    // It ended, or another window did it first: what is shown is old.
    onError: (error) => { if (error instanceof ApiError && error.status === 409) for (const key of ["story", "run"]) void queries.invalidateQueries({ queryKey: [key, run.id] }); },
  });
  const pressed = (what: "resume" | "cancel") => steer.variables === what && (steer.isPending || steer.isSuccess), { reset } = steer;
  useEffect(() => { if (run.status !== "paused" && steer.variables === "resume") reset(); }, [run.status, steer.variables, reset]);
  const waits = run.status === "paused" && !yours.some((y) => y.state === "waiting");
  return (
    <Live>
      <p><span role="alert">{steer.error ? `That did not work. ${steer.error.message}.` : ""}</span>{!steer.error && run.status !== "paused" && <span className="quiet">You can leave. The work goes on.</span>}</p>
      <div className="row">
        {waits && <button type="button" className="button" disabled={pressed("resume")} onClick={() => steer.mutate("resume")}>{pressed("resume") ? "Going on" : "Go on now"}</button>}
        <button type="button" className="button second" disabled={pressed("cancel")} onClick={() => steer.mutate("cancel")}><Icon name="stop" />{pressed("cancel") ? "Stopping" : "Stop"}</button>
      </div>
    </Live>
  );
}

/** A check takes a tenth of a second. It stays in sight long enough to be understood; what comes
 *  after it is not lost, only shown a moment later. */
function useHeldCheck(story: Story, at: Scene, jumps: number): Scene {
  const [held, setHeld] = useState<Scene["check"]>(null), was = useRef({ over: at.over, jumps });
  const isAgent = story.run.role !== null && hasAnswer(story);
  const key = at.check ? `${at.turn?.id} ${at.check.found.join()}` : "";
  const found = useRef(at.check);
  found.current = at.check;
  useEffect(() => {
    const before = was.current;
    was.current = { over: at.over, jumps };
    if (before.jumps !== jumps) { setHeld(null); return; }
    if (wantsStill()) return;
    if (found.current) setHeld(found.current);
    else if (at.over && !before.over && isAgent) setHeld((now) => now ?? { found: [] });
  }, [key, at.over, jumps, isAgent]);
  useEffect(() => {
    if (!held) return;
    const later = setTimeout(() => setHeld(null), CHECK_MS);
    return () => clearTimeout(later);
  }, [held]);
  return useMemo(() => (held && !at.asks && !at.check ? { ...at, check: held, core: "checks", stage: "checks", over: false } : at), [held, at]);
}

