/** Harbour v2 stage 3: working areas (scopes) for managers and staff. */

export type AreaView = {
  membership_id: number;
  role: string;
  scoped: boolean;
  whole_organization: boolean;
  common_areas: boolean;
  building_ids: number[];
  floor_ids: number[];
  label: string;
  jobs_returned_to_queue?: number[];
};

export type AreaOptions = {
  can_give_whole_organization: boolean;
  can_give_common_areas: boolean;
  buildings: { id: number; name: string; selectable: boolean; floors: { id: number; label: string }[] }[];
};

export type AreaChange = {
  whole_organization: boolean;
  common_areas: boolean;
  building_ids: number[];
  floor_ids: number[];
};
