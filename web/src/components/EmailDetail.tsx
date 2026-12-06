import { forwardRef, useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ApiError, api, type EmailDetail as Detail, senderAddress, senderName } from "../api";
import { CategoryMark } from "./CategoryMark";
import { Spinner } from "./Loader";
import { MonitorControl } from "./MonitorControl";
import s from "./EmailDetail.module.css";

interface Props {
  email: Detail;
  dev: boolean;
  onDecide: (action: "approve" | "edit" | "reject", draft?: string) => void;
  onDraft: () => void;
  asking: boolean;
  onAsking: (open: boolean) => void;
}

const COOLDOWN_S = 15;
// Shared across emails: the server limits rewrites per user, not per email.
let cooldownUntil = 0;

function useCooldown() {
  const [left, setLeft] = useState(() => Math.max(0, Math.ceil((cooldownUntil - Date.now()) / 1000)));
  useEffect(() => {
    if (left <= 0) return;
    const t = window.setTimeout(() => setLeft(Math.max(0, Math.ceil((cooldownUntil - Date.now()) / 1000))), 500);
    return () => window.clearTimeout(t);
  }, [left]);
  const start = (seconds: number) => {
    cooldownUntil = Date.now() + seconds * 1000;
    setLeft(seconds);
  };
  return [left, start] as const;
}

function reviseError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 429) return "You're asking a little fast. Wait a few seconds and try again.";
    if (err.detail === "revision_limit") return "This draft has been rewritten 5 times. Edit it by hand, or discard it.";
    if (err.status === 409) return "This draft is no longer pending.";
  }
  return "The model couldn't rewrite the draft just now. Your draft is unchanged; try again shortly.";
}

const OUTCOME: Record<string, (dev: boolean) => string> = {
  approved: (dev) => (dev ? "Approved." : "Approved and saved to your Gmail drafts."),
  edited: (dev) => (dev ? "Edited and approved." : "Edited, then saved to your Gmail drafts."),
  sent: () => "Sent automatically.",
  sending: () => "Sending…",
  rejected: () => "Discarded. Nothing was saved.",
};

export const EmailDetail = forwardRef<HTMLTextAreaElement, Props>(function EmailDetail(
  { email, dev, onDecide, onDraft, asking, onAsking },
  draftRef,
) {
  const qc = useQueryClient();
  const [draft, setDraft] = useState(email.draft);
  useEffect(() => setDraft(email.draft), [email.email_id, email.draft]);
  const [instruction, setInstruction] = useState("");
  const [cooldown, startCooldown] = useCooldown();
  const askRef = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (asking) askRef.current?.focus();
  }, [asking]);

  const revise = useMutation({
    mutationFn: () => api.revise(email.email_id, instruction.trim(), draft !== email.draft ? draft : undefined),
    onSuccess: async () => {
      startCooldown(COOLDOWN_S);
      setInstruction("");
      onAsking(false);
      await qc.invalidateQueries({ queryKey: ["email", email.email_id] });
      qc.invalidateQueries({ queryKey: ["emails"] });
    },
    onError: (err) => startCooldown(err instanceof ApiError && err.retryAfter ? err.retryAfter : 3),
  });
  // Clear stale errors when moving to another email.
  const { reset } = revise;
  useEffect(() => reset(), [email.email_id, reset]);
  const canRevise = !!instruction.trim() && !revise.isPending && cooldown === 0;
  const submitRevise = () => canRevise && revise.mutate();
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
            readOnly={revise.isPending}
            aria-busy={revise.isPending}
          />
          {asking && (
            <div className={s.ask}>
              <label htmlFor="ask" className={s.label}>
                What should change?
              </label>
              <textarea
                id="ask"
                ref={askRef}
                className={s.askInput}
                value={instruction}
                maxLength={1000}
                placeholder="e.g. Make it shorter and more formal, and mention we reply within 24 hours."
                onChange={(e) => setInstruction(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                    e.preventDefault();
                    submitRevise();
                  } else if (e.key === "Escape" && !revise.isPending) {
                    onAsking(false);
                  }
                }}
                disabled={revise.isPending}
              />
              <div className={s.actions}>
                <button type="button" className="btn btn-primary" onClick={submitRevise} disabled={!canRevise}>
                  {revise.isPending ? (
                    <>
                      <Spinner /> Rewriting…
                    </>
                  ) : cooldown > 0 ? (
                    `Wait ${cooldown}s`
                  ) : (
                    <>
                      Rewrite draft <kbd>⌘↵</kbd>
                    </>
                  )}
                </button>
                <button
                  type="button"
                  className="btn btn-quiet"
                  onClick={() => onAsking(false)}
                  disabled={revise.isPending}
                >
                  Cancel
                </button>
              </div>
              {revise.isError && <p className={s.errorNote}>{reviseError(revise.error)}</p>}
            </div>
          )}
          <div className={s.actions}>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!draft.trim() || revise.isPending}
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
            {!asking && (
              <button type="button" className="btn" onClick={() => onAsking(true)}>
                Ask for changes <kbd>r</kbd>
              </button>
            )}
            <button
              type="button"
              className="btn btn-quiet btn-danger"
              onClick={() => onDecide("reject")}
              disabled={revise.isPending}
            >
              Discard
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
