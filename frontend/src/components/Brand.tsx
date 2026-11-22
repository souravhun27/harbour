import type { Navigate } from "../App";
import { RouteLink } from "./RouteLink";

export function Brand({
  navigate,
  inverse = false,
  compact = false,
}: {
  navigate: Navigate;
  inverse?: boolean;
  compact?: boolean;
}) {
  return (
    <RouteLink
      to="/"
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
