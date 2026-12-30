// The sign-in page. The form works without this file. With it the page stands in the room of the app:
// a ring of silver, which is the agents, around one drop of amber, which is you. After the sign-in
// the app opens in the same window, and both flow to their places in it.
import { wantsStill } from "../land/view";
import { lightRoom } from "../metal/light";
import "../styles/tokens.css";
import "../styles/parts.css";
import "./way-in.css";
import { ring, type Ring } from "./ring";

/** The app is not there by then: the metal fades where it stands. */
const LONGEST_WAIT_MS = 6000;
const form = document.querySelector<HTMLFormElement>("form.way-in")!, said = document.querySelector<HTMLElement>(".way-said")!;
const button = form.querySelector("button")!;

const room = document.createElement("canvas");
room.className = "way-room";
room.setAttribute("aria-hidden", "true");
document.body.prepend(room);
const dark = lightRoom(room);
const metal: Ring | null = ring(document.querySelector<HTMLElement>(".way-metal")!);

form.addEventListener("input", () => metal?.beat());
form.addEventListener("submit", (event) => {
  // Without movement there is nothing to carry over: the browser goes on as it always did.
  if (!metal || wantsStill()) return;
  event.preventDefault();
  void enter(metal);
});

async function enter(metal: Ring): Promise<void> {
  if (button.getAttribute("aria-disabled") === "true") return;
  button.setAttribute("aria-disabled", "true");
  button.textContent = "Signing in";
  said.textContent = "";
  let reply: Response;
  try {
    reply = await fetch("/sign-in", { method: "POST", body: new URLSearchParams(new FormData(form) as unknown as Record<string, string>) });
  } catch {
    return refuse("Finbuzz does not answer. Is it still running?");
  }
  const at = new URL(reply.url).pathname;
  if (!reply.ok || at === "/sign-in") {
    const page = new DOMParser().parseFromString(await reply.text(), "text/html");
    return refuse(page.querySelector(".way-said")?.textContent?.trim() || "This did not work. Try again.");
  }
  if (!/^\/app(\/|$)/.test(at)) return location.assign(at);
  await open(at, metal);
}

function refuse(why: string): void {
  button.removeAttribute("aria-disabled");
  button.textContent = "Sign in";
  said.textContent = why;
  metal?.refuse();
  form.querySelector<HTMLInputElement>('[name="password"]')!.select();
}

/** The app in this window: its address, its root, and the metal over it until it has flown home. */
async function open(at: string, metal: Ring): Promise<void> {
  // The form goes first, and the password with it.
  await document.querySelector(".way-hold")!.animate([{ opacity: 1 }, { opacity: 0, translate: "0 -8px" }], { duration: 180, easing: "ease-in", fill: "forwards" }).finished;
  history.replaceState(null, "", at.replace(/\/$/, ""));
  document.body.append(metal.holder);
  document.querySelector("main.way")!.remove();
  const root = document.createElement("div");
  root.id = "root";
  document.body.append(root);
  try {
    await import("../main");
  } catch {
    // A file of the app could not be read: the browser loads the page from its beginning.
    return location.reload();
  }
  const until = performance.now() + LONGEST_WAIT_MS;
  const look = () => {
    // The app lights the same room, so the one behind it can go.
    if (document.querySelector("[data-room]") && room.isConnected) { dark(); room.remove(); }
    const silver = seen(".bar-core, .tray-core"), amber = seen('.places a[aria-current="page"], .tray a[aria-current="page"]');
    if ((silver && amber) || performance.now() > until) void metal.home(silver, amber);
    else requestAnimationFrame(look);
  };
  look();
}

/** Where the first of these stands that is in sight. */
const seen = (which: string): DOMRect | null => [...document.querySelectorAll(which)].map((e) => e.getBoundingClientRect()).find((r) => r.width > 0) ?? null;
