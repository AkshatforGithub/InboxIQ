import s from "./Toast.module.css";

export interface ToastData {
  id: number;
  text: string;
  onUndo?: () => void;
}

export function Toast({ toast }: { toast: ToastData | null }) {
  if (!toast) return null;
  return (
    <div key={toast.id} className={`${s.toast} fade-in`} role="status" aria-live="polite">
      <span>{toast.text}</span>
      {toast.onUndo && (
        <button type="button" className={s.undo} onClick={toast.onUndo}>
          Undo
        </button>
      )}
    </div>
  );
}
