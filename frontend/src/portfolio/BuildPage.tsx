import { rows, text } from "../faces/portfolio/answer";
import { Face } from "../faces/build/Face";
import type { Answer } from "../api/types";
import { useNames } from "../lib/useNames";
import { money } from "../lib/figures";
import { FeaturePage, type Given, type Look } from "../page/FeaturePage";
import { Blank, CellWord, ListWord } from "../page/Sentence";
import type { Step } from "../page/Feature";
import { LimitWords } from "./limitWords";

/** The largest order of the plan, to go on with. */
const first = ({ answer }: Given) => rows(answer, "Plan: what it would buy and sell").sort((a, b) => Number(b.Value) - Number(a.Value))[0];
const steps = (g: Given): Step[] => {
  const order = first(g);
  return [
    ...(order ? [{ name: "Keep this plan", to: `/app/c/portfolio.save_plan?run=${g.run}` }] : []),
    ...(order ? [{ name: "See the bill of one order", to: "/app/portfolio/size?look=risk.true_cost", state: { again: { price: String(order.Price), quantity: String(order.Shares) } } }] : []),
    { name: "See what I own", to: "/app/portfolio" },
  ];
};

const looks: Look[] = [
  {
    id: "portfolio.build", name: "My limits", button: "Make a plan", works: "Trying every mix", asks: true,
    says: (of) => <>In my portfolio <Blank path="portfolio" name="Portfolio" />{of.sent.new_money && <>, with <Blank path="new_money" name="Money to add" before="₹" /> more</>}, keep <LimitWords form={of.form} sent={of.sent} />. <ListWord path="shares" name="Shares that may be added" empty="No other share" /> may be added.</>,
    picture: "How the money would move from the sold shares to the bought ones",
    sample: () => import("../faces/samples/build__portfolio.build.json"),
    steps,
    job: (g) => `Build a plan for my saved portfolio ${g.sent.portfolio} that keeps my limits${limitsOf(g)}. Give the number of orders, the money moved, all charges and the cash left.`,
  },
  {
    id: "portfolio.contribute", name: "Each month", button: "Make a plan", works: "Trying every mix", asks: true,
    says: <>I add <Blank path="amount" name="Money each time" before="₹" /> every <Blank path="every" name="How often" /> to my portfolio <Blank path="portfolio" name="Portfolio" />.</>,
    picture: "Where the new money would go",
    sample: () => import("../faces/samples/build__portfolio.contribute.json"),
    steps,
    job: (g) => `I add ${money(g.sent.amount?.replaceAll(",", ""))} every ${g.sent.every} to my saved portfolio ${g.sent.portfolio}. Say where the first sum should go, with all charges and the cash left.`,
  },
  {
    id: "portfolio.rebalance", name: "My plan", button: "Look for drift", works: "Comparing", asks: true,
    says: <>In my portfolio <Blank path="portfolio" name="Portfolio" />, <CellWord path="targets" column="what" name="What you wish for" /> should be <CellWord path="targets" column="percent" name="Wished share in percent" after="%" />. Act only beyond <Blank path="band" name="Percent points it may drift" /> points.</>,
    picture: "How far each part has drifted, and the orders that bring it back",
    steps,
    job: (g) => `Look at my saved portfolio ${g.sent.portfolio}. Say how far it has drifted from what I wished for, and which orders would bring it back, with their charges.`,
  },
];
const limitsOf = (g: Given) => {
  const said = rows(g.answer, "Limits after rounding and charges").filter((r) => r.Plan === "Plan").map((r) => text(r.Limit));
  return said.length ? ` (${said.join("; ")})` : "";
};

const useCalled = (answer: Answer | null) => {
  const held = rows(answer ?? undefined, "Shares of the money").map((r) => text(r.Holding)).filter((s) => s && s !== "cash");
  return { names: useNames(held, answer?.market) };
};

export const BuildPage = () => <FeaturePage of="build" Face={Face} looks={looks} useMore={useCalled} />;
