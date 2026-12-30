import { useParams } from "react-router";
import { GiveTask } from "./GiveTask";
import { OneTask } from "./OneTask";

/** Give a task, watch it, stop it, answer it, mark it. */
export function GymPage() {
  const { run } = useParams();
  return run ? <OneTask key={run} id={run} /> : <GiveTask />;
}
