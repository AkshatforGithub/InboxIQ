import type { ReactNode } from "react";
import s from "./Banner.module.css";

export function Banner({ children, tone = "note" }: { children: ReactNode; tone?: "note" | "error" }) {
  return (
    <div className={s.banner} data-tone={tone} role={tone === "error" ? "alert" : "status"}>
      {children}
    </div>
  );
}
