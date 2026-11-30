import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api, type SettingsData } from "../api";
import { Header } from "../components/Header";
import { Toggle } from "../components/Toggle";
import { CategoryMark } from "../components/CategoryMark";
import s from "./Settings.module.css";

const CATEGORY_NOTES: Record<string, string> = {
  support: "Customers with a problem or a question.",
  lead: "Prospects asking about pricing or working together.",
  invoice:
    "Bills and payment reminders. Off by default: an automatic reply here can read like a payment confirmation.",
};

export function Settings() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const [confirming, setConfirming] = useState(false);

  const save = useMutation({
    mutationFn: (patch: Partial<SettingsData>) => api.saveSettings(patch),
    onSuccess: (data) => qc.setQueryData(["settings"], data),
  });

  if (!me.data || !settings.data) return <Header />;
  const st = settings.data;
  const u = me.data;

  const toggleCategory = (c: string, on: boolean) => {
    const next = on ? [...st.auto_reply_categories, c] : st.auto_reply_categories.filter((x) => x !== c);
    save.mutate({ auto_reply_categories: next });
  };

  const signOut = async () => {
    await api.logout();
    qc.clear();
    navigate("/", { replace: true });
  };

  return (
    <div className={s.page}>
      <Header email={u.email} />
      <main className={s.main}>
        <h1 className={s.title}>Settings</h1>

        <section className={s.section}>
          <h2>Connected inbox</h2>
          <div className={s.row}>
            <div>
              <p className={s.value}>{u.dev ? "Sample inbox (emails.json)" : u.email}</p>
              <p className="muted">
                {u.dev
                  ? "Local development user. Nothing touches Gmail."
                  : u.needs_reconnect
                    ? "Access has expired. Reconnect to keep checking new mail."
                    : "Connected. InboxIQ reads unread mail from the last two days and saves drafts here."}
              </p>
            </div>
            {!u.dev && (
              <a className={u.needs_reconnect ? "btn btn-primary" : "btn"} href="/auth/google/login">
                Reconnect
              </a>
            )}
          </div>
        </section>

        <section className={s.section}>
          <h2>Checking for new mail</h2>
          <div className={s.row}>
            <div>
              <p className={s.value}>Check my inbox every {st.poll_minutes} minutes</p>
              <p className="muted">When this is off, mail is only checked when you press “Check now”.</p>
            </div>
            <Toggle
              label="Check automatically"
              checked={st.poll_enabled}
              onChange={(v) => save.mutate({ poll_enabled: v })}
            />
          </div>
        </section>

        <section className={s.section}>
          <h2>Auto-reply</h2>
          <p className={s.lede}>
            For the categories you choose, InboxIQ sends its draft straight away from your address,
            without waiting for you. Everything else still waits in Pending.
          </p>

          <div className={s.row}>
            <p className={s.value}>{st.auto_reply_enabled ? "Auto-reply is on" : "Auto-reply is off"}</p>
            <Toggle
              label="Auto-reply"
              checked={st.auto_reply_enabled}
              disabled={u.needs_reconnect}
              onChange={(v) => (v ? setConfirming(true) : save.mutate({ auto_reply_enabled: false }))}
            />
          </div>

          {confirming && !st.auto_reply_enabled && (
            <div className={`${s.confirm} fade-in`}>
              <p>
                Replies to{" "}
                <strong>{st.auto_reply_categories.length ? st.auto_reply_categories.join(", ") : "no categories yet"}</strong>{" "}
                emails will be sent as <strong>{u.email}</strong> without review. You can turn this off at any
                time; anything already sent stays sent.
              </p>
              <div className={s.confirmActions}>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={!st.auto_reply_categories.length}
                  onClick={() => {
                    save.mutate({ auto_reply_enabled: true });
                    setConfirming(false);
                  }}
                >
                  Turn on auto-reply
                </button>
                <button type="button" className="btn btn-quiet" onClick={() => setConfirming(false)}>
                  Cancel
                </button>
              </div>
            </div>
          )}

          <fieldset className={s.categories}>
            <legend className={s.legend}>Send automatically for</legend>
            {st.available_categories.map((c) => (
              <label key={c} className={s.category}>
                <input
                  type="checkbox"
                  checked={st.auto_reply_categories.includes(c)}
                  onChange={(e) => toggleCategory(c, e.target.checked)}
                />
                <span>
                  <CategoryMark category={c} />
                  <span className={`${s.note} muted`}>{CATEGORY_NOTES[c]}</span>
                </span>
              </label>
            ))}
          </fieldset>
        </section>

        <section className={s.section}>
          <h2>About the beta</h2>
          <p className="muted">
            InboxIQ is in a private beta for up to 100 people. Until Google finishes reviewing the app,
            sign-in shows a “hasn't verified this app” screen. Email content is processed by the
            drafting model to write replies and is not used for anything else.
          </p>
        </section>

        <section className={s.section}>
          <button type="button" className="btn" onClick={signOut}>
            Sign out
          </button>
        </section>

        {save.isError && <p className={s.error}>Couldn't save that change. Please try again.</p>}
      </main>
    </div>
  );
}
