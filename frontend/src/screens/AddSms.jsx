import { useState } from "react";
import { api } from "../api";

const SAMPLE = "Rs.450.00 debited from A/c XX1234 on 24-Nov-26 to VPA swiggy@ybl (UPI Ref 633812345678)";

export default function AddSms({ user }) {
  const [sms, setSms] = useState("");
  const [fields, setFields] = useState(null);
  const [saved, setSaved] = useState(null);
  const [note, setNote] = useState("");
  const [noteResult, setNoteResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(fn) {
    setError("");
    setBusy(true);
    try { await fn(); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  const parse = () => run(async () => {
    setSaved(null); setNoteResult(null); setNote("");
    setFields(await api(user, "POST", "/sms/parse", { body: { sms } }));
  });

  const save = (allowDuplicate = false) => run(async () => {
    setSaved(await api(user, "POST", "/transactions", {
      body: { ...fields, amount: Number(fields.amount), allow_duplicate: allowDuplicate },
    }));
  });
  const isDuplicate = error.includes("already saved");

  const saveNote = () => run(async () => {
    setNoteResult(await api(user, "POST", `/transactions/${saved.id}/note`, { body: { text: note } }));
  });

  const set = (k) => (e) => setFields({ ...fields, [k]: e.target.value });
  const low = fields && fields.confidence < 0.7;

  return (
    <section>
      <h2>Add a transaction from SMS</h2>
      <div className="card">
        <label>Paste one bank or UPI SMS
          <textarea rows={3} value={sms} onChange={(e) => setSms(e.target.value)} placeholder={SAMPLE} />
        </label>
        <div className="row">
          <button className="primary" onClick={parse} disabled={busy || !sms.trim()}>Read SMS</button>
          <button className="link" onClick={() => setSms(SAMPLE)}>Use a sample</button>
        </div>
      </div>

      {fields && !saved && (
        <div className="card">
          <h3>Check the details</h3>
          {low && <p className="warn">Some details may be wrong. Please check them; this one will go to the review queue.</p>}
          <div className="grid">
            <label>Amount (₹)<input type="number" step="0.01" value={fields.amount ?? ""} onChange={set("amount")} /></label>
            <label>Merchant<input value={fields.merchant ?? ""} onChange={set("merchant")} /></label>
            <label>Date<input value={fields.date ?? ""} onChange={set("date")} placeholder="24-Nov-26" /></label>
            <label>Account (last 4)<input value={fields.account_last4 ?? ""} onChange={set("account_last4")} maxLength={4} /></label>
            <label>Type
              <select value={fields.txn_type} onChange={set("txn_type")}>
                <option value="debit">Money spent</option>
                <option value="credit">Money received</option>
              </select>
            </label>
            <label>Category<input value={fields.category ?? "Worked out when saved"} disabled /></label>
          </div>
          <div className="row">
            <button className="primary" onClick={() => save(false)} disabled={busy}>Save</button>
            {isDuplicate && <button className="link" onClick={() => save(true)}>It's a new purchase, save anyway</button>}
          </div>
        </div>
      )}

      {saved && (
        <div className="card">
          <p className="ok">
            Saved{saved.category ? ` under ${saved.category}` : ""}.
            {saved.status === "needs_review" && " It will be checked by an admin."}
          </p>
          {!noteResult ? (
            <>
              <label>Add a note (optional): how do you feel about this spend?
                <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={280} placeholder="e.g. didn't need this" />
              </label>
              <button className="primary" onClick={saveNote} disabled={busy || !note.trim()}>Save note</button>
            </>
          ) : (
            <p>
              Note saved. Mood: <strong>{noteResult.sentiment}</strong>
              {noteResult.impulse_or_regret && " · marked as impulse or regret"}
            </p>
          )}
        </div>
      )}
      {error && <p className="error">{error}</p>}
    </section>
  );
}
