import type { ReactNode } from "react";
import { Icon, type IconName } from "./Icon";

/** An empty place: what it is for, and the first step. */
export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><strong>{title}</strong>{children}</div>;
}

/** While something is read. `what` is said to a screen reader and stands above the lines. */
export function Loading({ what }: { what: string }) {
  return (
    <div className="loading" role="status">
      <p className="quiet small">{what}</p>
      <div className="bone w2" /><div className="bone w3" /><div className="bone w1" />
    </div>
  );
}

/** What the reader must know before the figures. "loss" is for what failed. */
export function Band({ tone, icon, children, action }: {
  tone?: "doubt" | "loss"; icon?: IconName; children: ReactNode; action?: ReactNode;
}) {
  return (
    <div className={`band ${tone ?? ""}`.trim()} role={tone === "loss" ? "alert" : undefined}>
      <Icon name={icon ?? (tone ? "alert" : "clock")} /><div>{children}</div>{action}
    </div>
  );
}

/** Something could not be read. Says what, and offers to try again. */
export function Failed({ error, again }: { error: Error; again?: () => void }) {
  return (
    <Band tone="loss" action={again && <button type="button" className="button second" onClick={again}>Try again</button>}>
      <p><strong>This could not be read.</strong> {error.message}</p>
    </Band>
  );
}
