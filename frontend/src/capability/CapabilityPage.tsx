import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useParams, useSearchParams } from "react-router";
import { api } from "../api/client";
import type { Form, Run } from "../api/types";
import { faces } from "../faces/of";
import { KEYS } from "../guide/features";
import { nameOf } from "../guide/names";
import { wantsStill } from "../land/view";
import { answerOf } from "../lib/answer";
import { Icon } from "../lib/Icon";
import { Band, Failed, Loading } from "../lib/States";
import { Behind, Steps, Warn, type Part, type Step } from "../page/Feature";
import { Fits } from "../page/FeaturePage";
import { Page, Picture } from "../page/Page";
import { AllBoxes, Sentence } from "../page/Sentence";
import { useFeature } from "../page/useFeature";
import { Waits } from "../page/Waits";
import { RunLive } from "../run/RunLive";
import { Silver, SilverOf, type Job } from "../run/Silver";
import { FEATURE_AT } from "../shell/menu";
import { AnswerView } from "./AnswerView";
import { Box } from "./Box";
import styles from "./capability.module.css";
import { Choose, formLine, openPoints } from "./Choose";
import { FormContext } from "./form";
import { LookOver } from "./GivenForm";
import { ASKS, BY_HAND, featureOf, homeOf } from "./homes";
import { nextSteps } from "./next";
import { Shown } from "./Shown";
import type { Sent } from "./typed";
import { parted, Words } from "./Worded";

/** A run whose answer holds a strategy. Its rules go into the box "strategy". */
const RULES = "rules";
const MADE_UP = ["synthetic", "fixture"];
const EVERY = "Every figure", MORE = "Set more";

/** Any service, in the frame of the features: its boxes as a sentence, its answer as one figure with one
 *  picture, and the rest one press away. What a feature works out has its page there. */
export function CapabilityPage() {
  const { id = "" } = useParams(), here = useLocation();
  const home = homeOf(id, here.search);
  return home ? <Navigate to={home} state={here.state} replace /> : <OneService key={id} id={id} />;
}

const strategyOf = (run: Run): string => {
  const text = (answerOf(run)?.data as { strategy?: unknown } | undefined)?.strategy;
  return typeof text === "string" ? text : "";
};

function OneService({ id }: { id: string }) {
  const [params] = useSearchParams();
  const services = useQuery({ queryKey: ["services"], queryFn: api.services, staleTime: Infinity });
  const about = services.data?.flatMap((s) => s.capabilities).find((c) => c.id === id);
  // Finished rules of another run. Nothing starts with them before the person presses the button.
  const [rulesOf] = useState(() => (params.get("result") ? "" : params.get(RULES) ?? ""));
  const rules = useQuery({ queryKey: ["run", rulesOf], queryFn: () => api.run(rulesOf), enabled: !!rulesOf });
  const brought = rules.data ? strategyOf(rules.data) : "";
  const own = useMemo(() => (brought ? { strategy: brought } : undefined), [brought]);
  const one = useFeature(id, { quiet: ASKS.has(id) || BY_HAND.has(id) || !!rulesOf || !about, fresh: !!about?.writes, own });
  const { form, answer, run } = one;
  const [call, setCall] = useState<{ name: string; turn: number }>();
  const open = (name: string) => setCall((now) => ({ name, turn: (now?.turn ?? 0) + 1 }));
  const [looks, setLooks] = useState(false), [mine, setMine] = useState(false);
  // What was looked over is no longer what would be saved.
  useEffect(() => setLooks(false), [JSON.stringify(one.sent)]);
  useEffect(() => { window.scrollTo({ top: 0 }); }, []);

  if (one.error && !form) return <Page question="This service" close><Failed error={one.error} /><p><Link to="/app/harness/services" viewTransition>See all services</Link></p></Page>;
  if (!form || (rulesOf && rules.isPending)) return <Page question={about?.title ?? "One moment"} close><Loading what="Reading the service" /></Page>;

  const title = form.title, lead = <nav aria-label="Where you are" className={styles.path}><Link to="/app/harness/services" viewTransition>All services</Link><Icon name="right" /><Link to={`/app/harness/services?q=${encodeURIComponent(form.service)}`} viewTransition>{form.service}</Link></nav>;
  if (form.off) return <Page question={title} close lead={lead}><Band icon="stop"><p><strong>Built, but switched off.</strong> {form.off}.</p></Band></Page>;
  if (form.own_page) return <Page question={title} close lead={lead}><Band icon="right" action={<a className="button" href={form.own_page}>Open it</a>}><p><strong>This has a page of its own.</strong> It does this better than a form.</p></Band></Page>;

  const writes = form.writes, asks = ASKS.has(id), button = writes ? "Look over what changes" : asks ? "Ask an AI" : form.slow ? "Start it" : "Work it out";
  // The choices of a strategy belong to the answer they were made for, and with other words the server refuses
  // them. So a press begins from the words alone. A choice typed into its box stays.
  const held = ((run?.input.given as { chosen?: string[] } | undefined)?.chosen ?? []).join("\n");
  const anew = id === "strategy.from_words" && !!held && one.sent.chosen === held;
  const told = writes ? { ...one, go: (_: Sent = {}, yes = false) => { setMine(yes); setLooks(true); } }
    : anew ? { ...one, go: (put: Sent = {}, yes = false) => one.go({ chosen: "", ...put }, yes) } : one;
  const { under } = parted(form, one.sent);
  const points = run ? openPoints(run) : [], fault = one.error && !one.doubt && one.doing === "refused";
  const all: Part = { name: MORE, show: () => <AllBoxes of={told} button={button} /> };
  const what: Part = { name: "What it does", show: () => <About form={form} asks={asks} /> };
  const parts = [...(form.fields.length ? [all] : []), what];
  const Face = faces[id];
  const works = one.doing === "works";
  return (
    <Page question={title} close lead={lead}>
      {rulesOf && !brought && <Band tone="doubt"><p><strong>The rules could not be read.</strong> Copy them from the page where they stand.</p></Band>}
      <Sentence of={told} button={button} works={writes ? "Saving" : "Working it out"} {...(under.length && { under: under.map((f) => <Box key={f.path} field={f} />) })}>
        <Words form={form} sent={one.sent} onMore={() => open(MORE)} />
      </Sentence>
      {looks && !works
        ? <Yes form={form} one={one} onBack={() => setLooks(false)} onYes={() => { setLooks(false); one.go({}, mine); }} />
        : answer && run
          ? <section className={styles.result} aria-label="Result">{!works && <p className="sr" role="status">The answer is here.</p>}{points.length > 0
            ? <Choose points={points} onChosen={async (lines) => { one.go({ chosen: [...chosenOf(run), ...lines, ...formLine(run)].join("\n") }); }} />
            : <>
                <Picture label={`${title}: the answer`}>
                  <Fits old={one.old}>
                    <SilverOf id={one.now} job={jobFor(form, one.sent)} works="Working it out">
                      {Face ? <Face answer={answer} run={run.id} given={one.sent} still={wantsStill()} onTry={(put) => one.go(texts(put))} onPut={(put) => { for (const [k, v] of Object.entries(texts(put))) one.filling.put(k, v); }} />
                        : <Shown answer={answer} madeUp={MADE_UP.includes(run.result?.provenance_kind ?? "")} onMore={() => open(EVERY)} />}
                    </SilverOf>
                  </Fits>
                </Picture>
                <Steps run={run} steps={stepsFor(id, run)} more={{ answer, call, parts: [{ name: EVERY, show: () => <AnswerView answer={answer} bare /> }, ...parts] }} />
                {one.outdated && <Warn>{one.outdated}</Warn>}
              </>}</section>
          : <>
              {works
                ? writes && one.now ? <RunLive runId={one.now} /> : <Waits works="Working it out">{one.now && <Silver id={one.now} works="Working it out" />}</Waits>
                : <Waits says={fault ? "Change a word above and try again." : one.waits ? "Reading the last answer" : promise(form, asks)} />}
              <Behind parts={parts} call={call} />
            </>}
    </Page>
  );
}

const texts = (put: Record<string, unknown>): Sent => Object.fromEntries(Object.entries(put).map(([k, v]) => [k, String(v)]));
const chosenOf = (run: Run) => ((run.input.given as { chosen?: string[] } | undefined)?.chosen ?? []).filter((line) => !line.startsWith("form:"));

/** What the button will do, before there is an answer. */
function promise(form: Form, asks: boolean): string {
  const more = form.writes ? "You see every value once more before anything is changed." : asks ? "An AI takes part in it, so it waits for you." : form.slow ? "It takes minutes. You can leave the page meanwhile." : "";
  return `${form.does}.${more && ` ${more}`}`;
}

/** Two steps that carry the result along, and the page of the feature that uses it. */
function stepsFor(id: string, run: Run): Step[] {
  const next = nextSteps(run).map((n) => ({ name: n.text, to: n.to })), feature = featureOf(id);
  const page = feature && { name: nameOf({ key: feature, title: "" }), to: FEATURE_AT[feature]! };
  return page ? [...next.slice(0, 2), page] : next.slice(0, 3);
}

/** The same with the same values, for an agent. */
function jobFor(form: Form, sent: Sent): Job {
  const { words } = parted(form, sent), agent = KEYS[featureOf(form.id) ?? "gym"].agent;
  const said = words.filter((f) => sent[f.path] && sent[f.path]!.length < 200).map((f) => `${f.label.toLowerCase()} ${sent[f.path]!.replaceAll("\n", ", ")}`);
  return { task: `Use “${form.title}”${said.length ? ` with ${said.join(", ")}` : ""}. Say what came out and what it means for me.`, agent: agent.role.id, effort: agent.effort };
}

/** Before something of the person's own is changed: every value, and one yes. */
function Yes({ form, one, onYes, onBack }: { form: Form; one: ReturnType<typeof useFeature>; onYes: () => void; onBack: () => void }) {
  // The boxes hold figures with their commas and leave out what is empty, as they will be sent.
  const typed = Object.fromEntries(Object.entries(one.sent).filter(([, v]) => v !== ""));
  return (
    <FormContext.Provider value={one.filling}>
      <form className={styles.yes} onSubmit={(e: FormEvent) => { e.preventDefault(); onYes(); }} aria-label="Look over what changes">
        <LookOver capability={form} fields={form.fields} typed={typed} files={one.filling.files} onBack={onBack} />
      </form>
    </FormContext.Provider>
  );
}

function About({ form, asks }: { form: Form; asks: boolean }) {
  return (
    <div className={styles.about}>
      <p>{form.does}.</p>
      <p>{form.writes ? "It changes your own records, after your yes." : "It changes nothing."} {asks ? "An AI takes part in it." : "Code works out every figure."}{form.slow && " It takes minutes."}</p>
      {form.private && <p>What you type here and the results are not encrypted yet: whoever can open the files of this computer can read them. Saved portfolios and files are encrypted, apart from their names.</p>}
    </div>
  );
}
