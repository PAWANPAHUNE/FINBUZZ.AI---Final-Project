import { useEffect, useState } from "react";
import { Icon } from "../lib/Icon";
import styles from "./capability.module.css";

const SAID_MS = 2000;

/** Puts a text on the clipboard and says whether that worked. */
export function Copy({ text, what }: { text: () => string; what: string }) {
  const [said, setSaid] = useState<"" | "Copied" | "The browser did not allow it">("");
  useEffect(() => {
    if (!said) return;
    const later = setTimeout(() => setSaid(""), SAID_MS);
    return () => clearTimeout(later);
  }, [said]);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text());
      setSaid("Copied");
    } catch {
      setSaid("The browser did not allow it");
    }
  };
  return (
    <button type="button" className={`button bare small ${styles.copy}`} onClick={() => void copy()}>
      <Icon name={said === "Copied" ? "check" : "copy"} /><span aria-live="polite">{said || what}</span>
    </button>
  );
}
