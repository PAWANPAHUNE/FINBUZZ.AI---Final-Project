// The guide calls each feature as the menu does, and says the question that its page answers.
import { FEATURE_AT, PLACES } from "../shell/menu";
import type { Feature } from "../tour/features";
import { KEYS } from "./features";

const PAGES = PLACES.flatMap((p) => [p, ...p.pages.filter((q) => q.to !== p.to || p.name === "Portfolio")]);

export const nameOf = ({ key, title }: Pick<Feature, "key" | "title">): string => PAGES.findLast((p) => p.to === FEATURE_AT[key])?.name ?? title;
export const questionOf = ({ key, promise }: Pick<Feature, "key" | "promise">): string => (Object.hasOwn(KEYS, key) ? KEYS[key as keyof typeof KEYS].question : promise);
