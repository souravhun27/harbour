import { useEffect, useState } from "react";
import { errorMessage, getAreaOptions, getMemberArea, setMemberArea } from "../lib/api";
import type { AreaChange, AreaOptions } from "../types/areas";

/**
 * v2 stage 3: choose where a manager or staff member works.
 * Only offers what the person editing may give (their own area).
 */
export function AreaEditor({
  organizationId,
  membershipId,
  memberName,
  token,
  onSaved,
  onCancel,
}: {
  organizationId: number;
  membershipId: number;
  memberName: string;
  token: () => string | null;
  onSaved: (message: string) => void;
  onCancel: () => void;
}) {
  const [options, setOptions] = useState<AreaOptions | null>(null);
  const [choice, setChoice] = useState<AreaChange>({ whole_organization: true, common_areas: false, building_ids: [], floor_ids: [] });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const accessToken = token();
    if (!accessToken) return;
    let active = true;
    Promise.all([getAreaOptions(accessToken, organizationId), getMemberArea(accessToken, organizationId, membershipId)])
      .then(([loadedOptions, current]) => {
        if (!active) return;
        setOptions(loadedOptions);
        // Someone who can't give "whole organization" starts from an empty
        // choice instead of a ticked box they can't see or untick.
        const keepWhole = current.whole_organization && loadedOptions.can_give_whole_organization;
        setChoice({
          whole_organization: keepWhole,
          common_areas: current.common_areas,
          building_ids: current.building_ids,
          floor_ids: current.floor_ids,
        });
      })
      .catch((reason: unknown) => active && setError(errorMessage(reason, "Couldn't load areas.")));
    return () => {
      active = false;
    };
  }, [organizationId, membershipId, token]);

  function toggle(list: number[], id: number): number[] {
    return list.includes(id) ? list.filter((value) => value !== id) : [...list, id];
  }

  async function save() {
    const accessToken = token();
    if (!accessToken) return;
    setBusy(true);
    setError("");
    try {
      const result = await setMemberArea(accessToken, organizationId, membershipId, choice);
      const moved = result.jobs_returned_to_queue?.length ?? 0;
      onSaved(
        `${memberName} now works on: ${result.label}.` +
          (moved ? ` ${moved} open job${moved === 1 ? "" : "s"} outside the new area went back to the unassigned queue.` : ""),
      );
    } catch (reason: unknown) {
      setError(errorMessage(reason, "Couldn't save the area."));
    } finally {
      setBusy(false);
    }
  }

  const nothingChosen = !choice.whole_organization && !choice.common_areas && choice.building_ids.length === 0 && choice.floor_ids.length === 0;

  return (
    <div className="members-confirm area-editor" role="dialog" aria-label={`Working area for ${memberName}`}>
      <p><strong>Where does {memberName} work?</strong></p>
      {error && <p className="form-alert" role="alert">{error}</p>}
      {!options ? (
        !error && <p role="status">Loading areas…</p>
      ) : (
        <div className="area-editor-options">
          {options.can_give_whole_organization && (
            <label className="area-option">
              <input
                type="checkbox"
                checked={choice.whole_organization}
                onChange={(event) => setChoice({ ...choice, whole_organization: event.target.checked })}
              />
              Whole organization
            </label>
          )}
          {!choice.whole_organization && (
            <>
              {options.can_give_common_areas && (
                <label className="area-option">
                  <input
                    type="checkbox"
                    checked={choice.common_areas}
                    onChange={(event) => setChoice({ ...choice, common_areas: event.target.checked })}
                  />
                  Common areas (spaces in no building)
                </label>
              )}
              {options.buildings.map((building) => {
                const wholeBuilding = choice.building_ids.includes(building.id);
                return (
                  <fieldset key={building.id} className="area-building">
                    <legend>
                      {building.selectable ? (
                        <label className="area-option">
                          <input
                            type="checkbox"
                            checked={wholeBuilding}
                            onChange={() => setChoice({ ...choice, building_ids: toggle(choice.building_ids, building.id) })}
                          />
                          {building.name} (whole building)
                        </label>
                      ) : (
                        building.name
                      )}
                    </legend>
                    {!wholeBuilding &&
                      building.floors.map((floor) => (
                        <label key={floor.id} className="area-option area-floor">
                          <input
                            type="checkbox"
                            checked={choice.floor_ids.includes(floor.id)}
                            onChange={() => setChoice({ ...choice, floor_ids: toggle(choice.floor_ids, floor.id) })}
                          />
                          {floor.label}
                        </label>
                      ))}
                  </fieldset>
                );
              })}
              {options.buildings.length === 0 && !options.can_give_common_areas && (
                <p className="platform-hint">You have no buildings or floors to give.</p>
              )}
            </>
          )}
        </div>
      )}
      <div>
        <button className="button button-primary" disabled={busy || !options || nothingChosen} onClick={() => void save()}>
          {busy ? "Saving…" : "Save area"}
        </button>
        <button className="button" disabled={busy} onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}
