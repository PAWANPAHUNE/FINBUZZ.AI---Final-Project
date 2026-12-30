import type { Panel } from "./types";

/* What the page "Health" (src/harness/SettingsPage.tsx) shows. */
export const ARCHIVE: Panel = { capability: "data.archive", title: "Prices and figures that are kept", given: () => ({}), show: ["table:Held", "table:Missing"] };
export const COPIES: Panel = { capability: "data.keep_state", title: "Copies of what you saved", given: () => ({}), show: ["headline", "facts"] };
export const WARNINGS: Panel = { capability: "alerts.warnings", title: "Warnings of Finbuzz itself", given: () => ({}), show: "answer" };
export const DRIFT: Panel = { capability: "market.drift_watch", title: "Does anything behave differently than before?", given: () => ({}), show: ["headline", "facts"], when: "last" };
