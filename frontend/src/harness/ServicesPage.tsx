import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, type CSSProperties } from "react";
import { Link, useViewTransitionState } from "react-router";
import { api } from "../api/client";
import type { Capability, Service } from "../api/types";
import { search } from "../capability/search";
import { wantsStill } from "../land/view";
import { number } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Empty, Failed, Loading } from "../lib/States";
import { useUrlState } from "../lib/useUrlState";
import { Page } from "../page/Page";
import styles from "./places.module.css";
import { useTyped } from "./useTyped";

/** Whether a service takes minutes or is switched off. The list of the server does not say it. */
interface Mark { slow: boolean; off: string }
const AT_ONCE = 4;
const anchor = (s: Service) => s.name.toLowerCase().replace(/[^a-z]+/g, "-");

/** Everything that an agent, and the person, can use: each service is a bead, each group a cluster,
 *  and under them stand the services of the one that was pressed. A word in the box looks through all of them at once. */
export function ServicesPage() {
  const services = useQuery({ queryKey: ["services"], queryFn: api.services });
  const [asked, setAsked] = useTyped(), [of, setOf] = useUrlState("of");
  const every = services.data ?? [], total = every.reduce((n, s) => n + s.capabilities.length, 0);
  const found = useMemo(() => search(asked, services.data ?? []), [asked, services.data]);
  const looks = !!asked.trim(), count = found.reduce((n, s) => n + s.capabilities.length, 0);
  const chosen = every.find((s) => anchor(s) === of);
  const lit = new Set(looks ? found.flatMap((s) => s.capabilities.map((c) => c.id)) : []);
  const shown = looks ? found : chosen ? [chosen] : [];
  const ids = shown.flatMap((s) => s.capabilities.map((c) => c.id));
  const marks = useQuery({ queryKey: ["services", "marks", ids.join(" ")], queryFn: () => marksOf(ids), enabled: ids.length > 0 && ids.length < 60, staleTime: Infinity });
  const hits = new Map(found.map((s) => [s.name, s.capabilities.length]));
  // On a phone the groups fill the screen: what was pressed comes into view.
  const list = useRef<HTMLDivElement>(null), pressed = useRef(false);
  useEffect(() => {
    if (!pressed.current) return;
    pressed.current = false;
    if (list.current!.getBoundingClientRect().top > innerHeight * 0.75) list.current!.scrollIntoView({ block: "start", behavior: wantsStill() ? "auto" : "smooth" });
  }, [of]);
  return (
    <Page question="What can my agents use?" title="Services" close says={total ? `${number(total)} services. What changes your records needs your yes.` : undefined}>
      <div className={`${styles.look} arrive`} style={{ "--n": 5 }}>
      <div className={styles.search}>
        <Icon name="search" />
        <input className="input" type="search" aria-label="Find a service" placeholder="tax, position size, gold" value={asked} onChange={(e) => setAsked(e.target.value)} />
        <span className="quiet" role="status">{looks && services.data && `${number(count)} found`}</span>
      </div>
      <p className={styles.key}><span><i />Reads and works out</span><span><i data-yours="" />Changes your records</span></p>
      </div>
      {services.isPending && <Loading what="Reading the services" />}
      {services.error && <Failed error={services.error} again={() => void services.refetch()} />}
      {services.data && (
        <>
        <svg className={styles.paints} aria-hidden="true">
          <radialGradient id="bead-silver" cx=".34" cy=".26" r=".8"><stop offset="0" /><stop offset=".45" /><stop offset="1" /></radialGradient>
          <radialGradient id="bead-yours" cx=".34" cy=".26" r=".8"><stop offset="0" /><stop offset=".45" /><stop offset="1" /></radialGradient>
        </svg>
        <ul className={styles.field} aria-label="Groups of services">
          {every.filter((s) => !looks || hits.has(s.name)).map((s, n) => {
            const many = hits.get(s.name) ?? 0;
            return (
              <li key={s.name} className="arrive" style={{ "--n": 5 + n * 0.15 } as CSSProperties}>
                <button type="button" aria-pressed={!looks && s === chosen} onClick={() => { pressed.current = true; setAsked(""); setOf(anchor(s)); }}>
                  <Beads of={s} lit={looks ? lit : null} />
                  <span>{s.name} <span className="n">{many}<span className="sr"> services</span></span></span>
                </button>
              </li>
            );
          })}
        </ul>
        </>
      )}
      {services.data && looks && count === 0 && <Empty title="No service has these words."><p>Try one word, such as “tax” or “gold”. Or <Link to="/app/ask" viewTransition>ask in your own words</Link>.</p></Empty>}
      <div ref={list} className={styles.groups}>
        {shown.map((s) => (
          <section key={s.name} className={styles.group}>
            <h2>{s.name}</h2>
            <ul>{s.capabilities.map((c) => <Line key={c.id} about={c} mark={marks.data?.[c.id]} />)}</ul>
          </section>
        ))}
      </div>
    </Page>
  );
}

/** One bead for each service of a group, laid like the seeds of a sunflower: silver only reads and
 *  works out, amber changes what is the person's. */
const STEP = 7.1, BEAD = 5.4, HALF = 48, TURN = Math.PI * (3 - Math.sqrt(5));
function Beads({ of, lit }: { of: Service; lit: Set<string> | null }) {
  const small = Math.min(1, (HALF - BEAD) / (STEP * Math.sqrt(of.capabilities.length)));
  return (
    <svg viewBox={`${-HALF} ${-HALF} ${2 * HALF} ${2 * HALF}`} aria-hidden="true">
      {of.capabilities.map((c, n) => {
        const far = STEP * small * Math.sqrt(n + 0.5), at = n * TURN;
        return <circle key={c.id} cx={Math.cos(at) * far} cy={Math.sin(at) * far} r={BEAD * small} data-yours={c.writes || undefined} data-lit={lit ? lit.has(c.id) : undefined}><title>{c.title}</title></circle>;
      })}
    </svg>
  );
}

function Line({ about, mark }: { about: Capability; mark: Mark | undefined }) {
  const to = `/app/c/${about.id}`, going = useViewTransitionState(to);
  const words = [mark?.off && `Switched off: ${mark.off}`, about.writes && "Changes your records", about.private && "Reads what is yours", mark?.slow && "Takes minutes"].filter(Boolean) as string[];
  return (
    <li>
      <Link to={to} viewTransition>
        <b className={going ? styles.name : undefined}>{about.title}</b>
        <span>{about.does}.</span>
        {words.length > 0 && <em data-yours={about.writes ? "" : undefined}>{words.map((w, n) => (n ? w.toLowerCase() : w)).join(", ")}</em>}
      </Link>
    </li>
  );
}

async function marksOf(ids: string[]): Promise<Record<string, Mark>> {
  const found: Record<string, Mark> = {}, left = [...ids];
  const one = async () => {
    for (let id = left.shift(); id; id = left.shift()) {
      try {
        const { slow, off } = await api.form(id);
        found[id] = { slow, off };
      } catch {
        // Without its mark the service still stands in the list, and its own page says the rest.
      }
    }
  };
  await Promise.all(Array.from({ length: AT_ONCE }, one));
  return found;
}
