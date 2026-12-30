// A saved answer for each feature: a real one with public or made-up data, cut to what fits a page.
// They were taken from the demo on 26 December 2026; the ids in them were taken out.
import type { Run } from "../api/types";

export interface Example {
  /** Lists that are longer in the answer itself: title, lines here, lines there. */
  cut: [string, number, number][];
  /** Tables of the answer that are not shown here. */
  gone: string[];
  result: NonNullable<Run["result"]>;
}

const held = import.meta.glob<Example>("./examples/*.json", { import: "default" });

/** Each comes with its own page and not with the guide. Null: none was saved. */
export const exampleOf = async (key: string): Promise<Example | null> => (await held[`./examples/${key}.json`]?.()) ?? null;
