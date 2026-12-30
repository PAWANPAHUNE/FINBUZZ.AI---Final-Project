import { fact, text } from "../faces/portfolio/answer";
import { Face } from "../faces/size/Face";
import { asText } from "../capability/typed";
import { money, percent } from "../lib/figures";
import { FeaturePage, type Given, type Look } from "../page/FeaturePage";
import { Blank } from "../page/Sentence";

const value = ({ answer }: Given, label: string) => asText(fact(answer, label)?.value);
const COST = "risk.true_cost";

const looks: Look[] = [
  {
    id: "risk.position_size", name: "How many fit", button: "Work it out", works: "Counting",
    says: <>My account holds <Blank path="account" name="Value of your account" before="₹" />. I buy <Blank path="symbol" name="The share" empty="a share" /> at <Blank path="entry" name="Price at which you buy" before="₹" />, give up at <Blank path="stop" name="Price at which you give up" before="₹" />, and risk <Blank path="risk_percent" name="Risk in percent of the account" after="%" /> of it.</>,
    picture: "How many shares fit, and what is lost at the stop",
    steps: (g) => [
      { name: "See every charge", to: `?look=${COST}`, state: { again: { price: g.sent.entry, quantity: value(g, "Shares") } } },
      { name: "Practise it first", to: "/app/lab/practice", state: { again: { quantity: value(g, "Shares"), give_up: g.sent.stop } } },
      { name: "Write the plan down", to: "/app/lab/journal?look=journal.new_idea", state: { again: { planned_entry: g.sent.entry, stop: g.sent.stop, ...(g.sent.symbol && { symbol: g.sent.symbol }) } } },
    ],
    job: (g) => `My account holds ${money(g.sent.account?.replaceAll(",", ""))}. I look at ${g.sent.symbol || "a share"} at ${money(g.sent.entry?.replaceAll(",", ""))} and would give up at ${money(text(g.sent.stop).replaceAll(",", ""))}. Work out how many fit at ${percent(g.sent.risk_percent ?? null)} risk, and give all charges of buying and selling them.`,
  },
  {
    id: COST, name: "What it costs", button: "Add it up", works: "Adding up",
    says: <>I buy <Blank path="quantity" name="Number of shares" /> shares at <Blank path="price" name="Price of the first order" before="₹" /> and sell them at <Blank path="exit_price" name="Price of the second order" before="₹" empty="any price" />, <Blank path="segment" name="Kind of trade" />. My broker takes <Blank path="broker.flat" name="Brokerage for one order" before="₹" empty="0" /> an order.</>,
    picture: "Every charge of buying and selling",
    steps: (g) => [
      { name: "How many can I afford?", to: "?", state: { again: { entry: g.sent.price } } },
      { name: "Check the order first", to: "/app/c/risk.check_trade" },
      { name: "Practise it first", to: "/app/lab/practice", state: { again: { quantity: g.sent.quantity } } },
    ],
    job: (g) => `I want to buy ${g.sent.quantity} shares at ${money(g.sent.price?.replaceAll(",", ""))}. Give every charge of buying and selling them, and the price at which I break even.`,
  },
];

export const SizePage = () => <FeaturePage of="size" Face={Face} looks={looks} />;
