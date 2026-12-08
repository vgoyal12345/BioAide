// Trial lists across all patients: active (no result yet) and abandoned.
import { Link } from "react-router-dom";
import { api } from "./api";
import { fmtDate, today, useLoad } from "./ui";
import { trialDevice } from "./patients";

const TITLES: Record<string, [string, string]> = {
  active: ["Active trials", "Patients who have a device on trial now. Record the result on the patient when the trial ends."],
  abandoned: ["Abandoned trials", "Trials that ended without a purchase."],
};

export function Trials({ status }: { status: "active" | "abandoned" }) {
  const { data, error } = useLoad<any[]>(() => api(`/trials?status=${status}`), [status]);
  const [title, hint] = TITLES[status];
  return (
    <>
      <div className="bar">
        <h1>{title}</h1>
        {data && <span className="muted">{data.length} {data.length === 1 ? "trial" : "trials"}</span>}
      </div>
      <p className="muted">{hint}</p>
      {error && <p className="error">{error}</p>}
      <table>
        <thead>
          <tr><th>Patient</th><th>Phone</th><th>Device on trial</th><th>Serial number</th><th>Started</th><th>{status === "active" ? "Due to finish" : "Finished"}</th><th>Fine tuning</th><th>Notes</th></tr>
        </thead>
        <tbody>
          {data?.map((t) => (
            <tr key={t.id}>
              <td><Link to={`/backoffice/patients/${t.patient_id}`}>{t.patient_name}</Link> <span className="tag">{t.patient_code}</span></td>
              <td>{t.patient_phone}</td>
              <td>{trialDevice(t)}</td>
              <td>{t.serial_number || "—"}</td>
              <td>{fmtDate(t.start_date)}</td>
              <td className={status === "active" && t.end_date && t.end_date < today() ? "overdue" : ""}>{fmtDate(t.end_date)}</td>
              <td>
                {t.fine_tunings.length === 0 ? <span className="muted">None</span> : (
                  <>
                    {t.fine_tunings.length} {t.fine_tunings.length === 1 ? "session" : "sessions"}
                    <div className="muted">last {fmtDate(t.fine_tunings[t.fine_tunings.length - 1].session_date)}</div>
                  </>
                )}
              </td>
              <td>{t.notes}</td>
            </tr>
          ))}
          {data && data.length === 0 && <tr><td colSpan={8}>{status === "active" ? "No trials are running." : "No abandoned trials."}</td></tr>}
        </tbody>
      </table>
    </>
  );
}
