// New registration: search by phone or email first; register only if the person is not already
// a patient or a lead.
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, label } from "./api";
import { blankPatient, patientFields } from "./patients";
import { Fields, mirrorPhone } from "./ui";

type Found = { kind: "patient" | "lead"; id: number; code: string; name: string; phone: string; email: string; city: string; status: string; reason: string };

function Matches({ rows, onConvert }: { rows: Found[]; onConvert: (lead: Found) => void }) {
  return (
    <table>
      <thead><tr><th>Name</th><th>Record</th><th>Phone</th><th>Email</th><th>City</th><th>Why</th><th></th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.kind + r.id}>
            <td>{r.name}</td>
            <td>
              {r.kind === "patient" ? <span className="tag converted">Patient {r.code}</span> : <span className={`tag ${r.status}`}>Lead, {label(r.status).toLowerCase()}</span>}
            </td>
            <td>{r.phone}</td>
            <td>{r.email}</td>
            <td>{r.city}</td>
            <td>{r.reason}</td>
            <td className="right">
              <Link className={"button small" + (r.kind === "lead" ? " secondary" : "")} to={r.kind === "patient" ? `/backoffice/patients/${r.id}` : `/backoffice/leads/${r.id}`}>
                Open {r.kind}
              </Link>
              {r.kind === "lead" && (
                <>
                  {" "}
                  <button type="button" className="small" onClick={() => onConvert(r)}>Convert to patient</button>
                </>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function Register() {
  const nav = useNavigate();
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [searched, setSearched] = useState<Found[] | null>(null);
  const [values, setValuesRaw] = useState<any>(blankPatient);
  const [clash, setClash] = useState<Found[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const setValues = (next: any) => {
    setClash(null);
    setValuesRaw((prev: any) => mirrorPhone(prev, next));
  };

  const lookup = (q: Record<string, string>) => api<Found[]>(`/patients/lookup?${new URLSearchParams(q)}`);

  const search = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      const rows = await lookup({ phone, email });
      setSearched(rows);
      // Nothing found: carry what was typed into the form so it is not entered twice.
      if (rows.length === 0)
        setValues({ ...values, phone: values.phone || phone, whatsapp: values.whatsapp || phone, email: values.email || email });
    } catch (err: any) {
      setError(err.message);
    }
  };

  // Turns an existing lead into a patient, so its details and follow-up history are kept.
  const convert = async (lead: Found) => {
    if (!window.confirm(`Create a patient record for ${lead.name} from this lead?`)) return;
    setError("");
    try {
      const patient = await api(`/leads/${lead.id}/convert`, { method: "POST" });
      nav(`/backoffice/patients/${patient.id}`);
    } catch (err: any) {
      setError(err.message);
    }
  };

  const save = async (confirmedDifferentPerson: boolean) => {
    setError("");
    setBusy(true);
    try {
      if (!confirmedDifferentPerson) {
        // Check again with what is in the form, in case the search above was skipped.
        const rows = await lookup({ phone: values.phone, whatsapp: values.whatsapp, email: values.email });
        if (rows.length) {
          setClash(rows);
          return;
        }
      }
      const patient = await api("/patients", { body: values });
      nav(`/backoffice/patients/${patient.id}`);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="bar">
        <h1>New registration</h1>
      </div>

      <form className="panel search" onSubmit={search}>
        <h2>First, check whether this person is already with us</h2>
        <div className="searchrow">
          <label>
            <span>Search by phone number</span>
            <input type="tel" value={phone} onChange={(e) => { setPhone(e.target.value); setSearched(null); }} autoFocus />
          </label>
          <label>
            <span>Search by email address</span>
            <input type="email" value={email} onChange={(e) => { setEmail(e.target.value); setSearched(null); }} />
          </label>
          <button type="submit" disabled={!phone.trim() && !email.trim()}>Search</button>
        </div>
        {searched && searched.length > 0 && (
          <>
            <p><b>Already on record.</b> Open the patient, or convert the lead to a patient, instead of registering again.</p>
            <Matches rows={searched} onConvert={convert} />
          </>
        )}
        {error && searched && searched.length > 0 && <p className="error">{error}</p>}
        {searched && searched.length === 0 && <p className="found-none">No patient or lead has this phone number or email. Fill in the details below to register.</p>}
      </form>

      <form
        className="panel"
        onSubmit={(e) => {
          e.preventDefault();
          save(false);
        }}
      >
        <h2>Patient details</h2>
        <Fields defs={patientFields} values={values} onChange={setValues} />
        {clash && (
          <div className="clash">
            <p><b>This phone number or email is already on record.</b> Open the patient or convert the lead. Continue only if this is a different person, such as a family member sharing the same phone.</p>
            <Matches rows={clash} onConvert={convert} />
            <div className="actions">
              <button type="button" className="secondary" disabled={busy} onClick={() => save(true)}>Different person, register anyway</button>
            </div>
          </div>
        )}
        {error && <p className="error">{error}</p>}
        {!clash && (
          <div className="actions">
            <Link className="button secondary" to="/backoffice/patients">Cancel</Link>
            <button type="submit" disabled={busy}>{busy ? "Registering…" : "Register patient"}</button>
          </div>
        )}
      </form>
    </>
  );
}
