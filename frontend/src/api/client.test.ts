import { afterEach, expect, it, vi } from "vitest";
import { api, ApiError } from "./client";

afterEach(() => vi.unstubAllGlobals());

function answers(url: string, status = 200, body = "") {
  const reply = new Response(body, { status });
  Object.defineProperty(reply, "url", { value: `http://127.0.0.1:8000${url}` });
  vi.stubGlobal("fetch", vi.fn(async () => reply));
  vi.stubGlobal("location", { assign: vi.fn() });
}

it("does not call a stop done when the person was signed out", async () => {
  answers("/sign-in");
  await expect(api.press("/stop")).rejects.toBeInstanceOf(ApiError);
  answers("/stop");
  await expect(api.press("/stop")).resolves.toBeUndefined();
  answers("/sign-in");
  await expect(api.press("/sign-out")).resolves.toBeUndefined();
});

it("puts every way the server refuses into boxes and words", async () => {
  const fault = { field: "orders.0.stop", where: "orders, row 1, stop", problem: "is needed" };
  answers("/x", 422, JSON.stringify({ detail: { problems: [fault], doubt: true } }));
  await expect(api.submit("x", {})).rejects.toMatchObject({ status: 422, doubt: true, problems: [fault], message: "orders, row 1, stop is needed" });
  answers("/x", 422, JSON.stringify({ detail: ["task: is needed"] }));
  await expect(api.ask("")).rejects.toMatchObject({ doubt: false, message: "task: is needed" });
  answers("/x", 409, JSON.stringify({ detail: "this run cannot resume now" }));
  await expect(api.steer("x", "resume")).rejects.toMatchObject({ message: "this run cannot resume now" });
  answers("/x", 500, "Internal Server Error");
  await expect(api.runs()).rejects.toMatchObject({ status: 500 });
});

it("sends the same start again under the same key, and a new one under a new key", async () => {
  vi.useFakeTimers();
  const keys: string[] = [];
  let reply: () => Promise<Response> = async () => { throw new TypeError("lost"); };
  vi.stubGlobal("fetch", vi.fn(async (_: string, more: RequestInit) => {
    keys.push((more.headers as Record<string, string>)["Idempotency-Key"]!);
    return reply();
  }));
  const buy = () => api.submit("journal.add_trades", { trades: "INFY buy 10" });
  await expect(buy()).rejects.toMatchObject({ status: 0 });
  reply = async () => new Response(JSON.stringify({ id: "1" }), { status: 201 });
  await Promise.all([buy(), buy()]);
  await buy();
  expect(new Set(keys).size).toBe(1);
  await api.submit("journal.add_trades", { trades: "INFY buy 11" });
  expect(new Set(keys).size).toBe(2);
  vi.advanceTimersByTime(2001);
  await buy();
  expect(new Set(keys).size).toBe(3);
  vi.useRealTimers();
});

it("begins afresh when another person signed in behind its back", async () => {
  let who = "one";
  const reload = vi.fn();
  vi.stubGlobal("location", { reload, assign: vi.fn() });
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ runs: [] }), { headers: { "X-Finbuzz-Person": who } })));
  await expect(api.runs()).resolves.toEqual([]);
  await expect(api.runs()).resolves.toEqual([]);
  expect(reload).not.toHaveBeenCalled();
  who = "two";
  const seen = vi.fn();
  void api.runs().then(seen, seen);
  await new Promise((go) => setTimeout(go, 20));
  expect(reload).toHaveBeenCalledOnce();
  // Nothing of the other person reaches a page that still shows the first one.
  expect(seen).not.toHaveBeenCalled();
});

it("forgets another person's page with Finbuzz out of reach", async () => {
  vi.resetModules();
  const { api } = await import("./client");
  const reload = vi.fn();
  vi.stubGlobal("location", { reload, assign: vi.fn() });
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ runs: [] }), { headers: { "X-Finbuzz-Person": "one" } })));
  document.cookie = "finbuzz_who=one";
  await api.runs();
  document.body.textContent = "INFY 40 shares";
  dispatchEvent(new Event("focus"));
  expect(reload).not.toHaveBeenCalled();
  // Another tab signed in as somebody else, and then the network went.
  vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("offline"); }));
  document.cookie = "finbuzz_who=two";
  document.dispatchEvent(new Event("visibilitychange"));
  expect(reload).toHaveBeenCalled();
  expect(document.body.textContent).toBe("");
  document.cookie = "finbuzz_who=; max-age=0";
});

it("shows no answer of the last person that comes after another one signed in", async () => {
  vi.resetModules();
  const { api } = await import("./client");
  const reload = vi.fn();
  vi.stubGlobal("location", { reload, assign: vi.fn() });
  document.body.textContent = "INFY 40 shares";
  vi.stubGlobal("fetch", vi.fn(async () => {
    // The sign-in of another tab is answered while this one still waits.
    document.cookie = "finbuzz_who=two";
    return new Response(JSON.stringify({ runs: [] }), { headers: { "X-Finbuzz-Person": "one" } });
  }));
  const seen = vi.fn();
  void api.runs().then(seen);
  await vi.waitFor(() => expect(reload).toHaveBeenCalled());
  expect(seen).not.toHaveBeenCalled();
  expect(document.body.textContent).toBe("");
  document.cookie = "finbuzz_who=; max-age=0";
});

it("starts anew after a refusal", async () => {
  const keys: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_: string, more: RequestInit) => {
    keys.push((more.headers as Record<string, string>)["Idempotency-Key"]!);
    return new Response(JSON.stringify({ detail: "is needed" }), { status: 422 });
  }));
  await expect(api.ask("a")).rejects.toMatchObject({ status: 422 });
  await new Promise((done) => setTimeout(done, 5));
  await expect(api.ask("a")).rejects.toMatchObject({ status: 422 });
  expect(new Set(keys).size).toBe(2);
});
