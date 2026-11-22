/**
 * v2 joining tools on the Members page:
 *   JoinRequestsPanel – people who used a join code, waiting for approval
 *   JoinCodesPanel    – codes to share per building (create, switch off)
 *   FlatEditor        – link a resident to their flat
 * Panels hide themselves if the server doesn't offer them to this person.
 */
import { useCallback, useEffect, useState } from "react";
import {
  approveJoinRequest,
  createJoinCode,
  declineJoinRequest,
  errorMessage,
  getAreaOptions,
  listJoinCodes,
  listJoinRequests,
  setJoinCodeActive,
  setMemberHome,
} from "../lib/api";
import type { FlatOption, JoinCodeInfo, JoinRequestInfo } from "../types/joining";

type TokenFn = () => string | null;

function when(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date);
}

export function JoinRequestsPanel({
  organizationId,
  token,
  reloadKey,
  onDecided,
}: {
  organizationId: number;
  token: TokenFn;
  reloadKey: number;
  onDecided: (message: string) => void;
}) {
  const [items, setItems] = useState<JoinRequestInfo[] | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    const accessToken = token();
    if (!accessToken) return;
    listJoinRequests(accessToken, organizationId)
      .then((result) => setItems(result.items))
      .catch(() => setItems(null));
  }, [organizationId, token]);

  useEffect(() => {
    load();
  }, [load, reloadKey]);

  async function decide(item: JoinRequestInfo, approve: boolean) {
    const accessToken = token();
    if (!accessToken) return;
    setBusy(item.id);
    setError("");
    try {
      if (approve) await approveJoinRequest(accessToken, organizationId, item.id);
      else await declineJoinRequest(accessToken, organizationId, item.id);
      onDecided(approve ? `${item.full_name} can now sign in${item.room_label ? ` (${item.room_label})` : ""}.` : `Declined ${item.full_name}’s request.`);
      load();
    } catch (reason) {
      setError(errorMessage(reason, "Couldn’t save that decision."));
    } finally {
      setBusy(null);
    }
  }

  if (items === null || items.length === 0) return null;
  return (
    <div className="members-card join-requests" aria-labelledby="join-requests-title">
      <h2 id="join-requests-title">Waiting for your approval <span className="members-count">{items.length}</span></h2>
      <p className="platform-hint">These people used a join code. They can’t see anything until you approve them.</p>
      {error && <p className="form-alert" role="alert">{error}</p>}
      <ul className="join-request-list">
        {items.map((item) => (
          <li key={item.id}>
            <div>
              <strong>{item.full_name}</strong>
              <small>{item.email}</small>
            </div>
            <div>
              <small>Flat</small>
              <span>{item.room_label ?? "Not chosen"}</span>
            </div>
            <div>
              <small>Asked</small>
              <span>{when(item.created_at)}</span>
            </div>
            {item.note && <p className="join-request-note">“{item.note}”</p>}
            <div className="members-actions">
              <button type="button" className="button button-primary" disabled={busy === item.id} onClick={() => void decide(item, true)}>
                Approve
              </button>
              <button type="button" className="button" disabled={busy === item.id} onClick={() => void decide(item, false)}>
                Decline
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function JoinCodesPanel({ organizationId, token }: { organizationId: number; token: TokenFn }) {
  const [codes, setCodes] = useState<JoinCodeInfo[] | null>(null);
  const [buildings, setBuildings] = useState<{ id: number; name: string }[]>([]);
  const [wholeOrg, setWholeOrg] = useState(false);
  const [buildingId, setBuildingId] = useState("");
  const [days, setDays] = useState("30");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");

  const load = useCallback(() => {
    const accessToken = token();
    if (!accessToken) return;
    listJoinCodes(accessToken, organizationId)
      .then((result) => setCodes(result.items))
      .catch(() => setCodes(null));
    getAreaOptions(accessToken, organizationId)
      .then((options) => {
        const choices = options.buildings.filter((b) => b.selectable).map((b) => ({ id: b.id, name: b.name }));
        setBuildings(choices);
        setWholeOrg(options.can_give_whole_organization);
        setBuildingId((current) => current || (choices[0] ? String(choices[0].id) : options.can_give_whole_organization ? "all" : ""));
      })
      .catch(() => undefined);
  }, [organizationId, token]);

  useEffect(() => {
    load();
  }, [load]);

  async function create() {
    const accessToken = token();
    if (!accessToken || !buildingId) return;
    setBusy(true);
    setError("");
    try {
      await createJoinCode(accessToken, organizationId, buildingId === "all" ? null : Number(buildingId), days ? Number(days) : null);
      load();
    } catch (reason) {
      setError(errorMessage(reason, "Couldn’t create a join code."));
    } finally {
      setBusy(false);
    }
  }

  async function toggle(code: JoinCodeInfo) {
    const accessToken = token();
    if (!accessToken) return;
    try {
      await setJoinCodeActive(accessToken, organizationId, code.id, !code.is_active);
      load();
    } catch (reason) {
      setError(errorMessage(reason, "Couldn’t change this code."));
    }
  }

  async function copy(code: JoinCodeInfo) {
    const link = `${window.location.origin}/join/${code.code}`;
    try {
      await navigator.clipboard.writeText(link);
      setCopied(code.code);
    } catch {
      setCopied("");
    }
  }

  if (codes === null) return null;
  return (
    <div className="members-card join-codes" aria-labelledby="join-codes-title">
      <h2 id="join-codes-title">Join codes for residents</h2>
      <p className="platform-hint">
        Print or share a code for a building. New residents enter it at <strong>/join</strong>, choose their flat, and
        you approve them above. Switch a code off any time.
      </p>
      {error && <p className="form-alert" role="alert">{error}</p>}
      {(buildings.length > 0 || wholeOrg) && (
        <div className="members-filters">
          <label>
            <span>For</span>
            <select aria-label="Join code building" value={buildingId} onChange={(event) => setBuildingId(event.target.value)}>
              {buildings.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              {wholeOrg && <option value="all">All buildings</option>}
            </select>
          </label>
          <label>
            <span>Works for</span>
            <select aria-label="Join code expiry" value={days} onChange={(event) => setDays(event.target.value)}>
              <option value="7">7 days</option>
              <option value="30">30 days</option>
              <option value="90">90 days</option>
              <option value="">Until switched off</option>
            </select>
          </label>
          <button type="button" className="button button-primary" disabled={busy || !buildingId} onClick={() => void create()}>
            {busy ? "Creating…" : "Create join code"}
          </button>
        </div>
      )}
      {codes.length === 0 ? (
        <p className="members-empty">No join codes yet.</p>
      ) : (
        <div className="members-table-wrap">
          <table className="members-table">
            <thead>
              <tr><th>Code</th><th>Building</th><th>Used</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr>
            </thead>
            <tbody>
              {codes.map((code) => {
                const state = !code.is_active ? "off" : code.expired ? "expired" : "on";
                return (
                  <tr key={code.id}>
                    <td><code className="join-code">{code.code}</code></td>
                    <td>{code.building_name ?? "All buildings"}</td>
                    <td>{code.uses}</td>
                    <td>
                      <span className={`members-badge members-badge-${state === "on" ? "active" : "inactive"}`}>{state}</span>
                      {code.expires_at && state === "on" && <small> until {when(code.expires_at)}</small>}
                    </td>
                    <td>
                      <div className="members-actions">
                        {state === "on" && (
                          <button type="button" className="button" onClick={() => void copy(code)}>
                            {copied === code.code ? "Copied" : "Copy link"}
                          </button>
                        )}
                        <button type="button" className="button" onClick={() => void toggle(code)}>
                          {code.is_active ? "Switch off" : "Switch on"}
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function FlatEditor({
  organizationId,
  membershipId,
  name,
  current,
  flats,
  token,
  onDone,
}: {
  organizationId: number;
  membershipId: number;
  name: string;
  current: number | null;
  flats: FlatOption[];
  token: TokenFn;
  onDone: (message: string | null) => void;
}) {
  const [value, setValue] = useState(current ? String(current) : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save() {
    const accessToken = token();
    if (!accessToken) return;
    setBusy(true);
    setError("");
    try {
      const result = await setMemberHome(accessToken, organizationId, membershipId, value ? Number(value) : null);
      onDone(result.home_label ? `${name} now lives in ${result.home_label}.` : `${name} isn’t linked to a flat now.`);
    } catch (reason) {
      setError(errorMessage(reason, "Couldn’t change the flat."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className="flat-editor">
      <select aria-label={`Flat for ${name}`} value={value} onChange={(event) => setValue(event.target.value)} autoFocus>
        <option value="">No flat</option>
        {flats.map((flat) => <option key={flat.id} value={flat.id}>{flat.label}</option>)}
      </select>
      <button type="button" className="button button-primary" disabled={busy} onClick={() => void save()}>Save</button>
      <button type="button" className="button" disabled={busy} onClick={() => onDone(null)}>Cancel</button>
      {error && <small className="field-error" role="alert">{error}</small>}
    </span>
  );
}
