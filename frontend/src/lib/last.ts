import { api } from "../api/client";
import type { Ask, Last } from "../api/types";

/** The server takes so many in one request. */
const MOST = 40;
let waiting: { ask: Ask; done: (found: Last) => void; fail: (error: unknown) => void }[] = [];

/** The newest saved answer to these inputs, with its day and whether it still holds. All that a page
 *  asks for in one moment goes in one request, so a page of twelve parts shows what it has at once. */
export function last(ask: Ask): Promise<Last> {
  return new Promise((done, fail) => {
    if (!waiting.length) setTimeout(send);
    waiting.push({ ask, done, fail });
  });
}

function send(): void {
  const all = waiting;
  waiting = [];
  for (let n = 0; n < all.length; n += MOST) {
    const some = all.slice(n, n + MOST);
    api.answers(some.map((s) => s.ask)).then(
      (found) => some.forEach((s, k) => s.done(found[k]!)),
      (error: unknown) => some.forEach((s) => s.fail(error)),
    );
  }
}
