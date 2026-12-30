import type { Held } from "../workspaces/types";

/* What else the services say about the parts of the market. Each is asked only when it is opened. */
const usual = () => ({});

export const THEMES: Held[] = [
  { capability: "sectors.themes", title: "Themes, narrower than a sector", given: usual, show: ["headline", "table:Themes, hottest first"], only: ["Theme", "Direction", "Heat", "Stage", "Move of all spans", "Strongest mover"], span: 1 },
];
export const FUNDS: Held[] = [
  { capability: "sectors.flows", title: "What foreign funds bought and sold", given: usual, show: ["headline", "chart:Net amount of each day", "table:Net amounts in shares"], span: 1 },
];
