// Export everything in the system. Main administrator only.
import { useState } from "react";
import { downloadFile } from "./api";

const stamp = () => new Date().toLocaleDateString("en-CA");

export function ExportData() {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const get = async (what: "data" | "reports", filename: string) => {
    setBusy(what);
    setError("");
    try {
      await downloadFile(`/export/${what}`, filename);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  };
  return (
    <>
      <div className="bar">
        <h1>Export data</h1>
      </div>
      <p className="muted">Only the main administrator can open this screen. The downloads contain patient details, so keep the files somewhere safe.</p>
      {error && <p className="error">{error}</p>}

      <div className="panel">
        <h2>All records, as one Excel file</h2>
        <p>
          One sheet each for patients, devices, trials, fine-tuning sessions, visits, the list of reports, leads, lead
          follow-ups, change history and users. Deleted patients and passwords are not included.
        </p>
        <div>
          <button disabled={!!busy} onClick={() => get("data", `bioaide-data-${stamp()}.xlsx`)}>
            {busy === "data" ? "Preparing…" : "Download all records (Excel)"}
          </button>
        </div>
      </div>

      <div className="panel">
        <h2>Uploaded report files, as one ZIP</h2>
        <p>Every report file that has been uploaded, in a folder per patient. This can be large and take a while.</p>
        <div>
          <button className="secondary" disabled={!!busy} onClick={() => get("reports", `bioaide-report-files-${stamp()}.zip`)}>
            {busy === "reports" ? "Preparing…" : "Download report files (ZIP)"}
          </button>
        </div>
      </div>
    </>
  );
}
