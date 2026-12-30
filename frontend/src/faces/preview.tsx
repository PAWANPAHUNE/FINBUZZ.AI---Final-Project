import { lazy, StrictMode, Suspense, type ComponentType } from "react";
import { createRoot } from "react-dom/client";
import type { Answer } from "../api/types";
import type { FaceProps } from "./types";
import "./look.css";

// http://127.0.0.1:8071/app/faces.html?face=portfolio  (&still=1, &width=390)
type Sample = { capability: string; result: Record<string, unknown> & { payload: Answer } };
const samples = import.meta.glob<Sample>("./samples/*.json", { import: "default", eager: true });
const faces = import.meta.glob<{ Face: ComponentType<FaceProps> }>("./*/Face.tsx");
const asked = new URLSearchParams(location.search), key = asked.get("face") ?? "";
const answers = Object.entries(samples).filter(([path]) => path.startsWith(`./samples/${key}__`))
  .map(([, s]) => [s.capability, { ...s.result.payload, status: s.result.status, sources: s.result.sources, as_of: s.result.as_of, market: s.result.market } as Answer] as const);
const load = faces[`./${key}/Face.tsx`];
const main = asked.get("main") ?? MAIN()[key];
const Face = load && lazy(async () => ({ default: (await load()).Face }));
const answer = answers.find(([id]) => id === main)?.[1] ?? answers[0]?.[1];

function MAIN(): Record<string, string> {
  return { portfolio: "portfolio.health", build: "portfolio.build", goals: "goals.plan", tax: "tax.india", size: "risk.position_size", options: "options.strategy", find: "screens.filter", share: "research.company", market: "market.breadth", test: "backtest.run", practice: "practice.look", news: "news.monitor", evidence: "research.find_in_filings" };
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <main style={{ width: asked.get("width") ? `${asked.get("width")}px` : "min(1180px, 94vw)", margin: "40px auto" }}>
      {Face && answer ? <Suspense><Face answer={answer} more={Object.fromEntries(answers)} still={asked.has("still")} onTry={(g) => console.info("try", g)} onOpen={(w) => console.info("open", w)} /></Suspense>
        : <p>No face or no sample for “{key}”. Faces: {Object.keys(faces).join(", ")}</p>}
    </main>
  </StrictMode>,
);
