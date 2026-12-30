// Why an agent took a step, in its own words. It writes them for itself, so they can hold the names of
// fields and marks that a person does not know, and they can be long. Over the picture stands only
// what is clear from its beginning; all of it stands in the details of the step.

const MOST = 96, LEAST = 3;
/** Names of fields and services, marks of steps, and talk about its own machinery. */
const INSIDE = /\[r\d+\]|\br\d+\b|\w[._]\w+(?=\W|$)(?<!\d[.]\d+)|\bslots?\b|\binput fields?\b|\bcannot see\b|\bthe user\b|\bsourced\b|\bservices? output\b/i;

export function ownWords(why: string | null): string | null {
  if (!why) return null;
  const first = why.trim().split(/(?<=[.!?])\s+(?=[A-Z“"₹])/)[0]!;
  if (first.length <= MOST && !INSIDE.test(first)) return first;
  let kept = "";
  for (const part of first.split(/(?<=[,;:])\s+/)) {
    const next = kept ? `${kept} ${part}` : part;
    if (next.length > MOST || INSIDE.test(part)) break;
    kept = next;
  }
  return kept.split(/\s+/).length >= LEAST ? `${kept.replace(/[,;:.]$/, "")} …` : null;
}
