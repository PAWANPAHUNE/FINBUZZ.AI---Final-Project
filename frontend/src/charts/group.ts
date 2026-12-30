import { useCallback, useMemo, useState, useSyncExternalStore } from "react";
import type { Value } from "../api/types";

/** What charts of one group share: the place somebody reads, the period in sight, and the width of
 *  the axis, so that the same day stands at the same place in each. */
interface Shared { place: string | null; seen: { from: string; to: string; by: string } | null; widths: Map<string, number> }
const groups = new Map<string, { held: Shared; heard: Set<() => void> }>();
const usual: Shared = { place: null, seen: null, widths: new Map() };

function groupOf(name: string) {
  let found = groups.get(name);
  if (!found) groups.set(name, (found = { held: usual, heard: new Set() }));
  return found;
}

export function useGroup(name: string | undefined, id: string, x: Value[]) {
  const [own, setOwn] = useState(usual);
  const listen = useCallback((changed: () => void) => {
    if (!name) return () => {};
    const group = groupOf(name);
    group.heard.add(changed);
    return () => { group.heard.delete(changed); if (!group.heard.size) groups.delete(name); };
  }, [name]);
  const shared = useSyncExternalStore(listen, () => (name ? groupOf(name).held : usual));
  const held = name ? shared : own;
  const change = useCallback((more: (now: Shared) => Partial<Shared>) => {
    if (!name) return setOwn((now) => ({ ...now, ...more(now) }));
    const group = groupOf(name);
    group.held = { ...group.held, ...more(group.held) };
    for (const tell of group.heard) tell();
  }, [name]);
  const places = useMemo(() => new Map(x.map((v, n) => [String(v), n])), [x]);
  const find = (place: string | null | undefined) => (place == null ? null : places.get(place) ?? null);
  return {
    /** The place that is read, or null: also when this chart has no figure for that day. */
    at: find(held.place),
    read: useCallback((n: number | null) => change((now) => { const place = n === null ? null : String(x[n]); return place === now.place ? now : { place }; }), [change, x]),
    seen: held.seen, find,
    look: useCallback((from: number, to: number) => change(() => ({ seen: { from: String(x[from]), to: String(x[to]), by: id } })), [change, id, x]),
    width: Math.max(0, ...held.widths.values()),
    setWidth: useCallback((width: number) => change((now) => (now.widths.get(id) === width ? now : { widths: new Map(now.widths).set(id, width) })), [change, id]),
  };
}
