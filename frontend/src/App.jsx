import { useEffect, useState } from "react";
import { currentUser, signOut } from "./auth";
import Login from "./screens/Login.jsx";
import Ask from "./screens/Ask.jsx";
import AddSms from "./screens/AddSms.jsx";
import Transactions from "./screens/Transactions.jsx";
import Dashboard from "./screens/Dashboard.jsx";
import Trends from "./screens/Trends.jsx";
import Review from "./screens/Review.jsx";

const MENUS = {
  customer: [
    ["ask", "Ask"],
    ["add", "Add SMS"],
    ["transactions", "Transactions"],
    ["dashboard", "Dashboard"],
  ],
  analyst: [
    ["ask", "Ask"],
    ["trends", "Trends"],
  ],
  admin: [
    ["ask", "Ask"],
    ["trends", "Trends"],
    ["review", "Review queue"],
  ],
};

const SCREENS = { ask: Ask, add: AddSms, transactions: Transactions, dashboard: Dashboard, trends: Trends, review: Review };
const ROLE_LABEL = { customer: "Customer", analyst: "Bank analyst", admin: "Admin" };

export default function App() {
  const [user, setUser] = useState(undefined);
  const [screen, setScreen] = useState("ask");

  useEffect(() => {
    currentUser().then(setUser);
  }, []);

  if (user === undefined) return <div className="center muted">Loading…</div>;
  if (!user) return <Login onSignedIn={(u) => { setUser(u); setScreen("ask"); }} />;

  const menu = MENUS[user.role] || MENUS.customer;
  const Screen = SCREENS[screen] || Ask;

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">Spend Tracker</div>
        <nav>
          {menu.map(([key, label]) => (
            <button key={key} className={screen === key ? "nav active" : "nav"} onClick={() => setScreen(key)}>
              {label}
            </button>
          ))}
        </nav>
        <div className="who">
          <div>{user.email}</div>
          <div className="muted">{ROLE_LABEL[user.role]}</div>
          <button className="link" onClick={() => { signOut(); setUser(null); }}>Sign out</button>
        </div>
      </aside>
      <main className="content">
        <Screen user={user} />
      </main>
    </div>
  );
}
