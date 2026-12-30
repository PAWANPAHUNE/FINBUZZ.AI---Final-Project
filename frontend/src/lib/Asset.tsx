/** The two lists of the server (files/holdings.py, services/portfolio/content.py), each with its colour and its word. */
const KINDS: Record<string, [colour: string, word: string]> = {
  share: ["equity", "Share"], equity: ["equity", "Share"], etf: ["etf", "Traded fund"], fund: ["mutual_fund", "Fund"], mutual_fund: ["mutual_fund", "Fund"],
  gold_bond: ["gold_bond", "Gold bond"], government_bond: ["government_bond", "Government bond"], bond: ["bond", "Bond"], trust: ["trust", "Property trust"],
  derivative: ["derivative", "Option or future"], cash: ["cash", "Cash"],
};
export const isAsset = (kind: string): boolean => Object.hasOwn(KINDS, kind);

/** What kind of holding it is: a mark in its colour, and always the word. */
export function Asset({ kind }: { kind: string }) {
  const [colour, word] = KINDS[kind] ?? ["other", kind];
  return <span className="asset" data-asset={colour}>{word}</span>;
}
