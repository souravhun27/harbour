/**
 * v2: what the app shows before a workspace is open.
 *   WorkspacePicker  – after signing in with roles in several workspaces
 *   NoWorkspaceYet   – signed in, but not (yet) a member anywhere: shows join
 *                      requests waiting for approval and ways to get in.
 */
import { useCallback, useEffect, useState } from "react";
import { Building2, Clock } from "lucide-react";
import type { Navigate } from "../App";
import { useAuth } from "../auth/AuthContext";
import { cancelMyJoinRequest, errorMessage, getMyJoinRequests } from "../lib/api";
import type { OrganizationAccessMembership } from "../types/api";
import type { JoinRequestInfo } from "../types/joining";
import { InviteLinkEntry } from "./InviteLinkEntry";

const ROLE_NAMES: Record<string, string> = {
  OWNER: "Owner",
  ORGANIZATION_ADMIN: "Co-admin",
  MANAGER: "Manager",
  STAFF: "Staff",
  RESIDENT: "Resident",
};

export function WorkspacePicker({
  memberships,
  onPick,
}: {
  memberships: OrganizationAccessMembership[];
  onPick: (organizationId: number) => void;
}) {
  return (
    <section className="workspace-picker" aria-labelledby="picker-title">
      <p className="section-overline">CHOOSE A WORKSPACE</p>
      <h1 id="picker-title">Where do you want to go?</h1>
      <p>You belong to more than one workspace. You can switch any time from the menu.</p>
      <ul>
        {memberships.map((membership) => (
          <li key={membership.organization_id}>
            <button type="button" className="workspace-picker-card" onClick={() => onPick(membership.organization_id)}>
              <Building2 size={20} aria-hidden="true" />
              <span>
                <strong>{membership.organization_name}</strong>
                <small>{membership.position_label ?? ROLE_NAMES[membership.role] ?? membership.role}</small>
              </span>
              <span aria-hidden="true">→</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

const STATUS_TEXT: Record<string, string> = {
  PENDING: "Waiting for a manager",
  APPROVED: "Approved",
  REJECTED: "Not approved",
  CANCELLED: "Withdrawn",
};

export function NoWorkspaceYet({ navigate, onApproved }: { navigate: Navigate; onApproved: () => void }) {
  const { getAccessToken } = useAuth();
  const [requests, setRequests] = useState<JoinRequestInfo[] | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    const token = getAccessToken();
    if (!token) return;
    getMyJoinRequests(token)
      .then((result) => {
        setRequests(result.items);
        if (result.items.some((item) => item.status === "APPROVED")) onApproved();
      })
      .catch(() => setRequests([]));
  }, [getAccessToken, onApproved]);

  useEffect(() => {
    load();
  }, [load]);

  async function withdraw(id: number) {
    const token = getAccessToken();
    if (!token) return;
    try {
      await cancelMyJoinRequest(token, id);
      load();
    } catch (reason) {
      setError(errorMessage(reason, "Couldn’t withdraw this request."));
    }
  }

  const waiting = (requests ?? []).filter((item) => item.status === "PENDING");
  const others = (requests ?? []).filter((item) => item.status !== "PENDING").slice(0, 3);

  return (
    <section className="no-workspace" aria-labelledby="no-workspace-title">
      <p className="section-overline">ALMOST THERE</p>
      <h1 id="no-workspace-title">You’re not in a workspace yet</h1>
      {error && <p className="form-alert" role="alert">{error}</p>}
      {waiting.length > 0 ? (
        <ul className="no-workspace-requests">
          {waiting.map((item) => (
            <li key={item.id}>
              <Clock size={18} aria-hidden="true" />
              <span>
                <strong>{item.organization_name}</strong>
                <small>{item.room_label ?? "No flat chosen"} · {STATUS_TEXT[item.status]}</small>
              </span>
              <button type="button" className="button button-quiet" onClick={() => void withdraw(item.id)}>Withdraw</button>
            </li>
          ))}
        </ul>
      ) : (
        <p>
          To get in, open the invitation link your manager sent you, or enter your building’s join code.
        </p>
      )}
      {others.map((item) => (
        <p key={item.id} className="platform-hint">{item.organization_name}: {STATUS_TEXT[item.status]}.</p>
      ))}
      <div className="no-workspace-actions">
        <button type="button" className="button button-primary" onClick={() => navigate("/join")}>Enter a join code</button>
        <button type="button" className="button" onClick={load}>Check again</button>
      </div>
      <InviteLinkEntry navigate={navigate} />
    </section>
  );
}
