import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Camera, CheckCircle2, MapPin, QrCode, RefreshCw, X } from "lucide-react";
import type { Navigate } from "../App";
import { ApiError, getPublicReportTarget, submitPublicReport } from "../lib/api";
import type { PublicReportReceipt, PublicReportTarget } from "../types/api";

const CATEGORY_LABELS: Record<string, string> = {
  GENERAL: "General",
  PLUMBING: "Plumbing / water",
  ELECTRICAL: "Electrical / lights",
  CARPENTRY: "Doors, windows, furniture",
  HVAC: "AC / heating / fans",
  APPLIANCE: "Appliance",
  CLEANING: "Cleaning",
  SAFETY: "Safety hazard",
  SECURITY: "Security / locks",
  OTHER: "Something else",
};

const MAX_PHOTO_BYTES = 10 * 1024 * 1024;

type Fields = {
  reporter_name: string;
  reporter_contact: string;
  category: string;
  title: string;
  description: string;
};

const EMPTY: Fields = {
  reporter_name: "",
  reporter_contact: "",
  category: "GENERAL",
  title: "",
  description: "",
};

function validate(fields: Fields): Partial<Record<keyof Fields, string>> {
  const errors: Partial<Record<keyof Fields, string>> = {};
  if (fields.reporter_name.trim().length < 2) errors.reporter_name = "Enter your name.";
  const contact = fields.reporter_contact.trim();
  const isEmail = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(contact);
  const isPhone = /^\+?[0-9 ()-]{7,20}$/.test(contact);
  if (!isEmail && !isPhone) errors.reporter_contact = "Enter a phone number or email so the team can reach you.";
  if (fields.title.trim().length < 3) errors.title = "Describe the problem in a few words.";
  if (!fields.description.trim()) errors.description = "Add a few details (where exactly, since when).";
  return errors;
}

/**
 * Public complaint form opened by scanning a room or asset QR code.
 * No account is needed: the report goes straight into the property team's
 * maintenance queue.
 */
export function QRScanPage({ token, navigate }: { token: string; navigate: Navigate }) {
  const [target, setTarget] = useState<
    | { status: "loading" }
    | { status: "error"; message: string }
    | { status: "ready"; data: PublicReportTarget }
  >({ status: "loading" });
  const [retry, setRetry] = useState(0);
  const [fields, setFields] = useState<Fields>(EMPTY);
  const [errors, setErrors] = useState<Partial<Record<keyof Fields | "photo", string>>>({});
  const [photo, setPhoto] = useState<File | null>(null);
  const [photoPreview, setPhotoPreview] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState("");
  const [receipt, setReceipt] = useState<PublicReportReceipt | null>(null);
  const honeypot = useRef<HTMLInputElement>(null);
  const photoInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    setTarget({ status: "loading" });
    getPublicReportTarget(token, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setTarget({ status: "ready", data });
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setTarget({
          status: "error",
          message:
            reason instanceof ApiError && reason.status === 404
              ? "This QR code is no longer active. Please contact the property team directly."
              : reason instanceof Error
                ? reason.message
                : "This QR code couldn’t be opened.",
        });
      });
    return () => controller.abort();
  }, [token, retry]);

  useEffect(() => {
    if (!photo) {
      setPhotoPreview(null);
      return;
    }
    const url = URL.createObjectURL(photo);
    setPhotoPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [photo]);

  function update<K extends keyof Fields>(key: K, value: Fields[K]) {
    setFields((current) => ({ ...current, [key]: value }));
    setErrors((current) => ({ ...current, [key]: undefined }));
  }

  function choosePhoto(file: File | undefined) {
    setErrors((current) => ({ ...current, photo: undefined }));
    if (!file) return;
    if (!/^image\/(jpeg|png|webp)$/.test(file.type)) {
      setErrors((current) => ({ ...current, photo: "Use a JPEG, PNG or WebP photo." }));
      return;
    }
    if (file.size > MAX_PHOTO_BYTES) {
      setErrors((current) => ({ ...current, photo: "That photo is larger than 10 MB." }));
      return;
    }
    setPhoto(file);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError("");
    const found = validate(fields);
    setErrors(found);
    if (Object.keys(found).length > 0) return;
    const body = new FormData();
    (Object.keys(fields) as (keyof Fields)[]).forEach((key) => body.append(key, fields[key].trim()));
    body.append("website", honeypot.current?.value ?? "");
    if (photo) body.append("photo", photo, photo.name);
    setSubmitting(true);
    try {
      setReceipt(await submitPublicReport(token, body));
    } catch (reason) {
      if (reason instanceof ApiError && reason.fields.length > 0) {
        const fieldErrors: Partial<Record<keyof Fields, string>> = {};
        reason.fields.forEach((item) => {
          if (item.field in EMPTY) fieldErrors[item.field as keyof Fields] = item.message;
        });
        setErrors(fieldErrors);
        setFormError("Check the highlighted fields.");
      } else if (reason instanceof ApiError && reason.status === 429) {
        setFormError("Too many reports from this device. Please wait a few minutes and try again.");
      } else {
        setFormError(reason instanceof Error ? reason.message : "Your report couldn’t be sent. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  function reportAnother() {
    setReceipt(null);
    setFields((current) => ({ ...EMPTY, reporter_name: current.reporter_name, reporter_contact: current.reporter_contact }));
    setPhoto(null);
  }

  return (
    <main className="public-report">
      <header className="public-report-brand">
        <a
          href="/"
          className="public-report-home"
          onClick={(event) => { event.preventDefault(); navigate("/"); }}
          aria-label="Harbour home"
        >
          <span className="public-report-mark" aria-hidden="true"><QrCode size={18} /></span>
          <span>Harbour</span>
        </a>
        <a
          href="/"
          className="back-home-link"
          onClick={(event) => { event.preventDefault(); navigate("/"); }}
        >
          <span aria-hidden="true">←</span> Home
        </a>
      </header>

      <section className="public-report-card" aria-live="polite">
        {target.status === "loading" && (
          <div className="public-report-state">
            <RefreshCw size={20} className="spin" aria-hidden="true" />
            <p>Opening this location…</p>
          </div>
        )}

        {target.status === "error" && (
          <div className="public-report-state">
            <h1>QR code not available</h1>
            <p>{target.message}</p>
            <button className="button button-primary" type="button" onClick={() => setRetry((n) => n + 1)}>
              <RefreshCw size={15} aria-hidden="true" /> Try again
            </button>
          </div>
        )}

        {target.status === "ready" && receipt && (
          <div className="public-report-state public-report-success">
            <CheckCircle2 size={44} aria-hidden="true" />
            <h1>Report sent</h1>
            <p>
              Thanks, {fields.reporter_name.split(" ")[0] || "there"}. The {receipt.organization_name} team has your report for{" "}
              <strong>{receipt.location_label}</strong> and will contact you if they need more details.
            </p>
            <p className="public-report-reference">
              Reference <strong>{receipt.reference}</strong>
            </p>
            {receipt.ticket && (
              <p className="public-report-reference">
                Your ticket number <strong>{receipt.ticket}</strong>. Keep it to{" "}
                <a href={`/track/${receipt.ticket}`} onClick={(event) => { event.preventDefault(); navigate(`/track/${receipt.ticket}`); }}>
                  follow this report
                </a>.
              </p>
            )}
            <button className="button button-quiet" type="button" onClick={reportAnother}>
              Report another problem
            </button>
          </div>
        )}

        {target.status === "ready" && !receipt && (
          <>
            <div className="public-report-location">
              <p className="public-report-org">{target.data.organization_name}</p>
              <h1>Report a problem</h1>
              <p className="public-report-where">
                <MapPin size={15} aria-hidden="true" />
                <span><strong>{target.data.location_label}</strong> · {target.data.location_detail}</span>
              </p>
            </div>

            <form className="public-report-form" onSubmit={(event) => void submit(event)} noValidate>
              {formError && <p className="form-alert" role="alert">{formError}</p>}

              <div className="form-field">
                <label htmlFor="pr-category">Type of problem</label>
                <select id="pr-category" value={fields.category} onChange={(e) => update("category", e.target.value)}>
                  {target.data.categories.map((category) => (
                    <option key={category} value={category}>{CATEGORY_LABELS[category] ?? category}</option>
                  ))}
                </select>
              </div>

              <div className="form-field">
                <label htmlFor="pr-title">What’s wrong?</label>
                <input
                  id="pr-title"
                  maxLength={180}
                  placeholder="e.g. Tap is leaking"
                  value={fields.title}
                  aria-invalid={Boolean(errors.title)}
                  aria-describedby={errors.title ? "pr-title-error" : undefined}
                  onChange={(e) => update("title", e.target.value)}
                />
                {errors.title && <span className="field-error" id="pr-title-error">{errors.title}</span>}
              </div>

              <div className="form-field">
                <label htmlFor="pr-description">Details</label>
                <textarea
                  id="pr-description"
                  rows={4}
                  maxLength={5000}
                  placeholder="Where exactly, since when, anything that helps the team."
                  value={fields.description}
                  aria-invalid={Boolean(errors.description)}
                  aria-describedby={errors.description ? "pr-description-error" : undefined}
                  onChange={(e) => update("description", e.target.value)}
                />
                {errors.description && <span className="field-error" id="pr-description-error">{errors.description}</span>}
              </div>

              <div className="form-field">
                <span className="public-report-label">Photo <small>(optional)</small></span>
                {photoPreview ? (
                  <div className="public-report-photo">
                    <img src={photoPreview} alt="Selected photo of the problem" />
                    <button type="button" className="button button-quiet" onClick={() => { setPhoto(null); if (photoInput.current) photoInput.current.value = ""; }}>
                      <X size={15} aria-hidden="true" /> Remove photo
                    </button>
                  </div>
                ) : (
                  <label className="public-report-photo-pick" htmlFor="pr-photo">
                    <Camera size={18} aria-hidden="true" /> Take or choose a photo
                  </label>
                )}
                <input
                  ref={photoInput}
                  id="pr-photo"
                  className="sr-only"
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  capture="environment"
                  onChange={(e) => choosePhoto(e.target.files?.[0])}
                />
                {errors.photo && <span className="field-error">{errors.photo}</span>}
              </div>

              <fieldset className="public-report-contact">
                <legend>Your contact details</legend>
                <div className="form-field">
                  <label htmlFor="pr-name">Your name</label>
                  <input
                    id="pr-name"
                    autoComplete="name"
                    maxLength={120}
                    value={fields.reporter_name}
                    aria-invalid={Boolean(errors.reporter_name)}
                    aria-describedby={errors.reporter_name ? "pr-name-error" : undefined}
                    onChange={(e) => update("reporter_name", e.target.value)}
                  />
                  {errors.reporter_name && <span className="field-error" id="pr-name-error">{errors.reporter_name}</span>}
                </div>
                <div className="form-field">
                  <label htmlFor="pr-contact">Phone or email</label>
                  <input
                    id="pr-contact"
                    autoComplete="tel"
                    inputMode="email"
                    maxLength={320}
                    value={fields.reporter_contact}
                    aria-invalid={Boolean(errors.reporter_contact)}
                    aria-describedby={errors.reporter_contact ? "pr-contact-error" : "pr-contact-hint"}
                    onChange={(e) => update("reporter_contact", e.target.value)}
                  />
                  {errors.reporter_contact
                    ? <span className="field-error" id="pr-contact-error">{errors.reporter_contact}</span>
                    : <span className="field-hint" id="pr-contact-hint">Only the property team sees this.</span>}
                </div>
              </fieldset>

              {/* Honeypot: hidden from people, often filled by spam bots. */}
              <div className="public-report-hp" aria-hidden="true">
                <label htmlFor="pr-website">Website</label>
                <input id="pr-website" ref={honeypot} tabIndex={-1} autoComplete="off" />
              </div>

              <button className="button button-primary button-large public-report-submit" type="submit" disabled={submitting}>
                {submitting ? "Sending…" : "Send report"}
              </button>
            </form>
          </>
        )}
      </section>

      <footer className="public-report-footer">
        <span>Live or work here?</span>{" "}
        <button type="button" className="text-link" onClick={() => navigate("/login")}>Sign in to track your requests</button>
      </footer>
    </main>
  );
}
