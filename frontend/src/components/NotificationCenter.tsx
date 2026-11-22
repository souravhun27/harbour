import { useEffect, useRef, useState } from "react";
import { Bell, CheckCheck, RefreshCw } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  errorMessage,
  getUnreadNotificationCount,
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "../lib/api";
import type { NotificationItem } from "../types/api";
import type { Navigate } from "../App";

function notificationDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Time unavailable"
    : new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function safeDestination(destination: string | null): string | null {
  if (
    destination === "/app" ||
    (destination?.startsWith("/app/") &&
      !destination.startsWith("//") &&
      !destination.includes("\\"))
  ) {
    return destination;
  }
  return null;
}

export function NotificationCenter({
  organizationId,
  navigate,
}: {
  organizationId: number;
  navigate: Navigate;
}) {
  const { getAccessToken, invalidateSession } = useAuth();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState<number | null>(null);
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => setReload((value) => value + 1);
    window.addEventListener("focus", refresh);
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => {
        controller.abort();
        window.removeEventListener("focus", refresh);
      };
    }
    getUnreadNotificationCount(organizationId, token, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setUnreadCount(result.unread_count);
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        if (reason instanceof ApiError && reason.status === 401) {
          invalidateSession();
          return;
        }
        setError(errorMessage(reason, "Unread notifications could not be checked."));
      });
    if (open) {
      setLoading(true);
      setError("");
      listNotifications(organizationId, token, {
        limit: 8,
        signal: controller.signal,
      })
        .then((result) => {
          if (!controller.signal.aborted) setItems(result.items);
        })
        .catch((reason: unknown) => {
          if (controller.signal.aborted) return;
          if (reason instanceof ApiError && reason.status === 401) {
            invalidateSession();
            return;
          }
          setError(errorMessage(reason, "Notifications could not be loaded."));
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false);
        });
    }
    return () => {
      controller.abort();
      window.removeEventListener("focus", refresh);
    };
  }, [
    getAccessToken,
    invalidateSession,
    open,
    organizationId,
    reload,
  ]);

  useEffect(() => {
    if (!open) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [open]);

  async function markAllRead() {
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setWorking(true);
    setError("");
    try {
      await markAllNotificationsRead(organizationId, token);
      const now = new Date().toISOString();
      setItems((current) => current.map((item) => ({ ...item, read_at: item.read_at ?? now })));
      setUnreadCount(0);
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
      } else {
        setError(errorMessage(reason, "Notifications could not be marked as read."));
      }
    } finally {
      setWorking(false);
    }
  }

  async function openNotification(notification: NotificationItem) {
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setWorking(true);
    setError("");
    try {
      if (notification.read_at === null) {
        const updated = await markNotificationRead(
          organizationId,
          notification.id,
          token,
        );
        setItems((current) =>
          current.map((item) => item.id === updated.id ? updated : item),
        );
        setUnreadCount((count) => count === null ? count : Math.max(0, count - 1));
      }
      const destination = safeDestination(notification.destination);
      setOpen(false);
      if (destination) navigate(destination);
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
      } else {
        setError(errorMessage(reason, "This notification could not be opened."));
      }
    } finally {
      setWorking(false);
    }
  }

  return (
    <div className="notification-center">
      <button
        ref={triggerRef}
        className="notification-trigger"
        type="button"
        aria-label={unreadCount === null ? "Notifications" : `Notifications, ${unreadCount} unread`}
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => setOpen((value) => !value)}
      >
        <Bell size={17} aria-hidden="true" />
        {unreadCount !== null && unreadCount > 0 && (
          <span className="notification-count" aria-hidden="true">
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        )}
      </button>
      {open && (
        <section className="notification-panel" aria-label="Notification center" role="dialog">
          <div className="notification-panel-heading">
            <div>
              <h2>Notifications</h2>
              <p>{unreadCount === null ? "Checking unread updates…" : `${unreadCount} unread`}</p>
            </div>
            <button
              className="notification-panel-icon"
              type="button"
              aria-label="Refresh notifications"
              onClick={() => setReload((value) => value + 1)}
            >
              <RefreshCw size={15} aria-hidden="true" />
            </button>
          </div>
          {error && <p className="notification-error" role="alert">{error}</p>}
          {unreadCount !== null && unreadCount > 0 && (
            <button
              className="notification-mark-all"
              type="button"
              disabled={working}
              onClick={() => void markAllRead()}
            >
              <CheckCheck size={14} aria-hidden="true" /> Mark all as read
            </button>
          )}
          {loading ? (
            <p className="notification-state" role="status">Loading notifications…</p>
          ) : items.length === 0 ? (
            <p className="notification-state">You’re all caught up. New updates will appear here.</p>
          ) : (
            <ul className="notification-list">
              {items.map((item) => (
                <li key={item.id}>
                  <button
                    className={`notification-item${item.read_at === null ? " notification-item-unread" : ""}`}
                    type="button"
                    disabled={working}
                    onClick={() => void openNotification(item)}
                  >
                    <span className="notification-item-title">
                      {item.read_at === null && (
                        <>
                          <span className="notification-unread-mark" aria-hidden="true" />
                          <span className="visually-hidden">Unread</span>
                        </>
                      )}
                      <strong>{item.title}</strong>
                    </span>
                    <span className="notification-item-message">{item.message}</span>
                    <time dateTime={item.created_at}>{notificationDate(item.created_at)}</time>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
