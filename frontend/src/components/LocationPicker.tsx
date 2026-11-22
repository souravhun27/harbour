import { useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { listBuildings, listFloors } from "../lib/api";
import type { BuildingSummary, FloorDetail } from "../types/api";

export interface RoomLocation {
  building_id: number | null;
  floor_id: number | null;
}

export interface BuildingDirectory {
  buildings: BuildingSummary[];
  floors: Record<number, FloorDetail[]>;
  loading: boolean;
}

export function floorName(floor: FloorDetail): string {
  return `Floor ${floor.floor_number}${floor.floor_label ? ` · ${floor.floor_label}` : ""}`;
}

/** Loads the organization's active buildings and their floors (small lists). */
export function useBuildingDirectory(organizationId: number, enabled = true): BuildingDirectory {
  const { getAccessToken } = useAuth();
  const [state, setState] = useState<BuildingDirectory>({ buildings: [], floors: {}, loading: enabled });

  useEffect(() => {
    if (!enabled) return;
    const token = getAccessToken();
    if (!token) return;
    const controller = new AbortController();
    (async () => {
      try {
        const buildings = (await listBuildings(organizationId, token, controller.signal)).filter((b) => b.is_active);
        const floorLists = await Promise.all(
          buildings.map((b) => listFloors(organizationId, b.id, token, controller.signal).catch(() => [] as FloorDetail[])),
        );
        if (controller.signal.aborted) return;
        const floors: Record<number, FloorDetail[]> = {};
        buildings.forEach((b, index) => {
          floors[b.id] = (floorLists[index] ?? [])
            .filter((f) => f.is_active)
            .sort((a, z) => a.floor_number - z.floor_number);
        });
        setState({ buildings, floors, loading: false });
      } catch {
        if (!controller.signal.aborted) setState({ buildings: [], floors: {}, loading: false });
      }
    })();
    return () => controller.abort();
  }, [organizationId, enabled, getAccessToken]);

  return state;
}

export function describeLocation(directory: BuildingDirectory, location: RoomLocation): string | null {
  if (location.building_id === null) return null;
  const building = directory.buildings.find((b) => b.id === location.building_id);
  if (!building) return null;
  const floor = (directory.floors[building.id] ?? []).find((f) => f.id === location.floor_id);
  return floor ? `${building.name} · ${floorName(floor)}` : building.name;
}

/** Building → floor selects. A floor implies its building (and wing). */
export function LocationPicker({
  directory,
  value,
  onChange,
  idPrefix,
}: {
  directory: BuildingDirectory;
  value: RoomLocation;
  onChange: (next: RoomLocation) => void;
  idPrefix: string;
}) {
  const floors = value.building_id !== null ? directory.floors[value.building_id] ?? [] : [];

  if (!directory.loading && directory.buildings.length === 0) {
    return (
      <p className="location-picker-empty">
        No buildings yet. Add buildings and floors under <strong>Buildings</strong> to place rooms in them.
      </p>
    );
  }

  return (
    <>
      <label className="phase-nine-field" htmlFor={`${idPrefix}-building`}>
        <span>Building</span>
        <select
          id={`${idPrefix}-building`}
          value={value.building_id ?? ""}
          disabled={directory.loading}
          onChange={(event) =>
            onChange({ building_id: event.target.value ? Number(event.target.value) : null, floor_id: null })
          }
        >
          <option value="">{directory.loading ? "Loading…" : "Not in a building"}</option>
          {directory.buildings.map((building) => (
            <option key={building.id} value={building.id}>{building.name}</option>
          ))}
        </select>
      </label>
      <label className="phase-nine-field" htmlFor={`${idPrefix}-floor`}>
        <span>Floor</span>
        <select
          id={`${idPrefix}-floor`}
          value={value.floor_id ?? ""}
          disabled={value.building_id === null || floors.length === 0}
          onChange={(event) =>
            onChange({ ...value, floor_id: event.target.value ? Number(event.target.value) : null })
          }
        >
          <option value="">{value.building_id === null ? "Choose a building first" : floors.length === 0 ? "No floors added" : "Whole building / no floor"}</option>
          {floors.map((floor) => (
            <option key={floor.id} value={floor.id}>{floorName(floor)}</option>
          ))}
        </select>
      </label>
    </>
  );
}
