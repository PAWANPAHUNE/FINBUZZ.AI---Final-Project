import { useNavigate } from "react-router";
import type { Answer } from "../api/types";
import { AnswerTable } from "../capability/AnswerTable";
import { useFilling } from "../capability/form";
import { ungrouped, type Sent } from "../capability/typed";
import { Face } from "../faces/journal/Face";
import { More } from "../faces/journal/More";
import { readJournal } from "../faces/journal/read";
import { money } from "../lib/figures";
import type { Part, Step } from "../page/Feature";
import { FeaturePage, type Given, type Look } from "../page/FeaturePage";
import { Blank, OpenWord, Word } from "../page/Sentence";

const STORY = "journal.idea", NEW = "journal.new_idea", ALL = "journal.results", HABITS = "risk.trade_coach";

/** The idea of an answer, as the journal keeps it. */
const ideaOf = ({ answer }: Pick<Given, "answer">) => (answer.data?.idea ?? (answer.data?.planned_entry !== undefined ? answer.data : {})) as Record<string, unknown>;
const said = (value: unknown) => (value === null || value === undefined ? "" : String(value));
const plan = (idea: Record<string, unknown>) => ({ entry: said(idea.planned_entry), stop: said(idea.stop), symbol: said(idea.symbol) });

/** What the trade needs next, by where it stands. */
function stepsOf(g: Given): Step[] {
  const idea = ideaOf(g), [trade] = readJournal(g.answer).stories, again = { idea: said(idea.id) }, { entry, stop, symbol } = plan(idea);
  if (!trade) return [{ name: "Write down an idea", to: `?look=${NEW}` }];
  if (trade.state === "idea") return [
    { name: "How many can I afford?", to: "/app/portfolio/size", state: { again: { ...(entry && { entry }), ...(stop && { stop }), ...(symbol && { symbol }) } } },
    { name: "I bought it", to: "/app/c/journal.entry", state: { again } },
    { name: "Practise it first", to: "/app/lab/practice", state: { again: { symbol, ...(stop && { give_up: stop }) } } },
  ];
  if (trade.state === "held") return [
    { name: "I sold it", to: "/app/c/journal.exit", state: { again } },
    { name: "Change my stop or aim", to: "/app/c/journal.change_plan", state: { again } },
    { name: "What does protection cost?", to: "/app/portfolio/options", state: { again: { symbol } } },
  ];
  return [
    { name: "See all trades together", to: `?look=${ALL}` },
    { name: "Test my idea on years", to: "/app/lab/test" },
    { name: "Write down the next idea", to: `?look=${NEW}` },
  ];
}
const whole = (g: Given): Part[] => [{ name: "The whole story", show: () => <More trade={readJournal(g.answer).stories[0] ?? null} /> }];
const tables = (answer: Answer): Part[] => (answer.tables ?? []).filter((t) => t.rows.length > 1).map((table) => ({ name: table.title, show: () => <AnswerTable table={table} market={answer.market ?? "IN"} /> }));

function Because() {
  const { typed, put } = useFilling();
  return <Word name="Why it should work" value={typed.statement ?? ""} empty="my reason" wide put={(to) => put("statement", to)} />;
}

/** The plan as it is typed, before anything is saved. */
const drafted = (sent: Sent): Answer => ({
  status: "ok", market: sent.market === "US" ? "US" : "IN", headline: "", facts: [], tables: [], charts: [], notes: [], sources: [],
  data: {
    id: "typed", status: "idea", symbol: sent.symbol ?? "", statement: sent.statement ?? "", kind: sent.kind ?? "", market: sent.market ?? "IN", short: sent.short === "true",
    planned_entry: ungrouped(sent.planned_entry ?? ""), stop: ungrouped(sent.stop ?? ""), target: ungrouped(sent.target ?? ""),
  },
}) as unknown as Answer;

const looks: Look[] = [
  {
    id: STORY, name: "One trade", button: "Show it", works: "Reading your journal",
    says: <>Tell me the story of <Blank path="idea" name="Which trade" />.</>,
    picture: "The plan of a trade as threads, and what the price then did",
    sample: () => import("../faces/samples/journal__journal.look_back.json"),
    steps: stepsOf, behind: whole,
    job: (g) => { const idea = ideaOf(g); return `Look at my trade in ${said(idea.symbol)} in the journal. Say what I planned, what happened, and what I should learn from it.`; },
  },
  {
    id: NEW, name: "A new idea", button: "Write it down", works: "Writing it down", writes: true,
    says: <>I plan a <Blank path="kind" name="Kind of trade" empty="trade" /> in <Blank path="symbol" name="Share" empty="a share" />: buy at <Blank path="planned_entry" name="Price at which you would buy" before="₹" empty="a price" />, give up at <Blank path="stop" name="Price at which you give up" before="₹" empty="a price" />, aim for <Blank path="target" name="Your aim" before="₹" empty="a price" />, because <Because />.</>,
    picture: "Your plan: the price to buy, the price to give up and the aim",
    draft: (of) => drafted(of.sent),
    steps: stepsOf,
    job: (g) => { const idea = ideaOf(g); return `I want to buy ${said(idea.symbol)} at ${money(said(idea.planned_entry))}, give up at ${money(said(idea.stop))} and aim for ${money(said(idea.target))}. My reason: ${said(idea.statement)}. Say what speaks against it.`; },
  },
  {
    id: ALL, name: "All together", button: "Add them up", works: "Adding up",
    says: <>Add up all my finished trades in <Blank path="market" name="Market" />.</>,
    picture: "Every finished trade as a bead: won to the right, lost to the left",
    sample: () => import("../faces/samples/journal__journal.results.json"),
    steps: () => [{ name: "Which habits cost me money?", to: `?look=${HABITS}` }, { name: "Look at one trade", to: "?" }, { name: "Write down an idea", to: `?look=${NEW}` }],
    behind: ({ answer }) => tables(answer),
  },
  {
    id: HABITS, name: "My habits", button: "Look for habits", works: "Matching purchases and sales",
    says: (_, more) => <>Look for habits in <OpenWord onOpen={more}>these trades</OpenWord>. I lose at most <Blank path="most_loss" name="Most that one trade may lose, in percent" after="%" /> in one, and buy at most <Blank path="most_trades" name="Most purchases in one day" /> times a day.</>,
    picture: "Trades with a habit against those without it, over the line of no gain",
    sample: () => import("../faces/samples/journal__risk.trade_coach.json"),
    steps: () => [{ name: "See all trades together", to: `?look=${ALL}` }, { name: "Set my own limits", to: "/app/settings/rules" }, { name: "Write down an idea", to: `?look=${NEW}` }],
    job: () => "Look at the finished trades in my journal. Say which habit cost me the most money, with the figures, and whether there are enough trades to learn from.",
    behind: ({ answer }) => tables(answer),
  },
];

export function JournalPage() {
  const go = useNavigate();
  return <FeaturePage of="journal" Face={Face} looks={looks} onOpen={(what, given) => void go(`/app/c/${what.id}`, { state: { again: { idea: said(ideaOf(given).id), kind: "lessons" } }, viewTransition: true })} />;
}
