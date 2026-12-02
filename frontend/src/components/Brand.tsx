import type { Navigate } from "../App";
import { RouteLink } from "./RouteLink";

export function Brand({
  navigate,
  inverse = false,
  compact = false,
  to = "/",
}: {
  navigate: Navigate;
  inverse?: boolean;
  compact?: boolean;
  to?: string;
}) {
  return (
    <RouteLink
      to={to}
      navigate={navigate}
      className={`brand${inverse ? " brand-inverse" : ""}${compact ? " brand-compact" : ""}`}
      aria-label="Harbour home"
      title="Harbour home"
    >
      <svg
        className="brand-symbol"
        viewBox="0 0 40 40"
        aria-hidden="true"
        focusable="false"
      >
        <path d="M8 31V9h24v22M8 17h24M15 31V17m10 14V17" />
      </svg>
      {!compact && <span className="brand-wordmark">Harbour</span>}
    </RouteLink>
  );
}

/**
 * Top row for every page outside the signed-in workspace: the logo plus a
 * plain "← Home" button, so no page is a dead end (the logo alone wasn't an
 * obvious way back, especially on phones).
 */
export function PublicTopBar({
  navigate,
  backTo = "/",
  backLabel = "Home",
  className = "auth-side-note",
}: {
  navigate: Navigate;
  backTo?: string;
  backLabel?: string;
  className?: string;
}) {
  return (
    <div className={`${className} public-topbar`}>
      <Brand navigate={navigate} />
      <RouteLink to={backTo} navigate={navigate} className="back-home-link">
        <span aria-hidden="true">←</span> {backLabel}
      </RouteLink>
    </div>
  );
}
