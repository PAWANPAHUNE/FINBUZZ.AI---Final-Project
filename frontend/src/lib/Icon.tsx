// Made from frontend/design/icons: 20 by 20, a line of 1.6, no fill. Draw a missing one by the same rule.

const DRAWN = {
  alert: <><path d="M10 3 2.8 16.2h14.4z"/><path d="M10 8v4M10 14.2v.1"/></>,
  approve: <><path d="M4 17V3.5"/><path d="M4 4.2h11l-2.4 3.4L15 11H4"/></>,
  ask: <><path d="M3 4.5h14v9H9.5L6 16.5v-3H3z"/><path d="M6.5 8h7M6.5 10.5H11"/></>,
  broken: <><path d="M2.5 10h3M8.5 10h3M14.5 10h3"/></>,
  check: <><path d="m4 10.5 4 4 8-9"/></>,
  clock: <><circle cx="10" cy="10" r="7.2"/><path d="M10 5.8V10l2.8 1.8"/></>,
  copy: <><path d="M7 7h9.5v9.5H7z"/><path d="M13 7V3.5H3.5V13H7"/></>,
  cross: <><path d="m5 5 10 10M15 5 5 15"/></>,
  day: <><path d="M2.5 15.5h15M5 12.5a5 5 0 0 1 10 0M10 4V2.5M4 6.5 3 5.5M16 6.5l1-1"/></>,
  down: <><path d="M10 4.5v11M5.5 11l4.5 4.5 4.5-4.5"/></>,
  download: <><path d="M10 3v9.5M6 9l4 4 4-4M3.5 16.5h13"/></>,
  files: <><path d="M5 2.5h6.5L15.5 6.5v11H5z"/><path d="M11.5 2.5v4h4M7.5 10.5h5M7.5 13.5h5"/></>,
  gym: <><path d="M6 10h8M4.5 6v8M2.5 8v4M15.5 6v8M17.5 8v4"/></>,
  improve: <><path d="M3 14.5 7.5 10l3 3L17 5.5"/><path d="M12.5 5.5H17V10"/></>,
  kept: <><path d="M4.5 9h11v8h-11z"/><path d="M7 9V6.5a3 3 0 0 1 6 0V9M10 12.2v1.8"/></>,
  guide: <><path d="M3 4.5 8 3l4 1.5L17 3v12.5L12 17l-4-1.5L3 17z"/><path d="M8 3v12.5M12 4.5V17"/></>,
  market: <><path d="M2.5 16h15M3 13l4-6 3 3.5L13.5 4 17 10"/><path d="M5 13.2h10"/></>,
  memory: <><path d="M4 3.5h10.5A1.5 1.5 0 0 1 16 5v12H5.5A1.5 1.5 0 0 1 4 15.5z"/><path d="M4 15.2c0-.9.7-1.4 1.5-1.4H16M7.5 7h5"/></>,
  more: <><path d="M4 6h12M4 10h12M4 14h12"/></>,
  new: <><path d="M10 4v12M4 10h12"/></>,
  open: <><path d="M5 7.5 10 13l5-5.5"/></>,
  portfolio: <><path d="M10 2.8a7.2 7.2 0 1 0 7.2 7.2H10z"/><path d="M12.6 2.5a7.2 7.2 0 0 1 4.9 4.9h-4.9z"/></>,
  practice: <><path d="M3 17V3M3 17h14"/><path d="m6 12 3-3.5 2.5 2L16 5.5" strokeDasharray="2.6 2.6"/></>,
  right: <><path d="M7.5 4.5 13 10l-5.5 5.5"/></>,
  search: <><circle cx="8.8" cy="8.8" r="5.3"/><path d="m13 13 4 4"/></>,
  services: <><path d="M3 4h6v5H3zM11 4h6v5h-6zM3 11h6v5H3zM11 11h6v5h-6z"/></>,
  settings: <><path d="M3 6h8M15 6h2M3 14h2M9 14h8"/><circle cx="13" cy="6" r="2"/><circle cx="7" cy="14" r="2"/></>,
  share: <><path d="M5.5 3v3M5.5 12v4M10 2.5V7M10 13.5v3M14.5 5v3M14.5 13v4"/><path d="M4 6h3v6H4zM8.5 7h3v6.5h-3zM13 8h3v5h-3z"/></>,
  stop: <><path d="M7 2.8h6L17.2 7v6L13 17.2H7L2.8 13V7z"/><path d="M7 10h6"/></>,
  strategy: <><circle cx="4.5" cy="15" r="2"/><circle cx="15.5" cy="5" r="2"/><path d="M6.5 15H11a2.5 2.5 0 0 0 0-5H9a2.5 2.5 0 0 1 0-5h4.5"/></>,
  table: <><path d="M3 4h14v12H3zM3 8h14M3 12h14M8.5 8v8"/></>,
  theme: <><circle cx="10" cy="10" r="7.2"/><path d="M10 2.8a7.2 7.2 0 0 1 0 14.4z" fill="currentColor"/></>,
  todo: <><circle cx="10" cy="10" r="4.2"/></>,
  up: <><path d="M10 15.5v-11M5.5 9 10 4.5 14.5 9"/></>,
  yours: <><path d="M10 3.2 16.8 10 10 16.8 3.2 10z" fill="currentColor"/></>,
};

export type IconName = keyof typeof DRAWN;

/** Stands beside a word. Without a word, give `label`: what it says to a screen reader. */
export function Icon({ name, label, className = "" }: { name: IconName; label?: string; className?: string }) {
  return (
    <svg
      className={`icon ${className}`.trim()} viewBox="0 0 20 20" fill="none" stroke="currentColor"
      strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"
      {...(label ? { role: "img", "aria-label": label } : { "aria-hidden": true })}
    >
      {DRAWN[name]}
    </svg>
  );
}
