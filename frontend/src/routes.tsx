import { createElement, type ComponentType } from "react";
import { createBrowserRouter, redirect, type RouteObject } from "react-router";
import { Broken, Lost } from "./shell/Broken";
import { FEATURE_AT } from "./shell/menu";
import { Shell } from "./shell/Shell";

/** A page comes with its own piece of the build. `props` when one page serves several addresses. */
const page = <T extends string, P extends object = object>(load: () => Promise<Record<T, ComponentType<P>>>, name: T, props?: P): Pick<RouteObject, "lazy"> => ({
  lazy: async () => {
    const One = (await load())[name];
    return { Component: () => createElement(One, props) };
  },
});

const agents = page(() => import("./gym/GymPage"), "GymPage");
const share = page(() => import("./research/SharePage"), "SharePage"), test = page(() => import("./lab/TestPage"), "TestPage");

/** Every place of the app, in the order of the menu (shell/menu.ts). */
export const places: RouteObject[] = [
  { path: "/app", ...page(() => import("./today/TodayPage"), "TodayPage") },

  { path: "/app/agents", ...agents },
  { path: "/app/agents/earlier", ...page(() => import("./run/RunsPage"), "JobsPage") },
  { path: "/app/agents/:run", ...agents },

  { path: "/app/research/market", ...page(() => import("./research/MarketPage"), "MarketPage") },
  { path: "/app/research/sectors", ...page(() => import("./research/SectorsPage"), "SectorsPage") },
  { path: "/app/research/news", ...page(() => import("./research/NewsPage"), "NewsPage") },
  { path: "/app/research/find", ...page(() => import("./research/FindPage"), "FindPage") },
  { path: "/app/research/share", ...share },
  { path: "/app/research/share/:key", ...share },
  { path: "/app/research/evidence", ...page(() => import("./research/EvidencePage"), "EvidencePage") },

  { path: "/app/portfolio", ...page(() => import("./portfolio/PortfolioPage"), "PortfolioPage") },
  { path: "/app/portfolio/size", ...page(() => import("./portfolio/SizePage"), "SizePage") },
  { path: "/app/portfolio/build", ...page(() => import("./portfolio/BuildPage"), "BuildPage") },
  { path: "/app/portfolio/options", ...page(() => import("./portfolio/OptionsPage"), "OptionsPage") },
  { path: "/app/portfolio/goals", ...page(() => import("./portfolio/GoalsPage"), "GoalsPage") },
  { path: "/app/portfolio/tax", ...page(() => import("./portfolio/TaxPage"), "TaxPage") },

  { path: "/app/lab/test", ...test },
  { path: "/app/lab/test/:key", ...test },
  { path: "/app/lab/practice", ...page(() => import("./lab/PracticePage"), "PracticePage") },
  { path: "/app/lab/journal", ...page(() => import("./lab/JournalPage"), "JournalPage") },

  { path: "/app/harness", ...page(() => import("./harness/HarnessPage"), "HarnessPage") },
  { path: "/app/harness/memory", ...page(() => import("./harness/MemoryPage"), "MemoryPage") },
  { path: "/app/harness/services", ...page(() => import("./harness/ServicesPage"), "ServicesPage") },
  { path: "/app/harness/files", ...page(() => import("./files/FilesPage"), "FilesPage") },
  { path: "/app/harness/models", ...page(() => import("./harness/ModelsPage"), "ModelsPage") },
  { path: "/app/harness/runs", ...page(() => import("./run/RunsPage"), "RunsPage") },
  { path: "/app/harness/improvement", ...page(() => import("./harness/ImprovementPage"), "ImprovementPage") },

  { path: "/app/approvals", ...page(() => import("./run/ApprovalsPage"), "ApprovalsPage") },
  { path: "/app/settings/:page?", ...page(() => import("./harness/SettingsPage"), "SettingsPage") },
  { path: "/app/first", ...page(() => import("./first/FirstPage"), "FirstPage") },
  { path: "/app/ask", ...page(() => import("./ask/AskPage"), "AskPage") },
  { path: "/app/runs/:id", ...page(() => import("./run/RunPage"), "RunPage") },
  { path: "/app/c/:id", ...page(() => import("./capability/CapabilityPage"), "CapabilityPage") },
  { path: "/app/tour", ...page(() => import("./tour/TourPage"), "TourPage") },
  // Not in the menu: every part of the look in every state, for whoever builds with it.
  { path: "/app/parts", ...page(() => import("./page/PartsPage"), "PartsPage") },
  { path: "*", Component: Lost },
];

/** Every address of before leads on, with what stood behind it. */
const leads = (path: string, to: string): RouteObject => ({
  path,
  loader: ({ params, request }) => {
    const { search } = new URL(request.url);
    const end = params.key ?? params.run;
    return redirect(to + (end ? `/${encodeURIComponent(end)}` : "") + search);
  },
});
export const old: RouteObject[] = [
  leads("/app/w/day", "/app"),
  leads("/app/w/market", "/app/research/market"),
  leads("/app/w/share/:key?", "/app/research/share"),
  leads("/app/w/portfolio", "/app/portfolio"),
  leads("/app/w/strategy/:key?", "/app/lab/test"),
  leads("/app/w/practice", "/app/lab/practice"),
  leads("/app/w/memory", "/app/harness/memory"),
  leads("/app/w/improve", "/app/harness/improvement"),
  leads("/app/gym/:run?", "/app/agents"),
  leads("/app/runs", "/app/harness/runs"),
  leads("/app/files", "/app/harness/files"),
  leads("/app/services", "/app/harness/services"),
  // A place without a page of its own opens its first one.
  leads("/app/research", "/app/research/market"),
  leads("/app/lab", "/app/lab/test"),
  { path: "/app/tour/:key", loader: ({ params, request }) => redirect((FEATURE_AT[params.key ?? ""] ?? "/app/tour") + new URL(request.url).search) },
];

export const routes: RouteObject[] = [
  {
    Component: Shell, ErrorBoundary: Broken, HydrateFallback: () => null,
    children: [{ ErrorBoundary: Broken, children: [...places, ...old] }],
  },
];

export const router = createBrowserRouter(routes);
