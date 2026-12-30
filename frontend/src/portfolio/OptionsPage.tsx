import { Fragment } from "react";
import { Face } from "../faces/options/Face";
import { money } from "../lib/figures";
import { FeaturePage, type Look } from "../page/FeaturePage";
import { Blank, LineWord, OpenWord } from "../page/Sentence";

const plain = (text: string | undefined) => (text ?? "").replaceAll(",", "");

const open = (text: string | undefined) => (text ?? "").split("\n").filter((l) => l.trim());

const looks: Look[] = [
  {
    id: "options.protect", name: "Protect", button: "What would it cost?", works: "Comparing the ways",
    says: <>I own <Blank path="shares" name="How many shares" /> shares of <Blank path="symbol" name="Share" /> at <Blank path="spot" name="Price now" before="₹" empty="last close" />. A put at <Blank path="put_strike" name="Strike of the put" before="₹" empty="5% below" /> costs <Blank path="put_price" name="Price of the put" before="₹" empty="look it up" />, a call at <Blank path="call_strike" name="Strike of the call" before="₹" empty="5% above" /> brings <Blank path="call_price" name="Price of the call" before="₹" empty="look it up" />, until <Blank path="expiry" name="Last day" />.</>,
    picture: "What your shares gain or lose at every price on the last day",
    steps: (g) => [
      { name: "What else could hurt me?", to: "/app/portfolio" },
      { name: "Write down why I protect it", to: "/app/lab/journal?look=journal.new_idea", state: { again: { symbol: g.sent.symbol ?? "" } } },
    ],
    job: (g) => `I own ${g.sent.shares} shares of ${g.sent.symbol} at ${money(plain(g.sent.spot))}. Compare a put at ${money(plain(g.sent.put_strike))} for ${money(plain(g.sent.put_price))}, a call at ${money(plain(g.sent.call_strike))} for ${money(plain(g.sent.call_price))}, and both together, until ${g.sent.expiry}. Give the cost and the most I can lose or gain.`,
  },
  {
    id: "options.strategy", name: "Strategy", button: "What can I lose?", works: "Working it out",
    says: <>A <Blank path="strategy" name="Strategy" /> on <Blank path="symbol" name="Share or index" /> at <Blank path="spot" name="Price now" empty="last close" />, with strikes <Blank path="strikes" name="Strikes, from the lowest up" /> for <Blank path="premiums" name="Prices of the options" empty="look them up" />, until <Blank path="expiry" name="Last day" />.</>,
    picture: "What the strategy gains or loses at every price on the last day",
    steps: (g) => [
      { name: "What does its last day do?", to: "?look=options.expiry", state: { again: { symbol: g.sent.symbol ?? "", expiry: g.sent.expiry ?? "", spot: g.sent.spot ?? "" } } },
      { name: "Write the idea down", to: "/app/lab/journal?look=journal.new_idea", state: { again: { symbol: g.sent.symbol ?? "" } } },
    ],
    job: (g) => `Work out a ${(g.sent.strategy ?? "").replaceAll("_", " ")} on ${g.sent.symbol} at ${g.sent.spot} with the strikes ${g.sent.strikes} for ${g.sent.premiums}, until ${g.sent.expiry}. Give the most I can lose, the most I can gain and where I break even.`,
  },
  {
    id: "options.expiry", name: "Last day", button: "What could happen?", works: "Trying the moves",
    says: (of, more) => <>On <Blank path="symbol" name="Share or index" /> at <Blank path="spot" name="Price now" empty="last close" />, ending <Blank path="expiry" name="Last day" />, I have open: {open(of.sent.positions).map((_, n) => (
      <Fragment key={n}><LineWord path="positions" line={n} at={0} name="Buy or sell" /> <LineWord path="positions" line={n} at={4} figure name="Lots" /> lots of the <LineWord path="positions" line={n} at={2} figure name="Strike" /> <LineWord path="positions" line={n} at={1} name="Call, put or future" /> at <LineWord path="positions" line={n} at={3} name="Its price now" before="₹" />{n < open(of.sent.positions).length - 1 ? "; " : ". "}</Fragment>
    ))}<OpenWord onOpen={more}>Add another</OpenWord></>,
    picture: "What the open contracts gain or lose at every price on their last day",
    steps: () => [{ name: "What does protection cost?", to: "?" }],
    job: (g) => `On ${g.sent.symbol} I have this open until ${g.sent.expiry}: ${(g.sent.positions ?? "").replaceAll("\n", "; ")}. Say what a move of 5% on the last day would do to it.`,
  },
];

export const OptionsPage = () => <FeaturePage of="options" Face={Face} looks={looks} />;
