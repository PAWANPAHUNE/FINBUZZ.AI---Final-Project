import { Run } from "./Run";

/** "How the agents did it", under every answer: the small run view. */
export const How = ({ runId }: { runId: string }) => <Run id={runId} small />;
