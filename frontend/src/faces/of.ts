import { lazy, type ComponentType } from "react";
import type { FaceProps } from "./types";

const face = (load: () => Promise<{ Face: ComponentType<FaceProps> }>) => lazy(async () => ({ default: (await load()).Face }));
const portfolio = face(() => import("./portfolio/Face")), find = face(() => import("./find/Face")), test = face(() => import("./test/Face"));

/** The services that have a picture of their own outside the page of a feature. */
export const faces: Record<string, ComponentType<FaceProps> | undefined> = {
  "portfolio.health": portfolio, "screens.filter": find, "backtest.run": test,
};
