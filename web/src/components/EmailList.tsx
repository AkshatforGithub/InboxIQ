import { type EmailItem, senderName, shortTime } from "../api";
import { CategoryMark } from "./CategoryMark";
import s from "./EmailList.module.css";

interface Props {
  items: EmailItem[];
  selected: string | null;
  onSelect: (id: string) => void;
  empty: string;
}

export function EmailList({ items, selected, onSelect, empty }: Props) {
  if (items.length === 0) {
    return <p className={`${s.empty} muted`}>{empty}</p>;
  }
  return (
    <ul className={s.list} role="listbox" aria-label="Emails">
      {items.map((e) => (
        <li key={e.email_id}>
          <button
            type="button"
            role="option"
            aria-selected={selected === e.email_id}
            className={s.row}
            onClick={() => onSelect(e.email_id)}
            data-row={e.email_id}
          >
            <span className={s.top}>
              <span className={s.sender}>{senderName(e.sender)}</span>
              <span className="mono muted">{shortTime(e.created_at)}</span>
            </span>
            <span className={s.subject}>{e.subject || "(no subject)"}</span>
            <CategoryMark category={e.category} />
          </button>
        </li>
      ))}
    </ul>
  );
}
