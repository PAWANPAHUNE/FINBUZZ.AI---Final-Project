import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";

const NONE: Record<string, string> = {};

/** ICICIBANK is ICICI Bank. A share that no stored list names keeps its symbol. */
export function useNames(symbols: string[], market = "IN"): Record<string, string> {
  const wanted = [...new Set(symbols)].sort();
  const { data } = useQuery({
    queryKey: ["names", market, wanted], enabled: wanted.length > 0, staleTime: Infinity, retry: false,
    queryFn: async () => Object.fromEntries((await api.names(wanted, market)).map((n) => [n.symbol, n.name])),
  });
  return data ?? NONE;
}
