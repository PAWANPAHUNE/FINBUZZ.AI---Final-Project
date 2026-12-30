import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { api } from "../api/client";
import type { Names } from "./story";

/** The names of services and agents, which a step holds only as ids. */
export function useNames(on: boolean): Names {
  const services = useQuery({ queryKey: ["services"], queryFn: api.services, enabled: on, staleTime: Infinity });
  const agents = useQuery({ queryKey: ["agents"], queryFn: api.agents, enabled: on, staleTime: Infinity });
  return useMemo(() => ({
    services: new Map(services.data?.flatMap((s) => s.capabilities.map((c): [string, string] => [c.id, c.title]))),
    agents: new Map(agents.data?.map((a): [string, string] => [a.id, a.name])),
  }), [services.data, agents.data]);
}
