import { Fragment, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, downloadFile, label, whatsappLink } from "./api";
import { FieldDef, fmtDate, FormDialog, opts, today, useLoad } from "./ui";
import { COUNTRIES } from "./countries";
import { useAuth } from "./auth";
import { ImplantCase, fillFromList, modelPicker, withListId } from "./ci";
import { CatalogItem } from "./lists";

const SOURCES = ["social_media", "phone", "walk_in", "referral", "email", "website", "other"];

export const patientFields: FieldDef[] = [
  { name: "name", label: "Name", required: true },
  { name: "father_name", label: "Father's name" },
  { name: "age", label: "Age", type: "number" },
  { name: "date_of_birth", label: "Date of birth", type: "date" },
  { name: "sex", label: "Sex", type: "select", options: opts(["", "male", "female", "other"]) },
  { name: "phone", label: "Phone", type: "tel" },
  { name: "whatsapp", label: "WhatsApp number", type: "tel" },
  { name: "email", label: "Email", type: "email" },
  { name: "city", label: "City" },
  { name: "pin_code", label: "PIN code" },
  { name: "country", label: "Country", type: "select", options: COUNTRIES.map((c) => ({ value: c, label: c })) },
  { name: "current_device", label: "Device used before coming to us" },
  { name: "source", label: "How they came to us", type: "select", options: opts(SOURCES) },
  { name: "referred_by", label: "Referred by (if referral)" },
  { name: "address", label: "Address", type: "textarea", wide: true },
  { name: "notes", label: "Notes", type: "textarea", wide: true },
];

const deviceFields: FieldDef[] = [
  { name: "model", label: "Model" },
  { name: "product_code", label: "Product code" },
  { name: "bar_code", label: "Box bar code" },
  { name: "serial_number", label: "Device serial number" },
  { name: "ear", label: "Ear", type: "select", options: opts(["", "left", "right", "both"]) },
  { name: "fitted_on", label: "Date fitted or sold", type: "date" },
  { name: "warranty_until", label: "Warranty until", type: "date" },
  { name: "next_service_on", label: "Next service date", type: "date" },
  { name: "notes", label: "Notes", type: "textarea", wide: true },
];

const trialFields: FieldDef[] = [
  { name: "model", label: "Model" },
  { name: "product_code", label: "Product code" },
  { name: "bar_code", label: "Box bar code" },
  { name: "serial_number", label: "Device serial number" },
  { name: "ear", label: "Ear", type: "select", options: opts(["", "left", "right", "both"]) },
  { name: "device", label: "Description of the device on trial", wide: true },
  { name: "start_date", label: "Trial start date", type: "date", required: true },
  { name: "end_date", label: "Trial finish date", type: "date" },
  { name: "result", label: "Result", type: "select", options: opts(["", "bought", "abandoned"], { "": "Still on trial" }) },
  { name: "notes", label: "Notes", type: "textarea", wide: true },
];

const tuningFields: FieldDef[] = [
  { name: "session_date", label: "Date the patient came", type: "date", required: true },
  { name: "comment", label: "Comment", type: "textarea", wide: true },
];

const visitFields: FieldDef[] = [
  { name: "visit_date", label: "Visit date", type: "date", required: true },
  { name: "purpose", label: "Purpose (test, fitting, service…)" },
  { name: "notes", label: "What was done", type: "textarea", wide: true },
];

export const blankPatient = {
  name: "", father_name: "", age: null, date_of_birth: null, sex: "", phone: "", whatsapp: "", email: "",
  city: "", pin_code: "", country: "India", current_device: "", source: "walk_in", referred_by: "", address: "", notes: "",
  ci_hospital: "", ci_hospital_type: "", ci_city: "", ci_surgery_date: null, patient_type: "", treatment_details: "",
};
// The three types of patient. The type is chosen at registration and decides which sections the record shows.
export const PATIENT_TYPES = [
  { value: "hearing_aid", label: "Hearing aid", hint: "Shows hearing aids and trials" },
  { value: "cochlear_implant", label: "Cochlear implant", hint: "Shows counselling, surgery, implants and processors" },
  { value: "other", label: "Others", hint: "Shows a treatment details box" },
];
const TYPE_NAME: Record<string, string> = { hearing_aid: "Hearing aid patient", cochlear_implant: "Cochlear implant patient", other: "Other patient" };
const blankDevice = {
  device_type: "hearing_aid", catalog_item_id: null, model: "", product_code: "", bar_code: "", serial_number: "", ear: "",
  fitted_on: null, warranty_until: null, next_service_on: null, notes: "",
};

export function Patients() {
  const { user } = useAuth();
  const [q, setQ] = useState("");
  const { data, error } = useLoad(() => api(`/patients?q=${encodeURIComponent(q)}&limit=200`), [q]);
  return (
    <>
      <div className="bar">
        <h1>Patients</h1>
        <div>
          {user.is_main_admin && <><Link className="button secondary" to="/backoffice/patients/import">Import from Excel</Link>{" "}</>}
          <Link className="button" to="/backoffice/register">New registration</Link>
        </div>
      </div>
      <div className="filters">
        <input placeholder="Search name, phone, patient ID or device serial number" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {error && <p className="error">{error}</p>}
      <table>
        <thead><tr><th>Patient ID</th><th>Name</th><th>Type</th><th>Phone</th><th>City</th><th>Since</th></tr></thead>
        <tbody>
          {data?.items.map((p: any) => (
            <tr key={p.id}>
              <td>{p.patient_code}</td>
              <td><Link to={`/backoffice/patients/${p.id}`}>{p.name}</Link></td>
              <td>{PATIENT_TYPES.find((t) => t.value === p.patient_type)?.label || <span className="muted">Not chosen</span>}</td>
              <td>{p.phone}</td>
              <td>{p.city}</td>
              <td>{fmtDate(p.created_at)}</td>
            </tr>
          ))}
          {data && data.items.length === 0 && <tr><td colSpan={6}>No patients found.</td></tr>}
        </tbody>
      </table>
      {data && data.total > data.items.length && <p>Showing the first {data.items.length} of {data.total}. Search to narrow down.</p>}
    </>
  );
}

// "Hearing aid · Model X · right", followed by the free-text description when there is one.
export const trialDevice = (t: any) => (
  <>
    {[label(t.device_type), t.model, t.ear].filter(Boolean).join(" · ")}
    {t.device && <div className="muted">{t.device}</div>}
  </>
);

type Dialog = null | { kind: "patient" | "treatment" | "device" | "charger" | "trial" | "tuning" | "visit" | "report" | "history"; row?: any };

export function PatientDetail() {
  const { id } = useParams();
  const { data: p, error, reload } = useLoad(() => api(`/patients/${id}`), [id]);
  const { data: enquiries } = useLoad<any[]>(() => api(`/patients/${id}/leads`), [id]);
  const { data: catalog } = useLoad<CatalogItem[]>(() => api("/catalog?include_retired=true"), []);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [message, setMessage] = useState("");
  const nav = useNavigate();
  const { user } = useAuth();
  if (error) return <p className="error">{error}</p>;
  if (!p) return null;
  const close = () => setDialog(null);
  const base = `/patients/${id}`;
  const removePatient = async () => {
    if (!window.confirm(`Delete ${p.name} (${p.patient_code})?\n\nThe patient will disappear from all screens, lists and searches.`)) return;
    try {
      await api(base, { method: "DELETE" });
      nav("/backoffice/patients");
    } catch (e: any) {
      setMessage(e.message);
    }
  };
  const items = catalog || [];
  const hearingAids = p.devices.filter((d: any) => d.device_type === "hearing_aid");
  const chargers = p.devices.filter((d: any) => d.device_type === "charger_accessory");
  const isAid = p.patient_type === "hearing_aid";
  const isImplant = p.patient_type === "cochlear_implant";
  const isOther = p.patient_type === "other";
  const chooseType = (t: string) => {
    if (p.patient_type && !window.confirm(`Change ${p.name} from a ${TYPE_NAME[p.patient_type].toLowerCase()} to a ${TYPE_NAME[t].toLowerCase()}?\n\nThe earlier records stay on the patient, but nothing new can be added to them.`)) return;
    setMessage("");
    api(`${base}/type`, { body: { patient_type: t } }).then(reload).catch((e) => setMessage(e.message));
  };
  // The type comes from registration and is shown as a label. The main administrator also gets
  // buttons to change it. A patient from before types existed has none yet, so staff choose one here.
  const typeButton = (t: string, text: string) => {
    if (!p.patient_type) return <button key={t} onClick={() => chooseType(t)}>{text}</button>;
    if (p.patient_type === t) return <span key={t} className="tag chosen">{TYPE_NAME[t]}</span>;
    if (user.is_main_admin) return <button key={t} className="secondary" onClick={() => chooseType(t)}>Change to {TYPE_NAME[t].toLowerCase()}</button>;
    return null;
  };
  const aidPicker = (current?: number | null) => modelPicker(items, "hearing_aid", current, "Hearing aid model (from the Devices list)");
  const remind = (d: any) =>
    window.open(
      whatsappLink(p.whatsapp || p.phone, `Hello ${p.name}, this is BioAide Speech & Hearing Services. The service for your ${d.model || label(d.device_type)} is due on ${fmtDate(d.next_service_on)}. Please contact us to book a visit.`),
      "_blank",
      "noopener"
    );
  const removeReport = async (r: any) => {
    if (!window.confirm(`Delete the report "${r.title}"? This cannot be undone.`)) return;
    await api(`${base}/reports/${r.id}`, { method: "DELETE" }).then(reload).catch((e) => setMessage(e.message));
  };
  return (
    <>
      <p><Link to="/backoffice/patients">← All patients</Link></p>
      <div className="bar">
        <h1>{p.name} <span className="tag">{p.patient_code}</span></h1>
        <div>
          <button className="secondary" onClick={() => setDialog({ kind: "history" })}>Change history</button>{" "}
          <button className="secondary" onClick={() => setDialog({ kind: "patient" })}>Edit details</button>
        </div>
      </div>
      {message && <p className="error">{message}</p>}
      <dl className="facts">
        <div><dt>Father's name</dt><dd>{p.father_name || "—"}</dd></div>
        <div><dt>Age / sex</dt><dd>{p.age ?? "—"} / {label(p.sex) || "—"}</dd></div>
        <div><dt>Phone</dt><dd>{p.phone || "—"}</dd></div>
        <div><dt>WhatsApp</dt><dd>{p.whatsapp || "—"}</dd></div>
        <div><dt>Email</dt><dd>{p.email || "—"}</dd></div>
        <div><dt>City</dt><dd>{[p.city, p.pin_code].filter(Boolean).join(" ") || "—"}</dd></div>
        <div><dt>Country</dt><dd>{p.country || "—"}</dd></div>
        <div><dt>Used before</dt><dd>{p.current_device || "—"}</dd></div>
        <div><dt>Came to us through</dt><dd>{label(p.source)}{p.referred_by && ` (${p.referred_by})`}</dd></div>
      </dl>
      {p.notes && <p className="notes">{p.notes}</p>}

      <div className="bar">
        <h2>Patient type</h2>
        <div className="type-choice">{PATIENT_TYPES.map((t) => typeButton(t.value, t.label))}</div>
      </div>
      <p className="muted">
        {!p.patient_type && "This patient was registered before the type was asked at registration. Choose one now. "}
        {user.is_main_admin ? "Only you (the main administrator) can change the type once it is set." : "Only the main administrator can change the type once it is set."}
      </p>

      {(isOther || p.treatment_details) && <>
      <div className="bar">
        <h2>Treatment details</h2>
        {isOther ? <button className="secondary" onClick={() => setDialog({ kind: "treatment" })}>Edit</button> : <span className="muted">Earlier record. This is now a {TYPE_NAME[p.patient_type].toLowerCase()}.</span>}
      </div>
      {p.treatment_details ? <p className="notes treatment">{p.treatment_details}</p> : <p className="muted">Nothing written yet. Press Edit to write the treatment details.</p>}
      </>}

      <ImplantCase p={p} base={base} reload={reload} catalog={catalog || []} active={isImplant} />

      {(isAid || hearingAids.length > 0) && <>
      <div className="bar">
        <h2>Hearing aids</h2>
        {isAid ? <button onClick={() => setDialog({ kind: "device" })}>Add hearing aid</button> : <span className="muted">Earlier records. This is now a {(TYPE_NAME[p.patient_type] || "").toLowerCase()}.</span>}
      </div>
      <table>
        <thead><tr><th>Device</th><th>Serial number</th><th>Fitted</th><th>Warranty until</th><th>Next service</th><th></th></tr></thead>
        <tbody>
          {hearingAids.map((d: any) => (
            <tr key={d.id}>
              <td>{[d.model || "Hearing aid", d.ear].filter(Boolean).join(" · ")}</td>
              <td>{d.serial_number || "—"}</td>
              <td>{fmtDate(d.fitted_on)}</td>
              <td className={d.warranty_until && d.warranty_until < today() ? "muted" : ""}>{fmtDate(d.warranty_until)}</td>
              <td className={d.next_service_on && d.next_service_on <= today() ? "overdue" : ""}>{fmtDate(d.next_service_on)}</td>
              <td className="right">
                {d.next_service_on && (p.whatsapp || p.phone) && <button className="secondary small" onClick={() => remind(d)}>Send reminder</button>}{" "}
                <button className="secondary small" onClick={() => setDialog({ kind: "device", row: d })}>Edit</button>
              </td>
            </tr>
          ))}
          {hearingAids.length === 0 && <tr><td colSpan={6}>No hearing aids recorded.</td></tr>}
        </tbody>
      </table>
      </>}

      {(isAid || p.trials.length > 0) && <>
      <div className="bar">
        <h2>Trials</h2>
        {isAid && <button onClick={() => setDialog({ kind: "trial" })}>Add trial</button>}
      </div>
      <table>
        <thead><tr><th>Device on trial</th><th>Serial number</th><th>Started</th><th>Finished</th><th>Result</th><th>Notes</th><th></th></tr></thead>
        <tbody>
          {p.trials.map((t: any) => (
            <Fragment key={t.id}>
              <tr className="has-sub">
                <td>{trialDevice(t)}</td>
                <td>{t.serial_number || "—"}</td>
                <td>{fmtDate(t.start_date)}</td>
                <td className={!t.result && t.end_date && t.end_date < today() ? "overdue" : ""}>{fmtDate(t.end_date)}</td>
                <td><span className={`tag trial-${t.result || "active"}`}>{t.result ? label(t.result) : "On trial"}</span></td>
                <td>{t.notes}</td>
                <td className="right"><button className="secondary small" onClick={() => setDialog({ kind: "trial", row: t })}>{t.result ? "Edit" : "Record result"}</button></td>
              </tr>
              <tr className="sub">
                <td colSpan={7}>
                  <div className="tunings">
                    <div className="tunings-head">
                      <b>Fine tuning</b>
                      <span className="muted">{t.fine_tunings.length === 0 ? "No sessions yet" : `${t.fine_tunings.length} ${t.fine_tunings.length === 1 ? "session" : "sessions"}`}</span>
                      {isAid && <button className="secondary small" onClick={() => setDialog({ kind: "tuning", row: { trial: t } })}>Add fine tuning</button>}
                    </div>
                    {t.fine_tunings.length > 0 && (
                      <ol>
                        {t.fine_tunings.map((f: any) => (
                          <li key={f.id}>
                            <span className="when">{fmtDate(f.session_date)}</span>
                            <span className="what">{f.comment || <span className="muted">No comment</span>}</span>
                            <span className="muted">{f.done_by}</span>
                            <button className="link" onClick={() => setDialog({ kind: "tuning", row: { trial: t, session: f } })}>Edit</button>
                          </li>
                        ))}
                      </ol>
                    )}
                  </div>
                </td>
              </tr>
            </Fragment>
          ))}
          {p.trials.length === 0 && <tr><td colSpan={7}>No trials recorded.</td></tr>}
        </tbody>
      </table>
      </>}

      <div className="bar">
        <h2>Chargers/Accessories</h2>
        <button onClick={() => setDialog({ kind: "charger" })}>Add charger/accessory</button>
      </div>
      <table>
        <thead><tr><th>Charger/Accessory</th><th>Serial number</th><th>Given</th><th>Warranty until</th><th>Next service</th><th></th></tr></thead>
        <tbody>
          {chargers.map((d: any) => (
            <tr key={d.id}>
              <td>{[d.model || "Charger/Accessory", d.ear].filter(Boolean).join(" · ")}{d.product_code && <div className="muted">Product code {d.product_code}</div>}</td>
              <td>{d.serial_number || "—"}</td>
              <td>{fmtDate(d.fitted_on)}</td>
              <td className={d.warranty_until && d.warranty_until < today() ? "muted" : ""}>{fmtDate(d.warranty_until)}</td>
              <td className={d.next_service_on && d.next_service_on <= today() ? "overdue" : ""}>{fmtDate(d.next_service_on)}</td>
              <td className="right"><button className="secondary small" onClick={() => setDialog({ kind: "charger", row: d })}>Edit</button></td>
            </tr>
          ))}
          {chargers.length === 0 && <tr><td colSpan={6}>No chargers or accessories recorded.</td></tr>}
        </tbody>
      </table>

      <div className="bar">
        <h2>Visits</h2>
        <button onClick={() => setDialog({ kind: "visit" })}>Add visit</button>
      </div>
      <table>
        <thead><tr><th>Date</th><th>Purpose</th><th>What was done</th><th>Seen by</th><th></th></tr></thead>
        <tbody>
          {p.visits.map((v: any) => (
            <tr key={v.id}>
              <td>{fmtDate(v.visit_date)}</td><td>{v.purpose}</td><td>{v.notes}</td><td>{v.seen_by}</td>
              <td className="right"><button className="secondary small" onClick={() => setDialog({ kind: "visit", row: v })}>Edit</button></td>
            </tr>
          ))}
          {p.visits.length === 0 && <tr><td colSpan={5}>No visits recorded.</td></tr>}
        </tbody>
      </table>

      <div className="bar">
        <h2>Test reports</h2>
        <button onClick={() => setDialog({ kind: "report" })}>Upload report</button>
      </div>
      <table>
        <thead><tr><th>Title</th><th>Report date</th><th>File</th><th>Uploaded by</th><th></th></tr></thead>
        <tbody>
          {p.reports.map((r: any) => (
            <tr key={r.id}>
              <td>{r.title}</td><td>{fmtDate(r.report_date)}</td>
              <td><button className="link" onClick={() => downloadFile(`${base}/reports/${r.id}/file`, r.filename).catch((e) => setMessage(e.message))}>{r.filename}</button></td>
              <td>{r.uploaded_by}</td>
              <td className="right"><button className="secondary small" onClick={() => removeReport(r)}>Delete</button></td>
            </tr>
          ))}
          {p.reports.length === 0 && <tr><td colSpan={5}>No reports uploaded.</td></tr>}
        </tbody>
      </table>

      {enquiries && enquiries.length > 0 && (
        <>
          <div className="bar">
            <h2>Enquiry and follow-up history</h2>
            <span className="muted">Shown here as a record. A converted enquiry cannot be changed.</span>
          </div>
          {enquiries.map((l) => (
            <div key={l.id} className="history">
              <p>
                <b>Enquiry on {fmtDate(l.created_at)}</b> <span className={`tag ${l.status}`}>{label(l.status)}</span>{" "}
                {l.status !== "converted" && <Link to={`/backoffice/leads/${l.id}`}>Open this lead</Link>}
              </p>
              <p className="muted">
                Interested in: {label(l.interest)}. Source: {label(l.source)}{l.referred_by && ` (${l.referred_by})`}.
              </p>
              {l.notes && <p className="muted">{l.notes}</p>}
              <table>
                <thead><tr><th>Date</th><th>How</th><th>Note</th><th>By</th></tr></thead>
                <tbody>
                  {l.follow_ups.map((f: any) => (
                    <tr key={f.id}><td>{fmtDate(f.done_at)}</td><td>{label(f.method)}</td><td>{f.note}</td><td>{f.done_by}</td></tr>
                  ))}
                  {l.follow_ups.length === 0 && <tr><td colSpan={4}>No follow-ups were recorded.</td></tr>}
                </tbody>
              </table>
            </div>
          ))}
        </>
      )}

      {dialog?.kind === "treatment" && (
        <FormDialog title="Treatment details" defs={[{ name: "treatment_details", label: "Treatment details", type: "textarea", wide: true }]} initial={p} onClose={close}
          onSave={(v) => api(base, { method: "PUT", body: v }).then(reload)} />
      )}
      {dialog?.kind === "patient" && (
        <FormDialog title="Edit patient" defs={patientFields} initial={p} onClose={close}
          onSave={(v) => api(base, { method: "PUT", body: v }).then(reload)} />
      )}
      {dialog?.kind === "device" && (
        <FormDialog title={dialog.row ? "Edit hearing aid" : "Add hearing aid"} defs={[aidPicker(dialog.row?.catalog_item_id), ...deviceFields]} initial={dialog.row || blankDevice} onClose={close} adjust={fillFromList(items)}
          onSave={(v) => (dialog.row ? api(`${base}/devices/${dialog.row.id}`, { method: "PUT", body: withListId(v) }) : api(`${base}/devices`, { body: withListId(v) })).then(reload)} />
      )}
      {dialog?.kind === "charger" && (
        <FormDialog title={dialog.row ? "Edit charger/accessory" : "Add charger/accessory"} onClose={close}
          defs={[modelPicker(items, "charger_accessory", dialog.row?.catalog_item_id, "Charger/accessory (from the Chargers/Accessories list)"), ...deviceFields.map((f) => (f.name === "fitted_on" ? { ...f, label: "Date given or sold" } : f.name === "serial_number" ? { ...f, label: "Serial number" } : f))]}
          initial={dialog.row || { ...blankDevice, device_type: "charger_accessory" }} adjust={fillFromList(items)}
          onSave={(v) => (dialog.row ? api(`${base}/devices/${dialog.row.id}`, { method: "PUT", body: withListId(v) }) : api(`${base}/devices`, { body: withListId(v) })).then(reload)} />
      )}
      {dialog?.kind === "trial" && (
        <FormDialog title={dialog.row ? "Trial" : "Add trial"} defs={[aidPicker(dialog.row?.catalog_item_id), ...trialFields]} adjust={fillFromList(items)} initial={dialog.row || { device_type: "hearing_aid", catalog_item_id: null, model: "", product_code: "", bar_code: "", serial_number: "", ear: "", device: "", start_date: today(), end_date: null, result: "", notes: "" }} onClose={close}
          onSave={(v) => (dialog.row ? api(`${base}/trials/${dialog.row.id}`, { method: "PUT", body: withListId(v) }) : api(`${base}/trials`, { body: withListId(v) })).then(reload)} />
      )}
      {dialog?.kind === "tuning" && (
        <FormDialog
          title={dialog.row.session ? "Fine-tuning session" : "Add fine tuning"}
          defs={tuningFields}
          initial={dialog.row.session || { session_date: today(), comment: "" }}
          onClose={close}
          onSave={(v) => {
            const path = `${base}/trials/${dialog.row.trial.id}/fine-tunings`;
            return (dialog.row.session ? api(`${path}/${dialog.row.session.id}`, { method: "PUT", body: v }) : api(path, { body: v })).then(reload);
          }}
        />
      )}
      {dialog?.kind === "visit" && (
        <FormDialog title={dialog.row ? "Edit visit" : "Add visit"} defs={visitFields} initial={dialog.row || { visit_date: today(), purpose: "", notes: "" }} onClose={close}
          onSave={(v) => (dialog.row ? api(`${base}/visits/${dialog.row.id}`, { method: "PUT", body: v }) : api(`${base}/visits`, { body: v })).then(reload)} />
      )}
      {user.is_main_admin && (
        <div className="danger-zone">
          <button className="danger" onClick={removePatient}>Delete patient</button>
        </div>
      )}

      {dialog?.kind === "history" && <ChangeHistory base={base} name={p.name} onClose={close} />}
      {dialog?.kind === "report" && <ReportUpload base={base} onClose={close} onDone={reload} />}
    </>
  );
}

function ReportUpload({ base, onClose, onDone }: { base: string; onClose: () => void; onDone: () => void }) {
  const [title, setTitle] = useState("");
  const [date, setDate] = useState(today());
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="overlay" role="dialog" aria-modal="true" aria-label="Upload report">
      <form
        className="dialog"
        onSubmit={async (e) => {
          e.preventDefault();
          if (!file) return;
          const form = new FormData();
          form.append("title", title);
          if (date) form.append("report_date", date);
          form.append("file", file);
          setBusy(true);
          try {
            await api(`${base}/reports`, { form });
            onDone();
            onClose();
          } catch (err: any) {
            setError(err.message);
            setBusy(false);
          }
        }}
      >
        <h2>Upload report</h2>
        <div className="grid">
          <label><span>Title *</span><input value={title} onChange={(e) => setTitle(e.target.value)} required placeholder="e.g. Pure tone audiometry" /></label>
          <label><span>Report date</span><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
          <label className="wide"><span>File (PDF, image or Word, up to 20 MB) *</span>
            <input type="file" accept=".pdf,.jpg,.jpeg,.png,.webp,.doc,.docx" onChange={(e) => setFile(e.target.files?.[0] || null)} required />
          </label>
        </div>
        {error && <p className="error">{error}</p>}
        <div className="actions">
          <button type="button" className="secondary" onClick={onClose}>Cancel</button>
          <button type="submit" disabled={busy}>{busy ? "Uploading…" : "Upload"}</button>
        </div>
      </form>
    </div>
  );
}

const fmtDateTime = (d: string) =>
  new Date(d).toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });

// Read-only list of everything added to or changed on the patient record, oldest first.
function ChangeHistory({ base, name, onClose }: { base: string; name: string; onClose: () => void }) {
  const { data, error } = useLoad<any[]>(() => api(`${base}/history`), [base]);
  return (
    <div className="overlay" role="dialog" aria-modal="true" aria-label="Change history">
      <div className="dialog wide">
        <h2>Change history for {name}</h2>
        <p className="muted">Oldest first. This record is kept by the system and cannot be edited.</p>
        {error && <p className="error">{error}</p>}
        {data && data.length === 0 && <p>No changes have been recorded yet. Changes made before this feature was added are not shown.</p>}
        <ol className="changes">
          {data?.map((e) => (
            <li key={e.id}>
              <div className="when">
                <b>{fmtDateTime(e.at)}</b> by {e.user_name}
              </div>
              <div>
                <span className={`tag change-${e.action}`}>{label(e.action)}</span> <b>{e.section}</b>
                {e.item && <span className="muted"> {e.item}</span>}
              </div>
              {e.changes.length > 0 && (
                <table>
                  <thead><tr><th>Field</th><th>Before</th><th>After</th></tr></thead>
                  <tbody>
                    {e.changes.map((c: any, i: number) => (
                      <tr key={i}><td>{c.field}</td><td>{c.old || "—"}</td><td>{c.new || "—"}</td></tr>
                    ))}
                  </tbody>
                </table>
              )}
            </li>
          ))}
        </ol>
        <div className="actions">
          <button type="button" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  );
}
