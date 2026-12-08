import { useState } from "react";
import { DEV_AUTH, devSignIn, signIn } from "../auth";

export default function Login({ onSignedIn }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [challenge, setChallenge] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [devRole, setDevRole] = useState("customer");
  const [devSub, setDevSub] = useState("demo-customer-001");

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res = challenge ? await challenge.complete(newPassword) : await signIn(email.trim(), password);
      if (res.needsNewPassword) setChallenge(res);
      else onSignedIn(res.user);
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

  return (
    <div className="center">
      <form className="card login" onSubmit={submit}>
        <h1>Spend Tracker</h1>
        {!challenge ? (
          <>
            <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" /></label>
            <label>Password<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" /></label>
          </>
        ) : (
          <>
            <p>First sign-in: choose a new password.</p>
            <label>New password<input type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required autoComplete="new-password" /></label>
          </>
        )}
        {error && <p className="error">{error}</p>}
        <button className="primary" type="submit" disabled={busy}>{busy ? "Signing in…" : challenge ? "Set password" : "Sign in"}</button>
      </form>
    </div>
  );
}
