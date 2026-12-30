import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useNavigate } from "react-router";
import { ApiError } from "../api/client";
import { AnswerView } from "../capability/AnswerView";
import { Legend } from "../capability/Legend";
import { wasAt } from "../guide/hills";
import { answerOf } from "../lib/answer";
import { Icon } from "../lib/Icon";
import { Band, Failed, Loading } from "../lib/States";
import { answerAt } from "../page/answerAt";
import { Block, useTitle } from "../shell/Sheet";
import { exampleOf, type Example } from "./examples";
import { isThere, type Feature, type Used } from "./features";
import styles from "./tour.module.css";
import { tryIt } from "./tryIt";

const MADE_UP = ["synthetic", "fixture"];

/** One feature: what it promises, a real answer, and what is behind it. Every text comes from
 *  core-features.yaml. */
export function FeaturePage({ feature, next }: { feature: Feature; next: Feature | undefined }) {
  useTitle(feature.title);
  const there = isThere(feature);
  useEffect(() => wasAt(feature.key), [feature.key]);
  return (
    <>
      <Block margin={there && <p>“Try it” fills in the values that the service itself suggests. A service that reads your own records, such as your journal, reads them here too.</p>}>
        <nav aria-label="Where you are" className="small"><Link to="/app/tour" viewTransition>Guide</Link></nav>
        <h1>{feature.title}</h1>
        <p className={styles.promise}>{feature.promise}</p>
        {there ? <Try feature={feature} /> : <Band tone="doubt"><p><strong>This is not in your Finbuzz yet.</strong> It is being built.</p></Band>}
      </Block>
      <Picture feature={feature} />
      <Block>
        <div className="two">
          <Points title="You give" lines={feature.give} />
          <Points title="You get" lines={feature.get} />
        </div>
      </Block>
      <Block>
        <h2>How it works</h2>
        <ol className={styles.how}>{feature.how.map((h) => <li key={h}>{h}</li>)}</ol>
      </Block>
      <Block><Points title="Also possible" lines={feature.also} /></Block>
      <Block margin={<p>Each part was looked up in the program itself. A test looks for it again each time.</p>}>
        <h2>Built with</h2>
        <dl className={styles.built}>{feature.built_with.map((b) => <div key={b.name}><dt>{b.name}</dt><dd>{b.why}</dd></div>)}</dl>
      </Block>
      <Block><Points title="Limits" lines={feature.limits} /></Block>
      <Block>
        <h2>Its services</h2>
        <ul className="lines">{feature.services.map((s) => <Service key={s.id} about={s} />)}</ul>
        {next && <p><Link className={styles.next} to={`/app/tour/${next.key}`} viewTransition>Next in the guide: {next.title}</Link></p>}
      </Block>
      <Legend />
    </>
  );
}

function Try({ feature }: { feature: Feature }) {
  const go = useNavigate();
  const run = useMutation({ mutationFn: () => tryIt(feature.key), onSuccess: (to) => void go(to, { viewTransition: true }) });
  const about = feature.services.find((s) => s.id === feature.example);
  if (!about?.there) return null;
  return (
    <>
      <div className="row">
        <button type="button" className="button" disabled={run.isPending} onClick={() => run.mutate()}>{run.isPending ? "Starting the example" : "Try it"}</button>
        <Link className="button second" to={answerAt(feature.example)} viewTransition>With my own values</Link>
        {about.slow && <span className="chip"><Icon name="clock" />Takes minutes</span>}
      </div>
      {feature.first?.there && <p className="small">Needed once before: <Link to={`/app/c/${feature.first.id}`} viewTransition>{feature.first.title}</Link></p>}
      {run.error && <Refused error={run.error} />}
    </>
  );
}

/** What a person has to do first is no fault: the way there stands beside it. */
function Refused({ error }: { error: Error }) {
  const opens = error instanceof ApiError ? error.opens : "";
  if (opens) return <Band tone="doubt"><p>{error.message} <Link to={answerAt(opens)} viewTransition>Open it</Link></p></Band>;
  return <Band tone="loss"><p><strong>The example did not start.</strong> {error.message}</p></Band>;
}

function Picture({ feature }: { feature: Feature }) {
  const { data, isPending, error } = useQuery({ queryKey: ["tour", "example", feature.key], queryFn: () => exampleOf(feature.key), staleTime: Infinity });
  if (isPending) return <Block><Loading what="Reading the example" /></Block>;
  if (error) return <Block><Failed error={error} /></Block>;
  const answer = data && answerOf(data);
  if (!answer) return null;
  return (
    <section className={styles.example} aria-label="Example">
      <Block>
        <div className="row"><span className="chip made-up">Example</span><span>{feature.example_note}</span></div>
        <Shorter example={data} />
      </Block>
      <AnswerView answer={answer} madeUp={MADE_UP.includes(data.result.provenance_kind)} />
    </section>
  );
}

/** What the picture leaves out of the real answer. */
function Shorter({ example: { cut, gone } }: { example: Example }) {
  if (!cut.length && !gone.length) return null;
  const left = [...cut.map(([title, here, all]) => `${title}: ${here} of ${all} lines.`), ...(gone.length ? [`The full answer also has: ${gone.join("; ")}.`] : [])];
  return <p className={`small quiet ${styles.shorter}`}>Shortened. {left.join(" ")}</p>;
}

function Points({ title, lines }: { title: string; lines: string[] }) {
  return <div className={styles.points}><h2>{title}</h2><ul>{lines.map((l) => <li key={l}>{l}</li>)}</ul></div>;
}

function Service({ about }: { about: Used }) {
  if (!about.there) return <li className={styles.soon}><span className="unknown">{about.id}</span><span className="small quiet">not here yet</span></li>;
  return (
    <li>
      <Link className={`line ${styles.service}`} to={`/app/c/${about.id}`} viewTransition>
        <span><strong>{about.title}</strong><span className={styles.about}>{about.does}</span></span>
        <span className="when">{[about.writes ? "Changes your records" : "", about.slow ? "Takes minutes" : ""].filter(Boolean).join(" · ")}</span>
      </Link>
    </li>
  );
}
