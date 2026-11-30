import type { Tab } from "../api";
import s from "./Tabs.module.css";

const LABELS: Record<Tab, string> = {
  pending: "Pending",
  sent: "Sent",
  history: "History",
  skipped: "Skipped",
};

interface Props {
  value: Tab;
  counts?: Record<Tab, number>;
  onChange: (t: Tab) => void;
}

export function Tabs({ value, counts, onChange }: Props) {
  return (
    <div className={s.tabs} role="tablist">
      {(Object.keys(LABELS) as Tab[]).map((t) => (
        <button
          key={t}
          role="tab"
          aria-selected={value === t}
          className={s.tab}
          onClick={() => onChange(t)}
        >
          {LABELS[t]}
          {counts && counts[t] > 0 && <span className="mono">{counts[t]}</span>}
        </button>
      ))}
    </div>
  );
}
