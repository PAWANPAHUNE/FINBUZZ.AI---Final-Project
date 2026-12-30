// Where the names of the notes stand: what is linked draws together, everything else keeps its distance.
// The same names always stand in the same places, so nobody has to look for them again.
export interface Name { id: string; name: string; kind: string }
export interface Tie { from: string; to: string; how: string }
export type Side = "below" | "above" | "right" | "left";
/** `words`: the side of the bead where no thread leaves, so that none runs through the name. */
export interface Placed extends Name { x: number; y: number; ties: number; words: Side }
/** The room of a bead with its two lines of words. */
const WIDE = 188, HIGH = 104, TURNS = 260;

/** The names with the most links, at most so many. */
export function mostTied(names: Name[], ties: Tie[], most: number): { names: Name[]; ties: Tie[] } {
  const count = new Map<string, number>();
  for (const t of ties) for (const id of [t.from, t.to]) count.set(id, (count.get(id) ?? 0) + 1);
  const kept = [...names].sort((a, b) => (count.get(b.id) ?? 0) - (count.get(a.id) ?? 0)).slice(0, most), ids = new Set(kept.map((n) => n.id));
  return { names: kept, ties: ties.filter((t) => ids.has(t.from) && ids.has(t.to)) };
}

export function placed(names: Name[], ties: Tie[], width: number, height: number): Placed[] {
  const index = new Map(names.map((n, i) => [n.id, i])), many = names.length;
  const pairs = ties.flatMap((t) => { const a = index.get(t.from), b = index.get(t.to); return a === undefined || b === undefined || a === b ? [] : [[a, b] as const]; });
  const at = names.map((_, n) => { const turn = n * 2.399963, far = Math.sqrt((n + 0.5) / many); return { x: width / 2 + Math.cos(turn) * far * width * 0.42, y: height / 2 + Math.sin(turn) * far * height * 0.38 }; });
  const left = Math.min(width / 2, WIDE / 2), top = 30, foot = Math.max(top, height - HIGH + 30);
  for (let turn = 0; turn < TURNS; turn++) {
    const cool = 1 - turn / TURNS, push = at.map(() => ({ x: 0, y: 0 }));
    for (let a = 0; a < many; a++) {
      for (let b = a + 1; b < many; b++) {
        // Words are wide and low, so two names are near when their boxes would touch.
        const dx = (at[b]!.x - at[a]!.x) / WIDE || 0.01, dy = (at[b]!.y - at[a]!.y) / HIGH || 0.01, near = Math.max(0.08, Math.hypot(dx, dy)), force = 9 / near ** 2;
        push[a]!.x -= (dx / near) * force; push[a]!.y -= (dy / near) * force; push[b]!.x += (dx / near) * force; push[b]!.y += (dy / near) * force;
      }
    }
    for (const [a, b] of pairs) {
      const dx = at[b]!.x - at[a]!.x, dy = at[b]!.y - at[a]!.y;
      push[a]!.x += dx * 0.045; push[a]!.y += dy * 0.06; push[b]!.x -= dx * 0.045; push[b]!.y -= dy * 0.06;
    }
    at.forEach((p, n) => {
      p.x = Math.min(width - left, Math.max(left, p.x + push[n]!.x * (0.35 + cool)));
      p.y = Math.min(foot, Math.max(top, p.y + push[n]!.y * (0.35 + cool)));
    });
  }
  return names.map((n, i) => {
    const to = pairs.filter((p) => p.includes(i)).map(([a, b]) => { const o = at[a === i ? b : a]!; return Math.atan2(o.y - at[i]!.y, o.x - at[i]!.x); });
    return { ...n, x: Math.round(at[i]!.x), y: Math.round(at[i]!.y), ties: to.length, words: sideOf(to, at[i]!, width) };
  });
}

const SIDES: [Side, number][] = [["below", Math.PI / 2], ["above", -Math.PI / 2], ["right", 0], ["left", Math.PI]];
/** The free side: the one that is farthest from every thread. Below is where one looks first. */
function sideOf(threads: number[], at: { x: number }, width: number): Side {
  let best: Side = "below", most = -1;
  for (const [side, turn] of SIDES) {
    if ((side === "right" && at.x > width - WIDE * 1.1) || (side === "left" && at.x < WIDE * 1.1)) continue;
    const free = Math.min(Math.PI, ...threads.map((t) => Math.abs(Math.atan2(Math.sin(t - turn), Math.cos(t - turn))))) + (side === "below" ? 0.35 : side === "above" ? 0.2 : 0);
    if (free > most + 0.01) { most = free; best = side; }
  }
  return best;
}
