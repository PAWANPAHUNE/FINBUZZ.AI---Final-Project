// Movement for the whole app, without a word in any page: it watches what arrives and what the
// pointer is over. The rest is in motion.css. All of it rests for who wants no movement.
import { wantsStill } from "../land/view";
import { figureIn, frameOf } from "./count";
import "./motion.css";

const COUNT_MS = 700;
/** From this size a figure is the one a page is about. */
const BIG_PX = 28;
const PICTURES = "[data-picture], .chart > svg.plot, .tv-lightweight-charts";
/** The parts under the head of a page, which have no entrance of their own. */
const PARTS = "#sheet article > :not(header, .arrive, .sr, [hidden])";
const CARDS = "a, button, summary";
/** The metal buttons move in their own way. */
const METAL = ".button, [data-doing]";
/** A small card leans this far; a wide one less, so that its ends do not swing. */
const LEAN = { most: 4, wide: 1400, high: 240 };

/** A large figure counts up once, when it arrives. The page keeps the true figure all the time: a
 *  copy over it counts (motion.css), so a screen reader, a test and React never meet another one. */
function count(node: Text): void {
  const el = node.parentElement, figure = figureIn(node.data);
  if (!figure || !el || el.childNodes.length !== 1 || el.dataset.count !== undefined) return;
  const style = getComputedStyle(el);
  if (parseFloat(style.fontSize) < BIG_PX) return;
  // Where the figure stands inside its box, so that the copy lies exactly on it.
  const range = document.createRange();
  range.selectNodeContents(node);
  const at = range.getBoundingClientRect?.(), box = el.getBoundingClientRect(), was = el.style.cssText, written = node.data;
  if (at) for (const [name, size] of [["x", at.left - box.left], ["y", at.top - box.top], ["w", at.width], ["h", at.height]] as const) el.style.setProperty(`--count-${name}`, `${size}px`);
  if (style.position === "static" || !style.position) el.style.position = "relative";
  let begun: number | undefined;
  const step = (now: number) => {
    begun ??= now;
    const part = (now - begun) / COUNT_MS;
    if (part >= 1 || !el.isConnected || node.data !== written) {
      delete el.dataset.count;
      el.style.cssText = was;
      return;
    }
    el.dataset.count = frameOf(figure, part);
    requestAnimationFrame(step);
  };
  el.dataset.count = frameOf(figure, 0);
  requestAnimationFrame(step);
}

/** Decided once, as it arrives: asked again later, a part would come in a second time. */
function rise(part: Element): void {
  if (!part.querySelector(".arrive")) part.setAttribute("data-rise", "");
}

/** A picture without a movement of its own is uncovered from the left, in the way it is read. */
function draw(picture: Element): void {
  const own = picture.getAnimations?.({ subtree: true }).some((a) => a.effect?.getComputedTiming().iterations !== Infinity);
  if (!own) picture.setAttribute("data-draws", "");
}

function arrived(added: Node): void {
  if (added instanceof Text) return count(added);
  if (!(added instanceof Element)) return;
  for (const [which, then] of [[PARTS, rise], [PICTURES, draw]] as const) {
    if (added.matches(which)) then(added);
    added.querySelectorAll(which).forEach(then);
  }
  const texts = document.createTreeWalker(added, NodeFilter.SHOW_TEXT);
  for (let node; (node = texts.nextNode());) count(node as Text);
}

const isCard = (el: HTMLElement) => {
  if (el.offsetWidth < 180 || el.offsetHeight < 56 || el.matches(METAL)) return false;
  const style = getComputedStyle(el);
  // One that is placed by a transform of its own would jump.
  return (!style.transform || style.transform === "none") && parseFloat(style.borderRadius) > 0;
};

/** Watches the page from now on. Returns the way to end it. */
export function startMotion(): () => void {
  const watch = new MutationObserver((changes) => {
    if (!wantsStill()) for (const change of changes) change.addedNodes.forEach(arrived);
  });
  watch.observe(document.body, { childList: true, subtree: true });

  let lifted: HTMLElement | null = null, over: Element | null = null;
  const rest = () => {
    if (lifted) lifted.dataset.lift = "off";
    lifted = over = null;
  };
  const move = (event: PointerEvent) => {
    if (event.pointerType !== "mouse" || wantsStill() || !(event.target instanceof Element)) return;
    const found = event.target.closest<HTMLElement>(CARDS);
    if (found !== over) {
      rest();
      over = found;
      // Asked once, before it leans: a leaning card has a transform of its own.
      if (found && (found.dataset.lift !== undefined || isCard(found))) lifted = found;
    }
    if (!lifted) return;
    const box = lifted.getBoundingClientRect();
    const x = Math.max(-1, Math.min(1, ((event.clientX - box.left) / box.width) * 2 - 1));
    const y = Math.max(-1, Math.min(1, ((event.clientY - box.top) / box.height) * 2 - 1));
    lifted.style.setProperty("--rx", `${-y * Math.min(LEAN.most, LEAN.high / box.height)}deg`);
    lifted.style.setProperty("--ry", `${x * Math.min(LEAN.most, LEAN.wide / box.width)}deg`);
    lifted.style.setProperty("--sx", `${-x * 24}px`);
    lifted.style.setProperty("--sy", `${-y * 16}px`);
    lifted.dataset.lift = "on";
  };
  document.addEventListener("pointermove", move, { passive: true });
  document.documentElement.addEventListener("pointerleave", rest);

  return () => {
    watch.disconnect();
    document.removeEventListener("pointermove", move);
    document.documentElement.removeEventListener("pointerleave", rest);
  };
}
