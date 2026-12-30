import type { Field } from "../api/types";
import { useFilling } from "../capability/form";
import { asText, spoken, type Sent } from "../capability/typed";
import { Blank, ChoiceWord, Word } from "../page/Sentence";

/* An order of a practice account, said as one sentence. Its figures go to the server as they were
   typed: it reads them, asks the check before a trade, and says what is wrong at the word it speaks of. */

const ONLY_BUY = /^(give_up$|rules\.)/;

/** The answers to rules and the price to give up are not asked for a sale, a price only where it counts. */
export const orderOf = (typed: Sent, account: string): Sent =>
  Object.fromEntries(Object.entries({ ...typed, account }).filter(([k]) => !(typed.side === "sell" && ONLY_BUY.test(k)) && !(k === "price" && (typed.kind ?? "market") === "market")));

const SIDES = [{ name: "", choices: [{ value: "buy", text: "buy" }, { value: "sell", text: "sell" }] }];
const KINDS = [{ name: "", choices: [{ value: "market", text: "at the next opening" }, { value: "limit", text: "at my price or better" }, { value: "stop", text: "once the price reaches mine" }] }];

export function OrderWords({ shares, currency }: { shares: [symbol: string, name: string][]; currency: string }) {
  const { typed, put } = useFilling(), symbol = typed.symbol ?? "", sells = typed.side === "sell";
  const known = shares.some(([s]) => s === symbol) ? shares : [[symbol, symbol] as [string, string], ...shares];
  const choices = known.filter(([s]) => s).map(([value, name]) => ({ value, text: name })).sort((a, b) => a.text.localeCompare(b.text));
  const kind = typed.kind || "market";
  return (
    <>
      I <ChoiceWord name="Buy or sell" value={sells ? "sell" : "buy"} groups={SIDES} put={(to) => put("side", to)} /> <Blank path="quantity" name="Number of shares" empty="how many" /> shares of{" "}
      {shares.length ? <ChoiceWord name="Share" value={symbol} groups={[{ name: "", choices }]} put={(to) => put("symbol", to)} /> : <Word name="Share" empty="a symbol" value={symbol} put={(to) => put("symbol", to.toUpperCase())} />}{" "}
      <ChoiceWord name="When" value={kind} groups={KINDS} put={(to) => put("kind", to)} />
      {kind !== "market" && <> of <Blank path="price" name="My price" before={currency} empty="a price" /></>}
      {!sells && <> and give up at <Blank path="give_up" name="Price at which you give up" before={currency} empty="a price" /></>}, because <Word name="Why" wide value={typed.why ?? ""} put={(to) => put("why", to)} empty="my reason" />.
    </>
  );
}

const RULE: Record<string, string> = { followed: "I keep it", not_applicable: "it does not apply here", exception: "I make an exception" };

/** The person's own rules, each with a word whether this order keeps it. */
export function OwnRules({ rules }: { rules: Field[] }) {
  const { typed, put } = useFilling();
  if (typed.side === "sell") return null;
  return rules.map((rule) => {
    const answer = rule.fields?.find((f) => f.name === "answer"), note = rule.fields?.find((f) => f.name === "note");
    if (!answer) return null;
    const said = typed[answer.path] ?? "";
    return (
      <p key={rule.path}>
        My rule “{rule.label}”: <ChoiceWord name={rule.label} value={said} put={(to) => put(answer.path, to)}
          groups={[{ name: "", choices: [{ value: "", text: "not answered yet" }, ...(answer.options ?? []).map((o) => ({ value: asText(o), text: RULE[asText(o)] ?? spoken(o) }))] }]} />
        {note && said === "exception" && <>, because <Word name={`Why, for an exception from: ${rule.label}`} value={typed[note.path] ?? ""} put={(to) => put(note.path, to)} empty="my reason" /></>}
      </p>
    );
  });
}
