import { day } from "../lib/figures";

const dayIn = (d: Date) => d.toLocaleDateString("sv-SE", { timeZone: "Asia/Kolkata" });

/** The newest day, and some days behind it, said as a person would. `asOf`: the day of the figures on
 *  the page, which is "today" only when it is. */
export function days(chosen = "", asOf?: string | null, now = new Date()): Record<string, string> {
  const ago = (months: number) => { const d = new Date(now); d.setMonth(d.getMonth() - months); return dayIn(d); };
  const newest = !asOf ? "at the newest close" : asOf.slice(0, 10) === dayIn(now) ? "today" : `as of ${day(asOf.slice(0, 10))}`;
  const all: Record<string, string> = { "": newest, [ago(1)]: "a month ago", [ago(3)]: "three months ago", [ago(6)]: "six months ago", [ago(12)]: "a year ago" };
  return chosen && !(chosen in all) ? { ...all, [chosen]: `on ${chosen}` } : all;
}
