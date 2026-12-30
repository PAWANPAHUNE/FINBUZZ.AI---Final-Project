import { Navigate, useNavigate, useParams, useSearchParams } from "react-router";
import type { Answer } from "../api/types";
import { AnswerTable } from "../capability/AnswerTable";
import { useFilling } from "../capability/form";
import { asText } from "../capability/typed";
import { text } from "../faces/portfolio/answer";
import { Face } from "../faces/test/Face";
import { More, Rules } from "../faces/test/More";
import { readTest } from "../faces/test/read";
import { day, money } from "../lib/figures";
import type { Part, Step } from "../page/Feature";
import { FeaturePage, type Look } from "../page/FeaturePage";
import { Blank, ChoiceWord, OpenWord, Word } from "../page/Sentence";
import type { Featured } from "../page/useFeature";
import { isName, numberOf, RULE_NAMES, ruleOf, saidOf, sharesOf, withNumber, withRule, withShares } from "./rules";
import { useStrategies } from "./useStrategies";

const LUCK = "backtest.robust", TRIES = "backtest.evidence";
const nameIn = (answer: Answer) => text(answer.data?.name);

/** The rules of the box "strategy", in the words of the sentence. */
function RuleWords({ of, more }: { of: Featured; more: () => void }) {
  const { typed, put } = useFilling(), saved = useStrategies();
  const now = typed.strategy ?? "", usual = asText(of.form?.fields.find((f) => f.path === "strategy")?.start), named = isName(now), rule = named ? null : ruleOf(now);
  const choose = <ChoiceWord name="The rules" value={named ? now : rule ?? ""} put={(to) => put("strategy", RULE_NAMES.some((r) => r.value === to) ? withRule(now, to as never, usual) : to)}
    groups={[{ name: "A plain rule", choices: RULE_NAMES }, { name: "Saved by you", choices: [...new Set([...saved, ...(named ? [now] : [])])].map((n) => ({ value: n, text: `“${n}”` })) }]} />;
  const number = (param: string, name: string) => <Word name={name} figure value={numberOf(now, param)} put={(to) => put("strategy", withNumber(now, param, to))} />;
  if (named) return <>I follow my rules {choose}</>;
  if (!rule) return <>I follow <OpenWord onOpen={more}>my own rules</OpenWord></>;
  return (
    <>
      I buy shares of <Word name="Shares it may buy: an index, or symbols with commas" value={sharesOf(now)} put={(to) => put("strategy", withShares(now, to))} /> {choose}{" "}
      {rule === "breakout" ? <>of {number("up_days", "Days of the high")} days, and sell at a low of {number("down_days", "Days of the low")} days</> : <>of {number("slow", "Days of the average")} days</>}
    </>
  );
}

/** One of the saved strategies. The two checks take a name or a run, never both. */
function SavedWord({ of, path }: { of: Featured; path: string }) {
  const { typed, put } = useFilling(), saved = useStrategies(), now = typed[path] || (of.answer ? nameIn(of.answer) : "");
  const choices = [...new Set([...saved, now])].filter(Boolean).map((n) => ({ value: n, text: `“${n}”` }));
  if (!choices.length) return <Blank path={path} name="Name of a saved strategy" empty="their name" />;
  return <ChoiceWord name="A saved strategy" value={now} groups={[{ name: "Saved by you", choices }]} put={(to) => { put("run", ""); put(path, to); }} />;
}

const looks: Look[] = [
  {
    id: "backtest.run", name: "The test", button: "Test it", works: "Going through every day",
    says: (of, more) => <><RuleWords of={of} more={more} /> from <Blank path="start" name="First day" /> to <Blank path="end" name="Last day" /> with <Blank path="cash" name="Money at the beginning" before="₹" />.</>,
    picture: "What your rules and the index made of the same money, day by day, and the worst fall on the way",
    sample: () => import("../faces/samples/test__backtest.run.json"),
    steps: ({ answer, sent }): Step[] => [
      ...(nameIn(answer) ? [{ name: "Was it only luck?", to: `?look=${LUCK}`, state: { again: { strategy: nameIn(answer) } } }] : []),
      { name: "Practise it by hand", to: "/app/lab/practice", state: { again: { cash: sent.cash } } },
      { name: "Write down what I learned", to: "/app/lab/journal?look=journal.new_idea", state: { again: { statement: learned(answer, sent.strategy ?? "") } } },
    ],
    job: ({ sent }) => `Test ${saidOf(sent.strategy ?? "")}, from ${day(sent.start ?? null)} to ${day(sent.end ?? null)} with ${money(sent.cash?.replaceAll(",", ""))}. Give the money at the end, the worst fall and the index beside it. Then check if it was more than luck.`,
    behind: ({ answer }): Part[] => {
      const view = readTest(answer);
      return [
        { name: "The money and the trades", show: () => <More view={view} /> },
        ...(view.rules.length ? [{ name: "The rules in words", show: () => <Rules view={view} /> }] : []),
      ];
    },
  },
  {
    id: LUCK, name: "Only luck?", button: "Check it", works: "Trying it in twenty other ways",
    says: (of) => <>I check my rules <SavedWord of={of} path="strategy" /> against luck.</>,
    picture: "What the same rules made with other numbers, at twice the costs and begun on other days",
    sample: () => import("../faces/samples/test__backtest.robust.json"),
    steps: (g) => [
      { name: "See every try", to: `?look=${TRIES}`, state: { again: { name: nameIn(g.answer) || g.sent.strategy } } },
      { name: "Change the rules", to: "?" },
      { name: "Practise it by hand", to: "/app/lab/practice" },
    ],
    job: ({ sent, answer }) => `Check whether my saved strategy “${nameIn(answer) || sent.strategy}” was more than luck: other numbers, twice the costs, other first days. Say which check it did not pass.`,
    behind: ({ answer }) => tables(answer, "What was checked", "Other numbers, one at a time", "Begun on other days"),
  },
  {
    id: TRIES, name: "My tries", button: "Show them", works: "Reading your tests",
    says: (of) => <>Show me every try of my rules <SavedWord of={of} path="name" />.</>,
    picture: "Every try of these rules in its order, and the last days that nobody has looked at",
    sample: () => import("../faces/samples/test__backtest.evidence.json"),
    steps: (g) => [
      { name: "Was it only luck?", to: `?look=${LUCK}`, state: { again: { strategy: nameIn(g.answer) || g.sent.name } } },
      { name: "Change the rules", to: "?" },
      { name: "Practise it by hand", to: "/app/lab/practice" },
    ],
    job: ({ sent, answer }) => `Look at every try of my saved strategy “${nameIn(answer) || sent.name}”. Say how strong the evidence is and what speaks against it.`,
    behind: ({ answer }) => tables(answer, "Every try"),
  },
];
const learned = (answer: Answer, strategy: string) => {
  const view = readTest(answer);
  return `I tested ${saidOf(strategy)}. It made ${view.mine} a year, the index ${view.index}.`;
};
const tables = (answer: Answer, ...titles: string[]): Part[] => titles.flatMap((title) => {
  const table = answer.tables?.find((t) => t.title === title);
  return table ? [{ name: title, show: () => <AnswerTable table={table} market={answer.market ?? "IN"} /> }] : [];
});

export function TestPage() {
  const { key } = useParams(), [params] = useSearchParams(), go = useNavigate();
  const mine = useStrategies()[0];
  // The address of one saved strategy, from before: its tries.
  if (key && !params.get("look")) return <Navigate to={`/app/lab/test?look=${TRIES}`} state={{ again: { name: key } }} replace />;
  // The two checks are of a saved strategy: the person's own, not the example's. Who has none is asked
  // nothing, and the recorded example stands.
  const checks: Record<string, string> = { [LUCK]: "strategy", [TRIES]: "name" };
  const shown = looks.map((l) => (checks[l.id] ? { ...l, asks: !mine, own: mine ? { [checks[l.id]!]: mine } : undefined } : l));
  return <FeaturePage of="test" Face={Face} looks={shown} onOpen={(what, given) => void go(`/app/c/${what.id}`, { state: { again: { strategy: nameIn(given.answer) } }, viewTransition: true })} />;
}
