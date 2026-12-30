import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Answer } from "../api/types";
import { Face as Find } from "./find/Face";
import { Face as Market } from "./market/Face";
import { readMarket } from "./market/read";
import breadth from "./samples/market__market.breadth.json";
import filter from "./samples/find__screens.filter.json";
import company from "./samples/share__research.company.json";
import look from "./samples/share__charts.look.json";
import { Face as Share } from "./share/Face";

const of = (s: { result: { payload: unknown } }) => s.result.payload as Answer;
const head = (node: HTMLElement) => node.querySelector("header")!.textContent;

it("names the day of the figure beside the figure", () => {
  const share = render(<Share answer={of(company)} more={{ "charts.look": of(look) }} still />);
  expect(head(share.container)).toContain("close of 24 Dec 2026");
  expect(head(render(<Market answer={of(breadth)} still />).container)).toContain(`200-day average on ${readMarket(of(breadth)).day}`);
  expect(head(render(<Find answer={of(filter)} still />).container)).toContain("on ");
});
