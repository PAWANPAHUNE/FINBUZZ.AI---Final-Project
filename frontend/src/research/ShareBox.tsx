import { useQuery } from "@tanstack/react-query";
import { useDeferredValue, useId, useState, type KeyboardEvent } from "react";
import { api } from "../api/client";
import type { Named } from "../api/types";
import { Icon } from "../lib/Icon";
import { symbolOf } from "../workspaces/ShareParts";
import styles from "./research.module.css";

const FEWEST_LETTERS = 2;

/** Finds a share by its name or its symbol, while one types. Only the lists on this Mac are read, so
 *  nobody outside learns what is typed. */
export function ShareBox({ onPick, label = "Another share", big, start = "" }: { onPick: (symbol: string, market: string) => void; label?: string; big?: boolean; start?: string }) {
  const [typed, setTyped] = useState(start), [at, setAt] = useState(0), [open, setOpen] = useState(false);
  const list = useId(), text = useDeferredValue(typed.trim()), asks = text.length >= FEWEST_LETTERS;
  const { data, isFetching } = useQuery({ queryKey: ["names", "find", text], enabled: asks, staleTime: Infinity, queryFn: () => api.findNames(text), placeholderData: (before) => before });
  const found = asks ? (data ?? []).filter((n) => n.kind !== "index") : [];
  // Who types a symbol that no list on this Mac holds may still open it.
  const symbol = symbolOf(typed), own: Named | null = !found.length && !isFetching && symbol ? { symbol, name: `Open ${symbol} all the same`, kind: "", market: "IN" } : null;
  const lines = own && asks ? [own] : found;
  const pick = (one: Named | undefined) => {
    if (!one) return;
    setTyped("");
    setOpen(false);
    onPick(one.symbol, one.market);
  };
  const press = (e: KeyboardEvent) => {
    if (e.key === "Escape") setOpen(false);
    else if (e.key === "Enter") { e.preventDefault(); pick(lines[at] ?? lines[0]); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setAt((now) => (lines.length ? (now + (e.key === "ArrowDown" ? 1 : -1) + lines.length) % lines.length : 0));
    }
  };
  const shown = open && asks && lines.length > 0;
  return (
    <div className={`${styles.box} ${big ? styles.big : ""}`} role="search" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false); }}>
      <Icon name="search" />
      <input
        className="input" type="text" role="combobox" aria-label={label} placeholder={label} autoComplete="off" spellCheck={false} aria-expanded={shown} aria-controls={list} aria-autocomplete="list"
        aria-activedescendant={shown ? `${list}-${Math.min(at, lines.length - 1)}` : undefined} value={typed} onFocus={() => setOpen(true)} onKeyDown={press}
        onChange={(e) => { setTyped(e.target.value); setAt(0); setOpen(true); }}
      />
      <ul id={list} role="listbox" aria-label="Shares found" className={`found ${styles.found}`} hidden={!shown} onMouseDown={(e) => e.preventDefault()}>
        {lines.map((n, k) => (
          <li key={`${n.market}:${n.symbol}`} id={`${list}-${k}`} role="option" aria-selected={k === at} onClick={() => pick(n)} onPointerMove={() => setAt(k)}>
            <span>{n.name}<small>{n.name === n.symbol || !n.kind ? "" : n.symbol}{n.market !== "IN" && `, ${n.market}`}</small></span>
          </li>
        ))}
      </ul>
    </div>
  );
}
