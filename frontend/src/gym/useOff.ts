import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { areOff } from "../harness/models";

/** Nobody can work on a job just now. It is said before the start, not after it. */
export const useOff = () => { const { data } = useQuery({ queryKey: ["models"], queryFn: api.models }); return !!data && areOff(data.limits); };
