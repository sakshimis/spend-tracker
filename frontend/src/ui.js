// Small helpers shared by the screens: category colours, dates, and finding BERT's fields inside the SMS text.

export const CATEGORY_COLOR = {
  "Food Delivery": "#E07A2E",
  Groceries: "#2E8B57",
  Shopping: "#7B4BC9",
  Travel: "#2A7FB8",
  Fuel: "#8C6A1F",
  "Bills & Utilities": "#4A5A8C",
  "Bills and Utilities": "#4A5A8C",
  Entertainment: "#C2417A",
  Health: "#1F9AA0",
  Transfers: "#6B7089",
  "Rent and Housing": "#A0522D",
  Education: "#3A6EA5",
  "Personal Care": "#B5527A",
  Fitness: "#2F8F6B",
  "EMI and Loans": "#9A4A3C",
  Insurance: "#5B6BA8",
  Investments: "#1F7A4D",
  "Cash Withdrawal": "#7A6A4F",
  "Home Services": "#6E7F2E",
  Income: "#1C8456",
  Other: "#9097AD",
};
export const colorFor = (category) => CATEGORY_COLOR[category] || "#9097AD";

export const MOOD = {
  positive: { label: "Happy with it", tone: "good" },
  neutral: { label: "Neutral", tone: "plain" },
  negative: { label: "Unhappy", tone: "bad" },
  regret: { label: "Regret", tone: "bad" },
};
export const moodOf = (t) => (t.impulse_or_regret ? "regret" : t.sentiment);

export function initials(name) {
  const words = String(name || "?").replace(/@.*/, "").split(/[\s._-]+/).filter(Boolean);
  return ((words[0]?.[0] || "?") + (words[1]?.[0] || "")).toUpperCase();
}

export function dayLabel(iso) {
  const d = new Date(iso + "T00:00:00");
  const today = new Date();
  const diff = Math.round((new Date(today.toDateString()) - d) / 86400000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Yesterday";
  return d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
}

export function monthName(ym) {
  const [y, m] = ym.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString("en-IN", { month: "long", year: "numeric" });
}

export function shiftMonth(ym, by) {
  const [y, m] = ym.split("-").map(Number);
  const d = new Date(y, m - 1 + by, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export function groupByDay(transactions) {
  const groups = [];
  for (const t of transactions) {
    const last = groups[groups.length - 1];
    if (last && last.date === t.date) last.items.push(t);
    else groups.push({ date: t.date, items: [t] });
  }
  return groups;
}

// Where each field BERT returned appears in the SMS, so the screen can mark it.
// Returns [{start, end, field}] sorted, without overlaps.
export function locateFields(sms, fields) {
  const text = sms || "";
  const lower = text.toLowerCase();
  const found = [];
  const add = (start, len, field) => {
    if (start >= 0 && len > 0) found.push({ start, end: start + len, field });
  };
  if (fields.amount != null) {
    const want = Number(fields.amount);
    const re = /(?:rs\.?|inr|₹)\s?([\d,]+(?:\.\d+)?)|([\d,]+(?:\.\d+)?)/gi;
    let m;
    while ((m = re.exec(text))) {
      const num = Number((m[1] || m[2] || "").replace(/,/g, ""));
      if (num === want) { add(m.index, m[0].length, "amount"); break; }
    }
  }
  if (fields.merchant) add(lower.indexOf(String(fields.merchant).toLowerCase()), String(fields.merchant).length, "merchant");
  const dateWords = fields.date_text || fields.date;   // "yesterday" in the text, even when the box shows 14-12-2026
  if (dateWords) add(lower.indexOf(String(dateWords).toLowerCase()), String(dateWords).length, "date");
  if (fields.account_last4) {
    const re = new RegExp(`[A-Za-z*xX]*\\d*${fields.account_last4}\\b`);
    const m = re.exec(text);
    if (m) add(m.index, m[0].length, "account");
  }
  found.sort((a, b) => a.start - b.start);
  return found.filter((s, i) => i === 0 || s.start >= found[i - 1].end);
}

export function splitByFields(sms, spans) {
  const parts = [];
  let pos = 0;
  for (const s of spans) {
    if (s.start > pos) parts.push({ text: sms.slice(pos, s.start) });
    parts.push({ text: sms.slice(s.start, s.end), field: s.field });
    pos = s.end;
  }
  if (pos < sms.length) parts.push({ text: sms.slice(pos) });
  return parts;
}
