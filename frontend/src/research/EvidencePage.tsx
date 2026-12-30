import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import { Face } from "../faces/evidence/Face";
import { readEvidence, reasonOf } from "../faces/evidence/read";
import type { FaceProps } from "../faces/types";
import { About } from "../guide/About";
import { KEYS } from "../guide/features";
import { answerOf } from "../lib/answer";
import type { Step } from "../page/Feature";
import { FeaturePage, type Given, type Look } from "../page/FeaturePage";
import { Page } from "../page/Page";
import { ListWord } from "../page/Sentence";
import type { Featured } from "../page/useFeature";
import { Waits } from "../page/Waits";
import { useAsked } from "../workspaces/asked";
import { DropPaper, FileWord, LongWord } from "./DocWords";
import styles from "./research.module.css";

const about = { name: "How this works", show: () => <About feature="evidence" /> };
const share = (symbol?: string): Step => ({ name: "Look into this company", to: symbol ? `/app/research/share/${encodeURIComponent(symbol)}` : "/app/research/share" });
/** What was found, with its page, goes into the reasons of a new idea. */
const keep = (g: Given): Step => {
  const view = readEvidence(g.answer), item = view.items[view.start];
  return { name: "Keep it as a reason", to: "/app/c/journal.new_idea", state: { again: { reasons: item ? reasonOf(item, item.said === null && item.lines.length ? item.title : "my file") : "" } } };
};
const bring = (id: string) => function Bring(of: Featured) { return <DropPaper capability={id} onKept={(file) => { of.filling.put("file", file); }} />; };

const looks = (anyFile: boolean): Look[] => [
  {
    id: "files.check_text", name: "Check a number", button: "Check it", works: "Looking it up in your file", asks: !anyFile,
    says: <>Does <FileWord /> really say: <LongWord path="text" name="The text you doubt" empty="paste the text you doubt" /></>,
    picture: "Your text, and the page of the file with the cell each figure stands in",
    steps: (g) => [{ name: "Ask its figures a question", to: "?look=files.explain", state: { again: { file: g.sent.file } } }, share(), keep(g)],
    behind: () => [about], empty: bring("files.check_text"),
  },
  {
    id: "research.find_in_filings", name: "Find a passage", button: "Find it", works: "Reading your saved filings",
    // It needs a filing the person saved: nothing is tried, and refused, before the press.
    asks: true,
    says: <>In the filings of <ListWord path="symbols" name="Companies, by symbol" empty="every company" />, find: <LongWord path="question" name="What you look for" /></>,
    picture: "The pages of the filings on which the closest words stand",
    steps: (g) => [share(g.sent.symbols?.split("\n")[0]), keep(g), { name: "Check a number", to: "?" }],
    behind: (g) => [{ name: "Every place found", show: () => <EveryPlace given={g} /> }, about],
    empty: () => <p className={styles.none}>Save a report once, then ask it anything. <Link className="button second" to="/app/c/research.save_filing" viewTransition>Save a filing</Link></p>,
  },
  {
    id: "files.explain", name: "Ask its figures", button: "Ask it", works: "Reading your file", asks: true,
    says: (_, more) => <>Ask <FileWord more={more} />: <LongWord path="question" name="Your question" /></>,
    picture: "The answer, and the cell of the file each of its figures stands in",
    steps: (g) => [{ name: "Check a number", to: "?", state: { again: { file: g.sent.file, text: "" } } }, share(), keep(g)],
    behind: () => [about], empty: () => <p className={styles.none}>A model writes this answer. Each figure in it leads to its cell.</p>,
  },
];

function EveryPlace({ given }: { given: Given }) {
  return <ul className={styles.warnings}>{readEvidence(given.answer).items.map((i, n) => <li key={n}><h3>{i.title}, {i.figure.toLowerCase()}{i.state === "near" && ", only near in meaning"}</h3><p>{i.lines[0]}</p></li>)}</ul>;
}

/** The picture with the page it needs: the paper is read when the thread leads there, page by page. */
function Read(props: FaceProps) {
  // The file of this answer, not the one that was chosen in the sentence since.
  const file = useMemo(() => (props.answer.data?.found ? "" : props.given?.file ?? ""), [props.run]), [page, setPage] = useState<string | null>(null);
  const asked = useAsked(file && page ? { capability: "files.read", given: { file, page: Number(page) } } : null);
  const read = asked.run && answerOf(asked.run);
  return <Face {...props} more={read ? { "files.read": read } : {}} turning={!!page && (asked.state === "working" || asked.state === "reading")} onPage={setPage} />;
}

export function EvidencePage() {
  const files = useQuery({ queryKey: ["files"], queryFn: api.files }), any = !files.isSuccess || files.data.length > 0;
  const all = useMemo(() => looks(any), [any]);
  // Without a file there is nothing to check yet, so nothing may start before that is known.
  if (files.isPending) return <Page question={KEYS.evidence.question} close><Waits works="Looking at your files" /></Page>;
  return <FeaturePage of="evidence" Face={Read} looks={all} />;
}
