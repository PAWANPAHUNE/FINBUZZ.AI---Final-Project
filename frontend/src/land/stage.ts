// The stage of a land: one picture of the graphics chip, the eye that a hand or a key turns, and the
// rule of the whole app that a picture is drawn when something changed and none while all is still.
import { Color, PerspectiveCamera, Scene, Vector3, WebGLRenderer, type Object3D } from "three";
import { onLook } from "../charts/colours";
import { fit, HIGHEST, lens, LOWEST, stand, type Point3, type Room, type Seen, type Size } from "./view";

export interface Line { from: Vector3; to: Vector3 }

/** What a page puts on its stage. */
export interface Drawing<Place> {
  things: Object3D[];
  /** The points that must be in sight. A new `form` says that they changed. */
  points: () => readonly Point3[];
  form?: () => string;
  room: (size: Size) => Room;
  /** What moves by itself goes on by so many milliseconds, as many as really passed: a slow machine
   *  draws fewer pictures, not a longer film. True while it has further to go. */
  move?: (ms: number) => boolean;
  /** The eye stands anew. */
  looked?: (camera: PerspectiveCamera, now: Seen) => void;
  /** After each picture: the words over it. */
  words: (size: Size, now: Seen) => void;
  measure?: () => void;
  /** Colours from the tokens. */
  paint: (put: (into: Color, token: string) => void) => void;
  /** What lies on a line of sight. */
  under: (line: Line) => Place | null;
  held: { dispose: () => void }[];
  end?: () => void;
}

export interface Heard<Place> {
  point: (place: Place | null) => void;
  /** A press with a mouse opens; a touch only points, because it cannot point before. */
  choose: (place: Place) => void;
  /** The browser took the picture away. */
  lost: () => void;
}

export interface Stage {
  turn: (degrees: number) => void;
  tilt: (degrees: number) => void;
  look: (to: Seen) => void;
  now: () => Seen;
  ask: () => void;
  onScreen: (p: Vector3) => { x: number; y: number };
  eye: () => Vector3;
  end: () => void;
}

const FRAME_MS = 15.5, STILL = 0.02, MOVED_PX = 5, LONGEST_MS = 500;
/** While a hand holds the land it follows closely; let go, it runs out by its own weight. */
const HELD_MS = 45, SETTLE_MS = 170, THROW_MS = 260, MOST_THROW = 70;

export function stageOf<Place>(box: HTMLElement, canvas: HTMLCanvasElement, svg: SVGSVGElement, start: Seen, make: (stage: Stage) => Drawing<Place>, heard: Heard<Place>, more: { tilts?: boolean } = {}): Stage {
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "low-power" });
  const scene = new Scene(), camera = new PerspectiveCamera(18, 1, 1, 160);
  const now = { ...start }, wanted = { ...start };
  let size: Size = { width: 0, height: 0 }, frame = 0, last = 0, inSight = true, over = false;
  let fitted = { key: "", far: 0, up: 0 };

  const stage: Stage = {
    turn: (degrees) => { wanted.turn += degrees; ask(); },
    tilt: (degrees) => { wanted.tilt = within(wanted.tilt + degrees); ask(); },
    // The short way round.
    look: (to) => { wanted.turn = to.turn + 360 * Math.round((wanted.turn - to.turn) / 360); wanted.tilt = to.tilt; ask(); },
    now: () => now,
    ask: () => ask(),
    onScreen: (p) => { p.project(camera); return { x: ((p.x + 1) / 2) * size.width, y: ((1 - p.y) / 2) * size.height }; },
    eye: () => camera.position,
    end: () => {
      over = true;
      cancelAnimationFrame(frame);
      for (const [on, name, then] of listens) on.removeEventListener(name, then);
      sized.disconnect();
      seen.disconnect();
      unlook();
      drawing.end?.();
      svg.replaceChildren();
      for (const held of [...drawing.held, renderer]) held.dispose();
      // A browser keeps only some sixteen pictures of this kind.
      renderer.forceContextLoss();
    },
  };

  const place = () => {
    const key = `${now.turn.toFixed(2)} ${now.tilt.toFixed(2)} ${size.width} ${size.height} ${drawing.form?.() ?? ""}`;
    if (key !== fitted.key) fitted = { key, ...fit(drawing.points(), now, size, drawing.room(size)) };
    stand(camera, now, fitted);
    drawing.looked?.(camera, now);
  };
  const draw = (time: number) => {
    frame = 0;
    const passed = last ? time - last : FRAME_MS;
    if (passed < FRAME_MS - 1) return ask();
    last = time;
    const ms = Math.min(passed, 64), part = 1 - Math.exp(-ms / (pressed?.moved ? HELD_MS : SETTLE_MS));
    for (const key of ["turn", "tilt"] as const) {
      const left = wanted[key] - now[key];
      now[key] = Math.abs(left) < STILL ? wanted[key] : now[key] + left * part;
    }
    const moves = drawing.move?.(Math.min(passed, LONGEST_MS)) ?? false;
    place();
    renderer.render(scene, camera);
    drawing.words(size, now);
    if (moves || now.turn !== wanted.turn || now.tilt !== wanted.tilt) ask();
    else { last = 0; box.dataset.still = "yes"; }
  };
  const ask = () => {
    if (over || frame || !inSight || document.hidden || !size.width) return;
    delete box.dataset.still;
    frame = requestAnimationFrame(draw);
  };

  const paint = () => {
    const held = getComputedStyle(document.documentElement);
    // As the tokens are written: the shaders mix and give them out without another conversion.
    drawing.paint((into, token) => void into.setStyle(held.getPropertyValue(token).trim(), "srgb-linear"));
    ask();
  };
  const resize = () => {
    size = { width: box.clientWidth, height: box.clientHeight };
    if (!size.width || !size.height) return;
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.setSize(size.width, size.height, false);
    svg.setAttribute("viewBox", `0 0 ${size.width} ${size.height}`);
    lens(camera, size, drawing.room(size));
    // At once, or the picture would be empty for a moment.
    cancelAnimationFrame(frame);
    frame = 0;
    ask();
  };

  // ---------- Pointer ----------
  let pressed: { id: number; x: number; y: number; turn: number; tilt: number; moved: boolean; at: number; lastX: number; speed: number } | null = null;
  const under = (event: PointerEvent): Place | null => {
    const at = canvas.getBoundingClientRect();
    const to = new Vector3(((event.clientX - at.left) / at.width) * 2 - 1, 1 - ((event.clientY - at.top) / at.height) * 2, 0.5).unproject(camera);
    return drawing.under({ from: camera.position.clone(), to });
  };
  const down = (event: PointerEvent) => {
    if (event.button !== 0) return;
    // A press stops a land that still runs out.
    wanted.turn = now.turn; wanted.tilt = now.tilt;
    pressed = { id: event.pointerId, x: event.clientX, y: event.clientY, turn: now.turn, tilt: now.tilt, moved: false, at: event.timeStamp, lastX: event.clientX, speed: 0 };
  };
  const move = (event: PointerEvent) => {
    if (!pressed || pressed.id !== event.pointerId) { if (event.pointerType !== "touch") heard.point(under(event)); return; }
    const dx = event.clientX - pressed.x, dy = event.clientY - pressed.y;
    if (!pressed.moved && Math.hypot(dx, dy) < MOVED_PX) return;
    if (!pressed.moved) { pressed.moved = true; canvas.setPointerCapture(event.pointerId); box.dataset.turning = "yes"; }
    const passed = Math.max(1, event.timeStamp - pressed.at);
    pressed.speed = pressed.speed * 0.6 + ((event.clientX - pressed.lastX) / passed) * 0.4;
    pressed.at = event.timeStamp;
    pressed.lastX = event.clientX;
    wanted.turn = pressed.turn - dx * 0.32;
    // By touch only sideways: up and down scrolls the page.
    if (event.pointerType !== "touch" && more.tilts !== false) wanted.tilt = within(pressed.tilt + dy * 0.25);
    ask();
  };
  const up = (event: PointerEvent) => {
    if (!pressed || pressed.id !== event.pointerId) return;
    const { moved, speed, at } = pressed;
    pressed = null;
    delete box.dataset.turning;
    if (moved) {
      // A hand that rested before it let go throws nothing.
      if (event.timeStamp - at < 60) wanted.turn -= Math.max(-MOST_THROW, Math.min(MOST_THROW, speed * 0.32 * THROW_MS));
      return ask();
    }
    if (event.type === "pointercancel") return;
    const found = under(event);
    if (event.pointerType === "touch") heard.point(found);
    else if (found) heard.choose(found);
  };
  const leave = (event: PointerEvent) => { if (event.pointerType !== "touch" && !pressed) heard.point(null); };
  const lost = (event: Event) => { event.preventDefault(); if (!over) heard.lost(); };
  const listens: [EventTarget, string, EventListener][] = [
    [canvas, "pointerdown", down as EventListener], [canvas, "pointermove", move as EventListener], [canvas, "pointerup", up as EventListener],
    [canvas, "pointercancel", up as EventListener], [canvas, "pointerleave", leave as EventListener], [canvas, "webglcontextlost", lost], [document, "visibilitychange", () => ask()],
  ];
  const drawing = make(stage);
  scene.add(...drawing.things);
  for (const [on, name, then] of listens) on.addEventListener(name, then);
  const sized = new ResizeObserver(resize), seen = new IntersectionObserver(([e]) => { inSight = e?.isIntersecting ?? true; ask(); });
  sized.observe(box);
  seen.observe(box);
  const unlook = onLook(paint);
  paint();
  resize();
  // The names are measured again when the type has arrived.
  void document.fonts?.ready.then(() => { if (!over) { drawing.measure?.(); ask(); } });
  return stage;
}

const within = (tilt: number) => Math.min(HIGHEST, Math.max(LOWEST, tilt));

/** From the upper left of whoever looks, as on a printed map: from there hills do not turn into holes. */
export const lightOf = (camera: PerspectiveCamera, into: Vector3): Vector3 => into.set(-0.62, 0.62, 0.48).applyQuaternion(camera.quaternion).normalize();
/** From straight above it is a map: there the shade only hints at the form. */
export const depthOf = ({ tilt }: Seen): number => 1 - 0.6 * Math.max(0, (tilt - 45) / 45);

/** Whether the sheet is dark, from its own colour. */
export const isDark = (sheet: Color): boolean => sheet.r + sheet.g + sheet.b < 1.5;

/** For the shaders: a line of a fixed width on the screen where a value passes a multiple of a step. */
export const LINES = /* glsl */ `
  float lineAt(float value, float every, float wide) {
    float w = max(fwidth(value), 1e-5), off = abs(value / every - floor(value / every + 0.5)) * every / w;
    // Where the lines would run into one another they fade.
    return (1.0 - smoothstep(wide * 0.5 - 0.5, wide * 0.5 + 0.5, off)) * smoothstep(2.0, 6.0, every / w);
  }
  float zeroAt(float value, float wide) {
    return 1.0 - smoothstep(wide * 0.5 - 0.5, wide * 0.5 + 0.5, abs(value) / max(fwidth(value), 1e-5));
  }`;
