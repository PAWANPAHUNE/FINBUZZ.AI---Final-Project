import type { Answer } from "../api/types";

/** One picture of one feature. It draws only what the answers hold. */
export interface FaceProps {
  /** The answer of the feature's main service. */
  answer: Answer;
  /** Answers of its other services, by the service's id. Any of them can be missing. */
  more?: Record<string, Answer>;
  /** How the shares are called, by symbol. A share without a name keeps its symbol. */
  names?: Record<string, string> | undefined;
  /** What stands in the boxes of the page, by their path: a slider begins where the person put it. */
  given?: Record<string, string>;
  /** The run of the answer: it changes with every new answer, and only then. */
  run?: string;
  /** True: the person wants no movement. The picture is then complete at once. */
  still?: boolean;
  /** A change the person tries in the picture (a slider, a pulled point). The page sends it to the
   *  server and gives a new answer; the picture never works out a figure of its own. */
  onTry?: (given: Record<string, unknown>) => void;
  /** Writes a change into the boxes of the page and starts nothing: the person presses the button. */
  onPut?: (given: Record<string, unknown>) => void;
  /** Goes to something shown in the picture, such as a share. */
  onOpen?: (what: { kind: "share" | "service" | "page"; id: string }) => void;
}
