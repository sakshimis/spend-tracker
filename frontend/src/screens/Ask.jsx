import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import AnswerChart from "./AnswerChart.jsx";

const SUGGESTIONS = {
  customer: [
    "How much did I spend on food last month?",
    "Did I spend more this month than last month?",
    "Where do I spend the most?",
    "What did I regret buying recently?",
    "Show me a graph of my spending this month",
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
  spend_by_day: "Spend per day",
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

const secs = (ms) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${ms} ms`);

function inputs(i = {}) {
  return Object.entries(i)
    .filter(([, v]) => v !== null && v !== undefined && v !== "")
    .map(([k, v]) => `${k.replace(/_/g, " ")} ${/^\d{4}-\d{2}-\d{2}$/.test(v) ? fmtDate(v) : v}`)
    .join(", ");
}

// Every step the app took to answer, in order: nothing hidden.
function Trace({ steps }) {
  return (
    <ol className="trace">
      {steps.map((s, i) => {
        if (s.step === "start") {
          return (
            <li key={i}>
              <strong>Set up.</strong> Signed in as {s.role}; the agent can see {s.data_scope}.{" "}
              {s.tools_available.length} tools allowed. Remembering {s.turns_remembered} earlier{" "}
              {s.turns_remembered === 1 ? "question" : "questions"}. Today is {fmtDate(s.today)}.
            </li>
          );
        }
        if (s.step === "model") {
          const tokens = s.input_tokens != null ? `, ${s.input_tokens.toLocaleString("en-IN")} tokens in, ${s.output_tokens} out` : "";
          return (
            <li key={i}>
              <strong>Claude, round {s.round}:</strong>{" "}
              {s.decision === "call tools" ? `asked to run ${s.tools.map((t) => TOOL_LABEL[t] || t).join(" and ")}` : "wrote the answer from the tool results"}
              <span className="muted"> ({secs(s.ms)}{tokens})</span>
            </li>
          );
        }
        return (
          <li key={i} className={s.ok ? "" : "failed"}>
            <strong>Database:</strong> ran {s.name}({inputs(s.input)}) for you only
            <span className="muted"> ({secs(s.ms)})</span>
            {!s.ok && <div className="small">Refused: {s.error}. Claude was told and tried again.</div>}
          </li>
        );
      })}
    </ol>
  );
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
      const history = items.filter((it) => it.answer && !it.error).slice(-4).map((it) => ({ q: it.q, a: it.answer }));
      const res = await api(user, "POST", "/ask", { body: { question: q, history } });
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
            {" "}Follow-up questions are fine: it remembers this conversation.
          </p>
        </div>
        {items.length > 0 && (
          <button className="btn quiet" onClick={() => setItems([])} disabled={busy}>New conversation</button>
        )}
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
                {it.chart && <AnswerChart chart={it.chart} />}
                <div className="basis">
                  {it.tool_calls?.length > 0 ? "Worked out from" : "No data needed"}
                  {it.tool_calls?.map((c, j) => <span key={j} className="tool">{toolChip(c)}</span>)}
                  <span>
                    {it.cached ? "Saved answer" : `${(it.elapsed_ms / 1000).toFixed(1)} s`}
                  </span>
                  {it.turns_remembered > 0 && (
                    <span>Used {it.turns_remembered} earlier {it.turns_remembered === 1 ? "question" : "questions"}</span>
                  )}
                </div>
                {it.trace?.length > 0 && (
                  <details>
                    <summary>How this answer was made</summary>
                    <Trace steps={it.trace} />
                  </details>
                )}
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
