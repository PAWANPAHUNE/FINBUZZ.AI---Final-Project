import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import { Shell } from "./Shell";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

/** The bar of a phone at this address. */
function bar(path: string) {
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  const router = createMemoryRouter([{ element: <Shell />, children: [{ path: "*", element: null }] }], { initialEntries: [path] });
  render(<QueryClientProvider client={new QueryClient()}><RouterProvider router={router} /></QueryClientProvider>);
  return within(screen.getByRole("navigation", { name: "Places, short" }));
}

const marked = (name: RegExp, of: ReturnType<typeof bar>) => of.getByRole(name.source === "More" ? "button" : "link", { name }).getAttribute("aria-current");

test("on a page of a place that has no button of its own, More is marked", () => {
  expect(marked(/More/, bar("/app/lab/test"))).toBe("true");
});

test("on a page of a place with its own button, that one is marked and More is not", () => {
  const of = bar("/app/portfolio/goals");
  expect(marked(/Portfolio/, of)).toBe("page");
  expect(marked(/More/, of)).toBeNull();
});
