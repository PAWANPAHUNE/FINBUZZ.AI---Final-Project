import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router";

/** What "Give this again" brought along beside the address. It is taken out of the browser's
 *  history at once: whoever signs in after this person and presses Back must not find it.
 *  `key` changes with each, so that a form that is there already begins anew. */
export function useAgain<T>(): { again: T | undefined; key: number } {
  const here = useLocation(), go = useNavigate();
  const brought = (here.state as { again?: T } | null)?.again;
  const [held, setHeld] = useState<{ again: T | undefined; key: number }>({ again: brought, key: 0 });
  useEffect(() => {
    if (!brought) return;
    setHeld(({ key }) => ({ again: brought, key: key + 1 }));
    void go({ pathname: here.pathname, search: here.search }, { replace: true, state: null, preventScrollReset: true });
  }, [brought, go, here.pathname, here.search]);
  return held;
}
