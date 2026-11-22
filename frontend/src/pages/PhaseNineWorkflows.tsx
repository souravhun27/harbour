import { useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import {
  AlertCircle,
  CalendarDays,
  Clock3,
  Info,
  Plus,
  RefreshCw,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import {
  LocationPicker,
  describeLocation,
  useBuildingDirectory,
} from "../components/LocationPicker";
import type { RoomLocation } from "../components/LocationPicker";
import {
  ApiError,
  changeSpaceBooking,
  checkSpaceAvailability,
  createOrganizationContact,
  createOrganizationInformationSection,
  createSpace,
  createSpaceBooking,
  deleteOrganizationContact,
  errorMessage,
  getOrganizationInformation,
  listSpaceBookings,
  listSpaces,
  publishOrganizationInformation,
  unpublishOrganizationInformation,
  updateDashboardPreferences,
  updateOrganizationContact,
  updateOrganizationInformationSection,
  updateOrganizationProfile,
  updateSpace,
} from "../lib/api";
import type {
  ContactCategory,
  InformationAudience,
  ManagerWidget,
  OrganizationContact,
  OrganizationInformation,
  OrganizationInformationSection,
  OrganizationProfile,
  ResidentInformationSection,
  RoomType,
  Space,
  SpaceBooking,
} from "../types/api";
import type { OrganizationAccessMembership } from "../types/api";

type PhaseRole = "RESIDENT" | "STAFF" | "MANAGER";
type PhaseView = "spaces" | "information";

const roomTypes: RoomType[] = [
  "STUDY",
  "COMMON",
  "LAUNDRY",
  "GYM",
  "MEETING",
  "EVENT",
  "OTHER",
];
const contactCategories: ContactCategory[] = [
  "MANAGEMENT",
  "RECEPTION",
  "MAINTENANCE",
  "SECURITY",
  "FACILITIES",
  "HOSPITALITY",
  "EMERGENCY",
  "MEDICAL",
  "HOUSEKEEPING",
  "OTHER",
];
const audienceOptions: { value: InformationAudience; label: string }[] = [
  { value: "ALL", label: "Everyone" },
  { value: "RESIDENTS", label: "Residents" },
  { value: "STAFF", label: "Staff" },
  { value: "MANAGERS", label: "Managers only" },
];
const sectionTypes: OrganizationInformationSection["section_type"][] = [
  "FACILITY",
  "POLICY",
  "RESIDENT_INFO",
  "FAQ",
];
const widgetOptions: { value: ManagerWidget; label: string }[] = [
  { value: "maintenance", label: "Maintenance" },
  { value: "bookings", label: "Bookings" },
  { value: "spaces", label: "Spaces" },
  { value: "information", label: "Building information" },
];
const residentSectionOptions: {
  value: ResidentInformationSection;
  label: string;
}[] = [
  { value: "overview", label: "Overview" },
  { value: "contacts", label: "Contacts" },
  { value: "facilities", label: "Facilities" },
  { value: "policies", label: "Policies" },
  { value: "resident_info", label: "Resident information" },
  { value: "faqs", label: "FAQs" },
];

const editableProfileFields: {
  key: keyof OrganizationProfile;
  label: string;
  multiline?: boolean;
}[] = [
  { key: "building_name", label: "Building name" },
  { key: "introduction", label: "Short introduction", multiline: true },
  { key: "description", label: "About this place", multiline: true },
  { key: "address", label: "Address", multiline: true },
  { key: "contact_email", label: "Public email" },
  { key: "contact_phone", label: "Public phone" },
  { key: "website_url", label: "Website" },
  { key: "office_hours", label: "Office hours", multiline: true },
  { key: "office_location", label: "Office location" },
  { key: "maintenance_contact", label: "Maintenance contact" },
  { key: "management_contact", label: "Management contact" },
  { key: "support_contact", label: "Support contact" },
  { key: "general_notices", label: "Notices", multiline: true },
  { key: "accessibility_information", label: "Accessibility", multiline: true },
  { key: "wifi_instructions", label: "Wi-Fi instructions", multiline: true },
  { key: "parking_information", label: "Parking", multiline: true },
  { key: "visitor_policy", label: "Visitor policy", multiline: true },
  { key: "quiet_hours", label: "Quiet hours" },
  { key: "shared_space_rules", label: "Shared-space rules", multiline: true },
  { key: "waste_instructions", label: "Waste and recycling", multiline: true },
  { key: "move_in_information", label: "Move-in information", multiline: true },
  {
    key: "maintenance_instructions",
    label: "Maintenance instructions",
    multiline: true,
  },
  {
    key: "emergency_procedures",
    label: "Emergency procedures",
    multiline: true,
  },
];

function displayType(value: string): string {
  return value.replaceAll("_", " ").toLowerCase().replace(/^\w/, (letter) => letter.toUpperCase());
}

function timeLabel(value: string, timezone: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Date unavailable";
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: timezone,
    }).format(date);
  } catch {
    return "Date unavailable";
  }
}

function nextOrganizationLocalTimes(timezone: string): [string, string] {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const values = Object.fromEntries(parts.map((part) => [part.type, part.value]));
  const tomorrow = new Date(
    Date.UTC(Number(values.year), Number(values.month) - 1, Number(values.day) + 1),
  );
  const date = [
    tomorrow.getUTCFullYear(),
    String(tomorrow.getUTCMonth() + 1).padStart(2, "0"),
    String(tomorrow.getUTCDate()).padStart(2, "0"),
  ].join("-");
  return [`${date}T10:00`, `${date}T11:00`];
}

function initialProfile(): OrganizationProfile {
  return {
    building_name: null,
    introduction: null,
    description: null,
    address: null,
    contact_email: null,
    contact_phone: null,
    website_url: null,
    office_hours: null,
    office_location: null,
    maintenance_contact: null,
    management_contact: null,
    support_contact: null,
    general_notices: null,
    accessibility_information: null,
    wifi_instructions: null,
    parking_information: null,
    visitor_policy: null,
    quiet_hours: null,
    shared_space_rules: null,
    waste_instructions: null,
    move_in_information: null,
    maintenance_instructions: null,
    emergency_procedures: null,
    is_published: false,
    updated_at: null,
  };
}

function PhaseAlert({ message }: { message: string }) {
  return (
    <div className="phase-nine-alert" role="alert">
      <AlertCircle size={18} aria-hidden="true" />
      <p>{message}</p>
    </div>
  );
}

function Field({
  label,
  value,
  onChange,
  type = "text",
  required = false,
  min,
  placeholder,
}: {
  label: string;
  value: string | number;
  onChange: (value: string) => void;
  type?: string;
  required?: boolean;
  min?: number;
  placeholder?: string;
}) {
  return (
    <label className="phase-nine-field">
      <span>{label}</span>
      <input
        type={type}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        required={required}
        min={min}
        placeholder={placeholder}
      />
    </label>
  );
}

function TextAreaField({
  label,
  value,
  onChange,
  rows = 3,
  required = false,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  rows?: number;
  required?: boolean;
}) {
  return (
    <label className="phase-nine-field">
      <span>{label}</span>
      <textarea
        value={value}
        onChange={(event) => onChange(event.target.value)}
        rows={rows}
        required={required}
      />
    </label>
  );
}

function usePhaseData(
  organizationId: number,
  role: PhaseRole,
  refresh: number,
) {  const { getAccessToken, invalidateSession } = useAuth();
  const [state, setState] = useState<
    | { status: "loading" }
    | { status: "error"; message: string }
    | {
        status: "loaded";
        spaces: Space[];
        bookings: SpaceBooking[];
        information: OrganizationInformation;
      }
  >({ status: "loading" });
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: "loading" });
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => controller.abort();
    }
    const manager = role === "MANAGER";
    Promise.all([
      role === "STAFF"
        ? listSpaces(organizationId, token, {
            manager: false,
            signal: controller.signal,
          })
        : listSpaces(organizationId, token, {
            manager,
            signal: controller.signal,
          }),
      role === "STAFF"
        ? Promise.resolve({ items: [] as SpaceBooking[] })
        : listSpaceBookings(organizationId, token, {
            manager,
            signal: controller.signal,
          }),
      getOrganizationInformation(
        organizationId,
        token,
        manager,
        controller.signal,
      ),
    ])
      .then(([spaces, bookings, information]) => {
        if (controller.signal.aborted) return;
        setState({
          status: "loaded",
          spaces: spaces.items,
          bookings: bookings.items,
          information,
        });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          invalidateSession();
          return;
        }
        setState({
          status: "error",
          message: errorMessage(error, "Harbour could not load this workspace."),
        });
      });
    return () => controller.abort();
  }, [getAccessToken, invalidateSession, organizationId, refresh, retry, role]);

  return { state, retry: () => setRetry((value) => value + 1) };
}

export function PhaseNineWorkflows({
  role,
  membership,
  view,
  managerWidgets = ["maintenance", "bookings", "spaces", "information"],
  residentWidgets,
}: {
  role: PhaseRole;
  membership: OrganizationAccessMembership;
  view: PhaseView;
  managerWidgets?: ManagerWidget[];
  residentWidgets?: string[];
}) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const { state, retry } = usePhaseData(
    membership.organization_id,
    role,
    refresh,
  );
  const [selectedSpaceId, setSelectedSpaceId] = useState<number | null>(null);
  const [startLocal, setStartLocal] = useState("");
  const [endLocal, setEndLocal] = useState("");
  const [purpose, setPurpose] = useState("");
  const [attendeeCount, setAttendeeCount] = useState("");
  const [availability, setAvailability] = useState<
    "unknown" | "checking" | "available" | "unavailable"
  >("unknown");
  const [decisionReason, setDecisionReason] = useState("");

  async function perform(
    key: string,
    successMessage: string,
    action: (token: string) => Promise<unknown>,
  ): Promise<boolean> {
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return false;
    }
    setBusy(key);
    setError("");
    setNotice("");
    try {
      const result = await action(token);
      if (
        key === "preferences" &&
        typeof result === "object" &&
        result !== null &&
        "manager_widgets" in result &&
        Array.isArray(result.manager_widgets)
      ) {
        window.dispatchEvent(
          new CustomEvent("harbour:manager-widgets", {
            detail: result.manager_widgets,
          }),
        );
      }
      setNotice(successMessage);
      setRefresh((value) => value + 1);
      setAvailability("unknown");
      return true;
    } catch (requestError) {
      if (requestError instanceof ApiError && requestError.status === 401) {
        invalidateSession();
        return false;
      }
      setError(errorMessage(requestError, "This change could not be saved."));
      return false;
    } finally {
      setBusy("");
    }
  }

  function beginBooking(spaceId: number) {
    setSelectedSpaceId(spaceId);
    const [start, end] = nextOrganizationLocalTimes(
      data?.information.organization_timezone ?? "UTC",
    );
    setStartLocal(start);
    setEndLocal(end);
    setAvailability("unknown");
    setError("");
    document.getElementById("phase-nine-booking-form")?.scrollIntoView({
      behavior: "smooth",
      block: "nearest",
    });
  }

  async function checkAvailability(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedSpaceId === null) return;
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setBusy("availability");
    setError("");
    setAvailability("checking");
    try {
      const result = await checkSpaceAvailability(
        membership.organization_id,
        selectedSpaceId,
        token,
        startLocal,
        endLocal,
      );
      setAvailability(result.available ? "available" : "unavailable");
    } catch (requestError) {
      if (requestError instanceof ApiError && requestError.status === 401) {
        invalidateSession();
        return;
      }
      setAvailability("unknown");
      setError(errorMessage(requestError, "Availability could not be checked."));
    } finally {
      setBusy("");
    }
  }

  async function submitBooking() {
    if (selectedSpaceId === null || availability !== "available") return;
    const saved = await perform("booking", "Your booking request was sent to the manager.", (token) =>
      createSpaceBooking(
        membership.organization_id,
        selectedSpaceId,
        token,
        {
          start_local: startLocal,
          end_local: endLocal,
          purpose: purpose.trim() || null,
          attendee_count: attendeeCount ? Number(attendeeCount) : null,
        },
      ),
    );
    if (saved) {
      setSelectedSpaceId(null);
      setPurpose("");
      setAttendeeCount("");
    }
  }

  const data = state.status === "loaded" ? state : null;
  const isManager = role === "MANAGER";
  const isStaff = role === "STAFF";
  const isResident = role === "RESIDENT";
  const showSpaces = isManager
    ? managerWidgets.includes("spaces")
    : isResident
    ? (residentWidgets ? residentWidgets.includes("spaces") : true)
    : true;
  const showBookings = isManager
    ? managerWidgets.includes("bookings")
    : isResident
    ? (residentWidgets ? residentWidgets.includes("bookings") : true)
    : true;

  return (
    <div className="dashboard-page phase-nine-page">
      <header className="dashboard-page-heading">
        <div>
          <h1>
            {view === "spaces"
              ? isManager
                ? "Spaces and bookings"
                : "Spaces to share."
              : "Building information"}
          </h1>
          <p>
            {view === "spaces"
              ? isManager
                ? "Keep shared spaces useful and review booking requests in one place."
                : "Find a shared space, check its availability, and request a time."
              : isManager
                ? "Shape the practical details people need to feel at home."
                : `Useful details for ${membership.organization_name}.`}
          </p>
        </div>
        {view === "spaces" && (
          <span className="phase-nine-timezone">
            <Clock3 size={15} aria-hidden="true" />
            {data?.information.organization_timezone ?? "Organization local time"}
          </span>
        )}
      </header>

      {error && <PhaseAlert message={error} />}
      {notice && <p className="phase-nine-notice" role="status">{notice}</p>}
      {state.status === "loading" && (
        <section className="dashboard-loading" aria-busy="true" aria-label="Loading organization workspace">
          <span className="dashboard-skeleton dashboard-skeleton-heading" />
          <span className="dashboard-skeleton dashboard-skeleton-copy" />
          <span className="dashboard-skeleton dashboard-skeleton-table" />
        </section>
      )}
      {state.status === "error" && (
        <div className="dashboard-error" role="alert">
          <AlertCircle size={19} aria-hidden="true" />
          <div><strong>This workspace could not be loaded.</strong><p>{state.message}</p></div>
          <button className="dashboard-retry" type="button" onClick={retry}>
            <RefreshCw size={15} aria-hidden="true" /> Retry
          </button>
        </div>
      )}

      {data && view === "spaces" && (
        <>
          {isStaff && (
            <SpaceListSection
              spaces={data.spaces}
              manager={false}
              canBook={false}
              selectedSpaceId={null}
              busy={busy}
              onSelect={beginBooking}
              onToggle={() => undefined}
            />
          )}
          {!isStaff && (
            <>
              {isManager && showSpaces && <SpaceCreateForm
                organizationId={membership.organization_id}
                busy={busy === "space-create"}
                onCreate={(payload) =>
                  perform("space-create", "The space was added.", (token) =>
                    createSpace(membership.organization_id, token, payload),
                  )
                }
              />}
              {showSpaces && <SpaceListSection
                organizationId={membership.organization_id}
                onMove={(space, location) =>
                  perform(
                    `space-${space.id}`,
                    `${space.name} was moved.`,
                    (token) => updateSpace(membership.organization_id, space.id, token, location),
                  )
                }
                spaces={data.spaces}
                manager={isManager}
                canBook
                selectedSpaceId={selectedSpaceId}
                busy={busy}
                onSelect={beginBooking}
                onToggle={(space, field) =>
                  perform(
                    `space-${space.id}`,
                    `${space.name} was updated.`,
                    (token) =>
                      updateSpace(membership.organization_id, space.id, token, {
                        [field]: !space[field],
                      }),
                  )
                }
              />}
              {selectedSpaceId !== null && (
                <section
                  className="phase-nine-panel phase-nine-booking-panel"
                  id="phase-nine-booking-form"
                  aria-labelledby="booking-form-title"
                >
                  <div className="phase-nine-panel-heading">
                    <div>
                      <h2 id="booking-form-title">Request a time</h2>
                      <p>Choose local start and end times, then check the live booking calendar.</p>
                    </div>
                    <button className="phase-nine-text-button" type="button" onClick={() => setSelectedSpaceId(null)}>
                      Close
                    </button>
                  </div>
                  <form className="phase-nine-form" onSubmit={checkAvailability}>
                    <Field label="Starts" type="datetime-local" value={startLocal} onChange={(value) => { setStartLocal(value); setAvailability("unknown"); }} required />
                    <Field label="Ends" type="datetime-local" value={endLocal} onChange={(value) => { setEndLocal(value); setAvailability("unknown"); }} required />
                    <Field label="Attendees" type="number" min={1} value={attendeeCount} onChange={setAttendeeCount} />
                    <TextAreaField label="Purpose (optional)" value={purpose} onChange={setPurpose} rows={2} />
                    <div className="phase-nine-form-actions">
                      <button className="button button-quiet" type="submit" disabled={busy === "availability"}>
                        {busy === "availability" ? "Checking…" : "Check availability"}
                      </button>
                      <button
                        className="button button-primary"
                        type="button"
                        onClick={() => void submitBooking()}
                        disabled={availability !== "available" || busy === "booking"}
                      >
                        {busy === "booking" ? "Sending…" : "Request booking"}
                      </button>
                    </div>
                    {availability !== "unknown" && availability !== "checking" && (
                      <p className={`phase-nine-availability availability-${availability}`} role="status">
                        {availability === "available"
                           ? "This space is available for the selected time."
                          : "This time overlaps another booking. Choose a different interval."}
                      </p>
                    )}
                  </form>
                </section>
              )}
              {showBookings && <BookingListSection
                bookings={data.bookings}
                manager={isManager}
                timezone={data.information.organization_timezone}
                busy={busy}
                decisionReason={decisionReason}
                onReasonChange={setDecisionReason}
                onAction={(booking, action) =>
                  perform(
                    `booking-${booking.id}`,
                    `Booking ${displayType(action)}.`,
                    (token) =>
                      changeSpaceBooking(
                        membership.organization_id,
                        booking.id,
                        action,
                        token,
                        decisionReason.trim() || undefined,
                      ),
                  )
                }
              />}
            </>
          )}
        </>
      )}

      {data && view === "information" && (
        <InformationView
          role={role}
          membership={membership}
          information={data.information}
          busy={busy}
          onSaveProfile={(payload) =>
            perform("profile", "Building information saved.", (token) =>
              updateOrganizationProfile(membership.organization_id, token, payload),
            )
          }
          onCreateContact={(payload) =>
            perform("contact-create", "Contact added as a draft.", (token) =>
              createOrganizationContact(membership.organization_id, token, payload),
            )
          }
          onUpdateContact={(contact, payload) =>
            perform(`contact-${contact.id}`, "Contact updated.", (token) =>
              updateOrganizationContact(
                membership.organization_id,
                contact.id,
                token,
                payload,
              ),
            )
          }
          onCreateSection={(payload) =>
            perform("section-create", "Information section added as a draft.", (token) =>
              createOrganizationInformationSection(
                membership.organization_id,
                token,
                payload,
              ),
            )
          }
          onUpdateSection={(section, payload) =>
            perform(`section-${section.id}`, "Information section updated.", (token) =>
              updateOrganizationInformationSection(
                membership.organization_id,
                section.id,
                token,
                payload,
              ),
            )
          }
          onSavePreferences={(payload) =>
            perform("preferences", "Dashboard preferences saved.", (token) =>
              updateDashboardPreferences(membership.organization_id, token, payload),
            )
          }
          onRefresh={() => setRefresh((value) => value + 1)}
        />
      )}
      {data && isStaff && view === "spaces" && (
        <div className="phase-nine-empty">
          <Info size={18} aria-hidden="true" />
          <p>Shared-space bookings are available to residents and organization managers.</p>
        </div>
      )}
    </div>
  );
}

function SpaceCreateForm({
  organizationId,
  busy,
  onCreate,
}: {
  organizationId: number;
  busy: boolean;
  onCreate: (payload: Parameters<typeof createSpace>[2]) => Promise<boolean>;
}) {
  const directory = useBuildingDirectory(organizationId);
  const [location, setLocation] = useState<RoomLocation>({ building_id: null, floor_id: null });
  const [name, setName] = useState("");
  const [roomType, setRoomType] = useState<RoomType>("COMMON");
  const [capacity, setCapacity] = useState("");
  const [description, setDescription] = useState("");
  const [amenities, setAmenities] = useState("");
  const [isBookable, setIsBookable] = useState(true);
  const [isVisible, setIsVisible] = useState(true);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void onCreate({
      name: name.trim(),
      room_type: roomType,
      capacity: capacity ? Number(capacity) : null,
      description: description.trim() || null,
      amenities: amenities
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean),
      is_bookable: isBookable,
      is_active: isVisible,
      building_id: location.building_id,
      floor_id: location.floor_id,
    }).then((saved) => {
      if (saved) {
        setName("");
        setDescription("");
        setCapacity("");
        setAmenities("");
      }
    });
  }

  return (
    <section className="phase-nine-panel" aria-labelledby="space-create-title">
      <div className="phase-nine-panel-heading">
        <div><h2 id="space-create-title">Add a shared space</h2><p>Make spaces bookable only when the organization is ready to manage requests.</p></div>
      </div>
      <form className="phase-nine-form" onSubmit={submit}>
        <Field label="Space name" value={name} onChange={setName} required />
        <label className="phase-nine-field">
          <span>Space type</span>
          <select value={roomType} onChange={(event) => setRoomType(event.target.value as RoomType)}>
            {roomTypes.map((type) => <option key={type} value={type}>{displayType(type)}</option>)}
          </select>
        </label>
        <Field label="Capacity (optional)" type="number" min={1} value={capacity} onChange={setCapacity} />
        <LocationPicker directory={directory} value={location} onChange={setLocation} idPrefix="space-create" />
        <Field label="Amenities, separated by commas" value={amenities} onChange={setAmenities} />
        <TextAreaField label="Description" value={description} onChange={setDescription} rows={2} />
        <label className="phase-nine-check">
          <input type="checkbox" checked={isVisible} onChange={(event) => setIsVisible(event.target.checked)} />
          <span>Visible to residents and staff</span>
        </label>
        <label className="phase-nine-check">
          <input type="checkbox" checked={isBookable} onChange={(event) => setIsBookable(event.target.checked)} />
          <span>Residents can request bookings</span>
        </label>
        <div className="phase-nine-form-actions">
          <button className="button button-primary" type="submit" disabled={busy || !name.trim()}>
            <Plus size={15} aria-hidden="true" /> {busy ? "Adding…" : "Add space"}
          </button>
        </div>
      </form>
    </section>
  );
}

function SpaceListSection({
  organizationId,
  onMove,
  spaces,
  manager,
  canBook,
  selectedSpaceId,
  busy,
  onSelect,
  onToggle,
}: {
  organizationId?: number;
  onMove?: (space: Space, location: RoomLocation) => Promise<boolean> | void;
  spaces: Space[];
  manager: boolean;
  canBook: boolean;
  selectedSpaceId: number | null;
  busy: string;
  onSelect: (spaceId: number) => void;
  onToggle: (space: Space, field: "is_active" | "is_bookable") => void;
}) {
  const directory = useBuildingDirectory(organizationId ?? 0, manager && organizationId !== undefined);
  const [movingId, setMovingId] = useState<number | null>(null);
  const [draft, setDraft] = useState<RoomLocation>({ building_id: null, floor_id: null });
  return (
    <section className="phase-nine-panel" aria-labelledby="space-list-heading">
      <div className="phase-nine-panel-heading">
        <div><h2 id="space-list-heading">{manager ? "Organization spaces" : "Available spaces"}</h2><p>{manager ? "Availability and space controls apply to future bookings." : "Every shared space is listed. Only bookable spaces can be requested."}</p></div>
      </div>
      {spaces.length === 0 ? (
        <div className="phase-nine-empty"><CalendarDays size={19} aria-hidden="true" /><p>{manager ? "No spaces have been configured yet." : "No shared spaces are currently available."}</p></div>
      ) : (
        <div className="phase-nine-space-list">
          {spaces.map((space) => (
            <article className="phase-nine-space-row" key={space.id}>
              <div className="phase-nine-space-copy">
                <div className="phase-nine-space-title">
                  <h3>{space.name}</h3>
                  <span className={`phase-nine-status ${space.is_active && space.is_bookable ? "is-open" : "is-paused"}`}>
                    {space.is_active && space.is_bookable ? "Bookable" : "Not bookable"}
                  </span>
                  {manager && !space.is_active && <span className="phase-nine-status is-paused">Hidden from members</span>}
                </div>
                <p>{displayType(space.room_type)}{space.capacity ? ` · Up to ${space.capacity} people` : ""}</p>
                {space.description && <p>{space.description}</p>}
                {space.amenities.length > 0 && <p className="phase-nine-amenities">{space.amenities.join(" · ")}</p>}
                {manager && (
                  <p className="phase-nine-amenities">
                    Location: {describeLocation(directory, { building_id: space.building_id ?? null, floor_id: space.floor_id ?? null }) ?? "Not placed in a building"}
                  </p>
                )}
                {manager && movingId === space.id && (
                  <div className="phase-nine-form location-move-form">
                    <LocationPicker directory={directory} value={draft} onChange={setDraft} idPrefix={`space-${space.id}-move`} />
                    <div className="phase-nine-form-actions">
                      <button className="button button-quiet" type="button" onClick={() => setMovingId(null)}>Cancel</button>
                      <button
                        className="button button-primary"
                        type="button"
                        disabled={busy === `space-${space.id}`}
                        onClick={() => {
                          void Promise.resolve(onMove?.(space, draft)).then((saved) => {
                            if (saved !== false) setMovingId(null);
                          });
                        }}
                      >
                        Save location
                      </button>
                    </div>
                  </div>
                )}
              </div>
              <div className="phase-nine-row-actions">
                {manager ? (
                  <>
                    <button className="phase-nine-text-button" type="button" disabled={busy === `space-${space.id}`} onClick={() => onToggle(space, "is_bookable")}>
                      {space.is_bookable ? "Pause bookings" : "Allow bookings"}
                    </button>
                    <button className="phase-nine-text-button" type="button" disabled={busy === `space-${space.id}`} onClick={() => onToggle(space, "is_active")}>
                      {space.is_active ? "Hide from members" : "Show to members"}
                    </button>
                    {onMove && (
                      <button
                        className="phase-nine-text-button"
                        type="button"
                        onClick={() => {
                          setDraft({ building_id: space.building_id ?? null, floor_id: space.floor_id ?? null });
                          setMovingId(movingId === space.id ? null : space.id);
                        }}
                      >
                        Change location
                      </button>
                    )}
                  </>
                ) : canBook && space.is_bookable ? (
                  <button className="button button-quiet" type="button" onClick={() => onSelect(space.id)} disabled={selectedSpaceId === space.id}>
                    {selectedSpaceId === space.id ? "Selected" : "Request a time"}
                  </button>
                ) : (
                  <span className="phase-nine-amenities">{canBook ? "Not open for booking" : "View only"}</span>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

function BookingListSection({
  bookings,
  manager,
  timezone,
  busy,
  decisionReason,
  onReasonChange,
  onAction,
}: {
  bookings: SpaceBooking[];
  manager: boolean;
  timezone: string;
  busy: string;
  decisionReason: string;
  onReasonChange: (value: string) => void;
  onAction: (
    booking: SpaceBooking,
    action: "confirm" | "reject" | "cancel" | "manager-cancel" | "complete",
  ) => void;
}) {
  return (
    <section className="phase-nine-panel" id="phase-nine-bookings-list" aria-labelledby="booking-list-heading">
      <div className="phase-nine-panel-heading">
        <div><h2 id="booking-list-heading">{manager ? "Booking requests" : "My bookings"}</h2><p>{manager ? "Pending and confirmed requests block the same time interval." : "Your bookings and their latest review status."}</p></div>
      </div>
      {manager && <Field label="Reason for rejection or manager cancellation" value={decisionReason} onChange={onReasonChange} />}
      {bookings.length === 0 ? (
        <div className="phase-nine-empty"><CalendarDays size={19} aria-hidden="true" /><p>{manager ? "There are no booking requests yet." : "You have no bookings with this organization."}</p></div>
      ) : (
        <div className="phase-nine-booking-list">
          {bookings.map((booking) => (
            <article className="phase-nine-booking-row" key={booking.id}>
              <div className="phase-nine-booking-main">
                <div className="phase-nine-space-title">
                  <h3>{booking.room_name}</h3>
                  <span className={`phase-nine-status status-${booking.status.toLowerCase()}`}>{displayType(booking.status)}</span>
                </div>
                <p><time dateTime={booking.start_at}>{timeLabel(booking.start_at, timezone)}</time> – <time dateTime={booking.end_at}>{timeLabel(booking.end_at, timezone)}</time></p>
                {manager && <p>Requested by {booking.booked_by_name}</p>}
                {booking.attendee_count && <p>{booking.attendee_count} attendees</p>}
                {booking.purpose && <p>{booking.purpose}</p>}
                {booking.decision_reason && <p className="phase-nine-decision-note">Manager note: {booking.decision_reason}</p>}
                <ol className="phase-nine-history" aria-label="Booking status history">
                  {booking.status_history.map((entry) => (
                    <li key={entry.id}>
                      <span>{displayType(entry.new_status)}</span>
                      <span>{entry.actor_name}</span>
                      {entry.note && <span>{entry.note}</span>}
                      <time dateTime={entry.created_at}>{timeLabel(entry.created_at, timezone)}</time>
                    </li>
                  ))}
                </ol>
              </div>
              <div className="phase-nine-row-actions">
                {manager && booking.status === "PENDING" && (
                  <>
                    <button className="button button-quiet" type="button" disabled={!decisionReason.trim() || busy === `booking-${booking.id}`} onClick={() => onAction(booking, "reject")}>Reject</button>
                    <button className="button button-primary" type="button" disabled={busy === `booking-${booking.id}`} onClick={() => onAction(booking, "confirm")}>Confirm</button>
                  </>
                )}
                {manager && booking.status === "CONFIRMED" && (
                  <>
                    <button className="phase-nine-text-button" type="button" disabled={busy === `booking-${booking.id}`} onClick={() => onAction(booking, "complete")}>Mark complete</button>
                    <button className="phase-nine-text-button" type="button" disabled={!decisionReason.trim() || busy === `booking-${booking.id}`} onClick={() => onAction(booking, "manager-cancel")}>Cancel booking</button>
                  </>
                )}
                {!manager && (booking.status === "PENDING" || booking.status === "CONFIRMED") && (
                  <button className="phase-nine-text-button" type="button" disabled={busy === `booking-${booking.id}`} onClick={() => onAction(booking, "cancel")}>Cancel request</button>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

function InformationView({
  role,
  membership,
  information,
  busy,
  onSaveProfile,
  onCreateContact,
  onUpdateContact,
  onCreateSection,
  onUpdateSection,
  onSavePreferences,
  onRefresh,
}: {
  role: PhaseRole;
  membership: OrganizationAccessMembership;
  information: OrganizationInformation;
  busy: string;
  onSaveProfile: (payload: Partial<OrganizationProfile>) => Promise<boolean>;
  onCreateContact: (payload: Omit<OrganizationContact, "id" | "updated_at" | "is_archived">) => Promise<boolean>;
  onUpdateContact: (contact: OrganizationContact, payload: Partial<Omit<OrganizationContact, "id" | "updated_at">>) => Promise<boolean>;
  onCreateSection: (payload: Omit<OrganizationInformationSection, "id" | "updated_at" | "is_archived">) => Promise<boolean>;
  onUpdateSection: (section: OrganizationInformationSection, payload: Partial<Omit<OrganizationInformationSection, "id" | "updated_at">>) => Promise<boolean>;
  onSavePreferences: (payload: { manager_widgets: ManagerWidget[]; resident_sections: ResidentInformationSection[] }) => Promise<boolean>;
  onRefresh?: () => void;
}) {
  const { getAccessToken, invalidateSession } = useAuth();
  const manager = role === "MANAGER";

  // --- Profile form state ---
  // Track whether the manager has unsaved profile changes (dirty flag).
  // When information re-fetches after contact/section operations, the profile
  // form state is NOT reset if there are pending unsaved edits (profileDirty).
  const [profile, setProfile] = useState<OrganizationProfile>(information.profile ?? initialProfile());
  const profileDirty = useRef(false);

  const [contactName, setContactName] = useState("");
  const [contactCategory, setContactCategory] = useState<ContactCategory>("RECEPTION");
  const [contactPhone, setContactPhone] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [contactAvailability, setContactAvailability] = useState("");
  const [contactDescription, setContactDescription] = useState("");
  const [contactEmergency, setContactEmergency] = useState(false);
  const [contactLocation, setContactLocation] = useState("");
  const [contactAudience, setContactAudience] = useState<InformationAudience>("ALL");
  const [sectionType, setSectionType] = useState<OrganizationInformationSection["section_type"]>("FAQ");
  const [sectionTitle, setSectionTitle] = useState("");
  const [sectionContent, setSectionContent] = useState("");
  const [managerWidgets, setManagerWidgets] = useState<ManagerWidget[]>(
    information.manager_widgets ?? ["maintenance", "bookings", "spaces", "information"],
  );
  const [residentSections, setResidentSections] = useState<ResidentInformationSection[]>(
    information.resident_sections,
  );

  // Active manager tab. Promoting members to Manager is an Organization Admin
  // task (People & Access in the control centre), not part of this editor.
  const [activeTab, setActiveTab] = useState<"profile" | "contacts" | "sections" | "preview">("profile");

  // Publish confirmation modal
  const [showPublishModal, setShowPublishModal] = useState(false);
  const [showUnpublishModal, setShowUnpublishModal] = useState(false);


  // Delete contact confirmation
  const [deleteContactId, setDeleteContactId] = useState<number | null>(null);
  const [deleteContactName, setDeleteContactName] = useState("");

  // Publish/Unpublish notice
  const [publishNotice, setPublishNotice] = useState("");
  const [publishError, setPublishError] = useState("");
  const [publishBusy, setPublishBusy] = useState(false);

  // KEY FIX: When information re-fetches (after contact/section operations),
  // only reset profile state if there are no pending unsaved profile edits.
  // This prevents contact-add from clobbering an in-progress profile form.
  useEffect(() => {
    if (!profileDirty.current) {
      setProfile(information.profile ?? initialProfile());
    }
    setManagerWidgets(information.manager_widgets ?? ["maintenance", "bookings", "spaces", "information"]);
    setResidentSections(information.resident_sections);
  }, [information]);

  function markProfileDirty() {
    profileDirty.current = true;
  }

  function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const payload = Object.fromEntries(
      editableProfileFields.map(({ key }) => [key, profile[key]]),
    ) as Partial<OrganizationProfile>;
    payload.is_published = profile.is_published;
    void onSaveProfile(payload).then((saved) => {
      if (saved) {
        profileDirty.current = false;
      }
    });
  }

  function addContact(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void onCreateContact({
      display_name: contactName.trim(),
      category: contactCategory,
      phone: contactPhone.trim() || null,
      email: contactEmail.trim() || null,
      availability: contactAvailability.trim() || null,
      description: contactDescription.trim() || null,
      is_emergency: contactEmergency,
      location: contactLocation.trim() || null,
      audience: contactAudience,
      display_order: information.contacts.length,
      is_published: false,
    }).then((saved) => {
      if (saved) {
        setContactName("");
        setContactPhone("");
        setContactEmail("");
        setContactAvailability("");
        setContactDescription("");
        setContactEmergency(false);
        setContactLocation("");
        setContactAudience("ALL");
      }
    });
  }

  function addSection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void onCreateSection({
      section_type: sectionType,
      title: sectionTitle.trim(),
      content: sectionContent.trim(),
      display_order: information.sections.length,
      is_published: false,
    }).then((saved) => {
      if (saved) {
        setSectionTitle("");
        setSectionContent("");
      }
    });
  }

  function toggleValue<T extends string>(values: T[], value: T, update: (next: T[]) => void) {
    if (values.includes(value)) {
      if (values.length > 1) update(values.filter((item) => item !== value));
    } else {
      update([...values, value]);
    }
  }

  async function handlePublish() {
    const token = getAccessToken();
    if (!token) { invalidateSession(); return; }
    setPublishBusy(true);
    setPublishError("");
    setPublishNotice("");
    setShowPublishModal(false);
    try {
      await publishOrganizationInformation(membership.organization_id, token);
      setPublishNotice("All information published. Residents and staff can now see it.");
      onRefresh?.();
      window.dispatchEvent(new CustomEvent("harbour:information-refresh"));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) { invalidateSession(); return; }
      setPublishError(errorMessage(err, "Could not publish information."));
    } finally {
      setPublishBusy(false);
    }
  }

  async function handleUnpublish() {
    const token = getAccessToken();
    if (!token) { invalidateSession(); return; }
    setPublishBusy(true);
    setPublishError("");
    setPublishNotice("");
    setShowUnpublishModal(false);
    try {
      await unpublishOrganizationInformation(membership.organization_id, token);
      setPublishNotice("Building information unpublished. It is now a draft again.");
      onRefresh?.();
      window.dispatchEvent(new CustomEvent("harbour:information-refresh"));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) { invalidateSession(); return; }
      setPublishError(errorMessage(err, "Could not unpublish information."));
    } finally {
      setPublishBusy(false);
    }
  }

  async function handleDeleteContact(contactId: number) {
    const token = getAccessToken();
    if (!token) { invalidateSession(); return; }
    setDeleteContactId(null);
    try {
      await deleteOrganizationContact(membership.organization_id, contactId, token);
      onRefresh?.();
      window.dispatchEvent(new CustomEvent("harbour:information-refresh"));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) { invalidateSession(); return; }
    }
  }

  // Listen for external refresh events triggered by publish/delete
  useEffect(() => {
    function onRefresh() {
      // Trigger re-fetch by incrementing a local counter passed up — we use
      // a custom event from parent. For now we reload the page data by
      // dispatching a full refresh via the parent's perform mechanism.
      // Since we can't call setRefresh from here, we emit a second event
      // that the parent PhaseNineWorkflows listens to.
    }
    window.addEventListener("harbour:information-refresh", onRefresh);
    return () => window.removeEventListener("harbour:information-refresh", onRefresh);
  }, []);

  // Resident/Staff view
  if (!manager) {
    const hasPublishedContent = information.profile.is_published ||
      information.contacts.length > 0 ||
      information.sections.length > 0;
    if (!hasPublishedContent) {
      return (
        <div className="phase-nine-public-info">
          <div className="phase-nine-empty">
            <Info size={19} aria-hidden="true" />
            <p>Your organization has not published building information yet.</p>
          </div>
        </div>
      );
    }

    const preferredSections = (information.resident_sections && information.resident_sections.length > 0)
      ? information.resident_sections
      : (["overview", "contacts", "facilities", "policies", "resident_info", "faqs"] as ResidentInformationSection[]);

    const sectionsToRender = preferredSections.includes("contacts") || information.contacts.length === 0
      ? preferredSections
      : [...preferredSections, "contacts" as ResidentInformationSection];

    return (
      <div className="phase-nine-public-info">
        <div className="phase-nine-public-heading">
          <span>{displayType(information.organization_type)}</span>
          <h2>{information.profile.building_name || information.organization_name}</h2>
          {information.profile.introduction && <p>{information.profile.introduction}</p>}
          {information.profile.address && <p>{information.profile.address}</p>}
          {information.profile.website_url && (
            <p><a href={information.profile.website_url} target="_blank" rel="noopener noreferrer">{information.profile.website_url}</a></p>
          )}
          {information.profile.contact_phone && (
            <p><a href={`tel:${information.profile.contact_phone}`}>{information.profile.contact_phone}</a></p>
          )}
          {information.profile.contact_email && (
            <p><a href={`mailto:${information.profile.contact_email}`}>{information.profile.contact_email}</a></p>
          )}
        </div>
        {sectionsToRender.map((section) => (
          <PublicInformationSection
            key={section}
            section={section}
            profile={information.profile}
            contacts={information.contacts}
            sections={information.sections}
          />
        ))}
      </div>
    );
  }

  // Manager tabs
  const tabs: { id: typeof activeTab; label: string }[] = [
    { id: "profile", label: "Building Profile" },
    { id: "contacts", label: `Contacts (${information.contacts.filter(c => !c.is_archived).length})` },
    { id: "sections", label: `Sections (${information.sections.filter(s => !s.is_archived).length})` },
    { id: "preview", label: "Preview" },
  ];

  const isPublished = information.profile.is_published;

  return (
    <div className="phase-nine-information-editor">
      {/* Publish status bar */}
      <div className="phase-nine-publish-bar">
        <div className="phase-nine-publish-status">
          <span className={`phase-nine-status ${isPublished ? "is-open" : "is-paused"}`}>
            {isPublished ? "Published" : "Draft"}
          </span>
          {isPublished
            ? <span className="phase-nine-quiet">Visible to residents and staff</span>
            : <span className="phase-nine-quiet">Only managers can see this information</span>
          }
        </div>
        <div className="phase-nine-row-actions">
          {publishNotice && <span className="phase-nine-notice" role="status">{publishNotice}</span>}
          {publishError && <span className="phase-nine-alert-inline" role="alert">{publishError}</span>}
          {isPublished ? (
            <button
              className="phase-nine-text-button"
              type="button"
              disabled={publishBusy}
              onClick={() => setShowUnpublishModal(true)}
            >
              {publishBusy ? "Working…" : "Unpublish"}
            </button>
          ) : (
            <button
              className="button button-primary"
              type="button"
              disabled={publishBusy}
              onClick={() => setShowPublishModal(true)}
            >
              {publishBusy ? "Publishing…" : "Publish All"}
            </button>
          )}
        </div>
      </div>

      {/* Publish confirmation modal */}
      {showPublishModal && (
        <div className="phase-nine-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="publish-modal-title">
          <div className="phase-nine-modal">
            <h3 id="publish-modal-title">Publish building information?</h3>
            <p>This will make the building profile, all active contacts, and all information sections visible to residents and staff. You can unpublish at any time.</p>
            <div className="phase-nine-form-actions">
              <button className="button button-quiet" type="button" onClick={() => setShowPublishModal(false)}>Cancel</button>
              <button className="button button-primary" type="button" onClick={() => void handlePublish()}>Publish All</button>
            </div>
          </div>
        </div>
      )}

      {/* Unpublish confirmation modal */}
      {showUnpublishModal && (
        <div className="phase-nine-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="unpublish-modal-title">
          <div className="phase-nine-modal">
            <h3 id="unpublish-modal-title">Unpublish building information?</h3>
            <p>Residents and staff will no longer see this information until you publish again.</p>
            <div className="phase-nine-form-actions">
              <button className="button button-quiet" type="button" onClick={() => setShowUnpublishModal(false)}>Cancel</button>
              <button className="button button-primary" type="button" onClick={() => void handleUnpublish()}>Unpublish</button>
            </div>
          </div>
        </div>
      )}

      {/* Delete contact confirmation modal */}
      {deleteContactId !== null && (
        <div className="phase-nine-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="delete-contact-modal-title">
          <div className="phase-nine-modal">
            <h3 id="delete-contact-modal-title">Delete contact?</h3>
            <p>Permanently delete <strong>{deleteContactName}</strong>? This cannot be undone. Use Archive to hide a contact without deleting it.</p>
            <div className="phase-nine-form-actions">
              <button className="button button-quiet" type="button" onClick={() => setDeleteContactId(null)}>Cancel</button>
              <button className="button button-primary" type="button" onClick={() => void handleDeleteContact(deleteContactId)}>Delete permanently</button>
            </div>
          </div>
        </div>
      )}


      {/* Tab nav */}
      <nav className="phase-nine-tabs" role="tablist" aria-label="Building information sections">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            role="tab"
            type="button"
            aria-selected={activeTab === tab.id}
            className={`phase-nine-tab ${activeTab === tab.id ? "is-active" : ""}`}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </nav>

      {/* TAB: Building Profile */}
      {activeTab === "profile" && (
        <section className="phase-nine-panel" aria-label="Building profile">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>Building profile</h2>
              <p>Save your changes as a draft, then use <strong>Publish All</strong> above to make them visible to residents and staff.</p>
            </div>
          </div>
          <form className="phase-nine-form phase-nine-profile-form" onSubmit={saveProfile}>
            {editableProfileFields.map(({ key, label, multiline }) => (
              multiline ? (
                <TextAreaField
                  key={key}
                  label={label}
                  value={String(profile[key] ?? "")}
                  onChange={(value) => { markProfileDirty(); setProfile((current) => ({ ...current, [key]: value || null })); }}
                />
              ) : (
                <Field
                  key={key}
                  label={label}
                  type={key === "contact_email" ? "email" : key === "website_url" ? "url" : "text"}
                  value={String(profile[key] ?? "")}
                  onChange={(value) => { markProfileDirty(); setProfile((current) => ({ ...current, [key]: value || null })); }}
                />
              )
            ))}
            <label className="phase-nine-check">
              <input
                type="checkbox"
                checked={profile.is_published}
                onChange={(event) => {
                  markProfileDirty();
                  setProfile((current) => ({ ...current, is_published: event.target.checked }));
                }}
              />
              <span>Publish the profile to active organization members</span>
            </label>
            <div className="phase-nine-form-actions">
              <button
                className="button button-primary"
                type="submit"
                disabled={busy === "profile"}
                aria-label="Save profile"
              >
                {busy === "profile" ? "Saving…" : "Save profile"}
              </button>
            </div>
          </form>
        </section>
      )}

      {/* TAB: Contacts */}
      {activeTab === "contacts" && (
        <section className="phase-nine-panel" aria-label="Contacts">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>Directory and emergency contacts</h2>
              <p>Contacts are private drafts until you click <strong>Publish All</strong>. Use the Publish/Unpublish toggle on each contact for individual control.</p>
            </div>
          </div>
          <form className="phase-nine-form" onSubmit={addContact}>
            <Field label="Contact name" value={contactName} onChange={setContactName} required />
            <label className="phase-nine-field"><span>Category</span><select value={contactCategory} onChange={(event) => setContactCategory(event.target.value as ContactCategory)}>{contactCategories.map((category) => <option key={category} value={category}>{displayType(category)}</option>)}</select></label>
            <Field label="Phone" value={contactPhone} onChange={setContactPhone} />
            <Field label="Email" type="email" value={contactEmail} onChange={setContactEmail} />
            <Field label="Availability" value={contactAvailability} onChange={setContactAvailability} />
            <Field label="Location (text only)" value={contactLocation} onChange={setContactLocation} />
            <label className="phase-nine-field"><span>Visible to</span><select value={contactAudience} onChange={(event) => setContactAudience(event.target.value as InformationAudience)}>{audienceOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
            <TextAreaField label="Description" value={contactDescription} onChange={setContactDescription} rows={2} />
            <label className="phase-nine-check"><input type="checkbox" checked={contactEmergency} onChange={(event) => setContactEmergency(event.target.checked)} /><span>Mark as an emergency contact</span></label>
            <div className="phase-nine-form-actions"><button className="button button-quiet" type="submit" disabled={busy === "contact-create" || !contactName.trim()}><Plus size={15} aria-hidden="true" /> Add contact</button></div>
          </form>
          <div className="phase-nine-record-list">
            {information.contacts.map((contact) => (
              <ContactRecord
                key={contact.id}
                contact={contact}
                busy={busy === `contact-${contact.id}`}
                onUpdate={(payload) => onUpdateContact(contact, payload)}
                onDelete={() => { setDeleteContactId(contact.id); setDeleteContactName(contact.display_name); }}
              />
            ))}
            {information.contacts.length === 0 && <p className="phase-nine-quiet">No contacts have been added.</p>}
          </div>
        </section>
      )}

      {/* TAB: Sections */}
      {activeTab === "sections" && (
        <section className="phase-nine-panel" aria-label="Information sections">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>Resident information and FAQs</h2>
              <p>Write plain text. Draft sections are visible to managers only until published.</p>
            </div>
          </div>
          <form className="phase-nine-form" onSubmit={addSection}>
            <label className="phase-nine-field"><span>Section type</span><select value={sectionType} onChange={(event) => setSectionType(event.target.value as OrganizationInformationSection["section_type"])}>{sectionTypes.map((type) => <option key={type} value={type}>{displayType(type)}</option>)}</select></label>
            <Field label="Title" value={sectionTitle} onChange={setSectionTitle} required />
            <TextAreaField label="Content" value={sectionContent} onChange={setSectionContent} required rows={4} />
            <div className="phase-nine-form-actions"><button className="button button-quiet" type="submit" disabled={busy === "section-create" || !sectionTitle.trim() || !sectionContent.trim()}><Plus size={15} aria-hidden="true" /> Add section</button></div>
          </form>
          <div className="phase-nine-record-list">
            {information.sections.map((section) => (
              <InformationRecord
                key={section.id}
                section={section}
                busy={busy === `section-${section.id}`}
                onUpdate={(payload) => onUpdateSection(section, payload)}
              />
            ))}
            {information.sections.length === 0 && <p className="phase-nine-quiet">No information sections have been added.</p>}
          </div>
        </section>
      )}

      {/* TAB: Preview */}
      {activeTab === "preview" && (
        <div className="phase-nine-public-info">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>Preview</h2>
              <p>
                {isPublished
                  ? "Live preview of how published information appears to residents and staff."
                  : "Draft preview. Changes here will appear to residents and staff once published."}
              </p>
            </div>
          </div>
          {!isPublished && (
            <div className="phase-nine-notice" style={{ marginBottom: "1.25rem" }}>
              <Info size={16} aria-hidden="true" style={{ verticalAlign: "middle", marginRight: "0.4rem" }} />
              Building information is currently in <strong>Draft</strong> mode. Click <strong>Publish All</strong> above when you are ready to make it live for residents and staff.
            </div>
          )}
          <div className="phase-nine-public-heading">
            <span>{displayType(information.organization_type)}</span>
            <h2>{profile.building_name || information.profile.building_name || information.organization_name}</h2>
            {(profile.introduction || information.profile.introduction) && (
              <p>{profile.introduction || information.profile.introduction}</p>
            )}
            {(profile.address || information.profile.address) && (
              <p>{profile.address || information.profile.address}</p>
            )}
            {(profile.website_url || information.profile.website_url) && (
              <p>
                <a
                  href={profile.website_url || information.profile.website_url || "#"}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {profile.website_url || information.profile.website_url}
                </a>
              </p>
            )}
            {(profile.contact_phone || information.profile.contact_phone) && (
              <p>
                <a href={`tel:${profile.contact_phone || information.profile.contact_phone}`}>
                  {profile.contact_phone || information.profile.contact_phone}
                </a>
              </p>
            )}
            {(profile.contact_email || information.profile.contact_email) && (
              <p>
                <a href={`mailto:${profile.contact_email || information.profile.contact_email}`}>
                  {profile.contact_email || information.profile.contact_email}
                </a>
              </p>
            )}
          </div>
          {(["overview", "contacts", "facilities", "policies", "resident_info", "faqs"] as ResidentInformationSection[]).map((section) => (
            <PublicInformationSection
              key={section}
              section={section}
              profile={profile}
              contacts={information.contacts.filter((c) => !c.is_archived)}
              sections={information.sections.filter((s) => !s.is_archived)}
              preview={true}
            />
          ))}
        </div>
      )}

      {/* Workspace preferences - always accessible */}
      <section className="phase-nine-panel" aria-label="Workspace preferences">
        <div className="phase-nine-panel-heading">
          <div><h2>Workspace preferences</h2><p>Choose the modules and information groups shown for this organization.</p></div>
        </div>
        <PreferenceChecklist
          label="Manager dashboard modules"
          options={widgetOptions}
          selected={managerWidgets}
          onToggle={(value) => toggleValue(managerWidgets, value as ManagerWidget, setManagerWidgets)}
        />
        <PreferenceChecklist
          label="Resident information sections"
          options={residentSectionOptions}
          selected={residentSections}
          onToggle={(value) => toggleValue(residentSections, value as ResidentInformationSection, setResidentSections)}
        />
        <div className="phase-nine-form-actions">
          <button className="button button-primary" type="button" disabled={busy === "preferences"} onClick={() => void onSavePreferences({ manager_widgets: managerWidgets, resident_sections: residentSections })}>
            {busy === "preferences" ? "Saving…" : "Save preferences"}
          </button>
        </div>
      </section>
    </div>
  );
}

function PreferenceChecklist({
  label,
  options,
  selected,
  onToggle,
}: {
  label: string;
  options: { value: string; label: string }[];
  selected: string[];
  onToggle: (value: string) => void;
}) {
  return (
    <fieldset className="phase-nine-preference-list">
      <legend>{label}</legend>
      {options.map((option) => (
        <label key={option.value} className="phase-nine-check">
          <input type="checkbox" checked={selected.includes(option.value)} onChange={() => onToggle(option.value)} />
          <span>{option.label}</span>
        </label>
      ))}
    </fieldset>
  );
}

function ContactRecord({
  contact,
  busy,
  onUpdate,
  onDelete,
}: {
  contact: OrganizationContact;
  busy: boolean;
  onUpdate: (
    payload: Partial<Omit<OrganizationContact, "id" | "updated_at">>,
  ) => Promise<boolean>;
  onDelete?: () => void;
}) {
  const [name, setName] = useState(contact.display_name);
  const [category, setCategory] = useState<ContactCategory>(contact.category);
  const [phone, setPhone] = useState(contact.phone ?? "");
  const [email, setEmail] = useState(contact.email ?? "");
  const [availability, setAvailability] = useState(contact.availability ?? "");
  const [description, setDescription] = useState(contact.description ?? "");
  const [displayOrder, setDisplayOrder] = useState(String(contact.display_order));
  const [isEmergency, setIsEmergency] = useState(contact.is_emergency);
  const [location, setLocation] = useState(contact.location ?? "");
  const [audience, setAudience] = useState<InformationAudience>(contact.audience);

  useEffect(() => {
    setName(contact.display_name);
    setCategory(contact.category);
    setPhone(contact.phone ?? "");
    setEmail(contact.email ?? "");
    setAvailability(contact.availability ?? "");
    setDescription(contact.description ?? "");
    setDisplayOrder(String(contact.display_order));
    setIsEmergency(contact.is_emergency);
    setLocation(contact.location ?? "");
    setAudience(contact.audience);
  }, [contact]);

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void onUpdate({
      display_name: name.trim(),
      category,
      phone: phone.trim() || null,
      email: email.trim() || null,
      availability: availability.trim() || null,
      description: description.trim() || null,
      display_order: Number(displayOrder),
      is_emergency: isEmergency,
      location: location.trim() || null,
      audience,
    });
  }

  return (
    <article className="phase-nine-record-item">
      <div className="phase-nine-record-row">
        <div>
          <strong>{contact.display_name}</strong>
          <span>{displayType(contact.category)}{contact.is_emergency ? " · Emergency contact" : ""} · {audienceOptions.find((option) => option.value === contact.audience)?.label ?? "Everyone"}{contact.is_archived ? " · Archived" : ""}</span>
        </div>
        <div className="phase-nine-row-actions">
          <button className="phase-nine-text-button" type="button" disabled={busy} onClick={() => void onUpdate({ is_published: !contact.is_published })}>{contact.is_published ? "Unpublish" : "Publish"}</button>
          <button className="phase-nine-text-button" type="button" disabled={busy} onClick={() => void onUpdate({ is_archived: !contact.is_archived })}>{contact.is_archived ? "Restore" : "Archive"}</button>
          {onDelete && (
            <button className="phase-nine-text-button phase-nine-danger-button" type="button" disabled={busy} onClick={onDelete}>Delete</button>
          )}
        </div>
      </div>
      <details className="phase-nine-record-editor">
        <summary>Edit contact details</summary>
        <form className="phase-nine-form" onSubmit={save}>
          <Field label="Contact name" value={name} onChange={setName} required />
          <label className="phase-nine-field"><span>Category</span><select value={category} onChange={(event) => setCategory(event.target.value as ContactCategory)}>{contactCategories.map((value) => <option key={value} value={value}>{displayType(value)}</option>)}</select></label>
          <Field label="Phone" value={phone} onChange={setPhone} />
          <Field label="Email" type="email" value={email} onChange={setEmail} />
          <Field label="Availability" value={availability} onChange={setAvailability} />
          <Field label="Location (text only)" value={location} onChange={setLocation} />
          <label className="phase-nine-field"><span>Visible to</span><select value={audience} onChange={(event) => setAudience(event.target.value as InformationAudience)}>{audienceOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
          <Field label="Display order" type="number" min={0} value={displayOrder} onChange={setDisplayOrder} />
          <TextAreaField label="Description" value={description} onChange={setDescription} rows={2} />
          <label className="phase-nine-check"><input type="checkbox" checked={isEmergency} onChange={(event) => setIsEmergency(event.target.checked)} /><span>Mark as an emergency contact</span></label>
          <div className="phase-nine-form-actions"><button className="button button-quiet" type="submit" disabled={busy || !name.trim()}>{busy ? "Saving…" : "Save contact details"}</button></div>
        </form>
      </details>
    </article>
  );
}

function InformationRecord({
  section,
  busy,
  onUpdate,
}: {
  section: OrganizationInformationSection;
  busy: boolean;
  onUpdate: (
    payload: Partial<Omit<OrganizationInformationSection, "id" | "updated_at">>,
  ) => Promise<boolean>;
}) {
  const [type, setType] = useState(section.section_type);
  const [title, setTitle] = useState(section.title);
  const [content, setContent] = useState(section.content);
  const [displayOrder, setDisplayOrder] = useState(String(section.display_order));

  useEffect(() => {
    setType(section.section_type);
    setTitle(section.title);
    setContent(section.content);
    setDisplayOrder(String(section.display_order));
  }, [section]);

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void onUpdate({
      section_type: type,
      title: title.trim(),
      content: content.trim(),
      display_order: Number(displayOrder),
    });
  }

  return (
    <article className="phase-nine-record-item">
      <div className="phase-nine-record-row">
        <div>
          <strong>{section.title}</strong>
          <span>{displayType(section.section_type)}{section.is_archived ? " · Archived" : ""}</span>
        </div>
        <div className="phase-nine-row-actions">
          <button className="phase-nine-text-button" type="button" disabled={busy} onClick={() => void onUpdate({ is_published: !section.is_published })}>{section.is_published ? "Unpublish" : "Publish"}</button>
          <button className="phase-nine-text-button" type="button" disabled={busy} onClick={() => void onUpdate({ is_archived: !section.is_archived })}>{section.is_archived ? "Restore" : "Archive"}</button>
        </div>
      </div>
      <details className="phase-nine-record-editor">
        <summary>Edit information section</summary>
        <form className="phase-nine-form" onSubmit={save}>
          <label className="phase-nine-field"><span>Section type</span><select value={type} onChange={(event) => setType(event.target.value as OrganizationInformationSection["section_type"])}>{sectionTypes.map((value) => <option key={value} value={value}>{displayType(value)}</option>)}</select></label>
          <Field label="Title" value={title} onChange={setTitle} required />
          <Field label="Display order" type="number" min={0} value={displayOrder} onChange={setDisplayOrder} />
          <TextAreaField label="Content" value={content} onChange={setContent} rows={4} required />
          <div className="phase-nine-form-actions"><button className="button button-quiet" type="submit" disabled={busy || !title.trim() || !content.trim()}>{busy ? "Saving…" : "Save section"}</button></div>
        </form>
      </details>
    </article>
  );
}

function PublicInformationSection({
  section,
  profile,
  contacts,
  sections,
  preview = false,
}: {
  section: ResidentInformationSection;
  profile: OrganizationProfile;
  contacts: OrganizationContact[];
  sections: OrganizationInformationSection[];
  preview?: boolean;
}) {
  const contentSectionType: Partial<Record<ResidentInformationSection, OrganizationInformationSection["section_type"]>> = {
    facilities: "FACILITY",
    policies: "POLICY",
    resident_info: "RESIDENT_INFO",
    faqs: "FAQ",
  };
  const heading: Record<ResidentInformationSection, string> = {
    overview: "The essentials",
    contacts: "Contacts & Directory",
    facilities: "Facilities & Amenities",
    policies: "Rules & Policies",
    resident_info: "Resident Information",
    faqs: "Frequently Asked Questions",
  };
  const profileFields: Partial<Record<ResidentInformationSection, (keyof OrganizationProfile)[]>> = {
    overview: [
      "description",
      "office_hours",
      "office_location",
      "management_contact",
      "maintenance_contact",
      "support_contact",
      "general_notices",
    ],
    facilities: ["accessibility_information", "wifi_instructions", "parking_information"],
    policies: ["visitor_policy", "quiet_hours", "shared_space_rules", "waste_instructions"],
    resident_info: ["move_in_information", "maintenance_instructions", "emergency_procedures"],
  };
  const fieldLabels: Partial<Record<keyof OrganizationProfile, string>> = Object.fromEntries(
    editableProfileFields.map((f) => [f.key, f.label]),
  );

  // Dedicated handling for Contacts section
  if (section === "contacts") {
    if (contacts.length === 0) return null;
    return (
      <section className="phase-nine-public-section" aria-labelledby="public-section-contacts">
        <h3 id="public-section-contacts">{heading[section]}</h3>
        <div className="phase-nine-public-contacts">
          {contacts.map((contact) => (
            <article key={contact.id} className={contact.is_emergency ? "phase-nine-contact-emergency" : ""}>
              <h4>{contact.display_name}</h4>
              <p>
                {displayType(contact.category)}
                {contact.is_emergency ? " · Emergency contact" : ""}
                {preview && !contact.is_published ? " · (Draft)" : ""}
              </p>
              {contact.phone && <a href={`tel:${contact.phone}`}>{contact.phone}</a>}
              {contact.email && <a href={`mailto:${contact.email}`}>{contact.email}</a>}
              {contact.availability && <p>{contact.availability}</p>}
              {contact.location && <p>Location: {contact.location}</p>}
              {contact.description && <p>{contact.description}</p>}
            </article>
          ))}
        </div>
      </section>
    );
  }

  const values = (profileFields[section] ?? [])
    .map((key) => ({ key, value: profile[key] }))
    .filter((item): item is { key: keyof OrganizationProfile; value: string } => typeof item.value === "string" && Boolean(item.value));
  const matchingSections = sections.filter(
    (item) => item.section_type === contentSectionType[section],
  );

  if (values.length === 0 && matchingSections.length === 0) {
    return null;
  }

  return (
    <section className="phase-nine-public-section" aria-labelledby={`public-section-${section}`}>
      <h3 id={`public-section-${section}`}>{heading[section]}</h3>
      {values.map(({ key, value }) => <InfoText key={key} label={fieldLabels[key] ?? displayType(key)} value={value} />)}
      {matchingSections.map((item) => (
        <InfoText
          key={item.id}
          label={`${item.title}${preview && !item.is_published ? " (Draft)" : ""}`}
          value={item.content}
        />
      ))}
    </section>
  );
}

function InfoText({ label, value }: { label: string; value: ReactNode }) {
  return <div className="phase-nine-info-text"><strong>{label}</strong><p>{value}</p></div>;
}
