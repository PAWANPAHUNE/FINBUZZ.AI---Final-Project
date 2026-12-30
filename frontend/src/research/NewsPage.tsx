import { useMemo } from "react";
import type { Answer } from "../api/types";
import { Face } from "../faces/news/Face";
import { readNews } from "../faces/news/read";
import { About } from "../guide/About";
import { KEYS } from "../guide/features";
import { useNames } from "../lib/useNames";
import { FeaturePage, type Given, type Look } from "../page/FeaturePage";
import { Page } from "../page/Page";
import { Blank } from "../page/Sentence";
import type { Featured } from "../page/useFeature";
import { Waits } from "../page/Waits";
import { shareAt } from "../workspaces/Glance";
import { Panels } from "../workspaces/Panels";
import { usePortfolios } from "../workspaces/portfolios";
import type { Held } from "../workspaces/types";
import { NOWHERE } from "./marketPanels";
import { Pick } from "./Pick";
import { called, jobOf } from "./words";

const lines = (text = "") => text.split("\n").filter(Boolean);

/** Whose news: all the shares one holds, one of them, or others by their symbol. */
function Whose({ of, held, names: mineCalled, more }: { of: Featured; held: string[]; names: Record<string, string>; more: () => void }) {
  const now = of.sent.symbols ?? "", mine = held.join("\n"), names = { ...useNames(lines(now), "IN"), ...mineCalled };
  const choices = { ...(mine && { [mine]: "my shares" }), ...Object.fromEntries(held.map((s) => [s, names[s] ?? s])), ...(!(now === mine || held.includes(now)) && { [now]: lines(now).map((s) => names[s] ?? s).join(", ") || "my trade ideas" }) };
  return <Pick name="Whose news" value={now} choices={choices} onPick={(symbols) => of.go({ symbols })} more={{ name: "Other shares…", go: more }} />;
}

const ahead = (symbols: string[]): Held[] => [{ capability: "news.catalysts", title: "Dates that are known", given: () => ({ symbols }), show: ["headline", "table:Ahead"], span: 1 }];

function looksOf(held: string[], names: Record<string, string>): Look[] {
  const one = (g: Given) => { const all = lines(g.sent.symbols); return all.length === 1 ? all[0]! : ""; };
  return [{
    id: "news.monitor", name: "News", button: "Look again", works: "Reading the headlines", quick: true, own: held.length ? { symbols: held.join("\n") } : undefined,
    says: (of, more) => <>What was said about <Whose of={of} held={held} names={names} more={more} /> in the last <Blank path="days" name="Days to look back" /> days?</>,
    picture: "Each story as a drop on its day, running down into the share it names",
    steps: (g) => [
      one(g) ? { name: `Look into ${names[one(g)] ?? one(g)}`, to: shareAt(one(g), "IN") } : { name: "Look into one share", to: "/app/research/share" },
      { name: "Compare it with the filing", to: "/app/research/evidence?look=research.find_in_filings", state: { again: { symbols: one(g), question: "What are the largest risks?" } } },
      { name: "Write down what changes", to: "/app/c/journal.new_idea", state: { again: { symbol: one(g) } } },
    ],
    job: (g) => jobOf("news", one(g) ? called(one(g), names[one(g)]) : undefined).task,
    behind: (g) => [
      { name: "Dates ahead", show: () => <Panels panels={ahead(lines(g.sent.symbols))} place={NOWHERE} plain /> },
      { name: "How this works", show: () => <About feature="news" /> },
    ],
  }];
}

const useCalled = (answer: Answer | null) => ({ names: useNames(answer ? readNews(answer).shares : [], "IN") });

export function NewsPage() {
  const book = usePortfolios(true), held = book.market === "US" ? [] : book.held, names = useNames(held, "IN");
  const looks = useMemo(() => looksOf(held, names), [held.join(), names]);
  if (book.reading) return <Page question={KEYS.news.question} close><Waits works="Seeing which shares you hold" /></Page>;
  return <FeaturePage of="news" Face={Face} looks={looks} useMore={useCalled} />;
}
