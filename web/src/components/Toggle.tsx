import s from "./Toggle.module.css";

interface Props {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  disabled?: boolean;
}

export function Toggle({ checked, onChange, label, disabled }: Props) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      className={s.track}
      data-on={checked}
      onClick={() => onChange(!checked)}
    >
      <span className={s.knob} />
    </button>
  );
}
