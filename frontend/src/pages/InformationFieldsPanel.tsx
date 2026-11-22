import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  createInformationField,
  errorMessage,
  listInformationFields,
  setInformationFieldValue,
  updateInformationField,
} from "../lib/api";
import type {
  DashboardRole,
  InformationAudience,
  InformationField,
  InformationFieldType,
} from "../types/api";

const TYPE_LABEL: Record<InformationFieldType, string> = {
  SHORT_TEXT: "Short text",
  LONG_TEXT: "Long text",
  PHONE: "Phone",
  EMAIL: "Email",
  URL: "Web link",
  BOOLEAN: "Yes / no",
  DATE: "Date",
};

const AUDIENCE_LABEL: Record<InformationAudience, string> = {
  ALL: "Everyone",
  RESIDENTS: "Residents",
  STAFF: "Staff",
  MANAGERS: "Managers only",
};

function slug(label: string): string {
  return label
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 60);
}

function safeHref(value: string): string | null {
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:" ? url.href : null;
  } catch {
    return null;
  }
}

function DisplayValue({ field }: { field: InformationField }) {
  const value = field.value ?? "";
  if (field.field_type === "BOOLEAN") return <>{value === "true" ? "Yes" : "No"}</>;
  if (field.field_type === "URL") {
    const href = safeHref(value);
    return href ? <a href={href} target="_blank" rel="noopener noreferrer">{value}</a> : <>{value}</>;
  }
  if (field.field_type === "EMAIL") return <a href={`mailto:${encodeURIComponent(value).replace(/%40/g, "@")}`}>{value}</a>;
  return <>{value}</>;
}

function ValueInput({
  field,
  value,
  onChange,
}: {
  field: InformationField;
  value: string;
  onChange: (value: string) => void;
}) {
  const label = `${field.label} value`;
  if (field.field_type === "LONG_TEXT") {
    return <textarea aria-label={label} value={value} rows={3} maxLength={4000} onChange={(event) => onChange(event.target.value)} />;
  }
  if (field.field_type === "BOOLEAN") {
    return (
      <select aria-label={label} value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">Not set</option>
        <option value="true">Yes</option>
        <option value="false">No</option>
      </select>
    );
  }
  const type = field.field_type === "DATE" ? "date" : field.field_type === "EMAIL" ? "email" : field.field_type === "URL" ? "url" : field.field_type === "PHONE" ? "tel" : "text";
  return <input aria-label={label} type={type} value={value} maxLength={4000} onChange={(event) => onChange(event.target.value)} />;
}

function ManagerRow({
  organizationId,
  field,
  onSaved,
}: {
  organizationId: number;
  field: InformationField;
  onSaved: () => void;
}) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [value, setValue] = useState(field.value ?? "");
  const [label, setLabel] = useState(field.label);
  const [audience, setAudience] = useState<InformationAudience>(field.audience);
  const [required, setRequired] = useState(field.is_required);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setValue(field.value ?? "");
    setLabel(field.label);
    setAudience(field.audience);
    setRequired(field.is_required);
  }, [field]);

  async function run(action: (token: string) => Promise<unknown>) {
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setBusy(true);
    setError("");
    try {
      await action(token);
      onSaved();
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) invalidateSession();
      else setError(errorMessage(reason, "The change couldn’t be saved."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="phase-nine-record-item" aria-label={field.label}>
      <div className="phase-nine-record-row">
        <div>
          <strong>{field.label}</strong>
          <span>
            {TYPE_LABEL[field.field_type]} · {AUDIENCE_LABEL[field.audience]}
            {field.is_required ? " · Required" : ""}
            {field.is_archived ? " · Archived" : ""}
            {field.missing_required ? " · Needs a value" : ""}
          </span>
        </div>
        <div className="phase-nine-row-actions">
          <button
            className="phase-nine-text-button"
            type="button"
            disabled={busy}
            onClick={() => void run((token) => updateInformationField(organizationId, token, field.id, { is_archived: !field.is_archived }))}
          >
            {field.is_archived ? "Restore" : "Archive"}
          </button>
        </div>
      </div>
      <details className="phase-nine-record-editor">
        <summary>Edit value and settings</summary>
        <div className="phase-nine-form">
          <label className="phase-nine-field"><span>Value</span><ValueInput field={field} value={value} onChange={setValue} /></label>
          <label className="phase-nine-field"><span>Label</span><input value={label} maxLength={120} onChange={(event) => setLabel(event.target.value)} /></label>
          <label className="phase-nine-field">
            <span>Visible to</span>
            <select value={audience} onChange={(event) => setAudience(event.target.value as InformationAudience)}>
              {(Object.keys(AUDIENCE_LABEL) as InformationAudience[]).map((key) => <option key={key} value={key}>{AUDIENCE_LABEL[key]}</option>)}
            </select>
          </label>
          <label className="phase-nine-check"><input type="checkbox" checked={required} onChange={(event) => setRequired(event.target.checked)} /><span>Required</span></label>
          <div className="phase-nine-form-actions">
            <button
              className="button button-quiet"
              type="button"
              disabled={busy || !label.trim()}
              onClick={() =>
                void run(async (token) => {
                  await updateInformationField(organizationId, token, field.id, {
                    label: label.trim(),
                    audience,
                    is_required: required,
                  });
                  await setInformationFieldValue(organizationId, token, field.id, value.trim() || null);
                })
              }
            >
              Save field
            </button>
          </div>
        </div>
        {error && <p className="form-alert" role="alert">{error}</p>}
      </details>
    </article>
  );
}

export function InformationFieldsPanel({
  organizationId,
  role,
}: {
  organizationId: number;
  role: DashboardRole;
}) {
  const { getAccessToken, invalidateSession } = useAuth();
  const manager = role === "MANAGER";
  const [fields, setFields] = useState<InformationField[] | null>(null);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [label, setLabel] = useState("");
  const [fieldType, setFieldType] = useState<InformationFieldType>("SHORT_TEXT");
  const [audience, setAudience] = useState<InformationAudience>("ALL");
  const [required, setRequired] = useState(false);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState("");

  const refresh = useCallback(() => setReload((value) => value + 1), []);

  useEffect(() => {
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    const controller = new AbortController();
    listInformationFields(organizationId, token, manager, controller.signal)
      .then((value) => {
        setFields(value);
        setError("");
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        if (reason instanceof ApiError && reason.status === 401) invalidateSession();
        else setError(errorMessage(reason, "Additional details couldn’t be loaded."));
      });
    return () => controller.abort();
  }, [organizationId, manager, reload, getAccessToken, invalidateSession]);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    const key = slug(label);
    if (!key) {
      setFormError("Use letters or numbers in the label.");
      return;
    }
    setBusy(true);
    setFormError("");
    try {
      await createInformationField(organizationId, token, {
        key,
        label: label.trim(),
        description: null,
        field_type: fieldType,
        is_required: required,
        audience,
      });
      setLabel("");
      setRequired(false);
      refresh();
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) invalidateSession();
      else setFormError(errorMessage(reason, "The field couldn’t be created."));
    } finally {
      setBusy(false);
    }
  }

  if (!manager && (!fields || fields.length === 0) && !error) return null;

  return (
    <section className="phase-nine-page" aria-labelledby="custom-fields-title">
      <div className="phase-nine-panel">
        <div className="phase-nine-panel-heading">
          <div>
            <h2 id="custom-fields-title">Additional details</h2>
            {manager && <p>Add organization-specific facts such as Wi-Fi, parking or house rules. Archiving a field hides it but keeps its value.</p>}
          </div>
        </div>
        {error && <p className="form-alert" role="alert">{error}</p>}
        {manager ? (
          <>
            <form className="phase-nine-form" onSubmit={create} aria-label="Add a detail">
              <label className="phase-nine-field"><span>Label</span><input value={label} maxLength={120} onChange={(event) => setLabel(event.target.value)} required /></label>
              <label className="phase-nine-field">
                <span>Type</span>
                <select value={fieldType} onChange={(event) => setFieldType(event.target.value as InformationFieldType)}>
                  {(Object.keys(TYPE_LABEL) as InformationFieldType[]).map((key) => <option key={key} value={key}>{TYPE_LABEL[key]}</option>)}
                </select>
              </label>
              <label className="phase-nine-field">
                <span>Visible to</span>
                <select value={audience} onChange={(event) => setAudience(event.target.value as InformationAudience)}>
                  {(Object.keys(AUDIENCE_LABEL) as InformationAudience[]).map((key) => <option key={key} value={key}>{AUDIENCE_LABEL[key]}</option>)}
                </select>
              </label>
              <label className="phase-nine-check"><input type="checkbox" checked={required} onChange={(event) => setRequired(event.target.checked)} /><span>Required</span></label>
              <div className="phase-nine-form-actions"><button className="button button-quiet" type="submit" disabled={busy || !label.trim()}>Add detail</button></div>
            </form>
            {formError && <p className="form-alert" role="alert">{formError}</p>}
            <div className="phase-nine-record-list">
              {fields?.map((field) => (
                <ManagerRow key={field.id} organizationId={organizationId} field={field} onSaved={refresh} />
              ))}
              {fields?.length === 0 && <p className="members-empty">No additional details yet.</p>}
            </div>
          </>
        ) : (
          <dl className="custom-field-list">
            {fields?.map((field) => (
              <div key={field.id}>
                <dt>{field.label}</dt>
                <dd><DisplayValue field={field} /></dd>
              </div>
            ))}
          </dl>
        )}
      </div>
    </section>
  );
}
