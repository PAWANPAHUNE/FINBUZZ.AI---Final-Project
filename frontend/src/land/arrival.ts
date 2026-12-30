// The land of the sign-in page goes on into the first page of the app. It asks here where to stand;
// the page asks here whether somebody comes. Neither loads the other.
import type { Point3, Room, Seen, Size } from "./view";

/** Where a land will stand, before it is drawn there. Heights are those of the scene. */
export interface Landing {
  box: HTMLElement;
  points: readonly Point3[];
  room: (size: Size) => Room;
  seen: Seen;
  /** The height of the sheet from which the land grows, and of its underside. */
  zero: number;
  floor: number;
}

export interface Flight {
  /** Flies there. Ends when it stands. */
  land: (to: Landing) => Promise<void>;
  /** The land of the page is drawn: the one that flew is taken away. */
  over: () => void;
}

let flight: Flight | null = null;
export const comes = (one: Flight | null): void => { flight = one; };
export const coming = (): Flight | null => flight;
