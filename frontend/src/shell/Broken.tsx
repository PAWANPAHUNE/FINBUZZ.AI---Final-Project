import { Link, useRouteError } from "react-router";
import { Band, Empty } from "../lib/States";
import { Sheet } from "./Sheet";

/** A page that failed while it was drawn. The menu around it stays. */
export function Broken() {
  const error = useRouteError();
  console.error(error);
  return (
    <Sheet title="This page broke">
      <Band tone="loss" action={<button type="button" className="button second" onClick={() => location.reload()}>Load it again</button>}>
        <p>{error instanceof Error ? error.message : "Something went wrong while the page was drawn."}</p>
        <p>Nothing you saved is lost. The plain pages still work: <a href="/services">services</a>.</p>
      </Band>
    </Sheet>
  );
}

export function Lost() {
  return (
    <Sheet title="No such page">
      <Empty title="Nothing lives at this address."><p><Link to="/app/harness/services">Look through all services</Link></p></Empty>
    </Sheet>
  );
}
