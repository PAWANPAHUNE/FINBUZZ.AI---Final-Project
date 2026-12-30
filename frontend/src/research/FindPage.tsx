import type { Answer } from "../api/types";
import { Face as Sieve } from "../faces/find/Face";
import type { FaceProps } from "../faces/types";
import { About } from "../guide/About";
import { useNames } from "../lib/useNames";
import { FeaturePage, type Given, type Look } from "../page/FeaturePage";
import { Blank } from "../page/Sentence";
import type { Featured } from "../page/useFeature";
import { usePortfolios } from "../workspaces/portfolios";
import { LISTS } from "./indices";
import { Pick } from "./Pick";
import { Understood } from "./Understood";

const FILTER = "screens.filter", WORDS = "screens.read_filter";
/** The ready sets of the server, as one says them. */
const SETS: Record<string, string> = {
  "": "my own rules", "high dividend": "high dividend", "growing dividend": "growing dividend", "deep value": "deep value", leaders: "leaders", "near a breakout": "near a breakout",
  "small and growing": "small and growing", "large and oversold": "large and oversold", "fallen and large": "large and fallen", "cheap on ebitda": "cheap for what they earn",
};
const MOST_LEFT_OVER = 25;
const fits = ({ answer }: Given) => (Array.isArray(answer.data?.fits) ? answer.data.fits.map(String) : []);

const looks: Look[] = [
  {
    id: FILTER, name: "By my rules", button: "Find shares", works: "Sifting", quick: true,
    says: (of, more) => of.sent.symbols && !of.sent.index
      ? <>From my own list <Blank path="symbols" name="Your list" />, keep the shares that pass <Ready of={of} />.</>
      : <>From the <Pick name="Where to look" value={of.sent.index ?? ""} choices={LISTS} onPick={(index) => of.go({ index, symbols: "", market: "IN" })} more={{ name: "My own list", go: more }} />, keep the shares that pass <Ready of={of} />.</>,
    picture: "The shares falling through your rules, and those that reach the bottom",
    steps: (g) => {
      const found = fits(g);
      return found.length === 0 ? [] : [
        { name: "Let a plan choose among them", to: "/app/portfolio/build", state: { again: { shares: found.slice(0, MOST_LEFT_OVER).join("\n") } } },
        { name: "Rank them by their rise", to: "/app/c/screens.relative_strength", state: { again: { symbols: found.join("\n") } } },
      ];
    },
    job: (g) => `Filter ${g.sent.index ? `the ${LISTS[g.sent.index] ?? g.sent.index} (${g.sent.index})` : `these shares: ${(g.sent.symbols ?? "").replaceAll("\n", ", ")}`} by these rules: ${(Array.isArray(g.answer.data?.rules) ? g.answer.data.rules : []).join("; ")}. Say how many shares were looked at, how many fit and how many could not be judged.`,
    behind: () => [{ name: "How this works", show: () => <About feature="find" /> }],
  },
  {
    id: WORDS, name: "In my own words", button: "Read my words", works: "Reading your words", asks: true,
    says: <>Find me <Blank path="question" name="What you look for" /></>,
    picture: "The rules that were read from your words",
    steps: (g) => [{ name: "Sift the Nifty 50 with these", to: "?", state: { again: { index: "NIFTY50", ready: "", rules: String(g.answer.data?.rules ?? "") } } }],
    job: (g) => `Find me: ${g.sent.question}. Turn this into filter rules for the Nifty 50, show me the rules, then the shares that fit.`,
    behind: () => [{ name: "How this works", show: () => <About feature="find" /> }],
  },
];

function Ready({ of }: { of: Featured }) {
  // The rules of a set are the meshes afterwards, and from then on they are the person's own.
  return <Pick name="Which rules" value={of.sent.ready ?? ""} choices={SETS} onPick={(ready) => (ready ? of.go({ ready, rules: "" }) : of.filling.put("ready", ""))} />;
}

/** Shares that the person owns are amber among those that come through. */
function Face(props: FaceProps) {
  const { held, market } = usePortfolios(true);
  return props.answer.data?.fits ? <Sieve {...props} owned={market === (props.answer.market ?? "IN") ? held : []} /> : <Understood answer={props.answer} />;
}

const useCalled = (answer: Answer | null) => ({ names: useNames(Array.isArray(answer?.data?.fits) ? answer.data.fits.map(String) : [], answer?.market) });

export const FindPage = () => <FeaturePage of="find" Face={Face} looks={looks} useMore={useCalled} />;
