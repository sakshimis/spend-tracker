import { useEffect, useState } from "react";
import { api, inr } from "../api";

export default function Review({ user }) {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api(user, "GET", "/admin/review-queue").then((d) => setItems(d.items)).catch((e) => setError(e.message));
  }, [user]);

  return (
    <section>
      <div className="page-head">
        <div>
          <h2>Review queue</h2>
          <p className="muted">Entries the SMS model was less than 70% sure about.</p>
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      {items && items.length === 0 && <p className="empty">Nothing waiting for review.</p>}
      {items && items.length > 0 && (
        <table>
          <thead><tr><th>Date</th><th>Paid to</th><th>Category</th><th className="num">Amount</th><th className="num">Model confidence</th></tr></thead>
          <tbody>{items.map((t) => (
            <tr key={t.id}><td>{t.txn_date}</td><td>{t.merchant || "Unknown"}</td><td>{t.category || "Other"}</td>
              <td className="num">{inr(t.amount)}</td><td className="num">{Math.round(Number(t.ner_confidence) * 100)}%</td></tr>
          ))}</tbody>
        </table>
      )}
    </section>
  );
}
