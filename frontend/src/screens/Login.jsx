import { useState } from "react";
import { DEV_AUTH, devSignIn, signIn, signUp } from "../auth";

export default function Login({ onSignedIn }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [mode, setMode] = useState("signin");   // "signin" or "signup"
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [devRole, setDevRole] = useState("customer");
  const [devSub, setDevSub] = useState("demo-customer-001");

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    if (mode === "signup" && password !== confirm) {
      setError("The two passwords don't match.");
      setBusy(false);
      return;
    }
    try {
      onSignedIn(mode === "signup" ? await signUp(email, password) : await signIn(email, password));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (DEV_AUTH) {
    return (
      <div className="center">
        <form className="card login" onSubmit={(e) => { e.preventDefault(); onSignedIn(devSignIn(devSub.trim(), devRole)); }}>
          <h1>Spend Tracker</h1>
          <p className="muted">Local development sign-in (no Cognito).</p>
          <label>Role
            <select value={devRole} onChange={(e) => setDevRole(e.target.value)}>
              <option value="customer">Customer</option>
              <option value="analyst">Bank analyst</option>
              <option value="admin">Admin</option>
            </select>
          </label>
          <label>User id
            <input value={devSub} onChange={(e) => setDevSub(e.target.value)} required />
          </label>
          <p className="hint">demo-customer-001 has 12 weeks of demo spending once the seed has run.</p>
          <button className="primary" type="submit">Sign in</button>
        </form>
      </div>
    );
  }

  const signingUp = mode === "signup";
  return (
    <div className="center">
      <form className="card login" onSubmit={submit}>
        <h1>Spend Tracker</h1>
        <p className="muted">{signingUp ? "Create your account" : "Sign in to your account"}</p>
        <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" /></label>
        <label>Password<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={signingUp ? 8 : undefined}
          autoComplete={signingUp ? "new-password" : "current-password"} /></label>
        {signingUp && (
          <label>Confirm password<input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required autoComplete="new-password" /></label>
        )}
        {signingUp && <p className="hint">At least 8 characters. New accounts are customer accounts.</p>}
        {error && <p className="error">{error}</p>}
        <button className="primary" type="submit" disabled={busy}>
          {busy ? "Please wait…" : signingUp ? "Create account" : "Sign in"}
        </button>
        <button type="button" className="link" onClick={() => { setMode(signingUp ? "signin" : "signup"); setError(""); }}>
          {signingUp ? "Already have an account? Sign in" : "New here? Create an account"}
        </button>
      </form>
    </div>
  );
}
