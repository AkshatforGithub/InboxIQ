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
import s from "./Inbox.module.css";

type Action = "approve" | "edit" | "reject";
interface Queued {
  id: string;
  action: Action;
  draft?: string;
  timer: number;
}

const UNDO_MS = 5000;
const TABS: Tab[] = ["pending", "sent", "history", "skipped"];
const EMPTY: Record<Tab, string> = {
  pending: "Nothing waiting on you.",
  sent: "Nothing has been sent automatically.",
  history: "No decisions yet.",
  skipped: "Nothing skipped.",
};

export function Inbox() {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const tab = (TABS.includes(params.get("tab") as Tab) ? params.get("tab") : "pending") as Tab;

  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const list = useQuery({
    queryKey: ["emails", tab],
    queryFn: () => api.emails(tab),
    refetchInterval: (q) => (q.state.data?.checking ? 2500 : 20000),
  });

  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastData | null>(null);
  const queued = useRef<Queued | null>(null);
  const draftRef = useRef<HTMLTextAreaElement>(null);

  const items = useMemo(
    () => (list.data?.items ?? []).filter((e) => !hidden.has(e.email_id)),
    [list.data, hidden],
  );
  const current = items.find((e) => e.email_id === selected) ?? items[0] ?? null;
  const currentId = current?.email_id ?? null;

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
        ? "Rejected."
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

  const check = useMutation({
    mutationFn: api.checkNow,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["emails"] }),
    onError: () => showToast("Couldn't check your inbox right now."),
  });

  // Keyboard: j/k move, e edits, a approves, r rejects. Ignored while typing.
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      const el = ev.target as HTMLElement;
      if (ev.metaKey || ev.ctrlKey || ev.altKey || el.closest("textarea, input, select")) return;
      const idx = items.findIndex((e) => e.email_id === currentId);
      if (ev.key === "j" || ev.key === "k") {
        const n = items[ev.key === "j" ? idx + 1 : idx - 1];
        if (n) {
          setSelected(n.email_id);
          document.querySelector(`[data-row="${CSS.escape(n.email_id)}"]`)?.scrollIntoView({ block: "nearest" });
        }
      } else if (tab === "pending" && detail.data?.status === "pending") {
        if (ev.key === "e") {
          ev.preventDefault();
          draftRef.current?.focus();
        } else if (ev.key === "a") {
          decide("approve");
        } else if (ev.key === "r") {
          decide("reject");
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
            setParams(t === "pending" ? {} : { tab: t });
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
            <span className="muted">
              {checking ? "Checking your inbox…" : me.data?.dev ? "Sample inbox" : "Checks every few minutes"}
            </span>
            <button
              type="button"
              className="btn btn-quiet"
              onClick={() => check.mutate()}
              disabled={checking || me.data?.needs_reconnect}
            >
              Check now
            </button>
          </div>
          {list.isPending ? null : (
            <EmailList items={items} selected={currentId} onSelect={setSelected} empty={EMPTY[tab]} />
          )}
        </aside>

        <main className={s.detailPane}>
          {detail.data && current ? (
            <EmailDetail ref={draftRef} email={detail.data} dev={!!me.data?.dev} onDecide={decide} />
          ) : (
            !list.isPending &&
            items.length === 0 && (
              <div className={s.blank}>
                <p className={s.blankTitle}>{EMPTY[tab]}</p>
                {tab === "pending" && (
                  <p className="muted">
                    New mail that needs a reply will appear here with a draft ready.
                  </p>
                )}
              </div>
            )
          )}
          {tab === "pending" && current && (
            <p className={`${s.keys} muted`}>
              <kbd>j</kbd> <kbd>k</kbd> move · <kbd>e</kbd> edit · <kbd>a</kbd> approve · <kbd>r</kbd> reject
            </p>
          )}
        </main>
      </div>

      <Toast toast={toast} />
    </div>
  );
}
