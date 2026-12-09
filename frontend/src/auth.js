// Sign-in against the Lambda's own login (/auth/login, /auth/signup).
// Local development (VITE_DEV_AUTH=true) skips it and picks a role directly.

export const DEV_AUTH = import.meta.env.VITE_DEV_AUTH === "true";
const BASE = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");
const KEY = "spendTrackerSession";

function save(session) {
  localStorage.setItem(KEY, JSON.stringify(session));
  return session;
}

function expiry(token) {
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return payload.exp * 1000;
  } catch {
    return 0;
  }
}

async function post(path, email, password) {
  let res;
  try {
    res = await fetch(BASE + path, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ email: email.trim(), password }),
    });
  } catch {
    throw new Error("Can't reach the server. Check your connection and try again.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return save({ email: data.email, role: data.role, token: data.token });
}

export const signIn = (email, password) => post("/auth/login", email, password);
export const signUp = (email, password) => post("/auth/signup", email, password);

// The saved session, or null if there is none or it has expired.
export function currentUser() {
  const saved = JSON.parse(localStorage.getItem(DEV_AUTH ? "devUser" : KEY) || "null");
  if (!saved) return Promise.resolve(null);
  if (!DEV_AUTH && expiry(saved.token) < Date.now()) {
    localStorage.removeItem(KEY);
    return Promise.resolve(null);
  }
  return Promise.resolve(saved);
}

export function devSignIn(sub, role) {
  const user = { email: `${sub}@example.com`, role, sub, token: null };
  localStorage.setItem("devUser", JSON.stringify(user));
  return user;
}

export function signOut() {
  localStorage.removeItem(DEV_AUTH ? "devUser" : KEY);
}
