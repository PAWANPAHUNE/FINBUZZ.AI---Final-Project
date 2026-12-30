import { createContext, useContext, type ReactNode } from "react";
import { Link } from "react-router";
import type { Value } from "../api/types";
import { change, direction, figure, NOT_KNOWN } from "../lib/figures";
import { Asset, isAsset } from "../lib/Asset";
import { isChange, isNumber, UNITS } from "./words";

/** The services that exist, by their id with their title, so that a name of one can be a link. */
export const Services = createContext<ReadonlyMap<string, string>>(new Map());

const UUID = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}";
const ID = new RegExp(`^${UUID}$`);
const FILE = new RegExp(`^/files/${UUID}$`);
const NOTE = /^[0-9a-f]{8}$/;
const BOTH = /^([0-9a-f]{8}) and ([0-9a-f]{8})$/;
const SKILL = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const SYMBOL = /^[A-Z0-9][A-Z0-9&.^=_-]{0,39}$/;
const PAGE = /^https:\/\/[^\s"'<>]{4,1000}$/;
const CODE = /^[A-Z]{2,}(_[A-Z]{2,})+$/;
const DECISION = /^[A-Z]{2,}( [A-Z]{2,})*$/;
const INNER = /^[a-z]+(_[a-z]+)+$/;
const NAMES = /^[a-z][a-z0-9_.-]*(, [a-z][a-z0-9_.-]*)*$/;
const SYMBOLS = ["Symbol", "Matched to"];
const ELSEWHERE = ["US", "CRYPTO", "FX", "GLOBAL"];
/** What an empty end means. Any other empty value is "not known". */
const NO_END: Record<string, string> = { To: "still holds", Until: "still holds", "True until": "still holds", "Left the exchange": "" };
/** A state in one word gets its colour beside the word. */
const STATES: Record<string, string> = { broken: "loss", failed: "loss", ok: "gain", kept: "gain", passed: "gain", "not verified": "doubt", "not checked": "doubt", "not known": "doubt" };
const LONGEST_ADDRESS = 60;

export interface CellProps {
  value: Value | undefined;
  /** The label of the fact or the head of the column: it decides where a value leads. */
  name?: string;
  unit?: string;
  market?: string;
}

/** One value of an answer as a person reads it, and where it leads (web/leads.cell on the server).
 *  A link carries an id, a symbol or a market and nothing else. */
export function Cell({ value, name = "", unit = "", market = "IN" }: CellProps): ReactNode {
  const services = useContext(Services);
  if (value === null || value === undefined) {
    const end = NO_END[name];
    return end === undefined ? <span className="unknown">{NOT_KNOWN}</span> : end;
  }
  if (isNumber(value) && isChange(name)) {
    const way = direction(value);
    return <span className={way > 0 ? "gain" : way < 0 ? "loss" : undefined}>{change(value, unit)}</span>;
  }
  if (typeof value !== "string" || unit) {
    const shown = figure(value, unit);
    return shown === NOT_KNOWN ? <span className="unknown">{shown}</span> : shown;
  }
  if (name === "Kind" && isAsset(value)) return <Asset kind={value} />;
  if (name === "Unit") return UNITS[value] ?? value;
  const tone = STATES[value];
  if (name === "State" && tone) return <span className={`chip ${tone}`}>{value}</span>;
  if (PAGE.test(value)) {
    return <a href={value} target="_blank" rel="noreferrer noopener">{value.length > LONGEST_ADDRESS ? `${value.slice(0, LONGEST_ADDRESS - 1)}…` : value}</a>;
  }
  if (name === "Address" && FILE.test(value)) return <a href={value}>open</a>;
  if (name === "Idea" && ID.test(value)) return <To id="journal.idea" with={{ idea: value }}>{value.slice(0, 8)}</To>;
  if (name === "Into the journal" && ID.test(value)) return <To id="journal.from_file" with={{ file: value }}>choose what to take over</To>;
  if (name === "Note" && NOTE.test(value)) return <To id="memory.history" with={{ note: value }}>{value}</To>;
  const both = name === "Ids" && BOTH.exec(value);
  if (both) {
    const [, first = "", second = ""] = both;
    return (
      <>
        <To id="memory.history" with={{ note: first }}>{first}</To> and <To id="memory.history" with={{ note: second }}>{second}</To>,
        or <To id="memory.both_right" with={{ first, second }}>both are right</To>
      </>
    );
  }
  if (name === "Skill" && SKILL.test(value)) return <a href={`/skills/${value}`}>{value}</a>;
  if (SYMBOLS.includes(name) && SYMBOL.test(value)) {
    return <To id="data.prices" with={{ symbol: value, ...(ELSEWHERE.includes(market) ? { market } : {}) }}>{value}</To>;
  }
  if (CODE.test(value) || (name === "Decision" && DECISION.test(value))) return value[0] + value.slice(1).toLowerCase().replaceAll("_", " ");
  if (value.includes(".") && NAMES.test(value)) {
    return value.split(", ").map((one, n) => (
      <span key={n}>{n > 0 && ", "}{services.has(one) ? <To id={one}>{services.get(one)}</To> : one}</span>
    ));
  }
  // "top_risk" is a name from the code.
  if (INNER.test(value)) return value[0]!.toUpperCase() + value.slice(1).replaceAll("_", " ");
  return figure(value);
}

function To({ id, with: carried = {}, children }: { id: string; with?: Record<string, string>; children: ReactNode }) {
  const query = new URLSearchParams(carried).toString();
  return <Link to={`/app/c/${id}${query && `?${query}`}`} viewTransition>{children}</Link>;
}
