/** Small shared helpers for the v2 doors (kept apart to avoid import cycles). */

/** Remembered by a branded workspace sign-in so the app opens that workspace. */
export const WORKSPACE_KEY = "harbour.workspace";

/** Where a sign-in may send people back to (never an outside address). */
export function safeReturnTo(value: string | null): string | null {
  if (!value) return null;
  if (/^\/qr\/[A-Za-z0-9_-]{43}$/.test(value)) return value;
  if (/^\/join\/[A-Za-z0-9-]{4,20}$/.test(value)) return value;
  return null;
}
