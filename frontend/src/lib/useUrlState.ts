import { useCallback } from "react";
import { useSearchParams } from "react-router";

/** What a person chose lives in the address, so a view can be kept and the back button works:
 *  a period, a tab, a share. Never a holding, an amount or a file's name. */
export function useUrlState(name: string, usual = ""): [string, (value: string) => void] {
  const [params, set] = useSearchParams();
  const change = useCallback(
    (value: string) => set((now) => {
      const next = new URLSearchParams(now);
      if (value === usual) next.delete(name);
      else next.set(name, value);
      return next;
    }, { replace: true, preventScrollReset: true }),
    [name, set, usual],
  );
  return [params.get(name) ?? usual, change];
}
