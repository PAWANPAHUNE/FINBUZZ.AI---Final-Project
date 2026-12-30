// What the guide reads, for every page of it.
import { useQuery } from "@tanstack/react-query";
import { api, type ApiError } from "../api/client";
import type { Feature } from "./features";
import type { ReliefData } from "./field";

export const RELIEF = ["tour", "relief"], FEATURES = ["tour", "features"];
export const useRelief = () => useQuery<ReliefData, ApiError>({ queryKey: RELIEF, queryFn: api.relief, refetchOnMount: "always" });
export const useFeatures = () => useQuery<Feature[], ApiError>({ queryKey: FEATURES, queryFn: api.tour });
