import { useQuery } from "@tanstack/react-query";
import { useEffect, useState, type ComponentType, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import type { Answer } from "../api/types";
import { AnswerView } from "../capability/AnswerView";
import type { Sent } from "../capability/typed";
import type { FaceProps } from "../faces/types";
import { About } from "../guide/About";
import { KEYS, type FeatureKey } from "../guide/features";
import { wantsStill } from "../land/view";
import { Silver, SilverOf, type Job } from "../run/Silver";
import { useAfter } from "../run/useAfter";
import { Onward } from "./Onward";
import { Steps, Warn, type Part, type Step } from "./Feature";
import styles from "./featurePage.module.css";
import { Page, Picture } from "./Page";
import { AllBoxes, Sentence } from "./Sentence";
import { isExample, useFeature, type Featured } from "./useFeature";
import { useFit } from "./useFit";
import { Waits } from "./Waits";

/** What an answer was worked out from, and the answer. */
export interface Given { sent: Sent; answer: Answer; run: string }

/** One service of a feature, as a page shows it. A feature with several has a word for each. */
export interface Look {
  /** Its service. */
  id: string;
  /** Its word above the picture, three at most: "What it costs". */
  name: string;
  /** What the person gives, as a sentence with `Blank`s. */
  says: ReactNode | ((of: Featured, more: () => void) => ReactNode);
  button: string;
  works: string;
  /** Marked slow by the server, and yet its example takes a moment only. */
  quick?: boolean;
  /** Values of the person in place of the example's, such as the shares they hold. */
  own?: Record<string, string> | undefined;
  /** A model takes part in it. Then nothing starts before the person presses the button. */
  asks?: boolean;
  /** What the picture shows, for a screen reader. */
  picture: string;
  steps: (given: Given) => Step[];
  /** The job for an agent, written out with these values. Left out: the one of the guide. */
  job?: (given: Given) => string;
  behind?: (given: Given) => Part[];
  /** What stands in the place of the picture while there is no answer and none is worked out. */
  empty?: (of: Featured) => ReactNode;
  /** An answer kept with the app (`faces/samples`). It fills the page, and says so, until the person
   *  has one of their own: for what takes long or needs a yes, so nothing starts by itself. */
  sample?: () => Promise<{ default: unknown }>;
  /** It writes something down. Then each visit begins a new one, and only a press saves it. */
  writes?: boolean;
  /** What the picture draws from the words alone, before anything is saved: the plan as it is typed.
   *  It places what the person typed and works nothing out. */
  draft?: (of: Featured) => Answer;
}
interface Kept { result: { payload: Answer } }

/** The job in the words of the page, which hold what the person typed. Without words of its own: those of
 *  the server (`of`), and those of the guide for an example. */
export const jobOf = (key: FeatureKey, task?: string): Job => {
  const { agent } = KEYS[key];
  return { task: task ?? agent.task, agent: agent.role.id, effort: agent.effort, ...(task === undefined && { of: key }) };
};

/** A feature whose page is: the question, a sentence one can change, its own picture, what to do
 *  next, and everything else one press away. */
export function FeaturePage({ of, Face, looks, useMore, onOpen }: {
  of: FeatureKey; Face: ComponentType<FaceProps>; looks: Look[];
  /** Answers of other services that the picture reads too. */
  useMore?: (answer: Answer | null) => { more?: Record<string, Answer>; names?: Record<string, string> };
  onOpen?: (what: Parameters<NonNullable<FaceProps["onOpen"]>>[0], given: Given) => void;
}) {
  const [params] = useSearchParams();
  const look = looks.find((l) => l.id === params.get("look")) ?? looks[0]!;
  return (
    <Page question={KEYS[of].question} close lead={looks.length > 1 && (
      <nav className={styles.looks} aria-label="What to work out">
        {looks.map((l, n) => <Link key={l.id} to={n ? `?look=${l.id}` : "?"} aria-current={l === look ? "page" : undefined} replace preventScrollReset>{l.name}</Link>)}
      </nav>
    )}>
      <One key={look.id} of={of} Face={Face} look={look} useMore={useMore ?? nothing} onOpen={onOpen} />
    </Page>
  );
}
const nothing = () => ({});
const MORE = "Set more", HOW = "How this works";
const MADE_UP = "This is a made-up example, not my own values.";

function One({ of, Face, look, useMore, onOpen }: { of: FeatureKey; Face: ComponentType<FaceProps>; look: Look; useMore: NonNullable<Parameters<typeof FeaturePage>[0]["useMore"]>; onOpen: Parameters<typeof FeaturePage>[0]["onOpen"] }) {
  const one = useFeature(look.id, { quick: !!look.quick, quiet: !!look.asks, fresh: !!look.writes, own: look.own }), { answer, run } = one;
  const { more: others, names } = useMore(answer);
  const go = useNavigate(), { next } = useAfter(of, run?.id);
  const [call, setCall] = useState<{ name: string; turn: number }>();
  const more = () => setCall((now) => ({ name: MORE, turn: (now?.turn ?? 0) + 1 }));
  const given: Given | null = answer && run ? { sent: one.sent, answer, run: run.id } : null;
  const kept = useQuery({ queryKey: ["sample", look.id], queryFn: async () => ((await look.sample!()).default as Kept).result.payload, enabled: !!look.sample, staleTime: Infinity });
  const drafted = look.draft && one.form && one.doing !== "works" && (!given || one.changed) ? look.draft(one) : null;
  // A recording is shown only to a person of whom nothing is saved: beside their own portfolio it would read as theirs.
  const recorded = !given && !drafted && one.doing !== "works" && !one.waits && !one.mine && kept.data ? kept.data : null;
  // Of an example nothing goes on as the person's own: no values to the next page, no plan to keep, and the job says what it is.
  const made = isExample(one.run), steps = given ? look.steps(given) : [];
  const onward = made ? steps.filter((s) => !s.to?.includes("?run=")).map(({ state: _values, ...s }) => s) : steps;
  const face = (answer: Answer) => (
    <Face answer={answer} {...(given && { run: given.run })} given={one.sent} still={wantsStill()} {...(others && { more: others })} names={names}
      onTry={(put) => one.go(Object.fromEntries(Object.entries(put).map(([k, v]) => [k, String(v)])))}
      onPut={(put) => { for (const [k, v] of Object.entries(put)) one.filling.put(k, String(v)); }}
      {...(given && { onOpen: (what: Parameters<NonNullable<FaceProps["onOpen"]>>[0]) => (onOpen ? onOpen(what, given) : what.kind === "share" && void go(`/app/research/share/${encodeURIComponent(what.id)}`, { viewTransition: true })) })} />
  );
  // A step inside the page to another look is a new picture: it begins at the top.
  useEffect(() => { window.scrollTo({ top: 0 }); }, []);
  const how: Part = { name: HOW, show: () => <About feature={of} /> }, behind = given ? look.behind?.(given) ?? [] : [];
  // Without an answer of the person there is still everything that the sentence does not say.
  const rest = one.form && !one.form.off && <Steps steps={[]} more={{ call, parts: [{ name: MORE, show: () => <AllBoxes of={one} button={look.button} /> }, how] }} />;
  return (
    <>
      <Sentence of={one} button={look.button} works={look.works} recorded={!!recorded}>{typeof look.says === "function" ? look.says(one, more) : look.says}</Sentence>
      {drafted ? <><Picture label={look.picture}><Fits>{face(drafted)}</Fits></Picture>{rest}</>
        : given
        ? <>
            <Picture label={look.picture}>
              <Fits old={one.old}>
                <SilverOf id={one.now} job={jobOf(of, made ? `${MADE_UP} ${look.job?.(given) ?? KEYS[of].agent.task}` : look.job?.(given))} works={look.works}>
                  {face(given.answer)}
                </SilverOf>
              </Fits>
            </Picture>
            <Steps run={run} steps={onward} more={{ answer: given.answer, call, parts: [
              ...behind,
              ...(next.length ? [{ name: "Where it can go on", show: () => <Onward next={next} /> }] : []),
              { name: "Every figure", show: () => <AnswerView answer={given.answer} bare /> },
              { name: MORE, show: () => <AllBoxes of={one} button={look.button} /> },
              ...(behind.some((p) => p.name === HOW) ? [] : [how]),
            ] }} />
            {one.outdated && <Warn>{one.outdated}</Warn>}
          </>
        : recorded ? <><Picture label={`${look.picture}, from a recorded example`}><Fits>{face(recorded)}</Fits></Picture>{rest}</>
        : one.doing === "works" || (!one.error && !one.lacks && !look.asks && (look.quick || !one.form?.slow) && !one.form?.writes)
          ? <Waits works={one.doing === "works" ? look.works : "Reading"}>{one.now && <Silver id={one.now} works={look.works} />}</Waits>
          : look.empty && one.form
            ? <div className={styles.empty}>{look.empty(one)}</div>
            : <Waits says={one.error ? "Change a word above and try again." : one.lacks ? "Fill the empty words above and press." : "Press the button, and the answer stands here."} />}
    </>
  );
}

/** The room of a picture, which ends where the screen ends. */
export function Fits({ old, children }: { old?: boolean; children: ReactNode }) {
  const ref = useFit<HTMLDivElement>();
  return <div ref={ref} className={styles.face} data-old={old || undefined}>{children}</div>;
}
