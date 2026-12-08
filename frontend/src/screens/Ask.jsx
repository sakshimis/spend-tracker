import { useEffect, useRef, useState } from "react";
import { api } from "../api";

const SUGGESTIONS = {
  customer: [
    "How much did I spend on food last month?",
    "Where do I spend the most?",
    "Did I spend more this month than last month?",
    "How much of my spending did I regret recently?",
  ],
  analyst: [
    "Which category grew the most last week?",
    "Where are customers regretting their spending?",
    "What was total grocery spend in the last 30 days?",
  ],
};

const TOOL_LABEL = {
  spend_total: "Total spend",
  spend_by_category: "Spend by category",
  top_merchants: "Top merchants",
  list_transactions: "Transactions",
  compare_periods: "Compare periods",
  mood_summary: "Mood from notes",
  budget_status: "Budgets",
  list_categories: "Categories",
  spend_summary: "Weekly spend (anonymised)",
  sentiment_trends: "Sentiment trends (anonymised)",
  spend_change: "Week-on-week change",
  category_spend_all: "Category spend (anonymised)",
};

function Trace({ calls }) {
  const [open, setOpen] = useState(false);
  if (!calls?.length) return null;
  return (
    <div className="trace">
      <button className="link" onClick={() => setOpen(!open)}>
        {open ? "Hide" : "Show"} how this was worked out ({calls.length} {calls.length === 1 ? "step" : "steps"})
      </button>
      {open && (
        <ol>
          {calls.map((c, i) => (
            <li key={i}>
              <strong>{TOOL_LABEL[c.name] || c.name}</strong>{" "}
              <span className="muted">{Object.entries(c.input || {}).map(([k, v]) => `${k}: ${v}`).join(", ")}</span>
              {c.error ? (
                <div className="error">{c.error}</div>
              ) : (
                <pre>{JSON.stringify(c.output, null, 2)}</pre>
              )}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

export default function Ask({ user }) {
  const [question, setQuestion] = useState("");
  const [items, setItems] = useState([]);
  const [busy, setBusy] = useState(false);
  const endRef = useRef(null);
  const suggestions = SUGGESTIONS[user.role === "customer" ? "customer" : "analyst"];

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });   // block body: scrollIntoView may return a Promise
  }, [items]);

  async function ask(text) {
    const q = (text ?? question).trim();
    if (!q || busy) return;
    setQuestion("");
    setBusy(true);
    setItems((prev) => [...prev, { q, pending: true }]);
    try {
      const res = await api(user, "POST", "/ask", { body: { question: q } });
      setItems((prev) => prev.map((it, i) => (i === prev.length - 1 ? { q, ...res } : it)));
    } catch (err) {
      setItems((prev) => prev.map((it, i) => (i === prev.length - 1 ? { q, error: err.message } : it)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="ask">
      <h2>Ask about {user.role === "customer" ? "your spending" : "customer spending trends"}</h2>
      {items.length === 0 && (
        <div className="suggestions">
          <p className="muted">Ask in plain English. For example:</p>
          {suggestions.map((s) => (
            <button key={s} className="chip" onClick={() => ask(s)}>{s}</button>
          ))}
        </div>
      )}
      <div className="qa-list">
        {items.map((it, i) => (
          <div key={i} className="qa">
            <div className="question">{it.q}</div>
            {it.pending && <div className="answer muted">Working it out…</div>}
            {it.error && <div className="answer error">{it.error}</div>}
            {it.answer && (
              <div className="answer">
                <p>{it.answer}</p>
                <div className="meta muted">
                  {it.cached ? "From saved answer" : "Live answer"}
                  {it.elapsed_ms != null && ` · ${(it.elapsed_ms / 1000).toFixed(1)} s`}
                </div>
                <Trace calls={it.tool_calls} />
              </div>
            )}
          </div>
        ))}
        <div ref={endRef} />
      </div>
      <form className="ask-bar" onSubmit={(e) => { e.preventDefault(); ask(); }}>
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g. How much did I spend on Swiggy in November?"
          maxLength={500}
          disabled={busy}
        />
        <button className="primary" type="submit" disabled={busy || !question.trim()}>Ask</button>
      </form>
    </section>
  );
}
