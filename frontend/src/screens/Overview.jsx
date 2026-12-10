import { useEffect, useState } from "react";
import { api, inr, thisMonth } from "../api";
import { colorFor, initials, monthName, shiftMonth } from "../ui";
import { Entry } from "./Transactions.jsx";

const whole = (n) => "₹" + Math.round(n).toLocaleString("en-IN");

export default function Overview({ user, go }) {
  const [month, setMonth] = useState(thisMonth());
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const current = month === thisMonth();

  useEffect(() => {
    setError("");
    setData(null);
    Promise.all([
      api(user, "GET", "/me/dashboard", { query: { month } }),
      api(user, "GET", "/me/transactions", { query: { month } }),
      api(user, "GET", "/me/transactions", { query: { month: shiftMonth(month, -1) } }),
    ]).then(([dash, txns, prev]) => setData({ dash, txns: txns.transactions, prev: prev.transactions }))
      .catch((e) => setError(e.message));
  }, [user, month]);

  let compare = null;
  let merchants = [];
  let regret = 0;
  if (data) {
    const debits = (list) => list.filter((t) => t.txn_type === "debit");
    const lastDay = current ? new Date().getDate() : 31;
    const prevSame = debits(data.prev).filter((t) => Number(t.date.slice(8, 10)) <= lastDay).reduce((s, t) => s + t.amount, 0);
    const diff = data.dash.total_spend - prevSame;
    if (prevSame > 0) {
      const span = current ? `the first ${lastDay} days of ${monthName(shiftMonth(month, -1)).split(" ")[0]}` : monthName(shiftMonth(month, -1)).split(" ")[0];
      compare = { down: diff <= 0, text: `${whole(Math.abs(diff))} ${diff <= 0 ? "less" : "more"} than ${span}` };
    }
    const byMerchant = {};
    for (const t of debits(data.txns)) {
      byMerchant[t.merchant] = byMerchant[t.merchant] || { name: t.merchant, category: t.category, total: 0, count: 0 };
      byMerchant[t.merchant].total += t.amount;
      byMerchant[t.merchant].count += 1;
    }
    merchants = Object.values(byMerchant).sort((a, b) => b.total - a.total).slice(0, 4);
    regret = data.dash.categories.reduce((s, c) => s + (c.spend * c.regret_spend_share_pct) / 100, 0);
  }

  return (
    <section>
      <div className="page-head">
        <div className="month-switch" role="group" aria-label="Month">
          <button onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Previous month">‹</button>
          <span>{monthName(month)}</span>
          <button onClick={() => setMonth(shiftMonth(month, 1))} disabled={current} aria-label="Next month">›</button>
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Adding it all up…</p>}
      {data && (
        <>
          <h1 className="headline">
            You {current ? "have spent" : "spent"} <span className="amt">{whole(data.dash.total_spend)}</span>
            {current ? " so far this month" : ` in ${monthName(month).split(" ")[0]}`}
          </h1>
          {compare && <p className={`compare ${compare.down ? "down" : "up"}`}>{compare.text}</p>}

          {data.dash.categories.length === 0 ? (
            <div className="empty">
              <p>Nothing spent this month yet.</p>
              <button className="btn" style={{ marginTop: 12 }} onClick={() => go("add")}>Add a transaction from an SMS</button>
            </div>
          ) : (
            <>
              <div className="section">
                <h3>Where it went</h3>
                <div className="catbar" role="img" aria-label="Share of spending by category">
                  {data.dash.categories.map((c) => (
                    <span key={c.category} style={{ width: `${(100 * c.spend) / data.dash.total_spend}%`, background: colorFor(c.category) }} />
                  ))}
                </div>
                <ul className="catlist">
                  {data.dash.categories.map((c) => (
                    <li key={c.category}>
                      <span className="dot" style={{ background: colorFor(c.category) }} />
                      <span>{c.category}</span>
                      <span className="val">{inr(c.spend)}</span>
                      <span className="sub">
                        {c.transactions} {c.transactions === 1 ? "payment" : "payments"}
                        {c.regret_spend_share_pct > 0 && `, ${c.regret_spend_share_pct}% regretted`}
                        {c.budget != null && `, ${c.budget_used_pct}% of ${inr(c.budget)} budget`}
                      </span>
                    </li>
                  ))}
                </ul>
                {regret > 0 && (
                  <p className="note-line">
                    You marked {inr(regret)} of this month's spending as regret in your notes.
                  </p>
                )}
              </div>

              <div className="section">
                <h3>Most money went to</h3>
                <div className="top-merchants">
                  {merchants.map((m) => (
                    <div className="top-merchant" key={m.name}>
                      <span className="avatar" style={{ background: colorFor(m.category) }}>{initials(m.name)}</span>
                      <div>
                        <div className="name">{m.name}</div>
                        <div className="small muted">{inr(m.total)} in {m.count} {m.count === 1 ? "payment" : "payments"}</div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="section">
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <h3>Latest entries</h3>
                  <button className="textbtn" onClick={() => go("transactions")}>Open passbook</button>
                </div>
                {data.txns.slice(0, 5).map((t) => <Entry key={t.id} t={t} user={user} showDate />)}
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}
