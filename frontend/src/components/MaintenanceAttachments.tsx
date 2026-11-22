import { useEffect, useState } from "react";
import {
  Download,
  FileText,
  Image as ImageIcon,
  Paperclip,
  RefreshCw,
  X,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  downloadMaintenanceAttachment,
  listMaintenanceAttachments,
  uploadMaintenanceAttachment,
} from "../lib/api";
import type { MaintenanceAttachment } from "../types/api";

function formatSize(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(0)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Date unavailable";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function MaintenanceAttachments({
  organizationId,
  requestId,
  canUpload,
}: {
  organizationId: number;
  requestId: number;
  canUpload: boolean;
}) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [items, setItems] = useState<MaintenanceAttachment[]>([]);
  const [maxPerRequest, setMaxPerRequest] = useState(10);
  const [maxFileBytes, setMaxFileBytes] = useState(10 * 1024 * 1024);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [retryCount, setRetryCount] = useState(0);
  const [preview, setPreview] = useState<{
    id: number;
    url: string;
    name: string;
  } | null>(null);

  useEffect(() => {
    return () => {
      if (preview) URL.revokeObjectURL(preview.url);
    };
  }, [preview]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => controller.abort();
    }
    listMaintenanceAttachments(
      organizationId,
      requestId,
      token,
      controller.signal,
    )
      .then((response) => {
        if (!controller.signal.aborted) {
          setItems(response.items);
          setMaxPerRequest(response.max_per_request);
          setMaxFileBytes(response.max_file_bytes);
        }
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
            : "Harbour couldn’t load this request’s attachments.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [
    getAccessToken,
    invalidateSession,
    organizationId,
    requestId,
    retryCount,
  ]);

  async function receiveFile(item: MaintenanceAttachment): Promise<Blob | null> {
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return null;
    }
    try {
      return await downloadMaintenanceAttachment(item.content_url, token);
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
      } else {
        setError(
          reason instanceof Error
            ? reason.message
            : "Harbour couldn’t retrieve this attachment.",
        );
      }
      return null;
    }
  }

  async function download(item: MaintenanceAttachment) {
    const blob = await receiveFile(item);
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = item.original_filename;
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  async function showPreview(item: MaintenanceAttachment) {
    const blob = await receiveFile(item);
    if (!blob) return;
    setPreview({
      id: item.id,
      url: URL.createObjectURL(blob),
      name: item.original_filename,
    });
  }

  async function upload(file: File | undefined) {
    if (!file) return;
    if (file.size > maxFileBytes) {
      setError(`Choose a file smaller than ${formatSize(maxFileBytes)}.`);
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
      const item = await uploadMaintenanceAttachment(
        organizationId,
        requestId,
        file,
        token,
      );
      setItems((current) => [item, ...current]);
      setNotice("Attachment added to this request.");
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
      } else {
        setError(
          reason instanceof Error
            ? reason.message
            : "Harbour couldn’t store this attachment.",
        );
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="maintenance-section maintenance-attachments" aria-labelledby="maintenance-attachments-title">
      <div className="maintenance-attachments-heading">
        <div>
          <h3 id="maintenance-attachments-title">Attachments</h3>
          <p>{items.length} of {maxPerRequest} files · JPEG, PNG, WebP, or PDF · {formatSize(maxFileBytes)} maximum each</p>
        </div>
        <Paperclip size={17} aria-hidden="true" />
      </div>

      {error && (
        <div className="maintenance-inline-error" role="alert">
          <span>{error}</span>
          {loading ? null : (
            <button
              className="maintenance-link-button"
              type="button"
              onClick={() => setRetryCount((count) => count + 1)}
            >
              Retry list
            </button>
          )}
        </div>
      )}
      {notice && <p className="maintenance-success" role="status">{notice}</p>}

      {loading ? (
        <p className="maintenance-muted" role="status">Loading request attachments…</p>
      ) : items.length === 0 ? (
        <p className="maintenance-muted">No files have been added to this request.</p>
      ) : (
        <ul className="maintenance-attachment-list">
          {items.map((item) => {
            const isImage = item.mime_type.startsWith("image/");
            return (
              <li key={item.id}>
                <span className="maintenance-attachment-icon" aria-hidden="true">
                  {isImage ? <ImageIcon size={18} /> : <FileText size={18} />}
                </span>
                <span className="maintenance-attachment-info">
                  <strong>{item.original_filename}</strong>
                  <small>{formatSize(item.size_bytes)} · {item.uploaded_by_name} · {formatTimestamp(item.created_at)}</small>
                </span>
                {isImage && (
                  <button
                    className="maintenance-icon-button"
                    type="button"
                    aria-label={`Preview ${item.original_filename}`}
                    onClick={() => void showPreview(item)}
                  >
                    <ImageIcon size={16} aria-hidden="true" />
                  </button>
                )}
                <button
                  className="maintenance-icon-button"
                  type="button"
                  aria-label={`Download ${item.original_filename}`}
                  onClick={() => void download(item)}
                >
                  <Download size={16} aria-hidden="true" />
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {preview && (
        <div className="maintenance-image-preview">
          <div>
            <strong>{preview.name}</strong>
            <button
              className="maintenance-icon-button"
              type="button"
              aria-label="Close image preview"
              onClick={() => setPreview(null)}
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>
          <img src={preview.url} alt={`Preview of ${preview.name}`} />
        </div>
      )}

      {canUpload && items.length < maxPerRequest ? (
        <label className="maintenance-attachment-upload">
          <Paperclip size={15} aria-hidden="true" />
          <span>{busy ? "Uploading file…" : "Add an attachment"}</span>
          <input
            type="file"
            accept=".jpg,.jpeg,.png,.webp,.pdf,image/jpeg,image/png,image/webp,application/pdf"
            disabled={busy}
            onChange={(event) => {
              const file = event.currentTarget.files?.[0];
              event.currentTarget.value = "";
              void upload(file);
            }}
          />
          {busy && <RefreshCw className="maintenance-upload-spin" size={15} aria-hidden="true" />}
        </label>
      ) : !canUpload ? (
        <p className="maintenance-muted">Attachments can’t be added in this request state.</p>
      ) : (
        <p className="maintenance-muted">This request has reached its attachment limit.</p>
      )}
    </section>
  );
}
