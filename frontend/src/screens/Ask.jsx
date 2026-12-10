import { useEffect, useRef, useState } from "react";
import { api } from "../api";

const SUGGESTIONS = {
  customer: [
    "How much did I spend on food last month?",
    "Did I spend more this month than last month?",
    "Where do I spend the most?",
    "What did I regret buying recently?",
  ],
  analyst: [
    "Which categories are customers spending more on lately?",
    "Where are customers regretting their spending?",
    "What was total grocery spend in the last 30 days?",
  ],
};

const TOOL_LABEL = {
  spend_total: "Total spend",
  spend_by_category: "Spend by category",
  top_merchants: "Top merchants",
  list_transactions: "Transactions",
  compare_periods: "Period comparison",
  mood_summary: "Mood from notes",
  budget_status: "Budgets",
  list_categories: "Categories",
  spend_summary: "Weekly spend",
  sentiment_trends: "Mood trends",
  spend_change: "Week-on-week change",
  category_spend_all: "Category spend",
};

const fmtDate = (iso) => new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" });

function toolChip(c) {
  const i = c.input || {};
  let when = "";
  if (i.start_date && i.end_date) when = `${fmtDate(i.start_date)} to ${fmtDate(i.end_date)}`;
  else if (i.first_start && i.second_end) when = `${fmtDate(i.first_start)} to ${fmtDate(i.second_end)}`;
  else if (i.week) when = i.week;
  const what = [i.category, i.merchant].filter(Boolean).join(", ");
  return [TOOL_LABEL[c.name] || c.name, what, when].filter(Boolean).join(": ");
}

// Turn **bold** into <strong>, keep everything else as text.
function Rich({ text }) {
  return text.split("\n").map((line, li) => (
    <p key={li} style={{ marginTop: li ? 8 : 0 }}>
      {line.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
        part.startsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong> : <span key={i}>{part}</span>)}
    </p>
  ));
}

export default function Ask({ user }) {
  const [question, setQuestion] = useState("");
  const [items, setItems] = useState([]);
  const [busy, setBusy] = useState(false);
  const endRef = useRef(null);
  const customer = user.role === "customer";
  const suggestions = SUGGESTIONS[customer ? "customer" : "analyst"];

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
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
    <section>
      <div className="page-head">
        <div>
          <h2>{customer ? "Ask about your money" : "Ask about customer trends"}</h2>
          <p className="muted">
            {customer
              ? "Plain English is fine. Every number comes from your own transactions."
              : "Answers use anonymised groups of 20 or more customers."}
          </p>
        </div>
      </div>

      {items.length === 0 && (
        <div className="starter">
          <p className="muted small">Try one of these:</p>
          <div className="chips">
            {suggestions.map((s) => <button key={s} className="chip" onClick={() => ask(s)}>{s}</button>)}
          </div>
        </div>
      )}

      <div className="thread" aria-live="polite">
        {items.map((it, i) => (
          <div key={i} style={{ display: "contents" }}>
            <div className="bubble-q">{it.q}</div>
            {it.pending && <div className="thinking" aria-label="Working it out"><i /><i /><i /></div>}
            {it.error && <div className="answer"><div className="text error">{it.error}</div></div>}
            {it.answer && (
              <div className="answer">
                <div className="text"><Rich text={it.answer} /></div>
                <div className="basis">
                  {it.tool_calls?.length > 0 ? "Worked out from" : "No data needed"}
                  {it.tool_calls?.map((c, j) => <span key={j} className="tool">{toolChip(c)}</span>)}
                  <span>
                    {it.cached ? "Saved answer" : `${(it.elapsed_ms / 1000).toFixed(1)} s`}
                  </span>
                </div>
                {it.tool_calls?.length > 0 && (
                  <details>
                    <summary>See the figures behind this answer</summary>
                    {it.tool_calls.map((c, j) => <pre key={j}>{JSON.stringify(c.output ?? c.error, null, 2)}</pre>)}
                  </details>
                )}
              </div>
            )}
          </div>
        ))}
        <div ref={endRef} />
      </div>

      <div className="composer">
        <form onSubmit={(e) => { e.preventDefault(); ask(); }}>
          <input value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={500} disabled={busy}
            aria-label="Your question"
            placeholder={customer ? "e.g. How much did I spend on Swiggy in November?" : "e.g. How did food delivery change last week?"} />
          <button className="btn" type="submit" disabled={busy || !question.trim()}>Ask</button>
        </form>
      </div>
    </section>
  );
}
