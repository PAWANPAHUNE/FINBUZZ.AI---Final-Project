import type { PlaceGuide } from "./shape";

/** The six places of the menu: what each is for, and what to do there first. */
export const PLACES: PlaceGuide[] = [
  {
    key: "today", name: "Today",
    question: "What happened, what does it mean for what I own, and what should I look at?",
    when: "Each morning before the market opens, and each evening after it has closed.",
    holds: ["How the markets ended.", "What changed since your last look.", "News and dates of the shares you own."],
    features: ["day"],
    first: "Press the morning brief. It needs nothing from you.",
  },
  {
    key: "agents", name: "Agents",
    question: "Can somebody do this whole job for me?",
    when: "When a question needs several steps, and you do not want to walk from page to page.",
    holds: ["The Agent Gym, where you give a job in your own words.", "Earlier jobs, with every step they took."],
    features: ["gym"],
    first: "Give the example job and follow its steps until the answer.",
  },
  {
    key: "research", name: "Research",
    question: "What is worth a closer look, and what is wrong with it?",
    when: "When you look for a new share, or doubt one that you own.",
    holds: ["The health of the market and its sectors.", "News on your shares.", "A search by your own rules.", "One company with its accounts and warnings.", "Answers from a document, with the page."],
    features: ["market", "sectors", "news", "find", "share", "evidence"],
    first: "Look at one share that you know well.",
  },
  {
    key: "portfolio", name: "Portfolio",
    question: "How am I doing, and what could hurt me?",
    when: "Once a month, before a larger purchase, and before the financial year ends.",
    holds: ["What you own, with its limits and its risks.", "How many shares fit, and what a trade costs.", "A plan inside your limits.", "Protection, goals and tax."],
    features: ["portfolio", "size", "build", "options", "goals", "tax"],
    first: "Look at the example portfolio, then save your own.",
  },
  {
    key: "lab", name: "Lab",
    question: "Would my idea have worked?",
    when: "Before you put real money behind an idea.",
    holds: ["A test of your rules on past prices.", "An account with virtual money.", "A journal of your ideas, results and lessons."],
    features: ["test", "practice", "journal"],
    first: "Test the example strategy and compare it with the index.",
  },
  {
    key: "harness", name: "Harness",
    question: "How do my agents think, and what may they do?",
    when: "When you want to know how an answer was made, or to set what agents may use.",
    holds: ["What Finbuzz remembers of you.", "All services and written methods.", "Your files.", "The models and the exams they passed or not.", "Every run, step by step."],
    features: [],
    first: "Open the last run and read its steps from the top.",
  },
];
