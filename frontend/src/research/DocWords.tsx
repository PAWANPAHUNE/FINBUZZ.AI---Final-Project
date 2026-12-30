import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useContext, useLayoutEffect, useRef, useState, type DragEvent, type KeyboardEvent } from "react";
import { api } from "../api/client";
import { boxId, FormContext, useFilling } from "../capability/form";
import { Icon } from "../lib/Icon";
import sentence from "../page/sentence.module.css";
import { Pick } from "./Pick";
import styles from "./research.module.css";

const TAKES = ".pdf,.xlsx,.csv,.html,.txt,.png,.jpg,.jpeg";
/** Reports first: what this app wrote itself is rarely what somebody wants to ask. */
const rank = (name: string) => (/\.pdf$/i.test(name) ? 0 : /\.(xlsx|html?|txt)$/i.test(name) ? 1 : 2);

/** What a run of this app wrote as a table is no document to read. */
export const papers = <F extends { id: string; name: string; made?: boolean }>(files: F[], now: string): F[] =>
  files.filter((f) => f.id === now || !(f.made && /\.csv$/i.test(f.name))).sort((a, b) => rank(a.name) - rank(b.name));

/** Puts a file into the store on this computer. No model may read it: that is a tick under "Set more". */
function useBring(capability: string, onKept: (id: string) => void) {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => api.upload(file),
    onSuccess: async (kept) => {
      void queries.invalidateQueries({ queryKey: ["files"] });
      await queries.invalidateQueries({ queryKey: ["form", capability] });
      onKept(kept.id);
    },
  });
}

/** The file of a sentence: one of those in the store, or one from this computer. */
export function FileWord({ onPick, more }: { onPick?: (id: string) => void; more?: () => void }) {
  const { typed, put, files, capability } = useFilling(), chooser = useRef<HTMLInputElement>(null);
  const pick = (id: string) => { put("file", id); onPick?.(id); };
  const bring = useBring(capability, pick), now = typed.file ?? "";
  const choices = Object.fromEntries([...(now ? [] : [["", "my file"] as const]), ...papers(files, now).map((f) => [f.id, f.name] as const)]);
  return (
    <>
      <Pick name="File" value={now} choices={bring.isPending ? { [now]: "Bringing it here" } : choices} onPick={pick} more={{ name: "Bring another file…", go: () => (more ? more() : chooser.current?.click()) }} />
      <input ref={chooser} type="file" accept={TAKES} hidden aria-label="Bring a file" onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) bring.mutate(file); }} />
      {bring.error && <span className={`fault ${styles.inline}`} role="alert"><Icon name="alert" />{bring.error.message}</span>}
    </>
  );
}

/** Words of any length inside a sentence: they go on in the next line. Enter sends, as in a message. */
export function LongWord({ path, name, empty }: { path: string; name: string; empty?: string }) {
  const filling = useContext(FormContext), box = useRef<HTMLTextAreaElement>(null), [cut, setCut] = useState(false), text = filling?.typed[path] ?? "";
  useLayoutEffect(() => { if (box.current && box.current !== document.activeElement) setCut(box.current.scrollWidth > box.current.clientWidth + 2); });
  if (!filling) return null;
  const wrong = filling.faults(path).length > 0;
  const enter = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    e.currentTarget.form?.requestSubmit();
    e.currentTarget.blur();
  };
  return <textarea ref={box} data-cut={cut || undefined} onBlur={(e) => { e.currentTarget.scrollTop = 0; setCut(e.currentTarget.scrollWidth > e.currentTarget.clientWidth + 2); }} id={boxId(filling.id, path)} className={`${sentence.blank} ${styles.long}`} rows={1} aria-label={name} aria-invalid={wrong || undefined} data-wrong={wrong || undefined} placeholder={empty} value={text} onChange={(e) => filling.put(path, e.target.value)} onKeyDown={enter} />;
}

/** The place of the paper before there is one: drop a report on it. */
export function DropPaper({ capability, onKept }: { capability: string; onKept: (id: string) => void }) {
  const chooser = useRef<HTMLInputElement>(null), [over, setOver] = useState(false), bring = useBring(capability, onKept);
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); const file = e.dataTransfer.files[0]; if (file) bring.mutate(file); };
  return (
    <div className={styles.drop} data-over={over || undefined} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
      <p>{bring.isPending ? "Bringing it here" : "Drop a report here"}</p>
      <span>It stays on this computer.</span>
      <button type="button" className="button second" disabled={bring.isPending} onClick={() => chooser.current?.click()}>Choose a file</button>
      <input ref={chooser} type="file" accept={TAKES} hidden aria-label="Bring a file" onChange={(e) => { const file = e.target.files?.[0]; if (file) bring.mutate(file); }} />
      {bring.error && <span className="fault" role="alert"><Icon name="alert" />{bring.error.message}</span>}
    </div>
  );
}
