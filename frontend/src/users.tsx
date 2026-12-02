import { useState } from "react";
import { api, MODULE_LABELS, User } from "./api";
import { useLoad } from "./ui";

const ALL = Object.keys(MODULE_LABELS);
const blank = { name: "", email: "", job_title: "", password: "", modules: [] as string[], active: true };

export function Users() {
  const { data, error, reload } = useLoad<User[]>(() => api("/users"), []);
  const [editing, setEditing] = useState<any>(null);
  return (
    <>
      <div className="bar">
        <h1>Users</h1>
        <button onClick={() => setEditing(blank)}>New user</button>
      </div>
      <p className="muted">You decide which modules each person can open. Only you can manage users.</p>
      {error && <p className="error">{error}</p>}
      <table>
        <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Modules</th><th>Status</th><th></th></tr></thead>
        <tbody>
          {data?.map((u) => (
            <tr key={u.id}>
              <td>{u.name}</td>
              <td>{u.email}</td>
              <td>{u.is_main_admin ? "Main administrator" : u.job_title}</td>
              <td>{u.is_main_admin ? "All" : u.modules.map((m) => MODULE_LABELS[m]).join(", ") || "None"}</td>
              <td>{u.active ? "Active" : "Deactivated"}</td>
              <td className="right">
                <button className="secondary small" onClick={() => setEditing({ ...u, password: "" })}>Edit</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {editing && <UserForm user={editing} onClose={() => setEditing(null)} onDone={reload} />}
    </>
  );
}

function UserForm({ user, onClose, onDone }: { user: any; onClose: () => void; onDone: () => void }) {
  const [v, setV] = useState(user);
  const [error, setError] = useState("");
  const isNew = !user.id;
  const toggle = (m: string) =>
    setV({ ...v, modules: v.modules.includes(m) ? v.modules.filter((x: string) => x !== m) : [...v.modules, m] });
  return (
    <div className="overlay" role="dialog" aria-modal="true" aria-label="User">
      <form
        className="dialog"
        onSubmit={async (e) => {
          e.preventDefault();
          setError("");
          const body: any = { name: v.name, job_title: v.job_title, modules: v.modules, active: v.active };
          if (v.password) body.password = v.password;
          try {
            if (isNew) await api("/users", { body: { ...body, email: v.email } });
            else await api(`/users/${user.id}`, { method: "PUT", body });
            onDone();
            onClose();
          } catch (err: any) {
            setError(err.message);
          }
        }}
      >
        <h2>{isNew ? "New user" : `Edit ${user.name}`}</h2>
        <div className="grid">
          <label><span>Name *</span><input value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} required /></label>
          <label><span>Email *</span><input type="email" value={v.email} disabled={!isNew} onChange={(e) => setV({ ...v, email: e.target.value })} required /></label>
          <label><span>Job title</span><input value={v.job_title} onChange={(e) => setV({ ...v, job_title: e.target.value })} placeholder="Front desk, Audiologist…" /></label>
          <label><span>{isNew ? "Password * (8+ characters)" : "New password (leave blank to keep)"}</span>
            <input type="password" minLength={8} value={v.password} onChange={(e) => setV({ ...v, password: e.target.value })} required={isNew} autoComplete="new-password" />
          </label>
        </div>
        {!user.is_main_admin && (
          <>
            <fieldset>
              <legend>Modules this person can open</legend>
              <button type="button" className="link" onClick={() => setV({ ...v, modules: v.modules.length === ALL.length ? [] : ALL })}>
                {v.modules.length === ALL.length ? "Clear all" : "Select all"}
              </button>
              {ALL.map((m) => (
                <label key={m} className="check">
                  <input type="checkbox" checked={v.modules.includes(m)} onChange={() => toggle(m)} />
                  <span>{MODULE_LABELS[m]}</span>
                </label>
              ))}
            </fieldset>
            <label className="check">
              <input type="checkbox" checked={v.active} onChange={(e) => setV({ ...v, active: e.target.checked })} />
              <span>Active (can log in)</span>
            </label>
          </>
        )}
        {error && <p className="error">{error}</p>}
        <div className="actions">
          <button type="button" className="secondary" onClick={onClose}>Cancel</button>
          <button type="submit">Save</button>
        </div>
      </form>
    </div>
  );
}
