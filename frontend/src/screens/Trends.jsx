import { useEffect, useState } from "react";
import { api, inr, lastWeek } from "../api";

export default function Trends({ user }) {
  const [week, setWeek] = useState(lastWeek());
  const [spend, setSpend] = useState(null);
  const [mood, setMood] = useState(null);
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setError("");
    setSummary(null);
    if (!/^\d{4}-W\d{2}$/.test(week)) return;
    Promise.all([
      api(user, "GET", "/trends/spend", { query: { week } }),
      api(user, "GET", "/trends/sentiment", { query: { week } }),
    ]).then(([s, m]) => { setSpend(s); setMood(m); }).catch((e) => setError(e.message));
  }, [user, week]);

  async function makeSummary() {
    setBusy(true);
    setError("");
    try { setSummary(await api(user, "POST", "/insights/weekly", { body: { week } })); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  return (
    <section>
      <h2>Customer trends</h2>
      <p className="muted">Anonymised: only groups of 20 or more customers are shown.</p>
      <label className="inline-label">ISO week <input value={week} onChange={(e) => setWeek(e.target.value)} placeholder="2026-W48" /></label>
      {error && <p className="error">{error}</p>}

      <div className="card">
        <div className="row spread">
          <h3>Weekly AI summary</h3>
          <button className="primary" onClick={makeSummary} disabled={busy}>{busy ? "Writing…" : "Generate"}</button>
        </div>
        {summary && (
          <>
            <p className="pre">{summary.summary}</p>
            <p className="muted small">{summary.cached ? "Saved summary" : "New summary"} · figures from: {summary.tool_calls.map((c) => c.name).join(", ")}</p>
          </>
        )}
      </div>

      {spend && (
        <div className="card">
          <h3>Spend by category · {spend.from} to {spend.to}</h3>
          {spend.categories.length === 0 ? <p className="muted">Not enough data this week.</p> : (
            <table>
              <thead><tr><th>Category</th><th className="num">Total</th><th className="num">Customers</th><th className="num">Avg per customer</th></tr></thead>
              <tbody>{spend.categories.map((c) => (
                <tr key={c.category}><td>{c.category}</td><td className="num">{inr(c.total_spend)}</td><td className="num">{c.users}</td><td className="num">{inr(c.avg_spend_per_user)}</td></tr>
              ))}</tbody>
            </table>
          )}
        </div>
      )}

      {mood && (
        <div className="card">
          <h3>How customers feel about their spending</h3>
          {mood.categories.length === 0 ? <p className="muted">Not enough notes this week.</p> : (
            <table>
              <thead><tr><th>Category</th><th className="num">Notes</th><th className="num">Negative</th><th className="num">Regret</th></tr></thead>
              <tbody>{mood.categories.map((c) => (
                <tr key={c.category}><td>{c.category}</td><td className="num">{c.notes}</td><td className="num">{c.negative_pct}%</td><td className="num">{c.regret_pct}%</td></tr>
              ))}</tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}
