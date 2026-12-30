import type { Answer } from "../api/types";
import { Face } from "../faces/market/Face";
import { More } from "../faces/market/More";
import { readMarket } from "../faces/market/read";
import { About } from "../guide/About";
import { answerOf } from "../lib/answer";
import type { Part } from "../page/Feature";
import { FeaturePage, type Given, type Look } from "../page/FeaturePage";
import { useAsked } from "../workspaces/asked";
import { Panels } from "../workspaces/Panels";
import type { Held } from "../workspaces/types";
import { LISTS } from "./indices";
import { ECONOMY, ENDED, NOWHERE, SIGNS } from "./marketPanels";
import { Pick } from "./Pick";
import { jobOf } from "./words";

const panels = (name: string, all: Held[]): Part => ({ name, show: () => <Panels panels={all} place={NOWHERE} plain /> });

const looks: Look[] = [{
  id: "market.breadth", name: "Health", button: "Count again", works: "Counting every share", quick: true,
  says: (of) => <>Of the shares in the <Pick name="Index" value={of.sent.index ?? ""} choices={LISTS} onPick={(index) => of.go({ index })} />, how many still hold up?</>,
  picture: "A lamp for each share: lit and afloat while it holds up, dark on the floor when it does not",
  steps: (g) => [
    { name: "See which sectors lead", to: "/app/research/sectors" },
    { name: "Find the shares that lead", to: "/app/research/find", state: { again: { index: String(g.answer.data?.index ?? "NIFTY50"), ready: "leaders", rules: "" } } },
    { name: "What a fall would cost me", to: "/app/portfolio" },
  ],
  job: (g) => jobOf("market", named(g)).task,
  behind: (g) => [
    { name: "Other readings", show: () => <Others answer={g.answer} /> },
    panels("How the markets ended", ENDED), panels("Signs of a turn", SIGNS), panels("The economy", ECONOMY),
    { name: "How this works", show: () => <About feature="market" /> },
  ],
}];
const named = (g: Given) => { const key = String(g.answer.data?.index ?? ""); return LISTS[key] ? `${LISTS[key]} (${key})` : undefined; };

/** How many rise by a stricter count: the one line that could change what the lamps seem to say. */
function useMore(answer: Answer | null) {
  const index = answer?.data?.index, up = useAsked(typeof index === "string" ? { capability: "market.uptrends", given: { index } } : null);
  const found = up.run && answerOf(up.run);
  return found ? { more: { "market.uptrends": found } } : {};
}

function Others({ answer }: { answer: Answer }) {
  const index = String(answer.data?.index ?? "NIFTY50");
  const all = ["market.uptrends", "market.top_risk"].map((capability) => ({ capability, given: { index } }));
  const [up, top, regime] = [useAsked(all[0]!), useAsked(all[1]!), useAsked({ capability: "market.regime_daily", given: {}, when: "last" })].map((a) => a.run && answerOf(a.run));
  return <More view={readMarket(answer, { ...(up && { "market.uptrends": up }), ...(top && { "market.top_risk": top }), ...(regime && { "market.regime_daily": regime }) })} />;
}

export const MarketPage = () => <FeaturePage of="market" Face={Face} looks={looks} useMore={useMore} />;
