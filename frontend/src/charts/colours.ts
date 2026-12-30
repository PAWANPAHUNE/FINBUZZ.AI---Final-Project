/** The colours of the tokens as plain text, for a canvas. */
export interface Colours {
  ground: string; grid: string; axis: string; text: string; price: string; up: string; upFill: string; down: string; downFill: string;
  volume: string; yours: string; event: string; cross: string; series: string[]; font: string;
}

export function colours(): Colours {
  const held = getComputedStyle(document.documentElement);
  const of = (name: string) => held.getPropertyValue(name).trim();
  return {
    ground: of("--chart-ground"), grid: of("--chart-grid"), axis: of("--chart-axis"), text: of("--chart-text"), price: of("--chart-price"),
    up: of("--chart-up"), upFill: of("--chart-up-fill"), down: of("--chart-down"), downFill: of("--chart-down-fill"), volume: of("--chart-volume"),
    yours: of("--chart-yours"), event: of("--chart-event"), cross: of("--chart-cross"),
    series: Array.from({ length: 8 }, (_, n) => of(`--chart-${n + 1}`)), font: of("--f-sans"),
  };
}

/** Calls when the look changes, by the person or by the system. */
export function onLook(changed: () => void): () => void {
  const watch = new MutationObserver(changed);
  watch.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  const system = matchMedia("(prefers-color-scheme: dark)");
  system.addEventListener("change", changed);
  return () => { watch.disconnect(); system.removeEventListener("change", changed); };
}
