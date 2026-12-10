import { useEffect, useState } from "react";
import { api, inr, lastWeek } from "../api";
import { colorFor } from "../ui";

function shiftWeek(label, by) {
  const [y, w] = label.split("-W").map(Number);
  const jan4 = new Date(Date.UTC(y, 0, 4));
  const monday = new Date(jan4);
  monday.setUTCDate(jan4.getUTCDate() - ((jan4.getUTCDay() || 7) - 1) + (w - 1 + by) * 7);
  const t = new Date(monday);
  t.setUTCDate(t.getUTCDate() + 3);
  const yearStart = new Date(Date.UTC(t.getUTCFullYear(), 0, 1));
  const week = Math.ceil(((t - yearStart) / 86400000 + 1) / 7);
  return `${t.getUTCFullYear()}-W${String(week).padStart(2, "0")}`;
}
const fmt = (iso) => new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" });

export default function Trends({ user }) {
  const [week, setWeek] = useState(lastWeek());
  const [spend, setSpend] = useState(null);
  const [mood, setMood] = useState(null);
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const latest = lastWeek();

  useEffect(() => {
    setError("");
    setSummary(null);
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

  const max = spend ? Math.max(1, ...spend.categories.map((c) => c.total_spend)) : 1;

  return (
    <section>
      <div className="page-head">
        <div>
          <h2>Customer trends</h2>
          <p className="muted">{spend ? `${fmt(spend.from)} to ${fmt(spend.to)}. ` : ""}Groups smaller than 20 customers are hidden.</p>
        </div>
        <div className="month-switch" role="group" aria-label="Week">
          <button onClick={() => setWeek(shiftWeek(week, -1))} aria-label="Previous week">‹</button>
          <span>Week {week.split("-W")[1]}, {week.slice(0, 4)}</span>
          <button onClick={() => setWeek(shiftWeek(week, 1))} disabled={week >= latest} aria-label="Next week">›</button>
        </div>
      </div>
      {error && <p className="error">{error}</p>}

      <div className="section" style={{ marginTop: 0 }}>
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 14 }}>
          <h3>This week in a few lines</h3>
          <button className="btn" onClick={makeSummary} disabled={busy}>{busy ? "Writing…" : summary ? "Write again" : "Write summary"}</button>
        </div>
        {summary ? (
          <>
            <div className="summary">{summary.summary.replace(/\*\*/g, "")}</div>
            <p className="note-line">{summary.cached ? "Saved summary" : "Written by Claude on Bedrock"}, figures from: {summary.tool_calls.map((c) => c.name.replace(/_/g, " ")).join(", ")}</p>
          </>
        ) : <p className="muted">Claude reads this week's anonymised figures and writes a short brief for the team.</p>}
      </div>

      {spend && (
        <div className="section">
          <h3>Spending by category</h3>
          {spend.categories.length === 0 ? <p className="muted">Not enough customers this week.</p> : (
            <div className="hbars">
              {spend.categories.map((c) => (
                <div className="hbar" key={c.category}>
                  <span>{c.category}</span>
                  <span className="track"><span className="fill" style={{ display: "block", width: `${(100 * c.total_spend) / max}%`, background: colorFor(c.category) }} /></span>
                  <span className="num">{inr(c.total_spend).replace(/\.\d\d$/, "")}</span>
                </div>
              ))}
              <p className="note-line">Bars show the week's total. Average per customer: {spend.categories.map((c) => `${c.category} ${inr(c.avg_spend_per_user).replace(/\.\d\d$/, "")}`).join(", ")}.</p>
            </div>
          )}
        </div>
      )}

      {mood && (
        <div className="section">
          <h3>How customers feel about it</h3>
          {mood.categories.length === 0 ? <p className="muted">Not enough notes this week.</p> : (
            <div className="hbars">
              {mood.categories.map((c) => (
                <div className="hbar" key={c.category}>
                  <span>{c.category}</span>
                  <span className="moodbar" title={`${c.negative_pct}% unhappy, ${c.regret_pct}% regret`}>
                    <span className="neg" style={{ width: `${Math.max(0, c.negative_pct - c.regret_pct)}%` }} />
                    <span className="reg" style={{ width: `${c.regret_pct}%` }} />
                  </span>
                  <span className="num">{c.regret_pct}% regret</span>
                </div>
              ))}
              <p className="note-line">From {mood.categories.reduce((s, c) => s + c.notes, 0)} customer notes, scored by the mood model. Dark: unhappy; light: regret.</p>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
