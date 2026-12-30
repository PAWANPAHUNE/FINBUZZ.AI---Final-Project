import { gym } from "./agents";
import { journal, practice, test } from "./lab";
import { build, goals, options, tax } from "./portfolio-plans";
import { portfolio, size } from "./portfolio-risk";
import { market, news, sectors } from "./research-market";
import { evidence, find, share } from "./research-shares";
import type { FeatureGuide, FeatureKey } from "./shape";
import { day } from "./today";

export type { FeatureGuide, FeatureKey } from "./shape";

/** The seventeen features, in the order of a person's day. The app and the film read the same words. */
export const FEATURES: FeatureGuide[] = [
  day, market, sectors, news, find, share, evidence, size, portfolio, build, goals, tax, options, test, practice, journal, gym,
];

export const KEYS = Object.fromEntries(FEATURES.map((f) => [f.key, f])) as Record<FeatureKey, FeatureGuide>;
