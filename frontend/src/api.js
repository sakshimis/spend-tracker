// Calls the Lambda API (its Function URL, or the local dev server).
import { DEV_AUTH, signOut } from "./auth";

const BASE = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

export async function api(user, method, path, { body, query } = {}) {
  const qs = query ? "?" + new URLSearchParams(query).toString() : "";
  const headers = { "content-type": "application/json" };
  if (DEV_AUTH) {
    headers["x-dev-sub"] = user.sub;
    headers["x-dev-role"] = user.role;
  } else {
    headers.authorization = `Bearer ${user.token}`;
  }
  let res;
  try {
    res = await fetch(BASE + path + qs, { method, headers, body: body ? JSON.stringify(body) : undefined });
  } catch {
    throw new Error("Can't reach the server. Check your connection and try again.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401) {
      signOut();
      window.location.reload();
      throw new Error("Your session has ended. Please sign in again.");
    }
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

export const inr = (n) =>
  n == null ? "-" : "₹" + Number(n).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function thisMonth() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

// ISO week label of the last completed week, e.g. "2026-W49".
export function lastWeek() {
  const d = new Date();
  d.setDate(d.getDate() - 7);
  const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const day = t.getUTCDay() || 7;
  t.setUTCDate(t.getUTCDate() + 4 - day);
  const yearStart = new Date(Date.UTC(t.getUTCFullYear(), 0, 1));
  const week = Math.ceil(((t - yearStart) / 86400000 + 1) / 7);
  return `${t.getUTCFullYear()}-W${String(week).padStart(2, "0")}`;
}
