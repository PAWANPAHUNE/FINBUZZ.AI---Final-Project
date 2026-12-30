import type { Answer, Value } from "../api/types";
import { figure, percent } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { isNumber } from "../capability/words";
import styles from "./workspaces.module.css";

/** `data.limits` of portfolio.health, as limits.py writes it. */
export interface Limit {
  label: string;
  status: "ok" | "broken" | "not verified";
  known: string | null;
  worst: string | null;
  why: string;
  limit: { what: string; name: string; least: string | null; most: string | null };
}

const ORDER = { broken: 0, "not verified": 1, ok: 2 };
const STATE = { broken: ["loss", "alert", "Broken"], "not verified": ["doubt", "broken", "Not verified"], ok: ["gain", "check", "Kept"] } as const;
/** A usual mark is nobody's rule, so passing it breaks nothing. */
const USUAL = { ...STATE, broken: ["doubt", "alert", "Outside"], ok: ["", "check", "Inside"] } as const;
const LARGEST = ["one_holding", "one_sector"];

/** The broken ones first. */
export const limitsOf = (answer: Answer | null | undefined): Limit[] =>
  [...((answer?.data.limits as Limit[] | undefined) ?? [])].sort((a, b) => ORDER[a.status] - ORDER[b.status]);

/** False: the person has set none, so these are only marks that many people use. */
export const areOwn = (answer: Answer | null | undefined): boolean => answer?.data.own_limits === true;

/** "every single sector: at most 35%" as its two halves. */
export function halves({ label }: Limit): [string, string] {
  const at = label.lastIndexOf(": ");
  const name = at < 0 ? label : label.slice(0, at);
  return [name.replace(/^./, (c) => c.toUpperCase()), at < 0 ? "" : label.slice(at + 2)];
}

const inUnit = (limit: Limit, value: Value) => (limit.limit.what === "number_of_holdings" ? figure(Number(value)) : percent(value));

/** Where it stands now. What is not known for certain is said as the two ends. */
export function standing(limit: Limit): string {
  const { known, worst, why } = limit;
  if (!isNumber(known)) return why ? why.replace(/^./, (c) => c.toUpperCase()) : "Not known";
  if (isNumber(worst) && Number(worst) !== Number(known)) return `Between ${inUnit(limit, known)} and ${inUnit(limit, worst)}`;
  return `${LARGEST.includes(limit.limit.what) ? "The largest is" : "Now"} ${inUnit(limit, known)}`;
}

export function Limits({ limits, own }: { limits: Limit[]; own: boolean }) {
  return (
    <ul className={`limit-list ${styles.limits}`}>
      {limits.map((one) => {
        const [name, rule] = halves(one), [tone, icon, word] = (own ? STATE : USUAL)[one.status];
        return (
          <li className="limit-row" key={one.label}>
            <span>
              <strong>{name}: {own ? <span className="yours">{rule}</span> : rule}</strong><br />
              <span className="quiet">{standing(one)}</span>
            </span>
            <span className="sb"><Scale limit={one} own={own} /></span>
            <span className={`chip ${tone}`}><Icon name={icon} />{word}</span>
          </li>
        );
      })}
    </ul>
  );
}

const STEPS = 8, ROOM = 1.35;

/** How far a figure is from its limit. The figure itself stands beside it in words. */
function Scale({ limit: { known, worst, limit }, own }: { limit: Limit; own: boolean }) {
  if (!isNumber(known)) return null;
  const now = Number(isNumber(worst) ? worst : known);
  const [least, most] = [limit.least, limit.most].map((v) => (v === null ? null : Number(v)));
  const end = Math.max(most ?? 0, least ?? 0, now) * (now > (most ?? least ?? 0) ? 1.1 : ROOM) || 1;
  const at = (value: number) => Number(((value / end) * 100).toFixed(2));
  const full = Math.min(now, most ?? now), step = (most ?? least ?? end) / STEPS || 1;
  const parts = Array.from({ length: Math.ceil(full / step - 1e-9) }, (_, n) => [n * step, Math.min((n + 1) * step, full)] as const);
  return (
    <svg className={own ? "scale" : `scale ${styles.usual}`} viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true">
      <line className="base" x1="0" x2="100" y1="8" y2="8" />
      {parts.map(([from, to], n) => <rect key={n} className={n % 2 ? "open" : "solid"} x={at(from)} y="2" width={at(to - from)} height="6" />)}
      {most != null && now > most && <rect className="over" x={at(most)} y="2" width={at(now - most)} height="6" />}
      {[least, most].map((v, n) => v != null && <line key={n} className="limit" x1={at(v)} x2={at(v)} y1="-2" y2="12" />)}
    </svg>
  );
}

/** Where a value lies between two ends: the last close in its year. */
export function Between({ low, high, now }: { low: number; high: number; now: number }) {
  if (!(high > low)) return null;
  const at = Math.min(100, Math.max(0, ((now - low) / (high - low)) * 100)).toFixed(2);
  return (
    <svg className="scale" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true">
      <line className="base" x1="0" x2="100" y1="8" y2="8" />
      {Array.from({ length: 10 }, (_, n) => <rect key={n} className={n % 2 ? "open" : "solid"} x={n * 10} y="2" width="10" height="6" />)}
      <line className="now" x1={at} x2={at} y1="-2" y2="12" />
    </svg>
  );
}
