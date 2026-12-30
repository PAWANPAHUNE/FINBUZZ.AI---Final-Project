import { createContext, useContext } from "react";
import type { Problem } from "../api/client";
import type { Field } from "../api/types";
import type { Sent } from "./typed";

export interface Filling {
  /** Begins every id, so that two forms on one page do not meet. */
  id: string;
  capability: string;
  typed: Sent;
  put: (path: string, text: string) => void;
  /** Which rows of a table are filled: only those are sent, so the server counts others. */
  placed: (path: string, rows: number[]) => void;
  /** Faults of one box and, for a box without boxes inside, of all that lies in it. */
  faults: (path: string, whole?: boolean) => Problem[];
  /** The market in the box "market": it groups figures and finds shares. */
  market: string;
  files: { id: string; name: string; made?: boolean }[];
  addFile: (file: { id: string; name: string }) => void;
}

export const FormContext = createContext<Filling | null>(null);

export function useFilling(): Filling {
  const found = useContext(FormContext);
  if (!found) throw new Error("a box stands outside its form");
  return found;
}

/** Whether a change of a box was brought from outside and not typed. */
export const isBrought = (event: { nativeEvent: Event }) => ["insertFromPaste", "insertFromDrop"].includes((event.nativeEvent as InputEvent).inputType);

export const boxId = (form: string, path: string) => `${form}-${path.replace(/[^\w-]/g, "_")}`;

/** INR, USD or %, once the server names it. Today it does not, so no box guesses a ₹ or a %: the
 *  words beside the box say it. */
export const unitOf = (field: Field): string => (field as Field & { unit?: string }).unit ?? "";

export const isWide = (f: Field) => ["long", "lines", "list", "json", "rows", "boxes", "cards", "rules", "several", "file", "yaml"].includes(f.widget);
