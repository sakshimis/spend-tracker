import { useEffect, useState } from "react";
import { api, inr } from "../api";
import { MOOD, locateFields, splitByFields } from "../ui";

const SAMPLES = [
  "Rs.649 spent on ICICI Bank Card XX4410 at ZOMATO on 07/12/2026. Avl Lmt: Rs 1,12,000. Not you? SMS BLOCK 4410 to 9215676766",
  "Dear Customer, INR 2,349.00 has been debited from your HDFC Bank A/c XX7781 on 08-Dec-26 to VPA blinkit@ybl (UPI Ref No 634512987001). Avl Bal INR 18,402.11 -HDFCBK",
  "Your A/c XXXX2217 is credited with Rs 15,000.00 on 05-12-26 by RAHUL SHARMA. Avl Bal Rs 41,560.20 -SBI",
  "I paid Rs 450 to Sai Kirana Store for vegetables today",
  "Got 500 rupees from Priya yesterday",
];
const FIELD_NAME = { amount: "Amount", merchant: "Paid to or from", date: "Date", account: "Account" };

function MarkedMessage({ sms, fields }) {
  const parts = splitByFields(sms, locateFields(sms, fields));
  return (
    <div className="message" aria-label="Your SMS with the details the model found">
      <div className="from">Your SMS, as the model read it</div>
      {parts.map((p, i) => p.field
        ? <mark key={i} className={`mark ${p.field}`} title={FIELD_NAME[p.field]}>{p.text}</mark>
        : <span key={i}>{p.text}</span>)}
    </div>
  );
}

export default function AddSms({ user, go }) {
  const [sms, setSms] = useState("");
  const [read, setRead] = useState(null);       // { sms, fields } from the model
  const [fields, setFields] = useState(null);   // editable copy
  const [saved, setSaved] = useState(null);
  const [note, setNote] = useState("");
  const [noteResult, setNoteResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [categories, setCategories] = useState([]);

  useEffect(() => {
    api(user, "GET", "/categories").then((r) => setCategories(r.categories || [])).catch(() => setCategories([]));
  }, [user]);

  async function run(fn) {
    setError("");
    setBusy(true);
    try { await fn(); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  const parse = () => run(async () => {
    setSaved(null); setNoteResult(null); setNote("");
    const res = await api(user, "POST", "/sms/parse", { body: { sms } });
    setRead({ sms, fields: res });
    setFields(res);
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
  const startOver = () => { setSms(""); setRead(null); setFields(null); setSaved(null); setNote(""); setNoteResult(null); setError(""); };
  const method = read?.fields.method || "rules";
  const conf = read?.fields.confidence ?? 0;
  const moodKey = noteResult && (noteResult.impulse_or_regret ? "regret" : noteResult.sentiment);

  return (
    <section>
      <div className="page-head">
        <div>
          <h2>Add from an SMS</h2>
          <p className="muted">Paste a bank or UPI message, or just type what happened, like “Paid ₹450 to Sai Kirana for vegetables” or “Got 500 from Priya”. The model picks out the details; you check them before saving. No date means today.</p>
        </div>
      </div>

      <div className="sms-input">
        <label className="field">Bank or UPI SMS, or a line in plain English
          <textarea rows={3} value={sms} onChange={(e) => setSms(e.target.value)}
            placeholder="e.g. Rs.649 spent on ICICI Bank Card XX4410 at ZOMATO on 07/12/2026…" />
        </label>
        <div className="row">
          <button className="btn" onClick={parse} disabled={busy || !sms.trim()}>{busy && !read ? "Reading…" : "Read SMS"}</button>
          <span className="small muted">Or try one:</span>
          {SAMPLES.map((s, i) => (
            <button key={i} className="chip" onClick={() => { setSms(s); setRead(null); setFields(null); setSaved(null); }}>
              {["Card spend", "UPI payment", "Money received", "Typed: I paid", "Typed: I got"][i]}
            </button>
          ))}
        </div>
      </div>

      {read && (
        <div className="reading">
          <MarkedMessage sms={read.sms} fields={read.fields} />
          <div className="legend" aria-hidden="true">
            <span><i style={{ background: "#fde4bd", borderColor: "#efa53a" }} />Amount</span>
            <span><i style={{ background: "#dfe4fb", borderColor: "#5468d4" }} />Paid to or from</span>
            <span><i style={{ background: "#d9f1ee", borderColor: "#1f9aa0" }} />Date</span>
            <span><i style={{ background: "#ece4f8", borderColor: "#7b4bc9" }} />Account</span>
          </div>
          <div className="how">
            <span className={`pill ${method.startsWith("bert") ? "bert" : "rules"}`}>
              {method === "bert" ? "Read by the BERT model" : method === "bert+rules" ? "BERT model, gaps filled by rules" : "Read by rules"}
            </span>
            <span className={`confidence ${conf < 0.7 ? "low" : ""}`}>
              Confidence
              <span className="track"><span className="fill" style={{ width: `${Math.round(conf * 100)}%` }} /></span>
              {Math.round(conf * 100)}%
            </span>
          </div>

          {!saved && fields && (
            <div className="panel">
              <h3>Check the details</h3>
              {conf < 0.7 && <p className="warnline">The model wasn't sure about some details. Check them; this entry will also go to the review queue.</p>}
              <div className="form-grid">
                <label className="field">Amount (₹)<input type="number" step="0.01" value={fields.amount ?? ""} onChange={set("amount")} /></label>
                <label className="field">Paid to or from<input value={fields.merchant ?? ""} onChange={set("merchant")} /></label>
                <label className="field">Date<input value={fields.date ?? ""} onChange={set("date")} placeholder="Today if left empty" /></label>
                <label className="field">Account (last 4)<input value={fields.account_last4 ?? ""} onChange={set("account_last4")} maxLength={4} /></label>
                <label className="field">Type
                  <select value={fields.txn_type} onChange={set("txn_type")}>
                    <option value="debit">Money spent</option>
                    <option value="credit">Money received</option>
                  </select>
                </label>
                <label className="field">Category
                  <select value={fields.category ?? ""} onChange={set("category")}>
                    {!fields.category && <option value="">Choose, or leave for the app to decide</option>}
                    {categories.map((c) => <option key={c} value={c}>{c}</option>)}
                    {fields.category && !categories.includes(fields.category) && <option value={fields.category}>{fields.category}</option>}
                  </select>
                </label>
              </div>
              <div className="row">
                <button className="btn" onClick={() => save(false)} disabled={busy}>{busy ? "Saving…" : "Save to passbook"}</button>
                {isDuplicate && <button className="btn quiet" onClick={() => save(true)}>It's a new payment, save anyway</button>}
              </div>
            </div>
          )}

          {saved && (
            <div className="panel">
              <p className="saved-line ok">
                Saved {inr(Number(fields.amount))}{saved.category ? ` under ${saved.category}` : ""}.
                {saved.status === "needs_review" && " An admin will check it."}
              </p>
              {!noteResult ? (
                <>
                  <label className="field">Add a note: how do you feel about this payment?
                    <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={280} placeholder="e.g. didn't need this, impulse order" />
                  </label>
                  <div className="row">
                    <button className="btn" onClick={saveNote} disabled={busy || !note.trim()}>Save note</button>
                    <button className="textbtn" onClick={startOver}>Skip, add another SMS</button>
                  </div>
                </>
              ) : (
                <>
                  <p>Note saved. The mood model reads it as <span className={`mood ${MOOD[moodKey].tone}`}>{MOOD[moodKey].label}</span></p>
                  <div className="row">
                    <button className="btn" onClick={startOver}>Add another SMS</button>
                    <button className="textbtn" onClick={() => go("transactions")}>Open passbook</button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      )}
      {error && <p className="error" style={{ marginTop: 16 }}>{error}</p>}
    </section>
  );
}
