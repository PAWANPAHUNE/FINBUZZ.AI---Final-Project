import type { Approval, Run, Step } from "../api/types";

/** What tests/record.mjs wrote: a run of the real engine with made-up models. */
export interface Recorded {
  events: { ms: number; name: string; data: unknown }[];
  steps: Record<string, Step>;
  waiting: Approval[];
  last: Run;
}

const samples = import.meta.glob<Recorded>("./samples/*.json", { eager: true, import: "default" });
export const recorded = (name: string): Recorded => structuredClone(samples[`./samples/${name}.json`]!);
