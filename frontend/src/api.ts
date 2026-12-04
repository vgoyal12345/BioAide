// Small wrapper around fetch: adds the login token and turns errors into messages.
const TOKEN_KEY = "bioaide_office_token";

export const getToken = () => {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
};
export const setToken = (t: string | null) => {
  try {
    if (t) localStorage.setItem(TOKEN_KEY, t);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable: stay logged in for this page only */
  }
};

function errorText(body: any, status: number): string {
  const d = body?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ");
  return `Request failed (${status})`;
}

export async function api<T = any>(path: string, opts: { method?: string; body?: any; form?: FormData } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  const res = await fetch(`/api${path}`, { method: opts.method || (body ? "POST" : "GET"), headers, body });
  if (res.status === 401 && token) {
    setToken(null);
    window.location.assign("/backoffice/login");
    throw new Error("Please log in again");
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(errorText(data, res.status));
  return data as T;
}

export async function downloadFile(path: string, filename: string) {
  const res = await fetch(`/api${path}`, { headers: { Authorization: `Bearer ${getToken()}` } });
  if (!res.ok) throw new Error("Could not download the file");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export type User = {
  id: number;
  name: string;
  email: string;
  job_title: string;
  is_main_admin: boolean;
  modules: string[];
  active: boolean;
};

export const MODULE_LABELS: Record<string, string> = {
  leads_patients: "Leads and patients",
  billing: "Billing and quotations",
  inventory: "Inventory",
  reminders: "Reminders and service",
  online_orders: "Online orders",
  reports: "Reports",
};

const SPECIAL_LABELS: Record<string, string> = { ci_accessories: "CI accessories" };
export const label = (s: string) =>
  SPECIAL_LABELS[s] ?? (s ? s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : "");

// Digits only, with India's country code added to 10-digit numbers.
export function whatsappLink(number: string, text: string) {
  let n = number.replace(/\D/g, "");
  if (n.length === 10) n = "91" + n;
  return `https://wa.me/${n}?text=${encodeURIComponent(text)}`;
}
