import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Navigate, useSearchParams } from "react-router-dom";
import { api, waitForServer } from "../api";
import { Spinner } from "../components/Loader";
import s from "./SignIn.module.css";

const ERRORS: Record<string, string> = {
  access_denied: "Sign-in was cancelled.",
  scopes: "InboxIQ needs permission to read your inbox and create drafts. Please tick both boxes on Google's screen.",
  state: "That sign-in link expired. Please try again.",
};

function GoogleMark() {
  return (
    <svg width="17" height="17" viewBox="0 0 48 48" aria-hidden>
      <path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.8 2.4 30.3 0 24 0 14.6 0 6.6 5.4 2.6 13.2l7.9 6.1C12.4 13.7 17.7 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.1 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.4c-.5 2.9-2.2 5.3-4.6 6.9l7.3 5.7c4.3-4 7-9.8 7-17.1z" />
      <path fill="#FBBC05" d="M10.5 28.7A14.5 14.5 0 0 1 9.5 24c0-1.6.3-3.2.8-4.7l-7.9-6.1A24 24 0 0 0 0 24c0 3.9.9 7.5 2.6 10.8l7.9-6.1z" />
      <path fill="#34A853" d="M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.3-5.7c-2 1.4-4.7 2.3-8.6 2.3-6.3 0-11.6-4.2-13.5-9.9l-7.9 6.1C6.6 42.6 14.6 48 24 48z" />
    </svg>
  );
}

export function SignIn() {
  const [params] = useSearchParams();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, retry: false });
  const [phase, setPhase] = useState<"idle" | "starting" | "failed">("idle");

  // Wake the API in the background as soon as someone lands here.
  useEffect(() => {
    void waitForServer(60_000);
  }, []);

  async function signIn(e: React.MouseEvent<HTMLAnchorElement>) {
    e.preventDefault();
    if (phase === "starting") return;
    setPhase("starting");
    if (await waitForServer()) {
      window.location.href = "/auth/google/login";
    } else {
      setPhase("failed");
    }
  }

  if (me.isSuccess) return <Navigate to="/inbox" replace />;

  const waitlist = params.get("waitlist") === "1";
  const error = params.get("error");

  return (
    <main className={s.page}>
      <section className={s.left}>
        <p className={s.wordmark}>InboxIQ</p>
        <h1 className={s.line}>
          Drafts your replies.
          <br />
          <em>You decide what gets sent.</em>
        </h1>
        <p className={`${s.sub} muted`}>
          InboxIQ reads new mail, sorts it, and writes a first draft for anything that needs an
          answer. Nothing leaves your inbox until you approve it.
        </p>

        {waitlist ? (
          <div className={s.notice}>
            <strong>The beta is full for now.</strong> You're on the list, and we'll write to you
            when a place opens up.
          </div>
        ) : (
          <>
            {error && phase === "idle" && (
              <div className={s.error}>{ERRORS[error] ?? "Sign-in didn't complete. Please try again."}</div>
            )}
            {phase === "failed" && (
              <div className={s.error}>We couldn't reach InboxIQ just now. Please try again in a minute.</div>
            )}
            <div className={s.actions}>
              <a
                className="btn"
                href="/auth/google/login"
                onClick={signIn}
                aria-disabled={phase === "starting"}
                aria-busy={phase === "starting"}
              >
                {phase === "starting" ? <Spinner /> : <GoogleMark />}
                {phase === "starting" ? "Getting things ready…" : "Continue with Google"}
              </a>
              {import.meta.env.DEV && (
                <a className="btn btn-quiet" href="/auth/dev-login">
                  Use the sample inbox
                </a>
              )}
            </div>
            {phase === "starting" && (
              <p className={`${s.foot} muted`} role="status">
                This can take up to a minute if InboxIQ hasn't been used for a while.
              </p>
            )}
            <p className={`${s.foot} muted`}>
              Private beta. Google will show a “hasn't verified this app” screen; choose
              Advanced, then continue. Google's screen mentions sending email: InboxIQ only sends if
              you turn on auto-reply yourself.
            </p>
          </>
        )}
      </section>

      <aside className={s.right} aria-hidden>
        <div className={s.letter}>
          <p className={s.from}>
            Priya Raman <span className="mono muted">· 09:14</span>
          </p>
          <p className={s.subject}>Login not working</p>
          <p className={s.body}>
            Hi, I reset my password twice but still can't log in to my dashboard. Please help.
          </p>
          <div className={s.rule} />
          <p className={s.draftLabel}>Draft reply</p>
          <p className={s.draft}>
            Hi Priya,
            <br />
            <br />
            Sorry about the trouble. We're looking into it now. Could you tell us which browser
            you're using and roughly when you last reset the password?
            <br />
            <br />
            Support Team
          </p>
          <div className={s.fakeActions}>
            <span className={s.fakePrimary}>Approve &amp; save draft</span>
            <span className={s.fakeQuiet}>Reject</span>
          </div>
        </div>
      </aside>
    </main>
  );
}
