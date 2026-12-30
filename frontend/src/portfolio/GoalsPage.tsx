import { Fragment } from "react";
import { fact } from "../faces/portfolio/answer";
import { Face } from "../faces/goals/Face";
import { asText } from "../capability/typed";
import { money } from "../lib/figures";
import { FeaturePage, type Look } from "../page/FeaturePage";
import { Blank, LineWord } from "../page/Sentence";

const plain = (text: string | undefined) => (text ?? "").replaceAll(",", "");
const lines = (text: string | undefined) => (text ?? "").split("\n").filter((l) => l.trim());

const looks: Look[] = [
  {
    id: "goals.plan", name: "My goals", button: "Is it enough?", works: "Trying 4,000 futures",
    says: (of) => <>I put in <Blank path="can_pay" name="What you can put in each month" before="₹" /> a month. {lines(of.sent.goals).map((_, n) => (
      <Fragment key={n}><LineWord path="goals" line={n} at={0} name={`Goal ${n + 1}`} /> costs <LineWord path="goals" line={n} at={1} figure name={`Cost of goal ${n + 1} today`} before="₹" /> today and is due in <LineWord path="goals" line={n} at={2} figure name={`Years to goal ${n + 1}`} /> years, with <LineWord path="goals" line={n} at={3} figure name={`Already saved for goal ${n + 1}`} before="₹" empty="0" /> saved. </Fragment>
    ))}I raise the payment <Blank path="step_up" name="Raise of the payment each year" after="%" empty="0" /> a year, and assume <Blank path="grows" name="Growth assumed a year" after="%" /> growth a year.</>,
    picture: "In how many futures the money is enough",
    steps: (g) => [
      { name: "Share it out each month", to: "/app/portfolio/build?look=portfolio.contribute", state: { again: { amount: g.sent.can_pay } } },
      { name: "Can I stop working?", to: "?look=goals.retire" },
      { name: "A deposit or a bond?", to: "/app/portfolio/tax?look=income.compare" },
    ],
    job: (g) => `I can put in ${money(plain(g.sent.can_pay))} a month. My goals, with their cost today, the years to them and what is saved: ${lines(g.sent.goals).join("; ")}. Find the monthly sum that is enough in 80 of 100 futures. Show it again for 90 of 100, and say what you assumed.`,
  },
  {
    id: "goals.retire", name: "Stop working", button: "Will it last?", works: "Trying the futures", quick: true,
    says: <>I am <Blank path="age" name="Your age" />, want to stop at <Blank path="stop_at" name="Age at which you stop" />, and will spend <Blank path="spending" name="What you will spend each month" before="₹" /> a month. <Blank path="saved" name="Already put aside" before="₹" /> is saved, and I add <Blank path="can_pay" name="What you put in each month" before="₹" /> a month.</>,
    picture: "In how many futures the money lasts",
    steps: (g) => [
      { name: "Share it out each month", to: "/app/portfolio/build?look=portfolio.contribute", state: { again: { amount: asText(fact(g.answer, "Needed each month until you stop")?.value) } } },
      { name: "Look at my other goals", to: "?" },
    ],
    job: (g) => `I am ${g.sent.age} and want to stop working at ${g.sent.stop_at}. I will spend ${money(plain(g.sent.spending))} a month, ${money(plain(g.sent.saved))} is saved, and I add ${money(plain(g.sent.can_pay))} a month. Say in how many of 100 futures the money lasts, and what would make it 80.`,
  },
  {
    id: "sums.sip", name: "A monthly sum", button: "What could it become?", works: "Adding up",
    says: <><Blank path="monthly" name="Money put in each month" before="₹" /> a month for <Blank path="months" name="Number of months" /> months, at <Blank path="yearly_return" name="Assumed return a year" after="%" /> a year.</>,
    picture: "What the monthly sum could become",
    steps: (g) => [
      { name: "Plan a goal with it", to: "?", state: { again: { can_pay: g.sent.monthly } } },
      { name: "Share it out each month", to: "/app/portfolio/build?look=portfolio.contribute", state: { again: { amount: g.sent.monthly } } },
    ],
    job: (g) => `Work out what ${money(plain(g.sent.monthly))} a month for ${g.sent.months} months could become at ${g.sent.yearly_return}% a year, and again at half that return.`,
  },
];

export const GoalsPage = () => <FeaturePage of="goals" Face={Face} looks={looks} />;
