import { useEffect, useState } from "react";
import { api, inr, thisMonth } from "../api";

export default function Dashboard({ user }) {
  const [month, setMonth] = useState(thisMonth());
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setError("");
    api(user, "GET", "/me/dashboard", { query: { month } }).then(setData).catch((e) => setError(e.message));
  }, [user, month]);

  const max = data ? Math.max(1, ...data.categories.map((c) => c.spend)) : 1;

  return (
    <section>
      <h2>Dashboard</h2>
      <label className="inline-label">Month <input type="month" value={month} onChange={(e) => setMonth(e.target.value)} /></label>
      {error && <p className="error">{error}</p>}
      {data && (
        <>
          <div className="stat">
            <div className="muted">Spent this month</div>
            <div className="big">{inr(data.total_spend)}</div>
          </div>
          {data.categories.length === 0 ? (
            <p className="muted">No spending this month.</p>
          ) : (
            <div className="card">
              <h3>By category</h3>
              {data.categories.map((c) => (
                <div key={c.category} className="bar-row">
                  <div className="bar-label">{c.category}</div>
                  <div className="bar-track"><div className="bar" style={{ width: `${(100 * c.spend) / max}%` }} /></div>
                  <div className="bar-value">{inr(c.spend)}</div>
                  <div className="bar-extra muted">
                    {c.regret_spend_share_pct > 0 && `${c.regret_spend_share_pct}% regretted`}
                    {c.budget != null && ` · ${c.budget_used_pct}% of ${inr(c.budget)} budget`}
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}
