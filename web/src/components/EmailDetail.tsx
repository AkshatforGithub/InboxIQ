import { forwardRef, useEffect, useState } from "react";
import { type EmailDetail as Detail, senderAddress, senderName } from "../api";
import { CategoryMark } from "./CategoryMark";
import { MonitorControl } from "./MonitorControl";
import s from "./EmailDetail.module.css";

interface Props {
  email: Detail;
  dev: boolean;
  onDecide: (action: "approve" | "edit" | "reject", draft?: string) => void;
  onDraft: () => void;
}

const OUTCOME: Record<string, (dev: boolean) => string> = {
  approved: (dev) => (dev ? "Approved." : "Approved and saved to your Gmail drafts."),
  edited: (dev) => (dev ? "Edited and approved." : "Edited, then saved to your Gmail drafts."),
  sent: () => "Sent automatically.",
  sending: () => "Sending…",
  rejected: () => "Rejected. Nothing was saved.",
};

export const EmailDetail = forwardRef<HTMLTextAreaElement, Props>(function EmailDetail(
  { email, dev, onDecide, onDraft },
  draftRef,
) {
  const [draft, setDraft] = useState(email.draft);
  useEffect(() => setDraft(email.draft), [email.email_id, email.draft]);
  const pending = email.status === "pending";
  const changed = draft.trim() !== email.draft.trim();
  const when = new Date(email.received_at).toLocaleString([], {
    dateStyle: "medium",
    timeStyle: "short",
  });

  return (
    <article className={`${s.detail} fade-in`} key={email.email_id}>
      <header className={s.head}>
        <CategoryMark category={email.category} />
        <h1 className={s.subject}>{email.subject || "(no subject)"}</h1>
        <p className={s.meta}>
          <span className={s.from}>{senderName(email.sender)}</span>
          {senderName(email.sender) !== senderAddress(email.sender) && (
            <span className="muted"> &lt;{senderAddress(email.sender)}&gt;</span>
          )}
          <span className="mono muted"> · {when}</span>
        </p>
        {email.gmail_thread_id && <MonitorControl threadId={email.gmail_thread_id} mode={email.monitor} />}
      </header>

      <section className={s.original} aria-label="Original email">
        {email.body}
      </section>

      {["new", "error", "classifying"].includes(email.status) ? (
        <section className={s.reply}>
          {email.reason && <p className={`${s.reason} muted`}>{email.reason}</p>}
          {email.status === "error" && (
            <p className={s.errorNote}>
              The last attempt failed. You can try again.
              {email.error && <span className={`${s.errorDetail} mono`}>{email.error}</span>}
            </p>
          )}
          <div className={s.actions}>
            <button type="button" className="btn btn-primary" onClick={onDraft} disabled={email.status === "classifying"}>
              Draft a reply <kbd>d</kbd>
            </button>
          </div>
          <p className={`${s.hint} muted`}>The draft appears in Pending for you to review before anything is saved.</p>
        </section>
      ) : email.status === "drafting" ? (
        <p className={s.note}>Writing a draft…</p>
      ) : email.status === "skipped" ? (
        <p className={s.note}>
          No reply drafted. {email.reason && <span className="muted">{email.reason}</span>}
        </p>
      ) : pending ? (
        <section className={s.reply}>
          <label htmlFor="draft" className={s.label}>
            Your reply
          </label>
          <textarea
            id="draft"
            ref={draftRef}
            className={s.draft}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && e.currentTarget.blur()}
            spellCheck
          />
          <div className={s.actions}>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!draft.trim()}
              onClick={() => (changed ? onDecide("edit", draft) : onDecide("approve"))}
            >
              {changed ? "Save edited draft" : dev ? "Approve" : "Approve & save draft"}
              <kbd>a</kbd>
            </button>
            {changed && (
              <button type="button" className="btn btn-quiet" onClick={() => setDraft(email.draft)}>
                Revert
              </button>
            )}
            <span className={s.spacer} />
            <button type="button" className="btn btn-danger" onClick={() => onDecide("reject")}>
              Reject <kbd>r</kbd>
            </button>
          </div>
          <p className={`${s.hint} muted`}>
            Nothing is sent from here. Approving puts the reply in your Gmail drafts for you to send.
          </p>
        </section>
      ) : (
        <section className={s.reply}>
          <p className={s.note}>{OUTCOME[email.status]?.(dev) ?? email.status}</p>
          {email.final_draft && <div className={s.sentDraft}>{email.final_draft}</div>}
        </section>
      )}
    </article>
  );
});
