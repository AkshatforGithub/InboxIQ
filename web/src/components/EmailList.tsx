import { type EmailItem, senderName, shortTime } from "../api";
import { CategoryMark } from "./CategoryMark";
import s from "./EmailList.module.css";

interface Props {
  items: EmailItem[];
  selected: string | null;
  onSelect: (id: string) => void;
  empty: string;
  /** Inbox view: rows get a checkbox for picking emails to draft. */
  checked?: Set<string>;
  onCheck?: (id: string, on: boolean) => void;
}

const STATUS_NOTE: Record<string, string> = {
  classifying: "sorting…",
  drafting: "writing draft…",
  error: "failed, try again",
};

export function EmailList({ items, selected, onSelect, empty, checked, onCheck }: Props) {
  if (items.length === 0) {
    return <p className={`${s.empty} muted`}>{empty}</p>;
  }
  return (
    <ul className={s.list} aria-label="Emails">
      {items.map((e) => (
        <li key={e.email_id} className={s.item} data-selected={selected === e.email_id}>
          {onCheck && (
            <input
              type="checkbox"
              className={s.check}
              aria-label={`Select “${e.subject || "no subject"}”`}
              checked={checked?.has(e.email_id) ?? false}
              disabled={e.status === "classifying"}
              onChange={(ev) => onCheck(e.email_id, ev.target.checked)}
            />
          )}
          <button
            type="button"
            aria-current={selected === e.email_id}
            className={s.row}
            data-unread={e.unread}
            data-checkable={!!onCheck}
            onClick={() => onSelect(e.email_id)}
            data-row={e.email_id}
          >
            <span className={s.top}>
              <span className={s.sender}>
                {e.unread && <span className={s.unreadDot} aria-label="unread" />}
                {senderName(e.sender)}
              </span>
              <span className="mono muted">{shortTime(e.received_at)}</span>
            </span>
            <span className={s.subject}>{e.subject || "(no subject)"}</span>
            {e.snippet && <span className={`${s.snippet} muted`}>{e.snippet}</span>}
            <span className={s.marks}>
              <CategoryMark category={e.category} />
              {e.monitor && <span className={s.monitored}>monitored</span>}
              {STATUS_NOTE[e.status] && <span className={s.note}>{STATUS_NOTE[e.status]}</span>}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
