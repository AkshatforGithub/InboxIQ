import s from "./Loader.module.css";

export function Spinner() {
  return <span className={s.spinner} aria-hidden />;
}

export function PageLoader({ label = "Loading…", hint }: { label?: string; hint?: string }) {
  return (
    <main className={s.page} role="status" aria-live="polite">
      <Spinner />
      <p>{label}</p>
      {hint && <p className={`${s.hint} muted`}>{hint}</p>}
    </main>
  );
}
