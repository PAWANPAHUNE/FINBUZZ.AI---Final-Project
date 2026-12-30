import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, ScrollRestoration, useLocation, useNavigation } from "react-router";
import { api } from "../api/client";
import type { Shell as About } from "../api/types";
import { AskBar } from "../ask/AskBar";
import { Guide } from "../first/Guide";
import { EXAMPLE } from "../first/visit";
import { Icon } from "../lib/Icon";
import { Core } from "../metal/Core";
import { Room } from "../metal/Room";
import { useLookedAt } from "../workspaces/portfolios";
import { FOOT, PLACES, placeOf, SET, type Page } from "./menu";

const LOOK_AGAIN_MS = 15_000;
/** Here the whole ask bar stands, and the page keeps its place free. Elsewhere it rests in the corner. */
const WITH_BAR = ["/app", "/app/agents"];
/** On a phone these stand in the row at the foot; the others behind "More", which is lit for them. */
const IN_TRAY = [PLACES[0]!, PLACES[1]!, PLACES[3]!];
const [WAITING, STOP, SETTINGS] = FOOT as [Page, Page, Page];

/** What stands around every page: the room with its light, the six places, what the person must not
 *  miss, and the ask bar. */
export function Shell() {
  const about = useQuery({ queryKey: ["shell"], queryFn: api.shell, refetchInterval: LOOK_AGAIN_MS, refetchOnWindowFocus: "always" });
  const [more, setMore] = useState(false), [asking, setAsking] = useState(false);
  const sheet = useRef<HTMLElement>(null);
  const path = useLocation().pathname, first = useRef(path);
  const looksAt = useLookedAt();
  const loading = useNavigation().state !== "idle";
  const place = placeOf(path), within = place ?? (path.startsWith(SET.to) ? SET : undefined), bar = WITH_BAR.includes(path.replace(/\/+$/, ""));

  useEffect(() => {
    setMore(false);
    // A screen reader and the keyboard go to the new page, except on the first one.
    if (first.current !== path) sheet.current?.focus({ preventScroll: true });
    first.current = path;
  }, [path]);

  // On a phone the pages of a place are a row that one pulls: the open one stands in sight, also
  // after the letters and the mark of the portfolio have come and moved the row.
  const madeUp = about.data?.made_up || looksAt === EXAMPLE;
  useEffect(() => {
    let gone = false;
    const show = () => { if (!gone) document.querySelector(".under nav [aria-current]")?.scrollIntoView?.({ block: "nearest", inline: "center" }); };
    show();
    void document.fonts?.ready.then(show);
    return () => { gone = true; };
  }, [path, madeUp]);

  return (
    <>
      <Room />
      <a className="skip" href="#sheet">Go to the page itself</a>
      <header className="top">
        <NavLink className="brand" to="/app" end viewTransition>Finbuzz</NavLink>
        <nav className="places" aria-label="Places">
          <ul>{PLACES.map((p) => <li key={p.to}><Link to={p.to} aria-current={place === p ? "page" : undefined} title={p.asks} viewTransition>{p.name}</Link></li>)}</ul>
        </nav>
        {madeUp && <span className="chip made-up on-phone">Made-up holdings</span>}
        <ul className="foot">
          <li><NavLink to={WAITING.to} viewTransition className={about.data?.waiting ? "waits" : undefined}><span><span className="more-words">Waiting for </span><span className="your-yes">your yes</span></span><Count about={about.data} /></NavLink></li>
          <li><NavLink to={STOP.to} viewTransition>{STOP.name}</NavLink></li>
          <li><Link to={SETTINGS.to} aria-current={within === SET && !path.startsWith(STOP.to) ? "page" : undefined} viewTransition>{SETTINGS.name}</Link></li>
        </ul>
      </header>
      <div className="under">
        {within && within.pages.length > 1 && (
          <nav aria-label={`Pages of ${within.name}`}>
            <ul>{within.pages.map((p) => <li key={p.to}><NavLink to={p.to} end={p.to === within.to} viewTransition>{p.name}</NavLink></li>)}</ul>
          </nav>
        )}
        <div className="state">
          {about.error && <span className="chip loss" role="status"><Icon name="alert" />No connection</span>}
          {about.data?.stop === "stopped" && <span className="chip loss"><Icon name="stop" />Orders are stopped</span>}
          {madeUp && <span className="chip made-up">Made-up holdings</span>}
        </div>
      </div>
      <main className={`sheet ${bar ? "" : "to-foot"}`} id="sheet" tabIndex={-1} ref={sheet} aria-busy={loading}><Guide /><Outlet /></main>
      {bar && <div className="foot-fade" aria-hidden="true" />}
      <AskBar open={asking} onOpen={setAsking} small={!bar} />
      {more && <Everything about={about.data} />}
      <nav className="tray" aria-label="Places, short">
        <Short page={PLACES[0]!} is={place === PLACES[0]} />
        <Short page={PLACES[1]!} is={place === PLACES[1]} />
        <button type="button" className="tray-core" aria-expanded={asking} onClick={() => { setMore(false); setAsking(!asking); }}><Core size={62} state={asking ? "thinks" : "rests"} /><span className="sr">Ask, or give a job</span></button>
        <Short page={PLACES[3]!} is={place === PLACES[3]} />
        <button type="button" aria-expanded={more} aria-controls="everything" aria-current={!asking && within && !IN_TRAY.includes(within) ? "true" : undefined} onClick={() => setMore(!more)}>
          <Icon name={more ? "cross" : "more"} />{more ? "Close" : "More"}<Count about={more ? undefined : about.data} />
        </button>
      </nav>
      <ScrollRestoration />
    </>
  );
}

// `Link`, not `NavLink`: that one marks only its own address, and a place holds many.
const Short = ({ page, is }: { page: Page; is: boolean }) => (
  <Link to={page.to} aria-current={is ? "page" : undefined} viewTransition><Icon name={page.icon} />{page.name}</Link>
);

/** On a phone: every place with its pages. */
function Everything({ about }: { about: About | undefined }) {
  return (
    <div className="everything" id="everything">
      {PLACES.slice(1).map((p, n) => (
        <section key={p.to} className="arrive" style={{ "--n": n }}>
          <h2><NavLink to={p.to} end viewTransition>{p.name}</NavLink></h2>
          <ul>{p.pages.filter((one) => one.to !== p.to).map((one) => <li key={one.to}><NavLink to={one.to} viewTransition>{one.name}</NavLink></li>)}</ul>
        </section>
      ))}
      <section className="arrive" style={{ "--n": PLACES.length }}>
        <ul>{FOOT.map((p) => <li key={p.to}><NavLink to={p.to} end viewTransition>{p.name}{p === WAITING && <Count about={about} />}</NavLink></li>)}</ul>
      </section>
    </div>
  );
}

function Count({ about }: { about: About | undefined }) {
  if (!about) return null;
  if (!about.waiting) return <span className="count none">0</span>;
  return <span className="count">{about.waiting}</span>;
}
