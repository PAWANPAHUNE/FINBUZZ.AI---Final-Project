import type { Run } from "../api/types";

const ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

/** The checks of a backtest. */
const CHECKS = [
  ["Is it more than luck?", "backtest.robust"],
  ["Look at the unseen days", "backtest.unseen"],
  ["Score this backtest", "backtest.expert"],
  ["Evidence for this strategy", "backtest.evidence"],
] as const;

const ofATest = (run: Run, data: Record<string, unknown>) =>
  run.ref.startsWith("backtest-") || (run.ref.startsWith("backtest.") && !!data.try_id)
    ? CHECKS.filter(([, name]) => name !== run.ref).map(([text, name]) => ({ text, to: `/app/c/${name}?run=${run.id}` }))
    : [];

/** Services whose answer holds a strategy as a file. */
const RULES = ["strategy.from_words", "strategy.check"];

/** What can be done next with a finished result (web/leads.after on the server): links that carry
 *  nothing but an id. */
export function nextSteps(run: Run): { text: string; to: string }[] {
  const payload = run.result?.payload;
  if (run.status !== "done" || !["service", "workflow"].includes(run.kind) || !payload) return [];
  const data = (payload.data ?? {}) as Record<string, unknown>;
  const plans = Array.isArray(data.plans) ? data.plans.length > 0 : !!data.plans;
  // Finished rules go on into the box of the next service: the page reads them from this run.
  const rules = RULES.includes(run.ref) && typeof data.strategy === "string";
  return [
    ...(rules ? [{ text: "Test it on past prices", to: `/app/c/backtest.run?rules=${run.id}` }, { text: "Save it", to: `/app/c/strategy.save?rules=${run.id}` }] : []),
    ...(run.ref.startsWith("portfolio.") && plans ? [{ text: "Save one of these plans", to: `/app/c/portfolio.save_plan?run=${run.id}` }] : []),
    ...(run.ref === "report.make" && ID.test(String(data.proof)) ? [{ text: "Check this report", to: `/app/c/report.verify?file=${String(data.proof)}` }] : []),
    ...ofATest(run, data),
    ...(!run.ref.startsWith("report") ? [{ text: "Make a report of this", to: `/app/c/report.make?run=${run.id}` }] : []),
  ];
}
