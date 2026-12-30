import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { startMotion } from "./motion";

let stop = () => {};
const still = (yes: boolean) => vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduced-motion") ? yes : true }));
const seen = () => new Promise<void>((done) => queueMicrotask(done));
const put = (html: string) => { document.body.insertAdjacentHTML("beforeend", html); return document.body.lastElementChild as HTMLElement; };

beforeEach(() => { vi.useFakeTimers(); still(false); stop = startMotion(); });
afterEach(() => { stop(); vi.useRealTimers(); vi.unstubAllGlobals(); document.body.innerHTML = ""; });

describe("a large figure that arrives", () => {
  it("counts in a picture over it, while the page holds only the true figure", async () => {
    const b = put(`<b style="font-size: 77px">₹3,54,502</b>`);
    await seen();
    expect(b.dataset.count).toBe("₹0");
    expect(b.textContent).toBe("₹3,54,502");
    vi.advanceTimersByTime(300);
    expect(b.dataset.count).toMatch(/^₹[\d,]+$/);
    expect(b.dataset.count).not.toBe("₹0");
    vi.advanceTimersByTime(600);
    expect(b.dataset.count).toBeUndefined();
    expect(b.getAttribute("style")).toBe("font-size: 77px;");
  });

  it("stops at once when the figure changes under it", async () => {
    const b = put(`<b style="font-size: 77px">₹900</b>`);
    await seen();
    b.firstChild!.textContent = "₹120";
    vi.advanceTimersByTime(20);
    expect(b.dataset.count).toBeUndefined();
  });

  it("leaves small figures alone", async () => {
    const p = put(`<p style="font-size: 17px">₹900</p>`);
    await seen();
    expect(p.dataset.count).toBeUndefined();
  });

  it("does nothing for who wants no movement", async () => {
    still(true);
    const b = put(`<b style="font-size: 77px">₹900</b>`);
    const picture = put(`<div data-picture></div>`);
    await seen();
    expect(b.dataset.count).toBeUndefined();
    expect(picture.hasAttribute("data-draws")).toBe(false);
  });
});

describe("a part of a page that arrives", () => {
  it("rises once, and is not asked again when something opens and closes inside it", async () => {
    const sheet = put(`<main id="sheet"><article><header></header><nav></nav><section><p class="arrive"></p></section><form class="arrive"></form></article></main>`);
    await seen();
    const rose = () => [...sheet.querySelectorAll("[data-rise]")].map((e) => e.tagName);
    expect(rose()).toEqual(["NAV"]);
    sheet.querySelector("section p")!.remove();
    await seen();
    expect(rose()).toEqual(["NAV"]);
  });
});

describe("a picture that arrives", () => {
  it("draws itself in", async () => {
    const picture = put(`<div data-picture></div>`);
    await seen();
    expect(picture.hasAttribute("data-draws")).toBe(true);
  });

  it("is left alone when it has a movement of its own", async () => {
    const own = document.createElement("div");
    own.dataset.picture = "";
    own.getAnimations = () => [{ effect: { getComputedTiming: () => ({ iterations: 1 }) } } as unknown as Animation];
    document.body.append(own);
    await seen();
    expect(own.hasAttribute("data-draws")).toBe(false);
  });
});

describe("a card under the pointer", () => {
  const card = () => {
    const a = put(`<a href="#x" style="border-radius: 12px"><span>One</span></a>`);
    Object.defineProperties(a, { offsetWidth: { value: 400 }, offsetHeight: { value: 80 } });
    a.getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 80 }) as DOMRect;
    return a;
  };
  const move = (over: Element, x: number, y: number) => over.dispatchEvent(Object.assign(new MouseEvent("pointermove", { bubbles: true, clientX: x, clientY: y }), { pointerType: "mouse" }));

  it("leans toward it and comes back", () => {
    const a = card();
    move(a.firstElementChild!, 400, 0);
    expect(a.dataset.lift).toBe("on");
    expect(a.style.getPropertyValue("--ry")).toBe("3.5deg");
    expect(a.style.getPropertyValue("--rx")).toBe("3deg");
    move(document.body, 0, 0);
    expect(a.dataset.lift).toBe("off");
  });

  it("is not a small link, nor a metal button", () => {
    const small = put(`<a href="#y" style="border-radius: 12px">x</a>`), metal = card();
    metal.className = "button";
    move(small, 1, 1);
    move(metal, 1, 1);
    expect(small.dataset.lift).toBeUndefined();
    expect(metal.dataset.lift).toBeUndefined();
  });
});
