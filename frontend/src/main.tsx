import React, { useEffect, useState } from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Link, NavLink, Navigate, Outlet, Route, Routes, useNavigate } from "react-router-dom";
import { api, getToken, MODULE_LABELS, setToken, User } from "./api";
import { Leads, LeadDetail } from "./leads";
import { Patients, PatientDetail } from "./patients";
import { Users } from "./users";
import { Register } from "./register";
import { Trials } from "./trials";
import { ImportPatients } from "./importer";
import { ExportData } from "./exporter";
import { AdminLists } from "./lists";
import { AuthContext, useAuth } from "./auth";
import { Audiogram, Wordmark } from "./brand";
import { useLoad } from "./ui";
import "./styles.css";


// Public home page. The full consumer website (with spare-part ordering) arrives in stage 4.
const SERVICES: [string, string][] = [
  ["Hearing tests", "Pure tone audiometry, impedance and the other tests that show how well each ear hears."],
  ["Hearing aids", "Try a hearing aid before you decide. We fit it, tune it and service it for as long as you wear it."],
  ["Cochlear implants", "Counselling, the implant itself, surgery arranged at a hospital you choose, and care afterwards."],
  ["Spare parts and accessories", "Cables, batteries and coils for the device you already own, sent to you wherever you live."],
];

function Home() {
  return (
    <div className="public">
      <header>
        <Wordmark sub="Speech & Hearing Services" />
        <Link className="button ghost" to="/backoffice">
          Office login
        </Link>
      </header>
      <main>
        <section className="hero">
          <div>
            <h1>Hear the room again, not just the loud parts of it.</h1>
            <p>
              BioAide is a hearing clinic in New Delhi. We test your hearing, fit hearing aids, and look after
              cochlear implant patients from the first conversation to years after surgery.
            </p>
          </div>
          <Audiogram />
        </section>
        <section className="services">
          <h2>What we do</h2>
          <ul>
            {SERVICES.map(([title, text]) => (
              <li key={title}>
                <h3>{title}</h3>
                <p>{text}</p>
              </li>
            ))}
          </ul>
        </section>
      </main>
      <footer>BioAide Speech &amp; Hearing Services, New Delhi</footer>
    </div>
  );
}

function Login({ onLogin }: { onLogin: (u: User) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const nav = useNavigate();
  return (
    <div className="login">
      <aside>
        <Wordmark sub="Speech & Hearing Services" />
        <p>Leads, patients, devices and reminders in one place.</p>
      </aside>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setError("");
          try {
            const r = await api("/auth/login", { body: { email, password } });
            setToken(r.token);
            onLogin(r.user);
            nav("/backoffice");
          } catch (err: any) {
            setError(err.message);
          }
        }}
      >
        <h1>Office login</h1>
        <label>
          <span>Email</span>
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
        </label>
        <label>
          <span>Password</span>
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </label>
        {error && <p className="error">{error}</p>}
        <button type="submit">Log in</button>
        <Link to="/">Back to website</Link>
      </form>
    </div>
  );
}

function Office({ user, logout }: { user: User; logout: () => void }) {
  const can = (m: string) => user.is_main_admin || user.modules.includes(m);
  const link = (to: string, text: string) => (
    <NavLink to={to} end={to === "/backoffice"}>
      {text}
    </NavLink>
  );
  return (
    <AuthContext.Provider value={{ user, logout }}>
      <div className="office">
        <nav>
          <div className="brand"><Wordmark sub="Office" /></div>
          {can("leads_patients") && (
            <Link className="button register" to="/backoffice/register">
              New registration
            </Link>
          )}
          {link("/backoffice", "Home")}
          {can("leads_patients") && link("/backoffice/leads", "Leads")}
          {can("leads_patients") && link("/backoffice/patients", "Patients")}
          {can("leads_patients") && (
            <div className="navgroup" role="group" aria-label="Trials">
              <span>Trials</span>
              {link("/backoffice/trials/active", "Active")}
              {link("/backoffice/trials/abandoned", "Abandoned")}
            </div>
          )}
          {can("billing") && link("/backoffice/billing", "Billing")}
          {can("inventory") && link("/backoffice/inventory", "Inventory")}
          {can("reminders") && link("/backoffice/reminders", "Reminders")}
          {can("online_orders") && link("/backoffice/online-orders", "Online orders")}
          {can("reports") && link("/backoffice/reports", "Reports")}
          {user.is_main_admin && link("/backoffice/lists", "Admin lists")}
          {user.is_main_admin && link("/backoffice/users", "Users")}
          {user.is_main_admin && link("/backoffice/export", "Export data")}
          <div className="who">
            {user.name}
            <button className="secondary small" onClick={logout}>
              Log out
            </button>
          </div>
        </nav>
        <section>
          <Outlet />
        </section>
      </div>
    </AuthContext.Provider>
  );
}

function Dashboard() {
  const { user } = useAuth();
  const { data } = useLoad(() => api("/dashboard"), []);
  const tiles: [string, string, string][] = [
    ["follow_ups_due", "Lead follow-ups due", "/backoffice/leads?due=1"],
    ["open_leads", "Open leads", "/backoffice/leads"],
    ["patients", "Patients", "/backoffice/patients"],
    ["active_trials", "Active trials", "/backoffice/trials/active"],
    ["services_due", "Device services due", "/backoffice/patients"],
  ];
  return (
    <>
      <h1>Welcome, {user.name}</h1>
      <div className="tiles">
        {data &&
          tiles
            .filter(([k]) => k in data)
            .map(([k, text, to]) => (
              <Link key={k} to={to} className={"tile" + ((k === "follow_ups_due" || k === "services_due") && data[k] > 0 ? " due" : "")}>
                <b>{data[k]}</b>
                <span>{text}</span>
              </Link>
            ))}
      </div>
      {data && Object.keys(data).length === 0 && <p>Your modules will appear in the menu as they are released.</p>}
    </>
  );
}

const ComingSoon = ({ module, stage }: { module: string; stage: number }) => (
  <>
    <h1>{MODULE_LABELS[module]}</h1>
    <p>This module is planned for stage {stage} of the build.</p>
  </>
);

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(!getToken());
  useEffect(() => {
    if (!getToken()) return;
    api<User>("/auth/me")
      .then(setUser)
      .catch(() => setToken(null))
      .finally(() => setReady(true));
  }, []);
  if (!ready) return null;
  const logout = () => {
    setToken(null);
    setUser(null);
  };
  const guard = (module: string, el: JSX.Element) =>
    user && (user.is_main_admin || user.modules.includes(module)) ? el : <Navigate to="/backoffice" replace />;
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/backoffice/login" element={user ? <Navigate to="/backoffice" replace /> : <Login onLogin={setUser} />} />
      <Route path="/backoffice" element={user ? <Office user={user} logout={logout} /> : <Navigate to="/backoffice/login" replace />}>
        <Route index element={<Dashboard />} />
        <Route path="leads" element={guard("leads_patients", <Leads />)} />
        <Route path="leads/:id" element={guard("leads_patients", <LeadDetail />)} />
        <Route path="trials/active" element={guard("leads_patients", <Trials status="active" />)} />
        <Route path="trials/abandoned" element={guard("leads_patients", <Trials status="abandoned" />)} />
        <Route path="register" element={guard("leads_patients", <Register />)} />
        <Route path="patients" element={guard("leads_patients", <Patients />)} />
        <Route path="patients/import" element={user?.is_main_admin ? <ImportPatients /> : <Navigate to="/backoffice/patients" replace />} />
        <Route path="patients/:id" element={guard("leads_patients", <PatientDetail />)} />
        <Route path="billing" element={guard("billing", <ComingSoon module="billing" stage={2} />)} />
        <Route path="inventory" element={guard("inventory", <ComingSoon module="inventory" stage={2} />)} />
        <Route path="reminders" element={guard("reminders", <ComingSoon module="reminders" stage={3} />)} />
        <Route path="reports" element={guard("reports", <ComingSoon module="reports" stage={3} />)} />
        <Route path="online-orders" element={guard("online_orders", <ComingSoon module="online_orders" stage={4} />)} />
        <Route path="lists" element={user?.is_main_admin ? <AdminLists /> : <Navigate to="/backoffice" replace />} />
        <Route path="export" element={user?.is_main_admin ? <ExportData /> : <Navigate to="/backoffice" replace />} />
        <Route path="users" element={user?.is_main_admin ? <Users /> : <Navigate to="/backoffice" replace />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>
);
