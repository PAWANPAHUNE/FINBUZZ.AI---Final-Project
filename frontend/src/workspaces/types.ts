import type { ComponentType } from "react";
import type { Answer, Run } from "../api/types";

/** Where the person is: the key of the address (a share), what they chose in it, and the saved
 *  portfolio they look at. Its name stays out of the address. */
export interface Place {
  key: string;
  url: URLSearchParams;
  /** "" while none is saved or it is not read yet. "*" is all together. */
  portfolio: string;
  /** The symbols of the shares in it, and their market. */
  held: string[];
  market: string;
  names: string[];
  plans: string[];
  /** The portfolio is still being looked up: what stands above is not known yet. */
  reading: boolean;
  /** Why the saved portfolios could not be read. That is not the same as having none. */
  lost: string;
}

export type Given = Record<string, unknown>;

export interface Drawn {
  answer: Answer;
  run: Run;
  place: Place;
}

/** One part of an answer. `chart:` and `table:` take the title the service gave it. */
export type Show = "answer" | "headline" | "facts" | `table:${string}` | `chart:${string}`;

interface Stands {
  /** 1: beside the next panel. 2: over the whole width, as usual. */
  span?: 1 | 2;
  /** Under the panel before it, in the same column. */
  under?: boolean;
}

/** A service that only reads, and what of its answer stands here. A panel never writes. */
export interface Panel extends Stands {
  capability: string;
  title: string;
  /** The inputs. Null: something that it needs is not there, and `needs` says what. */
  given: (place: Place) => Given | null;
  show: Show | Show[];
  /** Draws the answer instead of `show`. */
  draw?: ComponentType<Drawn>;
  /** The labels of the facts or the heads of the columns that stand here, in this order. */
  only?: string[];
  /** Columns that hold money, where the service names no unit. */
  money?: string[];
  /** The first rows of a table. The rest stands in the full answer. */
  most?: number;
  /** Seconds after which it is worked out again. */
  refresh?: number;
  /** "press": it asks a model or takes minutes, so only a person starts it.
   *  "last": the newest answer whatever its inputs were, because only a form can give them. */
  when?: "press" | "last";
  needs?: Step;
  /** What helps when there is no answer, or none yet. */
  first?: Step;
  /** One sentence for the margin. */
  about?: string;
  /** More than a sentence for it. */
  margin?: ComponentType;
}

export interface Step {
  says: string;
  link?: { text: string; to: string };
}

/** What no service answers: what waits, the schedules, the stop switch. */
export interface Piece extends Stands {
  piece: ComponentType<{ place: Place }>;
  margin?: ComponentType<{ place: Place }>;
}

export type Held = Panel | Piece;
export const isPiece = (held: Held): held is Piece => "piece" in held;

export interface Workspace {
  title: string;
  /** What stands in the address after the name, such as "symbol". */
  key?: string;
  /** The page without a key: where a person chooses one. */
  choose?: ComponentType<{ place: Place }>;
  /** Its panels look at a saved portfolio. "plans": also at one that is only planned. */
  portfolio?: boolean | "plans";
  /** Instead of the name alone: the first section of the sheet. */
  head?: ComponentType<{ place: Place }>;
  headMargin?: ComponentType<{ place: Place }>;
  /** The first panels stand under the name, without a line between. */
  lead?: boolean;
  panels: Held[];
}
