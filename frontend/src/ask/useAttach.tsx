import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useRef, useState, type ReactNode } from "react";
import { api } from "../api/client";
import { Icon } from "../lib/Icon";
import styles from "../run/run.module.css";

const SHOWN = 20;

/** Files for a question or a task: those that are kept already, and a new one. `collect` keeps the
 *  new one first, because a task can only name files that are there, and gives every id. */
export function useAttach(start: string[] = []): { boxes: ReactNode; collect: () => Promise<string[]>; any: boolean } {
  const queries = useQueryClient();
  const id = useId();
  const files = useQuery({ queryKey: ["files"], queryFn: api.files });
  const [chosen, setChosen] = useState(start);
  const [added, setAdded] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const box = useRef<HTMLInputElement>(null), password = useRef<HTMLInputElement>(null), may = useRef<HTMLInputElement>(null);
  // A file that was deleted since cannot go along again.
  const ticked = files.data ? chosen.filter((c) => files.data.some((f) => f.id === c)) : chosen;
  const own = files.data?.filter((f) => f.run_id === null || ticked.includes(f.id)).slice(0, SHOWN) ?? [];

  const collect = async () => {
    if (!file) return ticked;
    const kept = await api.upload(file, { password: password.current?.value ?? "", modelMayRead: may.current?.checked ?? false });
    const all = [...ticked, kept.id];
    // It is kept now, also when the task is refused. It is ticked, so that it is not kept twice.
    await queries.invalidateQueries({ queryKey: ["files"] });
    setChosen(all);
    setAdded(kept.name);
    setFile(null);
    if (box.current) box.current.value = "";
    return all;
  };
  const boxes = (
    <details className="fold" open={start.length > 0 || undefined}>
      <summary>Files{ticked.length > 0 && `, ${ticked.length} chosen`}{file && ", one new"}<Icon name="open" /></summary>
      <div className="form">
        {added && <p className="small" role="status">{added} is kept under Files and chosen below.</p>}
        {own.length > 0 && (
          <fieldset className={styles.choices}><legend className="small quiet">Files that you added before</legend>
            {own.map((f) => (
              <label className={styles.choice} key={f.id}>
                <input type="checkbox" checked={ticked.includes(f.id)} onChange={(e) => setChosen(e.target.checked ? [...ticked, f.id] : ticked.filter((t) => t !== f.id))} />
                <span>{f.name}<small>{f.privacy === "model" ? "Groq and Claude may read it" : "Only this computer reads it"}</small></span>
              </label>
            ))}
          </fieldset>
        )}
        <div className="two">
          <div className="field">
            <label htmlFor={`${id}-file`}>Add a file</label>
            <input ref={box} id={`${id}-file`} type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} aria-describedby={`${id}-help`} />
            <span className="help" id={`${id}-help`}>CSV, XLSX, PDF, PNG, JPEG, HTML or text, up to 50 MB. It is kept under Files when you start.</span>
          </div>
          {file && (
            <div className="field">
              <label htmlFor={`${id}-password`}>Its password, if it is locked</label>
              <input ref={password} id={`${id}-password`} type="password" className="input" maxLength={128} autoComplete="off" />
            </div>
          )}
        </div>
        {file && <label className="tick"><input ref={may} type="checkbox" /> <span>Groq or Claude may read this file. Without this they get placeholders, and Finbuzz fills in the figures on this computer.</span></label>}
      </div>
    </details>
  );
  return { boxes, collect, any: ticked.length > 0 || !!file };
}
