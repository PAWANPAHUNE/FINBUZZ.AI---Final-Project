import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { api, ApiError, type Problem } from "../api/client";
import type { Answer, Form, Run } from "../api/types";
import type { Filling } from "../capability/form";
import { grouped, leaves, started, ungrouped, type Sent } from "../capability/typed";
import { last } from "../lib/last";
import { useAgain } from "../run/again";
import type { Doing } from "../metal/Main";
import { useService } from "./useService";

export interface Featured {
  form: Form | undefined;
  /** What stands in the boxes now, as text, by the path of each box. */
  sent: Sent;
  /** What the boxes of capability/Box.tsx need, so that the same boxes stand in a sentence. */
  filling: Filling;
  /** Something was typed that the answer on the page does not know yet. */
  changed: boolean;
  /** Starts it with what stands there, and with `put` on top. `mine`: the person ticked that every
   *  value is theirs. Only a tick says so, never this page. */
  go: (put?: Sent, mine?: boolean) => void;
  run: Run | undefined;
  /** The run whose work stands in the silver line: the one that goes on now, else that of the answer. */
  now: string;
  /** The answer. While a new one is worked out, the one before it. */
  answer: Answer | null;
  /** The answer on the page is an earlier one: a newer one is being worked out. */
  old: boolean;
  /** Why the answer no longer holds, in a sentence, when nothing makes a newer one. */
  outdated: string;
  doing: Doing;
  error: Error | null;
  /** The server doubts that the values are the person's own and asks for a word. */
  doubt: boolean;
  /** The values are the example's. */
  example: boolean;
  /** Nobody knows yet whether there is a saved answer, or it is being read. */
  waits: boolean;
  /** Something the person saved stands in the boxes. */
  mine: boolean;
  /** Only the person's own values stand in the boxes, and one that is needed is still empty. */
  lacks: boolean;
}

export const isExample = (run: Pick<Run, "title"> | undefined) => !!run?.title.startsWith("Example: ");

/** The newest answer of the person's own, whatever they typed for it, and the run that renews it when it
 *  no longer holds. Without one: the example that was worked out here before. */
const useNewest = (id: string, renew: boolean, enabled: boolean) => useQuery({
  queryKey: ["last", id, renew], enabled,
  // Whoever comes back to a page wants what is newest now, not what was newest then.
  gcTime: 0, refetchOnWindowFocus: false,
  queryFn: async () => {
    const own = await last({ capability: id, given: {}, any_values: true, ...(renew && { renew }) });
    if (own.run && own.state === "there") return { id: own.run.id, renewing: own.renewing ?? "", example: false };
    return { id: (await api.runsFor(id)).find((r) => r.has_answer)?.id ?? "", renewing: "", example: true };
  },
});

/** Worked out so lately that a second time brings nothing new, such as when no newer prices could be had. */
const justMade = (run: Run) => run.outdated?.code === "new_day" && Date.now() - Date.parse(run.finished_at ?? "") < 2 * 3_600_000;

/** What stands in the address besides the page itself: `?symbol=INFY`. An id, a name or a symbol, never an amount. */
const inAddress = (name: string): Sent | undefined => {
  const now = new URLSearchParams(location.search);
  // A saved answer in the address knows its own values.
  if (now.get(name)) return undefined;
  const all = [...now].filter(([k]) => k !== "look" && k !== "way" && k !== name);
  return all.length ? Object.fromEntries(all) : undefined;
};
/** Prices and numbers of shares belong to one share. None of them may stand beside another one. */
const OF_A_SHARE = /(^|_)(price|entry|stop|target|spot|strike|strikes|premiums|shares|quantity|lot|paid|positions|statement|atr)(_|$)/;
/** Boxes where one picks from what there is. */
const PICKED = new Set(["choice", "tick", "portfolio", "account"]);
/** The boxes of another share than before: what belonged to the old one is emptied. */
const anotherShare = (boxes: Sent, symbol: string, held: Record<string, string>): Sent => {
  const emptied = Object.fromEntries(Object.keys(boxes).filter((k) => OF_A_SHARE.test(k)).map((k) => [k, ""]));
  return { ...emptied, ...("shares" in boxes && held[symbol] ? { shares: held[symbol] } : {}) };
};

/** One service of a feature: what the person gives, already filled in, and its answer. Whoever opens
 *  the page finds an answer: the newest saved one, or else the example, worked out at once when that
 *  takes a moment only. `quiet`: never start by itself. `quick`: it is marked slow, but its example is not. `own`: values of the person that
 *  take the place of the example's, such as the shares they hold. What the server knows of the person
 *  (`Form.mine`) does the same, and where nothing of the example stays beside it, no example is shown. */
export function useFeature(id: string, { quiet = false, quick = false, fresh = false, name = "result", link, own }: {
  quiet?: boolean; quick?: boolean;
  /** For what writes something down: it begins anew each time, and never with what was written before. */
  fresh?: boolean; name?: string; link?: Record<string, string>; own?: Sent | undefined;
} = {}): Featured {
  // Where a model takes part only a press starts anything, and so nothing is renewed.
  const found = useNewest(id, !quiet, !fresh), newest = found.data?.id ?? "";
  // The same question as useService asks, so it is asked once.
  const asked = useQuery({ queryKey: ["form", id, link ?? {}, true], queryFn: () => api.form(id, true, link ?? {}), staleTime: Infinity, refetchOnMount: "always" });
  const saved = asked.data?.mine, whole = !!asked.data?.mine_whole;
  // An example worked out before is not the answer of a person whose own values fill the page.
  const passed = whole && !!found.data?.example;
  // What was newest when the page opened stays, so that a run started elsewhere does not push it out.
  const first = useRef("");
  if (!first.current && newest && (asked.data || asked.isError) && !passed) first.current = newest;
  const { again: brought, key } = useAgain<Sent>();
  const [linked] = useState(() => inAddress(name));
  const again = useMemo(() => (brought ?? linked ? { ...linked, ...brought } : undefined), [brought, linked]);
  const service = useService(id, { last: again ? "" : first.current, renewing: again ? "" : found.data?.renewing ?? "", name, ...(link && { link }) });
  const { form, run, start } = service;
  const [typed, setTyped] = useState<Sent>(again ?? {});
  const [added, setAdded] = useState<Filling["files"]>([]);
  const box = useId().replace(/[^\w-]/g, "");
  const figures = useMemo(() => new Set(leaves(form?.fields ?? []).filter((f) => f.widget === "number").map((f) => f.path)), [form]);
  // The example names a portfolio that this person may not have: then their own first one stands there.
  const usual = useMemo(() => {
    const sent = started(form?.fields ?? []);
    // What writes something down begins empty: an example there would read as the person's plan.
    if (form?.writes) for (const f of leaves(form.fields)) if (!PICKED.has(f.widget) && f.start !== f.usual) sent[f.path] = "";
    for (const f of leaves(form?.fields ?? [])) if (f.widget === "portfolio" && sent[f.path] && !f.choices?.some((c) => c.value === sent[f.path])) sent[f.path] = f.choices?.[0]?.value ?? "";
      else if (f.widget === "idea" && !sent[f.path]) sent[f.path] = f.ideas?.[0]?.id ?? "";
    // A list of shares or an index, one of the two: what is brought puts the other aside.
    if (again?.symbols && !again.index && "index" in sent) sent.index = "";
    if (again?.index && !again.symbols && "symbols" in sent) sent.symbols = "";
    const theirs: Sent = { ...sent, ...form?.mine, ...own };
    if (again?.symbol && again.symbol !== theirs.symbol) Object.assign(theirs, anotherShare(theirs, again.symbol, form?.held ?? {}));
    return theirs;
  }, [form, again, own]);
  const western = (typed.market ?? service.given?.market ?? usual.market ?? "IN") === "US";
  // The boxes hold what the answer was worked out from. Without an answer: the example.
  const base = useMemo(() => {
    const from = service.given ?? usual;
    return Object.fromEntries(Object.entries(from).map(([k, v]) => [k, figures.has(k) ? grouped(v, western) : v]));
  }, [service.given, usual, figures, western]);
  const now = { ...base, ...Object.fromEntries(Object.entries(typed).map(([k, v]) => [k, figures.has(k) ? grouped(v, western) : v])) };
  const same = Object.keys(typed).every((k) => ungrouped(typed[k] ?? "") === ungrouped(base[k] ?? ""));
  // The boxes were filled with the example, so what nobody changed is still the example's.
  const filled = run ? isExample(run) : !own && !whole;

  const known = useMemo(() => new Set(leaves(form?.fields ?? []).map((f) => f.path)), [form]);
  const go = (put: Sent = {}, mine = false) => {
    if (Object.keys(put).length) setTyped((t) => ({ ...t, ...put }));
    start(plain({ ...now, ...put }, figures, known), { example: filled, mine });
  };

  // Values that a page before this one brought along, or an empty page: worked out at once, once.
  const begun = useRef("");
  // What takes minutes starts only when a page before this one brought the values: there it was pressed.
  const nothing = !again && leaves(form?.fields ?? []).some((f) => f.widget === "idea" && !f.ideas?.length);
  // Where only the person's own values stand, a box that must be filled and is empty waits for them.
  const lacks = whole && leaves(form?.fields ?? []).some((f) => f.must && !usual[f.path]);
  // A part of the person's own beside the example: an earlier example was worked out without it.
  const without = !whole && !!found.data?.example && !!service.given && Object.entries(saved ?? {}).some(([k, v]) => ungrouped(service.given![k] ?? "") !== v);
  const ready = !!form && !asked.isFetching && !form.off && !form.writes && (!form.slow || quick || !!again) && !form.own_page && found.isSuccess && !quiet && !nothing;
  useEffect(() => {
    if (!ready || service.doing === "works") return;
    if (again && begun.current !== `again ${key}`) {
      begun.current = `again ${key}`;
      setTyped(again);
      start(plain({ ...usual, ...again }, figures, known), { example: true });
    } else if (!again && !begun.current && !new URLSearchParams(location.search).get(name) && !lacks && (newest && !passed ? without || (found.data?.example && run?.outdated && !justMade(run)) : !run)) {
      // An example of an earlier day stays on the page until that of today is there.
      begun.current = "example";
      start(plain(usual, figures, known), { example: !own && !whole });
    }
  }, [ready, again, key, run?.outdated, without, lacks]);

  const before = useRef<{ answer: Answer; run: Run } | null>(null);
  if (service.answer && run) before.current = { answer: service.answer, run };
  const works = service.doing === "works", renews = !works && service.renews !== "";
  // A press never takes the answer away: what was refused leaves the one before, dimmed, under the reason.
  const earlier = works || service.doing === "refused";
  const shown = service.answer ? { answer: service.answer, run } : earlier ? before.current : null;
  const refusal = service.error instanceof ApiError ? service.error : null;
  const problems: Problem[] = works ? [] : refusal?.problems ?? [];
  const filling: Filling = {
    id: box, capability: id, typed: now, files: [...added, ...(form && "files" in form ? form.files.filter((f) => !added.some((a) => a.id === f.id)) : [])], market: western ? "US" : "IN",
    put: (path, text) => setTyped((t) => {
      const before = t.symbol ?? base.symbol;
      const gone = path === "symbol" && before && text !== before ? anotherShare(base, text, form?.held ?? {}) : {};
      return { ...t, ...gone, [path]: text };
    }),
    placed: () => undefined, addFile: (file) => setAdded((all) => [file, ...all]),
    faults: (path, whole) => problems.filter((p) => p.field === path || (whole && p.field.startsWith(`${path}.`))),
  };
  return {
    form, sent: now, filling, changed: !same, go, now: works ? service.starting : renews ? service.renews : shown?.run?.id ?? run?.id ?? "", run: shown?.run, answer: shown?.answer ?? null, old: ((earlier && !service.answer) || works || renews) && !!shown,
    outdated: works || renews ? "" : shown?.run?.outdated?.why ?? "",
    // What is typed and not yet worked out changes nothing about the answer that stands there.
    doing: service.doing, error: service.error, doubt: !!refusal?.doubt, example: isExample(shown?.run),
    mine: !!saved && Object.keys(saved).length > 0, lacks,
    waits: (!fresh && found.isPending) || (!!newest && !passed && !shown && !service.error),
  };
}

/** Empty boxes are left out; the server reads the figures without their commas. */
const plain = (all: Sent, figures: Set<string>, known: Set<string>): Sent =>
  Object.fromEntries(Object.entries(all).filter(([k, v]) => v !== "" && known.has(k)).map(([k, v]) => [k, figures.has(k) ? ungrouped(v) : v]));
