import { useMemo } from "react";
import type { Run as Kept } from "../api/types";
import { answerOf } from "../lib/answer";
import { Icon } from "../lib/Icon";
import type { Story } from "../run/harness";
import { held } from "../run/story";
import { mainFigure } from "../run/View";
import { verdictOf } from "./verdict";
import styles from "./gym.module.css";

/** The answer's own line about its main figure. */
export function saysOf(story: Story, run: Kept): string {
  const main = mainFigure(story, run), text = main && String(held(run.result?.payload)[main.where] ?? "");
  return verdictOf(text || String(held(answerOf(run)?.data).text ?? answerOf(run)?.headline ?? ""), text ? main : null);
}

/** What came out, and one warning when it could change what you do. `brief`: the page of the job says
 *  the rest, such as an exam that its model has not passed. */
export function Verdict({ story, run, brief = false }: { story: Story; run: Kept; brief?: boolean }) {
  const says = useMemo(() => saysOf(story, run), [story, run]);
  const answer = answerOf(run), part = answer?.status === "partial", untested = !brief && story.checks.exams.some((e) => e.state !== "passed");
  const warns = part && untested ? "Not complete, and this model has no passed exam for such work. Check it first."
    : part ? "Not complete. The whole answer says what is missing."
      : answer?.status === "stale" ? "It rests on old figures."
        : untested ? "This model has no passed exam for such work. Check it before you rely on it." : "";
  return (
    <>
      <p className={styles.verdict}>{says}</p>
      {warns && <p className={styles.warns}><Icon name="alert" />{warns}</p>}
    </>
  );
}
