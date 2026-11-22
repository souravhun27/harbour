import type { MaintenanceRequestDetails, RequestStatus } from "../types/api";

type TimelineEvent = {
  id: string;
  timestamp: string;
  label: string;
  actor: string;
  detail: string | null;
  status?: RequestStatus;
  order: number;
};

function statusLabel(status: RequestStatus): string {
  return status.replaceAll("_", " ").toLowerCase().replace(/^\w/, (letter) => letter.toUpperCase());
}

function formatTimestamp(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

export function MaintenanceTimeline({
  request,
}: {
  request: MaintenanceRequestDetails;
}) {
  const events: TimelineEvent[] = [
    ...request.status_history.map((entry) => ({
      id: `status-${entry.id}`,
      timestamp: entry.created_at,
      label: entry.previous_status === null
        ? "Request submitted"
        : `Status changed to ${statusLabel(entry.new_status)}`,
      actor: entry.actor_name,
      detail: entry.note === "Request created" ? null : entry.note,
      status: entry.new_status,
      order: 0,
    })),
    ...request.assignment_history.flatMap((assignment) => [
      {
        id: `assignment-${assignment.id}`,
        timestamp: assignment.assigned_at,
        label: assignment.ended_at ? "Assignment started" : "Assigned",
        actor: assignment.assigned_by_name ?? "Maintenance team",
        detail: assignment.staff_name,
        order: 1,
      },
      ...(assignment.ended_at
        ? [{
            id: `assignment-ended-${assignment.id}`,
            timestamp: assignment.ended_at,
            label: "Assignment ended",
            actor: "",
            detail: assignment.staff_name,
            order: 1,
          }]
        : []),
    ]),
    ...request.work_notes.map((note) => ({
      id: `note-${note.id}`,
      timestamp: note.created_at,
      label: "Work update",
      actor: note.author_name,
      detail: note.note,
      order: 2,
    })),
  ].sort((left, right) => {
    const leftTime = Date.parse(left.timestamp);
    const rightTime = Date.parse(right.timestamp);
    const timeDifference =
      (Number.isNaN(leftTime) ? 0 : leftTime) -
      (Number.isNaN(rightTime) ? 0 : rightTime);
    return timeDifference || left.order - right.order || left.id.localeCompare(right.id);
  });

  return (
    <aside className="maintenance-timeline" aria-labelledby="maintenance-timeline-heading">
      <h3 id="maintenance-timeline-heading">Request timeline</h3>
      {events.length === 0 ? (
        <p className="maintenance-muted">No request history is available.</p>
      ) : (
        <ol>
          {events.map((event) => (
            <li key={event.id}>
              <span
                className={`timeline-dot ${event.status ? `status-${event.status.toLowerCase()}` : ""}`}
                aria-hidden="true"
              />
              <div>
                <strong>{event.label}</strong>
                <p>
                  <time dateTime={event.timestamp}>{formatTimestamp(event.timestamp)}</time>
                  {event.actor ? ` · ${event.actor}` : ""}
                </p>
                {event.detail && <small>{event.detail}</small>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </aside>
  );
}
