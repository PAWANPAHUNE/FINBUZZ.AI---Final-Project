import { AGENT_CHECK, KEPT_CLOSED, KEPT_PRIVATE, ROLES, from } from "./behind";
import type { FeatureGuide } from "./shape";

export const gym: FeatureGuide = {
  key: "gym",
  question: "Can somebody do this whole job for me?",
  forWhom: "Anyone who has a question that needs several steps, and no wish to walk from page to page.",
  when: "When one page is not enough: look up, calculate, compare and write it down.",
  give: [
    { what: "The job, in your own words", example: "What is the monthly payment on 50 lakh at 8.5% for 20 years?", leftOut: null },
    { what: "Rules that must hold", example: "None", leftOut: "Only the rules that you saved as notes count, if they fit." },
    { what: "Files that belong to it", example: "None", leftOut: "The agent works without a file." },
    { what: "How much effort it may use", example: "Normal", leftOut: "Normal: up to 12 calls to a model for the general role." },
    { what: "Who leads the work: one of 30 roles", example: "Lead agent", leftOut: "The lead agent, who may use every service that an agent may use." },
  ],
  get: [
    "One answer, in which each figure leads to the step that made it.",
    "Every step, open for you to read, also while it works.",
    "A question to you before anything is changed.",
    "What it left out, what it assumed and what nobody checked.",
  ],
  helps: {
    decision: "Which jobs you still do yourself, and which you only check.",
    example: "Asked about a loan of ₹50,00,000 at 8.5% for 20 years, it answered ₹43,391.16 a month after 5 calls to a model.",
    samples: ["gym__gym.task"],
  },
  steps: [
    "Open Agents and choose a job, or type your own.",
    "Press start and follow the steps, or leave: the work goes on.",
    "Answer if it asks you for a yes.",
    "Read the answer, then open the step behind a figure.",
  ],
  next: [
    { key: "evidence", why: "Check the answer against a document of yours.", opens: "files.check_text", brings: [{ what: "the answer", into: "text" }] },
    { key: "journal", why: "Keep the answer as a reason for an idea.", opens: "journal.new_idea", brings: [{ what: "the answer", into: "reasons" }] },
  ],
  agent: {
    role: ROLES["master-orchestrator"],
    effort: "normal",
    task: "What is the monthly payment on 50 lakh at 8.5% for 20 years?",
    change: [{ word: "50 lakh at 8.5% for 20 years", to: "your loan" }],
    needs: ["sums.loan"],
    sees: "figures",
    withFigures: null,
  },
  behind: {
    services: [
      { id: "gym.task", name: "Do a task", does: "Runs a whole job: plan, services, checks and answer." },
      { id: "memory.search", name: "Find in memory", does: "Finds what you told Finbuzz earlier." },
      { id: "studio.skills", name: "Your skills", does: "Lists 81 written methods, and those you added." },
      { id: "risk.stop_orders", name: "Stop all orders", does: "One switch: no program may send an order until you allow it." },
    ],
    address: { starts: "POST /api/gym", reads: "GET /api/runs/{run_id}" },
    sources: [
      from("you", "Your task, your rules, your notes and your files."),
      from("yahoo", "Prices, if a service of the task reads them."),
      from("nse_files", "Prices and company notices, if a service of the task reads them."),
    ],
    model: {
      works: "leads the work",
      who: "Claude for judgement and deep work. GPT-OSS on Groq's free plan for lighter roles.",
      does: "It chooses the next step and writes the answer. Services and exact sums make the figures.",
    },
    loop: {
      alone: "This is the loop: think, use up to four tools, read what came, think again, answer, check, repair.",
      turns: "Quick takes 2 calls. Normal takes 8 to 14, by role. Deep takes twice as many, with up to three helpers.",
      tools: "Find a service, open it, use it, calculate, write down a decision, or ask a helper. Writing programs is on trial.",
      limits: "Calls, tokens and minutes are fixed before it starts. After three steps without anything new it has to answer.",
    },
    context: {
      goes: [
        "Your task and your rules, word for word, on every turn.",
        "Your notes that fit, up to 600 tokens for the lead agent.",
        "Four services out of 266 that fit best. It finds others when it needs them.",
        "Results in short. When talk gets too long, code turns the older part into one page.",
      ],
      keptBack: [KEPT_CLOSED, KEPT_PRIVATE, "Text from outside never comes together with private data and a way out of this Mac."],
    },
    checks: [
      AGENT_CHECK,
      "Numbers are checked for the right name, company and period, and quotes for the right words.",
      "An answer that fails goes back to be repaired, at most twice.",
      "The answer says when its model has not passed the exam for this kind of work.",
    ],
    yes: "Every step that saves something waits for your yes to exactly these values. Some acts are never open to an agent, such as allowing orders.",
  },
  limits: [
    "The models have not passed an exam for every kind of work: check before you rely on an answer.",
    "Many prices may not be read by a model. Then the agent collects figures for you, but can't compare them.",
  ],
};
