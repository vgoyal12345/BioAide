// Import existing patients from an Excel or CSV file: check the file first, then import.
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, downloadFile } from "./api";

type Row = { row: number; name: string; phone: string; status: "ready" | "imported" | "duplicate" | "error"; detail: string };
type Result = { saved: boolean; total: number; ready: number; imported: number; duplicates: number; errors: number; rows: Row[] };

const STATUS: Record<Row["status"], string> = { ready: "Ready", imported: "Imported", duplicate: "Already on record", error: "Needs fixing" };

export function ImportPatients() {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const send = async (save: boolean) => {
    if (!file) return;
    if (save && !window.confirm(`Import ${result?.ready} patients now?`)) return;
    setBusy(true);
    setError("");
    try {
      const form = new FormData();
      form.append("file", file);
      setResult(await api<Result>(`/patients/import?save=${save}`, { form }));
    } catch (e: any) {
      setError(e.message);
      setResult(null);
    } finally {
      setBusy(false);
    }
  };

  const problems = result?.rows.filter((r) => r.status === "error" || r.status === "duplicate") || [];
  const good = result?.rows.filter((r) => r.status === "ready" || r.status === "imported") || [];

  return (
    <>
      <p><Link to="/backoffice/patients">← All patients</Link></p>
      <div className="bar">
        <h1>Import patients from Excel</h1>
      </div>

      <div className="panel">
        <h2>1. Put your patient list in the template</h2>
        <p>
          Download the template, copy your existing patient list into it, one patient per row, and save it. Only
          the Name column is required. The device columns are optional, for a patient who already has a hearing aid
          or implant from the clinic.
        </p>
        <div>
          <button className="secondary" onClick={() => downloadFile("/patients/import/template", "bioaide-patient-import-template.xlsx").catch((e) => setError(e.message))}>
            Download the template
          </button>
        </div>
      </div>

      <div className="panel">
        <h2>2. Check the file</h2>
        <p>Nothing is saved at this step. You see what would be imported and what needs fixing.</p>
        <div className="searchrow">
          <label className="wide2">
            <span>Excel (.xlsx) or CSV file, up to 5,000 rows</span>
            <input type="file" accept=".xlsx,.csv" onChange={(e) => { setFile(e.target.files?.[0] || null); setResult(null); setError(""); }} />
          </label>
          <span />
          <button disabled={!file || busy} onClick={() => send(false)}>{busy && !result ? "Checking…" : "Check file"}</button>
        </div>
        {error && <p className="error">{error}</p>}
      </div>

      {result && (
        <div className="panel">
          <h2>{result.saved ? "Import finished" : "3. Review and import"}</h2>
          <div className="tiles compact">
            <div className="tile"><b>{result.saved ? result.imported : result.ready}</b><span>{result.saved ? "Patients imported" : "Ready to import"}</span></div>
            <div className={"tile" + (result.duplicates ? " due" : "")}><b>{result.duplicates}</b><span>Already on record, skipped</span></div>
            <div className={"tile" + (result.errors ? " due" : "")}><b>{result.errors}</b><span>Need fixing, skipped</span></div>
          </div>

          {!result.saved && (
            <>
              <p>
                {result.ready > 0
                  ? "Rows that are already on record or need fixing are left out. You can fix them in the file and import it again later: patients already imported will simply be skipped."
                  : "No rows are ready to import."}
              </p>
              <div>
                <button disabled={busy || result.ready === 0} onClick={() => send(true)}>
                  {busy ? "Importing…" : `Import ${result.ready} ${result.ready === 1 ? "patient" : "patients"}`}
                </button>
              </div>
            </>
          )}
          {result.saved && <p><Link className="button" to="/backoffice/patients">Open the patient list</Link></p>}

          {problems.length > 0 && (
            <>
              <h3>Rows left out</h3>
              <table>
                <thead><tr><th>Row in file</th><th>Name</th><th>Phone</th><th>Why</th><th>Detail</th></tr></thead>
                <tbody>
                  {problems.map((r) => (
                    <tr key={r.row}>
                      <td>{r.row}</td><td>{r.name || "—"}</td><td>{r.phone}</td>
                      <td><span className={`tag ${r.status === "error" ? "change-deleted" : "in_follow_up"}`}>{STATUS[r.status]}</span></td>
                      <td>{r.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
          {good.length > 0 && (
            <>
              <h3>{result.saved ? "Imported" : "Ready"}{good.length < (result.saved ? result.imported : result.ready) ? ` (first ${good.length} shown)` : ""}</h3>
              <table>
                <thead><tr><th>Row in file</th><th>Name</th><th>Phone</th><th>{result.saved ? "Patient ID" : "Status"}</th></tr></thead>
                <tbody>
                  {good.map((r) => (
                    <tr key={r.row}><td>{r.row}</td><td>{r.name}</td><td>{r.phone}</td><td>{result.saved ? r.detail : STATUS[r.status]}</td></tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      )}
    </>
  );
}
