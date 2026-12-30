import { Top } from "../portfolio/Top";
import type { FaceProps } from "../types";
import s from "./face.module.css";
import { Bill, Check } from "./Others";
import { readSize } from "./read";
import { Shares } from "./Shares";

export function Face({ answer, given, still, onTry }: FaceProps) {
  const view = readSize(answer);

  return (
    <section className={s.face} data-still={still || undefined} data-fits={view.kind === "check" ? undefined : ""}>
      {view.kind === "none" ? <h2 className={s.verdict}>{view.verdict}</h2>
        : <Top verdict={view.verdict} tone="loss" figure={view.kind === "size" ? view.lossText : view.kind === "cost" ? view.totalText : view.withText}
            under={view.kind === "cost" ? `charges, buying and selling${view.without}` : `lost if the stop is hit${view.kind === "size" ? view.without : ""}`} />}
      {view.kind === "size" && <Shares view={view} risk={Number(given?.risk_percent) || null} answer={answer} onTry={onTry} />}
      {view.kind === "cost" && <Bill view={view} />}
      {view.kind === "check" && <Check view={view} />}
    </section>
  );
}
