import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useRef, useState } from "react";
import { api } from "../api/client";
import type { Field } from "../api/types";
import { Icon } from "../lib/Icon";
import { Fold, type Naming } from "./Box";
import styles from "./capability.module.css";
import { useFilling } from "./form";

/** A file from the store, or a new one, which is added first and then chosen. */
export function FileBox({ field, naming }: { field: Field; naming: Naming }) {
  const { typed, put, files, addFile } = useFilling();
  const queries = useQueryClient();
  const id = useId();
  const picked = useRef<HTMLInputElement>(null);
  const [password, setPassword] = useState("");
  const [open, setOpen] = useState(false);
  const now = typed[field.path] ?? "";
  const add = useMutation({
    mutationFn: (file: File) => api.upload(file, { password, modelMayRead: open }),
    onSuccess: (kept) => {
      addFile({ id: kept.id, name: kept.name });
      put(field.path, kept.id);
      setPassword("");
      // The permission was given for this file, not for the next one.
      setOpen(false);
      if (picked.current) picked.current.value = "";
      void queries.invalidateQueries({ queryKey: ["files"] });
    },
  });
  const send = () => {
    const file = picked.current?.files?.[0];
    if (file) add.mutate(file);
  };
  return (
    <div className="stack">
      <span className="select">
        <select className="input" value={now} onChange={(e) => put(field.path, e.target.value)} {...naming}>
          <option value="">{files.length ? "Choose a file" : "You have no files yet"}</option>
          {files.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
          {now && !files.some((f) => f.id === now) && <option value={now}>{now}</option>}
        </select>
        <Icon name="open" />
      </span>
      <Fold title="Add a file" open={files.length === 0 && field.must}>
        <div className={`stack ${styles.group}`}>
          <div className={styles.fields}>
            <div className="field"><label htmlFor={`${id}-file`}>New file</label><input id={`${id}-file`} type="file" ref={picked} aria-describedby={`${id}-help`} /><span className="help" id={`${id}-help`}>CSV, XLSX, PDF, PNG, JPEG, HTML or text, up to 50 MB</span></div>
            <div className="field"><label htmlFor={`${id}-password`}>Its password, if it has one</label><input id={`${id}-password`} className="input" type="password" autoComplete="off" maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} /></div>
          </div>
          <label className="tick"><input type="checkbox" checked={open} onChange={(e) => setOpen(e.target.checked)} /> Groq or Claude may read this file. Without this it never leaves your computer.</label>
          {add.error && <span className="fault" role="alert"><Icon name="alert" />{add.error.message}.</span>}
          <div className="row"><button type="button" className="button second" disabled={add.isPending} onClick={send}>{add.isPending ? "Adding" : "Add it"}</button><span role="status" className="small">{add.isSuccess && `${add.data.name} is added and chosen.`}</span></div>
        </div>
      </Fold>
    </div>
  );
}
