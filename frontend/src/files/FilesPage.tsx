import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type DragEvent, type FormEvent } from "react";
import { api } from "../api/client";
import type { File as Kept } from "../api/types";
import { day, number } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Band, Failed, Loading } from "../lib/States";
import { Main } from "../metal/Main";
import { Steps } from "../page/Feature";
import { Page } from "../page/Page";
import styles from "./files.module.css";

const TAKES = ".csv,.xlsx,.pdf,.png,.jpg,.jpeg,.html,.htm,.txt,.md";
const SIDES = [
  { privacy: "local", name: "Stays on this computer", icon: "kept", none: "Nothing of yours." },
  { privacy: "model", name: "Groq and Claude may read", icon: "ask", none: "Nothing. No model reads your files." },
] as const;

/** What a person brought, on the side of the fence where it lies: here only, or open to a model.
 *  One press takes a file across. What Finbuzz made itself stands one press away. */
export function FilesPage() {
  const files = useQuery({ queryKey: ["files"], queryFn: api.files });
  const [picked, setPicked] = useState<File | null>(null), [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const yours = files.data?.filter((f) => !f.run_id) ?? [], made = files.data?.filter((f) => f.run_id) ?? [];
  const pick = () => input.current?.click();
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); const [first] = e.dataTransfer.files; if (first) setPicked(first); };
  return (
    <Page question="What may my agents read?" title="Files" close says={files.data && saysOf(files.data)} lead={!picked && <Main onClick={pick}>Add a file</Main>}>
      <input ref={input} className="sr" tabIndex={-1} type="file" aria-label="File" accept={TAKES} onChange={(e) => { setPicked(e.target.files?.[0] ?? null); e.target.value = ""; }} />
      {picked && <Add file={picked} done={() => setPicked(null)} />}
      {files.isPending && <Loading what="Reading your files" />}
      {files.error && <Failed error={files.error} again={() => void files.refetch()} />}
      {files.data && (
        <div className={`${styles.sides} arrive`} style={{ "--n": 6 }} data-over={over ? "" : undefined} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
          {SIDES.map((side) => {
            const here = yours.filter((f) => f.privacy === side.privacy), ours = made.filter((f) => f.privacy === side.privacy);
            return (
              <section key={side.privacy} data-side={side.privacy} aria-label={side.name}>
                <h2><Icon name={side.icon} />{side.name}</h2>
                {here.length ? <Files files={here} />
                  : side.privacy === "model" ? <p className="quiet">{side.none}</p>
                  : <button type="button" className={styles.drop} onClick={pick}><Icon name="files" /><b>{files.data.length ? side.none : "No files yet."}</b><span>Choose a file, or drop it here</span></button>}
                {ours.length > 0 && <details className="fold"><summary>{ours.length} that Finbuzz made<Icon name="open" /></summary><Files files={ours} /></details>}
              </section>
            );
          })}
        </div>
      )}
      <Steps steps={[{ name: "Read a file now", to: "/app/c/files.read" }, { name: "Ask a document", to: "/app/research/evidence" }]} />
    </Page>
  );
}

function saysOf(files: Kept[]): string {
  if (!files.length) return "Nothing yet. A file stays here until you open it to them.";
  const open = files.filter((f) => f.privacy === "model").length, here = files.length - open;
  if (!open && here === 1) return "Not one yet. Your one file stays on this computer.";
  if (!open) return `None of your ${files.length} files. They all stay on this computer.`;
  return here ? `${open} ${open === 1 ? "file is" : "files are"} open to them, ${here} ${here === 1 ? "stays" : "stay"} on this computer.` : `${open === 1 ? "Your one file is" : `All ${open} files are`} open to them.`;
}

/** The picked file, before anything is stored: its password, and who may read it. */
function Add({ file, done }: { file: File; done: () => void }) {
  const queries = useQueryClient(), at = useRef<HTMLFormElement>(null);
  const add = useMutation({
    mutationFn: ({ password, modelMayRead }: { password: string; modelMayRead: boolean }) => api.upload(file, { password, modelMayRead }),
    onSuccess: () => { done(); return queries.invalidateQueries({ queryKey: ["files"] }); },
  });
  useEffect(() => at.current?.querySelector("input")?.focus(), [file]);
  const send = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const sent = new FormData(event.currentTarget);
    add.mutate({ password: String(sent.get("password")), modelMayRead: sent.has("model") });
  };
  return (
    <form ref={at} className={`slab over arrive ${styles.add}`} onSubmit={send} aria-label={`Add ${file.name}`}>
      <h2><Icon name="files" />{file.name}</h2>
      <div className="field">
        <label htmlFor="password">Its password <span className="opt">if it has one</span></label>
        <input id="password" name="password" className="input" type="password" maxLength={128} autoComplete="off" />
      </div>
      <label className="tick"><input type="checkbox" name="model" /> Groq or Claude may read this file</label>
      {add.error && <Band tone="loss"><p><strong>Not added:</strong> {add.error.message}.</p></Band>}
      <div className="row">
        <Main type="submit" doing={add.isPending ? "works" : "rests"} works="Adding it">Add this file</Main>
        <button type="button" className="button bare" onClick={done}>Not now</button>
      </div>
    </form>
  );
}

function Files({ files }: { files: Kept[] }) {
  const queries = useQueryClient(), [sure, setSure] = useState("");
  const settled = () => queries.invalidateQueries({ queryKey: ["files"] });
  const change = useMutation({ mutationFn: (f: Kept) => api.whoMayRead(f.id, f.privacy === "model" ? "local" : "model"), onSettled: settled });
  return (
    <>
      {change.error && <Band tone="loss"><p><strong>That did not work:</strong> {change.error.message}.</p></Band>}
      <ul className={styles.files}>
        {files.map((f) => {
          const open = f.privacy === "model", way = open ? "Keep it here" : "Let a model read it";
          return (
            <li key={f.id}>
              <a href={api.fileAddress(f.id)} title={f.name}>{f.name}</a>
              <span className={styles.about}>{f.kind.toUpperCase()}, {sizeOf(f.size)}, {day(f.created_at)}{f.locked && ", with password"}</span>
              <span className={styles.does}>
                <button type="button" className="button bare" disabled={change.isPending} aria-label={`${way}: ${f.name}`} onClick={() => change.mutate(f)}>{way}</button>
                <button type="button" className="button bare" aria-expanded={sure === f.id} aria-label={`Delete ${f.name}`} onClick={() => setSure(sure === f.id ? "" : f.id)}>Delete</button>
              </span>
              {sure === f.id && <Remove file={f} keep={() => setSure("")} settled={settled} />}
            </li>
          );
        })}
      </ul>
    </>
  );
}
const sizeOf = (bytes: number) => (bytes >= 1024 * 1024 ? number(Math.round(bytes / 1024 / 102.4) / 10, "MB") : number(Math.max(1, Math.round(bytes / 1024)), "KB"));

/** Asks what goes with the file. Nothing is ticked beforehand. */
function Remove({ file, keep, settled }: { file: Kept; keep: () => void; settled: () => Promise<unknown> }) {
  const left = useQuery({ queryKey: ["rests on", file.id], queryFn: () => api.restsOn(file.id), gcTime: 0 });
  const [runs, setRuns] = useState(false);
  const [holdings, setHoldings] = useState(false);
  const remove = useMutation({ mutationFn: () => api.removeFile(file.id, { runs, holdings }), onSuccess: () => { keep(); return settled(); } });
  if (left.isPending) return <Loading what="Looking for what rests on this file" />;
  if (left.error) return <Failed error={left.error} again={() => void left.refetch()} />;
  const { runs: read, holdings: came, changed, portfolios } = left.data;
  return (
    <div role="group" className={styles.remove} aria-label={`Delete ${file.name}?`}>
      <p>The file and its password go for good. A backup that you made before still holds them.</p>
      {read > 0
        ? <label className="tick"><input type="checkbox" checked={runs} onChange={(e) => setRuns(e.target.checked)} /> Delete the {many(read, "run")} that rest on it too. They hold what stood in it, such as holdings and figures.</label>
        : <p>No run rests on it.</p>}
      {came > 0 && <label className="tick"><input type="checkbox" checked={holdings} onChange={(e) => setHoldings(e.target.checked)} /> Delete the {many(came, "holding")} that came from it into your journal too. The loss limits and the check before a trade then no longer know of them.</label>}
      {changed > 0 && <p>{many(changed, "holding")} with sales, notes or changes of yours will stay in your journal.</p>}
      {portfolios.length > 0 && <p>The saved holdings of {portfolios.join(", ")} came from it and stay: a portfolio keeps all its versions.</p>}
      {remove.error && <Band tone="loss"><p><strong>Not deleted:</strong> {remove.error.message}.</p></Band>}
      <div className="row">
        <button type="button" className="button danger" autoFocus disabled={remove.isPending} aria-label={`Yes, delete ${file.name}`} onClick={() => remove.mutate()}>Yes, delete</button>
        <button type="button" className="button bare" onClick={keep}>Keep</button>
      </div>
    </div>
  );
}

const many = (n: number, what: string) => `${n} ${what}${n === 1 ? "" : "s"}`;
