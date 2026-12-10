import { useCallback, useEffect, useState } from "react";
import { api, inr, thisMonth } from "../api";
import { MOOD, colorFor, dayLabel, groupByDay, initials, monthName, moodOf, shiftMonth } from "../ui";

export function MoodTag({ t }) {
  const key = moodOf(t);
  if (!key) return null;
  const m = MOOD[key];
  return <span className={`mood ${m.tone}`}>{m.label}</span>;
}

export function Entry({ t, user, onSaved, showDate }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);
  const incoming = t.txn_type === "credit";

  async function saveNote(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api(user, "POST", `/transactions/${t.id}/note`, { body: { text } });
      onSaved?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="entry">
      <span className="avatar" style={{ background: colorFor(t.category) }} aria-hidden="true">{initials(t.merchant)}</span>
      <div>
        <div className="who-line">
          {t.merchant}
          {t.status === "needs_review" && <span className="flag">Being checked</span>}
        </div>
        <div className="cat">
          <span className="dot" style={{ background: colorFor(t.category) }} />
          {t.category}{showDate && `, ${dayLabel(t.date)}`}
        </div>
      </div>
      <div className={incoming ? "money in" : "money"}>{incoming ? "+" : "−"}{inr(t.amount).slice(1)}</div>
      {t.note ? (
        <div className="note"><q>{t.note}</q><MoodTag t={t} /></div>
      ) : onSaved && !open ? (
        <div className="note"><button className="textbtn small" onClick={() => setOpen(true)}>Add a note</button></div>
      ) : onSaved ? (
        <form className="note-form" onSubmit={saveNote}>
          <input autoFocus value={text} onChange={(e) => setText(e.target.value)} maxLength={280} aria-label={`Note for ${t.merchant}`}
            placeholder="How do you feel about this? e.g. worth it, didn't need this" />
          <button className="btn" disabled={busy || !text.trim()}>{busy ? "Saving…" : "Save note"}</button>
          {error && <span className="error small">{error}</span>}
        </form>
      ) : null}
    </div>
  );
}

export default function Transactions({ user, go }) {
  const [month, setMonth] = useState(thisMonth());
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [only, setOnly] = useState("All");

  const load = useCallback(() => {
    setError("");
    api(user, "GET", "/me/transactions", { query: { month } }).then(setData).catch((e) => setError(e.message));
  }, [user, month]);
  useEffect(load, [load]);

  const all = data?.transactions || [];
  const categories = ["All", ...Array.from(new Set(all.map((t) => t.category)))];
  const shown = only === "All" ? all : all.filter((t) => t.category === only);
  const spent = shown.filter((t) => t.txn_type === "debit").reduce((s, t) => s + t.amount, 0);
  const received = shown.filter((t) => t.txn_type === "credit").reduce((s, t) => s + t.amount, 0);

  return (
    <section>
      <div className="page-head">
        <div>
          <h2>Passbook</h2>
          {data && <p className="muted">{shown.length} entries: {inr(spent)} out{received > 0 && `, ${inr(received)} in`}</p>}
        </div>
        <div className="month-switch" role="group" aria-label="Month">
          <button onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Previous month">‹</button>
          <span>{monthName(month)}</span>
          <button onClick={() => setMonth(shiftMonth(month, 1))} disabled={month === thisMonth()} aria-label="Next month">›</button>
        </div>
      </div>
      {categories.length > 2 && (
        <div className="chips" role="group" aria-label="Filter by category">
          {categories.map((c) => (
            <button key={c} className={only === c ? "chip on" : "chip"} onClick={() => setOnly(c)}>
              {c !== "All" && <span className="dot" style={{ background: colorFor(c), marginRight: 6 }} />}{c}
            </button>
          ))}
        </div>
      )}
      {error && <p className="error">{error}</p>}
      {data && shown.length === 0 && (
        <div className="empty">
          <p>No entries for {monthName(month)}.</p>
          <button className="btn" style={{ marginTop: 12 }} onClick={() => go("add")}>Add one from an SMS</button>
        </div>
      )}
      {groupByDay(shown).map((g) => {
        const out = g.items.filter((t) => t.txn_type === "debit").reduce((s, t) => s + t.amount, 0);
        return (
          <div className="day" key={g.date}>
            <div className="day-head"><span>{dayLabel(g.date)}</span>{out > 0 && <span>{inr(out)} spent</span>}</div>
            {g.items.map((t) => <Entry key={t.id} t={t} user={user} onSaved={load} />)}
          </div>
        );
      })}
    </section>
  );
}
