import { useEffect, useState } from "react";
import { Download, QrCode, RefreshCw, ShieldCheck } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  createQRCode,
  downloadQRCode,
  listQRCodes,
  listQRResources,
  revokeQRCode,
} from "../lib/api";
import type { QRCodeRecord, QRResource } from "../types/api";

function dateLabel(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function QRImage({ organizationId, record }: { organizationId: number; record: QRCodeRecord }) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [url]);

  async function loadImage() {
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setBusy(true);
    setError("");
    try {
      const image = await downloadQRCode(organizationId, record.id, token);
      setUrl(URL.createObjectURL(image));
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
      } else {
        setError(
          reason instanceof Error
            ? reason.message
            : "Harbour couldn’t retrieve this QR image.",
        );
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="qr-card-image">
      {url ? (
        <>
          <img src={url} alt={`QR code for ${record.target_label}`} />
          <a className="qr-download-link" href={url} download={`harbour-qr-${record.id}.png`}>
            <Download size={14} aria-hidden="true" /> Download PNG
          </a>
        </>
      ) : (
        <button
          className="maintenance-button"
          type="button"
          onClick={() => void loadImage()}
          disabled={busy || !record.image_available}
        >
          {busy ? "Loading image…" : "View QR image"}
        </button>
      )}
      {error && <p className="maintenance-inline-error" role="alert">{error}</p>}
    </div>
  );
}

export function QRManagementPage({ organizationId }: { organizationId: number }) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [resources, setResources] = useState<QRResource[]>([]);
  const [codes, setCodes] = useState<QRCodeRecord[]>([]);
  const [selectedResource, setSelectedResource] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [formLink, setFormLink] = useState("");
  const [retryCount, setRetryCount] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => controller.abort();
    }
    Promise.all([
      listQRResources(organizationId, token, controller.signal),
      listQRCodes(organizationId, token, controller.signal),
    ])
      .then(([resourceResponse, codeResponse]) => {
        if (controller.signal.aborted) return;
        setResources(resourceResponse.items);
        setCodes(codeResponse.items);
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        if (reason instanceof ApiError && reason.status === 401) {
          invalidateSession();
          return;
        }
        setError(
          reason instanceof Error
            ? reason.message
            : "Harbour couldn’t load QR code management.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [getAccessToken, invalidateSession, organizationId, retryCount]);

  async function refreshData() {
    setRetryCount((count) => count + 1);
  }

  async function createCode() {
    const [type, rawId] = selectedResource.split(":");
    const resource = resources.find(
      (item) => item.target_type === type && String(item.target_id) === rawId,
    );
    if (!resource) {
      setError("Choose a room or asset before creating a QR code.");
      return;
    }
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const created = await createQRCode(
        organizationId,
        resource.target_type,
        resource.target_id,
        token,
      );
      setSelectedResource("");
      setNotice(`A QR code was created for ${resource.label}.`);
      setFormLink(created.public_url ?? "");
      await refreshData();
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
      } else {
        setError(
          reason instanceof Error
            ? reason.message
            : "Harbour couldn’t create this QR code.",
        );
      }
    } finally {
      setBusy(false);
    }
  }

  async function revokeCode(record: QRCodeRecord) {
    if (!window.confirm(`Revoke the QR code for ${record.target_label}? Existing printed copies will stop resolving.`)) {
      return;
    }
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await revokeQRCode(organizationId, record.id, token);
      setNotice(`The QR code for ${record.target_label} has been revoked.`);
      await refreshData();
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
      } else {
        setError(
          reason instanceof Error
            ? reason.message
            : "Harbour couldn’t revoke this QR code.",
        );
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="qr-management-page">
      <header className="qr-management-heading">
        <div>
          <h1>Room and asset QR codes</h1>
          <p>Create managed codes for a room or asset. Scanning one opens a protected Harbour destination for active organization members.</p>
        </div>
        <span className="qr-heading-mark" aria-hidden="true"><QrCode size={22} /></span>
      </header>

      <section className="dashboard-panel qr-create-panel" aria-labelledby="qr-create-heading">
        <div className="dashboard-panel-heading">
          <div>
            <h2 id="qr-create-heading">Create a QR code</h2>
            <p>One active code is allowed per resource. Create a replacement after revoking the previous code.</p>
          </div>
          <span className="panel-heading-mark"><ShieldCheck size={16} aria-hidden="true" /></span>
        </div>
        <div className="qr-create-controls">
          <label className="maintenance-field">
            <span>Room or asset</span>
            <select
              value={selectedResource}
              onChange={(event) => setSelectedResource(event.target.value)}
              disabled={loading || busy}
            >
              <option value="">Choose a resource</option>
              {resources.map((resource) => (
                <option
                  key={`${resource.target_type}-${resource.target_id}`}
                  value={`${resource.target_type}:${resource.target_id}`}
                  disabled={codes.some(
                    (code) =>
                      code.is_active &&
                      code.target_type === resource.target_type &&
                      code.target_id === resource.target_id,
                  )}
                >
                  {resource.target_type === "ROOM" ? "Room" : "Asset"} · {resource.label}
                  {resource.is_active ? "" : " · Under maintenance"}
                </option>
              ))}
            </select>
          </label>
          <button
            className="maintenance-button maintenance-button-primary"
            type="button"
            onClick={() => void createCode()}
            disabled={loading || busy || !selectedResource}
          >
            {busy ? "Saving…" : "Generate QR code"}
          </button>
        </div>
      </section>

      {error && (
        <div className="dashboard-error" role="alert">
          <span>{error}</span>
          <button className="dashboard-retry" type="button" onClick={() => void refreshData()}>
            <RefreshCw size={15} aria-hidden="true" /> Retry
          </button>
        </div>
      )}
      {notice && <p className="maintenance-success" role="status">{notice}</p>}
      {formLink && (
        <p className="platform-hint qr-form-link">
          This is the link inside the printed code (shown only now):{" "}
          <a href={formLink} target="_blank" rel="noreferrer">Open the report form</a>
        </p>
      )}

      <section className="qr-records" aria-labelledby="qr-records-heading">
        <div className="qr-records-heading">
          <div>
            <h2 id="qr-records-heading">Managed codes</h2>
            <p>Revoke a code to disable all scans, including printed copies.</p>
          </div>
          <button className="maintenance-button" type="button" onClick={() => void refreshData()} disabled={loading || busy}>
            <RefreshCw size={14} aria-hidden="true" /> Refresh
          </button>
        </div>
        {loading ? (
          <p className="maintenance-muted" role="status">Loading QR codes and eligible resources…</p>
        ) : codes.length === 0 ? (
          <div className="dashboard-empty">
            <span className="dashboard-empty-icon"><QrCode size={20} aria-hidden="true" /></span>
            <h3>No managed QR codes yet</h3>
            <p>Choose a room or asset above to generate the first code.</p>
          </div>
        ) : (
          <ul className="qr-record-list">
            {codes.map((record) => (
              <li className={record.is_active ? "" : "qr-record-revoked"} key={record.id}>
                <div className="qr-record-copy">
                  <span className="qr-record-type">{record.target_type === "ROOM" ? "ROOM" : "ASSET"} · #{record.target_id}</span>
                  <h3>{record.target_label}</h3>
                  <p>{record.is_active ? "Active" : "Revoked"} · Created {dateLabel(record.created_at)}</p>
                  {!record.is_active && record.revoked_at && <small>Revoked {dateLabel(record.revoked_at)}</small>}
                </div>
                {record.is_active && (
                  <div className="qr-record-actions">
                    <QRImage organizationId={organizationId} record={record} />
                    <button
                      className="maintenance-button maintenance-button-danger"
                      type="button"
                      onClick={() => void revokeCode(record)}
                      disabled={busy}
                    >
                      Revoke code
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
