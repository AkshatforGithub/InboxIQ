export type Tab = "pending" | "sent" | "history" | "skipped";
export type Category = "support" | "invoice" | "lead" | "spam" | "other";

export interface Me {
  id: number;
  email: string;
  name: string;
  plan: string;
  gmail_connected: boolean;
  needs_reconnect: boolean;
  can_send: boolean;
  dev: boolean;
}

export interface EmailItem {
  email_id: string;
  subject: string;
  sender: string;
  category: Category | null;
  status: string;
  draft_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface EmailDetail extends EmailItem {
  body: string;
  reason: string;
  draft: string;
  final_draft: string;
}

export interface EmailList {
  items: EmailItem[];
  counts: Record<Tab, number>;
  checking: boolean;
}

export interface SettingsData {
  poll_enabled: boolean;
  auto_reply_enabled: boolean;
  auto_reply_categories: string[];
  available_categories: string[];
  poll_minutes: number;
}

export class ApiError extends Error {
  constructor(public status: number, public detail: string) {
    super(detail);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    credentials: "include",
    headers: init?.body ? { "Content-Type": "application/json" } : undefined,
    ...init,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    } catch {
      /* not json */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  me: () => request<Me>("/api/me"),
  emails: (tab: Tab) => request<EmailList>(`/api/emails?tab=${tab}`),
  email: (id: string) => request<EmailDetail>(`/api/emails/${encodeURIComponent(id)}`),
  decide: (id: string, action: "approve" | "edit" | "reject", draft?: string) =>
    request<EmailItem>(`/api/emails/${encodeURIComponent(id)}/decision`, {
      method: "POST",
      body: JSON.stringify({ action, draft }),
    }),
  checkNow: () => request<{ started: boolean }>("/api/ingest/now", { method: "POST" }),
  settings: () => request<SettingsData>("/api/settings"),
  saveSettings: (patch: Partial<SettingsData>) =>
    request<SettingsData>("/api/settings", { method: "PUT", body: JSON.stringify(patch) }),
  logout: () => fetch("/auth/logout", { method: "POST", credentials: "include" }),
};

export function senderName(from: string): string {
  const m = from.match(/^\s*"?([^"<]+?)"?\s*<.+>$/);
  return m ? m[1] : from;
}

export function senderAddress(from: string): string {
  const m = from.match(/<([^>]+)>/);
  return m ? m[1] : from;
}

export function shortTime(iso: string): string {
  const d = new Date(iso);
  const now = new Date();
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  }
  return d.toLocaleDateString([], { month: "short", day: "numeric" });
}
