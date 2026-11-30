import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, type MonitorMode } from "../api";
import s from "./MonitorControl.module.css";

const MODES: { value: MonitorMode; label: string; note: string }[] = [
  { value: "draft", label: "Draft for my approval", note: "New replies get a draft in Pending." },
  { value: "send", label: "Send automatically", note: "Replies go out from your address without review." },
];

interface Props {
  threadId: string;
  mode: MonitorMode | null;
}

/** Tick a conversation so new mail in it is handled automatically, per the chosen mode. */
export function MonitorControl({ threadId, mode }: Props) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [choice, setChoice] = useState<MonitorMode>(mode ?? "draft");

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["emails"] });
    qc.invalidateQueries({ queryKey: ["email"] });
    qc.invalidateQueries({ queryKey: ["monitors"] });
  };
  const save = useMutation({
    mutationFn: (m: MonitorMode) => api.setMonitor(threadId, m),
    onSuccess: () => {
      setOpen(false);
      refresh();
    },
  });
  const stop = useMutation({ mutationFn: () => api.removeMonitor(threadId), onSuccess: refresh });

  if (!open) {
    return (
      <div className={s.bar}>
        {mode ? (
          <>
            <span className={s.on}>
              Monitoring this conversation · {mode === "send" ? "sends automatically" : "drafts for approval"}
            </span>
            <button type="button" className={s.link} onClick={() => { setChoice(mode); setOpen(true); }}>
              Change
            </button>
            <button type="button" className={s.link} onClick={() => stop.mutate()} disabled={stop.isPending}>
              Stop
            </button>
          </>
        ) : (
          <button type="button" className={s.link} onClick={() => setOpen(true)}>
            Monitor this conversation
          </button>
        )}
      </div>
    );
  }

  return (
    <fieldset className={`${s.panel} fade-in`}>
      <legend className={s.legend}>When new mail arrives in this conversation</legend>
      {MODES.map((m) => (
        <label key={m.value} className={s.option}>
          <input
            type="radio"
            name={`monitor-${threadId}`}
            checked={choice === m.value}
            onChange={() => setChoice(m.value)}
          />
          <span>
            <span className={s.optLabel}>{m.label}</span>
            <span className="muted">{m.note}</span>
          </span>
        </label>
      ))}
      <p className={`${s.fine} muted`}>
        Newsletters, auto-replies and your own messages are never answered automatically.
      </p>
      <div className={s.actions}>
        <button type="button" className="btn btn-primary" onClick={() => save.mutate(choice)} disabled={save.isPending}>
          {mode ? "Save" : "Start monitoring"}
        </button>
        <button type="button" className="btn btn-quiet" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
      {save.isError && <p className={s.error}>Couldn't save that. Please try again.</p>}
    </fieldset>
  );
}
