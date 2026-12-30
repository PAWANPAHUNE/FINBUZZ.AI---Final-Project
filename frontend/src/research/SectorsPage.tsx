import { useMemo } from "react";
import { useSearchParams } from "react-router";
import type { Answer } from "../api/types";
import { Face } from "../faces/sectors/Face";
import { More } from "../faces/sectors/More";
import { readSectors } from "../faces/sectors/read";
import type { FaceProps } from "../faces/types";
import { About } from "../guide/About";
import { FeaturePage, type Look } from "../page/FeaturePage";
import { Sector } from "../tour/Sector";
import { Panels } from "../workspaces/Panels";
import { days } from "./days";
import { LISTS } from "./indices";
import { NOWHERE } from "./marketPanels";
import { Pick } from "./Pick";
import { FUNDS, THEMES } from "./sectorPanels";

const short = (key: string) => (LISTS[key] ?? "").replace(/^Nifty /, "");
/** The index whose shares are those of the sector that leads, when the sieve knows it. */
const leader = (answer: Answer) => String((answer.data?.order as string[] | undefined)?.[0] ?? "");

const looks: Look[] = [{
  id: "sectors.rotation", name: "Sectors", button: "Rank them again", works: "Comparing the sectors", quick: true,
  says: (of) => <>Set each sector beside the Nifty 50, <Pick name="Up to which day" value={of.sent.on ?? ""} choices={days(of.sent.on, of.answer?.as_of)} onPick={(on) => of.go({ on })} /></>,
  picture: "The market as one body of quicksilver: what beats it is thrown out above, what stays behind drips off below",
  steps: (g) => {
    const first = leader(g.answer), known = first in LISTS;
    return [
      known ? { name: `Find shares in ${short(first)}`, to: "/app/research/find", state: { again: { index: first, ready: "leaders", rules: "" } } } : { name: "Find the shares that lead", to: "/app/research/find" },
      { name: "Read the news on my shares", to: "/app/research/news" },
      { name: "See the whole market", to: "/app/research/market" },
    ];
  },
  behind: (g) => [
    { name: "Every move", show: () => <More view={readSectors(g.answer)} /> },
    { name: "Week by week", show: () => <Sector symbol={new URLSearchParams(location.search).get("sector") || leader(g.answer)} /> },
    { name: "Themes", show: () => <Panels panels={THEMES} place={NOWHERE} plain /> },
    { name: "Foreign funds", show: () => <Panels panels={FUNDS} place={NOWHERE} plain /> },
    { name: "How this works", show: () => <About feature="sectors" /> },
  ],
}];

/** `?sector=NIFTYIT` opens the page with that sector pressed. */
function Pressed(props: FaceProps) {
  const [url] = useSearchParams(), start = useMemo(() => short(url.get("sector") ?? ""), []);
  return <Face {...props} start={start} />;
}

export const SectorsPage = () => <FeaturePage of="sectors" Face={Pressed} looks={looks} />;
