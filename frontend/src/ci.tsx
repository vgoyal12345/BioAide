// The four cochlear implant sections of a patient record: counselling, surgery, implants and
// processors (with their ProAccessories, the accessories of a processor). They appear once "Add" is pressed on the implant case.
import { Fragment, useState } from "react";
import { api, label } from "./api";
import { FieldDef, fmtDate, FormDialog, opts, today } from "./ui";
import { CatalogItem, itemName } from "./lists";

const OUTCOME: Record<string, string> = { "": "In progress", going_ahead: "Going ahead with implant", not_going_ahead: "Not going ahead" };
const OUTCOME_TAG: Record<string, string> = { "": "trial-active", going_ahead: "trial-bought", not_going_ahead: "trial-abandoned" };
// ProAccessories are matched to a processor on its product code, ignoring capitals and spaces around it.
const sameCode = (a?: string, b?: string) => !!a && !!b && a.trim().toLowerCase() === b.trim().toLowerCase();
const EARS = opts(["", "left", "right", "both"]);

const counsellingFields: FieldDef[] = [
  { name: "start_date", label: "Counselling start date", type: "date", required: true },
  { name: "end_date", label: "Counselling finish date", type: "date" },
  { name: "outcome", label: "Outcome", type: "select", options: opts(["", "going_ahead", "not_going_ahead"], OUTCOME) },
  { name: "notes", label: "Notes", type: "textarea", wide: true },
];
const sessionFields: FieldDef[] = [
  { name: "session_date", label: "Date of the session", type: "date", required: true },
  { name: "comment", label: "What was discussed", type: "textarea", wide: true },
];
const surgeryFields: FieldDef[] = [
  { name: "ci_hospital", label: "Hospital" },
  { name: "ci_hospital_type", label: "Hospital type", type: "select", options: opts(["", "private", "government"]) },
  { name: "ci_city", label: "City of surgery" },
  { name: "ci_surgery_date", label: "Surgery date", type: "date" },
];

// The "pick the model from the admin list" drop-down. Every device and trial must be picked from
// its list. `row` is the record being edited, if any: a record typed by hand before this rule may
// stay as it is, and a retired model is offered only to the record that already uses it.
export function modelPicker(items: CatalogItem[], kind: string, row: any, text: string): FieldDef {
  const current = row?.catalog_item_id;
  const typedEarlier = !!row && current == null;
  const choices = items.filter((i) => i.kind === kind && (i.active || i.id === current));
  const blank = typedEarlier
    ? "Typed by hand earlier (kept as it is)"
    : choices.length ? "Choose from the list" : "Nothing in this list yet. The main administrator adds models under Admin lists.";
  return {
    name: "catalog_item_id", label: text, type: "select", wide: true, required: !typedEarlier,
    options: [{ value: "", label: blank }, ...choices.map((i) => ({ value: String(i.id), label: itemName(i) + (i.product_code ? ` (${i.product_code})` : "") + (i.active ? "" : " (retired)") }))],
  };
}
// Model and product code are filled from the list, not typed.
export const fromList = (f: FieldDef): FieldDef => (f.name === "model" || f.name === "product_code" ? { ...f, readOnly: true, label: `${f.label} (from the list)` } : f);
// When a model is picked, its name and product code are filled in.
export const fillFromList = (items: CatalogItem[], nameField = "model") => (prev: any, next: any) => {
  if (String(next.catalog_item_id ?? "") === String(prev.catalog_item_id ?? "")) return next;
  const item = items.find((i) => String(i.id) === String(next.catalog_item_id));
  if (!item) return next;
  return nameField === "model" ? { ...next, model: itemName(item), product_code: item.product_code } : { ...next, [nameField]: itemName(item) };
};
export const withListId = (v: any) => ({ ...v, catalog_item_id: v.catalog_item_id ? Number(v.catalog_item_id) : null });

const deviceFields = (pick: FieldDef, fitted: string): FieldDef[] => [
  pick,
  fromList({ name: "model", label: "Model" }),
  fromList({ name: "product_code", label: "Product code" }),
  { name: "bar_code", label: "Box bar code" },
  { name: "serial_number", label: "Device serial number" },
  { name: "ear", label: "Ear", type: "select", options: EARS },
  { name: "fitted_on", label: fitted, type: "date" },
  { name: "warranty_until", label: "Warranty until", type: "date" },
  { name: "next_service_on", label: "Next service date", type: "date" },
  { name: "notes", label: "Notes", type: "textarea", wide: true },
];
const blankDevice = (device_type: string) => ({
  device_type, catalog_item_id: null, model: "", product_code: "", bar_code: "", serial_number: "", ear: "",
  fitted_on: null, warranty_until: null, next_service_on: null, notes: "",
});

type Dialog = null | { kind: "counselling" | "session" | "surgery" | "implant" | "processor" | "pro_accessory"; row?: any };

// `active` is true for a cochlear implant patient. For anyone else the sections are shown only if
// earlier implant records exist, and then nothing new can be added.
export function ImplantCase({ p, base, reload, catalog, active }: { p: any; base: string; reload: () => void; catalog: CatalogItem[]; active: boolean }) {
  const [dialog, setDialog] = useState<Dialog>(null);
  const close = () => setDialog(null);
  const save = (path: string, row: any, body: any) => (row ? api(`${path}/${row.id}`, { method: "PUT", body }) : api(path, { body })).then(reload);

  const implants = p.devices.filter((d: any) => d.device_type === "cochlear_implant");
  const processors = p.devices.filter((d: any) => d.device_type === "processor");
  if (!active && !implants.length && !processors.length && !p.counsellings.length && !p.ci_hospital && !p.ci_surgery_date) return null;
  const proAccessoryChoices = (proc: any, current?: number | null) =>
    catalog.filter((i) => i.kind === "pro_accessory" && (i.active || i.id === current) && i.fits.some((f) => sameCode(catalog.find((c) => c.id === f)?.product_code, proc.product_code)));
  const deviceRow = (d: any, kind: "implant" | "processor") => (
    <>
      <td>{[d.model || label(d.device_type), d.ear].filter(Boolean).join(" · ")}{d.product_code && <div className="muted">Product code {d.product_code}</div>}</td>
      <td>{d.serial_number || "—"}</td>
      <td>{fmtDate(d.fitted_on)}</td>
      <td className={d.warranty_until && d.warranty_until < today() ? "muted" : ""}>{fmtDate(d.warranty_until)}</td>
      <td className={d.next_service_on && d.next_service_on <= today() ? "overdue" : ""}>{fmtDate(d.next_service_on)}</td>
      <td className="right"><button className="secondary small" onClick={() => setDialog({ kind, row: d })}>Edit</button></td>
    </>
  );

  return (
    <section className="implant-case" aria-label="Cochlear implant case">
      <div className="bar">
        <h2>Cochlear implant case</h2>
        <span className="muted">{active ? "Counselling, surgery, implants and processors for this patient" : "Earlier records. The patient type has since been changed, so nothing new can be added here."}</span>
      </div>

      <div className="bar sub-bar">
        <h3>1. Counselling</h3>
        {active && <button onClick={() => setDialog({ kind: "counselling" })}>Add counselling</button>}
      </div>
      <table>
        <thead><tr><th>Started</th><th>Finished</th><th>Outcome</th><th>Notes</th><th></th></tr></thead>
        <tbody>
          {p.counsellings.map((c: any) => (
            <Fragment key={c.id}>
              <tr className="has-sub">
                <td>{fmtDate(c.start_date)}</td>
                <td>{fmtDate(c.end_date)}</td>
                <td><span className={`tag ${OUTCOME_TAG[c.outcome]}`}>{OUTCOME[c.outcome]}</span></td>
                <td>{c.notes}</td>
                <td className="right"><button className="secondary small" onClick={() => setDialog({ kind: "counselling", row: c })}>{c.outcome ? "Edit" : "Record outcome"}</button></td>
              </tr>
              <tr className="sub">
                <td colSpan={5}>
                  <div className="tunings">
                    <div className="tunings-head">
                      <b>Sessions</b>
                      <span className="muted">{c.sessions.length === 0 ? "No sessions yet" : `${c.sessions.length} ${c.sessions.length === 1 ? "session" : "sessions"}`}</span>
                      {active && <button className="secondary small" onClick={() => setDialog({ kind: "session", row: { counselling: c } })}>Add session</button>}
                    </div>
                    {c.sessions.length > 0 && (
                      <ol>
                        {c.sessions.map((s: any) => (
                          <li key={s.id}>
                            <span className="when">{fmtDate(s.session_date)}</span>
                            <span className="what">{s.comment || <span className="muted">No comment</span>}</span>
                            <span className="muted">{s.done_by}</span>
                            <button className="link" onClick={() => setDialog({ kind: "session", row: { counselling: c, session: s } })}>Edit</button>
                          </li>
                        ))}
                      </ol>
                    )}
                  </div>
                </td>
              </tr>
            </Fragment>
          ))}
          {p.counsellings.length === 0 && <tr><td colSpan={5}>No counselling recorded.</td></tr>}
        </tbody>
      </table>

      <div className="bar sub-bar">
        <h3>2. Surgery details</h3>
        <button className="secondary" onClick={() => setDialog({ kind: "surgery" })}>Edit</button>
      </div>
      <dl className="facts">
        <div><dt>Hospital</dt><dd>{p.ci_hospital || "—"} {p.ci_hospital_type && `(${p.ci_hospital_type})`}</dd></div>
        <div><dt>City</dt><dd>{p.ci_city || "—"}</dd></div>
        <div><dt>Surgery date</dt><dd>{fmtDate(p.ci_surgery_date)}</dd></div>
      </dl>

      <div className="bar sub-bar">
        <h3>3. Implants</h3>
        {active && <button onClick={() => setDialog({ kind: "implant" })}>Add implant</button>}
      </div>
      <table>
        <thead><tr><th>Implant</th><th>Serial number</th><th>Implanted</th><th>Warranty until</th><th>Next service</th><th></th></tr></thead>
        <tbody>
          {implants.map((d: any) => <tr key={d.id}>{deviceRow(d, "implant")}</tr>)}
          {implants.length === 0 && <tr><td colSpan={6}>No implants recorded.</td></tr>}
        </tbody>
      </table>

      <div className="bar sub-bar">
        <h3>4. Processors</h3>
        {active && <button onClick={() => setDialog({ kind: "processor" })}>Add processor</button>}
      </div>
      <table>
        <thead><tr><th>Processor</th><th>Serial number</th><th>Given</th><th>Warranty until</th><th>Next service</th><th></th></tr></thead>
        <tbody>
          {processors.map((d: any) => (
            <Fragment key={d.id}>
              <tr className="has-sub">{deviceRow(d, "processor")}</tr>
              <tr className="sub">
                <td colSpan={6}>
                  <div className="tunings">
                    <div className="tunings-head">
                      <b>ProAccessories</b>
                      <span className="muted">{d.pro_accessories.length === 0 ? "None yet" : `${d.pro_accessories.length} recorded`}</span>
                      {active && <button className="secondary small" onClick={() => setDialog({ kind: "pro_accessory", row: { processor: d } })}>Add ProAccessory</button>}
                    </div>
                    {d.pro_accessories.length > 0 && (
                      <ol>
                        {d.pro_accessories.map((a: any) => (
                          <li key={a.id}>
                            <span className="when">{fmtDate(a.given_on)}</span>
                            <span className="what">{a.name}{a.quantity > 1 && ` × ${a.quantity}`}{a.notes && <span className="muted"> · {a.notes}</span>}</span>
                            <span></span>
                            <button className="link" onClick={() => setDialog({ kind: "pro_accessory", row: { processor: d, proAccessory: a } })}>Edit</button>
                          </li>
                        ))}
                      </ol>
                    )}
                  </div>
                </td>
              </tr>
            </Fragment>
          ))}
          {processors.length === 0 && <tr><td colSpan={6}>No processors recorded.</td></tr>}
        </tbody>
      </table>

      {dialog?.kind === "counselling" && (
        <FormDialog title={dialog.row ? "Counselling" : "Add counselling"} defs={counsellingFields} onClose={close}
          initial={dialog.row || { start_date: today(), end_date: null, outcome: "", notes: "" }}
          onSave={(v) => save(`${base}/counsellings`, dialog.row, v)} />
      )}
      {dialog?.kind === "session" && (
        <FormDialog title={dialog.row.session ? "Counselling session" : "Add counselling session"} defs={sessionFields} onClose={close}
          initial={dialog.row.session || { session_date: today(), comment: "" }}
          onSave={(v) => save(`${base}/counsellings/${dialog.row.counselling.id}/sessions`, dialog.row.session, v)} />
      )}
      {dialog?.kind === "surgery" && (
        <FormDialog title="Surgery details" defs={surgeryFields} initial={p} onClose={close}
          onSave={(v) => api(base, { method: "PUT", body: v }).then(reload)} />
      )}
      {dialog?.kind === "implant" && (
        <FormDialog title={dialog.row ? "Edit implant" : "Add implant"} onClose={close}
          defs={deviceFields(modelPicker(catalog, "implant", dialog.row, "Implant model (from the Implants list)"), "Date implanted")}
          initial={dialog.row || blankDevice("cochlear_implant")} adjust={fillFromList(catalog)}
          onSave={(v) => save(`${base}/devices`, dialog.row, withListId(v))} />
      )}
      {dialog?.kind === "processor" && (
        <FormDialog title={dialog.row ? "Edit processor" : "Add processor"} onClose={close}
          defs={deviceFields(modelPicker(catalog, "processor", dialog.row, "Processor model (from the Processors list)"), "Date given")}
          initial={dialog.row || blankDevice("processor")} adjust={fillFromList(catalog)}
          onSave={(v) => save(`${base}/devices`, dialog.row, withListId(v))} />
      )}
      {dialog?.kind === "pro_accessory" && (() => {
        const proc = dialog.row.processor;
        const acc = dialog.row.proAccessory;
        const choices = proAccessoryChoices(proc, acc?.catalog_item_id);
        if (choices.length === 0)
          return (
            <div className="overlay" role="dialog" aria-modal="true" aria-label="Add ProAccessory">
              <div className="dialog">
                <h2>No ProAccessories for this processor</h2>
                <p>
                  {proc.product_code
                    ? `No ProAccessory in the ProAccessories list is linked to processor product code ${proc.product_code}. The main administrator can link one under Admin lists.`
                    : "This processor has no product code. Edit the processor and enter its product code first; ProAccessories are matched to that code."}
                </p>
                <div className="actions"><button type="button" onClick={close}>Close</button></div>
              </div>
            </div>
          );
        const defs: FieldDef[] = [
          {
            name: "catalog_item_id", label: `ProAccessory for processor product code ${proc.product_code}`, type: "select", wide: true, required: true,
            options: [{ value: "", label: "Choose a ProAccessory" }, ...choices.map((i) => ({ value: String(i.id), label: itemName(i) + (i.product_code ? ` (${i.product_code})` : "") }))],
          },
          { name: "quantity", label: "Quantity", type: "number" },
          { name: "given_on", label: "Date given", type: "date" },
          { name: "notes", label: "Notes", type: "textarea", wide: true },
        ];
        return (
          <FormDialog title={acc ? "Edit ProAccessory" : "Add ProAccessory"} defs={defs} onClose={close}
            initial={acc || { catalog_item_id: null, name: "", quantity: 1, given_on: today(), notes: "" }}
            onSave={(v) => save(`${base}/devices/${proc.id}/pro-accessories`, acc, { ...withListId(v), quantity: v.quantity || 1 })} />
        );
      })()}
    </section>
  );
}
