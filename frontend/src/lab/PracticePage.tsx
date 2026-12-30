import { useQuery } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import type { Answer, Run } from "../api/types";
import { AnswerView } from "../capability/AnswerView";
import type { Sent } from "../capability/typed";
import { Face } from "../faces/practice/Face";
import { About } from "../guide/About";
import { KEYS } from "../guide/features";
import { answerOf } from "../lib/answer";
import { day as dayOf } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Failed } from "../lib/States";
import { useNames } from "../lib/useNames";
import { wantsStill } from "../land/view";
import { Steps, type Part, type Step } from "../page/Feature";
import { Fits, jobOf } from "../page/FeaturePage";
import looks from "../page/featurePage.module.css";
import { Page, Picture } from "../page/Page";
import { AllBoxes, Blank, Sentence } from "../page/Sentence";
import { Waits } from "../page/Waits";
import { useAgain } from "../run/again";
import { SilverOf } from "../run/Silver";
import { useAsked, type Ask } from "../workspaces/asked";
import { NoAnswer } from "../workspaces/Panels";
import { accountsOf, calledIn, isReplay, reached, sharesOf, yours, type Account } from "./practiceData";
import { orderOf, OrderWords, OwnRules } from "./PracticeOrder";
import { AboutAccount, Allow, DayDone, End, Holds, Left, Market, Review } from "./PracticeParts";
import { Follow, NotStarted, Outcome, usePress } from "./PracticeRun";
import styles from "./practice.module.css";
import { useWrite } from "./useWrite";

const LIST: Ask = { capability: "practice.accounts", given: {} };
const QUESTION = KEYS.practice.question;
const EXAMPLE = "INFY";
const MARKET = "The market that evening", HELD = "What the account holds", ORDER = "More choices for the order";
const Shell = ({ lead, children }: { lead?: ReactNode; children: ReactNode }) => <Page question={QUESTION} close lead={lead}>{children}</Page>;

/** Virtual money, real prices: from today on, or on days that have been. One account at a time. */
export function PracticePage() {
  const [url, setUrl] = useSearchParams(), { again } = useAgain<Sent>();
  const list = useAsked(LIST), all = yours(accountsOf(list.run));
  const chosen = all.find((a) => a.id === url.get("account")) ?? (url.has("account") && list.renewing ? undefined : all.find((a) => !a.has_ended));
  const wantsNew = url.get("new") === "1";
  const open = (id: string) => setUrl({ account: id }, { preventScrollReset: true });
  if (!list.run) return (
    <Shell>{list.state === "missing" ? <Waits says="This is not built into this Finbuzz yet." /> : list.error ? <Failed error={list.error} again={list.again} /> : <Waits works="Reading your practice accounts" />}</Shell>
  );
  if (!answerOf(list.run)) return <Shell><NoAnswer run={list.run} /></Shell>;
  // An account that was opened a moment ago is not in the list yet.
  if (!wantsNew && !chosen && url.has("account") && list.renewing) return <Shell><Waits works="Opening it" /></Shell>;
  if (wantsNew || !chosen) return <Begin all={all} cash={again?.cash} onOpened={open} />;
  return <Opened key={chosen.id} account={chosen} all={all} brought={again} onChoose={open} />;
}

function Picker({ all, chosen, onChoose }: { all: Account[]; chosen: string; onChoose: (id: string) => void }) {
  return (
    <span className="select">
      <select className="input" aria-label="Account" value={chosen} onChange={(e) => onChoose(e.target.value)}>
        {!chosen && <option value="">My accounts</option>}
        {all.map((a) => <option key={a.id} value={a.id}>{a.name}{a.has_ended && " (ended)"}</option>)}
      </select>
      <Icon name="open" />
    </span>
  );
}

// ---------- To begin ----------

const WAYS = { then: "A day of the past", hidden: "A hidden day", now: "From today" } as const;
type Way = keyof typeof WAYS;
const A_DAY = "2020-03-02", CASH = "500000";

/** Three ways to begin. A film that was played before shows what comes of it. */
function Begin({ all, cash = CASH, onOpened }: { all: Account[]; cash?: string | undefined; onOpened: (account: string) => void }) {
  const [url] = useSearchParams(), way = (Object.keys(WAYS).find((w) => w === url.get("way")) ?? "then") as Way;
  const of = useWrite("practice.open", { name: "Main", cash, from_day: A_DAY }, (t): Sent => (way === "now" ? { name: t.name ?? "", cash: t.cash ?? "" } : way === "then" ? { from_day: t.from_day ?? "", cash: t.cash ?? "" } : { surprise: "on", cash: t.cash ?? "" }));
  const film = useQuery({ queryKey: ["sample", "practice.review"], staleTime: Infinity, queryFn: async () => ((await import("../faces/samples/practice__practice.review.json")).default as unknown as { result: { payload: Answer } }).result.payload });
  const over = (run: Run) => { const id = answerOf(run)?.data.account; if (typeof id === "string") onOpened(id); };
  const money = <Blank path="cash" name="Virtual money" before="₹" />;
  return (
    <Shell lead={
      <div className="row">
        {all.length > 0 && <Picker all={all} chosen="" onChoose={onOpened} />}
        <nav className={looks.looks} aria-label="How to begin">
          {(Object.keys(WAYS) as Way[]).map((w) => <Link key={w} to={`?new=1&way=${w}`} aria-current={w === way ? "page" : undefined} replace preventScrollReset onClick={() => of.pressed.forget()}>{WAYS[w]}</Link>)}
        </nav>
      </div>
    }>
      <Sentence of={of} button="Begin" works="Opening it" recorded={!!film.data}>
        {way === "then" ? <>I begin on the evening of <Blank path="from_day" name="First evening" /> with {money} that is not real.</>
          : way === "hidden" ? <>I begin with {money} on a day I am not told. The shares are called A, B, C until I end it.</>
          : <>I begin today with {money} that is not real, in an account called <Blank path="name" name="Name of the account" />.</>}
      </Sentence>
      {of.pressed.id && <Follow key={of.pressed.id} pressed={of.pressed} onOver={over} says={way === "now" ? "Opening it" : "Looking up that evening"} />}
      {film.data ? <Picture label="A practice account that was played before, evening by evening"><Fits><Face answer={film.data} still={wantsStill()} /></Fits></Picture> : <Waits works="Reading" />}
    </Shell>
  );
}

// ---------- One account ----------

function Opened({ account: saved, all, brought, onChoose }: { account: Account; all: Account[]; brought: Sent | undefined; onChoose: (id: string) => void }) {
  const [url] = useSearchParams();
  const called = calledIn(saved, all), past = isReplay(saved), given = { account: called };
  const [now, setNow] = useState<{ day: string; value: string } | null>(null);
  // The list follows a moment after the day. Until then the answer to the press is what is known.
  const account = now && (!saved.day || now.day > saved.day) ? { ...saved, ...now } : saved;

  const film = useAsked({ capability: "practice.review", given }), itself = useAsked({ capability: "practice.account", given });
  const market = useAsked(account.has_ended ? null : { capability: "practice.look", given });
  const day = usePress(), [played, setPlayed] = useState<Answer | null>(null);
  const goes = (more: Record<string, unknown> = {}) => day.press(past
    ? { capability: "practice.next_day", given: { account: called, after: account.day, ...more } }
    : { capability: "practice.catch_up", given: { account: called, ...more } });
  const over = (run: Run) => { const answer = answerOf(run), at = reached(answer); setPlayed(answer); if (at) setNow(at); };

  const listed = sharesOf(market.run && answerOf(market.run)), names = useNames(account.is_hidden ? [] : listed.map(([s]) => s), account.market);
  const shares = listed.map(([s, name]): [string, string] => [s, names[s] ?? name]);
  const order = useWrite("practice.order", { side: "buy", kind: "market", quantity: "10", market: account.market, ...brought }, (typed) => { const { market: _, ...rest } = orderOf(typed, called); return rest; });
  const symbol = order.typed.symbol || url.get("share") || "", [looked, setLooked] = useState(symbol);
  // An example stands there first, so that the sentence is whole. Not the day's best one: that would look like advice.
  const first = shares.find(([s]) => s === EXAMPLE)?.[0] ?? shares.map(([s]) => s).sort()[0];
  useEffect(() => { if (!order.typed.symbol && (symbol || first)) order.put("symbol", symbol || first!); }, [symbol, first]);
  useEffect(() => { if (looked && order.typed.symbol && looked !== order.typed.symbol) setLooked(order.typed.symbol); }, [order.typed.symbol]);
  const look = (share: string) => { setLooked(share); if (share) order.put("symbol", share); };
  /** The evening on which the last order was given. After it, what was said of it is old. */
  const [on, setOn] = useState(account.day);
  useEffect(() => { if (on !== account.day) order.pressed.forget(); }, [account.day]);
  const placed = (run: Run) => { if (answerOf(run)) order.empty("quantity", "price", "give_up", "why"); };
  const rules = order.form?.fields.find((f) => f.name === "rules")?.fields ?? [];

  const [call, setCall] = useState<{ name: string; turn: number }>();
  const show = (name: string) => setCall((was) => ({ name, turn: (was?.turn ?? 0) + 1 }));
  const review = film.run && answerOf(film.run), own = itself.run && answerOf(itself.run);
  // The account alone does not know its evenings. It stands in only when there is no film.
  const answer = review ?? (film.run || film.state === "failed" || film.state === "missing" ? own : null) ?? null, why = order.typed.why;
  const steps: Step[] = [
    account.has_ended ? { name: "Begin another", to: "?new=1" } : { name: past ? "See the market that evening" : "See the market", part: MARKET },
    { name: "Write down what I learned", to: "/app/lab/journal?look=journal.new_idea", state: { again: { ...(symbol && !account.is_hidden && { symbol }), ...(why && { statement: why }) } } },
    past ? { name: "Test my idea on years", to: "/app/lab/test" } : { name: "Practise on past days", to: "?new=1" },
  ];
  const parts: Part[] = [
    ...(account.has_ended ? [] : [{ name: MARKET, show: () => <Market account={account} called={called} symbol={looked} onLook={look} /> }]),
    { name: HELD, show: () => <Holds account={account} called={called} onLook={(share) => { look(share); show(MARKET); }} /> },
    ...(review ? [{ name: "Each trade and why", show: () => <Review answer={review} /> }] : []),
    ...(account.has_ended ? [] : [{ name: ORDER, show: () => <AllBoxes of={order} button="Place the order" /> }]),
    { name: "How an order is filled", show: () => <AboutAccount account={account} /> },
    ...(!account.has_ended && past ? [{ name: "End this replay", show: () => <End account={account} called={called} /> }] : []),
    ...(answer ? [{ name: "Every figure", show: () => <AnswerView answer={answer} bare /> }] : []),
    { name: "How this works", show: () => <About feature="practice" /> },
  ];
  return (
    <Shell lead={
      <div className="row">
        {all.length > 1 ? <Picker all={all} chosen={account.id} onChoose={onChoose} /> : <span className="chip">{account.name}</span>}
        <Link className="button bare" to="?new=1" viewTransition><Icon name="new" />Begin another</Link>
      </div>
    }>
      {account.has_ended
        ? <p className={styles.ended}>This replay is over. What you did stays, and no order is possible any more.</p>
        : (
          <Sentence of={{ ...order, go: () => { setOn(account.day); order.go(); } }} button="Place the order" works="Checking it" under={rules.length > 0 && <OwnRules rules={rules} />}>
            <OrderWords shares={shares} currency={account.market === "US" ? "$" : "₹"} />
          </Sentence>
        )}
      {!account.has_ended && (
        <div className={styles.came}>
          <Allow />
          <Left followed={day.id} />
          {order.pressed.id && on === account.day && <Follow key={order.pressed.id} pressed={order.pressed} says="The check looks at it" onOver={placed}>{(run) => <Placed run={run} />}</Follow>}
          <NotStarted error={day.error} />
          {day.id && <Follow key={day.id} pressed={day} says={past ? "The day goes by" : "Working out the finished days"} onOver={over}>{(run) => <DayDone run={run} day={day} onNext={goes} />}</Follow>}
        </div>
      )}
      {answer
        ? (
          <>
            <Picture label={`Your practice money, evening by evening, beside the index${account.day ? `, up to ${dayOf(account.day)}` : ""}`}>
              <Fits>
                <SilverOf id={order.pressed.busy ? order.pressed.id : day.busy ? day.id : film.run?.id ?? itself.run?.id ?? ""} job={jobOf("practice", `Go through my practice account ${account.name}. Give the result beside the index, all charges, and how many orders the check refused. Place no order.`)} works="Working it out">
                  <Face answer={answer} more={{ ...(own && { "practice.account": own }), ...(played && { "practice.next_day": played }) }} still={wantsStill()} busy={day.busy}
                    {...(!account.has_ended && { onTry: ({ days, until_something }: Record<string, unknown>) => goes({ ...(Number(days) > 1 && { days }), ...(until_something ? { until_something } : {}) }) })}
                    onOpen={(what) => { if (what.kind === "share" && !account.has_ended) { look(what.id); show(MARKET); } else show(HELD); }} />
                </SilverOf>
              </Fits>
            </Picture>
            <Steps run={film.run} steps={steps} more={{ answer, call, parts }} />
          </>
        )
        : film.error ?? itself.error ? <Failed error={(film.error ?? itself.error)!} again={film.again} />
        : film.run && itself.run ? <NoAnswer run={film.run} /> : <Waits works="Reading the account" />}
    </Shell>
  );
}

/** What the check said is worth a line of its own: it is why an order waits or does not. */
function Placed({ run }: { run: Run }) {
  const check = answerOf(run)?.facts.find((f) => f.label.startsWith("Check before"));
  return <Outcome run={run}>{check && <p className="small">{check.label}: {String(check.value)}.</p>}</Outcome>;
}
