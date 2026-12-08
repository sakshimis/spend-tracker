import { useCallback, useEffect, useState } from "react";
import { api, inr, thisMonth } from "../api";

function NoteCell({ user, txn, onSaved }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  if (txn.note) {
    return (
      <span>
        {txn.note} <span className={`tag ${txn.sentiment}`}>{txn.sentiment}</span>
      </span>
    );
  }
  return (
    <form className="inline" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      try { await api(user, "POST", `/transactions/${txn.id}/note`, { body: { text } }); onSaved(); }
      finally { setBusy(false); }
    }}>
      <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Add note" maxLength={280} />
      <button className="btn-small" disabled={busy || !text.trim()}>Save</button>
    </form>
  );
}

export default function Transactions({ user }) {
  const [month, setMonth] = useState(thisMonth());
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    setError("");
    api(user, "GET", "/me/transactions", { query: { month } }).then(setData).catch((e) => setError(e.message));
  }, [user, month]);

  useEffect(load, [load]);

  return (
    <section>
      <h2>Transactions</h2>
      <label className="inline-label">Month <input type="month" value={month} onChange={(e) => setMonth(e.target.value)} /></label>
      {error && <p className="error">{error}</p>}
      {data && data.transactions.length === 0 && <p className="muted">No transactions this month.</p>}
      {data && data.transactions.length > 0 && (
        <table>
          <thead><tr><th>Date</th><th>Merchant</th><th>Category</th><th className="num">Amount</th><th>Note</th></tr></thead>
          <tbody>
            {data.transactions.map((t) => (
              <tr key={t.id}>
                <td>{t.date}</td>
                <td>{t.merchant}{t.status === "needs_review" && <span className="tag warnTag">checking</span>}</td>
                <td>{t.category}</td>
                <td className="num">{t.txn_type === "credit" ? "+" : ""}{inr(t.amount)}</td>
                <td><NoteCell user={user} txn={t} onSaved={load} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
