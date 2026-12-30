import { useMutation } from "@tanstack/react-query";
import { useId, useRef } from "react";
import { api } from "../api/client";
import type { Field } from "../api/types";
import { answerOf, isOpen } from "../lib/answer";
import { Icon } from "../lib/Icon";
import type { Naming } from "./Box";
import styles from "./capability.module.css";
import { useFilling } from "./form";

const LOOK_MS = 300;
const MOST_LOOKS = 100;

interface Instrument { symbol: string; name: string; market: string; kind: string }

/** The symbol of a share. Who knows only the name looks it up, with the service "Find an instrument". */
export function SymbolBox({ field, naming }: { field: Field; naming: Naming }) {
  const { typed, put, market } = useFilling();
  const box = useRef<HTMLInputElement>(null);
  const list = useId();
  const text = typed[field.path] ?? "";
  const look = useMutation({ mutationFn: search });
  // In a list of records the market stands in the record, not in the form.
  const inMarket = "market" in typed;
  const choose = (found: Instrument) => {
    put(field.path, found.symbol);
    if (inMarket) put("market", found.market);
    look.reset();
    box.current?.focus();
  };
  const found = inMarket ? look.data : look.data?.filter((i) => i.market === market);
  return (
    <div className={styles.symbol} onKeyDown={(e) => { if (e.key === "Escape" && look.data) { e.stopPropagation(); look.reset(); box.current?.focus(); } }}>
      <span className={styles.beside}>
        <input ref={box} className="input" autoComplete="off" autoCapitalize="characters" spellCheck={false} value={text} onChange={(e) => { put(field.path, e.target.value); if (look.data || look.error) look.reset(); }} {...naming} />
        <button type="button" className="button second" disabled={!text.trim() || look.isPending} onClick={() => look.mutate(text.trim())} aria-controls={list}>
          <Icon name="search" />{look.isPending ? "Looking" : "Find"}
        </button>
      </span>
      <div id={list} aria-live="polite">
        {look.error && <span className="fault"><Icon name="alert" />{look.error.message}</span>}
        {found?.length === 0 && <span className="small quiet">Nothing is known by that name.</span>}
        {!!found?.length && (
          <ul className={`found ${styles.matches}`}>
            {found.map((i) => (
              <li key={`${i.market}:${i.symbol}`}>
                <button type="button" onClick={() => choose(i)}><strong>{i.symbol}</strong><small>{i.name}, {i.kind}, {i.market}</small></button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

async function search(text: string): Promise<Instrument[]> {
  const { id } = await api.start("data.find", { text });
  for (let n = 0; n < MOST_LOOKS; n++) {
    const run = await api.run(id);
    if (!isOpen(run)) {
      const answer = answerOf(run);
      if (!answer) throw new Error(run.reason || run.state);
      return ((answer.data.found ?? []) as Instrument[]).filter((i) => i.symbol);
    }
    await new Promise((done) => setTimeout(done, LOOK_MS));
  }
  throw new Error("The search takes too long. Type the symbol itself");
}
