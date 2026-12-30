import { cloneElement, isValidElement, type MouseEvent, type ReactElement, type ReactNode } from "react";
import { Written } from "../capability/Written";
import { cut, type Proof } from "./proof";

/** The words of a model, with a way from each figure to the step that worked it out. */
export function Linked({ text, proof, at, onGo }: {
  text: string; proof: Proof;
  /** The id of the step's place on the page. */
  at: (ref: string) => string;
  onGo: (ref: string, from: HTMLElement) => void;
}) {
  const go = (ref: string) => ({
    href: `#${at(ref)}`,
    onClick: (event: MouseEvent<HTMLAnchorElement>) => {
      event.preventDefault();
      onGo(ref, event.currentTarget);
    },
  });
  const walk = (node: ReactNode): ReactNode => {
    if (Array.isArray(node)) return node.map(walk);
    if (typeof node === "string") {
      return cut(node, proof).map((p, n) => {
        if (typeof p === "string") return p;
        if ("removed" in p) return <span className="kept" key={n}>a number without proof was taken out</span>;
        const ref = "mark" in p ? p.mark : p.ref, title = proof.titles.get(ref) ?? "";
        const known = proof.known.get(ref) ?? "ok";
        return "mark" in p
          ? <a key={n} {...go(ref)}>{ref}<span className="sr">, the step “{title}”</span></a>
          : <a key={n} className={`n ${known === "ok" ? "" : known}`.trim()} title={`From ${ref}, ${title}`} {...go(ref)}>{p.figure}<span className="sr"> (from {ref}, {title}{known === "ok" ? "" : known === "stale" ? ", old" : ", partial"})</span></a>;
      });
    }
    if (isValidElement<{ children?: ReactNode }>(node) && node.props.children !== undefined) return cloneElement(node as ReactElement<{ children?: ReactNode }>, {}, walk(node.props.children));
    return node;
  };
  // Written is a plain function of its text: what it returns is walked, so the reading of lists,
  // tables and bold stays in one place.
  return <>{walk(Written({ text }))}</>;
}
