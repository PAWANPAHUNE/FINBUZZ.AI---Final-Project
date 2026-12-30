import { Fragment, useRef } from "react";
import { leaves, rowsOf } from "../capability/typed";
import { CellWord } from "../page/Sentence";
import type { Featured } from "../page/useFeature";

/** The limits as one says them. Only a group or one share has a name to type; "every share" has none. */
const EVERY: Record<string, string> = { one_holding: "every share", one_sector: "every sector", all_holdings: "all shares together", number_of_holdings: "the number of shares" };
const SAID = 2;
type End = "least" | "most";

export function LimitWords({ form, sent }: Pick<Featured, "form" | "sent">) {
  const columns = leaves(form?.fields ?? []).find((f) => f.path === "limits")?.columns ?? [], at = (name: string) => columns.findIndex((c) => c.name === name);
  // A box that is empty while somebody types keeps its meaning: "at most" never turns into "at least".
  const ends = useRef<End[][]>([]);
  const limits = rowsOf(sent.limits ?? "", columns);
  if (!limits.length) return "its saved limits";
  return (
    <>
      {limits.slice(0, SAID).map((row, n) => {
        const what = row[at("what")]?.trim() ?? "", there = (["least", "most"] as const).filter((end) => row[at(end)]?.trim());
        const shown = (ends.current[n] = there.length ? there : ends.current[n] ?? ["most"]);
        return (
          <Fragment key={n}>
            {n > 0 && " and "}{EVERY[what] ?? <CellWord path="limits" row={n} column="name" name="Which group or share" empty="a group" />}
            {shown.map((end, k) => <Fragment key={end}>{k > 0 && " and"} at {end} <CellWord path="limits" row={n} column={end} name={`${end === "most" ? "Most" : "Least"} of ${EVERY[what] ?? "it"}`} after={what === "number_of_holdings" ? "" : "%"} /></Fragment>)}
          </Fragment>
        );
      })}
      {limits.length > SAID && `, and ${limits.length - SAID} more under “Set more”`}
    </>
  );
}
