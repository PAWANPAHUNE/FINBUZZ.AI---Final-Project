import { useQuery } from "@tanstack/react-query";
import { useId, useMemo, useState } from "react";
import { api } from "../api/client";
import { asText, grouped, leaves, ungrouped, type Sent } from "../capability/typed";
import type { Told } from "../page/Sentence";
import { usePress, type Pressed } from "./PracticeRun";

/** The values of a sentence whose press changes something. Nothing starts by itself, and nothing of an
 *  example is ever sent: only what stands in the sentence. `usual`: what stands there at first. `sends`:
 *  which of it goes, and what goes with it. What came of it is a run of its own (`pressed`, shown by `Follow`). */
export function useWrite(id: string, usual: Sent, sends: (typed: Sent) => Sent): Told & { pressed: Pressed; typed: Sent; put: (path: string, text: string) => void; empty: (...paths: string[]) => void } {
  const form = useQuery({ queryKey: ["form", id, {}, false], queryFn: () => api.form(id), staleTime: 60_000 });
  const pressed = usePress(), box = useId().replace(/[^\w-]/g, "");
  const boxes = useMemo(() => leaves(form.data?.fields ?? []), [form.data]);
  const figures = useMemo(() => new Set(boxes.filter((f) => f.widget === "number").map((f) => f.path)), [boxes]);
  const [mine, setMine] = useState<Sent>({});
  const western = usual.market === "US";
  const typed = Object.fromEntries(Object.entries({ ...Object.fromEntries(boxes.map((f) => [f.path, asText(f.start)])), ...usual, ...mine }).map(([k, v]) => [k, figures.has(k) ? grouped(v, western) : v]));
  // What was wrong with a value is said until that value is another one.
  const [then, setThen] = useState<Sent>({});
  const problems = pressed.busy ? [] : pressed.error?.problems ?? [];
  const put = (path: string, text: string) => setMine((now) => ({ ...now, [path]: text }));
  return {
    form: form.data, typed, put, pressed, doubt: false, example: false,
    empty: (...paths) => setMine((now) => ({ ...now, ...Object.fromEntries(paths.map((p) => [p, ""])) })),
    doing: pressed.busy ? "works" : pressed.error ? "refused" : "rests",
    error: pressed.error ?? form.error,
    go: (more = {}) => {
      setThen(typed);
      const sent = sends({ ...typed, ...more });
      pressed.press({ capability: id, sent: Object.fromEntries(Object.entries(sent).filter(([, v]) => v !== "").map(([k, v]) => [k, figures.has(k) ? ungrouped(v) : v])) });
    },
    filling: {
      id: box, capability: id, typed, put, market: western ? "US" : "IN", files: form.data && "files" in form.data ? form.data.files : [],
      placed: () => undefined, addFile: () => undefined,
      faults: (path, whole) => problems.filter((p) => (p.field === path || (whole && p.field.startsWith(`${path}.`))) && (then[path] ?? "") === (typed[path] ?? "")),
    },
  };
}
