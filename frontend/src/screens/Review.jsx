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
      <h2>Review queue</h2>
      <p className="muted">Transactions the SMS reader was unsure about (confidence below 0.7).</p>
      {error && <p className="error">{error}</p>}
      {items && items.length === 0 && <p className="muted">Nothing to review.</p>}
      {items && items.length > 0 && (
        <table>
          <thead><tr><th>Date</th><th>Merchant</th><th>Category</th><th className="num">Amount</th><th className="num">Confidence</th></tr></thead>
          <tbody>{items.map((t) => (
            <tr key={t.id}><td>{t.txn_date}</td><td>{t.merchant || "Unknown"}</td><td>{t.category || "-"}</td>
              <td className="num">{inr(t.amount)}</td><td className="num">{Number(t.ner_confidence).toFixed(2)}</td></tr>
          ))}</tbody>
        </table>
      )}
    </section>
  );
}
