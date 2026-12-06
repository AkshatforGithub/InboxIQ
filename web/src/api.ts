export type Tab = "inbox" | "pending" | "sent" | "history";
export type MonitorMode = "draft" | "send";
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
  snippet: string;
  category: Category | null;
  reason: string | null;
  status: string;
  draft_id: string | null;
  unread: boolean;
  gmail_thread_id: string | null;
  monitor: MonitorMode | null;
  received_at: string;
  updated_at: string;
}

export interface EmailDetail extends EmailItem {
  body: string;
  draft: string;
  final_draft: string;
  error: string | null;
}

export interface EmailList {
  items: EmailItem[];
  counts: Record<Tab, number>;
  checking: boolean;
  busy: boolean;
}

export interface SettingsData {
  poll_enabled: boolean;
  poll_minutes: number;
  inbox_days: number;
  inbox_max: number;
}

export interface Monitor {
  gmail_thread_id: string;
  mode: MonitorMode;
  subject: string;
  created_at: string;
}

export class ApiError extends Error {
  constructor(public status: number, public detail: string, public retryAfter?: number) {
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
    const retry = Number(res.headers.get("Retry-After"));
    throw new ApiError(res.status, detail, Number.isFinite(retry) && retry > 0 ? retry : undefined);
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
  revise: (id: string, instruction: string, draft?: string) =>
    request<EmailItem>(`/api/emails/${encodeURIComponent(id)}/revise`, {
      method: "POST",
      body: JSON.stringify({ instruction, draft }),
    }),
  draft: (ids: string[]) =>
    request<{ drafting: string[] }>("/api/emails/draft", {
      method: "POST",
      body: JSON.stringify({ email_ids: ids }),
    }),
  monitors: () => request<{ items: Monitor[] }>("/api/monitors"),
  setMonitor: (threadId: string, mode: MonitorMode) =>
    request<{ items: Monitor[] }>(`/api/monitors/${encodeURIComponent(threadId)}`, {
      method: "PUT",
      body: JSON.stringify({ mode }),
    }),
  removeMonitor: (threadId: string) =>
    request<{ items: Monitor[] }>(`/api/monitors/${encodeURIComponent(threadId)}`, { method: "DELETE" }),
  checkNow: () => request<{ started: boolean }>("/api/ingest/now", { method: "POST" }),
  settings: () => request<SettingsData>("/api/settings"),
  saveSettings: (patch: Partial<SettingsData>) =>
    request<SettingsData>("/api/settings", { method: "PUT", body: JSON.stringify(patch) }),
  logout: () => fetch("/auth/logout", { method: "POST", credentials: "include" }),
};

/** True once the API itself answers (not the host's "waking up" page). */
async function serverReady(): Promise<boolean> {
  try {
    const res = await fetch("/healthz", { cache: "no-store" });
    if (!res.ok || !res.headers.get("content-type")?.includes("application/json")) return false;
    const data = await res.json();
    return data?.ok === true;
  } catch {
    return false;
  }
}

/** The free API host sleeps when idle; poll until it is up. Resolves false on timeout. */
export async function waitForServer(timeoutMs = 120_000): Promise<boolean> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await serverReady()) return true;
    await new Promise((r) => setTimeout(r, 2000));
  }
  return false;
}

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
