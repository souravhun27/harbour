import { Suspense, lazy, useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  Building2,
  LogOut,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  ShieldCheck,
  Sun,
  Menu,
  X,
  ArrowLeft,
} from "lucide-react";
import { NavIcon } from "./NavIcon";
import { AssistantWidget } from "./AssistantWidget";
import type { Navigate } from "../App";
import { PICK_WORKSPACE_KEY, useAuth } from "../auth/AuthContext";
import { WORKSPACE_KEY } from "../lib/doors";
import { NoWorkspaceYet, WorkspacePicker } from "./WorkspaceChoice";

// Large pages load only when someone opens them, so the workspace starts fast.
const PlatformConsole = lazy(() => import("../pages/PlatformConsole").then((m) => ({ default: m.PlatformConsole })));
const AnalyticsCenter = lazy(() => import("../pages/AnalyticsCenter").then((m) => ({ default: m.AnalyticsCenter })));
const BuildingsPage = lazy(() => import("../pages/BuildingsPage").then((m) => ({ default: m.BuildingsPage })));
const RoomOnCallPage = lazy(() => import("../pages/RoomOnCallPage").then((m) => ({ default: m.RoomOnCallPage })));
const OrganizationAdminCenter = lazy(() => import("../pages/OrganizationAdminCenter").then((m) => ({ default: m.OrganizationAdminCenter })));

/** v2: the workspace this tab last opened. */
const ACTIVE_ORG_KEY = "harbour.active-organization";
import { useTheme } from "../theme/ThemeContext";
import { NotificationCenter } from "./NotificationCenter";
import {
  ApiError,
  changePassword,
  errorMessage,
  conversationUnreadCount,
  getDashboard,
  getOrganizationInformation,
  listMyOrganizations,
} from "../lib/api";
import { RoleDashboard } from "../pages/DashboardPage";
import { AnnouncementWorkspace } from "../pages/AnnouncementWorkspace";
import { QRManagementPage } from "../pages/QRManagementPage";
import { MembersPage } from "../pages/MembersPage";
import { MessagesPage } from "../pages/MessagesPage";
import { InformationFieldsPanel } from "../pages/InformationFieldsPanel";
import { Brand } from "./Brand";
import { ErrorBoundary } from "./ErrorBoundary";
import { adminSectionLabel, type AdminSection } from "../pages/adminSections";
import type {
  DashboardSection,
  EffectiveDashboard,
  OrganizationAccessMembership,
  ManagerWidget,
  MembershipRole,
  UserProfile,
} from "../types/api";

const ROLE_NAMES: Record<string, string> = {
  OWNER: "Owner",
  ORGANIZATION_ADMIN: "Co-admin",
  MANAGER: "Manager",
  STAFF: "Staff",
  RESIDENT: "Resident",
};

/** A membership as the shell routes it: owners are shown the co-admin views. */
type ShellMembership = Omit<OrganizationAccessMembership, "role"> & {
  role: Exclude<MembershipRole, "OWNER">;
  is_owner: boolean;
};

type ShellView =
  | "dashboard"
  | "org-admin"
  | "spaces"
  | "buildings"
  | "building-detail"
  | "room-on-call"
  | "information"
  | "announcements"
  | "announcements-manage"
  | "announcement-detail"
  | "messages"
  | "dashboard-settings"
  | "qr-codes"
  | "members"
  | "analytics"
  | "account"
  | "platform"
  | "denied";

export interface ManagerNavItemConfig {
  id: string;
  label: string;
  category: string;
  symbol: string;
  path: string;
  isActive: (view: ShellView) => boolean;
}

export const MANAGER_NAV_CONFIG: Record<string, ManagerNavItemConfig> = {
  maintenance: {
    id: "maintenance",
    label: "Operations",
    category: "OVERVIEW & OPERATIONS",
    symbol: "overview-symbol",
    path: "/app",
    isActive: (view) => view === "dashboard",
  },
  buildings: {
    id: "buildings",
    label: "Buildings",
    category: "PROPERTY & SPACES",
    symbol: "spaces-symbol",
    path: "/app/buildings",
    isActive: (view) => view === "buildings" || view === "building-detail",
  },
  spaces: {
    id: "spaces",
    label: "Spaces & bookings",
    category: "PROPERTY & SPACES",
    symbol: "spaces-symbol",
    path: "/app/spaces",
    isActive: (view) => view === "spaces",
  },
  information: {
    id: "information",
    label: "Building information",
    category: "PROPERTY & SPACES",
    symbol: "information-symbol",
    path: "/app/information",
    isActive: (view) => view === "information",
  },
  announcements: {
    id: "announcements",
    label: "Announcements",
    category: "COMMUNICATION",
    symbol: "information-symbol",
    path: "/app/announcements",
    isActive: (view) => view === "announcements" || view === "announcement-detail",
  },
  announcements_manage: {
    id: "announcements_manage",
    label: "Manage announcements",
    category: "COMMUNICATION",
    symbol: "platform-symbol",
    path: "/app/announcements/manage",
    isActive: (view) => view === "announcements-manage",
  },
  conversations: {
    id: "conversations",
    label: "Messages",
    category: "COMMUNICATION",
    symbol: "information-symbol",
    path: "/app/messages",
    isActive: (view) => view === "messages",
  },
  members: {
    id: "members",
    label: "Members and invitations",
    category: "PEOPLE & ACCESS",
    symbol: "platform-symbol",
    path: "/app/members",
    isActive: (view) => view === "members",
  },
  qr_codes: {
    id: "qr_codes",
    label: "Room and asset QR codes",
    category: "PEOPLE & ACCESS",
    symbol: "platform-symbol",
    path: "/app/qr-codes",
    isActive: (view) => view === "qr-codes",
  },
  analytics: {
    id: "analytics",
    label: "Analytics",
    category: "CONFIGURATION & CUSTOMIZATION",
    symbol: "platform-symbol",
    path: "/app/analytics",
    isActive: (view) => view === "analytics",
  },
};

function initials(name: string): string {
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}

function ShellLoading({ message }: { message: string }) {
  return (
    <div className="dashboard-shell-state" role="status" aria-live="polite">
      <span className="shell-state-mark" aria-hidden="true"><RefreshCw size={18} /></span>
      <h1>Preparing your workspace</h1>
      <p>{message}</p>
    </div>
  );
}

function ShellError({
  message,
  retry,
}: {
  message: string;
  retry: () => void;
}) {
  return (
    <div className="dashboard-shell-state" role="alert">
      <span className="shell-state-mark" aria-hidden="true"><Building2 size={18} /></span>
      <h1>We couldn’t load your organizations</h1>
      <p>{message}</p>
      <button className="button button-primary" type="button" onClick={retry}>
        <RefreshCw size={15} aria-hidden="true" /> Try again
      </button>
    </div>
  );
}

function AccessDenied() {
  return (
    <div className="dashboard-access-denied" role="alert">
      <ShieldCheck size={23} aria-hidden="true" />
      <h1>This dashboard isn’t available to this account</h1>
      <p>Use the organization selector to choose a workspace where you have an active membership and matching role. Platform access is separate.</p>
    </div>
  );
}

function ChangePasswordForm() {
  const { getAccessToken, adoptToken, invalidateSession } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setDone(false);
    if (next.length < 12) return setError("Use at least 12 characters for the new password.");
    if (next !== confirm) return setError("The two new passwords don’t match.");
    const token = getAccessToken();
    if (!token) return invalidateSession();
    setBusy(true);
    try {
      const result = await changePassword(token, current, next);
      await adoptToken(result.access_token);
      setCurrent("");
      setNext("");
      setConfirm("");
      setDone(true);
    } catch (reason) {
      setError(errorMessage(reason, "Your password couldn’t be changed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="account-password" onSubmit={(event) => void submit(event)} noValidate aria-labelledby="change-password-title">
      <h2 id="change-password-title">Change password</h2>
      <p className="account-lede">You’ll stay signed in here; other devices will be signed out.</p>
      {error && <p className="form-alert" role="alert">{error}</p>}
      {done && <p className="platform-notice" role="status">Password changed. Other devices have been signed out.</p>}
      <div className="form-field">
        <label htmlFor="current-password">Current password</label>
        <input id="current-password" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
      </div>
      <div className="form-field">
        <label htmlFor="new-password">New password</label>
        <input id="new-password" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} aria-describedby="new-password-hint" />
        <small id="new-password-hint">At least 12 characters.</small>
      </div>
      <div className="form-field">
        <label htmlFor="confirm-password">Repeat new password</label>
        <input id="confirm-password" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
      </div>
      <button className="button button-primary" type="submit" disabled={busy || !current || !next}>
        {busy ? "Changing…" : "Change password"}
      </button>
    </form>
  );
}

function AccountView({ user }: { user: UserProfile }) {
  return (
    <section className="account-page dashboard-account-page" aria-labelledby="account-page-title">
      <p className="section-overline">YOUR HARBOUR PROFILE</p>
      <h1 id="account-page-title">My account</h1>
      <p className="account-lede">Profile and membership details returned by your authenticated session.</p>
      <div className="account-details">
        <div><span>FULL NAME</span><strong>{user.full_name}</strong></div>
        <div><span>EMAIL ADDRESS</span><strong>{user.email}</strong></div>
        <div><span>ACCOUNT STATUS</span><strong className="account-active"><i /> {user.is_active ? "Active" : "Inactive"}</strong></div>
        <div><span>PLATFORM ACCESS</span><strong>{user.is_platform_admin ? "Provisioned administrator" : "Organization access only"}</strong></div>
      </div>
      <ChangePasswordForm />
    </section>
  );
}

export function AppShell({
  user,
  pathname,
  navigate,
}: {
  user: UserProfile;
  pathname: string;
  navigate: Navigate;
}) {
  const { signOut, getAccessToken, invalidateSession } = useAuth();
  const { theme, toggleTheme } = useTheme();
  // Phones: the menu is hidden behind a "Menu" button and opens as a full list.
  const [isMobileNavOpen, setIsMobileNavOpen] = useState(false);
  useEffect(() => {
    setIsMobileNavOpen(false);
  }, [pathname]);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    try {
      return localStorage.getItem("harbour-sidebar-collapsed") === "true";
    } catch {
      return false;
    }
  });

  const toggleSidebar = useCallback(() => {
    setIsSidebarCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("harbour-sidebar-collapsed", String(next));
      } catch {
        // Storage restricted
      }
      return next;
    });
  }, []);

  const [memberships, setMemberships] = useState<OrganizationAccessMembership[]>([]);
  const [membershipStatus, setMembershipStatus] = useState<"loading" | "loaded" | "error">("loading");
  const [membershipError, setMembershipError] = useState("");
  const [membershipRetry, setMembershipRetry] = useState(0);
  const [activeOrganizationId, setActiveOrganizationId] = useState<number | null>(null);
  const [pickWorkspace, setPickWorkspace] = useState(false);
  const [workspaceNotice, setWorkspaceNotice] = useState("");
  const [managerWidgets, setManagerWidgets] = useState<ManagerWidget[]>([
    "maintenance",
    "bookings",
    "spaces",
    "information",
  ]);
  const [managerPreferencesError, setManagerPreferencesError] = useState("");
  const [isSigningOut, setIsSigningOut] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setMembershipStatus("loading");
    setMembershipError("");
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => controller.abort();
    }

    listMyOrganizations(token, controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return;
        const active = items.filter(
          (membership) =>
            membership.status === "ACTIVE" &&
            membership.organization_is_active,
        );
        setMemberships(active);
        setMembershipStatus("loaded");
        const requestedOrganizationId = Number(
          new URLSearchParams(window.location.search).get("organization_id"),
        );
        // v2: a branded workspace sign-in (/w/slug) or an earlier choice in
        // this tab decides which workspace opens; otherwise the first one.
        const wantedSlug = window.sessionStorage.getItem(WORKSPACE_KEY);
        const bySlug = active.find((membership) => membership.organization_slug === wantedSlug);
        const remembered = Number(window.sessionStorage.getItem(ACTIVE_ORG_KEY));
        if (wantedSlug) {
          window.sessionStorage.removeItem(WORKSPACE_KEY);
          if (bySlug) {
            window.sessionStorage.removeItem(PICK_WORKSPACE_KEY);
            window.sessionStorage.setItem(ACTIVE_ORG_KEY, String(bySlug.organization_id));
          } else {
            setWorkspaceNotice("This account isn’t part of that workspace, so Harbour opened one you belong to.");
          }
        }
        setActiveOrganizationId((currentId) => {
          if (active.some((membership) => membership.organization_id === requestedOrganizationId)) {
            return requestedOrganizationId;
          }
          if (bySlug) return bySlug.organization_id;
          if (active.some((membership) => membership.organization_id === currentId)) return currentId;
          if (active.some((membership) => membership.organization_id === remembered)) return remembered;
          return active[0]?.organization_id ?? null;
        });
        setPickWorkspace(
          active.length > 1 && !bySlug && window.sessionStorage.getItem(PICK_WORKSPACE_KEY) === "1",
        );
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          invalidateSession();
          return;
        }
        setMembershipError(
          error instanceof Error
            ? error.message
            : "Harbour could not verify your organization memberships.",
        );
        setMembershipStatus("error");
      });

    return () => controller.abort();
  }, [getAccessToken, invalidateSession, membershipRetry, user.id]);

  // v2: Harbour HQ has its own door (/hq) and session; the workspace app never
  // shows HQ tools, even to an account that is also an HQ account.
  const hqHere = Boolean(user.hq_session);

  // v2: the Owner sees everything a co-admin sees, plus the Owner area. For
  // routing and layouts an owner is treated as ORGANIZATION_ADMIN; `is_owner`
  // keeps the real seat for owner-only screens.
  const activeMembership = useMemo((): ShellMembership | undefined => {
    const found = memberships.find(
      (membership) => membership.organization_id === activeOrganizationId,
    );
    if (!found) return undefined;
    if (found.role === "OWNER") {
      return { ...found, role: "ORGANIZATION_ADMIN", is_owner: true };
    }
    return { ...found, role: found.role, is_owner: false };
  }, [activeOrganizationId, memberships]);
  useEffect(() => {
    const updatePreferences = (event: Event) => {
      if (!(event instanceof CustomEvent) || !Array.isArray(event.detail)) return;
      const allowed: ManagerWidget[] = [
        "maintenance",
        "bookings",
        "spaces",
        "information",
      ];
      const selected = event.detail.filter(
        (item: unknown): item is ManagerWidget =>
          typeof item === "string" && allowed.includes(item as ManagerWidget),
      );
      if (selected.length > 0) {
        setManagerWidgets(selected);
        setManagerPreferencesError("");
      }
    };
    window.addEventListener("harbour:manager-widgets", updatePreferences);
    return () => window.removeEventListener("harbour:manager-widgets", updatePreferences);
  }, []);
  useEffect(() => {
    const handlePersonalUpdate = (event: Event) => {
      const customEvent = event as CustomEvent<EffectiveDashboard>;
      if (customEvent.detail) {
        setExperience(customEvent.detail);
      }
    };
    window.addEventListener("harbour:personal-layout-updated", handlePersonalUpdate);
    return () => window.removeEventListener("harbour:personal-layout-updated", handlePersonalUpdate);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setManagerPreferencesError("");
    if (!activeMembership || activeMembership.role !== "MANAGER") {
      setManagerWidgets(["maintenance", "bookings", "spaces", "information"]);
      return () => controller.abort();
    }
    setManagerWidgets(["maintenance", "bookings", "spaces", "information"]);
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => controller.abort();
    }
    getOrganizationInformation(
      activeMembership.organization_id,
      token,
      true,
      controller.signal,
    )
      .then((information) => {
        if (!controller.signal.aborted) {
          setManagerWidgets(
            information.manager_widgets ?? [
              "maintenance",
              "bookings",
              "spaces",
              "information",
            ],
          );
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          invalidateSession();
          return;
        }
        setManagerPreferencesError(
          error instanceof Error
            ? error.message
            : "Harbour could not load this organization’s dashboard preferences.",
        );
      });
    return () => controller.abort();
  }, [
    activeMembership?.organization_id,
    activeMembership?.role,
    getAccessToken,
    invalidateSession,
  ]);
  const isDefaultRoute = pathname === "/app" || pathname === "/app/";
  const [experience, setExperience] = useState<EffectiveDashboard | null>(null);
  const [unreadMessages, setUnreadMessages] = useState(0);
  const [experienceTick, setExperienceTick] = useState(0);
  const refreshExperience = useCallback(() => setExperienceTick((value) => value + 1), []);
  useEffect(() => {
    if (!activeMembership) {
      setExperience(null);
      setUnreadMessages(0);
      return;
    }
    const controller = new AbortController();
    const token = getAccessToken();
    if (!token) return () => controller.abort();
    const { organization_id: organizationId, role } = activeMembership;
    getDashboard(organizationId, token, controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setExperience(value);
      })
      .catch(() => {
        if (!controller.signal.aborted) setExperience(null);
      });
    if (role === "RESIDENT" || role === "MANAGER") {
      conversationUnreadCount(organizationId, token, controller.signal)
        .then((value) => {
          if (!controller.signal.aborted) setUnreadMessages(value.unread_count);
        })
        .catch(() => {
          if (!controller.signal.aborted) setUnreadMessages(0);
        });
    } else {
      setUnreadMessages(0);
    }
    return () => controller.abort();
  }, [activeMembership, getAccessToken, experienceTick, pathname]);

  const [locationHash, setLocationHash] = useState(
    typeof window !== "undefined" ? window.location.hash : ""
  );
  useEffect(() => {
    const handleHash = () => setLocationHash(window.location.hash);
    window.addEventListener("hashchange", handleHash);
    return () => window.removeEventListener("hashchange", handleHash);
  }, []);
  useEffect(() => {
    setLocationHash(window.location.hash);
  }, [pathname]);

  function widgetLabel(widget: string, fallback: string): string {
    const section = experience?.sections.find((item) => item.widget === widget);
    return section?.title ?? experience?.labels[widget] ?? fallback;
  }

  const residentNavSections = useMemo(() => {
    if (activeMembership?.role !== "RESIDENT") return [];
    if (experience?.sections && experience.sections.length > 0) {
      return experience.sections.filter((s) => s.visible);
    }
    return [
      { widget: "announcements", visible: true, label: "Announcements", title: null },
      { widget: "maintenance", visible: true, label: "Room issues", title: null },
      { widget: "information", visible: true, label: "Building information", title: null },
      { widget: "bookings", visible: true, label: "Bookings", title: null },
      { widget: "conversations", visible: true, label: "Messages", title: null },
      { widget: "spaces", visible: true, label: "Common rooms", title: null },
      { widget: "buildings", visible: true, label: "Buildings", title: null },
    ];
  }, [activeMembership?.role, experience]);

  const managerNavSections = useMemo(() => {
    if (activeMembership?.role !== "MANAGER") return [];
    let baseList: DashboardSection[] = Object.values(MANAGER_NAV_CONFIG).map((item) => ({
      widget: item.id,
      visible: true,
      label: item.label,
      title: null,
      description: "",
      path: item.path,
      category: item.category,
    }));
    if (experience?.sections && experience.sections.length > 0) {
      const filtered = experience.sections.filter((s) => s.widget in MANAGER_NAV_CONFIG);
      if (filtered.length > 0) {
        baseList = filtered;
      }
    }
    return baseList.filter((s) => {
      if (s.widget === "maintenance" && !managerWidgets.includes("maintenance")) return false;
      if (s.widget === "spaces" && !managerWidgets.includes("spaces") && !managerWidgets.includes("bookings")) return false;
      if (s.widget === "information" && !managerWidgets.includes("information")) return false;
      return true;
    });
  }, [activeMembership?.role, experience, managerWidgets]);

  const managerCategoryGroups = useMemo(() => {
    const visible = managerNavSections.filter((s) => s.visible);
    const groups: { category: string; items: typeof visible }[] = [];
    const groupMap = new Map<string, typeof visible>();

    for (const section of visible) {
      const config = MANAGER_NAV_CONFIG[section.widget];
      if (!config) continue;
      const category = section.category || config.category;
      if (!groupMap.has(category)) {
        const itemArray: typeof visible = [];
        groupMap.set(category, itemArray);
        groups.push({ category, items: itemArray });
      }
      groupMap.get(category)!.push(section);
    }
    return groups;
  }, [managerNavSections]);
  const announcementDetailMatch = /^\/app\/announcements\/(\d+)$/.exec(pathname);
  const buildingDetailMatch = /^\/app\/buildings\/(\d+)$/.exec(pathname);
  const roomOnCallMatch = /^\/app\/rooms\/(\d+)(?:\/on-call)?$/.exec(pathname);
  const messageMatch = /^\/app\/messages(?:\/(\d+))?$/.exec(pathname);
  const requestedView: ShellView = pathname === "/app/account"
    ? "account"
    : messageMatch
      ? "messages"
      : pathname === "/app/settings/dashboard"
        ? "dashboard-settings"
    : pathname === "/app/platform" || pathname.startsWith("/app/platform/")
      ? "platform"
      : pathname === "/app/analytics" || pathname === "/app/platform/analytics"
        ? "analytics"
      : pathname === "/app/spaces"
        ? "spaces"
      : pathname === "/app/buildings"
        ? "buildings"
      : buildingDetailMatch
        ? "building-detail"
      : roomOnCallMatch
        ? "room-on-call"
        : pathname === "/app/information"
          ? "information"
          : pathname === "/app/announcements"
            ? "announcements"
            : pathname === "/app/announcements/manage"
              ? "announcements-manage"
              : pathname === "/app/qr-codes"
                ? "qr-codes"
              : pathname === "/app/members"
                ? "members"
              : announcementDetailMatch
                ? "announcement-detail"
        : pathname.startsWith("/app/org-admin")
          ? "org-admin"
        : pathname === "/app" || pathname === "/app/"
          ? (activeMembership?.role === "ORGANIZATION_ADMIN" ? "org-admin" : "dashboard")
        : /^\/app\/(resident|staff|manager)$/.test(pathname)
          ? "dashboard"
          : "denied";
  const orgAdminSection = (new URLSearchParams(window.location.search).get("section") as AdminSection) || "overview";
  const orgAdminOrgParam = new URLSearchParams(window.location.search).get("org");
  const isOrgAdminView = requestedView === "org-admin" || (requestedView === "dashboard" && activeMembership?.role === "ORGANIZATION_ADMIN");

  const requestedRole = /^\/app\/(resident|staff|manager|org-admin)$/.exec(pathname)?.[1]?.toUpperCase();
  const dashboardRole = requestedRole === "ORG-ADMIN" ? "ORGANIZATION_ADMIN" : (requestedRole ?? activeMembership?.role);
  const hasMatchingMembership =
    (activeMembership !== undefined && (dashboardRole === undefined || activeMembership.role === dashboardRole)) ||
    (hqHere && (isOrgAdminView || requestedView === "platform"));
  const showPlatform = (requestedView === "platform" && hqHere) ||
    (isDefaultRoute && membershipStatus === "loaded" && !activeMembership && hqHere);
  const isOrganizationView = requestedView === "dashboard" ||
    isOrgAdminView ||
    requestedView === "spaces" ||
    requestedView === "buildings" ||
    requestedView === "building-detail" ||
    requestedView === "room-on-call" ||
    requestedView === "information" ||
    requestedView === "announcements" ||
    requestedView === "announcements-manage" ||
    requestedView === "announcement-detail" ||
    requestedView === "messages" ||
    requestedView === "dashboard-settings" ||
    requestedView === "qr-codes" ||
    requestedView === "members" ||
    requestedView === "analytics";
  const isAnnouncementView = requestedView === "announcements" ||
    requestedView === "announcements-manage" ||
    requestedView === "announcement-detail";
  const routeRole = showPlatform
    ? undefined
    : dashboardRole === "RESIDENT" || dashboardRole === "STAFF" || dashboardRole === "MANAGER" || dashboardRole === "ORGANIZATION_ADMIN"
      ? dashboardRole
      : undefined;

  async function handleSignOut() {
    setIsSigningOut(true);
    try {
      await signOut();
      navigate("/login", true);
    } catch {
      navigate("/login?logout=local", true);
    } finally {
      setIsSigningOut(false);
    }
  }

  function changeOrganization(value: string) {
    const organizationId = Number(value);
    if (!memberships.some((membership) => membership.organization_id === organizationId)) {
      return;
    }
    setActiveOrganizationId(organizationId);
    window.sessionStorage.setItem(ACTIVE_ORG_KEY, String(organizationId));
    window.sessionStorage.removeItem(PICK_WORKSPACE_KEY);
    setPickWorkspace(false);
    navigate("/app", true);
  }

  function selectDashboard(role: "RESIDENT" | "STAFF" | "MANAGER") {
    navigate(`/app/${role.toLowerCase()}`);
  }

  const headingLabel = requestedView === "account"
    ? "My account"
    : showPlatform
      ? "Platform administration"
      : isOrgAdminView
        ? `Control Centre / ${adminSectionLabel(orgAdminSection)}`
      : requestedView === "analytics"
        ? activeMembership?.role === "MANAGER" ? "Operations Analytics" : activeMembership?.role === "STAFF" ? "My Work Summary" : "My Request History"
      : requestedView === "spaces"
        ? activeMembership?.role === "MANAGER" ? "Spaces and bookings" : "Shared spaces"
      : requestedView === "buildings" || requestedView === "building-detail"
        ? "Building management"
        : requestedView === "information"
          ? "Building information"
            : requestedView === "announcements"
              ? "Announcements"
              : requestedView === "announcements-manage"
                ? "Manage announcements"
                : requestedView === "announcement-detail"
                  ? "Announcement"
                  : requestedView === "messages"
                  ? widgetLabel("conversations", "Messages")
                : requestedView === "dashboard-settings"
                  ? activeMembership?.role === "MANAGER" ? "Dashboard & Experience" : "Customize dashboard"
                : requestedView === "members"
                    ? "Members and invitations"
                    : requestedView === "qr-codes"
                    ? "Room and asset QR codes"
        : routeRole
        ? `${routeRole.charAt(0)}${routeRole.slice(1).toLowerCase()} dashboard`
        : requestedView === "denied"
          ? "Access restricted"
          : "Overview";

  return (
    <div className={`workspace-app ${isSidebarCollapsed ? "sidebar-is-collapsed" : ""}`}>
      <a className="skip-link" href="#workspace-main">Skip to workspace</a>
      <aside className={`workspace-sidebar ${isSidebarCollapsed ? "is-collapsed" : ""} ${isMobileNavOpen ? "mobile-nav-open" : ""}`}>
        <div className="workspace-sidebar-header">
          <div className="sidebar-brand-row">
            <Brand navigate={navigate} compact={isSidebarCollapsed} to="/app" />
            <button
              type="button"
              className="mobile-menu-toggle"
              onClick={() => setIsMobileNavOpen((open) => !open)}
              aria-expanded={isMobileNavOpen}
              aria-controls="workspace-mobile-menu"
            >
              {isMobileNavOpen ? <X size={18} aria-hidden="true" /> : <Menu size={18} aria-hidden="true" />}
              <span>{isMobileNavOpen ? "Close" : "Menu"}</span>
            </button>
            <button
              type="button"
              className="sidebar-collapse-toggle"
              onClick={toggleSidebar}
              aria-label={isSidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
              title={isSidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              {isSidebarCollapsed ? <PanelLeftOpen size={16} aria-hidden="true" /> : <PanelLeftClose size={16} aria-hidden="true" />}
            </button>
          </div>
          {membershipStatus === "loaded" && memberships.length > 0 && (
            <label className="workspace-org-switch">
              <span className="org-switch-mark" aria-hidden="true"><Building2 size={15} /></span>
              <span className="org-switch-label"><small>ACTIVE ORGANIZATION</small>
                <select
                  aria-label="Active organization"
                  value={activeOrganizationId ?? ""}
                  onChange={(event) => changeOrganization(event.target.value)}
                >
                  {memberships.map((membership) => (
                    <option key={membership.organization_id} value={membership.organization_id}>
                      {membership.organization_name} · {ROLE_NAMES[membership.role] ?? membership.role}
                    </option>
                  ))}
                </select>
              </span>
              <span className="org-chevron" aria-hidden="true">⌄</span>
            </label>
          )}
        </div>
        <div
          className="workspace-sidebar-nav-container"
          id="workspace-mobile-menu"
          onClick={(event) => {
            // Picking a page on a phone closes the menu.
            if ((event.target as HTMLElement).closest("button")) setIsMobileNavOpen(false);
          }}
        >
          <span className="workspace-nav-label">HARBOUR</span>
          <nav aria-label="Workspace navigation" className="workspace-nav">
          {activeMembership?.role === "ORGANIZATION_ADMIN" ? (
            <>
              <span className="workspace-nav-category">CONTROL CENTRE</span>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "overview" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "overview" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=overview")}
                title="Overview"
                aria-label="Overview"
              >
                <NavIcon label="Overview" />
                <span className="nav-item-label">Overview</span>
              </button>

              <span className="workspace-nav-category">ADMINISTRATION & PEOPLE</span>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "people" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "people" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=people")}
                title="People & Access"
                aria-label="People & Access"
              >
                <NavIcon label="People & Access" />
                <span className="nav-item-label">People & Access</span>
              </button>
              <button
                type="button"
                className={requestedView === "members" ? "workspace-nav-active" : ""}
                aria-current={requestedView === "members" ? "page" : undefined}
                onClick={() => navigate("/app/members")}
                title="Invite & join"
                aria-label="Invite & join"
              >
                <NavIcon label="Invite & join" />
                <span className="nav-item-label">Invite &amp; join</span>
              </button>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "admins" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "admins" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=admins")}
                title="Owner & Co-admins"
                aria-label="Owner & Co-admins"
              >
                <NavIcon label="Owner & Co-admins" />
                <span className="nav-item-label">Owner &amp; Co-admins</span>
              </button>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "positions" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "positions" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=positions")}
                title="Positions & Template"
                aria-label="Positions & Template"
              >
                <NavIcon label="Positions & Template" />
                <span className="nav-item-label">Positions &amp; Template</span>
              </button>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "teams" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "teams" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=teams")}
                title="Teams & Routing"
                aria-label="Teams & Routing"
              >
                <NavIcon label="Teams & Routing" />
                <span className="nav-item-label">Teams &amp; Routing</span>
              </button>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "managers" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "managers" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=managers")}
                title="Manager Oversight"
                aria-label="Manager Oversight"
              >
                <NavIcon label="Manager Oversight" />
                <span className="nav-item-label">Manager Oversight</span>
              </button>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "staff" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "staff" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=staff")}
                title="Staff Monitoring"
                aria-label="Staff Monitoring"
              >
                <NavIcon label="Staff Monitoring" />
                <span className="nav-item-label">Staff Monitoring</span>
              </button>

              <span className="workspace-nav-category">PROPERTY & OPERATIONS</span>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "buildings" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "buildings" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=buildings")}
                title="Buildings & Spaces"
                aria-label="Buildings & Spaces"
              >
                <NavIcon label="Buildings & Spaces" />
                <span className="nav-item-label">Buildings & Spaces</span>
              </button>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "complaints" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "complaints" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=complaints")}
                title="Maintenance & Complaints"
                aria-label="Maintenance & Complaints"
              >
                <NavIcon label="Maintenance & Complaints" />
                <span className="nav-item-label">Maintenance & Complaints</span>
              </button>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "repair-history" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "repair-history" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=repair-history")}
                title="Repair History"
                aria-label="Repair History"
              >
                <NavIcon label="Repair History" />
                <span className="nav-item-label">Repair History</span>
              </button>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "bookings" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "bookings" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=bookings")}
                title="Bookings & Resources"
                aria-label="Bookings & Resources"
              >
                <NavIcon label="Bookings & Resources" />
                <span className="nav-item-label">Bookings & Resources</span>
              </button>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "announcements" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "announcements" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=announcements")}
                title="Announcements"
                aria-label="Announcements"
              >
                <NavIcon label="Announcements" />
                <span className="nav-item-label">Announcements</span>
              </button>

              <span className="workspace-nav-category">INSIGHTS & AUDIT</span>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "reports" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "reports" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=reports")}
                title="Reports & Analytics"
                aria-label="Reports & Analytics"
              >
                <NavIcon label="Reports & Analytics" />
                <span className="nav-item-label">Reports & Analytics</span>
              </button>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "activity" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "activity" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=activity")}
                title="Organization Activity"
                aria-label="Organization Activity"
              >
                <NavIcon label="Organization Activity" />
                <span className="nav-item-label">Organization Activity</span>
              </button>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "settings" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "settings" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=settings")}
                title="Organization Settings"
                aria-label="Organization Settings"
              >
                <NavIcon label="Organization Settings" />
                <span className="nav-item-label">Organization Settings</span>
              </button>
              <button
                type="button"
                className={isOrgAdminView && orgAdminSection === "support" ? "workspace-nav-active" : ""}
                aria-current={isOrgAdminView && orgAdminSection === "support" ? "page" : undefined}
                onClick={() => navigate("/app/org-admin?section=support")}
                title="Support Access"
                aria-label="Support Access"
              >
                <NavIcon label="Support Access" />
                <span className="nav-item-label">Support Access</span>
              </button>
              {activeMembership?.is_owner && (
                <button
                  type="button"
                  className={isOrgAdminView && orgAdminSection === "owner" ? "workspace-nav-active" : ""}
                  aria-current={isOrgAdminView && orgAdminSection === "owner" ? "page" : undefined}
                  onClick={() => navigate("/app/org-admin?section=owner")}
                  title="Owner Area"
                  aria-label="Owner Area"
                >
                  <NavIcon label="Owner Area" />
                  <span className="nav-item-label">Owner Area</span>
                </button>
              )}
            </>
          ) : activeMembership?.role === "MANAGER" ? (
            <>
              {managerCategoryGroups.map((group) => (
                <div key={group.category} className="workspace-nav-category-group">
                  <span className="workspace-nav-category">{group.category}</span>
                  {group.items.map((section) => {
                    const config = MANAGER_NAV_CONFIG[section.widget];
                    if (!config) return null;
                    const isActive = config.isActive(requestedView);
                    const label = section.title || section.label || config.label;
                    const isMessages = section.widget === "conversations";
                    return (
                      <button
                        key={section.widget}
                        type="button"
                        className={isActive ? "workspace-nav-active" : ""}
                        aria-current={isActive ? "page" : undefined}
                        title={label}
                        aria-label={label}
                        onClick={() => {
                          if (section.widget === "maintenance") {
                            selectDashboard("MANAGER");
                          } else {
                            navigate(config.path);
                          }
                        }}
                      >
                        <NavIcon label={label} widget={section.widget} />
                        <span className="nav-item-label">{label}</span>
                        {isMessages && unreadMessages > 0 && (
                          <span className="nav-badge" aria-label={`${unreadMessages} unread`}>
                            {unreadMessages}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              ))}

              {hqHere && (
                <>
                  <span className="workspace-nav-category">ADMINISTRATION</span>
                  <button
                    type="button"
                    className={showPlatform ? "workspace-nav-active" : ""}
                    aria-current={showPlatform ? "page" : undefined}
                    onClick={() => navigate("/app/platform")}
                    title="Platform"
                    aria-label="Platform"
                  >
                    <NavIcon label="Platform" />
                    <span className="nav-item-label">Platform</span>
                  </button>
                </>
              )}

              <span className="workspace-nav-category">ACCOUNT</span>
              <button
                type="button"
                className={requestedView === "account" ? "workspace-nav-active" : ""}
                aria-current={requestedView === "account" ? "page" : undefined}
                onClick={() => navigate("/app/account")}
                title="My account"
                aria-label="My account"
              >
                <NavIcon label="My account" />
                <span className="nav-item-label">My account</span>
              </button>
            </>
          ) : activeMembership?.role === "STAFF" ? (
            <>
              <span className="workspace-nav-category">OPERATIONS</span>
              <button
                type="button"
                className={requestedView === "dashboard" ? "workspace-nav-active" : ""}
                aria-current={requestedView === "dashboard" ? "page" : undefined}
                onClick={() => selectDashboard("STAFF")}
                title="Assigned work"
                aria-label="Assigned work"
              >
                <NavIcon label="Assigned work" />
                <span className="nav-item-label">Assigned work</span>
              </button>

              <span className="workspace-nav-category">FACILITIES & INFORMATION</span>
              <button
                type="button"
                className={requestedView === "spaces" ? "workspace-nav-active" : ""}
                aria-current={requestedView === "spaces" ? "page" : undefined}
                onClick={() => navigate("/app/spaces")}
                title="Shared spaces"
                aria-label="Shared spaces"
              >
                <NavIcon label="Shared spaces" />
                <span className="nav-item-label">Shared spaces</span>
              </button>
              <button
                type="button"
                className={requestedView === "information" ? "workspace-nav-active" : ""}
                aria-current={requestedView === "information" ? "page" : undefined}
                onClick={() => navigate("/app/information")}
                title="Building information"
                aria-label="Building information"
              >
                <NavIcon label="Building information" />
                <span className="nav-item-label">Building information</span>
              </button>
              <button
                type="button"
                className={requestedView === "announcements" || requestedView === "announcement-detail" ? "workspace-nav-active" : ""}
                aria-current={requestedView === "announcements" || requestedView === "announcement-detail" ? "page" : undefined}
                onClick={() => navigate("/app/announcements")}
                title="Announcements"
                aria-label="Announcements"
              >
                <NavIcon label="Announcements" />
                <span className="nav-item-label">Announcements</span>
              </button>

              <span className="workspace-nav-category">WORK SUMMARY</span>
              <button
                type="button"
                className={requestedView === "analytics" ? "workspace-nav-active" : ""}
                aria-current={requestedView === "analytics" ? "page" : undefined}
                onClick={() => navigate("/app/analytics")}
                title="My work summary"
                aria-label="My work summary"
              >
                <NavIcon label="My work summary" />
                <span className="nav-item-label">My work summary</span>
              </button>

              {hqHere && (
                <>
                  <span className="workspace-nav-category">ADMINISTRATION</span>
                  <button
                    type="button"
                    className={showPlatform ? "workspace-nav-active" : ""}
                    aria-current={showPlatform ? "page" : undefined}
                    onClick={() => navigate("/app/platform")}
                    title="Platform"
                    aria-label="Platform"
                  >
                    <NavIcon label="Platform" />
                    <span className="nav-item-label">Platform</span>
                  </button>
                </>
              )}

              <span className="workspace-nav-category">PREFERENCES</span>
              <button
                type="button"
                className={requestedView === "account" ? "workspace-nav-active" : ""}
                aria-current={requestedView === "account" ? "page" : undefined}
                onClick={() => navigate("/app/account")}
                title="My account"
                aria-label="My account"
              >
                <NavIcon label="My account" />
                <span className="nav-item-label">My account</span>
              </button>
            </>
          ) : activeMembership?.role === "RESIDENT" ? (
            <>
              {residentNavSections.map((section) => {
                const widget = section.widget;
                const isMaintenance = widget === "maintenance";
                const isBuildings = widget === "buildings";
                const isSpaces = widget === "spaces";
                const isBookings = widget === "bookings";
                const isInformation = widget === "information";
                const isAnnouncements = widget === "announcements";
                const isConversations = widget === "conversations";

                const isActive = isMaintenance
                  ? requestedView === "dashboard"
                  : isBuildings
                  ? requestedView === "buildings" || requestedView === "building-detail"
                  : isSpaces
                  ? requestedView === "spaces" && locationHash !== "#bookings"
                  : isBookings
                  ? requestedView === "spaces" && locationHash === "#bookings"
                  : isInformation
                  ? requestedView === "information"
                  : isAnnouncements
                  ? requestedView === "announcements" || requestedView === "announcement-detail"
                  : isConversations
                  ? requestedView === "messages"
                  : false;

                const label = section.title || section.label || (
                  isAnnouncements
                    ? "Announcements"
                    : isMaintenance
                    ? "Room issues"
                    : isInformation
                    ? "Building information"
                    : isBookings
                    ? "Bookings"
                    : isConversations
                    ? "Messages"
                    : isSpaces
                    ? "Common rooms"
                    : isBuildings
                    ? "Buildings"
                    : widget
                );

                const handleClick = () => {
                  if (isMaintenance) {
                    selectDashboard("RESIDENT");
                  } else if (isBuildings) {
                    navigate("/app/buildings");
                  } else if (isSpaces) {
                    setLocationHash("");
                    navigate("/app/spaces");
                    window.scrollTo({ top: 0, behavior: "smooth" });
                  } else if (isBookings) {
                    setLocationHash("#bookings");
                    navigate("/app/spaces#bookings");
                    const el = document.getElementById("phase-nine-bookings-list");
                    if (el) el.scrollIntoView({ behavior: "smooth" });
                  } else if (isInformation) {
                    navigate("/app/information");
                  } else if (isAnnouncements) {
                    navigate("/app/announcements");
                  } else if (isConversations) {
                    navigate("/app/messages");
                  }
                };

                return (
                  <button
                    key={widget}
                    type="button"
                    className={isActive ? "workspace-nav-active" : ""}
                    aria-current={isActive ? "page" : undefined}
                    onClick={handleClick}
                    title={label}
                    aria-label={label}
                  >
                    <NavIcon label={label} widget={widget} />
                    <span className="nav-item-label">{label}</span>
                    {isConversations && unreadMessages > 0 && (
                      <span className="nav-badge" aria-label={`${unreadMessages} unread`}>{unreadMessages}</span>
                    )}
                  </button>
                );
              })}

              <button
                type="button"
                className={requestedView === "analytics" ? "workspace-nav-active" : ""}
                aria-current={requestedView === "analytics" ? "page" : undefined}
                onClick={() => navigate("/app/analytics")}
                title="My request history"
                aria-label="My request history"
              >
                <NavIcon label="My request history" />
                <span className="nav-item-label">My request history</span>
              </button>
              {hqHere && (
                <button
                  type="button"
                  className={showPlatform ? "workspace-nav-active" : ""}
                  aria-current={showPlatform ? "page" : undefined}
                  onClick={() => navigate("/app/platform")}
                  title="Platform"
                  aria-label="Platform"
                >
                  <NavIcon label="Platform" />
                  <span className="nav-item-label">Platform</span>
                </button>
              )}
              <button
                type="button"
                className={requestedView === "account" ? "workspace-nav-active" : ""}
                aria-current={requestedView === "account" ? "page" : undefined}
                onClick={() => navigate("/app/account")}
                title="My account"
                aria-label="My account"
              >
                <NavIcon label="My account" />
                <span className="nav-item-label">My account</span>
              </button>
            </>
          ) : (
            <>
              {hqHere && (
                <button
                  type="button"
                  className={showPlatform ? "workspace-nav-active" : ""}
                  aria-current={showPlatform ? "page" : undefined}
                  onClick={() => navigate("/app/platform")}
                  title="Platform"
                  aria-label="Platform"
                >
                  <NavIcon label="Platform" />
                  <span className="nav-item-label">Platform</span>
                </button>
              )}
              <button
                type="button"
                className={requestedView === "account" ? "workspace-nav-active" : ""}
                aria-current={requestedView === "account" ? "page" : undefined}
                onClick={() => navigate("/app/account")}
                title="My account"
                aria-label="My account"
              >
                <NavIcon label="My account" />
                <span className="nav-item-label">My account</span>
              </button>
            </>
          )}
        </nav>
          <div className="sidebar-note">
            <span className="sidebar-note-mark" aria-hidden="true">i</span>
            <p>{managerPreferencesError || "Dashboard data is limited to the active organization and your current access."}</p>
          </div>
        </div>
        <div className="workspace-sidebar-footer">
          <div className="workspace-user">
            <span className="workspace-avatar">{initials(user.full_name)}</span>
            <span className="workspace-user-name"><strong>{user.full_name}</strong><small>{user.email}</small></span>
            <button
              type="button"
              className="signout-icon"
              aria-label="Sign out"
              title="Sign out"
              disabled={isSigningOut}
              onClick={handleSignOut}
            >
              <LogOut size={16} aria-hidden="true" />
            </button>
          </div>
        </div>
      </aside>

      <div className="workspace-main-area">
        <header className="workspace-topbar">
          <div className="workspace-breadcrumb">
            {!isDefaultRoute && (
              <button
                type="button"
                className="workspace-back-button"
                onClick={() => navigate("/app")}
                aria-label="Back to dashboard"
                title="Back to dashboard"
              >
                <ArrowLeft size={15} aria-hidden="true" /> <span>Dashboard</span>
              </button>
            )}
            <button type="button" className="workspace-breadcrumb-home" onClick={() => navigate("/app")}>HARBOUR</button>
            <i>/</i><strong>{headingLabel}</strong>
          </div>
          <div className="workspace-topbar-right">
            {activeMembership && <span className="active-org-mobile">{activeMembership.organization_name}</span>}
            {membershipStatus === "loaded" && activeMembership && (
              <NotificationCenter
                organizationId={activeMembership.organization_id}
                navigate={navigate}
              />
            )}
            <button
              type="button"
              className="theme-toggle-button"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              title={`Switch to ${theme === "dark" ? "light" : "dark"} mode (Current: ${theme})`}
            >
              {theme === "dark" ? <Sun size={15} aria-hidden="true" /> : <Moon size={15} aria-hidden="true" />}
            </button>
            {hqHere && <span className="admin-indicator"><ShieldCheck size={14} aria-hidden="true" /> PLATFORM ADMIN</span>}
            <button className="workspace-mobile-signout" type="button" onClick={handleSignOut} disabled={isSigningOut}>
              <LogOut size={14} aria-hidden="true" /> Sign out
            </button>
          </div>
        </header>
        <main className="workspace-content" id="workspace-main">
          <ErrorBoundary>
          <Suspense fallback={<ShellLoading message="Opening this page…" />}>
          {membershipStatus === "loading" && isOrganizationView && !showPlatform && (
            <ShellLoading message="Verifying the organizations and roles attached to your account." />
          )}
          {membershipStatus === "error" && isOrganizationView && !showPlatform && (
            <ShellError
              message={membershipError}
              retry={() => setMembershipRetry((value) => value + 1)}
            />
          )}
          {workspaceNotice && (
            <p className="platform-notice" role="status">{workspaceNotice}</p>
          )}
          {requestedView === "account" && <AccountView user={user} />}
          {membershipStatus === "loaded" && memberships.length === 0 && requestedView !== "account" && !showPlatform && (
            <NoWorkspaceYet navigate={navigate} onApproved={() => setMembershipRetry((value) => value + 1)} />
          )}
          {membershipStatus === "loaded" && pickWorkspace && isDefaultRoute && (
            <WorkspacePicker memberships={memberships} onPick={(id) => changeOrganization(String(id))} />
          )}
          {showPlatform && <PlatformConsole pathname={pathname} navigate={navigate} />}
          {isOrganizationView && membershipStatus === "loaded" && memberships.length > 0 && !(pickWorkspace && isDefaultRoute) && !showPlatform && (
            isOrgAdminView
              ? (activeMembership || (hqHere && orgAdminOrgParam))
                ? <OrganizationAdminCenter
                    key={`org-admin-${orgAdminOrgParam ? Number(orgAdminOrgParam) : activeMembership!.organization_id}-${orgAdminSection}`}
                    organizationId={orgAdminOrgParam ? Number(orgAdminOrgParam) : activeMembership!.organization_id}
                    initialSection={orgAdminSection}
                    navigate={navigate}
                    isOwner={activeMembership?.is_owner ?? false}
                    onOwnershipTransferred={() => setMembershipRetry((value) => value + 1)}
                  />
                : <AccessDenied />
              : requestedView === "messages"
              ? activeMembership && (activeMembership.role === "RESIDENT" || activeMembership.role === "MANAGER")
                ? <MessagesPage
                    key={`${activeMembership.organization_id}-${activeMembership.role}`}
                    organizationId={activeMembership.organization_id}
                    role={activeMembership.role}
                    conversationId={messageMatch?.[1] ? Number(messageMatch[1]) : null}
                    title={widgetLabel("conversations", "Messages")}
                    navigate={navigate}
                    onUnreadChange={refreshExperience}
                  />
                : <AccessDenied />
              : requestedView === "dashboard-settings"
              ? activeMembership
                ? (
                    <section className="phase-nine-page" aria-labelledby="dashboard-managed-title">
                      <p className="section-overline">DASHBOARD</p>
                      <h1 id="dashboard-managed-title">Dashboards are set up by Harbour</h1>
                      <p className="account-lede">
                        The Harbour team manages the layout and sections for your workspace. To request a change,
                        contact Harbour support.
                      </p>
                      <button type="button" className="button button-primary" onClick={() => navigate("/app")}>
                        Back to dashboard
                      </button>
                    </section>
                  )
                : <AccessDenied />
              : requestedView === "members"
              ? activeMembership?.role === "MANAGER" || activeMembership?.role === "ORGANIZATION_ADMIN"
                ? <MembersPage
                    key={activeMembership.organization_id}
                    organizationId={activeMembership.organization_id}
                    currentUserId={user.id}
                    viewerRole={activeMembership.role}
                  />
                : <AccessDenied />
              : requestedView === "qr-codes"
              ? activeMembership?.role === "MANAGER"
                ? <QRManagementPage
                    key={activeMembership.organization_id}
                    organizationId={activeMembership.organization_id}
                  />
                : <AccessDenied />
              : (requestedView === "buildings" || requestedView === "building-detail") && activeMembership
              ? <BuildingsPage
                  key={`${activeMembership.organization_id}-${requestedView}-${buildingDetailMatch?.[1] ?? ""}`}
                  organizationId={activeMembership.organization_id}
                  role={activeMembership.role}
                  initialBuildingId={buildingDetailMatch ? Number(buildingDetailMatch[1]) : undefined}
                  navigate={navigate}
                />
              : requestedView === "room-on-call" && activeMembership && roomOnCallMatch
              ? <RoomOnCallPage
                  key={`${activeMembership.organization_id}-room-${roomOnCallMatch[1]}`}
                  organizationId={activeMembership.organization_id}
                  roomId={Number(roomOnCallMatch[1])}
                  role={activeMembership.role}
                  navigate={navigate}
                />
              : isAnnouncementView && activeMembership
              ? <AnnouncementWorkspace
                  key={`${activeMembership.organization_id}-${requestedView}-${announcementDetailMatch?.[1] ?? ""}`}
                  organizationId={activeMembership.organization_id}
                  role={activeMembership.role === "ORGANIZATION_ADMIN" ? "MANAGER" : activeMembership.role}
                  mode={
                    requestedView === "announcements-manage"
                      ? "manage"
                      : requestedView === "announcement-detail"
                        ? "detail"
                        : "feed"
                  }
                  announcementId={announcementDetailMatch ? Number(announcementDetailMatch[1]) : undefined}
                  navigate={navigate}
                />
              : requestedView === "analytics" && activeMembership
              ? <AnalyticsCenter
                  key={`analytics-${activeMembership.organization_id}-${activeMembership.role}`}
                  organizationId={activeMembership.organization_id}
                  role={activeMembership.role === "ORGANIZATION_ADMIN" ? "MANAGER" : activeMembership.role}
                  isPlatformAdmin={hqHere}
                  navigate={navigate}
                  platformView={pathname === "/app/platform/analytics"}
                />
              : hasMatchingMembership && routeRole && routeRole !== "ORGANIZATION_ADMIN" && activeMembership
              ? <>
                <RoleDashboard
                  key={`${activeMembership.organization_id}-${routeRole}`}
                  role={routeRole}
                  membership={activeMembership}
                  view={requestedView === "spaces" || requestedView === "information" ? requestedView : undefined}
                  managerWidgets={managerWidgets}
                />
                {requestedView === "information" && (
                  <InformationFieldsPanel
                    key={`fields-${activeMembership.organization_id}-${routeRole}`}
                    organizationId={activeMembership.organization_id}
                    role={routeRole}
                  />
                )}
                </>
              : <AccessDenied />
          )}
          {requestedView === "denied" && <AccessDenied />}
          {requestedView === "platform" && !hqHere && <AccessDenied />}
          </Suspense>
          </ErrorBoundary>
        </main>
        <footer className="workspace-footer">
          <span>Harbour <i>·</i> Spaces, running smoothly.</span>
          <span>{showPlatform ? "Platform administration" : activeMembership?.organization_name ?? "Authenticated workspace"}</span>
        </footer>
      </div>
      {membershipStatus === "loaded" && activeMembership && !showPlatform && (
        <AssistantWidget
          organizationId={activeMembership.organization_id}
          organizationName={activeMembership.organization_name}
          navigate={navigate}
          page={pathname + window.location.search}
        />
      )}
    </div>
  );
}
