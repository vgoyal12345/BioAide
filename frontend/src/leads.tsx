import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, label, whatsappLink } from "./api";
import { FieldDef, fmtDate, FormDialog, opts, today, useLoad } from "./ui";

const SOURCES = ["social_media", "phone", "walk_in", "referral", "email", "website", "other"];
const INTERESTS = ["cochlear_implant", "hearing_test", "hearing_aid", "other"];
const STATUSES = ["new", "in_follow_up", "closed"];
const METHODS = ["whatsapp", "email", "call", "visit"];

const leadFields = (withStatus: boolean): FieldDef[] => [
  { name: "name", label: "Name", required: true },
  { name: "phone", label: "Phone", type: "tel" },
  { name: "whatsapp", label: "WhatsApp number", type: "tel" },
  { name: "email", label: "Email", type: "email" },
  { name: "city", label: "City" },
  { name: "source", label: "Where the lead came from", type: "select", options: opts(SOURCES) },
  { name: "interest", label: "Interested in", type: "select", options: opts(INTERESTS) },
  { name: "referred_by", label: "Referred by (if referral)" },
  { name: "next_follow_up", label: "Next follow-up date", type: "date" },
  ...(withStatus ? [{ name: "status", label: "Status", type: "select", options: opts(STATUSES) } as FieldDef] : []),
  { name: "notes", label: "Notes", type: "textarea", wide: true },
];

const blankLead = {
  name: "", phone: "", whatsapp: "", email: "", city: "", source: "phone", interest: "hearing_aid",
  referred_by: "", next_follow_up: null, status: "new", notes: "",
};

export function Leads() {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [adding, setAdding] = useState(false);
  const due = params.get("due") === "1";
  const nav = useNavigate();
  const { data, error } = useLoad(
    () => api(`/leads?q=${encodeURIComponent(q)}&status=${status}&due=${due}&limit=200`),
    [q, status, due]
  );
  return (
    <>
      <div className="bar">
        <h1>Leads</h1>
        <button onClick={() => setAdding(true)}>New lead</button>
      </div>
      <div className="filters">
        <input placeholder="Search name, phone or email" value={q} onChange={(e) => setQ(e.target.value)} />
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
          <option value="">All statuses</option>
          {[...STATUSES, "converted"].map((s) => (
            <option key={s} value={s}>
              {label(s)}
            </option>
          ))}
        </select>
        <label className="check">
          <input type="checkbox" checked={due} onChange={(e) => setParams(e.target.checked ? { due: "1" } : {})} />
          <span>Follow-up due</span>
        </label>
      </div>
      {error && <p className="error">{error}</p>}
      <table>
        <thead>
          <tr>
            <th>Name</th><th>Phone</th><th>Interested in</th><th>Source</th><th>Status</th><th>Next follow-up</th>
          </tr>
        </thead>
        <tbody>
          {data?.items.map((l: any) => (
            <tr key={l.id}>
              <td><Link to={`/backoffice/leads/${l.id}`}>{l.name}</Link></td>
              <td>{l.phone}</td>
              <td>{label(l.interest)}</td>
              <td>{label(l.source)}</td>
              <td><span className={`tag ${l.status}`}>{label(l.status)}</span></td>
              <td className={l.next_follow_up && l.next_follow_up <= today() ? "overdue" : ""}>{fmtDate(l.next_follow_up)}</td>
            </tr>
          ))}
          {data && data.items.length === 0 && (
            <tr><td colSpan={6}>No leads found.</td></tr>
          )}
        </tbody>
      </table>
      {adding && (
        <FormDialog
          title="New lead"
          defs={leadFields(false)}
          initial={blankLead}
          onClose={() => setAdding(false)}
          onSave={async (v) => nav(`/backoffice/leads/${(await api("/leads", { body: v })).id}`)}
        />
      )}
    </>
  );
}

export function LeadDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const { data: lead, error, reload } = useLoad(() => api(`/leads/${id}`), [id]);
  const [editing, setEditing] = useState(false);
  const [logging, setLogging] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  if (error) return <p className="error">{error}</p>;
  if (!lead) return null;
  const converted = lead.status === "converted";
  const greeting = `Hello ${lead.name}, this is BioAide Speech & Hearing Services. `;

  // Opens WhatsApp or the mail app with a ready message, then asks staff to log it.
  const send = (method: string) => {
    if (method === "whatsapp") window.open(whatsappLink(lead.whatsapp || lead.phone, greeting), "_blank", "noopener");
    if (method === "email") window.open(`mailto:${lead.email}?subject=${encodeURIComponent("BioAide Speech & Hearing Services")}&body=${encodeURIComponent(greeting)}`);
    setLogging(method);
  };
  const convert = async () => {
    if (!window.confirm(`Create a patient record for ${lead.name}?`)) return;
    try {
      const p = await api(`/leads/${id}/convert`, { method: "POST" });
      nav(`/backoffice/patients/${p.id}`);
    } catch (e: any) {
      setMessage(e.message);
    }
  };
  return (
    <>
      <p><Link to="/backoffice/leads">← All leads</Link></p>
      <div className="bar">
        <h1>
          {lead.name} <span className={`tag ${lead.status}`}>{label(lead.status)}</span>
        </h1>
        <div>
          {converted ? (
            <Link className="button" to={`/backoffice/patients/${lead.patient_id}`}>Open patient record</Link>
          ) : (
            <>
              <button className="secondary" onClick={() => setEditing(true)}>Edit</button>{" "}
              <button onClick={convert}>Convert to patient</button>
            </>
          )}
        </div>
      </div>
      {message && <p className="error">{message}</p>}
      <dl className="facts">
        <div><dt>Phone</dt><dd>{lead.phone || "—"}</dd></div>
        <div><dt>WhatsApp</dt><dd>{lead.whatsapp || "—"}</dd></div>
        <div><dt>Email</dt><dd>{lead.email || "—"}</dd></div>
        <div><dt>City</dt><dd>{lead.city || "—"}</dd></div>
        <div><dt>Interested in</dt><dd>{label(lead.interest)}</dd></div>
        <div><dt>Source</dt><dd>{label(lead.source)}{lead.referred_by && ` (${lead.referred_by})`}</dd></div>
        <div><dt>Next follow-up</dt><dd>{fmtDate(lead.next_follow_up)}</dd></div>
        <div><dt>Created</dt><dd>{fmtDate(lead.created_at)}</dd></div>
      </dl>
      {lead.notes && <p className="notes">{lead.notes}</p>}

      <div className="bar">
        <h2>Follow-ups</h2>
        {!converted && (
          <div>
            <button className="secondary" disabled={!(lead.whatsapp || lead.phone)} onClick={() => send("whatsapp")}>Send WhatsApp</button>{" "}
            <button className="secondary" disabled={!lead.email} onClick={() => send("email")}>Send email</button>{" "}
            <button className="secondary" onClick={() => setLogging("call")}>Log a call</button>
          </div>
        )}
      </div>
      <table>
        <thead><tr><th>Date</th><th>How</th><th>Note</th><th>By</th></tr></thead>
        <tbody>
          {lead.follow_ups.map((f: any) => (
            <tr key={f.id}><td>{fmtDate(f.done_at)}</td><td>{label(f.method)}</td><td>{f.note}</td><td>{f.done_by}</td></tr>
          ))}
          {lead.follow_ups.length === 0 && <tr><td colSpan={4}>No follow-ups yet.</td></tr>}
        </tbody>
      </table>

      {editing && (
        <FormDialog
          title="Edit lead"
          defs={leadFields(true)}
          initial={lead}
          onClose={() => setEditing(false)}
          onSave={(v) => api(`/leads/${id}`, { method: "PUT", body: v }).then(reload)}
        />
      )}
      {logging && (
        <FormDialog
          title="Record this follow-up"
          defs={[
            { name: "method", label: "How", type: "select", options: opts(METHODS) },
            { name: "next_follow_up", label: "Next follow-up date", type: "date" },
            { name: "note", label: "What was said", type: "textarea", wide: true },
          ]}
          initial={{ method: logging, note: "", next_follow_up: null }}
          onClose={() => setLogging(null)}
          onSave={(v) => api(`/leads/${id}/follow-ups`, { body: v }).then(reload)}
        />
      )}
    </>
  );
}
