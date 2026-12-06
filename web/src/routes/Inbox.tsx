import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { ApiError, api, type Tab } from "../api";
import { Header } from "../components/Header";
import { Tabs } from "../components/Tabs";
import { EmailList } from "../components/EmailList";
import { EmailDetail } from "../components/EmailDetail";
import { Banner } from "../components/Banner";
import { Toast, type ToastData } from "../components/Toast";
import { Shortcuts } from "../components/Shortcuts";
import s from "./Inbox.module.css";

type Action = "approve" | "edit" | "reject";
interface Queued {
  id: string;
  action: Action;
  draft?: string;
  timer: number;
}

const UNDO_MS = 5000;
const TABS: Tab[] = ["inbox", "pending", "sent", "history"];
const EMPTY: Record<Tab, string> = {
  inbox: "No mail from the last week yet.",
  pending: "Nothing waiting on you.",
  sent: "Nothing has been sent automatically.",
  history: "No decisions yet.",
};
const DRAFTABLE = ["new", "error"];

export function Inbox() {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const tab = (TABS.includes(params.get("tab") as Tab) ? params.get("tab") : "inbox") as Tab;

  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const list = useQuery({
    queryKey: ["emails", tab],
    queryFn: () => api.emails(tab),
    refetchInterval: (q) => (q.state.data?.busy ? 2500 : 20000),
  });

  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastData | null>(null);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [asking, setAsking] = useState(false);
  const queued = useRef<Queued | null>(null);
  const draftRef = useRef<HTMLTextAreaElement>(null);

  const items = useMemo(
    () => (list.data?.items ?? []).filter((e) => !hidden.has(e.email_id)),
    [list.data, hidden],
  );
  const current = items.find((e) => e.email_id === selected) ?? items[0] ?? null;
  const currentId = current?.email_id ?? null;
  useEffect(() => setAsking(false), [currentId]);

  const detail = useQuery({
    queryKey: ["email", currentId],
    queryFn: () => api.email(currentId!),
    enabled: !!currentId,
  });

  const showToast = (text: string, onUndo?: () => void) => setToast({ id: Date.now(), text, onUndo });

  const commit = useCallback(
    async (q: Queued) => {
      try {
        await api.decide(q.id, q.action, q.draft);
      } catch (err) {
        setHidden((h) => {
          const n = new Set(h);
          n.delete(q.id);
          return n;
        });
        const msg =
          err instanceof ApiError && err.detail === "needs_reconnect"
            ? "Gmail access expired. Reconnect in Settings, then try again."
            : "That didn't go through. The email is back in Pending.";
        showToast(msg);
      } finally {
        qc.invalidateQueries({ queryKey: ["emails"] });
        qc.invalidateQueries({ queryKey: ["email", q.id] });
      }
    },
    [qc],
  );

  const flush = useCallback(() => {
    const q = queued.current;
    if (!q) return;
    window.clearTimeout(q.timer);
    queued.current = null;
    void commit(q);
  }, [commit]);

  // Never lose a queued decision when leaving the page.
  useEffect(() => flush, [flush]);

  const decide = (action: Action, draft?: string) => {
    if (!current) return;
    flush();
    const id = current.email_id;
    const idx = items.findIndex((e) => e.email_id === id);
    const next = items[idx + 1] ?? items[idx - 1] ?? null;
    setHidden((h) => new Set(h).add(id));
    setSelected(next?.email_id ?? null);

    const q: Queued = { id, action, draft, timer: 0 };
    q.timer = window.setTimeout(() => {
      queued.current = null;
      setToast(null);
      void commit(q);
    }, UNDO_MS);
    queued.current = q;

    const dev = me.data?.dev;
    const text =
      action === "reject"
        ? "Discarded."
        : dev
          ? "Approved."
          : action === "edit"
            ? "Edited draft will be saved to Gmail."
            : "Draft will be saved to Gmail.";
    showToast(text, () => {
      window.clearTimeout(q.timer);
      queued.current = null;
      setHidden((h) => {
        const n = new Set(h);
        n.delete(id);
        return n;
      });
      setSelected(id);
      setToast(null);
    });
  };

  useEffect(() => {
    if (!toast || toast.onUndo) return;
    const t = window.setTimeout(() => setToast(null), 4000);
    return () => window.clearTimeout(t);
  }, [toast]);

  const draft = useMutation({
    mutationFn: (ids: string[]) => api.draft(ids),
    onSuccess: ({ drafting }) => {
      setChecked(new Set());
      qc.invalidateQueries({ queryKey: ["emails"] });
      qc.invalidateQueries({ queryKey: ["email"] });
      showToast(
        drafting.length === 0
          ? "Those emails already have drafts."
          : `Writing ${drafting.length === 1 ? "a draft" : `${drafting.length} drafts`}. ${drafting.length === 1 ? "It" : "They"}'ll appear in Pending.`,
      );
    },
    onError: (err) =>
      showToast(
        err instanceof ApiError && err.detail === "needs_reconnect"
          ? "Gmail access expired. Reconnect in Settings first."
          : "Couldn't start drafting. Please try again.",
      ),
  });

  const draftable = items.filter((e) => DRAFTABLE.includes(e.status));
  const toggle = (id: string, on: boolean) =>
    setChecked((c) => {
      const n = new Set(c);
      if (on) n.add(id);
      else n.delete(id);
      return n;
    });
  const allChecked = draftable.length > 0 && draftable.every((e) => checked.has(e.email_id));

  const check = useMutation({
    mutationFn: api.checkNow,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["emails"] }),
    onError: () => showToast("Couldn't check your inbox right now."),
  });

  // Keyboard: ↑/↓ move, s selects, d drafts; in Pending e edits, a approves, r asks for changes.
  // Ignored while typing (text fields), but not when a checkbox has focus.
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      const el = ev.target as HTMLElement;
      const typing = el.closest("textarea, select, [contenteditable]") ||
        (el instanceof HTMLInputElement && !["checkbox", "radio"].includes(el.type));
      if (ev.metaKey || ev.ctrlKey || ev.altKey || typing) return;
      const key = ev.key.length === 1 ? ev.key.toLowerCase() : ev.key;
      const idx = items.findIndex((e) => e.email_id === currentId);
      if (key === "ArrowDown" || key === "ArrowUp") {
        ev.preventDefault(); // don't scroll the page
        const n = items[key === "ArrowDown" ? idx + 1 : idx - 1];
        if (n) {
          setSelected(n.email_id);
          document.querySelector(`[data-row="${CSS.escape(n.email_id)}"]`)?.scrollIntoView({ block: "nearest" });
        }
      } else if (tab === "inbox" && current) {
        if (key === "s" && DRAFTABLE.includes(current.status)) {
          toggle(current.email_id, !checked.has(current.email_id));
        } else if (key === "d" && DRAFTABLE.includes(current.status)) {
          draft.mutate([current.email_id]);
        }
      } else if (tab === "pending" && detail.data?.status === "pending") {
        if (key === "e") {
          ev.preventDefault();
          draftRef.current?.focus();
        } else if (key === "a") {
          decide("approve");
        } else if (key === "r") {
          ev.preventDefault(); // don't type "r" into the box that opens
          setAsking(true);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const checking = list.data?.checking || check.isPending;

  return (
    <div className={s.page}>
      <Header email={me.data?.email}>
        <Tabs
          value={tab}
          counts={list.data?.counts}
          onChange={(t) => {
            flush();
            setSelected(null);
            setChecked(new Set());
            setParams(t === "inbox" ? {} : { tab: t });
          }}
        />
      </Header>

      {me.data?.needs_reconnect && (
        <Banner>
          Gmail access has expired, so new mail isn't being checked.
          <a href="/auth/google/login">Reconnect Gmail</a>
        </Banner>
      )}

      <div className={s.panes}>
        <aside className={s.listPane}>
          <div className={s.listBar}>
            {tab === "inbox" && draftable.length > 0 && (
              <input
                type="checkbox"
                className={s.selectAll}
                aria-label="Select all"
                checked={allChecked}
                onChange={(e) => setChecked(e.target.checked ? new Set(draftable.map((x) => x.email_id)) : new Set())}
              />
            )}
            {tab === "inbox" && checked.size > 0 ? (
              <>
                <span>{checked.size} selected</span>
                <span className={s.barSpacer} />
                <button type="button" className="btn btn-quiet" onClick={() => setChecked(new Set())}>
                  Clear
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => draft.mutate([...checked])}
                  disabled={draft.isPending}
                >
                  Draft {checked.size === 1 ? "reply" : `${checked.size} replies`}
                </button>
              </>
            ) : (
              <>
                <span className="muted">
                  {checking ? "Checking your inbox…" : me.data?.dev ? "Sample inbox" : "Last 7 days, read and unread"}
                </span>
                <span className={s.barSpacer} />
                <button
                  type="button"
                  className="btn btn-quiet"
                  onClick={() => check.mutate()}
                  disabled={checking || me.data?.needs_reconnect}
                >
                  Check now
                </button>
              </>
            )}
          </div>
          {list.isPending ? null : (
            <EmailList
              items={items}
              selected={currentId}
              onSelect={setSelected}
              empty={EMPTY[tab]}
              checked={tab === "inbox" ? checked : undefined}
              onCheck={tab === "inbox" ? toggle : undefined}
            />
          )}
        </aside>

        <main className={s.detailPane}>
          {current && detail.isError ? (
            <div className={s.blank}>
              <p className={s.blankTitle}>This email couldn't be opened.</p>
              <p className="muted">
                The server didn't respond in time. Try again in a moment.{" "}
                <button type="button" className="btn btn-quiet" onClick={() => detail.refetch()}>
                  Retry
                </button>
              </p>
            </div>
          ) : current && detail.isPending ? (
            <div className={s.blank}>
              <p className="muted">Opening…</p>
            </div>
          ) : detail.data && current ? (
            <EmailDetail
              ref={draftRef}
              email={detail.data}
              dev={!!me.data?.dev}
              onDecide={decide}
              onDraft={() => currentId && draft.mutate([currentId])}
              asking={asking}
              onAsking={setAsking}
            />
          ) : (
            !list.isPending &&
            items.length === 0 && (
              <div className={s.blank}>
                <p className={s.blankTitle}>{EMPTY[tab]}</p>
                {tab === "pending" && (
                  <p className="muted">Pick emails in the Inbox and choose “Draft reply” to start.</p>
                )}
                {tab === "inbox" && (
                  <p className="muted">Press “Check now” to load mail from the last 7 days.</p>
                )}
              </div>
            )
          )}
          {current && (
            <Shortcuts
              items={[
                { keys: ["↑", "↓"], label: "Previous / next" },
                ...(tab === "inbox" && DRAFTABLE.includes(current.status)
                  ? [
                      { keys: ["S"], label: checked.has(current.email_id) ? "Unselect" : "Select" },
                      { keys: ["D"], label: "Draft a reply" },
                    ]
                  : []),
                ...(tab === "pending" && detail.data?.status === "pending"
                  ? [
                      { keys: ["E"], label: "Edit draft" },
                      { keys: ["A"], label: "Approve" },
                      { keys: ["R"], label: "Ask for changes" },
                    ]
                  : []),
              ]}
            />
          )}
        </main>
      </div>

      <Toast toast={toast} />
    </div>
  );
}
