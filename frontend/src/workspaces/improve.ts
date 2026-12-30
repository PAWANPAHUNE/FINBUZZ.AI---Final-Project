import type { Panel } from "./types";

/* What the page "Improvement" (src/harness) shows one press away. */
export const WAITING: Panel = { capability: "improve.waiting", title: "Changes that wait for you", given: () => ({}), show: "answer" };
export const IDEAS: Panel = { capability: "studio.skill_ideas", title: "What a new skill could do", given: () => ({}), show: ["headline", "facts"], about: "Only the words of your questions and tasks are compared. No model was asked." };
export const TRIALS: Panel = { capability: "improve.trials", title: "Trials", given: () => ({}), show: "answer" };
export const WITH_AND_WITHOUT: Panel = { capability: "improve.four_way", title: "Finbuzz with and without what it learnt", given: () => ({}), show: "answer" };
