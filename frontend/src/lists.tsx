// Admin lists: the models of hearing aids, implants, processors, ProAccessories (accessories of a
// processor) and chargers/accessories the clinic deals in.
// Staff pick from these when recording a patient's device. Only the main administrator sees this page.
import { useState } from "react";
import { api } from "./api";
import { useLoad } from "./ui";

export type CatalogItem = {
  id: number; kind: string; manufacturer: string; model: string; product_code: string; notes: string; active: boolean; fits: number[];
};

const LISTS: { kind: string; title: string; one: string; hint: string }[] = [
  { kind: "hearing_aid", title: "Devices", one: "device", hint: "Hearing aid models. Staff pick from this list in Add device and Add trial." },
  { kind: "implant", title: "Implants", one: "implant", hint: "Cochlear implant models. Staff pick from this list when adding an implant to a patient." },
  { kind: "processor", title: "Processors", one: "processor", hint: "Sound processor models. Each needs its own product code, because ProAccessories are linked to that code." },
  { kind: "pro_accessory", title: "ProAccessories", one: "ProAccessory", hint: "Accessories of a processor. Each ProAccessory is linked to one or more processor product codes. It can only be given with a processor that has one of those codes." },
  { kind: "charger_accessory", title: "Chargers/Accessories", one: "charger/accessory", hint: "Chargers and general accessories (not ProAccessories). Staff pick from this list in the Chargers/Accessories section of any patient." },
];

// "Cochlear Nucleus 8": how a model is shown in pick lists and on the patient record.
export const itemName = (i: { manufacturer: string; model: string }) => [i.manufacturer, i.model].filter(Boolean).join(" ");

export function AdminLists() {
  const [kind, setKind] = useState("hearing_aid");
  const { data, error, reload } = useLoad<CatalogItem[]>(() => api("/catalog?include_retired=true"), []);
  const [editing, setEditing] = useState<any>(null);
  const list = LISTS.find((l) => l.kind === kind)!;
  const rows = (data || []).filter((i) => i.kind === kind);
  const processors = (data || []).filter((i) => i.kind === "processor");
  const modelOf = (id: number) => processors.find((p) => p.id === id);
  return (
    <>
      <div className="bar">
        <h1>Admin lists</h1>
        <button onClick={() => setEditing({ kind, manufacturer: "", model: "", product_code: "", notes: "", active: true, fits: [] })}>Add {list.one}</button>
      </div>
      <div className="tabs" role="tablist">
        {LISTS.map((l) => (
          <button key={l.kind} role="tab" aria-selected={l.kind === kind} className={l.kind === kind ? "on" : ""} onClick={() => setKind(l.kind)}>
            {l.title} <span className="count">{(data || []).filter((i) => i.kind === l.kind && i.active).length}</span>
          </button>
        ))}
      </div>
      <p className="muted">{list.hint}</p>
      {error && <p className="error">{error}</p>}
      <table>
        <thead>
          <tr>
            <th>Manufacturer</th><th>Model</th><th>Product code</th>
            {kind === "pro_accessory" && <th>Linked to processor</th>}
            <th>Notes</th><th>Status</th><th></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((i) => (
            <tr key={i.id} className={i.active ? "" : "retired"}>
              <td>{i.manufacturer || "—"}</td>
              <td>{i.model}</td>
              <td>{i.product_code || "—"}</td>
              {kind === "pro_accessory" && <td>{i.fits.map((f) => modelOf(f)).filter(Boolean).map((m) => `${m!.product_code} (${m!.model})`).join(", ") || <span className="overdue">No processor linked</span>}</td>}
              <td>{i.notes}</td>
              <td>{i.active ? "In use" : "Retired"}</td>
              <td className="right"><button className="secondary small" onClick={() => setEditing(i)}>Edit</button></td>
            </tr>
          ))}
          {data && rows.length === 0 && <tr><td colSpan={kind === "pro_accessory" ? 7 : 6}>Nothing in this list yet. Press “Add {list.one}” to enter the first one.</td></tr>}
        </tbody>
      </table>
      {editing && <ItemForm item={editing} one={list.one} processors={processors} onClose={() => setEditing(null)} onDone={reload} />}
    </>
  );
}

function ItemForm({ item, one, processors, onClose, onDone }: { item: any; one: string; processors: CatalogItem[]; onClose: () => void; onDone: () => void }) {
  const [v, setV] = useState(item);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const isNew = !item.id;
  const toggle = (id: number) => setV({ ...v, fits: v.fits.includes(id) ? v.fits.filter((x: number) => x !== id) : [...v.fits, id] });
  // Retired processor models are offered only if this ProAccessory is already linked to them.
  const offered = processors.filter((p) => p.active || v.fits.includes(p.id));
  return (
    <div className="overlay" role="dialog" aria-modal="true" aria-label={isNew ? `Add ${one}` : `Edit ${one}`}>
      <form
        className="dialog"
        onSubmit={async (e) => {
          e.preventDefault();
          setError("");
          if (v.kind === "pro_accessory" && v.fits.length === 0) return setError("Tick at least one processor product code.");
          setBusy(true);
          const body = { kind: v.kind, manufacturer: v.manufacturer, model: v.model, product_code: v.product_code, notes: v.notes, active: v.active, fits: v.kind === "pro_accessory" ? v.fits : [] };
          try {
            if (isNew) await api("/catalog", { body });
            else await api(`/catalog/${item.id}`, { method: "PUT", body });
            onDone();
            onClose();
          } catch (err: any) {
            setError(err.message);
            setBusy(false);
          }
        }}
      >
        <h2>{isNew ? `Add ${one}` : `Edit ${itemName(item)}`}</h2>
        <div className="grid">
          <label htmlFor="c-manufacturer"><span>Manufacturer</span><input id="c-manufacturer" value={v.manufacturer} onChange={(e) => setV({ ...v, manufacturer: e.target.value })} placeholder="e.g. Cochlear, Phonak" /></label>
          <label htmlFor="c-model"><span>Model *</span><input id="c-model" value={v.model} onChange={(e) => setV({ ...v, model: e.target.value })} required /></label>
          <label htmlFor="c-code"><span>Product code{v.kind === "processor" && " *"}</span><input id="c-code" value={v.product_code} onChange={(e) => setV({ ...v, product_code: e.target.value })} required={v.kind === "processor"} /></label>
          <label htmlFor="c-notes" className="wide"><span>Notes</span><textarea id="c-notes" rows={2} value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></label>
        </div>
        {v.kind === "pro_accessory" && (
          <fieldset>
            <legend>Processor product codes this ProAccessory is linked to (at least one) *</legend>
            {offered.length === 0 && <p className="muted">Add the processor models to the Processors list first, then link them here.</p>}
            {offered.map((p) => (
              <label key={p.id} className="check">
                <input type="checkbox" checked={v.fits.includes(p.id)} onChange={() => toggle(p.id)} />
                <span><b>{p.product_code}</b> · {itemName(p)}{!p.active && " (retired)"}</span>
              </label>
            ))}
          </fieldset>
        )}
        {!isNew && (
          <label className="check">
            <input type="checkbox" checked={v.active} onChange={(e) => setV({ ...v, active: e.target.checked })} />
            <span>In use (untick to retire it: it stays on old patient records but is no longer offered)</span>
          </label>
        )}
        {error && <p className="error">{error}</p>}
        <div className="actions">
          <button type="button" className="secondary" onClick={onClose}>Cancel</button>
          <button type="submit" disabled={busy}>{busy ? "Saving…" : "Save"}</button>
        </div>
      </form>
    </div>
  );
}
