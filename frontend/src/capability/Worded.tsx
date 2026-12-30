import { Fragment, type ReactNode } from "react";
import type { Field, Form } from "../api/types";
import { Blank, ListWord, OpenWord } from "../page/Sentence";
import { leaves, asText, ungrouped, type Sent } from "./typed";
import { lower } from "./shape";
import { UNITS } from "./words";
import { unitOf } from "./form";

/* The boxes of any service as one sentence: what is needed, and what stands there already. All the
   others are one press away under "Set more". */

const WORDS = 5;
const SIMPLE = new Set<string>(["text", "number", "date", "choice", "portfolio", "account", "idea"]);
const TABLES = new Set<string>(["rows", "lines", "rules", "cards", "several", "long"]);
const AN_ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/, NO_ID = /^[0-]+$/;

export interface Parted {
  /** They stand in the sentence. */
  words: Field[];
  /** They are needed and too large for a sentence, so they stand under it as they are. */
  under: Field[];
}

/** Which boxes are said. Those of a group belong together and stay under "Set more", as long as they need nothing. */
export function parted(form: Pick<Form, "fields">, sent: Sent): Parted {
  // "chosen" holds lines that code writes for a strategy. It is no word of the person's.
  const all = leaves(form.fields).filter((f) => f.path !== "chosen"), empty = (f: Field) => !(sent[f.path] ?? "");
  const own = (f: Field) => f.widget !== "tick" && !empty(f) && ungrouped(sent[f.path]!) !== asText(f.usual) && !(f.name === "market" && sent[f.path] === "IN");
  // Of several orders the first one is said. Its boxes are "orders.0.symbol".
  const cards = new Set(form.fields.filter((f) => f.widget === "cards" && f.must).map((f) => f.path));
  const alone = (f: Field) => f.path === f.name || (f.must && cards.has(f.path.split(".")[0]!) && f.path.split(".")[1] === "0");
  const under = all.filter((f) => alone(f) && (f.widget === "file" ? f.must || all.length < 4 : f.must && empty(f) && TABLES.has(f.widget)));
  const can = all.filter((f) => !under.includes(f) && f.widget !== "file" && f.widget !== "tick");
  const must = can.filter((f) => f.must && alone(f)), more = can.filter((f) => !must.includes(f) && alone(f) && own(f));
  const chosen = new Set([...must, ...more].slice(0, Math.max(WORDS, Math.min(must.length, WORDS + 3))));
  // A form of which nothing is needed says its first two boxes, so that one sees what can be changed.
  if (!chosen.size && !under.length) for (const f of can.filter((f) => alone(f) && SIMPLE.has(f.widget)).slice(0, 2)) chosen.add(f);
  return { words: can.filter((f) => chosen.has(f)), under };
}

export function Words({ form, sent, onMore }: { form: Form; sent: Sent; onMore: () => void }): ReactNode {
  const { words } = parted(form, sent);
  if (!words.length) return `${form.does}.`;
  return words.map((f, n) => (
    <Fragment key={f.path}>{n > 0 && (n === words.length - 1 ? " and " : ", ")}<span {...(f.help && { title: f.help })}>{n ? lower(f.label) : f.label}</span>{" "}<One field={f} text={sent[f.path] ?? ""} onMore={onMore} />{n === words.length - 1 && "."}</Fragment>
  ));
}

function One({ field, text, onMore }: { field: Field; text: string; onMore: () => void }) {
  const lines = text.split("\n").filter((l) => l.trim());
  if (AN_ID.test(text) && field.widget === "text") return <OpenWord onOpen={onMore}>{NO_ID.test(text.replace("-4000-8000", "")) ? "none chosen yet" : "the one you came from"}</OpenWord>;
  if (field.widget === "list" && lines.length <= 5) return <ListWord path={field.path} name={field.label} empty="any" />;
  if (!SIMPLE.has(field.widget) && (lines.length > 1 || field.widget !== "long")) return <OpenWord onOpen={onMore}>{countOf(field, lines.length)}</OpenWord>;
  const unit = unitOf(field), sign = UNITS[unit];
  // The box of a figure says its unit itself.
  return <Blank path={field.path} name={field.label} empty={field.must ? "…" : "any"} {...(field.widget !== "number" && sign && { before: sign })} />;
}

/** "2 rows". The heads of a table are one line of its text. */
function countOf(field: Field, lines: number): string {
  const n = field.widget === "rows" ? Math.max(0, lines - 1) : lines;
  return n === 0 ? "none" : n === 1 ? "one entry" : `${n} entries`;
}
