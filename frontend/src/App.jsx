import { useEffect, useState } from "react";
import { currentUser, signOut } from "./auth";
import Login from "./screens/Login.jsx";
import Overview from "./screens/Overview.jsx";
import Ask from "./screens/Ask.jsx";
import AddSms from "./screens/AddSms.jsx";
import Transactions from "./screens/Transactions.jsx";
import Trends from "./screens/Trends.jsx";
import Review from "./screens/Review.jsx";

const ICONS = {
  overview: <path d="M4 13h4v7H4zM10 4h4v16h-4zM16 9h4v11h-4z" />,
  ask: <path d="M4 5h16v11H9l-5 4z" />,
  add: <path d="M12 5v14M5 12h14" />,
  transactions: <path d="M5 4h14v16H5zM8 8h8M8 12h8M8 16h5" />,
  trends: <path d="M4 18l5-6 4 3 7-9" />,
  review: <path d="M5 12l4 4 10-10" />,
};

const MENUS = {
  customer: [["overview", "Overview"], ["ask", "Ask"], ["add", "Add SMS"], ["transactions", "Passbook"]],
  analyst: [["ask", "Ask"], ["trends", "Trends"]],
  admin: [["ask", "Ask"], ["trends", "Trends"], ["review", "Review"]],
};

const SCREENS = { overview: Overview, ask: Ask, add: AddSms, transactions: Transactions, trends: Trends, review: Review };
const ROLE_LABEL = { customer: "Customer", analyst: "Bank analyst", admin: "Admin" };

export default function App() {
  const [user, setUser] = useState(undefined);
  const [screen, setScreen] = useState(null);

  useEffect(() => {
    currentUser().then(setUser);
  }, []);

  if (user === undefined) return <div className="loading">Loading…</div>;
  if (!user) return <Login onSignedIn={(u) => { setUser(u); setScreen(null); }} />;

  const menu = MENUS[user.role] || MENUS.customer;
  const current = screen || menu[0][0];
  const Screen = SCREENS[current] || Ask;
  const leave = () => { signOut(); setUser(null); };

  return (
    <div className="layout">
      <aside className="rail">
        <div className="brand"><span className="brand-mark">₹</span>Spend Tracker</div>
        <nav aria-label="Main">
          {menu.map(([key, label]) => (
            <button key={key} className={current === key ? "nav active" : "nav"} aria-current={current === key ? "page" : undefined}
              onClick={() => setScreen(key)}>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                {ICONS[key]}
              </svg>
              {label}
            </button>
          ))}
        </nav>
        <div className="who">
          <div className="email">{user.email}</div>
          <div className="role">{ROLE_LABEL[user.role]}</div>
          <button onClick={leave}>Sign out</button>
        </div>
      </aside>
      <main className="content">
        <div className="mobile-who"><span className="muted">{user.email} ({ROLE_LABEL[user.role]})</span><button className="textbtn" onClick={leave}>Sign out</button></div>
        <Screen user={user} go={setScreen} />
      </main>
    </div>
  );
}
