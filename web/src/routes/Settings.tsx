import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api, type MonitorMode, type SettingsData } from "../api";
import { Header } from "../components/Header";
import { Toggle } from "../components/Toggle";
import s from "./Settings.module.css";

export function Settings() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const monitors = useQuery({ queryKey: ["monitors"], queryFn: api.monitors });
  const onMonitors = (data: { items: unknown }) => {
    qc.setQueryData(["monitors"], data);
    qc.invalidateQueries({ queryKey: ["emails"] });
  };
  const setMode = useMutation({
    mutationFn: ({ id, mode }: { id: string; mode: MonitorMode }) => api.setMonitor(id, mode),
    onSuccess: onMonitors,
  });
  const removeMon = useMutation({ mutationFn: (id: string) => api.removeMonitor(id), onSuccess: onMonitors });

  const save = useMutation({
    mutationFn: (patch: Partial<SettingsData>) => api.saveSettings(patch),
    onSuccess: (data) => qc.setQueryData(["settings"], data),
  });

  if (!me.data || !settings.data) return <Header />;
  const st = settings.data;
  const u = me.data;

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
                    : `Connected. InboxIQ lists the last ${st.inbox_days} days of mail (up to ${st.inbox_max}) and saves drafts here.`}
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
          <h2>Monitored conversations</h2>
          <p className={s.lede}>
            New mail in these conversations is handled for you. Open any email and choose “Monitor this
            conversation” to add one.
          </p>
          {monitors.data && monitors.data.items.length === 0 && (
            <p className={`${s.empty} muted`}>You aren't monitoring any conversations.</p>
          )}
          {monitors.data && monitors.data.items.length > 0 && (
            <ul className={s.monitors}>
              {monitors.data.items.map((m) => (
                <li key={m.gmail_thread_id} className={s.monitor}>
                  <span className={s.monitorSubject}>{m.subject || "(no subject)"}</span>
                  <select
                    className={s.select}
                    aria-label={`What happens for “${m.subject}”`}
                    value={m.mode}
                    onChange={(e) => setMode.mutate({ id: m.gmail_thread_id, mode: e.target.value as MonitorMode })}
                  >
                    <option value="draft">Draft for approval</option>
                    <option value="send">Send automatically</option>
                  </select>
                  <button type="button" className="btn btn-quiet" onClick={() => removeMon.mutate(m.gmail_thread_id)}>
                    Stop
                  </button>
                </li>
              ))}
            </ul>
          )}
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

        {(save.isError || setMode.isError || removeMon.isError) && <p className={s.error}>Couldn't save that change. Please try again.</p>}
      </main>
    </div>
  );
}
