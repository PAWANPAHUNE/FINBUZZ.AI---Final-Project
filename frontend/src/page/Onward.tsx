import { Link } from "react-router";
import type { After } from "../api/types";
import { asText, type Sent } from "../capability/typed";
import { Icon } from "../lib/Icon";
import { shareAt } from "../workspaces/Glance";
import { answerAt } from "./answerAt";

/** The features that go on from an answer. What the person typed for it goes along beside the address,
 *  never in it, and stands in the boxes there. */
export function Onward({ next }: { next: After["next"] }) {
  return (
    <ul className="lines">
      {next.map((n) => (
        <li key={n.key}><Link className="line" {...to(n)} viewTransition><Icon name="right" /><strong>{n.why}</strong><span className="when">{n.title}</span></Link></li>
      ))}
    </ul>
  );
}

function to({ opens, values }: After["next"][number]): { to: string; state?: unknown } {
  if (opens === "research.company" && typeof values.symbol === "string") return { to: shareAt(values.symbol) };
  if (opens === "portfolio.health") return { to: "/app/portfolio" };
  return { to: answerAt(opens), state: { again: typed(values) } };
}

/** The values as a person would have typed them: a list takes a line for each. */
const typed = (values: Record<string, unknown>): Sent =>
  Object.fromEntries(Object.entries(values).map(([k, v]) => [k, Array.isArray(v) ? v.map(asText).join("\n") : asText(v)]));
