import s from "./CategoryMark.module.css";

const COLOR: Record<string, string> = {
  support: "var(--olive)",
  invoice: "var(--amber)",
  lead: "var(--accent)",
};

export function CategoryMark({ category }: { category: string | null }) {
  if (!category) return null;
  return (
    <span className={s.mark}>
      <span className={s.dot} style={{ background: COLOR[category] ?? "var(--ink-muted)" }} aria-hidden />
      {category}
    </span>
  );
}
