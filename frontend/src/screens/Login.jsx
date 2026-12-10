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

  const side = (
    <div className="auth-side">
      <div className="brand"><span className="brand-mark">₹</span>Spend Tracker</div>
      <div style={{ display: "grid", gap: 22 }}>
        <h1>Your bank SMS, turned into a clear picture of your money.</h1>
        <div className="sample-sms" aria-hidden="true">
          <mark className="mark amount">Rs.649</mark> spent on ICICI Bank Card <mark className="mark account">XX4410</mark> at{" "}
          <mark className="mark merchant">ZOMATO</mark> on <mark className="mark date">07/12/2026</mark>.
        </div>
        <p style={{ color: "#c9cee6", maxWidth: "40ch" }}>Paste an SMS and the details are picked out for you. Then ask anything, like "how much did I spend on food last month?"</p>
      </div>
      <p className="small" style={{ color: "#8f97bd" }}>A demo for your bank. Your data is visible only to you.</p>
    </div>
  );

  if (DEV_AUTH) {
    return (
      <div className="auth">
        {side}
        <div className="auth-form">
          <form onSubmit={(e) => { e.preventDefault(); onSignedIn(devSignIn(devSub.trim(), devRole)); }}>
            <h2>Local sign-in</h2>
            <p className="muted">Development mode: pick a role, no password.</p>
            <label className="field">Role
              <select value={devRole} onChange={(e) => setDevRole(e.target.value)}>
                <option value="customer">Customer</option>
                <option value="analyst">Bank analyst</option>
                <option value="admin">Admin</option>
              </select>
            </label>
            <label className="field">User id
              <input value={devSub} onChange={(e) => setDevSub(e.target.value)} required />
            </label>
            <p className="small muted">demo-customer-001 has 12 weeks of demo spending once the seed has run.</p>
            <button className="btn" type="submit">Sign in</button>
          </form>
        </div>
      </div>
    );
  }

  const signingUp = mode === "signup";
  return (
    <div className="auth">
      {side}
      <div className="auth-form">
        <form onSubmit={submit}>
          <h2>{signingUp ? "Create your account" : "Welcome back"}</h2>
          <p className="muted">{signingUp ? "New accounts are customer accounts." : "Sign in to your account"}</p>
          <label className="field">Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" /></label>
          <label className="field">Password<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={signingUp ? 8 : undefined}
            autoComplete={signingUp ? "new-password" : "current-password"} /></label>
          {signingUp && (
            <label className="field">Confirm password<input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required autoComplete="new-password" /></label>
          )}
          {signingUp && <p className="small muted">At least 8 characters.</p>}
          {error && <p className="error">{error}</p>}
          <button className="btn" type="submit" disabled={busy}>
            {busy ? "Please wait…" : signingUp ? "Create account" : "Sign in"}
          </button>
          <button type="button" className="textbtn" onClick={() => { setMode(signingUp ? "signin" : "signup"); setError(""); }}>
            {signingUp ? "Already have an account? Sign in" : "New here? Create an account"}
          </button>
        </form>
      </div>
    </div>
  );
}
