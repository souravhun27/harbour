import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Eye,
  GripVertical,
  Layers,
  RotateCcw,
  Save,
  Send,
  Sliders,
  Sparkles,
  User,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  changePreset,
  errorMessage,
  getDashboard,
  getExperience,
  publishLayout,
  resetLayout,
  resetPersonalDashboard,
  saveLayoutDraft,
  savePersonalDashboard,
  updateExperienceSettings,
} from "../lib/api";
import type {
  DashboardRole,
  DashboardSection,
  EffectiveDashboard,
  ExperienceConfig,
  PresetChangeSummary,
  PresetStrategy,
} from "../types/api";

const ROLE_LABEL: Record<DashboardRole, string> = {
  RESIDENT: "Residents",
  STAFF: "Staff",
  MANAGER: "Managers",
  ORGANIZATION_ADMIN: "Owner & co-admins",
};

const RESIDENT_SECTIONS_INFO: Record<
  string,
  {
    name: string;
    description: string;
    details: string;
    path: string;
    category: string;
  }
> = {
  announcements: {
    name: "Announcements",
    description: "Messages published by management.",
    details: "Shows broadcast notices, scheduled maintenance alerts, and official management announcements.",
    path: "/app/announcements",
    category: "Communication",
  },
  maintenance: {
    name: "Room issues",
    description: "Submit, assign and track maintenance requests.",
    details: "Allows residents to report issues, attach images, and follow status updates through resolution.",
    path: "/app",
    category: "Operations",
  },
  information: {
    name: "Building information",
    description: "Building profile, contacts and custom details.",
    details: "Presents building contacts, emergency numbers, policies, house rules, and amenities.",
    path: "/app/information",
    category: "General Information",
  },
  bookings: {
    name: "Bookings",
    description: "Reserve and review shared-space bookings.",
    details: "Enables residents to schedule and reserve meeting rooms, amenities, and common facilities.",
    path: "/app/spaces#bookings",
    category: "Spaces & Facilities",
  },
  conversations: {
    name: "Messages",
    description: "Private conversations between residents and management.",
    details: "Direct two-way messaging between individual residents and property managers with unread badges.",
    path: "/app/messages",
    category: "Communication",
  },
  spaces: {
    name: "Common rooms",
    description: "Shared spaces and rooms directory.",
    details: "Displays information, capacity, operating hours, and guidelines for shared property areas.",
    path: "/app/spaces",
    category: "Spaces & Facilities",
  },
  buildings: {
    name: "Buildings",
    description: "Property buildings, floors and room directory.",
    details: "Allows residents to explore the building layout, view blocks, floors, and room specifications.",
    path: "/app/buildings",
    category: "Property & Spaces",
  },
};

const MANAGER_SECTIONS_INFO: Record<
  string,
  {
    name: string;
    description: string;
    details: string;
    path: string;
    category: string;
  }
> = {
  maintenance: {
    name: "Operations",
    description: "Review, assign, and track maintenance work orders across the property.",
    details: "Central hub for monitoring incoming tickets, contractor assignments, and resolution progress.",
    path: "/app",
    category: "OVERVIEW & OPERATIONS",
  },
  buildings: {
    name: "Buildings",
    description: "Manage property buildings, blocks, floors, and room inventory.",
    details: "Configure multi-building layouts, unit numbering, occupancy, and asset associations.",
    path: "/app/buildings",
    category: "PROPERTY & SPACES",
  },
  spaces: {
    name: "Spaces & bookings",
    description: "Manage shared facilities, common areas, amenity bookings, and reservations.",
    details: "Create and update amenities, meeting rooms, lounges, and facility operating hours.",
    path: "/app/spaces",
    category: "PROPERTY & SPACES",
  },
  information: {
    name: "Building information",
    description: "Configure building profile, emergency contacts, policies, and information hub.",
    details: "Update emergency hotlines, management team contacts, rules, guidelines, and house manuals.",
    path: "/app/information",
    category: "PROPERTY & SPACES",
  },
  announcements: {
    name: "Announcements",
    description: "View published broadcast notices and official community announcements.",
    details: "Compose urgent updates, general announcements, and maintenance alerts across the community.",
    path: "/app/announcements",
    category: "COMMUNICATION",
  },
  announcements_manage: {
    name: "Manage announcements",
    description: "Create, publish, pin, and broadcast notices to residents and staff.",
    details: "Manage drafts, schedules, active pins, and target audiences for community updates.",
    path: "/app/announcements/manage",
    category: "COMMUNICATION",
  },
  conversations: {
    name: "Messages",
    description: "Direct messaging inquiries and conversations with residents.",
    details: "Communicate directly with residents on inquiries, requests, and follow-ups with instant messaging.",
    path: "/app/messages",
    category: "COMMUNICATION",
  },
  members: {
    name: "Members and invitations",
    description: "Manage member directory, invitations, roles, and user onboarding.",
    details: "Invite residents, staff, and collaborators, assign roles, and manage active organization memberships.",
    path: "/app/members",
    category: "PEOPLE & ACCESS",
  },
  qr_codes: {
    name: "Room and asset QR codes",
    description: "Generate, inspect, and print QR codes for rooms, assets, and quick-issue reporting.",
    details: "Print physical QR codes for rooms and property assets so residents can quickly submit tickets.",
    path: "/app/qr-codes",
    category: "PEOPLE & ACCESS",
  },
  dashboard_settings: {
    name: "Dashboard & Experience",
    description: "Configure resident experience, dashboard layouts, presets, and personal view.",
    details: "Manage organization defaults, resident layout order, and personal navigation preferences.",
    path: "/app/settings/dashboard",
    category: "CONFIGURATION & CUSTOMIZATION",
  },
  analytics: {
    name: "Analytics",
    description: "Track maintenance volume, resolution speeds, space occupancy, and operational metrics.",
    details: "Review comprehensive reports, resolution trends, work history, and property metrics.",
    path: "/app/analytics",
    category: "CONFIGURATION & CUSTOMIZATION",
  },
};

const STAFF_SECTIONS_INFO: Record<
  string,
  {
    name: string;
    description: string;
    details: string;
    path: string;
    category: string;
  }
> = {
  maintenance: {
    name: "Assigned work",
    description: "Submit, assign and track maintenance requests.",
    details: "View and resolve assigned maintenance and repair tasks.",
    path: "/app",
    category: "Operations",
  },
  announcements: {
    name: "Announcements",
    description: "Messages published by management.",
    details: "Important updates and announcements from property managers.",
    path: "/app/announcements",
    category: "Communication",
  },
  information: {
    name: "Building information",
    description: "Building profile, contacts and custom details.",
    details: "Building manuals, emergency contacts, and procedures.",
    path: "/app/information",
    category: "General Information",
  },
  buildings: {
    name: "Buildings",
    description: "Property buildings, floors and room directory.",
    details: "Building structure and directory reference.",
    path: "/app/buildings",
    category: "Property & Spaces",
  },
};

/** True when Harbour HQ is editing a workspace's dashboards (platform API). */
const HqEditContext = createContext(false);

function getSectionMeta(role: DashboardRole | string | undefined, widget: string) {
  if (role === "MANAGER") return MANAGER_SECTIONS_INFO[widget];
  if (role === "STAFF") return STAFF_SECTIONS_INFO[widget];
  return RESIDENT_SECTIONS_INFO[widget];
}

function formatDate(iso: string | null | undefined): string {
  if (!iso) return "";
  try {
    const date = new Date(iso);
    return date.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function useGuard() {
  const { getAccessToken, invalidateSession } = useAuth();
  const token = useCallback((): string | null => {
    const value = getAccessToken();
    if (!value) invalidateSession();
    return value;
  }, [getAccessToken, invalidateSession]);
  const fail = useCallback(
    (reason: unknown, fallback: string): string => {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
        return "";
      }
      return errorMessage(reason, fallback);
    },
    [invalidateSession],
  );
  return { token, fail };
}

export interface ManagerCategoryDef {
  id: string;
  title: string;
  description: string;
}

export const CANONICAL_MANAGER_CATEGORIES: ManagerCategoryDef[] = [
  {
    id: "OVERVIEW & OPERATIONS",
    title: "Overview & Operations",
    description: "Daily operations, tickets, and maintenance work orders.",
  },
  {
    id: "PROPERTY & SPACES",
    title: "Property & Spaces",
    description: "Buildings, rooms, inventory, and bookable shared facilities.",
  },
  {
    id: "COMMUNICATION",
    title: "Communication",
    description: "Announcements, broadcasts, and direct messaging with residents.",
  },
  {
    id: "PEOPLE & ACCESS",
    title: "People & Access",
    description: "Member management, invitations, onboarding, and quick-report QR codes.",
  },
  {
    id: "CONFIGURATION & CUSTOMIZATION",
    title: "Configuration & Customization",
    description: "Experience management, resident layouts, presets, and performance analytics.",
  },
];

export interface CategoryGroup {
  id: string;
  title: string;
  description: string;
  items: DashboardSection[];
}

function reorderArray<T>(list: T[], startIndex: number, endIndex: number): T[] {
  if (startIndex === endIndex) return list;
  const result = [...list];
  const [removed] = result.splice(startIndex, 1);
  if (removed !== undefined) {
    result.splice(endIndex, 0, removed);
  }
  return result;
}

export const ROLE_CANONICAL_CATEGORIES: Record<
  string,
  { id: string; title: string; description: string }[]
> = {
  MANAGER: CANONICAL_MANAGER_CATEGORIES,
  STAFF: [
    {
      id: "OPERATIONS",
      title: "Operations",
      description: "Assigned maintenance tasks and work orders.",
    },
    {
      id: "FACILITIES & INFORMATION",
      title: "Facilities & Information",
      description: "Shared spaces, building manuals, announcements, and property directory.",
    },
    {
      id: "WORK SUMMARY",
      title: "Work Summary",
      description: "Personal activity and completed task summaries.",
    },
  ],
  RESIDENT: [
    {
      id: "HOME & SERVICES",
      title: "Home & Services",
      description: "Room maintenance issues and official community notices.",
    },
    {
      id: "SPACES & PROPERTY",
      title: "Spaces & Property",
      description: "Building layout, common rooms, and facility bookings.",
    },
    {
      id: "COMMUNICATION & HISTORY",
      title: "Communication & History",
      description: "Direct management messaging and personal request history.",
    },
  ],
  ORGANIZATION_ADMIN: [
    {
      id: "CONTROL CENTRE",
      title: "Control Centre",
      description: "High-level overview and administrative control.",
    },
    {
      id: "ADMINISTRATION & PEOPLE",
      title: "Administration & People",
      description: "Organization admins, managers, staff, and member management.",
    },
    {
      id: "PROPERTY & OPERATIONS",
      title: "Property & Operations",
      description: "Buildings, maintenance complaints, repair logs, and bookings.",
    },
    {
      id: "INSIGHTS & AUDIT",
      title: "Insights & Audit",
      description: "Operational reports, audit logs, and settings.",
    },
  ],
};

function getRoleSectionCategory(role: string | undefined, widget: string): string {
  if (role === "MANAGER") {
    return MANAGER_SECTIONS_INFO[widget]?.category || "OVERVIEW & OPERATIONS";
  }
  if (role === "STAFF") {
    if (widget === "maintenance") return "OPERATIONS";
    if (widget === "analytics") return "WORK SUMMARY";
    return "FACILITIES & INFORMATION";
  }
  if (role === "ORGANIZATION_ADMIN") {
    if (widget === "overview") return "CONTROL CENTRE";
    if (["people", "admins", "managers", "staff", "invitations"].includes(widget)) return "ADMINISTRATION & PEOPLE";
    if (["buildings", "complaints", "repair-history", "bookings", "announcements"].includes(widget)) return "PROPERTY & OPERATIONS";
    return "INSIGHTS & AUDIT";
  }
  // RESIDENT
  if (["maintenance", "announcements"].includes(widget)) return "HOME & SERVICES";
  if (["conversations", "analytics"].includes(widget)) return "COMMUNICATION & HISTORY";
  return "SPACES & PROPERTY";
}

function groupSectionsForRole(role: string | undefined, sections: DashboardSection[]): CategoryGroup[] {
  const normalizedRole = role === "STAFF" ? "STAFF" : role === "RESIDENT" ? "RESIDENT" : role === "ORGANIZATION_ADMIN" ? "ORGANIZATION_ADMIN" : "MANAGER";
  const defs = ROLE_CANONICAL_CATEGORIES[normalizedRole] || CANONICAL_MANAGER_CATEGORIES;

  const catOrder: string[] = [];
  for (const s of sections) {
    const assignedCat = s.category || getRoleSectionCategory(normalizedRole, s.widget);
    if (assignedCat && !catOrder.includes(assignedCat)) {
      catOrder.push(assignedCat);
    }
  }
  for (const c of defs) {
    if (!catOrder.includes(c.id)) {
      catOrder.push(c.id);
    }
  }

  return catOrder.map((catId) => {
    const def = defs.find((c) => c.id === catId);
    const catItems = sections.filter((s) => {
      const assignedCat = s.category || getRoleSectionCategory(normalizedRole, s.widget);
      return assignedCat === catId;
    });
    return {
      id: catId,
      title: def?.title || catId,
      description: def?.description || "",
      items: catItems,
    };
  });
}

export function groupManagerSections(sections: DashboardSection[]): CategoryGroup[] {
  return groupSectionsForRole("MANAGER", sections);
}

export function RolePersonalDndCustomizer({
  dashboard,
  organizationId,
  onAccept,
  busy,
  setBusy,
  error,
  setError,
  notice,
  setNotice,
}: {
  dashboard: EffectiveDashboard;
  organizationId: number;
  onAccept: (updated: EffectiveDashboard, message: string) => void;
  busy: boolean;
  setBusy: (busy: boolean) => void;
  error: string;
  setError: (err: string) => void;
  notice: string;
  setNotice: (n: string) => void;
}) {
  const { token, fail } = useGuard();
  const [categories, setCategories] = useState<CategoryGroup[]>(() =>
    groupSectionsForRole(dashboard.role, dashboard.sections),
  );
  const [liveAnnouncement, setLiveAnnouncement] = useState("");

  useEffect(() => {
    setCategories(groupSectionsForRole(dashboard.role, dashboard.sections));
  }, [dashboard.role, dashboard.sections]);

  const [dragState, setDragState] = useState<{
    type: "SECTION" | "ITEM" | null;
    sourceSectionIndex: number | null;
    targetSectionIndex: number | null;
    sourceCategoryId: string | null;
    sourceItemIndex: number | null;
    targetCategoryId: string | null;
    targetItemIndex: number | null;
  }>({
    type: null,
    sourceSectionIndex: null,
    targetSectionIndex: null,
    sourceCategoryId: null,
    sourceItemIndex: null,
    targetCategoryId: null,
    targetItemIndex: null,
  });

  const touchRef = useRef<{
    type: "SECTION" | "ITEM";
    sourceSectionIndex?: number;
    sourceCategoryId?: string;
    sourceItemIndex?: number;
  } | null>(null);

  function handleSectionDragStart(e: React.DragEvent, catIndex: number) {
    e.dataTransfer.setData("text/plain", `section:${catIndex}`);
    e.dataTransfer.effectAllowed = "move";
    setDragState({
      type: "SECTION",
      sourceSectionIndex: catIndex,
      targetSectionIndex: null,
      sourceCategoryId: null,
      sourceItemIndex: null,
      targetCategoryId: null,
      targetItemIndex: null,
    });
  }

  function handleSectionDragOver(e: React.DragEvent, catIndex: number) {
    if (dragState.type !== "SECTION") return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (dragState.targetSectionIndex !== catIndex) {
      setDragState((prev) => ({ ...prev, targetSectionIndex: catIndex }));
    }
  }

  function handleSectionDrop(e: React.DragEvent, targetCatIndex: number) {
    if (dragState.type !== "SECTION" || dragState.sourceSectionIndex === null) return;
    e.preventDefault();
    const src = dragState.sourceSectionIndex;
    if (src !== targetCatIndex) {
      setCategories((prev) => reorderArray(prev, src, targetCatIndex));
      setLiveAnnouncement(
        `Moved ${categories[src]?.title} to section ${targetCatIndex + 1} of ${categories.length}.`,
      );
    }
    setDragState({
      type: null,
      sourceSectionIndex: null,
      targetSectionIndex: null,
      sourceCategoryId: null,
      sourceItemIndex: null,
      targetCategoryId: null,
      targetItemIndex: null,
    });
  }

  function handleSectionKeyDown(e: React.KeyboardEvent, catIndex: number, title: string) {
    if (e.key === "ArrowUp") {
      e.preventDefault();
      if (catIndex > 0) {
        setCategories((prev) => reorderArray(prev, catIndex, catIndex - 1));
        setLiveAnnouncement(`Moved ${title} to section ${catIndex} of ${categories.length}.`);
      }
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      if (catIndex < categories.length - 1) {
        setCategories((prev) => reorderArray(prev, catIndex, catIndex + 1));
        setLiveAnnouncement(`Moved ${title} to section ${catIndex + 2} of ${categories.length}.`);
      }
    }
  }

  function handleItemDragStart(e: React.DragEvent, categoryId: string, itemIndex: number) {
    e.stopPropagation();
    e.dataTransfer.setData("text/plain", `item:${categoryId}:${itemIndex}`);
    e.dataTransfer.effectAllowed = "move";
    setDragState({
      type: "ITEM",
      sourceSectionIndex: null,
      targetSectionIndex: null,
      sourceCategoryId: categoryId,
      sourceItemIndex: itemIndex,
      targetCategoryId: null,
      targetItemIndex: null,
    });
  }

  function handleItemDragOver(e: React.DragEvent, categoryId: string, itemIndex: number) {
    if (dragState.type !== "ITEM") return;
    e.preventDefault();
    e.stopPropagation();

    if (dragState.sourceCategoryId !== categoryId) {
      e.dataTransfer.dropEffect = "none";
      return;
    }

    e.dataTransfer.dropEffect = "move";
    if (dragState.targetCategoryId !== categoryId || dragState.targetItemIndex !== itemIndex) {
      setDragState((prev) => ({
        ...prev,
        targetCategoryId: categoryId,
        targetItemIndex: itemIndex,
      }));
    }
  }

  function handleItemDrop(e: React.DragEvent, categoryId: string, targetItemIndex: number) {
    if (
      dragState.type !== "ITEM" ||
      dragState.sourceCategoryId === null ||
      dragState.sourceItemIndex === null
    ) {
      return;
    }
    e.preventDefault();
    e.stopPropagation();

    if (dragState.sourceCategoryId !== categoryId) {
      setDragState({
        type: null,
        sourceSectionIndex: null,
        targetSectionIndex: null,
        sourceCategoryId: null,
        sourceItemIndex: null,
        targetCategoryId: null,
        targetItemIndex: null,
      });
      return;
    }

    const src = dragState.sourceItemIndex;
    if (src !== targetItemIndex) {
      setCategories((prev) =>
        prev.map((c) =>
          c.id === categoryId ? { ...c, items: reorderArray(c.items, src, targetItemIndex) } : c,
        ),
      );
      const cat = categories.find((c) => c.id === categoryId);
      const itemLabel = cat?.items[src]?.label || "Navigation item";
      setLiveAnnouncement(
        `Moved ${itemLabel} to position ${targetItemIndex + 1} of ${cat?.items.length} in ${cat?.title}.`,
      );
    }

    setDragState({
      type: null,
      sourceSectionIndex: null,
      targetSectionIndex: null,
      sourceCategoryId: null,
      sourceItemIndex: null,
      targetCategoryId: null,
      targetItemIndex: null,
    });
  }

  function handleItemKeyDown(
    e: React.KeyboardEvent,
    categoryId: string,
    itemIndex: number,
    label: string,
    catTitle: string,
  ) {
    const cat = categories.find((c) => c.id === categoryId);
    if (!cat) return;
    if (e.key === "ArrowUp") {
      e.preventDefault();
      if (itemIndex > 0) {
        setCategories((prev) =>
          prev.map((c) =>
            c.id === categoryId ? { ...c, items: reorderArray(c.items, itemIndex, itemIndex - 1) } : c,
          ),
        );
        setLiveAnnouncement(
          `Moved ${label} to position ${itemIndex} of ${cat.items.length} in ${catTitle}.`,
        );
      }
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      if (itemIndex < cat.items.length - 1) {
        setCategories((prev) =>
          prev.map((c) =>
            c.id === categoryId ? { ...c, items: reorderArray(c.items, itemIndex, itemIndex + 1) } : c,
          ),
        );
        setLiveAnnouncement(
          `Moved ${label} to position ${itemIndex + 2} of ${cat.items.length} in ${catTitle}.`,
        );
      }
    }
  }

  function handleDragEnd() {
    setDragState({
      type: null,
      sourceSectionIndex: null,
      targetSectionIndex: null,
      sourceCategoryId: null,
      sourceItemIndex: null,
      targetCategoryId: null,
      targetItemIndex: null,
    });
  }

  function handleSectionTouchStart(_e: React.TouchEvent, catIndex: number) {
    touchRef.current = { type: "SECTION", sourceSectionIndex: catIndex };
    setDragState((prev) => ({ ...prev, type: "SECTION", sourceSectionIndex: catIndex }));
  }

  function handleItemTouchStart(e: React.TouchEvent, categoryId: string, itemIndex: number) {
    e.stopPropagation();
    touchRef.current = { type: "ITEM", sourceCategoryId: categoryId, sourceItemIndex: itemIndex };
    setDragState((prev) => ({
      ...prev,
      type: "ITEM",
      sourceCategoryId: categoryId,
      sourceItemIndex: itemIndex,
    }));
  }

  function handleTouchMove(e: React.TouchEvent) {
    if (!touchRef.current) return;
    const touch = e.touches[0];
    if (!touch) return;
    const targetEl = document.elementFromPoint(touch.clientX, touch.clientY);
    if (!targetEl) return;

    if (touchRef.current.type === "SECTION") {
      const cardEl = targetEl.closest<HTMLElement>("[data-section-index]");
      if (cardEl) {
        const idx = Number(cardEl.dataset.sectionIndex);
        if (!isNaN(idx) && idx !== dragState.targetSectionIndex) {
          setDragState((prev) => ({ ...prev, targetSectionIndex: idx }));
        }
      }
    } else if (touchRef.current.type === "ITEM") {
      const rowEl = targetEl.closest<HTMLElement>("[data-item-widget]");
      if (rowEl) {
        const rowCatId = rowEl.dataset.categoryId;
        const rowItemIndex = Number(rowEl.dataset.itemIndex);
        if (rowCatId === touchRef.current.sourceCategoryId && !isNaN(rowItemIndex)) {
          if (dragState.targetItemIndex !== rowItemIndex) {
            setDragState((prev) => ({
              ...prev,
              targetCategoryId: rowCatId || null,
              targetItemIndex: rowItemIndex,
            }));
          }
        }
      }
    }
  }

  function handleTouchEnd() {
    if (!touchRef.current) return;
    if (
      touchRef.current.type === "SECTION" &&
      touchRef.current.sourceSectionIndex !== undefined &&
      dragState.targetSectionIndex !== null
    ) {
      const src = touchRef.current.sourceSectionIndex;
      const tgt = dragState.targetSectionIndex;
      if (src !== tgt) {
        setCategories((prev) => reorderArray(prev, src, tgt));
      }
    } else if (
      touchRef.current.type === "ITEM" &&
      touchRef.current.sourceCategoryId &&
      touchRef.current.sourceItemIndex !== undefined &&
      dragState.targetItemIndex !== null
    ) {
      const catId = touchRef.current.sourceCategoryId;
      const src = touchRef.current.sourceItemIndex;
      const tgt = dragState.targetItemIndex;
      if (src !== tgt) {
        setCategories((prev) =>
          prev.map((c) => (c.id === catId ? { ...c, items: reorderArray(c.items, src, tgt) } : c)),
        );
      }
    }
    touchRef.current = null;
    handleDragEnd();
  }

  function handleToggle(categoryId: string, widget: string) {
    setCategories((prev) =>
      prev.map((cat) => {
        if (cat.id !== categoryId) return cat;
        return {
          ...cat,
          items: cat.items.map((item) =>
            item.widget === widget ? { ...item, visible: !item.visible } : item,
          ),
        };
      }),
    );
  }

  async function save() {
    const accessToken = token();
    if (!accessToken) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const flattened = categories.flatMap((cat) =>
        cat.items.map((item) => ({ widget: item.widget, visible: item.visible })),
      );
      const updated = await savePersonalDashboard(organizationId, accessToken, flattened);
      onAccept(updated, "Your personal layout is saved and updated in your sidebar.");
      window.dispatchEvent(
        new CustomEvent("harbour:personal-layout-updated", { detail: updated }),
      );
    } catch (reason) {
      setError(fail(reason, "Your layout couldn’t be saved."));
    } finally {
      setBusy(false);
    }
  }

  async function reset() {
    const accessToken = token();
    if (!accessToken) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const updated = await resetPersonalDashboard(organizationId, accessToken);
      onAccept(updated, "Back to your organization’s layout.");
      window.dispatchEvent(
        new CustomEvent("harbour:personal-layout-updated", { detail: updated }),
      );
    } catch (reason) {
      setError(fail(reason, "Your layout couldn’t be reset."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="personal-dnd-manager" aria-label="Section-wise personal navigation manager">
      <div className="sr-only" aria-live="polite">
        {liveAnnouncement}
      </div>

      <div className="personal-dnd-container" role="list" aria-label="Navigation sections">
        {categories.map((cat, catIndex) => {
          const isDraggingSection =
            dragState.type === "SECTION" && dragState.sourceSectionIndex === catIndex;
          const isSectionDropTarget =
            dragState.type === "SECTION" &&
            dragState.targetSectionIndex === catIndex &&
            dragState.sourceSectionIndex !== catIndex;
          const isCrossCategoryProhibited =
            dragState.type === "ITEM" && dragState.sourceCategoryId !== cat.id;

          return (
            <section
              key={cat.id}
              data-section-index={catIndex}
              data-category-id={cat.id}
              className={`personal-category-card ${isDraggingSection ? "is-dragging-section" : ""} ${isSectionDropTarget ? "is-section-drop-target" : ""} ${isCrossCategoryProhibited ? "cross-cat-prohibited" : ""}`}
              aria-labelledby={`category-title-${cat.id}`}
              onDragOver={(e) => handleSectionDragOver(e, catIndex)}
              onDrop={(e) => handleSectionDrop(e, catIndex)}
            >
              <div className="personal-category-header">
                <div className="personal-category-title-group">
                  <span className="personal-category-badge">Section {catIndex + 1}</span>
                  <h3 id={`category-title-${cat.id}`} className="personal-category-title">
                    {cat.title}
                  </h3>
                  <span className="personal-category-count">
                    {cat.items.length} {cat.items.length === 1 ? "item" : "items"}
                  </span>
                </div>

                <div
                  className="personal-section-drag-handle"
                  draggable={true}
                  role="button"
                  tabIndex={0}
                  aria-label={`Reorder ${cat.title} section. Current position ${catIndex + 1} of ${categories.length}. Press Up or Down arrow key to reorder section.`}
                  title="Drag to reorder this section"
                  onDragStart={(e) => handleSectionDragStart(e, catIndex)}
                  onDragEnd={handleDragEnd}
                  onKeyDown={(e) => handleSectionKeyDown(e, catIndex, cat.title)}
                  onTouchStart={(e) => handleSectionTouchStart(e, catIndex)}
                  onTouchMove={handleTouchMove}
                  onTouchEnd={handleTouchEnd}
                >
                  <GripVertical size={15} aria-hidden="true" />
                  <span className="drag-handle-text">Drag section</span>
                </div>
              </div>

              <p className="personal-category-desc">{cat.description}</p>

              <div
                className="personal-items-list"
                role="list"
                aria-label={`Navigation items in ${cat.title}`}
                onDragOver={(e) => {
                  if (dragState.type === "ITEM") {
                    if (dragState.sourceCategoryId === cat.id) {
                      e.preventDefault();
                      e.dataTransfer.dropEffect = "move";
                    } else {
                      e.dataTransfer.dropEffect = "none";
                    }
                  }
                }}
              >
                {cat.items.map((row, itemIndex) => {
                  const meta = getSectionMeta(dashboard.role, row.widget);
                  const displayLabel = row.label || meta?.name || row.widget;
                  const displayDesc = row.description || meta?.description || "";
                  const isDraggingItem =
                    dragState.type === "ITEM" &&
                    dragState.sourceCategoryId === cat.id &&
                    dragState.sourceItemIndex === itemIndex;
                  const isItemDropTarget =
                    dragState.type === "ITEM" &&
                    dragState.targetCategoryId === cat.id &&
                    dragState.targetItemIndex === itemIndex &&
                    dragState.sourceItemIndex !== itemIndex;

                  return (
                    <div
                      key={row.widget}
                      data-item-widget={row.widget}
                      data-category-id={cat.id}
                      data-item-index={itemIndex}
                      className={`personal-item-row ${isDraggingItem ? "is-dragging-item" : ""} ${isItemDropTarget ? "is-item-drop-target" : ""}`}
                      role="listitem"
                      onDragOver={(e) => handleItemDragOver(e, cat.id, itemIndex)}
                      onDrop={(e) => handleItemDrop(e, cat.id, itemIndex)}
                    >
                      <div
                        className="personal-item-drag-handle"
                        draggable={true}
                        role="button"
                        tabIndex={0}
                        aria-label={`Reorder ${displayLabel}. Current position ${itemIndex + 1} of ${cat.items.length} in ${cat.title}. Press Up or Down arrow key to reorder.`}
                        title={`Drag to reorder ${displayLabel} within ${cat.title}`}
                        onDragStart={(e) => handleItemDragStart(e, cat.id, itemIndex)}
                        onDragEnd={handleDragEnd}
                        onKeyDown={(e) =>
                          handleItemKeyDown(e, cat.id, itemIndex, displayLabel, cat.title)
                        }
                        onTouchStart={(e) => handleItemTouchStart(e, cat.id, itemIndex)}
                        onTouchMove={handleTouchMove}
                        onTouchEnd={handleTouchEnd}
                      >
                        <GripVertical size={15} aria-hidden="true" />
                      </div>

                      <div className="personal-item-content">
                        <label className="phase-nine-check personal-check-label">
                          <input
                            type="checkbox"
                            checked={row.visible}
                            onChange={() => handleToggle(cat.id, row.widget)}
                          />
                          <div className="personal-row-text">
                            <div className="personal-row-title-line">
                              <strong className="personal-row-title">{displayLabel}</strong>
                              <span
                                className={`layout-row-tag ${row.visible ? "tag-live" : "tag-hidden"}`}
                              >
                                {row.visible ? "Visible" : "Hidden"}
                              </span>
                            </div>
                            {displayDesc && <p className="personal-row-desc">{displayDesc}</p>}
                          </div>
                        </label>
                        {dashboard.role === "RESIDENT" && (
                          <div className="sr-only">
                            <button
                              type="button"
                              aria-label={`Move ${displayLabel} up`}
                              onClick={() => {
                                if (itemIndex > 0) {
                                  setCategories((prev) =>
                                    prev.map((c) =>
                                      c.id === cat.id
                                        ? { ...c, items: reorderArray(c.items, itemIndex, itemIndex - 1) }
                                        : c,
                                    ),
                                  );
                                }
                              }}
                            >
                              Move {displayLabel} up
                            </button>
                            <button
                              type="button"
                              aria-label={`Move ${displayLabel} down`}
                              onClick={() => {
                                if (itemIndex < cat.items.length - 1) {
                                  setCategories((prev) =>
                                    prev.map((c) =>
                                      c.id === cat.id
                                        ? { ...c, items: reorderArray(c.items, itemIndex, itemIndex + 1) }
                                        : c,
                                    ),
                                  );
                                }
                              }}
                            >
                              Move {displayLabel} down
                            </button>
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          );
        })}
      </div>

      <div className="phase-nine-form-actions layout-actions">
        <button
          className="button button-primary"
          type="button"
          disabled={busy}
          onClick={() => void save()}
        >
          {busy ? "Saving…" : "Save my layout"}
        </button>
        <button
          className="button button-quiet"
          type="button"
          disabled={busy || !dashboard.has_personal_preferences}
          onClick={() => void reset()}
        >
          Reset to organization layout
        </button>
      </div>
      {notice && (
        <p role="status" className="layout-notice">
          {notice}
        </p>
      )}
      {error && (
        <p className="form-alert" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export const ManagerPersonalDndCustomizer = RolePersonalDndCustomizer;

function PersonalCustomizer({
  organizationId,
  onChanged,
  role,
}: {
  organizationId: number;
  onChanged: (dashboard: EffectiveDashboard) => void;
  role?: string;
}) {
  const { token, fail } = useGuard();
  const [dashboard, setDashboard] = useState<EffectiveDashboard | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const accessToken = token();
    if (!accessToken) return;
    const controller = new AbortController();
    getDashboard(organizationId, accessToken, controller.signal)
      .then((value) => {
        setDashboard(value);
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          if (role === "ORGANIZATION_ADMIN") {
            const orgSections: DashboardSection[] = [
              { widget: "overview", visible: true, label: "Overview", title: null, description: "Organization Control Centre overview", path: "/app/org-admin?section=overview", category: "CONTROL CENTRE" },
              { widget: "people", visible: true, label: "People & Access", title: null, description: "Manage members, roles, and invitations", path: "/app/org-admin?section=people", category: "ADMINISTRATION & PEOPLE" },
              { widget: "admins", visible: true, label: "Organization Admins", title: null, description: "View and invite organization administrators", path: "/app/org-admin?section=admins", category: "ADMINISTRATION & PEOPLE" },
              { widget: "managers", visible: true, label: "Manager Oversight", title: null, description: "Manager team overview and workload", path: "/app/org-admin?section=managers", category: "ADMINISTRATION & PEOPLE" },
              { widget: "staff", visible: true, label: "Staff Monitoring", title: null, description: "Staff roster and active task assignments", path: "/app/org-admin?section=staff", category: "ADMINISTRATION & PEOPLE" },
              { widget: "buildings", visible: true, label: "Buildings & Spaces", title: null, description: "Property buildings, floors, rooms, and spaces", path: "/app/org-admin?section=buildings", category: "PROPERTY & OPERATIONS" },
              { widget: "complaints", visible: true, label: "Maintenance & Complaints", title: null, description: "Track and resolve maintenance issues across the organization", path: "/app/org-admin?section=complaints", category: "PROPERTY & OPERATIONS" },
              { widget: "repair-history", visible: true, label: "Repair History & Timestamps", title: null, description: "Comprehensive repair audit trail and metrics", path: "/app/org-admin?section=repair-history", category: "PROPERTY & OPERATIONS" },
              { widget: "bookings", visible: true, label: "Bookings & Resources", title: null, description: "Shared space reservations and calendar", path: "/app/org-admin?section=bookings", category: "PROPERTY & OPERATIONS" },
              { widget: "announcements", visible: true, label: "Announcements", title: null, description: "Official broadcasts and notices", path: "/app/org-admin?section=announcements", category: "PROPERTY & OPERATIONS" },
              { widget: "reports", visible: true, label: "Reports & Analytics", title: null, description: "Organization performance and resolution time reports", path: "/app/org-admin?section=reports", category: "INSIGHTS & AUDIT" },
              { widget: "activity", visible: true, label: "Organization Activity", title: null, description: "Audit trail of actions and system events", path: "/app/org-admin?section=activity", category: "INSIGHTS & AUDIT" },
              { widget: "settings", visible: true, label: "Organization Settings", title: null, description: "Organization configuration and preferences", path: "/app/org-admin?section=settings", category: "INSIGHTS & AUDIT" },
            ];
            setDashboard({
              organization_id: organizationId,
              role: "ORGANIZATION_ADMIN",
              preset: "other",
              labels: {},
              sections: orgSections,
              organization_sections: orgSections,
              has_personal_preferences: false,
            });
          } else {
            setError(fail(reason, "Your dashboard couldn’t be loaded."));
          }
        }
      });
    return () => controller.abort();
  }, [organizationId, token, fail, role]);

  function accept(value: EffectiveDashboard, message: string) {
    setDashboard(value);
    setNotice(message);
    onChanged(value);
  }

  return (
    <section className="phase-nine-panel" aria-labelledby="personal-layout-title">
      <div className="phase-nine-panel-heading">
        <div>
          <h2 id="personal-layout-title">My personal dashboard</h2>
          <p>
            Organise your personal navigation by rearranging sections and their items. Drag sections to change their order and drag items to reorder them within each section. These settings affect only your personal view.
          </p>
        </div>
      </div>
      {!dashboard && !error && <p role="status">Loading your layout…</p>}

      {dashboard && (
        <RolePersonalDndCustomizer
          dashboard={dashboard}
          organizationId={organizationId}
          onAccept={accept}
          busy={busy}
          setBusy={setBusy}
          error={error}
          setError={setError}
          notice={notice}
          setNotice={setNotice}
        />
      )}
    </section>
  );
}

function PresetChanger({
  organizationId,
  config,
  onApplied,
}: {
  organizationId: number;
  config: ExperienceConfig;
  onApplied: () => void;
}) {
  const { token, fail } = useGuard();
  const hq = useContext(HqEditContext);
  const [target, setTarget] = useState(config.preset);
  const [summary, setSummary] = useState<PresetChangeSummary | null>(null);
  const [strategy, setStrategy] = useState<Exclude<PresetStrategy, "preview">>("keep");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const labels = Object.fromEntries(config.catalog.widgets.map((widget) => [widget.id, widget.label]));

  async function preview() {
    const accessToken = token();
    if (!accessToken) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      setSummary(await changePreset(organizationId, accessToken, { preset: target, strategy: "preview", confirm: false }, hq));
      setConfirmed(false);
    } catch (reason) {
      setError(fail(reason, "The change couldn’t be previewed."));
    } finally {
      setBusy(false);
    }
  }

  async function apply() {
    const accessToken = token();
    if (!accessToken) return;
    setBusy(true);
    setError("");
    try {
      await changePreset(organizationId, accessToken, { preset: target, strategy, confirm: true }, hq);
      setSummary(null);
      setNotice("Organization type updated. Your information, contacts and custom fields were preserved.");
      onApplied();
    } catch (reason) {
      setError(fail(reason, "The change couldn’t be applied."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="phase-nine-panel" aria-labelledby="preset-title">
      <div className="phase-nine-panel-heading">
        <div>
          <h2 id="preset-title">Organization type preset</h2>
          <p>
            The organization type establishes starting terminology, section order, and default features.
            Preview before applying. Existing building details, contacts, and tickets remain intact.
          </p>
        </div>
      </div>
      <div className="phase-nine-form">
        <label className="phase-nine-field">
          <span>Preset type</span>
          <select value={target} onChange={(event) => { setTarget(event.target.value); setSummary(null); }}>
            {config.catalog.presets.map((preset) => (
              <option key={preset.id} value={preset.id}>
                {preset.label}{preset.id === config.preset ? " (current)" : ""}
              </option>
            ))}
          </select>
        </label>
        <div className="phase-nine-form-actions">
          <button
            className="button button-quiet"
            type="button"
            disabled={busy || target === config.preset}
            onClick={() => void preview()}
          >
            Preview preset change
          </button>
        </div>
      </div>
      {summary && (
        <div className="preset-preview" role="region" aria-label="Type change preview">
          <h3>Impact of switching to {summary.new_preset}</h3>
          <ul>
            {summary.layout_changes.map((change) => (
              <li key={change.role}>
                <strong>{ROLE_LABEL[change.role]}:</strong>{" "}
                {change.would_add.length === 0 && change.would_hide.length === 0
                  ? "no section changes"
                  : [
                      change.would_add.length ? `adds ${change.would_add.map((id) => labels[id] ?? id).join(", ")}` : "",
                      change.would_hide.length ? `hides ${change.would_hide.map((id) => labels[id] ?? id).join(", ")}` : "",
                    ].filter(Boolean).join("; ")}
              </li>
            ))}
          </ul>
          {summary.custom_labels_in_conflict.length > 0 && (
            <p>Your custom headings for {summary.custom_labels_in_conflict.join(", ")} will be retained unless reset is chosen.</p>
          )}
          <fieldset className="preset-strategy">
            <legend>Layout migration strategy</legend>
            <label>
              <input type="radio" name="strategy" checked={strategy === "keep"} onChange={() => setStrategy("keep")} />
              Keep existing layouts, change only the preset type
            </label>
            <label>
              <input type="radio" name="strategy" checked={strategy === "merge"} onChange={() => setStrategy("merge")} />
              Merge — keep custom layouts and add any new sections from preset
            </label>
            <label>
              <input type="radio" name="strategy" checked={strategy === "reset"} onChange={() => setStrategy("reset")} />
              Reset layouts and headings to preset defaults
            </label>
          </fieldset>
          <label className="phase-nine-check">
            <input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
            <span>I confirm and want to apply this organization type change</span>
          </label>
          <button
            className="button button-primary"
            type="button"
            disabled={busy || !confirmed}
            onClick={() => void apply()}
          >
            Apply preset change
          </button>
        </div>
      )}
      {notice && <p role="status" className="layout-notice">{notice}</p>}
      {error && <p className="form-alert" role="alert">{error}</p>}
    </section>
  );
}

function LabelsAndFeatures({
  organizationId,
  config,
  onChanged,
}: {
  organizationId: number;
  config: ExperienceConfig;
  onChanged: (config: ExperienceConfig) => void;
}) {
  const { token, fail } = useGuard();
  const hq = useContext(HqEditContext);
  const [labels, setLabels] = useState<Record<string, string>>(config.labels);
  const [disabled, setDisabled] = useState<string[]>(config.disabled_features);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    setLabels(config.labels);
    setDisabled(config.disabled_features);
  }, [config]);

  async function save() {
    const accessToken = token();
    if (!accessToken) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      onChanged(
        await updateExperienceSettings(organizationId, accessToken, {
          labels: Object.fromEntries(config.catalog.label_keys.map((key) => [key, labels[key]?.trim() || null])),
          disabled_features: disabled,
        }, hq),
      );
      setNotice("Terminology, headings and feature availability saved.");
    } catch (reason) {
      setError(fail(reason, "The settings couldn’t be saved."));
    } finally {
      setBusy(false);
    }
  }

  const named = (key: string) =>
    key === "resident_term"
      ? "What you call residents (e.g. Resident, Guest, Tenant, Student)"
      : `Default name for ${config.catalog.widgets.find((w) => w.id === key)?.label ?? key}`;

  return (
    <section className="phase-nine-panel" aria-labelledby="labels-title">
      <div className="phase-nine-panel-heading">
        <div>
          <h2 id="labels-title">Terminology and custom wording</h2>
          <p>
            Customize vocabulary and section titles throughout the organization.
            Turning a feature off hides it from member dashboards without deleting historical records.
          </p>
        </div>
      </div>
      <div className="phase-nine-form">
        {config.catalog.label_keys.map((key) => (
          <label key={key} className="phase-nine-field">
            <span>{named(key)}</span>
            <input
              value={labels[key] ?? ""}
              maxLength={40}
              placeholder={config.preset_labels[key] || "Default"}
              onChange={(event) => setLabels({ ...labels, [key]: event.target.value })}
            />
          </label>
        ))}
      </div>
      <fieldset className="preset-strategy">
        <legend>Organization-wide feature availability</legend>
        <p className="layout-notice">Uncheck any module to disable it across the organization.</p>
        {config.catalog.widgets.map((widget) => (
          <label key={widget.id}>
            <input
              type="checkbox"
              checked={!disabled.includes(widget.id)}
              onChange={(event) =>
                setDisabled(event.target.checked ? disabled.filter((id) => id !== widget.id) : [...disabled, widget.id])
              }
            />{" "}
            <strong>{widget.label}</strong> — <small>{widget.description}</small>
          </label>
        ))}
      </fieldset>
      <div className="phase-nine-form-actions">
        <button
          className="button button-primary"
          type="button"
          disabled={busy}
          onClick={() => void save()}
        >
          Save wording and features
        </button>
      </div>
      {notice && <p role="status" className="layout-notice">{notice}</p>}
      {error && <p className="form-alert" role="alert">{error}</p>}
    </section>
  );
}

function ResidentSectionsDirectory({
  rows,
  onToggle,
  disabledFeatures,
}: {
  rows: DashboardSection[];
  onToggle: (widget: string, visible: boolean) => void;
  disabledFeatures: Set<string>;
}) {
  const rowMap = useMemo(() => new Map(rows.map((r, i) => [r.widget, { ...r, order: i + 1 }])), [rows]);

  return (
    <section className="phase-nine-panel" aria-labelledby="resident-sections-title">
      <div className="phase-nine-panel-heading">
        <div>
          <h2 id="resident-sections-title">Actual Resident Dashboard sections</h2>
          <p>
            Every section below corresponds to a real, functional component inside the Resident workspace.
            Enable, disable, or review their status and destinations.
          </p>
        </div>
      </div>

      <div className="section-dir-grid">
        {Object.entries(RESIDENT_SECTIONS_INFO).map(([widgetId, info]) => {
          const row = rowMap.get(widgetId);
          const isGloballyDisabled = disabledFeatures.has(widgetId);
          const isVisible = row?.visible ?? true;
          const currentHeading = row?.title || row?.label || info.name;

          return (
            <div
              key={widgetId}
              className={`section-dir-card ${!isVisible || isGloballyDisabled ? "is-disabled" : ""}`}
            >
              <div className="section-dir-header">
                <div className="section-dir-title-area">
                  <span className="section-dir-subtitle">{info.category}</span>
                  <span className="section-dir-title">{currentHeading}</span>
                </div>
                {row && <span className="section-dir-order" title="Display Order">#{row.order}</span>}
              </div>

              <p className="section-dir-desc">{info.details}</p>

              <div className="section-dir-footer">
                <span className="section-dir-target">{info.path}</span>
                <label className="phase-nine-check" style={{ margin: 0 }}>
                  <input
                    type="checkbox"
                    checked={isVisible && !isGloballyDisabled}
                    disabled={isGloballyDisabled}
                    onChange={(e) => onToggle(widgetId, e.target.checked)}
                  />
                  <span>
                    {isGloballyDisabled
                      ? "Disabled in Org"
                      : isVisible
                      ? "Visible to Residents"
                      : "Hidden"}
                  </span>
                </label>
              </div>
            </div>
          );
        })}

        <div className="section-dir-card is-disabled" style={{ borderStyle: "dashed" }}>
          <div className="section-dir-header">
            <div className="section-dir-title-area">
              <span className="section-dir-subtitle">ADMINISTRATION</span>
              <span className="section-dir-title">Members & Invitations</span>
            </div>
            <span className="section-dir-order" title="Restricted">🔒</span>
          </div>
          <p className="section-dir-desc">
            Restricted to Organization Managers only. Residents do not have access to manage member roles or invitations.
          </p>
          <div className="section-dir-footer">
            <span className="section-dir-target">/app/members</span>
            <span className="layout-row-tag tag-off">Restricted to Manager</span>
          </div>
        </div>
      </div>
    </section>
  );
}

function LiveResidentPreview({
  rows,
  role,
}: {
  rows: DashboardSection[];
  role: DashboardRole;
}) {
  const visibleRows = rows.filter((r) => r.visible);

  return (
    <section className="layout-preview-box" role="region" aria-label="Layout preview">
      <div className="layout-preview-header">
        <h3>{ROLE_LABEL[role]} would see</h3>
        <p>
          This live simulation represents the active sections and their exact display order on the {ROLE_LABEL[role].toLowerCase()} home workspace.
        </p>
      </div>

      {visibleRows.length === 0 ? (
        <p className="layout-notice">No sections are currently visible. At least one section must be enabled.</p>
      ) : (
        <ol className="layout-preview-list">
          {visibleRows.map((row, index) => {
            const heading = row.title ?? row.label;
            return (
              <li key={row.widget} className="layout-preview-card">
                <div className="layout-preview-card-header">
                  <span className="layout-preview-order">#{index + 1}</span>
                  <strong className="layout-preview-card-title">{heading}</strong>
                  <span className="layout-preview-badge">Live feature</span>
                </div>
                <p className="layout-preview-card-desc">{row.description}</p>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

export function DashboardSettingsPage({
  organizationId,
  role,
  onChanged,
  hq = false,
}: {
  organizationId: number;
  role: DashboardRole | "ORGANIZATION_ADMIN";
  onChanged: (dashboard?: EffectiveDashboard) => void;
  /** Harbour HQ editing a workspace: uses the platform API, no personal tab. */
  hq?: boolean;
}) {
  return (
    <HqEditContext.Provider value={hq}>
      <DashboardSettingsInner organizationId={organizationId} role={role} onChanged={onChanged} hq={hq} />
    </HqEditContext.Provider>
  );
}

function DashboardSettingsInner({
  organizationId,
  role,
  onChanged,
  hq,
}: {
  organizationId: number;
  role: DashboardRole | "ORGANIZATION_ADMIN";
  onChanged: (dashboard?: EffectiveDashboard) => void;
  hq: boolean;
}) {
  const { token, fail } = useGuard();
  const manager = hq || role === "MANAGER";

  const [activeTab, setActiveTab] = useState<"layout" | "sections" | "appearance" | "preview" | "personal">("layout");
  const [selectedRole, setSelectedRole] = useState<DashboardRole>("RESIDENT");
  const [config, setConfig] = useState<ExperienceConfig | null>(null);
  const [rows, setRows] = useState<DashboardSection[]>([]);
  const [builderDragIndex, setBuilderDragIndex] = useState<number | null>(null);
  const [builderDropIndex, setBuilderDropIndex] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  const [showResetConfirm, setShowResetConfirm] = useState(false);

  useEffect(() => {
    if (!manager) return;
    const accessToken = token();
    if (!accessToken) return;
    const controller = new AbortController();
    getExperience(organizationId, accessToken, controller.signal, hq)
      .then((cfg) => {
        setConfig(cfg);
        setRows(cfg.layouts[selectedRole]?.draft ?? []);
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(fail(reason, "Dashboard settings couldn’t be loaded."));
      });
    return () => controller.abort();
  }, [organizationId, manager, reload, selectedRole, token, fail, hq]);

  const activeLayout = config?.layouts[selectedRole];
  const disabledFeatures = useMemo(() => new Set(config?.disabled_features ?? []), [config]);
  const unavailable = useMemo(
    () => config?.catalog.widgets.filter((w) => !w.roles.includes(selectedRole)) ?? [],
    [config, selectedRole],
  );

  const hasUnsavedEdits = useMemo(() => {
    if (!activeLayout) return false;
    const original = activeLayout.draft.map((r) => ({ widget: r.widget, visible: r.visible, title: r.title ?? null }));
    const current = rows.map((r) => ({ widget: r.widget, visible: r.visible, title: r.title ?? null }));
    return JSON.stringify(original) !== JSON.stringify(current);
  }, [activeLayout, rows]);

  async function handleSaveDraft() {
    const accessToken = token();
    if (!accessToken) return;
    setBusy(true);
    setError("");
    setNotice("");
    const payload = rows.map((r) => ({ widget: r.widget, visible: r.visible, title: r.title || null }));
    try {
      const updated = await saveLayoutDraft(organizationId, accessToken, selectedRole, payload, hq);
      setConfig(updated);
      setRows(updated.layouts[selectedRole]?.draft ?? rows);
      setNotice("Draft saved successfully. Changes remain private until published.");
      onChanged();
    } catch (reason) {
      setError(fail(reason, "Draft could not be saved."));
    } finally {
      setBusy(false);
    }
  }

  async function handlePublish() {
    const accessToken = token();
    if (!accessToken) return;
    setBusy(true);
    setError("");
    setNotice("");
    const payload = rows.map((r) => ({ widget: r.widget, visible: r.visible, title: r.title || null }));
    try {
      await saveLayoutDraft(organizationId, accessToken, selectedRole, payload, hq);
      const updated = await publishLayout(organizationId, accessToken, selectedRole, hq);
      setConfig(updated);
      setRows(updated.layouts[selectedRole]?.draft ?? rows);
      setNotice(`Published! ${ROLE_LABEL[selectedRole]} now see this updated dashboard.`);
      onChanged();
    } catch (reason) {
      setError(fail(reason, "Layout could not be published."));
    } finally {
      setBusy(false);
    }
  }

  async function handleResetToPreset() {
    const accessToken = token();
    if (!accessToken) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const updated = await resetLayout(organizationId, accessToken, selectedRole, hq);
      setConfig(updated);
      setRows(updated.layouts[selectedRole]?.draft ?? []);
      setShowResetConfirm(false);
      setNotice(`Reset to default organization layout for ${ROLE_LABEL[selectedRole].toLowerCase()}.`);
      onChanged();
    } catch (reason) {
      setError(fail(reason, "Reset failed."));
    } finally {
      setBusy(false);
    }
  }

  function handleToggleSection(widgetId: string, visible: boolean) {
    setRows((prev) =>
      prev.map((item) => (item.widget === widgetId ? { ...item, visible } : item)),
    );
  }

  if (!manager) {
    return (
      <section className="phase-nine-page" aria-labelledby="dashboard-settings-title">
        <p className="section-overline">PERSONALIZE</p>
        <h1 id="dashboard-settings-title">Customize my dashboard</h1>
        <p className="account-lede">
          Arrange and prioritize the sections your organization provides.
        </p>
        <PersonalCustomizer organizationId={organizationId} onChanged={(updated) => onChanged(updated)} role={role} />
      </section>
    );
  }

  return (
    <section className="phase-nine-page" aria-labelledby="dashboard-settings-title">
      <p className="section-overline">{hq ? "HARBOUR HQ · WORKSPACE DASHBOARDS" : "RESIDENT EXPERIENCE MANAGEMENT"}</p>
      <h1 id="dashboard-settings-title">{hq ? "Dashboard setup" : "Resident Dashboard Management Centre"}</h1>
      <p className="account-lede">
        {hq
          ? "Choose what each role sees in this workspace. Only Harbour HQ can change this; drafts stay private until published."
          : "Configure layout, section order, visibility, and appearance for residents in this organization. Drafts stay private until published."}
      </p>

      {/* Classification Tabs - Always visible */}
      <nav className="phase-nine-tabs" role="tablist" aria-label="Management Centre navigation" style={{ marginBottom: "1.25rem" }}>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "layout"}
          className={`phase-nine-tab ${activeTab === "layout" ? "is-active" : ""}`}
          aria-current={activeTab === "layout" ? "page" : undefined}
          onClick={() => setActiveTab("layout")}
        >
          <Layers size={14} aria-hidden="true" style={{ marginRight: "0.35rem" }} />
          A. Dashboard Layout & Ordering
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "sections"}
          className={`phase-nine-tab ${activeTab === "sections" ? "is-active" : ""}`}
          aria-current={activeTab === "sections" ? "page" : undefined}
          onClick={() => setActiveTab("sections")}
        >
          <Sliders size={14} aria-hidden="true" style={{ marginRight: "0.35rem" }} />
          B. Resident Sections ({Object.keys(RESIDENT_SECTIONS_INFO).length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "appearance"}
          className={`phase-nine-tab ${activeTab === "appearance" ? "is-active" : ""}`}
          aria-current={activeTab === "appearance" ? "page" : undefined}
          onClick={() => setActiveTab("appearance")}
        >
          <Sparkles size={14} aria-hidden="true" style={{ marginRight: "0.35rem" }} />
          C. Appearance & Presets
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "preview"}
          className={`phase-nine-tab ${activeTab === "preview" ? "is-active" : ""}`}
          aria-current={activeTab === "preview" ? "page" : undefined}
          onClick={() => setActiveTab("preview")}
        >
          <Eye size={14} aria-hidden="true" style={{ marginRight: "0.35rem" }} />
          D. Live Resident Preview
        </button>
        {!hq && (
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "personal"}
            className={`phase-nine-tab ${activeTab === "personal" ? "is-active" : ""}`}
            aria-current={activeTab === "personal" ? "page" : undefined}
            onClick={() => setActiveTab("personal")}
          >
            <User size={14} aria-hidden="true" style={{ marginRight: "0.35rem" }} />
            My Personal Dashboard
          </button>
        )}
      </nav>

      {/* Tab E: Personal Customizer can render independently */}
      {activeTab === "personal" && (
        <PersonalCustomizer organizationId={organizationId} onChanged={(updated) => onChanged(updated)} role={role} />
      )}

      {/* For Tabs A-D: Render organization layout configuration */}
      {activeTab !== "personal" && (
        <>
          {error && (
            <div className="dashboard-error" role="alert" style={{ marginBottom: "1rem", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <AlertTriangle size={18} aria-hidden="true" />
                <span>{error}</span>
              </div>
              <button
                type="button"
                className="dashboard-retry"
                onClick={() => {
                  setError("");
                  setReload((v) => v + 1);
                }}
              >
                <RotateCcw size={14} aria-hidden="true" /> Try again
              </button>
            </div>
          )}

          {notice && <p role="status" className="layout-notice" style={{ background: "var(--surface-2)", padding: "0.6rem 0.8rem", borderRadius: "6px", color: "var(--text)", marginBottom: "1rem" }}>{notice}</p>}

          {!config && !error && <p role="status">Loading dashboard configuration…</p>}

          {config && activeLayout && (
            <>
              {/* Top Status & Fast Action Banner */}
              <div className="experience-status-banner">
                <div className="experience-status-info">
                  {hasUnsavedEdits ? (
                    <span className="experience-status-badge unsaved">
                      <AlertTriangle size={14} aria-hidden="true" /> Unsaved changes in this session
                    </span>
                  ) : activeLayout.has_unpublished_changes ? (
                    <span className="experience-status-badge draft">
                      <Clock size={14} aria-hidden="true" /> Saved draft (Unpublished)
                    </span>
                  ) : activeLayout.published ? (
                    <span className="experience-status-badge published">
                      <CheckCircle2 size={14} aria-hidden="true" /> Published (Version {activeLayout.version})
                    </span>
                  ) : (
                    <span className="experience-status-badge default">
                      <Sliders size={14} aria-hidden="true" /> Using default preset layout
                    </span>
                  )}

                  <span className="experience-status-meta">
                    {activeLayout.published_at
                      ? `Last published on ${formatDate(activeLayout.published_at)}`
                      : `Configuring ${ROLE_LABEL[selectedRole]}`}
                  </span>
                </div>

                <div className="experience-status-actions">
                  <button
                    type="button"
                    className="button button-quiet"
                    disabled={busy}
                    onClick={() => void handleSaveDraft()}
                  >
                    <Save size={14} aria-hidden="true" /> Save draft
                  </button>
                  <button
                    type="button"
                    className="button button-primary"
                    disabled={busy}
                    onClick={() => void handlePublish()}
                  >
                    <Send size={14} aria-hidden="true" /> Publish to {ROLE_LABEL[selectedRole].toLowerCase()}
                  </button>
                  <button
                    type="button"
                    className="button button-quiet"
                    disabled={busy}
                    onClick={() => setShowResetConfirm(true)}
                  >
                    <RotateCcw size={14} aria-hidden="true" /> Reset to defaults
                  </button>
                </div>
              </div>

              {showResetConfirm && (
                <div className="confirm-reset-box" role="alertdialog" aria-labelledby="confirm-reset-title">
                  <h4 id="confirm-reset-title">Reset {ROLE_LABEL[selectedRole]} layout to default?</h4>
                  <p>
                    This will reset your section ordering and custom headings for {ROLE_LABEL[selectedRole].toLowerCase()} back to the default organization preset.
                    Existing tickets, shared space bookings, contacts, and messages are completely safe and will not be touched.
                  </p>
                  <div className="confirm-reset-actions">
                    <button
                      type="button"
                      className="button button-danger"
                      disabled={busy}
                      onClick={() => void handleResetToPreset()}
                    >
                      Confirm reset
                    </button>
                    <button
                      type="button"
                      className="button button-quiet"
                      onClick={() => setShowResetConfirm(false)}
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}

          {/* Tab A: Dashboard Layout & Ordering */}
          {activeTab === "layout" && (
            <section className="phase-nine-panel" aria-labelledby="layout-editor-title">
              <div className="phase-nine-panel-heading">
                <div>
                  <h2 id="layout-editor-title">Dashboard layout</h2>
                  <p>
                    Choose the sections each role sees and their order. Layouts only arrange features that
                    exist; they never grant extra access. Drafts stay private until you publish.
                  </p>
                </div>
                <label className="phase-nine-field">
                  <span>Role</span>
                  <select
                    value={selectedRole}
                    onChange={(event) => {
                      setSelectedRole(event.target.value as DashboardRole);
                      setShowResetConfirm(false);
                    }}
                  >
                    {(Object.keys(ROLE_LABEL) as DashboardRole[]).map((value) => (
                      <option key={value} value={value}>
                        {ROLE_LABEL[value]} {value === "RESIDENT" ? "(Primary)" : ""}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <p className="layout-state">
                {activeLayout.published ? `Published (version ${activeLayout.version}).` : "Using the type’s default layout."}
                {activeLayout.has_unpublished_changes && activeLayout.published ? " You have unpublished changes." : ""}
              </p>

              <ol className="layout-rows" aria-label={`${ROLE_LABEL[selectedRole]} layout`}>
                {rows.map((row, index) => {
                  const isGloballyDisabled = disabledFeatures.has(row.widget);
                  const isDragging = builderDragIndex === index;
                  const isDropTarget = builderDropIndex === index && builderDragIndex !== index;
                  const displayLabel = row.label || getSectionMeta(selectedRole, row.widget)?.name || row.widget;
                  return (
                    <li
                      key={row.widget}
                      className={`layout-row ${isDragging ? "is-dragging" : ""} ${isDropTarget ? "is-drop-target" : ""}`}
                      onDragOver={(e) => {
                        e.preventDefault();
                        e.dataTransfer.dropEffect = "move";
                        if (builderDropIndex !== index) setBuilderDropIndex(index);
                      }}
                      onDrop={(e) => {
                        e.preventDefault();
                        if (builderDragIndex !== null && builderDragIndex !== index) {
                          setRows((prev) => reorderArray(prev, builderDragIndex, index));
                        }
                        setBuilderDragIndex(null);
                        setBuilderDropIndex(null);
                      }}
                    >
                      <span className="layout-row-order">#{index + 1}</span>
                      <label className="phase-nine-check">
                        <input
                          type="checkbox"
                          checked={row.visible}
                          disabled={isGloballyDisabled}
                          onChange={(event) =>
                            setRows(rows.map((item) => (item.widget === row.widget ? { ...item, visible: event.target.checked } : item)))
                          }
                        />
                        <span>
                          <strong>{displayLabel}</strong>
                          {isGloballyDisabled ? " (turned off in org settings)" : ""}
                        </span>
                      </label>

                      <label className="phase-nine-field layout-rename">
                        <span className="sr-only">Heading for {row.widget}</span>
                        <input
                          value={row.title ?? ""}
                          maxLength={40}
                          placeholder="Custom heading"
                          aria-label={`Heading for ${row.widget}`}
                          onChange={(event) =>
                            setRows(rows.map((item) => (item.widget === row.widget ? { ...item, title: event.target.value || null } : item)))
                          }
                        />
                      </label>

                      <span className="layout-row-actions">
                        <div
                          className="resident-builder-drag-handle"
                          draggable={true}
                          role="button"
                          tabIndex={0}
                          aria-label={`Reorder ${displayLabel}. Current position ${index + 1} of ${rows.length}. Press Up or Down arrow key to reorder.`}
                          title={`Drag to reorder ${displayLabel}`}
                          onDragStart={(e) => {
                            e.dataTransfer.setData("text/plain", `builder-row:${index}`);
                            e.dataTransfer.effectAllowed = "move";
                            setBuilderDragIndex(index);
                          }}
                          onDragEnd={() => {
                            setBuilderDragIndex(null);
                            setBuilderDropIndex(null);
                          }}
                          onKeyDown={(e) => {
                            if (e.key === "ArrowUp") {
                              e.preventDefault();
                              if (index > 0) setRows((prev) => reorderArray(prev, index, index - 1));
                            } else if (e.key === "ArrowDown") {
                              e.preventDefault();
                              if (index < rows.length - 1) setRows((prev) => reorderArray(prev, index, index + 1));
                            }
                          }}
                        >
                          <GripVertical size={16} aria-hidden="true" />
                        </div>
                      </span>
                    </li>
                  );
                })}
              </ol>

              {unavailable.length > 0 && (
                <p className="layout-unavailable">
                  Not available to {ROLE_LABEL[selectedRole].toLowerCase()}: {unavailable.map((w) => w.label).join(", ")}.
                </p>
              )}

              <div className="phase-nine-form-actions layout-actions">
                <button
                  className="button button-quiet"
                  type="button"
                  onClick={() => setActiveTab("preview")}
                >
                  <Eye size={14} aria-hidden="true" /> Preview
                </button>
                <button
                  className="button button-quiet"
                  type="button"
                  disabled={busy}
                  onClick={() => void handleSaveDraft()}
                >
                  Save draft
                </button>
                <button
                  className="button button-primary"
                  type="button"
                  disabled={busy}
                  onClick={() => void handlePublish()}
                >
                  Publish
                </button>
                <button
                  className="button button-quiet"
                  type="button"
                  disabled={busy}
                  onClick={() => setShowResetConfirm(true)}
                >
                  Reset to preset
                </button>
              </div>

              {/* Inline preview */}
              <LiveResidentPreview rows={rows} role={selectedRole} />
            </section>
          )}

          {/* Tab B: Resident Sections Directory */}
          {activeTab === "sections" && (
            <ResidentSectionsDirectory
              rows={rows}
              onToggle={handleToggleSection}
              disabledFeatures={disabledFeatures}
            />
          )}

          {/* Tab C: Wording & Appearance */}
          {activeTab === "appearance" && (
            <>
              <PresetChanger
                organizationId={organizationId}
                config={config}
                onApplied={() => {
                  setReload((value) => value + 1);
                  onChanged();
                }}
              />
              <LabelsAndFeatures
                organizationId={organizationId}
                config={config}
                onChanged={(next) => {
                  setConfig(next);
                  onChanged();
                }}
              />
            </>
          )}

          {/* Tab D: Live Resident Preview */}
          {activeTab === "preview" && (
            <section className="phase-nine-panel" aria-labelledby="live-preview-title">
              <div className="phase-nine-panel-heading">
                <div>
                  <h2 id="live-preview-title">Live Resident Preview</h2>
                  <p>
                    Review how the Resident Dashboard appears based on current layout order, custom headings,
                    and visibility preferences. Draft modifications can be published directly from here.
                  </p>
                </div>
              </div>

              <LiveResidentPreview rows={rows} role={selectedRole} />

              <div className="phase-nine-form-actions layout-actions">
                <button
                  className="button button-primary"
                  type="button"
                  disabled={busy}
                  onClick={() => void handlePublish()}
                >
                  <Send size={14} aria-hidden="true" /> Publish changes now
                </button>
                <button
                  className="button button-quiet"
                  type="button"
                  disabled={busy}
                  onClick={() => void handleSaveDraft()}
                >
                  <Save size={14} aria-hidden="true" /> Save draft
                </button>
                <button
                  className="button button-quiet"
                  type="button"
                  disabled={busy}
                  onClick={() => setShowResetConfirm(true)}
                >
                  Reset to preset
                </button>
              </div>
            </section>
          )}

            </>
          )}
        </>
      )}
    </section>
  );
}
