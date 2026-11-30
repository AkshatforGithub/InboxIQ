import type { ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";
import s from "./Header.module.css";

export function Header({ children, email }: { children?: ReactNode; email?: string }) {
  return (
    <header className={s.header}>
      <Link to="/inbox" className={s.wordmark}>
        InboxIQ
      </Link>
      <div className={s.middle}>{children}</div>
      <nav className={s.nav}>
        {email && <span className={`${s.email} muted`}>{email}</span>}
        <NavLink to="/inbox" className={({ isActive }) => (isActive ? s.active : undefined)}>
          Inbox
        </NavLink>
        <NavLink to="/settings" className={({ isActive }) => (isActive ? s.active : undefined)}>
          Settings
        </NavLink>
      </nav>
    </header>
  );
}
