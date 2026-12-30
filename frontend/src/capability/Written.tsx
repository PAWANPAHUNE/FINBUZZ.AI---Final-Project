import type { ReactNode } from "react";

/** What a model wrote. It is text: only bold, lists and tables are drawn, never a link or a tag. */
export function Written({ text }: { text: string }) {
  return <div className="written">{blocks(indian(text)).map(draw)}</div>;
}

type Piece =
  | { kind: "text"; lines: string[] }
  | { kind: "list"; lines: string[]; start: number | null }
  | { kind: "table"; head: string[]; rows: string[][] };

const POINT = /^\s*(?:[-*•]|(\d{1,3})[.)])\s+(.*)$/;
const RULE = /^\s*\|?(?:\s*:?-+:?\s*\|)+\s*(?::?-+:?\s*)?$/;

function blocks(text: string): Piece[] {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const found: Piece[] = [];
  let open: Piece | null = null;
  for (let n = 0; n < lines.length; n++) {
    const line = lines[n]!;
    if (line.includes("|") && RULE.test(lines[n + 1] ?? "")) {
      const rows: string[][] = [];
      const head = cells(line);
      for (n += 2; lines[n]?.includes("|"); n++) rows.push(cells(lines[n]!));
      n--;
      found.push({ kind: "table", head, rows });
      open = null;
      continue;
    }
    const point = POINT.exec(line);
    if (!line.trim()) open = null;
    else if (point) {
      if (open?.kind !== "list") found.push((open = { kind: "list", lines: [], start: point[1] ? Number(point[1]) : null }));
      open.lines.push(point[2]!);
    } else {
      if (open?.kind !== "text") found.push((open = { kind: "text", lines: [] }));
      open.lines.push(line.replace(/^#{1,6}\s+(.*)$/, "**$1**"));
    }
  }
  return found;
}

const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

function draw(piece: Piece, key: number): ReactNode {
  if (piece.kind === "text") return <p key={key}>{piece.lines.map((l, n) => <span key={n}>{n > 0 && <br />}{bold(l)}</span>)}</p>;
  if (piece.kind === "list") {
    const points = piece.lines.map((l, n) => <li key={n}>{bold(l)}</li>);
    return piece.start === null ? <ul className="plain" key={key}>{points}</ul> : <ol className="plain" key={key} start={piece.start}>{points}</ol>;
  }
  return (
    <div className="t-wrap" key={key} tabIndex={0} role="region" aria-label="Table in the text">
      <table className="t">
        <thead><tr>{piece.head.map((c, n) => <th scope="col" key={n}>{bold(c)}</th>)}</tr></thead>
        <tbody>{piece.rows.map((r, n) => <tr key={n}>{r.map((c, k) => <td key={k}>{bold(c)}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

const bold = (line: string): ReactNode[] =>
  line.split(/\*\*(.+?)\*\*/).map((part, n) => (n % 2 ? <strong key={n}>{part}</strong> : part));

/** Rupees with the commas of India, as services/words.indian: the digits stay the same. */
export function indian(text: string): string {
  return text.replace(/(?<![\p{L}\p{N}_])((?:₹|Rs\.?)\s?-?)(\d{1,3}(?:,\d{3})+)(?![\d,]*,?\d)/gu, (_, sign: string, digits: string) => {
    const bare = digits.replaceAll(",", "");
    return `${sign}${bare.slice(0, -3).replace(/(?<=\d)(?=(\d\d)+$)/g, ",")},${bare.slice(-3)}`;
  });
}
