import s from "./Shortcuts.module.css";

export interface Shortcut {
  keys: string[];
  label: string;
}

/** Keyboard hints pinned to the bottom of the reading pane. */
export function Shortcuts({ items }: { items: Shortcut[] }) {
  return (
    <aside className={s.bar} aria-label="Keyboard shortcuts">
      <span className={s.title}>Shortcuts</span>
      <ul className={s.list}>
        {items.map((it) => (
          <li key={it.label} className={s.item}>
            <span className={s.keys}>
              {it.keys.map((k) => (
                <kbd key={k}>{k}</kbd>
              ))}
            </span>
            {it.label}
          </li>
        ))}
      </ul>
    </aside>
  );
}
