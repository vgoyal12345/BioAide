// Shared building blocks: form fields, a pop-up form, and a hook for loading data.
import { ReactNode, useCallback, useEffect, useState } from "react";
import { label } from "./api";

export function useLoad<T>(loader: () => Promise<T>, deps: any[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const reload = useCallback(() => {
    setError("");
    loader().then(setData).catch((e) => setError(e.message));
  }, deps);
  useEffect(reload, [reload]);
  return { data, error, reload };
}

export type FieldDef = {
  name: string;
  label: string;
  type?: "text" | "date" | "number" | "select" | "textarea" | "checkbox" | "email" | "tel" | "password";
  options?: { value: string; label: string }[];
  required?: boolean;
  wide?: boolean;
  readOnly?: boolean; // shown but not typed into: the value comes from somewhere else
};

export function Fields({ defs, values, onChange }: { defs: FieldDef[]; values: any; onChange: (v: any) => void }) {
  const set = (name: string, value: any) => onChange({ ...values, [name]: value });
  return (
    <div className="grid">
      {defs.map((f) => {
        const v = values[f.name];
        const id = `f-${f.name}`;
        let input: ReactNode;
        if (f.type === "select")
          input = (
            <select id={id} value={v ?? ""} onChange={(e) => set(f.name, e.target.value)} required={f.required}>
              {f.options!.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          );
        else if (f.type === "textarea")
          input = <textarea id={id} rows={3} value={v ?? ""} onChange={(e) => set(f.name, e.target.value)} />;
        else if (f.type === "checkbox")
          input = <input id={id} type="checkbox" checked={!!v} onChange={(e) => set(f.name, e.target.checked)} />;
        else if (f.type === "number")
          input = (
            <input
              id={id}
              type="number"
              value={v ?? ""}
              onChange={(e) => set(f.name, e.target.value === "" ? null : Number(e.target.value))}
            />
          );
        else if (f.type === "date")
          input = <input id={id} type="date" value={v ?? ""} onChange={(e) => set(f.name, e.target.value || null)} />;
        else
          input = (
            <input
              id={id}
              type={f.type || "text"}
              value={v ?? ""}
              onChange={(e) => set(f.name, e.target.value)}
              required={f.required}
              readOnly={f.readOnly}
            />
          );
        return (
          <label key={f.name} htmlFor={id} className={(f.wide ? "wide " : "") + (f.type === "checkbox" ? "check" : "")}>
            <span>
              {f.label}
              {f.required && " *"}
            </span>
            {input}
          </label>
        );
      })}
    </div>
  );
}

export function FormDialog(props: {
  title: string;
  defs: FieldDef[];
  initial: any;
  onSave: (values: any) => Promise<any>;
  onClose: () => void;
  saveLabel?: string;
  // Lets a form react to typing, e.g. copy the phone number into the WhatsApp field.
  adjust?: (previous: any, next: any) => any;
}) {
  const [values, setValuesRaw] = useState(props.initial);
  const setValues = (next: any) => setValuesRaw((prev: any) => (props.adjust ? props.adjust(prev, next) : next));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="overlay" role="dialog" aria-modal="true" aria-label={props.title}>
      <form
        className="dialog"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError("");
          try {
            await props.onSave(values);
            props.onClose();
          } catch (err: any) {
            setError(err.message);
            setBusy(false);
          }
        }}
      >
        <h2>{props.title}</h2>
        <Fields defs={props.defs} values={values} onChange={setValues} />
        {error && <p className="error">{error}</p>}
        <div className="actions">
          <button type="button" className="secondary" onClick={props.onClose}>
            Cancel
          </button>
          <button type="submit" disabled={busy}>
            {busy ? "Saving…" : props.saveLabel || "Save"}
          </button>
        </div>
      </form>
    </div>
  );
}

// WhatsApp follows the phone number until staff type a different WhatsApp number.
export const mirrorPhone = (prev: any, next: any) =>
  next.phone !== prev.phone && (prev.whatsapp === "" || prev.whatsapp === prev.phone) ? { ...next, whatsapp: next.phone } : next;

export const opts = (values: string[], labels?: Record<string, string>) =>
  values.map((v) => ({
    value: v,
    label: labels?.[v] ?? (v ? label(v) : "—"),
  }));

export const fmtDate = (d?: string | null) =>
  d ? new Date(d.length === 10 ? d + "T00:00:00" : d).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }) : "—";

export const today = () => new Date().toLocaleDateString("en-CA");
